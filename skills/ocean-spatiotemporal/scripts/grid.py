import json
import hashlib
import re
from contextlib import ExitStack
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr


OCEAN_VARIABLES = (
    ("thetao", "sea_water_potential_temperature", "sea_water_temperature"),
    ("so", "sea_water_practical_salinity", "sea_water_absolute_salinity", "sea_water_salinity"),
    ("uo", "eastward_sea_water_velocity"),
    ("vo", "northward_sea_water_velocity"),
    ("sound_speed", "speed_of_sound_in_sea_water"),
)


def edges(values, bounds=None):
    values = np.asarray(values, dtype=float)
    if len(values) < 2 or not np.all(np.diff(values) > 0):
        raise ValueError("经纬度轴须各含至少两个唯一坐标")
    middle = (values[1:] + values[:-1]) / 2
    result = np.r_[2 * values[0] - middle[0], middle, 2 * values[-1] - middle[-1]]
    return np.clip(result, *bounds) if bounds else result


def summarize(values, weights):
    valid = np.isfinite(values)
    area = weights[valid].sum()
    mean = float(np.sum(values[valid] * weights[valid]) / area) if area else None
    return mean, float(area / weights.sum())


def normalize_axes(data):
    aliases = {short: full for short, full in (("lat", "latitude"), ("lon", "longitude"))
               if short in data.coords and full not in data.coords}
    if aliases:
        data = data.rename(aliases)
    for axis in ("latitude", "longitude", "time"):
        if axis not in data.coords or data[axis].dims != (axis,):
            raise ValueError(f"需要一维 {axis} 坐标")
    if not data.sizes["time"] or not np.issubdtype(data.time.dtype, np.datetime64):
        raise ValueError("需要可解码的非空时间坐标")
    return data


def describe(name, data):
    return {
        "file": name, "shape": dict(data.sizes),
        "variables": {k: v.attrs.get("units") for k, v in data.data_vars.items()},
        "variable_metadata": {name: {"dimensions": list(var.dims), **{
            key: str(var.attrs[key]) for key in ("standard_name", "long_name", "reference_pressure", "cell_methods")
            if key in var.attrs
        }} for name, var in data.data_vars.items()},
        "axes": {k: [float(data[k].min()), float(data[k].max()), data[k].attrs.get("units")]
                 for k in ("latitude", "longitude", "depth") if k in data.coords},
        "time": [str(data.time.min().values), str(data.time.max().values)],
        "depth_positive": data.depth.attrs.get("positive") if "depth" in data.coords else None,
    }


def region_mask(latitude, longitude, region):
    if region is None:
        return np.ones((len(latitude), len(longitude)), dtype=bool)
    west, east, south, north = (region[k] for k in ("west", "east", "south", "north"))
    if south < latitude[0] or north > latitude[-1]:
        raise ValueError(f"区域纬度超出覆盖 {latitude[0]} 至 {latitude[-1]}")
    lat_mask = (latitude >= south) & (latitude <= north)
    # Compare on the dataset's longitude convention, including dateline crossings.
    distance = (longitude - west) % 360
    width = (east - west) % 360 or 360
    lon_mask = distance <= width
    native_west = (west - longitude[0]) % 360 + longitude[0]
    longitude_edges = edges(longitude)
    global_grid = longitude_edges[-1] - longitude_edges[0] >= 359.999
    if not global_grid and (native_west > longitude[-1] or native_west + width > longitude[-1] + 1e-8):
        raise ValueError(f"区域经度超出覆盖 {longitude[0]} 至 {longitude[-1]}")
    if not lat_mask.any() or not lon_mask.any():
        raise ValueError("区域内没有网格中心")
    return np.outer(lat_mask, lon_mask)


