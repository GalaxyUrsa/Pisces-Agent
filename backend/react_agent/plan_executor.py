"""Advance and locally revise a plan using actual observations from the shared executor."""
import csv
import io
import json

from backend.api.report_facts import source_table

from .plan_validator import checked_arguments, validate_steps


def dependency_artifacts(entry, entries):
    return [ref for dep in entry["spec"]["depends_on"]
            if entries[dep]["status"] == "succeeded" for ref in entries[dep].get("artifact_ids", [])]


def observed_step(entry, observation, *, controlled=False):
    current = {**entry, "run_id": observation.get("run_id"), "status": "failed"}
    if observation["status"] != "succeeded":
        return {**current, "message": observation.get("message", "工具执行失败。")}
    result = observation["result"]
    checks = entry["spec"]["checks"]
    files = result.get("artifacts", [])
    current["artifact_ids"] = [file["artifact_id"] for file in files]
    if set(checks["artifact_kinds"]) - {file["kind"] for file in files}:
        return {**current, "message": "工具未生成计划要求的文件格式。"}
    if checks["metadata"]:
        try:
            payload = json.loads(result.get("stdout", ""))
        except (ValueError, TypeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        values = {**result, **payload}
        mismatch = [key for key, value in checks["metadata"].items() if key not in values or values[key] != value]
        if mismatch:
            return {**current, "message": "结果字段未达到核验条件：" + "、".join(mismatch)}
    columns = set(checks["table_columns"])
    if columns and not any(columns <= table_header(file) for file in files):
        return {**current, "message": "结果表缺少所需列：" + "、".join(sorted(columns))}
    return {**current, "status": "review" if entry["spec"]["science_check"] and not controlled else "succeeded"}


def table_header(file):
    try:
        if file["kind"] == "csv":
            return set(next(csv.reader(io.StringIO(file["data"].decode("utf-8-sig"))), ()))
        if file["kind"] == "json":
            return set(source_table(file["data"], "json")[0])
    except (KeyError, ValueError, TypeError, csv.Error):
        pass
    return set()


def submit_plan(action, previous, tools, files, refs, observations, *, controlled=False):
    ordered = validate_steps(action.steps, tools, files, refs)
    old = {entry["spec"]["id"]: entry for entry in (previous or {}).get("steps", [])}
    changed = {step.id for step in ordered if old.get(step.id, {}).get("spec") != step.model_dump()}
    removed = old.keys() - {step.id for step in ordered}
    invalid = changed | set(action.invalidate) | removed
    if set(action.invalidate) - old.keys():
        raise ValueError("只能显式修订已有步骤。")
    if previous and (not invalid or not action.revision_reason.strip()):
        raise ValueError("修订须说明原因并指出实际变化。")
    if any(old[ref]["status"] == "succeeded" and ref not in action.invalidate for ref in removed):
        raise ValueError("移除已核验步骤时，须明确列入 invalidate 并说明依据。")
    entries = {}
    retired = set((previous or {}).get("superseded_run_ids", []))
    retired.update(old[ref]["run_id"] for ref in removed if old[ref].get("run_id"))
    by_run = {obs["run_id"]: obs for obs in observations if obs.get("run_id") and obs["status"] == "succeeded"}
    order_index = {obs["run_id"]: i for i, obs in enumerate(observations) if obs.get("run_id")}
    for step in ordered:
        if invalid.intersection(step.depends_on):
            invalid.add(step.id)
        before = old.get(step.id)
        entry = {"spec": step.model_dump(), "status": "pending"}
        if before and step.id not in invalid:
            entries[step.id] = before
            continue
        if before and before.get("run_id"):
            retired.add(before["run_id"])
        dependencies = dependency_artifacts(entry, entries)
        # Artifacts named explicitly in a new plan must already exist. Future file IDs are bound at execution.
        arguments = (checked_arguments(step.tool, step.arguments, tools, files, refs, dependencies)
                     if step.arguments is not None else None)
        if step.reuse_run_id:
            obs = by_run.get(step.reuse_run_id)
            if (not obs or step.reuse_run_id in retired or obs["tool"] != step.tool or any(
                    entries[dep]["status"] != "succeeded"
                    or order_index[entries[dep]["run_id"]] >= order_index[step.reuse_run_id]
                    for dep in step.depends_on)):
                raise ValueError(f"{step.id} 引用的运行或依赖顺序无效。")
            actual = checked_arguments(step.tool, obs["arguments"], tools, files, refs, dependencies)
            if arguments != actual or step.id in action.invalidate:
                raise ValueError(f"{step.id} 的复用参数与原运行不同，或该运行已被显式修订。")
            entry = observed_step(entry, obs, controlled=controlled)
        entries[step.id] = entry
    version = (previous or {}).get("version", 0) + 1
    return {"version": version, "steps": list(entries.values()),
            "revision_reason": action.revision_reason.strip(), "superseded_run_ids": sorted(retired)}


def bind_call(plan, step_id, tool, arguments, tools, files, refs):
    entries = {entry["spec"]["id"]: entry for entry in plan["steps"]}
    entry = entries.get(step_id)
    if not entry or entry["status"] != "pending" or entry["spec"]["tool"] != tool:
        raise ValueError("请指定与工具匹配、尚待执行的计划步骤。")
    spec = entry["spec"]
    if any(entries[dep]["status"] != "succeeded" for dep in spec["depends_on"]):
        raise ValueError("该步骤的前置依赖还未完成核验。")
    dependencies = dependency_artifacts(entry, entries)
    actual = checked_arguments(tool, arguments, tools, files, refs, dependencies)
    if spec["arguments"] is not None and actual != checked_arguments(
            tool, spec["arguments"], tools, files, refs, dependencies):
        raise ValueError("工具参数改变，请先说明原因并修订计划。")
    return dependencies


def replace_step(plan, step_id, **updates):
    return {**plan, "steps": [{**entry, **updates} if entry["spec"]["id"] == step_id else entry
                               for entry in plan["steps"]]}


def verify_step(plan, action):
    entry = next((item for item in plan["steps"] if item["spec"]["id"] == action.step_id), None)
    if not entry or entry["status"] != "review" or entry["run_id"] != action.run_id:
        raise ValueError("只能核验该步骤当前待核验的实际运行。")
    return replace_step(plan, action.step_id, status="succeeded" if action.passed else "failed",
                        message=action.evidence)
