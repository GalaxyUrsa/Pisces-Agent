import csv
from io import BytesIO, StringIO
import json
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

from backend.api import main, reports
from backend.api.report_facts import verified_threshold_events
from backend.create_sample import create_sample
from backend.rag import evidence_index
from backend.react_agent.local_inputs import path_references
from backend.state_maintenance import cleanup, copy_snapshot


class Editor:
    def decide(self, context):
        if not context["input_files"]:
            return {"action": "ask_user", "question": "请补传 NetCDF。"}
        observations = context["observations"]
        if not observations:
            return {"action": "call_tool", "tool": "load_analysis_skill", "arguments": {"name": "ocean-spatiotemporal"}}
        if len(observations) == 1:
            return {"action": "call_tool", "tool": "analyze_ocean_grid", "arguments": {
                "mode": "compare", "files": [context["input_files"][0]["name"]], "variable": "thetao",
                "min_valid_area_fraction": .8,
                "regions": [{"west": west, "east": east, "south": -1, "north": 1}
                            for west, east in [(10, 11), (11, 12)]],
            }}
        observation = observations[-1]
        return {"action": "finish", "answer": "完成", "run_ids": [observation["run_id"]],
                "artifact_ids": [file["artifact_id"] for file in observation["result"]["artifacts"]]}

    def request(self, payload):
        evidence = json.loads(payload["messages"][1]["content"])["evidence"]
        result = {"title": "样例分析报告", "sections": [
            {"section_id": item["section_id"], "heading": "双区差值与覆盖率",
             "asset_ids": [asset["id"] for asset in item["assets"]],
             "fact_ids": [fact["id"] for fact in item["facts"]]} for item in evidence
        ]}
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}]}


