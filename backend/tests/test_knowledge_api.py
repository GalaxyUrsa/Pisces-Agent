from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.api.knowledge import DATABASE
from backend.api.main import app


class KnowledgeApiTests(unittest.TestCase):
    def test_missing_index_leaves_workbench_available(self):
        with (
            TemporaryDirectory() as directory,
            patch("backend.api.main.STATE", Path(directory)),
            patch("backend.api.knowledge.DATABASE", Path(directory) / "missing.sqlite3"),
            TestClient(app) as client,
        ):
            response = client.post("/v1/knowledge/search", json={"question": "PUM 里 so 的单位"})
            self.assertEqual(response.status_code, 503)
            self.assertEqual(client.get("/v1/conversations").status_code, 200)

    @unittest.skipUnless(DATABASE.is_file(), "需要已导入的本地海洋知识库")
    def test_evidence_leads_to_original(self):
        with TemporaryDirectory() as directory, patch("backend.api.main.STATE", Path(directory)), TestClient(app) as client:
            response = client.post("/v1/knowledge/search", json={
                "question": "PUM 里 so 的单位是什么", "product": "GLORYS12V1",
            })
            self.assertEqual(response.status_code, 200)
            evidence = response.json()["evidence"][0]
            self.assertEqual(evidence["fields"]["units"], "psu")
            self.assertEqual(evidence["anchors"][0]["page"], 10)
            self.assertTrue(client.get(evidence["preview_url"], params={"page": 10}).content.startswith(b"\x89PNG"))
            self.assertEqual(client.get(evidence["preview_url"], params={"page": 11}).status_code, 404)
            original = client.get(evidence["original_url"])
            self.assertEqual(original.status_code, 200)
            self.assertEqual(sha256(original.content).hexdigest(), evidence["sha256"])
            self.assertEqual(client.get("/v1/knowledge/evidence/invalid/original").status_code, 404)
            cf = client.post("/v1/knowledge/search", json={
                "question": "CF 标准里实用盐度的单位是什么",
            }).json()["evidence"][0]
            entry = client.get(cf["preview_url"])
            self.assertEqual(entry.status_code, 200)
            self.assertIn('<entry id="sea_water_practical_salinity">', entry.text)
            none = client.post("/v1/knowledge/search", json={
                "question": "PUM 里 so 的单位是什么", "product": "UNKNOWN",
            })
            self.assertEqual(none.json()["evidence"], [])
            self.assertEqual(client.post("/v1/knowledge/search", json={"question": " "}).status_code, 422)
