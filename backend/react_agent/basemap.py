"""Shared offline coastline and track layers for longitude/latitude axes."""

import math
import warnings
from functools import lru_cache
from json import load


@lru_cache(maxsize=1)
def land_polygons(path):
    import numpy as np

    with path.open(encoding="utf-8") as source:
        features = load(source)["features"]
    result = []
    for feature in features:
        geometry = feature.get("geometry")
        if not geometry:
            continue
        coordinates = geometry["coordinates"]
        polygons = [coordinates] if geometry["type"] == "Polygon" else coordinates
        for polygon in polygons:
            rings = []
            for index, ring in enumerate(polygon):
                vertices = np.asarray(ring, dtype=float)[:, :2]
                x, y = vertices.T
                counterclockwise = (x[:-1] @ y[1:] - y[:-1] @ x[1:]) > 0
                rings.append(vertices if counterclockwise == (index == 0) else vertices[::-1])
            minimum = rings[0].min(axis=0)
            maximum = rings[0].max(axis=0)
            result.append((minimum, maximum, rings))
    return result


def longitude_bounds(west, east):
    west, east = float(west), float(east)
    if east < west:
        east += 360
    if not math.isfinite(west) or not 0 < east - west <= 360.000001:
        raise ValueError("经度视窗的宽度须大于零并且不超过 360°")
    return west, east


def map_longitudes(longitude, west):
    """Reorder grid columns for display in a viewport that may cross the seam."""
    import numpy as np

    longitude = np.asarray(longitude)
    if west is not None and (longitude.min() < west or longitude.max() >= west + 360):
        longitude = west + (longitude - west) % 360
    order = np.argsort(longitude, kind="stable")
    return longitude[order], order


def draw_basemap(ax, *, path, west=None, east=None, south=None, north=None):
    """Add land under field data and coastlines above it. Return availability."""
    import numpy as np
    from matplotlib.collections import LineCollection, PatchCollection
    from matplotlib.path import Path
    from matplotlib.patches import PathPatch

    default_lon = ax.get_xlim() if ax.has_data() or not ax.get_autoscalex_on() else (-180, 180)
    default_lat = ax.get_ylim() if ax.has_data() or not ax.get_autoscaley_on() else (-90, 90)
    west, east = longitude_bounds(default_lon[0] if west is None else west,
                                  default_lon[1] if east is None else east)
    south = max(-90, default_lat[0] if south is None else float(south))
    north = min(90, default_lat[1] if north is None else float(north))
    if not south < north:
        raise ValueError("纬度视窗须覆盖 -90° 至 90° 内的有效范围")
    ax.set_xlim(west, east)
    ax.set_ylim(south, north)
    try:
        polygons = land_polygons(path) if path is not None else []
    except (OSError, ValueError, KeyError, IndexError):
        polygons = []
    if not polygons:
        warnings.warn("本地陆地底图不可用，图中未加载海岸线。", stacklevel=1)
        ax.text(.02, .02, "未加载海岸线", transform=ax.transAxes, fontsize=8,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": .85}, zorder=4)
        return False

    land, coast = [], []
    for minimum, maximum, rings in polygons:
        if maximum[1] < south or minimum[1] > north:
            continue
        first = math.ceil((west - maximum[0]) / 360)
        last = math.floor((east - minimum[0]) / 360)
        for wrap in range(first, last + 1):
            paths = []
            for ring in rings:
                vertices = ring + [360 * wrap, 0]
                paths.append(Path(vertices, closed=True))
                # Remove the artificial edge where a polygon was cut at the map seam.
                seam = np.isclose(abs(ring[:, 0]), 180, atol=1e-6, rtol=0)
                pole = np.isclose(ring[:, 1], -90, atol=1e-6, rtol=0)
                cuts = np.flatnonzero((seam[:-1] & seam[1:]) | (pole[:-1] & pole[1:])) + 1
                coast.extend(segment for segment in np.split(vertices, cuts) if len(segment) > 1)
            land.append(PathPatch(Path.make_compound_path(*paths)))
    ax.set_facecolor("#eef6fa")
    ax.add_collection(PatchCollection(land, facecolor="#deded7", edgecolor="none", zorder=.5), autolim=False)
    ax.add_collection(LineCollection(coast, color="#6f7776", linewidth=.45, zorder=2), autolim=False)
    return True


def plot_map_track(ax, longitude, latitude, *, west=None, east=None, **style):
    """Plot one track, splitting only at the seam of the current longitude window."""
    default_west, default_east = ax.get_xlim() if ax.has_data() or not ax.get_autoscalex_on() else (-180, 180)
    west, east = longitude_bounds(default_west if west is None else west, default_east if east is None else east)
    edge = west + 360
    xs, ys, samples = [], [], []
    previous = None
    for raw, lat in zip(longitude, latitude, strict=True):
        raw, lat = float(raw), float(lat)
        if not math.isfinite(raw) or not -90 <= lat <= 90:
            xs.append(math.nan)
            ys.append(math.nan)
            previous = None
            continue
        x = west + (raw - west) % 360
        if previous is not None:
            px, py = previous
            jump = x - px
            if abs(jump) > 180:
                boundary, opposite = (west, edge) if jump > 0 else (edge, west)
                unwrapped = x - math.copysign(360, jump)
                crossing_lat = py + (lat - py) * (boundary - px) / (unwrapped - px)
                xs.extend([boundary, math.nan, opposite])
                ys.extend([crossing_lat, math.nan, crossing_lat])
        samples.append(len(xs))
        xs.append(x)
        ys.append(lat)
        previous = (x, lat)
    if "marker" in style:
        style.setdefault("markevery", samples)
    style.setdefault("zorder", 3)
    ax.set_xlim(west, east)
    return ax.plot(xs, ys, **style)[0]
