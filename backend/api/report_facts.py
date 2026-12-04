"""Extract report statements and their original cells from delivered analysis."""
from dataclasses import dataclass, replace
from itertools import chain
import csv
import io
import json
import math
import re
from datetime import date
from typing import Callable


import pandas as pd

from backend.react_agent.event_rules import THRESHOLD_OPERATORS as EVENT_OPERATORS, mark_events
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
    if (not rows or status not in {"occurred", "not_occurred"} or target not in EVENT_TARGETS
            or compare is None or limit is None or not minimum or minimum < 1 or not minimum.is_integer()
            or metadata.get("time_count", len(rows)) != len(rows)):
        return None
    try:
        ordered = sorted((pd.Timestamp(record["time"]), index) for index, record in rows.items())
        if any(pd.isna(stamp) for stamp, _ in ordered) or len({stamp for stamp, _ in ordered}) != len(rows):
            return None
        cadence = number(metadata.get("cadence_hours"))
        interval = pd.to_timedelta(cadence, unit="h") if cadence is not None else None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    coverage_limit = number(metadata.get("min_region_coverage"))
    minimum_duration = number(metadata.get("min_duration_hours"))
    replay, bounds = [], {}
    has_windows = all({"sample_window_start", "sample_window_end"} <= record.keys() for record in rows.values())
    for stamp, index in ordered:
        record = rows[index]
        measured = number(record.get("event_value"))
        coverage = number(record.get("region_coverage"))
        unavailable = measured is None or (coverage_limit is not None and (coverage is None or coverage < coverage_limit))
        if record.get("event_sample_gap") and not unavailable:
            return None
        gap = (record.get("event_sample_gap") or "事件目标缺少有效观测或覆盖不足") if unavailable else None
        expected = None if gap else compare(measured, limit)
        flag = record.get("event_exceeds")
        if (str(flag).lower() if flag is not None else "") != ("" if expected is None else str(expected).lower()):
            return None
        if ((target != "point" and measured != number(record.get(target))) or record.get("event_status") != status
                or record.get("event_target") != target or record.get("event_operator") != metadata.get("event_operator")
                or (record.get("event_units") or None) != metadata.get("event_units")
                or number(record.get("event_threshold")) != limit or number(record.get("min_samples")) != minimum
                or number(record.get("min_region_coverage")) != coverage_limit
                or number(record.get("min_duration_hours")) != minimum_duration):
            return None
        replay.append({"time": record["time"], "event_value": measured, "event_sample_gap": gap})
        left, right = (record.get(key) for key in ("sample_window_start", "sample_window_end"))
        if left or right:
            try:
                left, right = pd.Timestamp(left), pd.Timestamp(right)
                if not left <= stamp <= right or left >= right:
                    return None
            except (ValueError, TypeError):
                return None
            bounds[stamp] = (left, right)

    rule = {"event_operator": metadata["event_operator"], "event_threshold": limit,
            "min_samples": int(minimum), "min_duration_hours": minimum_duration}
    gaps = {"请求日期缺少采样"} if metadata.get("event_missing_dates") else set()
    count = mark_events(replay, rule, interval, bounds, metadata.get("discrete_dates", False), gaps)
    if (count != number(metadata.get("event_count")) or (status == "occurred") != bool(count)
            or (status == "not_occurred" and (gaps or metadata.get("event_evidence_gaps")))):
        return None
    events = []
    for (_, index), computed in zip(ordered, replay):
        record = rows[index]
        if any(number(record.get(key)) != computed[key] for key in (
            "event_number", "event_samples", "event_peak", "event_duration_hours"
        )):
            return None
        if any((record.get(key) or None) != computed[key] for key in ("event_start", "event_end", "event_peak_time")):
            return None
        if has_windows and any(
            ("" if record.get(key) is None else str(record[key]).lower())
            != ("" if computed[key] is None else str(computed[key]).lower())
            for key in ("event_left_censored", "event_right_censored")
        ):
            return None
        if computed["event_number"] is not None:
            events.append(index)
    return [index for _, index in ordered], events, sum(row["event_exceeds"] is True for row in replay)


