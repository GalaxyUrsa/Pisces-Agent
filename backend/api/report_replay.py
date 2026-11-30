"""Recover additional two-period statistics using verified historical NetCDF inputs."""
import csv
import hashlib
import io
import json
import math
from pydantic import ValidationError

from backend.api.report_facts import extract_facts
from backend.react_agent.capabilities import ToolError
from backend.react_agent.ocean_analysis import AnalyzeOceanGrid, analyze_ocean_grid

CHANGE_COLUMNS = {"paired_area_km2", "cooling_area_km2", "median_cooling",
                  "minimum_neighbors_valid", "minimum_neighbors_cooling"}
REPLAY_FIELDS = ("variable", "units", "depth_units", "actual_depth", "time_start", "time_end",
                 "regions", "grid_bounds", "files", "area_method", "difference_direction")
REPLAY_METRICS = ("paired_coverage", "cooling_fraction", "warming_fraction", "unchanged_fraction",
                  "paired_mean_change", "minimum_change_value", "minimum_change_latitude",
                  "minimum_change_longitude", "minimum_change_ties")


def checked_upload(store, entry):
    if not entry or not entry.get("blob"):
        raise ValueError("源文件缺少可核对的归档版本")
    path = store.files / entry["blob"]
    if not path.is_file():
        raise ValueError("归档中的源文件已不可读取")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != entry["blob"]:
            raise ValueError("源文件内容与原分析版本不一致")
    return store.upload_info(entry)


def same_metric(before, after):
    if before in (None, ""):
        return after is None
    return after is not None and math.isclose(float(before), after, rel_tol=1e-9, abs_tol=1e-10)


def recover_change(store, section, assets):
    source = assets[section["id"]]
    if section["info"].get("mode") != "change" or "rows" not in source:
        return
    columns, *records = source["rows"]
    if CHANGE_COLUMNS <= set(columns) or len(records) != 1:
        return
    baseline = dict(zip(columns, records[0]))
    if baseline.get("paired_coverage") in (None, "", 0, "0", "0.0"):
        return
    run = next((run for run in section["turn"]["runs"] if run["id"] == section.get("run")), None)
    if not run or not run.get("arguments"):
        section["gaps"].append("缺少原始工具参数，无法复算绝对面积、典型降幅和极值邻域。")
        return
    turn = section["turn"]
    try:
        args = AnalyzeOceanGrid.model_validate(run["arguments"]).model_dump()
        if args["mode"] != "change":
            raise ValueError("原任务未记录两期变化参数")
        entries = [(name, turn["uploads"].get(name)) for name in args["files"]]
        local = {name: checked_upload(store, entry) for name, entry in entries}
        references = {}
        for key in args.pop("input_ref_ids"):
            name, entry = turn["historical_uploads"].get(key, ("", None))
            references[key] = (name, checked_upload(store, entry))
            entries.append((name, entry))
        result = analyze_ocean_grid(**args, formats=["csv"], local_files=local, references=references,
                                    file_limit=1, byte_limit=128 * 1024)
        metadata = json.loads(result["stdout"])
        # Older change runs used chronological subtraction before recording a direction field.
        before = {**section["info"], "difference_direction": section["info"].get("difference_direction")
                  or baseline.get("difference_direction") or "B−A"}
        if any(metadata.get(field) != before.get(field) for field in REPLAY_FIELDS):
            raise ValueError("复算的时次、层位、选区或格点面积口径与原分析不一致")
        sample = metadata["preview"][0]
        if any(not same_metric(baseline.get(key), sample.get(key)) for key in REPLAY_METRICS if key in baseline):
            raise ValueError("复算未能复现原分析的面积比例或极值")
        csv_file, = result["artifacts"]
        rows = list(csv.reader(io.StringIO(csv_file["data"].decode("utf-8"))))
        rows[0].extend(("source_task_id", "source_file_sha256"))
        hashes = " | ".join(f"{name}={entry['blob']}" for name, entry in entries)
        rows[1].extend((turn["task_id"], hashes))
        buffer = io.StringIO(newline="")
        csv.writer(buffer).writerows(rows)
    except (ToolError, OSError, ValueError, KeyError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, ValidationError) else "源文件或计算参数不可用"
        section["gaps"].append(f"绝对面积、典型降幅和极值邻域未能复算。{reason[:120]}。")
        return

    ref = f"{section['id']}-supplement"
    new_facts, _ = extract_facts(ref, rows, section["info"])
    titles = {fact.title for fact in section["facts"]}
    section["facts"].extend(fact for fact in new_facts if fact.title not in titles)
    assets[ref] = {**csv_file, "name": f"{turn['id']}-两期变化补算.csv", "rows": rows,
                   "analysis": section["info"], "data": buffer.getvalue().encode("utf-8"),
                   "supplement": True}
    section["assets"].append(ref)
