"""Extract report statements and their original cells from delivered analysis."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import chain
import math
import operator
from typing import Callable


EVENT_OPERATORS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}
EVENT_TARGETS = {"point": "指定格点", "region_mean": "区域均值", "exceed_area_km2": "超限面积",
                 "exceed_fraction": "超限面积占有效面积的比例"}


@dataclass(frozen=True)
class Cell:
    source: str
    row: int
    column: str
    index: int
    value: str
    shown: str

    @property
    def anchor(self):
        return f"{self.source}-r{self.row}-c{self.index}"


@dataclass(frozen=True)
class Fact:
    id: str
    title: str
    text: tuple[str | Cell, ...]


def number(value):
    try:
        result = float(value)
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) else None


def verified_threshold_events(rows, metadata):
    target = metadata.get("event_target")
    status = metadata.get("event_status")
    compare = EVENT_OPERATORS.get(metadata.get("event_operator"))
    limit, minimum = (number(metadata.get(key)) for key in ("event_threshold", "min_samples"))
    if (not rows or status not in {"occurred", "not_occurred"} or target not in EVENT_TARGETS or
            compare is None or limit is None or not minimum or minimum < 1):
        return None
    try:
        ordered = sorted((datetime.fromisoformat(record["time"]), index) for index, record in rows.items())
    except (KeyError, TypeError, ValueError):
        return None
    stamp_index = {stamp: position for position, (stamp, _) in enumerate(ordered)}
    if len(stamp_index) != len(rows):
        return None
    coverage_limit = number(metadata.get("min_region_coverage"))
    minimum_duration = number(metadata.get("min_duration_hours"))
    cadence = number(metadata.get("cadence_hours"))
    flags, events = [], []
    for position, (_, index) in enumerate(ordered):
        record = rows[index]
        measured = number(record.get("event_value"))
        coverage = number(record.get("region_coverage"))
        expected = None if measured is None or (coverage_limit is not None and
                                                 (coverage is None or coverage < coverage_limit)) else compare(measured, limit)
        flag = record.get("event_exceeds")
        parsed = "" if flag is None else str(flag).lower()
        if (parsed != ("" if expected is None else str(expected).lower()) or
                (target != "point" and measured != number(record.get(target))) or
                record.get("event_status") != status or record.get("event_target") != target or
                record.get("event_operator") != metadata.get("event_operator") or
                (record.get("event_units") or None) != metadata.get("event_units") or
                number(record.get("event_threshold")) != limit or number(record.get("min_samples")) != minimum or
                number(record.get("min_region_coverage")) != coverage_limit or
                number(record.get("min_duration_hours")) != minimum_duration):
            return None
        flags.append(expected)
        if record.get("event_number") in (None, ""):
            continue
        samples = number(record.get("event_samples"))
        duration = number(record.get("event_duration_hours"))
        try:
            first = stamp_index[datetime.fromisoformat(record["event_start"])]
        except (KeyError, TypeError, ValueError):
            return None
        stamps = [stamp for stamp, _ in ordered[first:position + 1]]
        if (not stamps or (events and first <= events[-1][0]) or record.get("event_end") != record["time"] or
                number(record["event_number"]) != len(events) + 1 or samples != len(stamps) or samples < minimum or
                not all(flags[first:position + 1]) or
                (minimum_duration is not None and (duration is None or duration < minimum_duration)) or
                any(cadence is None or not math.isclose((b - a) / timedelta(hours=1), cadence)
                    for a, b in zip(stamps, stamps[1:]))):
            return None
        extreme = max if metadata["event_operator"] in {">", ">="} else min
        peak = extreme((rows[index] for _, index in ordered[first:position + 1]),
                       key=lambda sample: number(sample["event_value"]))
        if (number(record.get("event_peak")) != number(peak["event_value"]) or
                record.get("event_peak_time") != peak["time"]):
            return None
        events.append((position, index))
    if (len(events) != number(metadata.get("event_count")) or
            (status == "occurred") != bool(events) or
            (status == "not_occurred" and (None in flags or metadata.get("event_evidence_gaps")))):
        return None
    return [index for _, index in ordered], [index for _, index in events], flags.count(True)


def extract_facts(source, table, metadata, row_numbers=None):
    """Row numbers count data rows, including rows omitted from a run's preview."""
    if not table or len(table[0]) != len(set(table[0])):
        return [], ["表头缺失或重复"]
    header, *records = table
    columns = {name: index + 1 for index, name in enumerate(header)}
    rows = {index: dict(zip(header, row)) for index, row in zip(row_numbers or range(1, len(table)), records)}
    facts, gaps = [], []
    mode = metadata.get("mode")

    def value(row, key):
        return number(rows[row].get(key))

    def cell(row, key, format_value: Callable[[float], str] | None = None):
        raw = rows[row].get(key)
        if raw in ("", None):
            return "缺测"
        numeric = number(raw)
        shown = str(raw)
        if key in {"time", "from_time", "event_start", "event_end"}:
            shown = shown.replace("T", " ", 1)
        elif numeric is not None:
            shown = format_value(numeric) if format_value else f"{numeric:.8g}"
        return Cell(source, row, key, columns[key], str(raw), shown)

    def percent(row, key):
        fraction = value(row, key)
        return cell(row, key, lambda x: f"{x:.2%}") if fraction is not None and 0 <= fraction <= 1 else "缺测"

    def unit(row, key="units"):
        declared = rows[row].get(key) if key in columns else metadata.get(key)
        return f" {declared}" if declared else "（单位未声明）"

    def add(key, title, *parts):
        facts.append(Fact(f"{source}-{key}", title, parts))

    def when(row):
        return cell(row, "time") if rows[row].get("time") else str(metadata.get("time_start") or "时次未声明")

    def layer(row):
        if rows[row].get("depth") not in (None, ""):
            return ("，垂向坐标 ", cell(row, "depth"), unit(row, "depth_units"))
        if metadata.get("actual_depth") is not None:
            return (f"，垂向坐标 {metadata['actual_depth']}{unit(row, 'depth_units')}",)
        return ()

    def variable(row):
        return str(rows[row].get("variable") or metadata.get("variable") or "")

    if mode == "change":
        for row in rows:
            if not rows[row].get("from_time") or not rows[row].get("time") or any(
                value(row, key) is None for key in ("minimum_change_value", "minimum_change_latitude",
                                                  "minimum_change_longitude", "cooling_fraction", "paired_coverage")
            ):
                gaps.append("两期变化缺少共同有效格点的极值、坐标或面积统计")
                continue
            lower = value(row, "minimum_change_value") < 0
            label = "下降最大值" if lower else "最小变化值"
            ties = ("，并列格点数 ", cell(row, "minimum_change_ties")) if value(row, "minimum_change_ties") is not None else ()
            cooling = value(row, "cooling_fraction")
            coverage = value(row, "paired_coverage")
            if not (0 <= cooling <= 1 and 0 < coverage <= 1):
                gaps.append("两期面积比例超出有效范围")
                continue
            comparison = "，覆盖两期共同有效区域的一半以上" if cooling > .5 else ""
            if cooling == 0:
                comparison = "，共同有效区域内没有下降格点"
            add(f"change-{row}", "变化范围", "下降面积占两期共同有效格点面积的 ", percent(row, "cooling_fraction"),
                comparison, "。共同有效格点覆盖率为 ", percent(row, "paired_coverage"),
                "，覆盖率以所选格点总面积为分母。")
            add(f"extreme-{row}", "局部极值", f"{label}为 ", cell(row, "minimum_change_value"), unit(row),
                "，位于纬度 ", cell(row, "minimum_change_latitude"), "°、经度 ", cell(row, "minimum_change_longitude"),
                "°", *ties, "。")
            if value(row, "paired_mean_change") is not None:
                add(f"mean-{row}", "共同格点平均变化", "在同一批有效格点上，面积加权平均变化为 ",
                    cell(row, "paired_mean_change"), unit(row), "。")
            if all(value(row, key) is not None and 0 <= value(row, key) <= 1
                   for key in ("warming_fraction", "unchanged_fraction")) and math.isclose(
                       cooling + value(row, "warming_fraction") + value(row, "unchanged_fraction"), 1):
                add(f"distribution-{row}", "上升与持平范围", "上升和持平面积分别占共同有效面积的 ",
                    percent(row, "warming_fraction"), " 和 ", percent(row, "unchanged_fraction"), "。")
            area, declining = value(row, "paired_area_km2"), value(row, "cooling_area_km2")
            if area is not None and area > 0 and declining is not None and 0 <= declining <= area and math.isclose(
                    declining / area, cooling, abs_tol=1e-10):
                add(f"absolute-area-{row}", "实际覆盖面积", "共同有效面积为 ", cell(row, "paired_area_km2"),
                    " km²，其中下降面积为 ", cell(row, "cooling_area_km2"), " km²。")
            if cooling > 0 and (median := value(row, "median_cooling")) is not None and 0 < median <= -value(row, "minimum_change_value"):
                add(f"median-{row}", "下降区典型降幅", "在下降格点内部，按面积加权得到的中位降幅为 ",
                    cell(row, "median_cooling"), unit(row), "，降幅以正值表示。")
            observed, neighbors = value(row, "minimum_neighbors_valid"), value(row, "minimum_neighbors_cooling")
            if lower and observed is not None and neighbors is not None and 0 <= neighbors <= observed <= 8 and (
                    observed.is_integer() and neighbors.is_integer()):
                add(f"neighbors-{row}", "极值邻域", "在所列极值格点周围，以三乘三窗口检查邻格并剔除中心点。",
                    "其中有效邻格 ", cell(row, "minimum_neighbors_valid"), " 个，下降邻格 ",
                    cell(row, "minimum_neighbors_cooling"), " 个，反映该极值的局部邻域变化。")
    elif mode in {"profile", "compare"} and ("A_minus_B" in columns or len(metadata.get("regions", [])) == 2):
        groups = {}
        for row, record in rows.items():
            groups.setdefault((record.get("time"), variable(row)), []).append(row)
        for (stamp, name), indices in sorted(groups.items(), key=lambda item: (str(item[0][0]), item[0][1])):
            needed = ("A_minus_B", "A_coverage", "B_coverage")
            if mode == "profile":
                needed = ("depth", *needed)
            valid = [r for r in indices if stamp and name and all(value(r, key) is not None for key in
                     needed) and
                     all(0 < value(r, key) <= 1 for key in ("A_coverage", "B_coverage"))]
            if not valid:
                gaps.append(f"{stamp or '所选时次'} 的 {name} 缺少两区可比的差值或覆盖率")
                continue
            row = max(valid, key=lambda r: abs(value(r, "A_minus_B")))
            delta = value(row, "A_minus_B")
            direction = "A 区高于 B 区" if delta > 0 else "A 区低于 B 区" if delta < 0 else "两区均值相同"
            detail = " 绝对差最大层" if mode == "profile" else " 区域对比"
            add(f"{mode}-{row}", "两区剖面最大差" if mode == "profile" else "两区均值差", when(row), f" 的 {name}{detail}", *layer(row),
                "。带符号的 A−B 为 ", cell(row, "A_minus_B"), unit(row), f"，{direction}。"
                "A、B 区的有效覆盖率分别为 ", percent(row, "A_coverage"), " 和 ", percent(row, "B_coverage"), "。")
            if mode == "profile":
                ordered = sorted((r for r in indices if value(r, "depth") is not None), key=lambda r: value(r, "depth"))
                index = ordered.index(row)
                adjacent = ordered[max(index - 1, 0):index] + ordered[index + 1:index + 2]
                for neighbor in adjacent:
                    if neighbor in valid:
                        add(f"profile-neighbor-{neighbor}-{row}", "最大差相邻层",
                            "相邻垂向坐标 ", cell(neighbor, "depth"), unit(neighbor, "depth_units"),
                            " 的 A−B 为 ", cell(neighbor, "A_minus_B"), unit(neighbor), "。")
    elif mode == "threshold":
        valid = []
        for row, record in rows.items():
            area, denominator, fraction = (value(row, key) for key in
                                            ("exceed_area_km2", "observed_area_km2", "exceed_fraction"))
            if area is not None and denominator and fraction is not None and 0 <= area <= denominator \
                    and math.isclose(area / denominator, fraction, rel_tol=1e-8, abs_tol=1e-10):
                valid.append(row)
        setup = {(rows[row].get("operator"), value(row, "threshold")) for row in valid}
        if valid and len(setup) == 1 and next(iter(setup))[0] in {">", ">=", "<", "<="} and next(iter(setup))[1] is not None:
            row = max(valid, key=lambda r: value(r, "exceed_area_km2"))
            add(f"area-{row}", "最大超限面积", f"{variable(row)} {rows[row]['operator']} ", cell(row, "threshold"),
                f" {metadata['threshold_units']}" if metadata.get("threshold_units") else "（原始数值）",
                "。在具有有效面积记录的时次中，", when(row), " 的超限面积最大，为 ", cell(row, "exceed_area_km2"),
                " km²，占该时次有效观测面积 ", percent(row, "exceed_fraction"),
                "（分母 ", cell(row, "observed_area_km2"), " km²）", *layer(row), "。")
            if len(valid) < len(rows):
                gaps.append("部分时次缺少一致的超限面积、有效面积和比例")
        else:
            gaps.append("缺少口径一致的超限面积、阈值或有效面积分母")
        if status := metadata.get("event_status"):
            evidence_gaps = metadata.get("event_evidence_gaps", [])
            if status == "indeterminate":
                gaps.append("超限事件判定证据不足" + ("。" + "；".join(evidence_gaps) if evidence_gaps else ""))
                return facts, gaps
            verified = verified_threshold_events(rows, metadata)
            if verified is None:
                gaps.append("事件结果与表内判据或连续采样记录不一致")
                return facts, gaps
            ordered, events, exceeded = verified
            metric = metadata["event_target"]
            target = EVENT_TARGETS[metric]
            title = "范围超限事件" if metric.startswith("exceed_") else f"{target}超限事件"
            first = ordered[0]
            limit = (percent(first, "event_threshold"),) if metric == "exceed_fraction" else (
                cell(first, "event_threshold"), unit(first, "event_units"))
            criterion = (f"{target} {metadata['event_operator']} ", *limit, "，最少连续采样数为 ", cell(first, "min_samples"))
            if number(metadata.get("min_region_coverage")) is not None:
                criterion += ("，最低区域有效覆盖率为 ", percent(first, "min_region_coverage"))
            if number(metadata.get("min_duration_hours")) is not None:
                criterion += ("，最短持续时长为 ", cell(first, "min_duration_hours"), " 小时")
            if status == "not_occurred":
                add("event-none", title, when(ordered[0]), " 至 ", when(ordered[-1]),
                    f" 的所选观测中有 {exceeded} 个超限采样，合格事件数为 0。判据为 ", *criterion, "。")
            for row in events:
                event = rows[row]
                boundaries = [label for key, label in (("event_left_censored", "起点"), ("event_right_censored", "终点"))
                              if str(event.get(key)).lower() == "true"]
                duration = ("，时间边界支持的持续时长为 ", cell(row, "event_duration_hours"), " 小时") \
                    if value(row, "event_duration_hours") is not None else ()
                peak = (percent(row, "event_peak"),) if metric == "exceed_fraction" else (
                    cell(row, "event_peak"), unit(row, "event_units"))
                add(f"event-{row}", title, cell(row, "event_start"), " 至 ", cell(row, "event_end"),
                    f" 发生{title}，含 ", cell(row, "event_samples"), " 个采样，极值为 ", *peak, *duration,
                    f"。{'和'.join(boundaries)}以分析窗口为限" if boundaries else "", "。判据为 ", *criterion, "。")
            if evidence_gaps:
                gaps.append("其他时段仍有证据缺口。" + "；".join(evidence_gaps))
            return facts, gaps
        target = "指定格点" if metadata.get("event_point") is not None else "区域均值"
        observed = sorted((r for r in rows if value(r, "event_value") is not None), key=lambda r: rows[r].get("time") or "")
        events = [r for r in observed if value(r, "event_number") is not None]
        flags = [str(rows[r].get("event_exceeds")).lower() for r in observed]
        consistent = bool(observed) and len({(rows[r].get("operator"), value(r, "threshold")) for r in observed}) == 1
        for row, flag in zip(observed, flags):
            compare = EVENT_OPERATORS.get(rows[row].get("operator"))
            threshold = value(row, "threshold")
            if not compare or threshold is None or not rows[row].get("time") or flag != str(
                compare(value(row, "event_value"), threshold)
            ).lower():
                consistent = False
        if consistent and all(flag == "false" for flag in flags) and not events:
            add(f"event-{observed[0]}", f"{target}超限事件", when(observed[0]), " 至 ", when(observed[-1]),
                f" 的 {len(observed)} 次有效观测中，{target}均未达到超限条件，事件数为 0。")
        elif consistent and events and sum(value(r, "event_samples") or 0 for r in events) == flags.count("true") and all(
            rows[r].get("event_start") and rows[r].get("event_end") and value(r, "event_samples") for r in events
        ):
            cadence = metadata.get("cadence_hours")
            for row in events:
                duration = ("，有采样时间边界支持的累计时长为 ", cell(row, "event_duration_hours"), " 小时") \
                    if value(row, "event_duration_hours") is not None else ()
                add(f"event-{row}", f"{target}超限事件", cell(row, "event_start"), " 至 ", cell(row, "event_end"),
                    f" 的{target}事件包含 ", cell(row, "event_samples"), " 个采样",
                    f"（预期间隔 {cadence:g} 小时）" if number(cadence) is not None else "",
                    *duration, "。")
        else:
            gaps.append(f"缺少可判定连续超限的{target}记录")
    else:
        # Generic tables can support cell-level statements, without guessing a statistic or unit.
        context = [key for key in ("time", "date", "时间", "日期", "variable", "region", "区域", "depth") if key in columns]
        recognized = {"温度", "盐度", "声速", "流速", "temperature", "salinity", "thetao", "so",
                      "A_minus_B", "region_mean", "A_mean", "B_mean", "value"}
        metrics = [key for key in header if key in recognized or (mode and key.endswith(("_mean", "_coverage")))]
        if not context:
            metrics = []
        for key in metrics:
            available = [r for r in rows if value(r, key) is not None]
            for row in dict.fromkeys(available[:1] + available[-1:]):
                locations = [(f"{column} ", cell(row, column), " ") for column in context
                             if rows[row].get(column) not in (None, "")]
                measured = percent(row, key) if key.endswith("_coverage") and mode else cell(row, key)
                suffix = "" if key.endswith("_coverage") else unit(row)
                add(f"cell-{row}-{columns[key]}", "原表记录", *chain.from_iterable(locations),
                    f"中的 {key} 为 ", measured, suffix, "。")
    if not facts and not gaps:
        gaps.append("缺少含时次或空间范围及明确统计列的数值记录")
    return facts, gaps
