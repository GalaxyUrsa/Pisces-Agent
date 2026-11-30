"""Install the pinned Natural Earth land dataset for offline drawing."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from backend.paths import BASEMAP_PATH


RELEASE = "v5.1.2"
URL = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{RELEASE}/geojson/ne_10m_land.geojson"
SHA256 = "1ac90796408bc6ad6911d69448485d3c4dbf2190370080368a09976e1c9f7416"
BYTES = 10157965


def write_atomic(path, content):
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            staged.unlink(missing_ok=True)
            raise
    try:
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def install(source=None):
    path = BASEMAP_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if source is not None:
        raw = source.read_bytes()
    elif path.is_file() and path.stat().st_size == BYTES and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256:
        raw = None
    else:
        with urlopen(URL, timeout=60) as response:
            raw = response.read(BYTES + 1)

    if raw is not None:
        if hashlib.sha256(raw).hexdigest() != SHA256:
            raise ValueError("Natural Earth 文件的 SHA-256 不匹配")
        parsed = json.loads(raw)
        if parsed.get("type") != "FeatureCollection" or not parsed.get("features"):
            raise ValueError("缺少预期的陆地矢量数据")
        write_atomic(path, raw)

    manifest = {"name": "Natural Earth 1:10m Land", "release": RELEASE, "url": URL,
                "sha256": SHA256, "crs": "OGC:CRS84", "license": "Public Domain"}
    write_atomic(path.with_suffix(".manifest.json"), (json.dumps(manifest, indent=2) + "\n").encode())
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="用预先下载的同版本 GeoJSON 离线安装")
    args = parser.parse_args()
    print(install(args.source))