class V1PatchTests(unittest.TestCase):
    def test_science_extrema_and_event_replay(self):
        diagnostics = run_path(str(Path(__file__).resolve().parents[2] / "skills/ocean-spatiotemporal/scripts/diagnostics.py"))
        field = np.array([[1., np.inf], [3., np.nan]])
        stats = diagnostics["map_statistics"](field, np.ones((2, 2)), [0, 1], [0, 1])
        self.assertEqual(stats["maximum_value"], 3)
        self.assertEqual(stats["maximum_latitude"], 1)

        rows = {i: {"time": f"2023-01-0{i}", "event_value": 3, "region_mean": 3, "event_exceeds": True,
                    "event_status": "not_occurred", "event_target": "region_mean", "event_operator": ">",
                    "event_threshold": 2, "min_samples": 2} for i in (1, 2, 3)}
        metadata = {"event_status": "not_occurred", "event_count": 0, "event_target": "region_mean",
                    "event_operator": ">", "event_threshold": 2, "min_samples": 2, "cadence_hours": 24}
        self.assertIsNone(verified_threshold_events(rows, metadata))
        for row in rows.values():
            row["min_samples"] = 4
        self.assertEqual(verified_threshold_events(rows, {**metadata, "min_samples": 4}), ([1, 2, 3], [], 3))
        self.assertTrue(reports.report_intent("请生成报告说明为什么出现降温"))
        self.assertEqual(reports.requested_topic("请生成报告说明为什么出现降温"), "")
        self.assertFalse(reports.report_intent("如何生成报告？"))

        scope = {"mode": "compare", "time_signature": "abc", "source_digests": {"same.nc": "abc"}}
        selection = reports.SectionSelection(section_id="A", heading="比较", related_section_ids=["B"], fact_ids=[])
        sections = {"A": {"info": scope}, "B": {"info": {**scope, "time_signature": "def"}}}
        with self.assertRaisesRegex(ValueError, "一致分析范围"):
            reports.related_sections(selection, sections)
        sections["B"]["info"] = {**scope, "source_digests": {"same.nc": "def"}}
        with self.assertRaisesRegex(ValueError, "一致分析范围"):
            reports.related_sections(selection, sections)

    def test_initialize_knowledge_index_with_missing_parent_directory(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            local = root / "empty-checkout/data/rag"
            entries = "".join(f'<entry id="{name}"><canonical_units>1</canonical_units>'
                              f"<description>{name}</description></entry>" for name in sorted(evidence_index.CF_NAMES))
            xml = f"<names><version_number>95</version_number>{entries}</names>".encode()
            (root / "sources.json").write_text(json.dumps([{"id": "cf", "file": "cf.xml", "product": "",
                                                          "url": "https://example.org/cf.xml"}]))
            with patch.multiple(evidence_index, ROOT=root, LOCAL=local), patch.object(evidence_index, "urlopen", return_value=BytesIO(xml)):
                result = evidence_index.ingest(local / "knowledge.sqlite3")
                self.assertEqual(result["chunks"], len(evidence_index.CF_NAMES))

    def test_upload_resume_report_and_restore(self):
        def wait(client, url):
            deadline = monotonic() + 20
            while monotonic() < deadline:
                state = client.get(url).json()["state"]
                if state["status"] != "running":
                    return state
                sleep(.05)
            self.fail("任务等待超时")

        with TemporaryDirectory() as directory:
            root = Path(directory)
            state_path = root / "state"
            sample = create_sample(root / "demo.nc4")
            self.assertEqual(path_references(f"分析 {sample}"), [str(sample)])
            with (patch.object(main, "STATE", state_path), patch.object(main, "DeepSeek", Editor),
                  patch.object(main, "require_model_key"), TestClient(main.app) as client):
                cid = client.post("/v1/conversations").json()["id"]
                base = f"/v1/conversations/{cid}"
                task = client.post(base + "/tasks", data={"goal": "比较两个海域"},
                                   headers={"Idempotency-Key": "analysis"}).json()["id"]
                resource = f"{base}/tasks/{task}"
                question = wait(client, resource)["question"]["id"]
                reply = {"question_id": question, "answer": "使用这份文件"}
                files = {"files": (sample.name, sample.read_bytes(), "application/x-netcdf")}
                for _ in range(2):
                    response = client.post(resource + "/answers/uploads", data=reply, files=files)
                    self.assertEqual(response.status_code, 202, response.text)
                    self.assertEqual(response.json()["id"], task)
                state = wait(client, resource)
                self.assertEqual(state["status"], "succeeded", state)
                self.assertEqual(len(state["answers"]), 1)
                meta = json.loads(state["outputs"][0]["result"]["stdout"])
                self.assertEqual(meta["time_statistic"], "daily_mean_declared")
                self.assertIn("demo.nc4", meta["source_digests"])
                table_file = next(item for item in state["artifacts"] if item["kind"] == "csv")
                table = client.get(f'{resource}/artifacts/{table_file["artifact_id"]}').text
                rows = list(csv.DictReader(StringIO(table)))
                np.testing.assert_allclose([float(row["A_minus_B"]) for row in rows[:3]], [3, 2, 4])
                self.assertEqual(rows[-1]["A_minus_B"], "")
                self.assertIn("覆盖率低于门槛", rows[-1]["comparison_gap"])
                rejected = client.post(base + "/reports", json={"source_task_ids": ["missing"]},
                                       headers={"Idempotency-Key": "wrong-source"})
                self.assertEqual(rejected.status_code, 422)
                report = client.post(base + "/reports", json={"source_task_ids": [task], "report_mode": "brief"},
                                     headers={"Idempotency-Key": "report"}).json()["id"]
                report_url = f"{base}/tasks/{report}"
                self.assertEqual(wait(client, report_url)["report_selection"], "model")
                download = report_url + "/artifacts/report-html"
                html = client.get(download).content
                self.assertIn("最低有效覆盖率为 80.00%", html.decode())
                self.assertIn("覆盖率低于门槛", html.decode())
                second = client.post(base + "/tasks", data={"goal": "待补参"},
                                     headers={"Idempotency-Key": "abandon"}).json()["id"]
                pending = f"{base}/tasks/{second}"
                self.assertEqual(wait(client, pending)["status"], "waiting_input")
                self.assertEqual(client.post(pending + "/abandon").status_code, 204)
                self.assertEqual(wait(client, pending)["status"], "cancelled")
                main.app.state.store.save_bytes(b"unreferenced")
                with self.assertRaisesRegex(RuntimeError, "使用"):
                    cleanup(state_path)

            self.assertEqual(cleanup(state_path)["files"], 1)
            self.assertEqual(cleanup(state_path, apply=True)["files"], 1)
            self.assertEqual(cleanup(state_path)["files"], 0)
            backup = root / "backup"
            restored = root / "restored"
            copy_snapshot(state_path, backup)
            copy_snapshot(backup, restored)
            with patch.object(main, "STATE", restored), TestClient(main.app) as client:
                self.assertEqual(client.get(download).content, html)
