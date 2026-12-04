import re
from itertools import groupby

import numpy as np
import pandas as pd

EARTH_RADIUS_M = 6_371_000
CHANGE_STATISTICS_VERSION = "paired-area-v1"


def cell_areas(data, array, latitude, longitude):
    measure = re.search(r"\barea:\s*(\S+)", array.attrs.get("cell_measures", ""))
    name = measure[1] if measure else next((name for name, value in data.data_vars.items()
                                            if value.attrs.get("standard_name") == "cell_area"), None)
    if name is None and "areacello" in data:
        name = "areacello"
    if name is None:
        lat_edges = edges(latitude, (-90, 90))
        lon_edges = edges(longitude)
        return (EARTH_RADIUS_M**2
                * np.outer(np.diff(np.sin(np.deg2rad(lat_edges))), np.diff(np.deg2rad(lon_edges)))), "球面格边界推算"
    if name not in data or set(data[name].dims) != {"latitude", "longitude"}:
        raise ValueError(f"格点面积 {name} 须为对齐的一维经纬网静态面积")
    area = data[name].sel(latitude=latitude, longitude=longitude).transpose("latitude", "longitude")
    unit = str(area.attrs.get("units", "")).lower().replace(" ", "").replace("^", "").replace("²", "2")
    if unit not in {"m2", "km2"}:
        raise ValueError(f"格点面积 {name} 须声明 m² 或 km²")
    if not np.isfinite(area.values).all() or np.any(area.values <= 0):
        raise ValueError(f"格点面积 {name} 须包含所有格点（含缺测处）的正面积")
    return area.values * (1e6 if unit == "km2" else 1), name


def weighted_quantile(values, weights, fraction):
    order = np.argsort(values)
    cumulative = np.cumsum(weights[order])
    index = min(np.searchsorted(cumulative, fraction * cumulative[-1]), len(order) - 1)
    return float(values[order[index]])


def grid_extreme(grid, latitude, longitude, select, prefix):
    valid = np.isfinite(grid)
    if not valid.any():
        return {f"{prefix}_{key}": None for key in ("value", "latitude", "longitude", "ties")}
    value = select(grid[valid])
    locations = np.argwhere(valid & (grid == value))
    y, x = locations[0]
    return {f"{prefix}_value": float(value), f"{prefix}_latitude": float(latitude[y]),
            f"{prefix}_longitude": float(longitude[x]), f"{prefix}_ties": len(locations)}


def map_statistics(grid, weights, latitude, longitude):
    valid = np.isfinite(grid)
    quantiles = {f"area_p{p}": weighted_quantile(grid[valid], weights[valid], p / 100) if valid.any() else None
                 for p in (10, 50, 90)}
    return {**quantiles, **grid_extreme(grid, latitude, longitude, np.nanmin, "minimum"),
            **grid_extreme(grid, latitude, longitude, np.nanmax, "maximum")}


def time_differences(rows, columns):
    for previous, row in zip([None, *rows[:-1]], rows):
        hours = (pd.Timestamp(row["time"]) - pd.Timestamp(previous["time"])).total_seconds() / 3600 if previous else None
        row["interval_hours"] = hours
        for column in columns:
            start, end = previous[column] if previous else None, row[column]
            delta = end - start if start is not None and end is not None else None
            row[f"{column}_change"] = delta
            row[f"{column}_change_per_day"] = delta * 24 / hours if delta is not None else None
            if column == "A_minus_B":
                row["gap_magnitude_change"] = abs(end) - abs(start) if delta is not None else None


def change_statistics(captures, weights, latitude, longitude, rows):
    if len(captures) != 2:
        raise ValueError("变化图需要恰好两个实际时次")
    (start, first, _), (end, last, _) = captures
    with np.errstate(invalid="ignore", over="ignore"):
        delta = last - first
    delta = np.where(np.isfinite(delta), delta, np.nan)
    valid = np.isfinite(delta)
    area = weights[valid].sum()
    declines = delta < 0
    declining_area = weights[declines].sum()
    minimum = grid_extreme(delta, latitude, longitude, np.nanmin, "minimum_change")
    neighbors_observed = neighbors_declining = None
    if declines.any():
        y, x = np.argwhere(delta == minimum["minimum_change_value"])[0]
        neighborhood = delta[max(0, y - 1):y + 2, max(0, x - 1):x + 2]
        neighbors_observed = int(np.isfinite(neighborhood).sum()) - 1
        neighbors_declining = int((neighborhood < 0).sum()) - 1
    mean, coverage = summarize(delta, weights)
    before, after = (row["region_mean"] for row in rows)
    record = {"time": end.isoformat(), "from_time": start.isoformat(), "difference_direction": "B−A",
              "initial_region_mean": before, "final_region_mean": after,
              "regional_means_difference": after - before if before is not None and after is not None else None,
              "paired_mean_change": mean, "paired_coverage": coverage,
              "cooling_fraction": float(declining_area / area) if area else None,
              "warming_fraction": float(weights[delta > 0].sum() / area) if area else None,
              "unchanged_fraction": float(weights[delta == 0].sum() / area) if area else None,
              "paired_area_km2": float(area / 1e6) if area else None,
              "cooling_area_km2": float(declining_area / 1e6) if area else None,
              "median_cooling": weighted_quantile(-delta[declines], weights[declines], .5) if declines.any() else None,
              "minimum_neighbors_valid": neighbors_observed, "minimum_neighbors_cooling": neighbors_declining,
              "change_statistics_version": CHANGE_STATISTICS_VERSION,
              **minimum,
              **grid_extreme(delta, latitude, longitude, np.nanmax, "maximum_change")}
    return [record], delta


