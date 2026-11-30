from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import xarray as xr
from matplotlib.figure import Figure
from backend.react_agent.basemap import map_longitudes

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "ocean-spatiotemporal" / "scripts"


class ComparisonPlotTests(unittest.TestCase):
    def test_two_date_maps_share_scale_and_mask_unpaired_cells(self):
        from matplotlib.collections import QuadMesh

        functions = runpy.run_path(str(SCRIPTS / "diagnostics.py"), init_globals={
            "summarize": lambda values, weights: (float(np.nanmean(values)), 0.5),
            "draw_basemap": lambda axis: None,
            "map_longitudes": map_longitudes,
        })
        latitude, longitude = np.array([36, 37]), np.array([130, 131])
        weights = np.ones((2, 2))
        first = np.array([[1., 2.], [np.nan, 4.]])
        second = np.array([[5., np.nan], [3., 2.]])
        captures = [(pd.Timestamp(f"2023-10-0{day}"), grid, ()) for day, grid in ((2, first), (3, second))]
        rows, difference = functions["change_statistics"](
            captures, weights, latitude, longitude, [{"region_mean": 2}, {"region_mean": 3}]
        )
        self.assertEqual(rows[0]["difference_direction"], "B−A")
        self.assertEqual(rows[0]["maximum_change_value"], 4)
        self.assertEqual(rows[0]["minimum_change_value"], -2)
        with patch.object(Figure, "savefig", autospec=True) as saved:
            functions["plot_diagnostics"]("change", {"variable": "thetao", "field": difference}, captures,
                                           (latitude, longitude, weights), None, ([None], None, None),
                                           {"units": None}, "figure.png")
        figure = saved.call_args.args[0]
        self.assertEqual([axis.get_title()[0] for axis in figure.axes[:3]], ["A", "B", "差"])
        meshes = [next(item for item in axis.collections if isinstance(item, QuadMesh)) for axis in figure.axes[:3]]
        self.assertEqual(meshes[0].get_clim(), meshes[1].get_clim())
        self.assertEqual(meshes[2].get_clim(), (-4, 4))
        self.assertTrue(np.ma.getmaskarray(meshes[2].get_array()).reshape(2, 2)[0, 1])
        self.assertTrue(np.ma.getmaskarray(meshes[2].get_array()).reshape(2, 2)[1, 0])

    def test_comparison_curve_panels_use_original_values_and_common_axes(self):
        plot = runpy.run_path(str(SCRIPTS / "grid.py"))["region_triptych"]
        regions = [{"name": "南区"}, {"name": "北区"}]
        dates = ["2023-10-02T00:00:00", "2023-10-03T00:00:00"]
        for profile in (False, True):
            rows = [
                {"time": date, "depth": depth, "A_mean": a, "B_mean": b, "A_minus_B": a - b if b else None}
                for date, depth, a, b in zip(dates, [0, 20], [32, 31], [35, None])
            ]
            with self.subTest(profile=profile), patch.object(Figure, "savefig", autospec=True) as saved:
                groups = [("so", rows, None), ("thetao", rows, None)] if profile else [("so", rows, None)]
                plot(groups, ([0, 20] if profile else [0], None, "down"), regions, profile, "figure.png")
                panels = saved.call_args.args[0].axes
                self.assertEqual(len(panels), 6 if profile else 3)
                for a, b, difference in zip(panels[::3], panels[1::3], panels[2::3]):
                    self.assertIn("A · 南区", a.get_title())
                    self.assertIn("B · 北区", b.get_title())
                    self.assertIn("差值 A−B", difference.get_title())
                    if profile:
                        self.assertEqual(a.get_xlim(), b.get_xlim())
                        self.assertEqual(a.get_ylim(), difference.get_ylim())
                        actual = [line.get_xdata()[0] for line in difference.lines]
                    else:
                        self.assertEqual(a.get_ylim(), b.get_ylim())
                        self.assertEqual(a.get_xlim(), difference.get_xlim())
                        actual = [*difference.lines[0].get_ydata(), difference.lines[1].get_ydata()[0]]
                    self.assertEqual(actual[0], rows[0]["A_mean"] - rows[0]["B_mean"])
                    self.assertTrue(np.isnan(actual[1]))
                    self.assertEqual(actual[2], 0)


class ComparisonRecipeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        recipe = (SCRIPTS.parent / "references" / "change_section.md").read_text()
        namespace = {}
        exec(recipe.split("```python\n", 1)[1].split("```", 1)[0], namespace)
        cls.difference = staticmethod(namespace["paired_difference"])

    def test_two_layers_only_subtract_at_shared_valid_grid_points(self):
        surface = xr.DataArray([[3., np.nan], [5., 1.]], dims=["lat", "lon"],
                               coords={"lat": [30, 31], "lon": [130, 131]})
        deeper = xr.DataArray([[2., 3.], [np.nan, 1.]], dims=["lat", "lon"],
                              coords={"lat": [31, 30], "lon": [130, 131]})
        result = self.difference(surface, deeper)
        np.testing.assert_equal(result.values, [[np.nan, np.nan], [3., -2.]])

    def test_two_sections_require_common_along_track_coordinates_and_depth(self):
        a = xr.DataArray([[5., 3.], [8., 5.]], dims=["depth", "lon"],
                         coords={"depth": [0, 10], "lon": [130, 131]})
        b = xr.DataArray([[2., 1.], [1., 1.]], dims=["depth", "lon"],
                         coords={"depth": [10, 20], "lon": [131, 132]})
        result = self.difference(a, b)
        self.assertEqual(result.depth.values.tolist(), [10])
        self.assertEqual(result.lon.values.tolist(), [131])
        self.assertEqual(result.item(), 3)
        self.assertEqual(self.difference(a, b.assign_coords(depth=[20, 30])).size, 0)
        self.assertTrue(np.isnan(self.difference(a, b.where(False)).item()))
