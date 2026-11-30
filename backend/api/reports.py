"""Synthesize conversation evidence and render a portable HTML document."""
import base64
import csv
import io
import json
import re
from html import escape
from pathlib import Path
from string import Template
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from backend.api.report_facts import Cell, extract_facts
from backend.api.report_replay import recover_change

from backend.react_agent.capabilities import ToolError
from backend.react_agent.conversations import deliveries
from backend.react_agent.diagnostics import error_state, model_error_state
from backend.react_agent.local_inputs import path_references
from backend.react_agent.models import model_json_content


REPORT_SKILL = Path(__file__).resolve().parents[2] / "skills/ocean-analysis-report"
REPORT_TEMPLATE = REPORT_SKILL / "assets/report.html"
REPORT_INSTRUCTIONS = REPORT_SKILL / "SKILL.md"
REPORT_VERSION = b"scientific-report-v3"
DELEGATED = r"随意|你决定|你来定|你定|都行|都可以|由你|随便"


def report_instructions():
    return REPORT_INSTRUCTIONS.read_text(encoding="utf-8").split("---", 2)[-1].strip()

def report_intent(text):
    if re.search(r"不要|别生成|暂不|怎么|如何|为什么", text):
        return False
    return bool(re.search(r"(?:生成|出具|整理成|汇总成|整合成|汇总为|总结成|写|导出|制作|给我|出一份|[只仅]出).{0,20}报告", text))


def requests_saved_table(text):
    return bool(re.search(r"(?:沿用|复用|使用|用上|用已|根据|基于).{0,32}(?:CSV|表格|原表)", text, re.I))


def clean(text):
    for path in path_references(text):
        text = text.replace(path, Path(path).name)
    return re.sub(r"(?<![:/\w])/(?:Users|home|private|tmp|var)/[^\s`，。；、]+",
                  lambda match: Path(match[0]).name, text)


def table(store, file):
    data = store.bytes(file).decode("utf-8-sig")
    if file["kind"] == "csv":
        return list(csv.reader(io.StringIO(data)))
    value = json.loads(data)
    rows = value.get("rows") if isinstance(value, dict) else value
    if isinstance(rows, list) and rows and all(isinstance(row, dict) for row in rows):
        keys = list(dict.fromkeys(key for row in rows for key in row))
        return [keys, *[[row.get(key) for key in keys] for row in rows]]
    return [["JSON"], [json.dumps(value, ensure_ascii=False)]]


def snapshot(store, conversation_id, report_id, *, partial_task_id=None):
    turns, assets = [], {}
    historical_uploads = {}
    for task in store.tasks(conversation_id):
        if task["id"] == report_id:
            break
        state = task["state"]
        if state.get("kind") == "report":
            continue
        label = f"T{len(turns) + 1}"
        turn = {"id": label, "task_id": task["id"], "goal": clean(state["goal"]),
                "clarifications": [(clean(a["question"]), clean(a["answer"])) for a in state["answers"]],
                "status": state["status"], "answer": clean(state.get("answer") or ""),
                "inputs": list(state.get("local_files", {})) + list(state.get("uploads", {})),
                "runs": [], "sources": [], "assets": [], "uploads": state.get("uploads", {}),
                "historical_uploads": {}}
        if state["status"] == "succeeded" or task["id"] == partial_task_id:
            if task["id"] == partial_task_id:
                turn["partial_evidence"] = True
            artifact_runs = {}
            cited_runs = {item["run_id"] for item in state.get("outputs", [])}
            for step in state["steps"]:
                obs = step.get("observation") or {}
                if obs.get("status") != "succeeded":
                    continue
                result = obs["result"]
                stdout = result.get("stdout", "")
                outputs = result.get("artifacts", [])
                if (not stdout and not outputs) or obs.get("arguments", {}).get("mode") == "inspect":
                    continue
                run = {"id": f"{label}R{len(turn['runs']) + 1}", "tool": obs["tool"],
                       "run_id": obs["run_id"], "cited": obs["run_id"] in cited_runs}
                for output in outputs:
                    artifact_runs[output["artifact_id"]] = run
                if obs["tool"] == "run_python" and re.search(
                    r"(?im)^draw_basemap(?: returned)?\s*:\s*True\s*$", stdout
                ):
                    run["basemap"] = "Natural Earth 海岸线"
                if obs["tool"] == "analyze_ocean_grid":
                    try:
                        metadata = json.loads(stdout)
                    except ValueError:
                        metadata = {}
                    if isinstance(metadata, dict) and metadata.get("preview"):
                        run["sample"] = metadata.pop("preview")
                        run["metadata"] = metadata
                        if metadata.get("mode") == "change":
                            run["arguments"] = step.get("decision", {}).get("arguments")
                            for ref in (run["arguments"] or {}).get("input_ref_ids", []):
                                if ref in historical_uploads:
                                    turn["historical_uploads"][ref] = historical_uploads[ref]
                if "metadata" not in run:
                    run["summary"] = clean(stdout[:4000])
                turn["runs"].append(run)
            for source in state.get("sources", []):
                turn["sources"].append({key: source[key] for key in
                                        ("title", "document_version", "location", "excerpt", "url") if key in source})
            for file in deliveries(state):
                if file["kind"] not in {"png", "csv", "json"}:
                    continue
                if not (store.files / file["blob"]).is_file():
                    turn.setdefault("missing_assets", []).append(file["name"])
                    continue
                ref = f"{label}F{len(turn['assets']) + 1}"
                description = {"id": ref, "name": file["name"], "kind": file["kind"]}
                run = artifact_runs.get(file["artifact_id"])
                assets[ref] = {**file, "analysis": run.get("metadata") if run else None}
                if run:
                    description["run"] = run["id"]
                    if run.get("basemap"):
                        assets[ref]["basemap"] = run["basemap"]
                if file["kind"] == "png" and re.search(
                    r"(路径|轨迹|位置|区域).{0,12}示意|简化示意(?:陆地|海岸线)|概念性简化|非实测轨迹", turn["answer"]
                ):
                    assets[ref]["schematic"] = True
                if file["kind"] != "png":
                    try:
                        assets[ref]["rows"] = table(store, file)
                    except (OSError, UnicodeError, ValueError, csv.Error):
                        turn.setdefault("missing_assets", []).append(file["name"])
                        del assets[ref]
                        continue
                turn["assets"].append(description)
        turns.append(turn)
        historical_uploads.update((f"{task['id']}:upload:{index}", item)
                                  for index, item in enumerate(turn["uploads"].items()))
    return turns, assets


class SectionSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    section_id: str
    heading: str = Field(min_length=1, max_length=80)
    fact_ids: list[str]
    asset_ids: list[str] = Field(default_factory=list)
    role: Literal["result", "background"] = "result"
    related_section_ids: list[str] = Field(default_factory=list)
    paragraphs: list[list[str]] = Field(default_factory=list, description="按段分组已选择的事实 ID")


class Unanswered(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    turn_id: str
    heading: str = Field(min_length=1, max_length=80)


class ReportSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)
    sections: list[SectionSelection] = Field(min_length=1)
    unanswered: list[Unanswered] = Field(default_factory=list)


def ask_json(model, instruction, data):
    reply = model.request({"messages": [{"role": "system", "content": instruction},
                                       {"role": "user", "content": json.dumps(data, ensure_ascii=False)}],
                           "response_format": {"type": "json_object"}, "max_tokens": 3200})
    return model_json_content(reply, "报告生成")


def display(value):
    return escape(str(value)) if value is not None and value != "" else "—"


def column_label(column, metadata):
    if not metadata:
        return column
    units = metadata.get("units") or "未声明单位"
    if column == "time":
        return "时间"
    if column == "depth":
        return f"垂向坐标（{metadata.get('depth_units') or '未声明单位'}）"
    diagnostic_labels = {
        "from_time": "前期时次",
        "paired_mean_change": f"共同有效格点的面积加权变化（{units}）",
        "regional_means_difference": f"各期区域均值之差（{units}）",
        "minimum_change_value": f"最小变化值（{units}）",
        "minimum_change_latitude": "最小变化所在纬度（°）",
        "minimum_change_longitude": "最小变化所在经度（°）",
        "minimum_change_ties": "并列格点数",
        "paired_coverage": "共同有效覆盖率（0–1）",
        "cooling_fraction": "数值下降面积占共同有效面积比例（0–1）",
        "warming_fraction": "数值上升面积占共同有效面积比例（0–1）",
        "unchanged_fraction": "持平面积占共同有效面积比例（0–1）",
        "paired_area_km2": "共同有效面积（km²）",
        "cooling_area_km2": "下降面积（km²）",
        "median_cooling": f"下降区面积加权中位降幅（{units}）",
        "minimum_neighbors_valid": "有效邻格数（剔除中心格点）",
        "minimum_neighbors_cooling": "下降邻格数（剔除中心格点）",
        "exceed_area_km2": "超限面积（km²）",
        "observed_area_km2": "有效观测面积（km²）",
        "exceed_fraction": "超限面积占有效面积比例（0–1）",
        "event_target": "事件判定目标",
        "event_value": f"事件判定值（{metadata.get('event_units') or '未声明单位'}）",
        "event_threshold": f"事件判定阈值（{metadata.get('event_units') or '未声明单位'}）",
        "event_operator": "事件比较符",
        "event_status": "窗口内的事件判定",
        "event_sample_gap": "该时次的证据缺口",
        "event_evidence_gaps": "窗口内的证据缺口",
        "min_samples": "最少连续采样数",
        "min_duration_hours": "最短持续时长（小时）",
        "min_region_coverage": "最低区域有效覆盖率（0–1）",
        "event_samples": "超限采样次数",
        "event_peak": f"超限事件峰值（{metadata.get('event_units') or units}）",
        "event_duration_hours": "按采样时间边界累计的小时数",
    }
    if column in diagnostic_labels:
        return diagnostic_labels[column]
    variable, _, statistic = column.rpartition("_")
    if series := metadata.get("series", {}).get(variable):
        if statistic == "mean":
            return f"{variable} 面积加权均值（{series.get('units') or '未声明单位'}）"
        if statistic == "coverage":
            return f"{variable} 有效覆盖率（0–1）"
    if column == "A_minus_B":
        return f"A−B（{units}）"
    for prefix, region in (("A_", "A 区"), ("B_", "B 区"), ("region_", "区域")):
        if column.startswith(prefix):
            current = metadata["variable"] == "海流速度"
            labels = {"mean": f"{'平均流速大小' if current else '面积加权均值'}（{units}）",
                      "coverage": "有效覆盖率（0–1）", "u_mean": f"平均东西分量（{units}）",
                      "v_mean": f"平均南北分量（{units}）", "vector_speed": f"平均矢量大小（{units}）",
                      "direction": "平均流去向（°，正北起顺时针）"}
            suffix = column.removeprefix(prefix)
            if suffix in labels:
                return region + labels[suffix]
    return column


