"""Read-only views of a conversation's recorded runs and model context."""
import json
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HistoryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref: str = Field(default="", description="精确任务、运行、文件 ID 或文件名")
    terms: list[str] = Field(default_factory=list, max_length=8, description="只填已知具体值，如 thetao、南海、2025-08；按第一次或上次查找时留空")
    kind: Literal["analysis", "file", "task"] = "analysis"
    status: Literal["succeeded", "failed", "any"] = "succeeded"
    order: Literal["first", "latest"] = "latest"
    offset: int = Field(default=0, ge=0)
    run_id: str = Field(default="", description="获取所选运行的完整条件和引用")
    text_offset: int = Field(default=0, ge=0, description="读取 Python 代码和输出的字符偏移")


class Preference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=1, max_length=120, description="适用对象和设置，例如温度图/色标，更新时沿用原键")
    quote: str = Field(min_length=1, max_length=1000, description="逐字引用本轮用户明确的持续要求或取消指令")
    operation: Literal["set", "remove"]


def apply_preferences(active, steps, task_id):
    for step in steps:
        obs = step.get("observation") or {}
        if obs.get("tool") == "record_session_preference" and obs.get("status") == "succeeded":
            event = obs["result"]
            if event["operation"] == "remove":
                active.pop(event["subject"], None)
            else:
                active[event["subject"]] = {"quote": event["quote"], "task_id": task_id}
    return active


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def public_ref(ref, record):
    return {"id": ref, **{k: record[k] for k in ("name", "kind", "turn", "size")}}


# Only fields emitted by the analysis are described as observed conditions.
SCOPE = ("mode", "variable", "units", "actual_depth", "depth_units", "depth_levels", "regions",
         "grid_bounds", "time_start", "time_end", "time_count", "time_statistic", "area_method",
         "coverage", "difference_direction", "threshold", "comparator", "min_valid_area_fraction",
         "period_a", "period_b", "latitude_split", "map_dates", "operator", "threshold_units",
         "sample_percentile", "event_scope", "event_statistic", "event_operator", "event_threshold",
         "min_consecutive_samples", "min_duration_hours", "cadence_hours", "cell_methods", "sample_window_hours", "event_target",
         "min_samples", "event_units", "min_region_coverage", "event_status", "event_evidence_gaps")


def measured_scope(stdout):
    try:
        metadata = json.loads(stdout)
    except (TypeError, ValueError):
        return {}
    if not isinstance(metadata, dict):
        return {}
    scope = {k: metadata[k] for k in SCOPE if k in metadata}
    if isinstance(metadata.get("series"), dict):
        scope["series"] = {k: {f: v[f] for f in SCOPE if f in v}
                           for k, v in metadata["series"].items() if isinstance(v, dict)}
    return scope


def reusable_runs(state):
    """Use approved plan steps, completed deliveries, or independently checked grid operations."""
    plan = state.get("plan") or {}
    if plan.get("steps"):
        return {step["run_id"] for step in plan["steps"] if step["status"] == "succeeded" and step.get("run_id")}
    published = {file["artifact_id"] for file in state.get("artifacts", [])}
    ids = {obs["run_id"] for obs in state.get("outputs", []) if obs.get("run_id")}
    for step in state.get("steps", []):
        obs = step.get("observation") or {}
        if obs.get("status") != "succeeded" or not obs.get("run_id"):
            continue
        if (obs["tool"] in {"inspect_numpy", "load_analysis_skill"}
                or obs["tool"] == "analyze_ocean_grid" and (state["status"] == "succeeded"
                    or obs.get("arguments", {}).get("mode") == "inspect" or obs["result"].get("table_evidence"))
                or any(f["artifact_id"] in published for f in obs["result"].get("artifacts", []))):
            ids.add(obs["run_id"])
    return ids


