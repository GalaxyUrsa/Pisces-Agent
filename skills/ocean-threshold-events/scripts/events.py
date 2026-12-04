import numpy as np
import pandas as pd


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
        window = data["windows"].get(captures[index][0])
        row["sample_window_start"], row["sample_window_end"] = (
            (window[0].isoformat(), window[1].isoformat()) if window else (None, None)
        )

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
               "discrete_dates": discrete_dates,
               "cadence_hours": interval.total_seconds() / 3600 if interval is not None else None}
    return details, frequency
