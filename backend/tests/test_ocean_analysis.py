import csv
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import xarray as xr

from backend.react_agent.capabilities import ToolError
from backend.react_agent.local_inputs import file_info
from backend.react_agent.ocean_analysis import AnalyzeOceanGrid, analyze_ocean_grid


class OceanAnalysisTests(unittest.TestCase):
    def test_time_series_defaults_to_common_ocean_variables_in_one_delivery(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            files = {}
            dims = ("time", "depth", "latitude", "longitude")
            names = ("thetao", "so", "uo", "vo")
            for day in (2, 3):
                values = {name: (dims, np.full((1, 1, 2, 2), 10 * i + day, dtype=float))
                          for i, name in enumerate(names)}
                if day == 2:
                    values["sound_speed"] = values["thetao"]
                ds = xr.Dataset(values, coords={"time": [np.datetime64(f"2023-10-0{day}")], "depth": [0.5],
                                               "latitude": [32., 45.], "longitude": [129., 141.]})
                path = root / f"day{day}.nc"
                ds.to_netcdf(path, engine="h5netcdf")
                files[path.name] = file_info(path)
            params = AnalyzeOceanGrid(mode="time_series", files=list(files))
            result = analyze_ocean_grid(
                **params.model_dump(exclude={"input_ref_ids"}), formats=["png", "csv"], local_files=files,
                references={}, file_limit=2, byte_limit=2_000_000,
            )
            analysis = json.loads(result["stdout"])
            self.assertEqual(list(analysis["series"]), list(names))
            self.assertEqual(analysis["time_count"], 2)
            self.assertIsNone(analysis["depth_units"])
            for name in names:
                self.assertAlmostEqual(analysis["series"][name]["last_minus_first"], 1)
                self.assertIsNone(analysis["series"][name]["units"])
            artifacts = {item["kind"]: item["data"] for item in result["artifacts"]}
            self.assertEqual(set(artifacts), {"csv", "png"})
            rows = list(csv.DictReader(artifacts["csv"].decode().splitlines()))
            self.assertEqual(len(rows), 2)
            self.assertAlmostEqual(float(rows[0]["so_mean"]), 12)
            self.assertAlmostEqual(float(rows[1]["vo_coverage"]), 1)

    def test_weighted_difference_and_missing_cells_in_sandbox(self):
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "ocean.nc"
            dataset = xr.Dataset(
                {"so": (("time", "depth", "latitude", "longitude"),
                        np.array([[[[1, 4, 6, np.nan], [3, 8, np.nan, np.nan]]]]))},
                coords={"time": [np.datetime64("2023-10-02")], "depth": [0.5],
                        "latitude": [0.0, 60.0], "longitude": [120.0, 121.0, 122.0, 123.0]},
            )
            dataset.to_netcdf(path, engine="h5netcdf")
            regions = [
                {"west": 120, "east": 121, "south": 0, "north": 60},
                {"west": 122, "east": 123, "south": 0, "north": 60},
            ]
            params = AnalyzeOceanGrid(mode="compare", files=[path.name], variable="so", regions=regions)
            options = params.model_dump(exclude={"input_ref_ids"})
            def execute(**changes):
                return analyze_ocean_grid(
                    **{**options, **changes}, formats=["csv", "png"],
                    local_files={path.name: file_info(path)}, references={},
                    file_limit=2, byte_limit=2_000_000,
                )
            result = execute(files=[str(path)])
            artifacts = {item["kind"]: item["data"] for item in result["artifacts"]}
            row = next(csv.DictReader(artifacts["csv"].decode().splitlines()))
            weight = math.sin(math.pi / 6)
            self.assertAlmostEqual(float(row["A_mean"]), (5 + 11 * weight) / (2 + 2 * weight))
            self.assertAlmostEqual(float(row["B_mean"]), 6)
            self.assertAlmostEqual(float(row["B_coverage"]), 1 / (2 + 2 * weight))
            self.assertAlmostEqual(float(row["A_minus_B"]), float(row["A_mean"]) - 6)
            self.assertTrue(artifacts["png"].startswith(b"\x89PNG"))
            report = json.loads(result["stdout"])
            self.assertIsNone(report["units"])
            self.assertEqual(report["actual_depth"], .5)
            self.assertNotIn("missing from font", result["stderr"])
            with self.assertRaisesRegex(ToolError, "深度坐标未声明单位"):
                execute(depth=.5)
            with self.assertRaisesRegex(ToolError, "可用日期"):
                execute(dates=["2023-10-03"])
            empty = execute(regions=[regions[0], {**regions[1], "west": 122.5}])
            record = json.loads(empty["stdout"])["preview"][0]
            self.assertIsNone(record["A_minus_B"])
            self.assertEqual(record["B_coverage"], 0)

    def test_flow_cancellation_official_sound_speed_and_map_dates(self):
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "physical.nc"
            shape = (7, 2, 2, 4)
            dims = ("time", "depth", "latitude", "longitude")
            east = np.broadcast_to([1., -1., 2., 2.], shape)
            north = np.zeros(shape)
            salt = np.broadcast_to(np.array([34.7118, 35.0256])[None, :, None, None], shape)
            temp = np.broadcast_to(np.array([28.7856, 22.8103])[None, :, None, None], shape)
            dataset = xr.Dataset(
                {"uo": (dims, east, {"units": "m s-1"}),
                 "vo": (dims, north, {"units": "cm/s"}),
                 "sa": (dims, salt, {"standard_name": "sea_water_absolute_salinity", "units": "g/kg"}),
                 "ct": (dims, temp, {"standard_name": "sea_water_conservative_temperature", "units": "degC"}),
                 "thetao": (dims, temp), "so": (dims, salt)},
                coords={"time": np.arange("2023-10-01", "2023-10-08", dtype="datetime64[D]"),
                        "depth": ("depth", [10., 125.], {"units": "dbar", "standard_name": "sea_water_pressure"}),
                        "latitude": [0., 60.], "longitude": [120., 121., 122., 123.]},
            )
            dataset.to_netcdf(path, engine="h5netcdf")
            a = {"west": 120, "east": 121, "south": 0, "north": 60}
            b = {"west": 122, "east": 123, "south": 0, "north": 60}

            def execute(formats=("csv",), **kwargs):
                params = AnalyzeOceanGrid(files=[path.name], **kwargs)
                return analyze_ocean_grid(
                    **params.model_dump(exclude={"input_ref_ids"}), formats=formats,
                    local_files={path.name: file_info(path)}, references={}, file_limit=3, byte_limit=4_000_000,
                )

            flow = execute(mode="profile", current={"eastward": "uo", "northward": "vo"}, regions=[a, b],
                           dates=["2023-10-01"], formats=("csv", "png"))
            sample = json.loads(flow["stdout"])
            first = sample["preview"][0]
            self.assertEqual(len(sample["preview"]), 2)
            self.assertAlmostEqual(first["A_mean"], 1)
            self.assertAlmostEqual(first["A_vector_speed"], 0)
            self.assertIsNone(first["A_direction"])
            self.assertAlmostEqual(first["B_direction"], 90)
            self.assertAlmostEqual(first["A_minus_B"], -1)
            self.assertEqual(first["A_coverage"], 1)
            flow_map = execute(mode="map", current={"eastward": "uo", "northward": "vo"},
                               dates=["2023-10-01"], formats=("png",))
            self.assertTrue(flow_map["artifacts"][0]["data"].startswith(b"\x89PNG"))

            sound = execute(mode="profile", sound_speed={"temperature": "ct", "salinity": "sa"},
                            dates=["2023-10-01"], regions=[a])
            sample = json.loads(sound["stdout"])
            self.assertEqual(sample["depth_units"], "dbar")
            self.assertAlmostEqual(sample["preview"][0]["region_mean"], 1542.426412426373, places=8)
            self.assertAlmostEqual(sample["preview"][1]["region_mean"], 1530.801535436184, places=8)
            with self.assertRaisesRegex(ToolError, "温度类型.*温度单位.*盐度类型.*盐度单位"):
                execute(mode="profile", sound_speed={"temperature": "thetao", "salinity": "so"})

            maps = execute(mode="map", variable="sa", formats=("png",))
            self.assertEqual(json.loads(maps["stdout"])["map_dates"], [
                "2023-10-01T00:00:00", "2023-10-07T00:00:00",
            ])
