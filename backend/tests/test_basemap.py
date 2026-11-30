import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import matplotlib.pyplot as plt
import numpy as np

from backend.react_agent.basemap import draw_basemap, map_longitudes, plot_map_track


def coastline_fixture(path):
    rings = [
        [[178, 10], [180, 10], [180, 20], [178, 20], [178, 10]],
        [[-180, 10], [-178, 10], [-178, 20], [-180, 20], [-180, 10]],
    ]
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}} for ring in rings
    ]}), encoding="utf-8")


class BasemapTests(unittest.TestCase):
    def test_world_track_splits_at_seam_with_interpolated_crossing(self):
        figure, axis = plt.subplots()
        self.addCleanup(plt.close, figure)
        line = plot_map_track(axis, [179, -179, -175], [20, 22, 23], marker="o")
        np.testing.assert_equal(line.get_xdata(), [179, 180, np.nan, -180, -179, -175])
        np.testing.assert_equal(line.get_ydata(), [20, 21, np.nan, 21, 22, 23])
        self.assertEqual(line.get_markevery(), [0, 4, 5])

    def test_crossing_viewport_aligns_land_track_and_grid_without_a_seam(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "land.geojson"
            coastline_fixture(path)
            figure, axis = plt.subplots()
            self.addCleanup(plt.close, figure)
            self.assertTrue(draw_basemap(axis, path=path, west=175, east=-175, south=5, north=25))
            self.assertEqual(axis.get_xlim(), (175, 185))
            self.assertEqual([round(p.vertices[:, 0].min()) for p in axis.collections[0].get_paths()], [178, 180])
            self.assertFalse(any(np.all(segment[:, 0] == 180) for segment in axis.collections[1].get_segments()))
            line = plot_map_track(axis, [179, -179], [20, 22])
            np.testing.assert_equal(line.get_xdata(), [179, 181])
            longitude, order = map_longitudes([-179, -178, 178, 179], 175)
            np.testing.assert_equal(longitude, [178, 179, 181, 182])
            np.testing.assert_equal(order, [2, 3, 0, 1])

    def test_missing_map_keeps_the_track_and_labels_the_plot(self):
        figure, axis = plt.subplots()
        self.addCleanup(plt.close, figure)
        with self.assertWarnsRegex(UserWarning, "未加载海岸线"):
            self.assertFalse(draw_basemap(axis, path=None, west=120, east=150, south=20, north=45))
        self.assertIn("未加载海岸线", [text.get_text() for text in axis.texts])
        line = plot_map_track(axis, [130, 140], [30, 35])
        self.assertEqual(axis.get_xlim(), (120, 150))
        np.testing.assert_equal(line.get_xdata(), [130, 140])