def render_asset(ref, file, label, store, citations):
    metadata = file.get("analysis")
    caption = [file["name"]]
    if metadata:
        dates = (metadata.get("map_dates") or metadata.get("profile_dates") or []) if file["kind"] == "png" else []
        if not dates or metadata.get("mode") == "overview":
            dates = list(dict.fromkeys([*(date for date in (metadata.get("time_start"), metadata.get("time_end")) if date), *dates]))
        caption = [metadata["variable"], "、".join(date.replace("T", " ") for date in dates)]
        if metadata.get("actual_depth") is not None:
            caption.append(f"垂向坐标 {metadata['actual_depth']:g} {metadata.get('depth_units') or '（单位未声明）'}")
        elif metadata.get("mode") == "profile":
            caption.append(f"垂向剖面（{metadata.get('depth_units') or '单位未声明'}）")
        caption.append("单位见各要素" if metadata.get("series") else metadata.get("units") or "变量单位未声明")
    if file["kind"] == "png":
        image = base64.b64encode(store.bytes(file)).decode("ascii")
        uri = f"data:image/png;base64,{image}"
        if file.get("basemap"):
            caption.append(f"底图采用 {file['basemap']}")
        if file.get("schematic"):
            caption.append("路径或位置为示意")
        body = f'<img src="{uri}" alt="{display(" · ".join(caption))}">'
    else:
        rows = file["rows"]
        if not rows:
            body = "<p>表格为空</p>"
        else:
            coordinates = {cell.index for cell in citations}
            context = {"time", "date", "from_time", "event_start", "event_end", "时间", "日期",
                       "variable", "region", "区域", "depth", "units", "depth_units"}
            columns = [i for i, key in enumerate(rows[0], 1)
                       if i in coordinates or key in context] if coordinates else list(range(1, min(10, len(rows[0])) + 1))
            header = "".join(f'<th scope="col">{display(column_label(rows[0][i-1], metadata))}</th>'
                             for i in columns)
            grid = []
            selected_rows = {cell.row for cell in citations}
            row_numbers = file.get("row_numbers", range(1, len(rows)))
            for number, record in zip(row_numbers, rows[1:]):
                if (selected_rows and number not in selected_rows) or (not selected_rows and len(grid) == 8):
                    continue
                cells = "".join(f'<td id="{ref}-r{number}-c{column}">'
                                f'{display(record[column-1] if column <= len(record) else None)}</td>'
                                for column in columns)
                grid.append(f"<tr>{cells}</tr>")
            if metadata and metadata.get("mode") == "change" and citations and len(rows) == 2:
                cells = sorted({cell.index: cell for cell in citations}.values(), key=lambda cell: cell.index)
                grid = [f'<tr><th scope="row">{display(column_label(cell.column, metadata))}</th>'
                        f'<td id="{cell.anchor}">{display(cell.shown)}</td></tr>' for cell in cells]
                header = '<th scope="col">指标</th><th scope="col">结果</th>'
            body = (f'<div class="scroll" tabindex="0" role="region" aria-label="证据表（{len(grid)} 行）">'
                    f'<table><thead><tr>{header}</tr></thead><tbody>{"".join(grid)}</tbody></table></div>')
        if file.get("blob") or file.get("supplement"):
            original = base64.b64encode(file["data"] if file.get("supplement") else store.bytes(file)).decode("ascii")
            mime = "text/csv" if file["kind"] == "csv" else "application/json"
            body += (f'<a class="original" download="{display(file["name"])}" href="data:{mime};base64,{original}">'
                     "下载原表</a>")
    download = (f'<a class="original" download="{display(file["name"])}" href="{uri}">下载原图</a>'
                if file["kind"] == "png" else "")
    legend = f'<figcaption><span>{label}</span>{display(" · ".join(caption))}{download}</figcaption>'
    content = body + legend if file["kind"] == "png" else legend + body
    return f'<figure class="asset" id="{ref}">{content}</figure>'