def level_selection(array, options, recipe):
    depth = options["depth"]
    profile = options["mode"] in {"profile", "section"}
    if "depth" not in array.dims:
        if profile or depth is not None:
            raise ValueError("变量没有深度维度")
        return [None], None, None
    coordinate = array.depth
    declared = coordinate.attrs.get("units") or recipe.get("coordinate_units")
    positive = coordinate.attrs.get("positive") or recipe.get("depth_positive")
    levels = np.asarray(coordinate.values, dtype=float)
    if coordinate.dims != ("depth",) or not len(levels) or not np.isfinite(levels).all() or len(set(levels)) != len(levels):
        raise ValueError("需要有效且唯一的一维深度坐标")
    if profile:
        requested = options.get("profile_depths", [])
        if requested:
            actual = [level_selection(array, {**options, "mode": "map", "depth": target}, recipe)[0][0]
                      for target in requested]
            if len(set(actual)) != len(requested):
                raise ValueError("指定的层位匹配到同一网格层")
        else:
            actual = levels.tolist()
        return sorted(actual, reverse=positive == "up"), declared, positive
    if depth is not None:
        if not declared and not options["depth_coordinate_confirmed"]:
            raise ValueError("深度坐标未声明单位，请确认目标深度对应的文件坐标值")
        if not levels.min() <= depth <= levels.max():
            raise ValueError(f"目标层超出深度覆盖 {levels.min()} 至 {levels.max()}")
        target = min(levels, key=lambda value: (abs(value - depth), -value))
    else:
        target = levels.max() if positive == "up" else levels.min()
    return [float(target)], declared, positive


def select_values(array, index, levels, dimensions):
    if "time" in array.dims:
        array = array.isel(time=index)
    if "depth" in array.dims:
        array = array.sel(depth=levels if "depth" in dimensions else levels[0])
    return array.transpose(*(dim for dim in dimensions if dim in array.dims))


def fields(arrays, index, levels, dimensions, recipe, scales, kind):
    if kind not in {"current", "sound_speed"}:
        return select_values(arrays[0], index, levels, dimensions).values, ()
    values = [select_values(array, index, levels, dimensions) for array in arrays]
    if kind == "current":
        u, v = (array.values * scale for array, scale in zip(values, scales))
        valid = np.isfinite(u) & np.isfinite(v)
        return np.where(valid, np.hypot(u, v), np.nan), (np.where(valid, u, np.nan), np.where(valid, v, np.nan))
    temperature, salinity, vertical = values
    pressure = vertical.broadcast_like(temperature).transpose(*dimensions)
    latitude = temperature.latitude.broadcast_like(temperature).transpose(*dimensions)
    longitude = temperature.longitude.broadcast_like(temperature).transpose(*dimensions)
    return sound_field(temperature.values, salinity.values, pressure.values,
                       latitude.values, longitude.values, recipe), ()


