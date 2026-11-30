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
                          event_duration_hours=duration, event_left_censored=first == 0,
                          event_right_censored=last == len(rows) - 1)
    return count


def threshold_statistics(captures, rows, weights, latitude, longitude, region, setup, recipe, data, discrete_dates):
    if setup["units"] and setup["units"] != recipe["units"] and not (
        setup["units_confirmed"] and recipe["units"] is None
    ):
        raise ValueError("阈值单位须与文件单位一致。请核实单位并换算阈值，或明确按原始数值比较")
    grids = np.stack([grid for _, grid, _ in captures])
    valid = np.isfinite(grids)
    compare = THRESHOLD_OPERATORS[setup["operator"]]
    value = setup["value"]
    if setup["percentile"] is not None and valid.any():
        areas = np.broadcast_to(weights, grids.shape)
        value = weighted_quantile(grids[valid], areas[valid], setup["percentile"] / 100)
    exceeded = valid & compare(grids, value) if value is not None else np.zeros_like(valid)
    point = None
    if setup["point"]:
        x, y = setup["point"]
        if region and not (region["south"] <= y <= region["north"] and
                           (x - region["west"]) % 360 <= (region["east"] - region["west"]) % 360):
            raise ValueError("事件点超出所选区域")
        aligned_x = (x - longitude.min()) % 360 + longitude.min()
        if not region and (not latitude.min() <= y <= latitude.max() or (
            len(longitude) < 2 or edges(longitude)[-1] - edges(longitude)[0] < 359.999
        ) and not longitude.min() <= aligned_x <= longitude.max()):
            raise ValueError("事件点超出网格覆盖")
        iy = int(np.argmin(abs(latitude - y)))
        ix = int(np.argmin(abs((longitude - x + 180) % 360 - 180)))
        if weights[iy, ix] == 0:
            raise ValueError("事件点的最近网格中心超出选区")
        point = [float(longitude[ix]), float(latitude[iy])]
    gate = setup.get("area_gate")
    event_target = "point" if point is not None else "region_mean"
    event_units = setup["units"] or recipe["units"]
    if gate:
        event_target, event_units = ("exceed_area_km2", "km²") if gate["metric"] == "area_km2" else ("exceed_fraction", "1")
    rule = {"event_target": event_target, "event_units": event_units,
            "event_operator": gate["operator"] if gate else setup["operator"],
            "event_threshold": gate["value"] if gate else value,
            "min_region_coverage": setup.get("min_region_coverage"), "min_samples": setup.get("min_samples", 1),
            "min_duration_hours": setup.get("min_duration_hours")}
    for index, row in enumerate(rows):
        observed_area = weights[valid[index]].sum()
        area = weights[exceeded[index]].sum()
        row.update(threshold=value, operator=setup["operator"], **rule,
                   observed_area_km2=float(observed_area / 1e6),
                   exceed_area_km2=float(area / 1e6) if observed_area else None,
                   exceed_fraction=float(area / observed_area) if observed_area else None)
        target = grids[index, iy, ix] if point is not None else row[event_target]
        row["event_value"] = float(target) if target is not None and np.isfinite(target) else None
        reason = None
        if value is None:
            reason = "样本分位数缺少有效基准样本"
        elif row["event_value"] is None:
            reason = "事件目标缺少有效观测"
        elif rule["min_region_coverage"] is not None and row["region_coverage"] < rule["min_region_coverage"]:
            reason = "区域有效覆盖率低于门槛"
        row["event_sample_gap"] = reason

    interval = sampling_interval(data["available_times"] or [stamp for stamp, _, _ in captures], setup["cadence_hours"])
    gaps = {"请求日期缺少采样"} if data["missing_dates"] else set()
    count = mark_events(rows, rule, interval, data["windows"], discrete_dates, gaps)
    status = "occurred" if count else "indeterminate" if gaps else "not_occurred"
    for row in rows:
        row.update(event_status=status, event_evidence_gaps="；".join(sorted(gaps)) or None)
    observed = valid.sum(axis=0)
    frequency = np.divide(exceeded.sum(axis=0), observed, where=observed > 0,
                          out=np.full(weights.shape, np.nan))
    details = {**rule, "threshold": value, "operator": setup["operator"], "sample_percentile": setup["percentile"],
               "threshold_units": setup["units"], "units_confirmed": setup["units_confirmed"],
               "percentile_method": "所有所选有效格点×时次按格点面积加权" if setup["percentile"] else None,
               "event_point": point, "event_count": count, "event_status": status,
               "event_evidence_gaps": sorted(gaps), "event_missing_dates": data["missing_dates"],
               "cadence_hours": interval.total_seconds() / 3600 if interval is not None else None}
    return details, frequency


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