def profile_extrema(rows):
    result = []
    for (stamp, variable), group in groupby(enumerate(rows, 1), key=lambda pair: (
        pair[1]["time"], pair[1].get("variable"))):
        records = [(index, row) for index, row in group if row.get("A_minus_B") is not None]
        index, row = max(records, key=lambda pair: abs(pair[1]["A_minus_B"])) if records else (None, {})
        result.append({"time": stamp, "variable": variable, "row": index, **{
            column: row.get(column) for column in ("depth", "A_minus_B", "A_coverage", "B_coverage")}})
    return result


def plot_diagnostics(mode, details, captures, grid, section, layers, recipe, destination):
    import matplotlib.pyplot as plt

    levels, depth_units, positive = layers
    unit = recipe["units"] or "文件未声明单位"
    if mode == "section":
        fixed, along = section
        axis = details["section_axis"]
        shown = captures if len(captures) <= 4 else [captures[0], captures[-1]]
        scale = np.concatenate([data[np.isfinite(data)] for _, data, _ in shown])
        figure, panels = plt.subplots(1, len(shown), squeeze=False,
                                     figsize=(5.2 * len(shown), 4.2), layout="constrained")
        for panel, (stamp, values, _) in zip(panels[0], shown):
            mesh = panel.pcolormesh(along, levels, values, shading="auto", cmap="viridis",
                                    vmin=scale.min() if scale.size else 0, vmax=scale.max() if scale.size else 1)
            panel.set(title=stamp.isoformat(sep=" ", timespec="minutes"),
                      xlabel="经度 (°)" if axis == "latitude" else "纬度 (°)",
                      ylabel=f"垂向坐标（{depth_units or '未声明单位'}）")
            if positive != "up":
                panel.invert_yaxis()
        figure.colorbar(mesh, ax=list(panels[0]), label=unit)
        figure.suptitle(f"{details['variable']} · {'纬度' if axis == 'latitude' else '经度'} {fixed:g}°")
    else:
        latitude, longitude, _ = grid
        longitude, order = map_longitudes(longitude, details.get("map_west"))
        if mode == "change":
            (before, first, _), (after, last, _) = captures
            baseline = np.concatenate([field[np.isfinite(field)] for field in (first, last)])
            difference = details["field"]
            absolute = abs(difference[np.isfinite(difference)])
            size = max(absolute.max(), 1e-12) if absolute.size else 1
            low, high = (baseline.min(), baseline.max()) if baseline.size else (0, 1)
            images = [("A · " + before.isoformat(sep=" ", timespec="minutes"), first, "viridis", low, high),
                      ("B · " + after.isoformat(sep=" ", timespec="minutes"), last, "viridis", low, high),
                      ("差值 B−A（后期减前期）", difference, "RdBu_r", -size, size)]
        else:
            images = [("超限次数 / 有效观测次数", details["field"], "viridis", 0, 1)]
        figure, panels = plt.subplots(1, len(images), squeeze=False,
                                     figsize=(5.1 * len(images), 4.3), layout="constrained")
        meshes = []
        for panel, (title, values, cmap, low, high) in zip(panels[0], images):
            meshes.append(panel.pcolormesh(longitude, latitude, np.ma.masked_invalid(values[..., order]), shading="auto",
                                           cmap=cmap, vmin=low, vmax=high))
            panel.set(title=title, xlabel="经度 (°)", ylabel="纬度 (°)")
            draw_basemap(panel)
        if mode == "change":
            figure.colorbar(meshes[0], ax=list(panels[0][:2]), label=unit)
            figure.colorbar(meshes[-1], ax=panels[0][-1], label=unit)
            if absolute.size and np.nanmin(difference) < 0:
                y, x = np.argwhere(difference == np.nanmin(difference))[0]
                panels[0][-1].scatter(longitude[np.flatnonzero(order == x)[0]], latitude[y], marker="x", color="#242424",
                                      zorder=5, label="最强下降格点")
                panels[0][-1].legend(loc="lower right", fontsize="small")
            if not absolute.size:
                panels[0][-1].text(.5, .5, "两期没有共同有效格点", transform=panels[0][-1].transAxes, ha="center")
        else:
            figure.colorbar(meshes[0], ax=panels[0][0], label="观测频次（比例）")
        layer = "" if levels[0] is None else f" · 层位 {levels[0]:g} {depth_units or '（未声明单位）'}"
        figure.suptitle(details["variable"] + layer)
    figure.savefig(destination, dpi=140)
    plt.close(figure)