def collect(datasets, options):
    mode = options["mode"]
    profile = mode in {"profile", "section"}
    kind = "current" if options.get("current") else "sound_speed" if options.get("sound_speed") else "variable"
    region_list = options["regions"] or [None]
    compare = len(region_list) == 2
    rows, maps, seen, available = [], [], set(), set()
    captures, windows, available_times = [], {}, set()
    area_grid = area_method = capture_grid = section_line = None
    axes = layers = recipe_used = None
    declared_daily = True
    sample_hours, cell_methods = [], set()
    dimensions = ("depth", "latitude", "longitude") if profile else ("latitude", "longitude")
    map_mode = mode in {"map", "overview"} and "png" in options["formats"]
    map_limit = 2 if options["mode"] == "overview" else 4
    for data in datasets:
        if kind == "current":
            arrays, recipe, scales = prepare_current(data, options["current"])
        elif kind == "sound_speed":
            arrays, recipe, scales = prepare_sound(data, options["sound_speed"])
            if not options["sound_speed"].get("pressure"):
                recipe["coordinate_units"] = recipe["vertical_units"]
        else:
            variable = options["variable"]
            if variable not in data.data_vars:
                raise ValueError(f"文件中没有变量 {variable}，可用变量：{list(data.data_vars)}")
            array = data[variable]
            recipe = {"method": "直接读取文件变量", "variables": [variable],
                      "standard_name": array.attrs.get("standard_name") or None,
                      "long_name": array.attrs.get("long_name") or None,
                      "units": array.attrs.get("units") or None}
            arrays, scales = (array,), ()
        if recipe_used is not None and recipe != recipe_used:
            raise ValueError("文件变量的物理口径或单位不一致，须先核对")
        recipe_used = recipe
        array = arrays[0]
        layers_here = level_selection(array, options, recipe)
        if layers is not None and layers_here != layers:
            raise ValueError("各文件的实际层位、坐标单位或正方向不一致")
        layers = layers_here
        levels, layer_units, positive = layers
        expected = {"latitude", "longitude", "time"}
        if "depth" in array.dims:
            expected.add("depth")
        if set(array.dims) != expected:
            raise ValueError("首版支持含 time 及一维 latitude/longitude 的变量")
        sort_axes = ["latitude", "longitude"]
        arrays = tuple(item.sortby([axis for axis in sort_axes if axis in item.dims])
                       if any(axis in item.dims for axis in sort_axes) else item for item in arrays)
        array = arrays[0]
        lat, lon = array.latitude.values, array.longitude.values
        if axes is not None and (not np.array_equal(lat, axes[0]) or not np.array_equal(lon, axes[1])):
            raise ValueError("文件的经纬度网格不一致，须先确认如何对齐")
        axes = (lat, lon)
        if lat[0] < -90 or lat[-1] > 90 or lon[-1] - lon[0] >= 360:
            raise ValueError("数据经纬度超出有效范围或包含重复经线")
        weights, method = cell_areas(data, array, lat, lon)
        if area_grid is not None and (area_method != method or not np.array_equal(area_grid, weights)):
            raise ValueError("文件的格点面积不一致")
        area_grid, area_method = weights, method
        selections = [region_mask(lat, lon, region) for region in region_list]
        if options.get("split_latitude"):
            middle = region_list[0]["north"]
            selections[1] &= lat[:, None] > middle
            if not selections[1].any():
                raise ValueError("中线以北没有网格中心")
        if region_list[0] is not None:
            footprint = np.logical_or.reduce(selections)
            yi, xi = np.flatnonzero(footprint.any(axis=1)), np.flatnonzero(footprint.any(axis=0))
            indices = {"latitude": yi, "longitude": xi}
            arrays = tuple(item.isel({dim: indices[dim] for dim in indices if dim in item.dims}) for item in arrays)
            indexer = np.ix_(yi, xi)
            weights, selections = weights[indexer], [mask[indexer] for mask in selections]
            lat, lon = lat[yi], lon[xi]
        if mode in {"change", "threshold"}:
            capture_grid = (lat, lon, np.where(selections[0], weights, 0))
        file_windows = time_windows(data)
        if mode == "threshold":
            windows.update(file_windows)
        time_mean = kind == "variable" and re.search(r"\btime\s*:\s*mean\b", str(array.attrs.get("cell_methods", "")))
        if mode == "section":
            setup = options["section"]
            fixed, along = (lat, lon) if setup["axis"] == "latitude" else (lon, lat)
            target = setup["coordinate"]
            if setup["axis"] == "longitude":
                target = (target - fixed[0]) % 360 + fixed[0]
            if not fixed[0] <= target <= fixed[-1]:
                raise ValueError("断面坐标超出所选网格覆盖")
            line = int(np.argmin(abs(fixed - target)))
            section_line = (float(fixed[line]), along)
        for index, stamp in enumerate(array.time.values):
            time = pd.Timestamp(stamp)
            if pd.isna(time):
                raise ValueError("文件中有无法判定的时间坐标")
            day = time.date().isoformat()
            available.add(day)
            if mode == "threshold" and options["dates"]:
                available_times.add(time)
            if options["dates"] and day not in options["dates"]:
                continue
            if day < (options["start"] or "0001-01-01") or day > (options["end"] or "9999-12-31"):
                continue
            if time in seen:
                raise ValueError(f"输入文件的时间坐标重复：{time}")
            seen.add(time)
            left, right = file_windows.get(time, (None, None))
            cell_methods.add(str(array.attrs.get("cell_methods", "")) if kind == "variable" else "")
            if left is not None and right is not None:
                sample_hours.append((right - left).total_seconds() / 3600)
            declared_daily = bool(declared_daily and time_mean and left is not None
                                  and left == left.normalize() and right - left == pd.Timedelta(days=1))
            if mode == "change" and len(seen) > 2:
                raise ValueError("变化图需要恰好两个实际时次")
            values, vectors = fields(arrays, index, levels, dimensions, recipe, scales, kind)
            if mode in {"change", "threshold"}:
                captures.append((time, np.where(selections[0], values, np.nan), ()))
            if mode == "section":
                masked = np.where(selections[0], values, np.nan)
                section = masked[:, line, :] if setup["axis"] == "latitude" else masked[:, :, line]
                captures.append((time, section, ()))
                for level, depth_values in zip(levels, section):
                    for coordinate, value in zip(along, depth_values):
                        rows.append({"time": time.isoformat(), "depth": level, "along_coordinate": float(coordinate),
                                     "value": float(value) if np.isfinite(value) else None})
                continue
            for level_index, level in enumerate(levels):
                row = {"time": time.isoformat()}
                grid = values[level_index] if profile else values
                if profile:
                    row["depth"] = level
                for name, mask in zip(("A", "B") if compare else ("region",), selections):
                    area = weights[mask]
                    row[f"{name}_mean"], row[f"{name}_coverage"] = summarize(grid[mask], area)
                    if vectors:
                        u, v = [summarize((component[level_index] if profile else component)[mask], area)[0]
                                for component in vectors]
                        speed = None if u is None else float(np.hypot(u, v))
                        row.update({f"{name}_u_mean": u, f"{name}_v_mean": v, f"{name}_vector_speed": speed,
                                    f"{name}_direction": float(np.degrees(np.arctan2(u, v)) % 360)
                                    if speed and speed > 1e-12 * row[f"{name}_mean"] else None})
                if compare:
                    a, b = row["A_mean"], row["B_mean"]
                    floor = options.get("min_valid_area_fraction")
                    excluded = [f"{name} 区{'缺少有效格点' if row[f'{name}_mean'] is None else '覆盖率低于门槛'}"
                                for name in ("A", "B") if row[f"{name}_mean"] is None
                                or (floor is not None and row[f"{name}_coverage"] < floor)]
                    row["A_minus_B"] = a - b if not excluded else None
                    row["comparison_gap"] = "、".join(excluded) or None
                if mode == "map":
                    row.update(map_statistics(np.where(selections[0], grid, np.nan), weights, lat, lon))
                rows.append(row)
            if map_mode:
                if options["mode"] == "map" and options["dates"] and len(seen) > map_limit:
                    raise ValueError("一张空间图最多展示四个时次，请缩小日期范围")
                mask = selections[0]
                maps.append((time, lon, lat, np.where(mask, values, np.nan),
                             tuple(np.where(mask, component, np.nan) for component in vectors)))
                maps.sort(key=lambda item: item[0])
                if len(seen) > map_limit:
                    maps = [maps[0], maps[-1]]
    missing = set(options["dates"]) - available
    outside = any(limit and (not available or not min(available) <= limit <= max(available))
                  for limit in (options["start"], options["end"]))
    if not rows or (mode != "threshold" and (missing or outside)):
        coverage = "、".join(sorted(available)[:20])
        raise ValueError(f"请求日期缺失或超出时间覆盖。可用日期（最多前 20 个）：{coverage}")
    bounds = {"west": float(axes[1][0]), "east": float(axes[1][-1]),
              "south": float(axes[0][0]), "north": float(axes[0][-1])}
    rows.sort(key=lambda row: row["time"])
    captures.sort(key=lambda record: record[0])
    one_sample_per_day = len({stamp.date() for stamp in seen}) == len(seen)
    confirmed = options.get("daily_mean_confirmed")
    if confirmed and (not one_sample_per_day or kind != "variable"):
        raise ValueError("逐日均值声明需要每天一个时次的直接读取变量")
    return rows, maps, recipe_used, layers, bounds, {
        "captures": captures, "grid": capture_grid, "section": section_line,
        "area_method": area_method, "windows": windows,
        "available_times": sorted(available_times),
        "sample_window_hours": sorted(set(sample_hours)) if len(sample_hours) == len(seen) else None,
        "cell_methods": sorted(cell_methods) if "" not in cell_methods else None,
        "time_statistic": ("daily_mean_declared" if declared_daily and one_sample_per_day else
                           "daily_mean_confirmed" if confirmed else "file_samples"),
        "missing_dates": sorted(missing | {day for day in (options["start"], options["end"]) if day and day not in available}),
    }