def daily_temperature_facts(source, header, rows, metadata, cell, series=None):
    """Recognize comparable daily temperatures while keeping original column offsets."""
    keys = ("A_mean", "B_mean", "A_minus_B")
    tagged = [f"{key}_degC" for key in keys]
    if any(name.startswith(("A_mean_", "B_mean_", "A_minus_B_")) for name in header):
        if not all(any(h.startswith(key + "_") for h in header) for key in keys):
            return None
        if metadata.get("units") not in (None, "", "degC", "°C", "℃") or not all(name in header for name in tagged) or any(
                sum(h == key or h.startswith(key + "_") for h in header) != 1 for key in keys):
            return [], ["两区均值与差值的单位或列义无法一致确认。"]
        a, b, diff = tagged
    elif metadata.get("mode") == "compare" and metadata.get("units") in {"degC", "°C", "℃"} and set(keys) <= set(header):
        a, b, diff = keys
    else:
        return None
    stamp = "date" if "date" in header else "time"
    if not {stamp, "A_coverage", "B_coverage"} <= set(header):
        return [], ["逐日对比缺少日期或两区有效覆盖率。"]
    if metadata.get("series"):
        return None
    days, valid, facts, gaps = set(), [], [], []
    floor = number(metadata.get("min_valid_area_fraction"))
    for row, record in rows.items():
        try:
            raw = str(record[stamp])
            day = date.fromisoformat(raw.removesuffix("T00:00:00"))
        except (ValueError, KeyError):
            return [], ["日期列不能确认为逐日记录。"]
        if day in days:
            return [], ["同一日期存在多条记录，无法确认逐日对比口径。"]
        days.add(day)
        ac, bc = (number(record.get(key)) for key in ("A_coverage", "B_coverage"))
        if any(c is None or not 0 <= c <= 1 for c in (ac, bc)):
            gaps.append(f"{day} 的有效覆盖率无法核实。")
            continue
        if not all(key in record for key in (a, b, diff)):
            gaps.append(f"{day} 的均值或差值列缺失。")
            continue
        delta = number(record.get(diff))
        if delta is None and record.get(diff) in ("", None):
            # Only use a scripted cutoff when the note agrees with the actual coverage cell.
            note = re.fullmatch(r"blank: ([AB]) coverage ([0-9.]+) < ([0-9.]+)", str(record.get("note", "")))
            local_floor = floor
            if note and number(note[2]) == (ac if note[1] == "A" else bc):
                local_floor = floor if floor is not None else number(note[3])
            low = [k for k,c in (("A", ac), ("B", bc)) if local_floor is not None and c < local_floor <= 1]
            if low:
                coverage = []
                for key in low:
                    coverage.extend((f"{key} 区有效覆盖率为 ", cell(row, key + "_coverage", lambda v: f"{v:.2%}".replace(".00%", "%")), "，"))
                facts.append(Fact(f"{source}-gap-{row}", "覆盖不足", (
                    cell(row, stamp), "，", *coverage, f"低于 {local_floor:.2%} 门槛，当日温差留空。".replace(".00%", "%"))))
            else:
                gaps.append(f"{day} 的原表没有差值，无法比较。")
            continue
        av, bv = number(record.get(a)), number(record.get(b))
        if (None in (av, bv, delta) or min(ac, bc) <= 0 or (floor is not None and min(ac, bc) < floor)
                or not math.isclose(av - bv, delta, abs_tol=1e-8, rel_tol=1e-8)):
            gaps.append(f"{day} 的均值、覆盖率和差值未通过核对。")
            continue
        valid.append((day, row, delta))
        if series is not None:
            series.append((day.isoformat(), av, bv))
    if not valid:
        return facts, gaps
    if series is not None:
        plottable = {point[0] for point in series}
        series.extend((day.isoformat(), None, None) for day in days if day.isoformat() not in plottable)
    valid.sort()
    lo, hi = min(valid, key=lambda x: abs(x[2])), max(valid, key=lambda x: abs(x[2]))
    deltas = [entry[2] for entry in valid]
    if min(deltas) > 0 or max(deltas) < 0:
        warmer = "A" if min(deltas) > 0 else "B"
        direction = warmer + (" 区均较暖" if len(valid) > 1 else " 区较暖")
    elif min(deltas) < 0 < max(deltas):
        direction = "两区温差方向发生反转"
    elif min(deltas) == max(deltas) == 0:
        direction = "两区均温相同"
    else:
        direction = "部分日期两区均温持平"

    def magnitude(r):
        return cell(r, diff, lambda v: f"{abs(v):.8g}")

    interval = (magnitude(lo[1]),) if abs(lo[2]) == abs(hi[2]) else (magnitude(lo[1]), "–", magnitude(hi[1]))
    headline = (f"{len(valid)} 个可比较日，{direction}，温差为 ", *interval, " °C")
    facts.insert(0, Fact(source + "-daily", "逐日温差", headline))
    # Describe up to two intervals around the largest gap. Dates stay explicit across missing days.
    index = valid.index(hi)
    start = max(0, min(index - 2, len(valid) - 3))
    window = valid[start:start + 3]
    day_format = "%Y年%m月%d日" if window[0][0].year != window[-1][0].year else "%m月%d日"

    def date_cell(day, row):
        shown = day.strftime(day_format).replace("月0", "月").lstrip("0")
        return replace(cell(row, stamp), shown=shown)

    def movement(old, new, key):
        left, right = number(rows[old][key]), number(rows[new][key])
        if left == right:
            return ("仍为 ", cell(new, key), " °C")
        return ("从 ", cell(old, key), " 升至 " if right > left else " 降至 ", cell(new, key), " °C")

    day, row, first = window[0]
    detail = [date_cell(day, row), "，"]
    if first:
        detail.extend(("A 区比 B 区暖 " if first > 0 else "B 区比 A 区暖 ", magnitude(row), " °C。"))
    else:
        detail.extend(("两区均温相同，都是 ", cell(row, a), " °C。"))
    for (old_day, old, before), (new_day, new, after) in zip(window, window[1:]):
        detail.extend((date_cell(new_day, new), "，"))
        if (new_day - old_day).days > 1:
            detail.extend(("与 ", date_cell(old_day, old), " 的记录相比，"))
        detail.extend(("A 区", *movement(old, new, a), "，B 区", *movement(old, new, b), "，"))
        if before * after < 0:
            detail.append("转为 A 区较暖，相差 " if after > 0 else "转为 B 区较暖，相差 ")
        elif abs(after) > abs(before):
            detail.append("两区温差扩大到 ")
        elif abs(after) < abs(before):
            detail.append("两区温差缩小到 ")
        else:
            detail.append("两区温差仍为 ")
        detail.extend((magnitude(new), " °C。"))
    facts.insert(1, Fact(source + "-sequence", "温差变化", tuple(detail)))
    return facts, gaps