def prepare_sections(turns, assets):
    sections = []
    skipped = []
    for turn in turns:
        if turn["status"] != "succeeded" and not turn.get("partial_evidence"):
            continue
        listed = turn["assets"]
        figures = [item for item in listed if item["kind"] == "png"]
        datasets = [item for item in listed if item["kind"] != "png"]
        represented = {item.get("run") for item in datasets}
        for run in turn["runs"]:
            ref = run["id"]
            if ref in represented or "metadata" not in run or not (
                run["cited"] or any(item.get("run") == ref for item in figures)
            ):
                continue
            rows = run["sample"]
            columns = list(dict.fromkeys(key for row in rows for key in row if key != "row"))
            # A preview supplies individual cells. It cannot establish whole-table extrema.
            assets[ref] = {"kind": "json", "name": "计算记录", "analysis": run["metadata"],
                           "rows": [columns, *[[row.get(key) for key in columns] for row in rows]],
                           "row_numbers": [row["row"] for row in rows]}
            datasets.append({"id": ref, "run": ref, "kind": "json"})

        used_figures = set()
        emitted_runs = set()
        for item in datasets:
            ref, run = item["id"], item.get("run")
            if run and run in emitted_runs:
                continue
            file = assets[ref]
            info = file.get("analysis") or {}
            extraction = info if "row_numbers" not in file or info.get("mode") == "change" else {**info, "mode": None}
            facts, gaps = extract_facts(ref, file["rows"], extraction, file.get("row_numbers"))
            associated = [fig["id"] for fig in figures if fig.get("run") == run]
            used_figures.update(associated)
            matched = [ref, *associated]
            sections.append({"id": ref, "turn": turn, "info": info, "facts": facts, "gaps": gaps, "assets": matched,
                             "run": run})
            if run and facts:
                emitted_runs.add(run)
        for fig in figures:
            if fig["id"] in used_figures:
                continue
            ref = fig["id"]
            sections.append({"id": ref, "turn": turn, "info": assets[ref].get("analysis") or {}, "facts": [],
                             "gaps": ["现有图件可供查看，缺少可逐项核对的量化记录"], "assets": [ref]})

        # An explicit correction with a successful recomputation replaces earlier results for the same analysis.
        if re.search(r"更正|修正|重算|改用|改成|改为|重新算|重新分析", turn["goal"]):
            current = {(s["info"].get("mode"), s["info"].get("variable")) for s in sections
                       if s["turn"] is turn and s["facts"] and s["info"].get("mode")}
            previous = {}
            for section in sections:
                key = section["info"].get("mode"), section["info"].get("variable")
                if section["turn"] is not turn and key in current:
                    previous[key] = section["turn"]["id"]
            old = [s for s in sections if s["turn"] is not turn and
                   previous.get((s["info"].get("mode"), s["info"].get("variable"))) == s["turn"]["id"]]
            skipped.extend(s["turn"]["id"] for s in old)
            sections = [s for s in sections if s not in old]

    # Versioned schematic maps share a named subject. Keep its latest delivered view.
    revisions = {}
    for section in sections:
        ref = section["id"]
        file = assets[ref]
        if file.get("schematic") and len(section["assets"]) == 1:
            name = Path(file["name"]).stem.lower()
            family = re.sub(r"_(?:v\d+|schematic|real_coastline|draw_basemap)(?=_|$)", "", name)
            if family != name:
                revisions.setdefault(family, []).append(section)
    outdated = {s["id"] for group in revisions.values() for s in group[:-1]}
    sections = [s for s in sections if s["id"] not in outdated]
    if not sections:
        details = "、".join(file for turn in turns for file in turn.get("missing_assets", []))
        raise ToolError(f"缺少可读取的分析图表或计算记录。{details}", "REPORT_EVIDENCE_MISSING")
    return sections, list(dict.fromkeys(skipped))


def section_catalog(sections, assets):
    return [{
        "section_id": section["id"], "turn": section["turn"]["id"],
        "goal": section["turn"]["goal"], "delivered_summary": section["turn"]["answer"][:480],
        "mode": section["info"].get("mode"), "regions": section["info"].get("regions", []),
        "dates": [section["info"].get("time_start"), section["info"].get("time_end")],
        "facts": [{"id": fact.id, "title": fact.title,
                   "text": "".join(part.shown if isinstance(part, Cell) else part for part in fact.text)}
                  for fact in section["facts"]],
        "assets": [{"id": ref, "name": assets[ref]["name"], "kind": assets[ref]["kind"],
                    "basemap": assets[ref].get("basemap"), "schematic": assets[ref].get("schematic", False)}
                   for ref in section["assets"]],
        "gaps": section["gaps"],
    } for section in sections]


def related_sections(item, available):
    primary = available[item.section_id]
    related = []
    scope = ("variable", "units", "time_start", "time_end", "actual_depth", "depth_units", "depth_levels",
             "regions", "grid_bounds", "files", "area_method")
    for ref in item.related_section_ids:
        candidate = available.get(ref)
        if not candidate or not primary["info"].get("mode") or not candidate["info"].get("mode") or any(
                primary["info"].get(key) != candidate["info"].get(key) for key in scope):
            raise ValueError(f"{item.section_id} 的补充材料缺少可核对的一致分析范围")
        related.append(candidate)
    return [primary, *related]