def collect_series(datasets, options):
    explicit = options.get("variables")
    if explicit:
        names = explicit
    else:
        common = set.intersection(*(set(data.data_vars) for data in datasets))
        names = []
        for alias, *standards in OCEAN_VARIABLES:
            candidates = sorted(name for name in common if datasets[0][name].attrs.get("standard_name") in standards)
            if alias in common:
                names.append(alias)
            elif candidates:
                names.append(candidates[0])
    rows, series, skipped = {}, {}, {}
    for variable in names:
        try:
            values, _, recipe, (levels, units, positive), bounds, details = collect(
                datasets, {**options, "variable": variable})
        except ValueError as error:
            if explicit:
                raise ValueError(f"{variable} 无法分析：{error}") from error
            skipped[variable] = str(error)
            continue
        first, last = values[0]["region_mean"], values[-1]["region_mean"]
        series[variable] = {
            **recipe, "actual_depth": levels[0], "depth_units": units, "depth_positive": positive,
            "area_method": details["area_method"],
            "time_statistic": details["time_statistic"], "cell_methods": details["cell_methods"],
            "sample_window_hours": details["sample_window_hours"],
            "last_minus_first": last - first if len(values) > 1 and first is not None and last is not None else None,
        }
        for row in values:
            record = rows.setdefault(row["time"], {"time": row["time"]})
            record.update({f"{variable}_mean": row["region_mean"], f"{variable}_coverage": row["region_coverage"]})
    if not series:
        if skipped:
            raise ValueError("共同海洋要素无法分析：" + "；".join(f"{name}：{reason}" for name, reason in skipped.items()))
        raise ValueError("这些文件没有可自动识别的共同海洋要素，请从文件检查结果选择变量")
    return [rows[stamp] for stamp in sorted(rows)], series, skipped, bounds


