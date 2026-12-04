"""Generate a small, synthetic daily temperature dataset for the workbench."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import xarray as xr

from backend.paths import DATASETS_DIR


def create_sample(destination):
    dates = np.arange("2020-01-01", "2020-01-05", dtype="datetime64[D]")
    values = np.array([[20, 22, 17, 19], [20, 22, 18, 20],
                       [21, 23, 17, 19], [20, np.nan, 17, 19]], dtype=float)
    dataset = xr.Dataset(
        {"thetao": (("time", "depth", "latitude", "longitude"), values.reshape(4, 1, 2, 2).swapaxes(2, 3),
                    {"units": "degC", "standard_name": "sea_water_potential_temperature", "cell_methods": "time: mean"}),
         "time_bounds": (("time", "bounds"), np.column_stack((dates, dates + np.timedelta64(1, "D"))))},
        coords={"time": ("time", dates, {"bounds": "time_bounds"}),
                "depth": ("depth", [0.5], {"units": "m", "positive": "down"}),
                "latitude": ("latitude", [-1, 1], {"units": "degrees_north"}),
                "longitude": ("longitude", [10, 12], {"units": "degrees_east"})},
        attrs={"title": "Pisces-Agent synthetic benchmark", "source": "synthetic, not observations"},
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / "sample.nc"
        unit = "days since 2020-01-01 00:00:00"
        dataset.to_netcdf(staged, engine="h5netcdf", encoding={name: {"units": unit} for name in ("time", "time_bounds")})
        os.link(staged, destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, nargs="?", default=DATASETS_DIR / "pisces-demo.nc")
    print(create_sample(parser.parse_args().destination))