def validate_selection(reply, sections, turns=(), assets=None):
    selection = ReportSelection.model_validate(reply)
    available = {section["id"]: section for section in sections}
    chosen = set()
    for item in selection.sections:
        section = available.get(item.section_id)
        sources = {item.section_id, *item.related_section_ids}
        if section is None or sources & chosen or len(sources) != len(item.related_section_ids) + 1:
            raise ValueError(f"报告章节不存在或重复 {item.section_id}")
        evidence = related_sections(item, available)
        expected = {fact.id for source in evidence for fact in source["facts"]}
        figure_ids = {ref for source in evidence for ref in source["assets"]}
        if not set(item.fact_ids) <= expected or len(item.fact_ids) != len(set(item.fact_ids)):
            raise ValueError(f"{item.section_id} 引用了其他范围的事实或重复事实")
        if not set(item.asset_ids) <= figure_ids or len(item.asset_ids) != len(set(item.asset_ids)):
            raise ValueError(f"{item.section_id} 引用了其他范围的图表或重复图表")
        if not (item.fact_ids or item.asset_ids):
            raise ValueError(f"{item.section_id} 缺少支持该问题的事实或图表")
        sequence = [ref for paragraph in item.paragraphs for ref in paragraph]
        if item.paragraphs and (any(not paragraph for paragraph in item.paragraphs)
                                or len(sequence) != len(item.fact_ids) or set(sequence) != set(item.fact_ids)):
            raise ValueError(f"{item.section_id} 的段落必须使用本节选定的事实各一次")
        if item.role == "background" and (item.fact_ids or not item.asset_ids or (
            assets is not None and any(not assets[ref].get("schematic") for ref in item.asset_ids)
        )):
            raise ValueError("背景材料须引用独立的示意图")
        if item.role == "result" and section["info"].get("mode") == "change" and not {
            fact.id for fact in section["facts"] if fact.title in {"变化范围", "局部极值"}
        } <= set(item.fact_ids):
            raise ValueError("两期变化结果须交代可核对的变化范围和局部极值")
        chosen.update(sources)
    turn_ids = {turn["id"] for turn in turns}
    if (any(item.turn_id not in turn_ids for item in selection.unanswered)
            or len({item.turn_id for item in selection.unanswered}) != len(selection.unanswered)):
        raise ValueError("待补证问题必须引用真实且不同的会话轮次")
    return selection


def requested_topic(request):
    topic = re.sub(r"请|帮我|生成|出具|整理成|汇总成|整合成|汇总为|总结成|写|导出|制作|给我|出一份|"
                   r"一份|最终|完整的|详细的|结论报告|专题报告|报告|只写|仅写|只|有关|关于|刚才的|上述|本次|这次",
                   "", request)
    return topic.strip(" 把的：:，。！!？?").removesuffix("分析").strip()


def named_topics(sections, scope):
    return {
        hint: [section for section in sections if hint in (
            section["turn"]["goal"] + " " + section["turn"]["answer"][:480]
        )]
        for hint in re.split(r"和|与|及|、|，|；|\s+", scope) if len(hint) >= 2
    }


def automatic_selection(sections, assets, title, topic, turns):
    # A named topic can retain multiple independent results. A vague request only picks the latest analysis.
    topics = named_topics(sections, topic or title)
    matches = {hint: next((s for s in reversed(group) if s["facts"]), group[-1])
               for hint, group in topics.items() if group}
    if not matches and not topic:
        latest = sections[-1]["turn"]
        matches = {None: next((s for s in reversed(sections) if s["turn"] is latest and s["facts"]), sections[-1])}
    if not matches:
        raise ToolError(f"缺少能核对报告范围「{topic}」的分析结果。请指定已完成的问题或图表。", "REPORT_EVIDENCE_MISSING")

    items = []
    for hint, section in matches.items():
        if any(item.section_id == section["id"] for item in items):
            continue
        info = section["info"]
        figure = next((ref for ref in reversed(section["assets"]) if assets[ref]["kind"] == "png"), None)
        if figure and assets[figure].get("schematic"):
            heading = f"{hint or ''}示意图"
        elif info.get("variable"):
            modes = {"change": "两期变化", "compare": "区域对比", "profile": "垂向剖面", "threshold": "超限分析"}
            heading = f"{info['variable']}{modes.get(info['mode'], '分析结果')}" if info.get("mode") else info["variable"]
        else:
            heading = hint or "已交付的分析结果"
        items.append(SectionSelection(section_id=section["id"], heading=heading[:80],
                                      fact_ids=[fact.id for fact in section["facts"]],
                                      asset_ids=[figure] if figure else ([] if section["facts"] else section["assets"][:1])))
    unanswered = {}
    if topic:
        for hint, group in topics.items():
            if not group and (turn := next((turn for turn in reversed(turns) if hint in turn["goal"]), None)):
                unanswered[turn["id"]] = Unanswered(turn_id=turn["id"], heading=hint[:80])
    return ReportSelection(title=(topic or title or "海洋数据分析专题报告")[:120],
                           sections=items, unanswered=list(unanswered.values()))


def render_fact(fact, assets):
    parts = []
    for part in fact.text:
        if isinstance(part, Cell):
            origin = f"{assets[part.source]['name']} · 数据行 {part.row} · {part.column}"
            parts.append(f'<a href="#{part.anchor}" title="{display(origin)}">{display(part.shown)}</a>')
        else:
            parts.append(escape(part))
    return "".join(parts)


