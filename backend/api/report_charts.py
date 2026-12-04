"""Compact, self-contained time-series figures for the offline report."""
import base64
from datetime import datetime
from html import escape
from io import BytesIO
from math import nan

from matplotlib.dates import AutoDateLocator, DateFormatter, DayLocator
from matplotlib.figure import Figure


def time_series_figure(points, series, *, unit, caption, evidence_links="", highlight=(), max_interval=None,
                       tick_format="%m-%d"):
    """Points contain an ISO timestamp followed by one value per series."""
    fig = Figure(figsize=(8, 2.65), dpi=144, layout="constrained")
    axes = fig.subplots()
    times, values = [], []
    previous = None
    for iso, *reading in points:
        timestamp = datetime.fromisoformat(str(iso))
        if previous is not None and max_interval is not None and timestamp - previous > max_interval:
            times.append(previous + (timestamp - previous) / 2)
            values.append([nan] * len(series))
        times.append(timestamp)
        values.append([float(value) if value is not None else nan for value in reading])
        previous = timestamp
    for i, (_, color) in enumerate(series):
        heights = [row[i] for row in values]
        axes.plot(times, heights, color=color, linewidth=1.55, marker="o", markersize=3)
        selected = [(ts, val) for ts, val in zip(times, heights) if ts.date().isoformat() in highlight]
        if selected:
            axes.scatter(*zip(*selected), s=42, facecolors="white", edgecolors=color, zorder=4)
    if unit == "m":
        axes.set_ylim(bottom=0)
    axes.set_ylabel(unit)
    if tick_format == "%m-%d" and (times[-1] - times[0]).days < 7:
        axes.xaxis.set_major_locator(DayLocator())
    else:
        axes.xaxis.set_major_locator(AutoDateLocator(minticks=4, maxticks=8))
    axes.xaxis.set_major_formatter(DateFormatter(tick_format))
    axes.grid(axis="y", color="#dce7ea")
    axes.spines[["right", "top"]].set_visible(False)
    axes.tick_params(labelsize=8, colors="#354c56")
    image = BytesIO()
    fig.savefig(image, format="png")
    uri = base64.b64encode(image.getvalue()).decode("ascii")
    legend = "　".join(f'<span style="color:{color}">●</span> {escape(label)}' for label, color in series)
    return (f'<figure class="asset report-chart"><img src="data:image/png;base64,{uri}" alt="{escape(caption)}">'
            f'<figcaption>{escape(caption)}<br>{legend} {evidence_links}</figcaption></figure>')