def region_triptych(groups, layers, regions, profile, destination):
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates

    levels, layer_units, positive = layers
    figure, axes = plt.subplots(len(groups), 3, figsize=(13.8, 4.25 * len(groups)),
                                squeeze=False, layout="constrained")
    names = [region.get("name") or f"经度 {region['west']:g}–{region['east']:g}°，纬度 {region['south']:g}–{region['north']:g}°"
             for region in regions]
    for panels, (variable, rows, units) in zip(axes, groups):
        unit_label = units or "文件未声明单位"
        dates = sorted({row["time"] for row in rows})
        shown = dates if len(dates) <= 4 else [dates[0], dates[-1]]
        for axis in panels[1:]:
            (axis.sharey if profile else axis.sharex)(panels[0])
        for index, (axis, column, title) in enumerate(zip(
            panels, ("A_mean", "B_mean", "A_minus_B"), (f"A · {names[0]}", f"B · {names[1]}", "差值 A−B")
        )):
            axis.set_title(f"{variable} · {title}")
            if profile:
                for day in shown:
                    records = [row for row in rows if row["time"] == day]
                    points = [row[column] if row[column] is not None else np.nan for row in records]
                    label = pd.Timestamp(day).isoformat(sep=" ", timespec="minutes")
                    axis.plot(points, [row["depth"] for row in records], marker=".", label=label)
                axis.set(xlabel=unit_label, ylabel=f"垂向坐标（{layer_units or '未声明单位'}）")
                axis.legend(fontsize="small")
            else:
                points = [row[column] if row[column] is not None else np.nan for row in rows]
                axis.plot(pd.to_datetime([row["time"] for row in rows]), points, marker="o")
                axis.set(ylabel=unit_label)
            if index == 2:
                zero_line = axis.axvline if profile else axis.axhline
                zero_line(0, color="#535f65", linewidth=.8, linestyle="--")
                if not any(row[column] is not None and (not profile or row["time"] in shown) for row in rows):
                    axis.text(.5, .5, "没有共同有效记录", transform=axis.transAxes, ha="center")
            axis.grid(alpha=.2)
        if profile:
            panels[0].set_ylim(sorted(panels[0].get_ylim(), reverse=positive != "up"))
        else:
            locator = mdates.AutoDateLocator()
            panels[0].xaxis.set_major_locator(locator)
            panels[0].xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
        get_limits = "get_xlim" if profile else "get_ylim"
        set_limits = "set_xlim" if profile else "set_ylim"
        lows, highs = zip(*(getattr(axis, get_limits)() for axis in panels[:2]))
        for axis in panels[:2]:
            getattr(axis, set_limits)(min(lows), max(highs))
    layer_label = "" if profile or levels[0] is None else f" · 层位 {levels[0]:g} {layer_units or '（单位未声明）'}"
    figure.suptitle(("双区面积加权垂向剖面" if profile else "双区面积加权时序") + layer_label)
    figure.savefig(destination, dpi=140)
    plt.close(figure)