def section_details(turn, info):
    calculation = info.get("calculation") or {}
    files = calculation.get("files") or info.get("files") or turn["inputs"]
    rows = []
    if files:
        rows.append(("数据文件", "、".join(dict.fromkeys(clean(name) for name in files))))
    dates = list(dict.fromkeys(date.replace("T", " ") for date in (info.get("time_start"), info.get("time_end")) if date))
    if dates:
        rows.append(("实际时次", " 至 ".join(dates)))
    for region in info.get("regions", []):
        if {"west", "east", "south", "north"} <= region.keys():
            rows.append((region.get("name") or "选区", f"经度 {region['west']}° 至 {region['east']}°，"
                         f"纬度 {region['south']}° 至 {region['north']}°"))
    if info.get("actual_depth") is not None:
        rows.append(("垂向坐标", f"{info['actual_depth']:g} {info.get('depth_units') or '（单位未声明）'}"))
    if info.get("variable"):
        rows.append(("变量", f"{info['variable']}（{info.get('units') or '单位未声明'}）"))
    return rows


def closing_statement(facts):
    summary = []
    for fact in facts:
        cells = {part.column: part.shown for part in fact.text if isinstance(part, Cell)}
        if "cooling_fraction" in cells:
            summary.append(f"共同有效面积中有 {cells['cooling_fraction']} 下降")
        if {"minimum_change_latitude", "minimum_change_longitude"} <= cells.keys() and fact.text[0] == "下降最大值为 ":
            summary.append(f"最强下降位于纬度 {float(cells['minimum_change_latitude']):.2f}°、"
                           f"经度 {float(cells['minimum_change_longitude']):.2f}°")
        if "A_minus_B" in cells and fact.title in {"两区均值差", "两区剖面最大差"}:
            value = float(cells["A_minus_B"])
            result = "A 区高于 B 区" if value > 0 else "A 区低于 B 区" if value < 0 else "两区均值相同"
            stamp = cells.get("time")
            summary.append((f"{stamp} " if stamp else "") + result)
    if summary:
        return "。".join(dict.fromkeys(summary)) + "。"
    if facts:
        return "".join(part.shown if isinstance(part, Cell) else part for part in facts[0].text)
    return "图件提供所选范围内的地理或空间信息。"


def comparison_highlight(facts, mode):
    if mode == "profile":
        return next((fact for fact in facts if fact.title == "两区剖面最大差"), None)

    def magnitude(fact):
        delta = next(part.value for part in fact.text if isinstance(part, Cell) and part.column == "A_minus_B")
        return abs(float(delta))

    return max((fact for fact in facts if fact.title == "两区均值差"), key=magnitude, default=None)