class ConversationHistory:
    def __init__(self, tasks, refs):
        self.tasks = tasks
        self.ordinal_cache = {}
        self.files = {}
        self.by_id = {}
        for ref, record in refs.items():
            file = public_ref(ref, record)
            self.by_id[ref] = file
            self.files.setdefault(record["turn"], []).append(file)
        self.preferences = {}
        for task in tasks:
            apply_preferences(self.preferences, task["state"]["steps"], task["id"])

    def runs(self, state, files, selected_id, status, text_offset):
        approved = reusable_runs(state)
        for step in state["steps"]:
            obs = step.get("observation") or {}
            if not selected_id and status == "succeeded" and obs.get("run_id") not in approved:
                continue
            if obs.get("tool") not in {"run_python", "analyze_ocean_grid"} or not obs.get("run_id"):
                continue
            args = obs.get("arguments") or step.get("decision", {}).get("arguments", {})
            if args.get("mode") == "inspect" or (selected_id and obs["run_id"] != selected_id):
                continue
            if not selected_id and status != "any" and obs.get("status") != status:
                continue
            result = obs.get("result", {})
            stdout = result.get("stdout", "")
            scope = {}
            if obs["tool"] == "analyze_ocean_grid":
                scope = measured_scope(stdout)
            ids = {f.get("artifact_id") for f in result.get("artifacts", [])}
            related = [f for f in files if f["id"] in ids or
                       (f["kind"] in {"upload", "local"} and
                        (obs["tool"] == "run_python" or f["name"] in args.get("files", [])))]
            related.extend(self.by_id[i] for i in args.get("input_ref_ids", []) if i in self.by_id)
            record = {"run_id": obs["run_id"], "tool": obs["tool"], "status": obs["status"],
                      "mode": args.get("mode"), "variable": args.get("variables") or args.get("variable"),
                      "observed": scope, "files": related}
            if selected_id:
                record.update(goal=state["goal"], answers=state["answers"],
                              parameters={k: v for k, v in args.items() if k not in {"code", "input_data"}},
                              error=obs.get("message"))
                if obs["tool"] == "run_python":
                    code = args.get("code", "")
                    record.update(code=code[text_offset:text_offset + 2500], stdout=stdout[text_offset:text_offset + 2500],
                                  more_text=text_offset + 2500 < max(len(code), len(stdout)))
            else:
                record["conditions"] = {k: args[k] for k in ("regions", "start", "end", "dates", "depth") if k in args}
            yield record

    def lookup(self, *, ref="", terms=(), kind="analysis", order="latest", offset=0, run_id="", text_offset=0,
               status="succeeded"):
        # Field names name the information the user wants to retrieve, not values to match.
        field_names = {"变量", "要素", "海域", "区域", "范围", "深度", "层位", "实际深度", "时段", "时间",
                       "日期", "文件", "文件名", "模式", "variable", "regions", "depth", "actual_depth", "mode"}
        values = [t.strip().casefold() for t in terms if t.strip() and t.strip().casefold() not in field_names]
        matches, alternatives = [], []
        for turn, task in enumerate(self.tasks, 1):
            state = task["state"]
            base = {"turn": turn, "task_id": task["id"], "goal": state["goal"][:240], "task_status": state["status"]}
            files = self.files.get(turn, [])
            if run_id or kind == "analysis":
                records = self.runs(state, files, run_id, status, text_offset)
            elif kind == "file":
                records = ({"file": file} for file in files)
            else:
                records = [{"answer": state.get("answer", "")[:800], "error": state.get("error"), "files": files}]
            for entry in records:
                record = {**base, **entry}
                if run_id:
                    return {"detail": record}
                related = [entry["file"]] if "file" in entry else entry.get("files", [])
                if ref and ref not in {task["id"], entry.get("run_id"), *(f[k] for f in related for k in ("id", "name"))}:
                    continue
                searchable = dump(record).casefold()
                matched = all(term in searchable for term in values)
                if "observed" in record:
                    record["observed"] = {k: v for k, v in record["observed"].items()
                                          if k in ("variable", "units", "actual_depth", "depth_units", "time_start",
                                                   "time_end", "regions", "difference_direction")}
                if "files" in record:
                    record.update(file_count=len(related), files=related[:5])
                (matches if matched else alternatives).append(record)
        if order == "latest":
            matches.reverse()
            alternatives.reverse()
        page = {"matches": matches[offset:offset + 5], "total": len(matches)}
        if not matches:
            page["alternatives"] = alternatives[:5]
            page["hint"] = ("筛选值没有同时匹配。以下为其他候选，须核对后使用。" if alternatives
                            else "当前会话在指定类型、状态和引用范围内没有记录。")
        return page


