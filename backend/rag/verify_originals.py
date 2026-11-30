"""Check repeatability, version retention and local preview/download routes."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
from unittest.mock import patch
from urllib.request import urlopen

from . import evidence_index, web
from .ocean_rag import search


def main():
    with tempfile.TemporaryDirectory() as directory:
        local = Path(directory)
        database = local / "verification.sqlite3"
        sources = {name: (evidence_index.LOCAL / name).read_bytes()
                   for name in ("pum.pdf", "quid.pdf", "cf.xml")}
        for name, payload in sources.items():
            (local / name).write_bytes(payload)

        def download(url, **_):
            if url.endswith(".xml"):
                source = sources["cf.xml"]
                revised = source.replace(b"<version_number>95</version_number>",
                                         b"<version_number>96</version_number>", 1)
                assert revised != source
                return BytesIO(revised)
            return BytesIO(sources["quid.pdf" if "/QUID/" in url else "pum.pdf"])

        with patch.object(evidence_index, "LOCAL", local):
            original = evidence_index.ingest(database)
            row = search(database, "PUM 的 sithick 单位是什么")["evidence"][0]
            cf = search(database, "CF 的绝对盐度单位是什么")["evidence"][0]
            assert [anchor["page"] for anchor in row["anchors"]] == [10, 11]
            assert "sea_ice_thickness" in row["excerpt"]
            assert evidence_index.ingest(database)["index_version"] == original["index_version"]
            with patch.object(evidence_index, "urlopen", download):
                refreshed = evidence_index.ingest(database, refresh=True)
            assert refreshed["index_version"] != original["index_version"]
            assert evidence_index.ingest(database)["index_version"] == refreshed["index_version"]
            assert evidence_index.original_for(database, cf["chunk_id"])[1] == sources["cf.xml"]
            new_cf = search(database, "CF 的绝对盐度单位是什么")["evidence"][0]
            assert new_cf["document_version"] == "96" and new_cf["chunk_id"] != cf["chunk_id"]

            with web.RagServer((web.ADDRESS, 0), web.RagHandler) as server:
                port = server.server_address[1]
                base = f"http://{web.ADDRESS}:{port}"
                with patch.multiple(web, PORT=port, ORIGIN=base, DATABASE=database):
                    thread = Thread(target=server.serve_forever, daemon=True)
                    thread.start()
                    try:
                        paragraph = search(database, "QUID 北冰洋海表盐度相对气候学的偏差")["evidence"]
                        paragraph = next(item for item in paragraph if "Arctic where values reach 2 psu" in item["excerpt"])
                        for source, page in ((row, 10), (row, 11), (paragraph, 6)):
                            with urlopen(f'{base}{source["preview_url"]}/{page}') as response:
                                assert response.read().startswith(b"\x89PNG")
                        with urlopen(base + cf["preview_url"]) as response:
                            assert b"sea_water_absolute_salinity" in response.read()
                        for entry in (row, cf, new_cf):
                            with urlopen(base + entry["original_url"]) as response:
                                assert sha256(response.read()).hexdigest() == entry["sha256"]
                    finally:
                        server.shutdown()
                        thread.join()
        with closing(sqlite3.connect(database)) as connection:
            assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    print("原件测试通过：重复导入、版本切换、旧引用、PDF 双页定位、正文定位、XML 原件下载")


if __name__ == "__main__":
    main()