def run(options, current_files, references, destination):
    paths = {name: current_files[name] for name in options["files"]}
    for ref, name in options["reference_names"].items():
        if name in paths:
            raise ValueError(f"分析输入重名：{name}")
        paths[name] = references[ref]
    if not paths or any(Path(name).suffix.lower() not in {".nc", ".nc4"} for name in paths):
        raise ValueError("请指定本轮或历史中已授权的 NetCDF 文件")
    mode = options["mode"]
    source_digests = {}
    if mode != "inspect":
        for name, path in paths.items():
            with Path(path).open("rb") as source:
                source_digests[name] = hashlib.file_digest(source, "sha256").hexdigest()
    if options.get("split_latitude"):
        region, = options["regions"]
        middle = (region["south"] + region["north"]) / 2
        options["regions"] = [{**region, "north": middle, "name": "南区"},
                              {**region, "south": middle, "name": "北区"}]
    batch = mode == "time_series" and not any(
        options.get(key) for key in ("variable", "current", "sound_speed"))
    multi_profile = mode == "profile" and options.get("variables")
    series, skipped = {}, {}
    diagnostic, details = {}, {}
    with ExitStack() as stack:
        datasets = [normalize_axes(stack.enter_context(xr.open_dataset(path, engine=netcdf_engine(path))))
                    for path in paths.values()]
        if mode == "inspect":
            for name, data in zip(paths, datasets):
                print(json.dumps(describe(name, data), ensure_ascii=False))
            return
        if batch:
            rows, series, skipped, bounds = collect_series(datasets, options)
            layers = {(item["actual_depth"], item["depth_units"], item["depth_positive"]) for item in series.values()}
            level, layer_units, positive = layers.pop() if len(layers) == 1 else (None, None, None)
            levels = [level]
            maps, recipe = [], {"units": None, "variables": list(series), "method": "逐个读取原始变量并计算面积加权均值"}
        elif multi_profile:
            rows, profile_layers, maps = [], None, []
            for name in options["variables"]:
                records, _, definition, layers_here, bounds, details = collect(datasets, {**options, "variable": name})
                if profile_layers is not None and layers_here != profile_layers:
                    raise ValueError("多变量剖面的层位、单位或垂向正方向不一致")
                profile_layers = layers_here
                series[name] = {**definition, "area_method": details["area_method"],
                                "time_statistic": details["time_statistic"]}
                rows.extend({**record, "variable": name, "units": definition["units"]} for record in records)
            rows.sort(key=lambda row: row["time"])
            levels, layer_units, positive = profile_layers
            recipe = {"units": None, "variables": list(series), "method": "逐变量面积加权剖面"}
        else:
            rows, maps, recipe, (levels, layer_units, positive), bounds, details = collect(datasets, options)
    kind = "、".join(series) if batch or multi_profile else (
        "海流速度" if options.get("current") else "声速" if options.get("sound_speed") else options["variable"])
    layer = None if mode in {"profile", "section"} else levels[0]
    stamps = sorted({row["time"] for row in rows})
    if mode == "change":
        latitude, longitude, weights = details["grid"]
        rows, diagnostic["field"] = change_statistics(details["captures"], weights, latitude, longitude, rows)
    elif mode == "threshold":
        latitude, longitude, weights = details["grid"]
        threshold, diagnostic["field"] = threshold_statistics(
            details["captures"], rows, weights, latitude, longitude, next(iter(options["regions"]), None),
            options["threshold"], recipe, details, bool(options["dates"]))
        diagnostic.update(threshold)
    elif mode == "section":
        diagnostic.update(section_axis=options["section"]["axis"], section_coordinate=details["section"][0],
                          section_dates=stamps if len(stamps) <= 4 else [stamps[0], stamps[-1]])
        for row in rows:
            row.update(section_axis=diagnostic["section_axis"], section_coordinate=diagnostic["section_coordinate"])
    if mode in {"time_series", "compare", "overview"}:
        time_differences(rows, [column for column in rows[0] if column.endswith("_mean") or column == "A_minus_B"])
    extrema = {}
    columns = ([f"{name}_mean" for name in series] if batch else
               ["region_mean", "A_mean", "B_mean", "A_minus_B", "exceed_area_km2", "event_peak"])
    for column in columns:
        observed = [index for index, row in enumerate(rows) if row.get(column) is not None]
        if observed:
            key = lambda index: rows[index][column]
            extrema[column] = {"min": min(observed, key=key) + 1, "max": max(observed, key=key) + 1}
            if column == "A_minus_B":
                extrema[column]["max_abs"] = max(observed, key=lambda index: abs(key(index))) + 1
    statistics = {item["time_statistic"] for item in series.values()} if series else {details["time_statistic"]}
    metadata = {"variable": kind, "units": recipe["units"], "actual_depth": layer,
              "mode": mode, "calculation": recipe, "depth_positive": positive,
              "depth_levels": levels if mode in {"profile", "section"} else [],
              "depth_units": layer_units, "time_start": stamps[0], "time_end": stamps[-1],
              "time_count": len(stamps), "regions": options["regions"], "grid_bounds": bounds, "files": list(paths),
              "source_digests": source_digests,
              "time_signature": hashlib.sha256("\n".join(stamps).encode()).hexdigest(),
              "time_statistic": next(iter(statistics)) if len(statistics) == 1 else "file_samples",
              "min_valid_area_fraction": options.get("min_valid_area_fraction"),
              "map_dates": [item[0].isoformat() for item in maps],
              "profile_dates": (stamps if len(stamps) <= 4 else [stamps[0], stamps[-1]])
              if mode == "profile" and "png" in options["formats"] else [],
              "coverage": "有效格点面积 / 所选格点总面积", "extrema": extrema}
    metadata.update({key: value for key, value in diagnostic.items() if key != "field"})
    triptych = mode in {"compare", "profile"} and len(options["regions"]) == 2 and options.get("comparison_layout") != "overlay"
    if triptych or mode == "change":
        metadata["difference_direction"] = "B−A" if mode == "change" else "A−B"
        if "png" in options["formats"]:
            metadata["comparison_panels"] = ["A", "B", metadata["difference_direction"]]
    if details:
        metadata.update({key: details[key] for key in ("area_method", "cell_methods", "sample_window_hours")})
    if mode == "map":
        metadata["quantile_method"] = "逐时在选区有效格点按面积加权，取累计面积首次达到百分位的值"
    if options.get("split_latitude"):
        metadata["latitude_split"] = "A 南区含中线，B 北区不含中线"
    if batch:
        metadata.update(series=series, skipped_variables=skipped)
    elif multi_profile:
        metadata["series"] = series
    profile_maxima = profile_extrema(rows) if mode == "profile" and len(options["regions"]) == 2 else []
    if profile_maxima:
        metadata["profile_max_abs"] = profile_maxima[:16]
        metadata["profile_group_count"] = len(profile_maxima)
    if mode in {"change", "threshold", "section"}:
        region = next(iter(options["regions"]), {})
        for row in rows:
            row.update(variable=kind, units=recipe["units"], depth_units=layer_units,
                       region=region.get("name") or "所选范围")
            if mode != "section":
                row["depth"] = layer
    sample = set(range(min(4, len(rows)))) | set(range(max(0, len(rows) - 4), len(rows)))
    sample.update(index - 1 for group in extrema.values() for index in group.values())
    sample.update(item["row"] - 1 for item in profile_maxima[:16] if item["row"] is not None)
    if mode == "threshold":
        sample.update(index for index, row in enumerate(rows) if 1 <= (row["event_number"] or 0) <= 6)
    preview = [{"row": index + 1, **rows[index]} for index in sorted(sample)]
    payload = {"metadata": metadata, "rows": rows}
    if profile_maxima:
        payload["profile_max_abs"] = profile_maxima
    if "json" in options["formats"]:
        (destination / "ocean-analysis.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    if "csv" in options["formats"]:
        pd.DataFrame(rows).to_csv(destination / "ocean-analysis.csv", index=False)
    if "png" in options["formats"]:
        if batch:
            region = next(iter(options["regions"]), {})
            plot_series(rows, series, region.get("name") or "所选范围", destination / "ocean-analysis.png")
        elif triptych:
            groups = ([(name, [row for row in rows if row["variable"] == name], definition["units"])
                       for name, definition in series.items()] if multi_profile else [(kind, rows, recipe["units"])])
            region_triptych(groups, (levels, layer_units, positive), options["regions"], mode == "profile",
                            destination / "ocean-analysis.png")
        elif multi_profile:
            import matplotlib.pyplot as plt

            figure, axes = plt.subplots(1, len(series), squeeze=False, figsize=(5.2 * len(series), 4.8),
                                        layout="constrained")
            for axis, (name, definition) in zip(axes[0], series.items()):
                plot_profiles(axis, [row for row in rows if row["variable"] == name],
                              definition["units"], layer_units, positive)
                axis.set_title(name)
            figure.savefig(destination / "ocean-analysis.png", dpi=140)
            plt.close(figure)
        elif mode in {"change", "threshold", "section"}:
            west = next(iter(options["regions"]), {}).get("west")
            plot_diagnostics(mode, {**diagnostic, "variable": kind, "map_west": west}, details["captures"], details["grid"],
                             details["section"], (levels, layer_units, positive), recipe, destination / "ocean-analysis.png")
        else:
            plot(rows, maps, recipe["units"], layer, layer_units,
                 {**options, "variable": kind, "depth_positive": positive}, destination / "ocean-analysis.png")
    print(json.dumps({**metadata, "preview": preview}, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    run(input_data, input_files, input_refs, output_dir)
