import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import xarray as xr

from backend.react_agent.local_inputs import file_info
from backend.react_agent.ocean_analysis import AnalyzeOceanGrid, analyze_ocean_grid


class OceanDiagnosticsTests(unittest.TestCase):
    def run_grid(self, mode, data, *, formats=("json",), **kwargs):
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "test.nc"
            data.time.encoding["units"] = "hours since 2023-10-01"
            data.to_netcdf(path, engine="h5netcdf")
            request = AnalyzeOceanGrid(mode=mode, files=[path.name], **kwargs)
            result = analyze_ocean_grid(
                **request.model_dump(exclude={"input_ref_ids"}), formats=formats,
                local_files={path.name: file_info(path)}, references={}, file_limit=3, byte_limit=2_000_000,
            )
            artifacts = {file["kind"]: file["data"] for file in result["artifacts"]}
            return json.loads(artifacts["json"]), artifacts

    def dataset(self, values, days=None):
        shape = np.shape(values)
        days = days if days else list(range(1, 1 + shape[0]))
        return xr.Dataset(
            {"so": (("time", "depth", "latitude", "longitude"), values, {"cell_measures": "area: area"}),
             "area": (("latitude", "longitude"), [[1., 2.], [3., 4.]], {"units": "km2"})},
            coords={"time": np.array([f"2023-10-{day:02}" for day in days], dtype="datetime64[D]"),
                    "depth": [5., 15.][:shape[1]], "latitude": [30., 40.], "longitude": [130., 140.]},
        )

    def test_01_single_map_area_weights_quantiles_and_ties(self):
        data = self.dataset([[[[1., 1.], [5., 3.]]]])
        result, _ = self.run_grid("map", data, variable="so")
        row = result["rows"][0]
        self.assertEqual(result["metadata"]["area_method"], "area")
        self.assertAlmostEqual(row["region_mean"], 3)
        self.assertEqual([row["area_p10"], row["area_p50"], row["area_p90"]], [1, 3, 5])
        self.assertEqual(row["minimum_ties"], 2)
        self.assertEqual((row["maximum_longitude"], row["maximum_latitude"]), (130, 40))

    def test_02_change_uses_common_grid_and_emits_two_base_maps(self):
        data = self.dataset([[[[8., np.nan], [6., 6.]]], [[[4., 10.], [np.nan, 8.]]]])
        result, files = self.run_grid("change", data, variable="so", formats=("json", "png"))
        row = result["rows"][0]
        self.assertAlmostEqual(row["paired_coverage"], .5)
        self.assertAlmostEqual(row["paired_mean_change"], (-4 + 4 * 2) / 5)
        self.assertAlmostEqual(row["regional_means_difference"], 56 / 7 - 50 / 8)
        self.assertEqual((row["minimum_change_latitude"], row["minimum_change_longitude"]), (30, 130))
        self.assertAlmostEqual(row["cooling_fraction"], .2)
        self.assertEqual((row["paired_area_km2"], row["cooling_area_km2"], row["median_cooling"]), (5, 1, 4))
        self.assertEqual((row["minimum_neighbors_valid"], row["minimum_neighbors_cooling"]), (1, 0))
        self.assertTrue(files["png"].startswith(b"\x89PNG"))

    def test_change_median_and_edge_ties_include_only_valid_declines(self):
        data = self.dataset([[[[9., 9.], [9., 9.]]], [[[5., 5.], [8., np.nan]]]])
        result, _ = self.run_grid("change", data, variable="so")
        row = result["rows"][0]
        self.assertEqual(row["minimum_change_ties"], 2)
        self.assertEqual(row["median_cooling"], 1)
        self.assertEqual((row["minimum_neighbors_valid"], row["minimum_neighbors_cooling"]), (2, 2))

    def test_change_separates_no_decline_from_no_paired_observation(self):
        first = [[[8., 8.], [np.nan, np.nan]]]
        for after, expected in (([[[9., 8.], [np.nan, np.nan]]], 0),
                                ([[[np.nan, np.nan], [8., 8.]]], None)):
            with self.subTest(expected=expected):
                result, _ = self.run_grid("change", self.dataset([first, after]), variable="so")
                row = result["rows"][0]
                self.assertEqual(row["cooling_area_km2"], expected)
                self.assertIsNone(row["median_cooling"])
                self.assertIsNone(row["minimum_neighbors_valid"])

    def test_03_threshold_area_denominators_and_missing_observations(self):
        data = self.dataset([[[[34., 35.], [np.nan, 33.]]], [[[33., np.nan], [np.nan, 33.]]],
                             [[[np.nan, np.nan], [np.nan, np.nan]]]])
        for operator, area in ((">", 2), (">=", 3)):
            result, files = self.run_grid("threshold", data, variable="so",
                                          threshold={"operator": operator, "value": 34}, formats=("json", "png"))
            first, second, missing = result["rows"]
            self.assertEqual(first["exceed_area_km2"], area)
            self.assertAlmostEqual(first["exceed_fraction"], area / 7)
            self.assertAlmostEqual(first["region_coverage"], .7)
            self.assertEqual(second["exceed_area_km2"], 0)
            self.assertIsNone(missing["exceed_fraction"])
            self.assertIsNone(missing["exceed_area_km2"])
            self.assertTrue(files["png"].startswith(b"\x89PNG"))
        result, _ = self.run_grid("threshold", data, variable="so", threshold={"operator": ">", "percentile": 90})
        self.assertEqual(result["metadata"]["threshold"], 35)

    def test_04_event_interruptions_peaks_and_time_bounds(self):
        values = np.broadcast_to(np.array([35., 36., np.nan, 37., 39., 38.])[:, None, None, None], (6, 1, 2, 2))
        data = self.dataset(values, days=[1, 2, 3, 4, 6, 7])
        window = data.time.values + np.array([-12, 12])[:, None] * np.timedelta64(1, "h")
        data["time_bounds"] = (("time", "edge"), window.T)
        data.time.attrs["bounds"] = "time_bounds"
        data.time_bounds.encoding["units"] = "hours since 2023-10-01"
        result, _ = self.run_grid("threshold", data, variable="so", threshold={
            "operator": ">", "value": 34, "cadence_hours": 24,
        })
        events = [row for row in result["rows"] if row["event_number"]]
        self.assertEqual([event["event_samples"] for event in events], [2, 1, 2])
        self.assertEqual([event["event_peak"] for event in events], [36, 37, 39])
        self.assertEqual(events[-1]["event_peak_time"], "2023-10-06T00:00:00")
        self.assertEqual([event["event_duration_hours"] for event in events], [48, 24, 48])
        result, _ = self.run_grid("threshold", data.drop_vars("time_bounds"), variable="so",
                                  threshold={"operator": ">", "value": 34, "point": [140, 40]})
        self.assertIsNone(result["metadata"]["cadence_hours"])
        self.assertEqual(result["metadata"]["event_count"], 5)
        self.assertEqual(result["metadata"]["event_point"], [140, 40])
        self.assertTrue(all(row["event_duration_hours"] is None for row in result["rows"]))

    def test_threshold_area_events_use_the_spatial_gate(self):
        data = self.dataset([[[[34., 35.], [35., 30.]]]])
        cases = (
            ({"operator": ">", "value": 34}, "fraction", ">=", .5, 34, 5, "occurred"),
            ({"operator": ">=", "value": 34}, "area_km2", ">=", 6, 34, 6, "occurred"),
            ({"operator": "<", "value": 34}, "area_km2", ">", 4, 34, 4, "not_occurred"),
            ({"operator": ">=", "percentile": 90}, "area_km2", ">=", 5, 35, 5, "occurred"),
        )
        for threshold, metric, operator, minimum, cutoff, area, status in cases:
            with self.subTest(threshold=threshold, metric=metric):
                result, _ = self.run_grid("threshold", data, variable="so", threshold={**threshold, "area_gate": {
                    "metric": metric, "operator": operator, "value": minimum,
                }})
                row, = result["rows"]
                self.assertLess(row["region_mean"], 34)
                self.assertEqual((row["threshold"], row["exceed_area_km2"], row["observed_area_km2"]), (cutoff, area, 10))
                self.assertAlmostEqual(row["exceed_fraction"], area / 10)
                self.assertEqual(result["metadata"]["event_status"], status)
                self.assertIs(row["event_exceeds"], status == "occurred")

    def test_threshold_event_qualification_and_evidence(self):
        values = np.broadcast_to(np.array([36, 37, 34, np.nan, 38, 39, 40, 41, 34])[:, None, None, None],
                                 (9, 1, 2, 2)).copy()
        values[4, 0, 0, :] = np.nan
        data = self.dataset(values, days=[1, 2, 3, 4, 5, 6, 8, 9, 10])
        windows = data.time.values + np.array([-12, 12])[:, None] * np.timedelta64(1, "h")
        data["time_bounds"] = (("time", "edge"), windows.T)
        data.time.attrs["bounds"] = "time_bounds"
        data.time_bounds.encoding["units"] = "hours since 2023-10-01"
        rule = {"operator": ">", "value": 34, "cadence_hours": 24, "min_samples": 2,
                "min_duration_hours": 48, "min_region_coverage": .8}
        result, _ = self.run_grid("threshold", data, variable="so", threshold=rule)
        rows = result["rows"]
        events = [row for row in rows if row["event_number"]]
        self.assertEqual((result["metadata"]["event_status"], result["metadata"]["event_count"]), ("occurred", 2))
        self.assertEqual([(row["event_start"][8:10], row["event_end"][8:10], row["event_samples"],
                           row["event_peak"], row["event_duration_hours"]) for row in events],
                         [("01", "02", 2, 37, 48), ("08", "09", 2, 41, 48)])
        self.assertTrue(events[0]["event_left_censored"])
        self.assertFalse(events[1]["event_right_censored"])
        self.assertEqual([row["event_exceeds"] for row in rows], [True, True, False, None, None, True, True, True, False])
        self.assertEqual(rows[4]["exceed_fraction"], 1)

        without_bounds, _ = self.run_grid("threshold", data.drop_vars("time_bounds"), variable="so", threshold=rule)
        self.assertEqual((without_bounds["metadata"]["event_status"], without_bounds["metadata"]["event_count"]),
                         ("indeterminate", 0))
        self.assertTrue(any("时间边界" in reason for reason in without_bounds["metadata"]["event_evidence_gaps"]))

        complete, _ = self.run_grid("threshold", data.isel(time=[0, 2, 8]), variable="so", threshold=rule,
                                    dates=["2023-10-01", "2023-10-03", "2023-10-10"])
        self.assertEqual(complete["metadata"]["event_status"], "not_occurred")
        self.assertEqual([row["event_exceeds"] for row in complete["rows"]], [True, False, False])

        missing, _ = self.run_grid("threshold", data, variable="so", dates=["2023-10-03", "2023-10-07"],
                                   threshold={"operator": ">", "value": 34})
        self.assertEqual(missing["metadata"]["event_status"], "indeterminate")
        self.assertEqual(missing["metadata"]["event_missing_dates"], ["2023-10-07"])

    def test_05_section_and_daily_profile_extrema(self):
        data = self.dataset([[[[1., 2.], [4., 5.]], [[3., np.nan], [10., 12.]]],
                             [[[1., 2.], [4., 5.]], [[3., np.nan], [10., 12.]]]])
        report, files = self.run_grid("section", data, variable="so", formats=("json", "png"),
                                      section={"axis": "latitude", "coordinate": 31})
        self.assertEqual(report["metadata"]["section_coordinate"], 30)
        self.assertEqual([row["value"] for row in report["rows"][:4]], [1, 2, 3, None])
        self.assertTrue(files["png"].startswith(b"\x89PNG"))
        data["thetao"] = data.so * -2
        region = {"west": 130, "east": 140, "south": 30, "north": 40}
        report, _ = self.run_grid("profile", data, variables=["thetao", "so"], regions=[region], split_latitude=True)
        records = report["profile_max_abs"]
        self.assertEqual(len(records), 4)
        self.assertTrue(all(record["depth"] == 15 and record["A_coverage"] == 1 / 3 for record in records))
        self.assertEqual([record["variable"] for record in records], ["thetao", "so", "thetao", "so"])
        self.assertAlmostEqual(records[0]["A_minus_B"], 2 * (78 / 7 - 3))
        self.assertAlmostEqual(records[1]["A_minus_B"], 3 - 78 / 7)