def ordinal_runs(history, request):
    references = {}
    for label, pattern in (("first", r"第一次|最早(?:一次|的)"), ("latest", r"上次|上一次|最近一次")):
        if re.search(pattern, request):
            if label not in history.ordinal_cache:
                history.ordinal_cache[label] = history.lookup(order=label)
            page = history.ordinal_cache[label]
            if page["matches"]:
                turn = page["matches"][0]["turn"]
                references[label] = [r for r in page["matches"] if r["turn"] == turn]
    return references


def inspected_scope(stdout, variable):
    """File inspection precedes slicing. Only a single-level axis identifies the selected depth."""
    for line in stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict) or not isinstance(item.get("variables"), dict):
            continue
        scope = {}
        if variable in item["variables"]:
            scope.update(variable=variable, units=item["variables"][variable])
            methods = item.get("variable_metadata", {}).get(variable, {}).get("cell_methods")
            if methods:
                scope["cell_methods"] = [methods]
        depth = item.get("axes", {}).get("depth")
        if depth and len(depth) == 3 and depth[0] == depth[1]:
            scope.update(actual_depth=depth[0], depth_units=depth[2])
        yield item.get("file"), scope


def comparison_scope(before, after):
    """Compare measured scope. Different calendar dates are expected in a temporal comparison."""
    fields = {"variable": "变量", "units": "单位", "actual_depth": "实际层位", "depth_units": "层位单位",
              "regions": "选区", "time_statistic": "时间统计方式", "time_count": "采样数",
              "cell_methods": "变量统计声明", "sample_window_hours": "单次采样覆盖时长（小时）",
              "coverage": "覆盖率分母定义", "area_method": "面积权重"}
    if not before.get("regions") or not after.get("regions"):
        fields["grid_bounds"] = "实际网格范围"
    for key, label in (("series", "各变量口径"), ("depth_levels", "垂向坐标"),
                       ("difference_direction", "差值方向"), ("threshold", "阈值"), ("operator", "阈值运算符"),
                       ("min_valid_area_fraction", "最低有效面积比例")):
        if before.get(key) or after.get(key) or before.get(key) == 0 or after.get(key) == 0:
            fields[key] = label
    differences, unknown = [], []
    for key, label in fields.items():
        a, b = before.get(key), after.get(key)
        if a is None or b is None:
            unknown.append(label)
        elif a != b:
            differences.append({"field": label, "baseline": a, "current": b})
    periods = [[scope.get(k) for k in ("time_start", "time_end")] for scope in (before, after)]
    try:
        spans = [(datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() for a, b in periods]
        if spans[0] != spans[1]:
            differences.append({"field": "实际采样时间跨度", "baseline": periods[0], "current": periods[1]})
    except (TypeError, ValueError):
        unknown.append("实际采样时间跨度")
    return {"differences": differences, "unknown": unknown, "periods": periods,
            "guidance": ("先统一影响差值的口径并复算；无法统一时只解释实际时段及各自条件。"
                         if differences or unknown else "已记录的比较条件一致；差值须引用两期原表。")}


def bound_history(turns, files, observations, limit=24000):
    """Bound the serialized, replaceable history. The latest observation and selected details stay intact."""
    turns, files, observations = list(turns), list(files), list(observations)
    older = [i for i, obs in enumerate(observations[:-1]) if not (
        obs.get("tool") == "lookup_conversation_history" and "detail" in obs.get("result", {}))]
    def size():
        return len(dump([turns, files, [observations[i] for i in older]]))
    if size() > limit:
        for i in older:
            obs = observations[i]
            observations[i] = {k: obs[k] for k in ("tool", "run_id", "status", "code", "message") if k in obs}
            result = obs.get("result", {})
            for field, keys in (("artifacts", ("name", "artifact_id")), ("sources", ("source_id",))):
                if result.get(field):
                    observations[i].setdefault("result", {})[field] = [
                        {k: item[k] for k in keys if k in item} for item in result[field]]
            if size() <= limit:
                break
    for turn_index, turn in enumerate(turns):
        if size() <= limit:
            break
        turns[turn_index] = {k: v for k, v in turn.items() if k not in {"python", "analysis", "answer"}}
    while turns and size() > limit:
        turns.pop(0)
    # Files remain discoverable by ID or name via lookup, including those omitted here.
    while files and size() > limit:
        files = files[max(1, len(files) // 4):]
    for i in older:
        if size() <= limit:
            break
        observations[i] = {k: observations[i][k] for k in ("tool", "run_id", "status") if k in observations[i]}
    return turns, files, observations