def render(store, selection, sections, assets):
    by_id = {section["id"]: section for section in sections}
    materials, methods, findings, conclusions, abstract, limits = [], [], [], [], [], []
    supplemental = []
    counters = {"图": 0, "表": 0}
    labels, citations = {}, {}
    for item in selection.sections:
        for section in related_sections(item, by_id):
            for fact in section["facts"]:
                if fact.id in item.fact_ids:
                    for part in fact.text:
                        if isinstance(part, Cell):
                            citations.setdefault(part.source, []).append(part)

    for item in sorted(selection.sections, key=lambda item: item.role != "background"):
        sections_here = related_sections(item, by_id)
        section = sections_here[0]
        turn, info = section["turn"], section["info"]
        mode = info.get("mode")
        dual_region = mode in {"compare", "profile"} and len(info.get("regions", [])) == 2
        facts = {fact.id: fact for source in sections_here for fact in source["facts"]}
        selected_facts = [facts[ref] for ref in item.fact_ids]
        required = [part.source for fact in selected_facts for part in fact.text if isinstance(part, Cell)]
        selected = list(dict.fromkeys([*item.asset_ids, *required]))
        heading = display(item.heading)
        result_id = f"result-{item.section_id}"
        link = f'<a href="#{result_id}">{heading}</a>'
        rows = list(dict.fromkeys(row for source in sections_here
                                 for row in section_details(source["turn"], source["info"])))
        if rows:
            cells = "".join(f'<tr><th scope="row">{display(key)}</th><td>{display(value)}</td></tr>' for key, value in rows)
            materials.append(f'<table class="scope-table"><caption>{heading} · 数据范围</caption><tbody>{cells}</tbody></table>')
        method = (info.get("calculation") or {}).get("method")
        procedure = [value for value in (method, info.get("area_method")) if value]
        if mode == "change":
            procedure.append("变化量为后期减前期。面积比例使用两期共同有效格点面积，覆盖率使用选区格点总面积。")
        if dual_region:
            procedure.append("区域差值为 A 区均值减 B 区均值。有效覆盖率为各区有效格点面积占本区所选格点总面积。")
        if any(assets[ref].get("supplement") for ref in selected):
            procedure.append("按原文件版本及原选区复算。下降区中位降幅按格点面积加权。邻域仅统计窗口内除极值中心外的有效格点。")
        if procedure:
            methods.append(f"<p><strong>{heading}</strong>。{display('。'.join(s.rstrip('。') for s in procedure))}。</p>")

        rendered = []
        for ref in selected:
            file = assets[ref]
            kind = "图" if file["kind"] == "png" else "表"
            if ref not in labels:
                counters[kind] += 1
                labels[ref] = f"{kind} {counters[kind]}"
                if file.get("supplement"):
                    supplemental.append({**{k: file[k] for k in ("name", "kind", "mime", "data")},
                                         "artifact_id": ref, "size": len(file["data"])})
                artifact = render_asset(ref, file, labels[ref], store, citations.get(ref, []))
            else:
                artifact = ""
            figure_link = f'<a href="#{ref}">{labels[ref]}</a>'
            if file.get("schematic"):
                text = "用于定位典型路径及图中标示的地理位置。"
            elif kind == "图" and (file.get("analysis") or {}).get("mode") == "change":
                text = "展示前期、后期和后期减前期。前两幅共用色标，差值色标以零为中心，任一期缺测处在差值图中留空。"
            elif kind == "图" and (file.get("analysis") or {}).get("mode") == "profile":
                text = "展示各层的区域剖面，供对照差值最大层与相邻深度的表现。"
            elif kind == "图" and (file.get("analysis") or {}).get("mode") == "compare":
                text = "展示区域比较随时次的变化，差值口径见图题及方法。"
            elif kind == "图":
                text = "展示该小节的图形结果。"
            elif file.get("supplement"):
                text = "逐项列出按原口径复算的面积、典型降幅或极值邻域统计。"
            else:
                text = "列出支持本节判断的原表指标，可下载完整记录复核。"
            rendered.append(f"<p>{figure_link}{text}</p>{artifact}")

        schematic = any(assets[ref].get("schematic") for ref in selected)
        if schematic:
            limits.append(f"{item.heading}。示意位置用于说明地理关系。要判断实际轨迹、时次间变化或降温成因，需要同期流场或观测诊断。")
        else:
            limits.extend(reason.rstrip("。") + "。" for source in sections_here for reason in source["gaps"])
        if info and not info.get("units") and not info.get("series"):
            limits.append(f"{item.heading}。文件未声明变量单位，变化强度按文件原始数值表达。")
        if dual_region and selected_facts:
            limits.append("区域差值适用于所列共同观测时次和层位。判断距平需要同期气候基准，估计长期趋势需要多年可比序列。")
        if mode == "change":
            limits.append(f"{item.heading}。结果描述已比较的两个时次，持续性和成因需要更长序列或过程诊断。")
            titles = {fact.title for fact in selected_facts}
            if {"变化范围", "下降区典型降幅", "共同格点平均变化"} <= titles:
                limits.append("下降面积比例反映影响范围。下降区中位降幅反映下降格点的典型强度，"
                              "共同格点平均变化还计入上升及持平格点。三项统计应结合解读。")

        if item.role == "background":
            materials.append(f'<article id="{result_id}"><h3>{heading}</h3>{"".join(rendered)}</article>')
            continue
        paragraphs = item.paragraphs or [[fact.id] for fact in selected_facts]
        body = "".join(f"<p>{''.join(render_fact(facts[ref], assets) for ref in paragraph)}</p>" for paragraph in paragraphs)
        findings.append(f'<article class="finding" id="{result_id}"><h3>{heading}</h3>{body}{"".join(rendered)}</article>')
        if mode == "change" and selected_facts:
            interval = " 至 ".join(dict.fromkeys(date.split("T")[0] for date in
                                   (info.get("time_start"), info.get("time_end")) if date))
            metrics = {fact.title: fact for fact in reversed(selected_facts)}
            context = display(f"{interval} 的 {info['variable']} 两期变化。")
            abstract.append(context + "".join(render_fact(metrics[label], assets) for label in
                            ("变化范围", "共同格点平均变化") if label in metrics))
        elif mode in {"compare", "profile"} and (highlight := comparison_highlight(selected_facts, mode)):
            context = "在可核对的共同时次中，绝对差最大的记录如下。" if mode == "compare" and sum(
                fact.title == "两区均值差" for fact in section["facts"]
            ) > 1 else ""
            abstract.append(link + "。" + context + render_fact(highlight, assets))
        else:
            abstract.append(link + "。")
        conclusion = closing_statement(selected_facts)
        conclusions.append(f"<li>{link}。{display(conclusion)}</li>")

    for item in selection.unanswered:
        conclusions.append(f"<li><strong>{display(item.heading)}</strong>。缺少可核对的分析证据。</li>")
    scope = list(dict.fromkeys([item.heading for item in selection.sections if item.role == "result"]
                               + [item.heading for item in selection.unanswered]))
    limit_list = "".join(f"<li>{display(limit)}</li>" for limit in dict.fromkeys(limits))
    sources = [f'<li><a href="#{ref}">{label} · {display(assets[ref]["name"])}</a></li>' for ref, label in labels.items()]
    html = Template(REPORT_TEMPLATE.read_text(encoding="utf-8")).substitute(
        title=display(clean(selection.title)), scope=display("、".join(scope)),
        abstract=" ".join(abstract[:3]) or "正文按研究问题呈现现有图件和可核对的资料。",
        materials="".join(materials), methods="".join(methods) or "<p>处理口径见正文图表与附件。</p>",
        limitations=f'<ul class="sources">{limit_list}</ul>' if limits else "<p>结论适用于正文所列数据和时次。</p>",
        findings="".join(findings), sources="".join(sources), conclusions="".join(conclusions),
    ).encode("utf-8")
    return html, supplemental


