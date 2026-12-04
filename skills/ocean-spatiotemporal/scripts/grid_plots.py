import numpy as np
import pandas as pd


def plot_series(rows, series, region_name, destination):
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(len(series), 1, sharex=True, figsize=(7.5, 2.2 * len(series) + 1), squeeze=False,
                             layout="constrained")
    dates = pd.to_datetime([row["time"] for row in rows])
    for ax, (variable, details) in zip(axes[:, 0], series.items()):
        key = f"{variable}_mean"
        ax.plot(dates, [np.nan if row[key] is None else row[key] for row in rows], marker="o")
        layer = details["actual_depth"]
        layer_label = "" if layer is None else f" · 层位 {layer:g} {details['depth_units'] or '（单位未声明）'}"
        ax.set_title(f"{variable}{layer_label}", loc="left")
        ax.set_ylabel(details["units"] or "单位未声明")
        ax.grid(axis="y", alpha=0.25)
    locator = mdates.AutoDateLocator()
    axes[-1, 0].xaxis.set_major_locator(locator)
    axes[-1, 0].xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
    fig.suptitle(f"{region_name} · 面积加权时序")
    fig.savefig(destination, dpi=140)
    plt.close(fig)


def plot_profiles(axis, rows, units, layer_units, positive):
    labels = {"A_mean": "A", "B_mean": "B", "A_minus_B": "A−B", "region_mean": "区域均值"}
    dates = sorted({row["time"] for row in rows})
    for date in dates if len(dates) <= 4 else (dates[0], dates[-1]):
        records = [row for row in rows if row["time"] == date]
        for column, label in labels.items():
            if column in records[0]:
                axis.plot([row[column] if row[column] is not None else np.nan for row in records],
                          [row["depth"] for row in records], marker=".", label=f"{label} · {date.replace('T', ' ')}")
    axis.set(xlabel=units or "文件未声明单位", ylabel=f"垂向坐标（{layer_units or '未声明单位'}）")
    if positive != "up":
        axis.invert_yaxis()
    axis.legend(fontsize="small")


def plot(rows, maps, units, layer, layer_units, options, destination):
    import matplotlib.pyplot as plt

    show_series = options["mode"] != "map"
    figure, axes = plt.subplots(1, len(maps) + int(show_series),
                                figsize=(5.2 * (len(maps) + int(show_series)), 4.5), squeeze=False, layout="constrained")
    axes = axes[0]
    unit_label = units or "文件未声明单位"
    if maps:
        observed = [values[np.isfinite(values)] for _, _, _, values, _ in maps]
        valid = [values for values in observed if values.size]
        if valid:
            vmin, vmax = min(a.min() for a in valid), max(a.max() for a in valid)
        else:
            vmin, vmax = 0, 1
        for axis, (stamp, longitude, latitude, values, vectors) in zip(axes, maps):
            longitude, order = map_longitudes(longitude, next(iter(options["regions"]), {}).get("west"))
            values = values[..., order]
            vectors = tuple(component[..., order] for component in vectors)
            mesh = axis.pcolormesh(longitude, latitude, np.ma.masked_invalid(values),
                                   shading="auto", vmin=vmin, vmax=vmax, cmap="viridis")
            axis.set(title=stamp.isoformat(sep=" ", timespec="minutes"), xlabel="经度", ylabel="纬度")
            if vectors:
                sample = (slice(None, None, max(1, len(latitude) // 24)),
                          slice(None, None, max(1, len(longitude) // 32)))
                u, v = (component[sample] for component in vectors)
                magnitude = np.hypot(u, v)
                nonzero = magnitude > 0
                if nonzero.any():
                    with np.errstate(invalid="ignore", divide="ignore"):
                        axis.quiver(longitude[sample[1]], latitude[sample[0]], u / magnitude, v / magnitude,
                                    color="white", edgecolor="#294650", linewidth=.3, scale=30)
            if not np.isfinite(values).any():
                axis.text(.5, .5, "无有效值", transform=axis.transAxes, ha="center")
            draw_basemap(axis)
        if valid:
            figure.colorbar(mesh, ax=list(axes[:len(maps)]), label=unit_label)
    if show_series:
        axis = axes[-1]
        labels = {"A_mean": "A", "B_mean": "B", "A_minus_B": "A−B", "region_mean": "区域均值"}
        profile = options["mode"] == "profile"
        if profile:
            plot_profiles(axis, rows, units, layer_units, options["depth_positive"])
            axis.set_title("面积加权垂向剖面")
        else:
            for column, label in labels.items():
                if column in rows[0]:
                    axis.plot(pd.to_datetime([row["time"] for row in rows]),
                              [row[column] if row[column] is not None else np.nan for row in rows],
                              marker="o", label=label)
            axis.set(title="面积加权时间序列", ylabel=unit_label)
            axis.tick_params(axis="x", rotation=25)
            axis.legend()
    level = "" if layer is None else f" · 深度坐标 {layer:g} {layer_units or '（未声明单位）'}"
    figure.suptitle(options["variable"] + level)
    figure.savefig(destination, dpi=140)
    plt.close(figure)
