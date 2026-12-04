"""Continuous event rules shared by grid analysis and report verification."""

import operator

import numpy as np
import pandas as pd


THRESHOLD_OPERATORS = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}


def sampling_interval(times, hours):
    if hours is not None:
        interval = pd.to_timedelta(hours, unit="h")
        if interval <= pd.Timedelta(0):
            raise ValueError("采样间隔小于时间坐标可表示的精度")
        return interval
    if len(times) < 3:
        return None
    interval = times[1] - times[0]
    return interval if all(b - a == interval for a, b in zip(times, times[1:])) else None


def mark_events(rows, rule, interval, bounds, discrete_dates, gaps):
    compare = THRESHOLD_OPERATORS[rule["event_operator"]]
    candidates, active = [], []
    previous = None
    for index, row in enumerate(rows):
        stamp = pd.Timestamp(row["time"])
        if row["event_sample_gap"]:
            gaps.add(row["event_sample_gap"])
        exceeds = None if row["event_sample_gap"] else compare(row["event_value"], rule["event_threshold"])
        row.update(event_exceeds=exceeds, event_number=None,
                   event_start=None, event_end=None, event_samples=None, event_peak=None,
                   event_peak_time=None, event_duration_hours=None, event_left_censored=None,
                   event_right_censored=None)
        excluded = previous is not None and discrete_dates and (stamp.date() - previous.date()).days > 1
        adjacent = previous is not None and not excluded and interval is not None and stamp - previous == interval
        if previous is not None and not excluded and interval is not None and not adjacent:
            gaps.add("部分采样间隔与预期间隔不符")
        if active and (not exceeds or not adjacent):
            candidates.append(active)
            active = []
        if exceeds:
            active.append((index, stamp))
        previous = stamp
    if active:
        candidates.append(active)

    min_duration = rule["min_duration_hours"]
    if interval is None and (rule["min_samples"] > 1 or (min_duration is not None and len(rows) > 1)):
        gaps.add("无法确认采样间隔")
    def boundary(position, neighbor):
        if not 0 <= neighbor < len(rows):
            return True
        before, after = sorted((pd.Timestamp(rows[position]["time"]), pd.Timestamp(rows[neighbor]["time"])))
        return (rows[neighbor]["event_exceeds"] is None or interval is None or after - before != interval
                or (discrete_dates and (after.date() - before.date()).days > 1))

    count = 0
    peak_function = max if rule["event_operator"] in {">", ">="} else min
    for candidate in candidates:
        if len(candidate) < rule["min_samples"]:
            continue
        windows = [bounds.get(stamp) for _, stamp in candidate]
        duration = ((windows[-1][1] - windows[0][0]).total_seconds() / 3600
                    if all(windows) and all(a[1] == b[0] for a, b in zip(windows, windows[1:])) else None)
        if min_duration is not None:
            if duration is None:
                gaps.add("超限段缺少连续有效的时间边界")
                continue
            if duration < min_duration:
                continue
        first, last = candidate[0][0], candidate[-1][0]
        peak = peak_function((rows[index] for index, _ in candidate), key=lambda row: row["event_value"])
        count += 1
        rows[last].update(event_number=count, event_start=rows[first]["time"], event_end=rows[last]["time"],
                          event_samples=len(candidate), event_peak=peak["event_value"], event_peak_time=peak["time"],
                          event_duration_hours=duration, event_left_censored=boundary(first, first - 1),
                          event_right_censored=boundary(last, last + 1))
    return count


def time_windows(data):
    bounds = data.time.attrs.get("bounds")
    if not bounds or bounds not in data:
        return {}
    array = data[bounds]
    axes = [dim for dim in array.dims if dim != "time"]
    if len(axes) != 1 or "time" not in array.dims or array.sizes[axes[0]] != 2:
        return {}
    values = array.transpose("time", *axes).values
    if not np.issubdtype(values.dtype, np.datetime64):
        return {}
    result = {}
    for stamp, (left, right) in zip(data.time.values, values):
        if left <= stamp <= right and left < right:
            result[pd.Timestamp(stamp)] = (pd.Timestamp(left), pd.Timestamp(right))
    return result