def generate(store, conversation_id, report_id, state, model):
    partial_task_id = state.get("report_evidence_task")
    turns, assets = snapshot(store, conversation_id, report_id, partial_task_id=partial_task_id)
    if partial_task_id:
        turns = [turn for turn in turns if turn["task_id"] == partial_task_id]
    sections, _ = prepare_sections(turns, assets)
    instruction = report_instructions()
    title = state.get("report_topic") or ""
    request = clean(state["goal"])
    clarification = state["answers"][-1]["answer"] if state["answers"] else ""
    delegated = re.search(DELEGATED, clarification or request)
    topic = "" if delegated or partial_task_id else requested_topic(clarification or request)
    named = named_topics(sections, topic or title)
    identified = bool(named) and all(named.values())
    if delegated:
        latest_turn = sections[-1]["turn"]
        sections = [section for section in sections if section["turn"] is latest_turn]
    elif identified:
        matching_turns = {s["turn"]["id"] for group in named.values() for s in group}
        sections = [s for s in sections if s["turn"]["id"] in matching_turns]
    for section in sections:
        recover_change(store, section, assets)
    data = {"conversation": [{key: turn[key] for key in ("id", "goal", "status", "clarifications")}
                             for turn in turns],
            "evidence": section_catalog(sections, assets), "conversation_title": title,
            "request": request, "clarification": state["answers"],
            "delegated": bool(delegated), "schema": ReportSelection.model_json_schema()}
    sections_by_id = {section["id"]: section for section in sections}
    selection = None
    error = ""
    notice = None
    for attempt in range(2):
        try:
            reply = ask_json(model, instruction, data if not attempt else {**data, "validation_error": error})
            if (reply.get("question") and not state["answers"] and not delegated and not identified
                    and len({s["turn"]["id"] for s in sections}) > 1):
                question = reply["question"]
                if not isinstance(question, str) or not question.strip() or len(question) > 240:
                    raise ValueError("请用一句话询问需要选择的报告专题")
                return {**state, "status": "waiting_input", "question": {"id": uuid4().hex, "text": question.strip()}}
            candidate = validate_selection(reply, sections, turns, assets)
            chosen_turns = {section["turn"]["id"] for item in candidate.sections
                            for section in related_sections(item, sections_by_id)}
            if identified and any(not any(s["turn"]["id"] in chosen_turns for s in group) for group in named.values()):
                raise ValueError("请为每个已确定的专题选择对应证据")
            selection = candidate
            break
        except ToolError as exc:
            error = str(exc)
            notice = model_error_state(error, exc.code, {**(exc.details or {}), "attempts": attempt + 1})
        except ValueError as exc:
            error = str(exc).splitlines()[0]
            notice = error_state("模型返回的报告编排未通过证据或格式校验。", "INVALID_REPORT_SELECTION",
                                 "report", {"attempts": attempt + 1})
    selection_mode = "model" if selection else "automatic"
    if selection is None:
        selection = automatic_selection(sections, assets, "" if delegated else title, topic, turns)
    if identified:
        in_scope = {turn["id"] for turn in turns if any(hint in turn["goal"] for hint in named)}
        selection.unanswered = [item for item in selection.unanswered if item.turn_id in in_scope]
    parallel = re.search(r"分别|并列|各自", clarification or request)
    if any(item.fact_ids for item in selection.sections):
        for item in selection.sections:
            if item.asset_ids and not item.fact_ids and all(assets[ref].get("schematic") for ref in item.asset_ids):
                item.role = "result" if parallel else "background"
    for item in selection.sections:
        section = sections_by_id[item.section_id]
        mode = section["info"].get("mode")
        if mode == "compare" and (highlight := comparison_highlight(section["facts"], mode)):
            if highlight.id not in item.fact_ids:
                item.fact_ids.insert(0, highlight.id)
                if item.paragraphs:
                    item.paragraphs.insert(0, [highlight.id])
        elif mode == "change" and item.fact_ids:
            important = {"变化范围", "局部极值", "共同格点平均变化", "实际覆盖面积", "下降区典型降幅", "极值邻域"}
            missing = [fact.id for fact in section["facts"] if fact.title in important and fact.id not in item.fact_ids]
            item.fact_ids.extend(missing)
            if item.paragraphs:
                item.paragraphs.extend([ref] for ref in missing)
        else:
            continue
        if not any(assets[ref]["kind"] == "png" for ref in item.asset_ids):
            figure = next((ref for ref in section["assets"] if assets[ref]["kind"] == "png"), None)
            if figure:
                item.asset_ids.append(figure)
    if all(item.role == "background" for item in selection.sections):
        for item in selection.sections:
            item.role = "result"
    html, supplemental = render(store, selection, sections, assets)
    return {**state, "status": "succeeded", "answer": selection.title, "report_selection": selection_mode,
            **({"report_notice": notice} if selection_mode == "automatic" and notice else {}),
            "artifacts": [{"name": "海洋数据分析结论报告.html", "kind": "html", "mime": "text/html",
                           "artifact_id": "report-html", "data": html, "size": len(html)}, *supplemental]}