def extract_facts(source, table, metadata, row_numbers=None, *, full=False, daily_series=None):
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

    if row_numbers is None and (mode is None or full and mode == "compare"):
        daily = daily_temperature_facts(source, header, rows, metadata, cell, daily_series)
        if daily is not None:
            return daily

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
                reasons = list(dict.fromkeys(rows[r]["comparison_gap"] for r in indices if rows[r].get("comparison_gap")))
                detail = "、".join(reasons) or "缺少两区可比的差值或覆盖率"
                gaps.append(f"{stamp or '所选时次'} 的 {name}：{detail}")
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
        gaps.append(f"旧版{target}超限记录缺少可复核的事件判据及连续采样证据")
    else:
        # Generic tables can support cell-level statements, without guessing a statistic or unit.
        context = [key for key in ("time", "date", "时间", "日期", "variable", "region", "区域", "depth") if key in columns]
        recognized = {"温度", "盐度", "声速", "流速", "temperature", "salinity", "thetao", "so",
                      "A_minus_B", "region_mean", "area_weighted_mean", "A_mean", "B_mean", "value"}
        metrics = [key for key in header if key in recognized or key.startswith(("area_weighted_mean_", "difference_")) and not key.endswith("_unit")
                   or (mode and key.endswith(("_mean", "_coverage")))]
        if not context:
            metrics = []
        for key in metrics:
            available = [r for r in rows if value(r, key) is not None]
            for row in dict.fromkeys(available[:1] + available[-1:]):
                locations = [(f"{column} ", cell(row, column), " ") for column in context
                             if rows[row].get(column) not in (None, "")]
                measured = percent(row, key) if key.endswith("_coverage") and mode else cell(row, key)
                unit_key = ("difference_unit" if key.startswith("difference_") and "difference_unit" in columns
                            else "unit" if "unit" in columns else "units")
                suffix = "" if key.endswith("_coverage") else unit(row, unit_key)
                add(f"cell-{row}-{columns[key]}", "原表记录", *chain.from_iterable(locations),
                    f"中的 {key} 为 ", measured, suffix, "。")
    if not facts and not gaps:
        gaps.append("缺少含时次或空间范围及明确统计列的数值记录")
    return facts, gaps


def source_table(payload, kind):
    data = payload.decode("utf-8-sig")
    if kind == "csv":
        return list(csv.reader(io.StringIO(data)))
    value = json.loads(data)
    rows = value.get("rows") if isinstance(value, dict) else value
    if isinstance(rows, list) and rows and all(isinstance(row, dict) for row in rows):
        keys = list(dict.fromkeys(key for row in rows for key in row))
        return [keys, *[[row.get(key) for key in keys] for row in rows]]
    return [["JSON"], [json.dumps(value, ensure_ascii=False)]]

def check_weighted_means(file):
    """Positive valid area and a missing area-weighted mean cannot describe the same sample."""
    if file["kind"] != "csv":
        return
    for row in csv.DictReader(io.StringIO(file["data"].decode("utf-8-sig"))):
        if not any((number(row.get(key)) or 0) > 0 for key in ("valid_area_fraction", "coverage_fraction", "region_coverage")):
            continue
        for key, raw in row.items():
            if key and (key in {"region_mean", "area_weighted_mean"} or key.startswith("area_weighted_mean_")) and number(raw) is None:
                raise ValueError(f"有效面积大于零，但 {key} 缺少有限均值，请检查缺测值掩膜和加权分母。")


def chat_evidence(file, metadata):
    """Render the same verified facts as reports, keeping original coordinates and raw values."""
    if file["kind"] not in {"csv", "json"} or not file.get("data"):
        return []
    try:
        rows = source_table(file["data"], file["kind"])
        facts, _ = extract_facts(file["artifact_id"], rows, metadata)
    except (ValueError, UnicodeError, csv.Error, KeyError, TypeError, IndexError):
        return []
    items = []
    for fact in facts[:8]:
        cells = [p for p in fact.text if isinstance(p, Cell)]
        if cells:
            items.append({"id": fact.id, "artifact_id": file["artifact_id"],
                          "statement": "".join(p.shown if isinstance(p, Cell) else p for p in fact.text),
                          "cells": [{"row": c.row, "column": c.column, "index": c.index, "value": c.value}
                                    for c in cells]})
    return items
