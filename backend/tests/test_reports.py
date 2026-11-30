import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.api.main import app
from backend.api.reports import prepare_sections, report_intent, snapshot, validate_selection
from backend.api.report_facts import extract_facts
from backend.react_agent.agent import new_task


class Editor:
    def request(self, payload):
        material = json.loads(payload["messages"][1]["content"])
        turns = material["conversation"]
        if not material["clarification"]:
            reply = {"question": "报告写过程图对应的专题，还是新边界的分析？"}
        else:
            assert len(turns) >= 8 and turns[0]["goal"] == "最早目标"
            reply = {"title": "<script>报告</script>", "sections": [
                {"section_id": section["section_id"], "heading": "新边界分析",
                 "fact_ids": [fact["id"] for fact in section["facts"]],
                 "paragraphs": [[fact["id"]] for fact in section["facts"]],
                 "asset_ids": [file["id"] for file in section["assets"] if file["name"] == "最终配色.png"]}
                for section in material["evidence"]
            ]}
        return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(reply)}}]}


class ReportTests(unittest.TestCase):
    def test_snapshot_clarification_version_and_download(self):
        with (TemporaryDirectory() as directory, patch("backend.api.main.STATE", Path(directory)),
              patch("backend.api.main.DeepSeek", Editor), patch("backend.api.main.require_model_key"),
              TestClient(app) as client):
            store = app.state.store
            cid = store.create()
            base = f"/v1/conversations/{cid}"

            def add(goal, status="succeeded", files=(), run=None):
                state = new_task(goal)
                ident = store.begin(cid, "x", state)
                store.complete(ident, {**state, "status": status, "artifacts": list(files), "answer": goal,
                                       "steps": [{"observation": run}] if run else [], "outputs": [run] if run else []})

            def wait(ident):
                for _ in range(150):
                    state = client.get(f"{base}/tasks/{ident}").json()["state"]
                    if state["status"] != "running":
                        return state
                    sleep(.01)
                self.fail("报告任务未结束")

            def submit(key):
                response = client.post(base + "/reports", json={}, headers={"Idempotency-Key": key})
                response.raise_for_status()
                return response.json()["id"]

            add("最早目标")
            for i in range(6):
                add(f"过程{i}", "failed" if i == 2 else "succeeded", files=[{
                    "artifact_id": "other", "kind": "png", "name": "过程图.png",
                    "mime": "image/png", "data": b"other",
                }] if i == 0 else [])
            rows = "时间,盐度\n" + "\n".join(f"{i},{i / 10}" for i in range(14))
            image = {"artifact_id": "final-plot", "kind": "png", "name": "最终配色.png",
                     "mime": "image/png", "data": b'\x89PNG\r\n\x1a\n'}
            add("采用新边界", files=[{"artifact_id": "sheet", "kind": "csv", "name": "数值.csv",
                                  "mime": "text/csv", "data": rows.encode()}, image], run={
                "run_id": "final", "status": "succeeded", "tool": "analyze_ocean_grid", "arguments": {"mode": "compare"},
                "result": {"stdout": json.dumps({
                    "variable": "声速", "units": "m/s", "actual_depth": 1., "depth_units": "m",
                    "time_start": "2023-10-02T00:00:00", "time_end": "2023-10-02T00:00:00",
                    "preview": [{"row": 1, "time": "2023-10-02T00:00:00", "A_minus_B": 0.042}],
                }), "artifacts": [image]},
            })
            ident = submit("one")
            state = wait(ident)
            self.assertEqual(state["status"], "waiting_input")
            self.assertEqual(submit("one"), ident)
            client.post(f"{base}/tasks/{ident}/answers", json={"question_id": state["question"]["id"],
                                                               "answer": "你决定"}).raise_for_status()
            self.assertEqual(wait(ident)["status"], "succeeded")
            html = client.get(f"{base}/tasks/{ident}/artifacts/report-html").text
            for text in ("下载原表", ">1.3</a>", ">0.042</a>", "数据行 14", "2023-10-02 00:00:00",
                         "&lt;script&gt;", 'href="#T8F1-r14-c2"', 'id="T8R1-r1-c2"', "data:image/png;base64,"):
                self.assertIn(text, html)
            self.assertNotIn("过程图.png", html)
            self.assertNotIn("过程2", html)
            self.assertNotIn('id="T8F1-r13-c2"', html)
            self.assertEqual(html.count(">0.042</a>"), 1)
            anchors = [html.index(f'id="{name}"') for name in
                       ("abstract", "problem", "method", "findings", "discussion", "conclusion", "sources")]
            self.assertEqual(anchors, sorted(anchors))
            self.assertLess(anchors[3], html.index('id="T8F2"'))
            self.assertLess(html.index('id="T8F2"'), anchors[4])
            turns, assets = snapshot(store, cid, ident)
            sections, _ = prepare_sections(turns, assets)
            bad = {"title": "历史专题", "sections": [
                {"section_id": sections[0]["id"], "heading": "剖面", "fact_ids": ["T8F1-unknown"]}
            ]}
            with self.assertRaisesRegex(ValueError, "其他范围"):
                validate_selection(bad, sections)
            # Fictional claims cannot be published through the model's selection schema.
            bad["sections"][0]["conclusion"] = "温跃层造成了这一变化"
            with self.assertRaisesRegex(ValueError, "conclusion"):
                validate_selection(bad, sections)
            fact = sections[0]["facts"]
            self.assertEqual(fact, [])
            available = next(section for section in sections if section["facts"])
            valid_id = available["facts"][0].id
            with self.assertRaisesRegex(ValueError, "段落"):
                validate_selection({"title": "历史专题", "sections": [
                    {"section_id": available["id"], "heading": "剖面", "fact_ids": [valid_id],
                     "paragraphs": [[valid_id, "unverified"]]}
                ]}, sections)
            self.assertEqual(submit("two"), ident)
            add("追加了新的结果")
            result = client.post(base + "/tasks", data={"goal": "把刚才的分析整理成最终报告"},
                                 headers={"Idempotency-Key": "three"})
            result.raise_for_status()
            second = result.json()["id"]
            self.assertNotEqual(second, ident)
            self.assertEqual(wait(second)["kind"], "report")
            self.assertEqual(client.get(f"{base}/tasks/{ident}/artifacts/report-html").text, html)
            self.assertFalse(report_intent("谢谢，可以了"))
            self.assertFalse(report_intent("如何生成报告？"))

    def test_threshold_inconsistent_denominator_and_picture_only(self):
        header = ("time threshold operator observed_area_km2 exceed_area_km2 exceed_fraction "
                  "event_value event_exceeds").split()
        facts, gaps = extract_facts("T1F1", [header, ["2023-10-05", "34", ">", "100", "87", ".08", "35", "false"]],
                                    {"mode": "threshold"})
        self.assertEqual(facts, [])
        self.assertTrue(any("分母" in gap for gap in gaps))
        self.assertTrue(any("区域均值" in gap for gap in gaps))
        turn = {"id": "T1", "status": "succeeded", "goal": "看图", "runs": [],
                "assets": [{"id": "T1F1", "kind": "png"}]}
        sections, _ = prepare_sections([turn], {"T1F1": {"kind": "png"}})
        self.assertEqual(sections[0]["assets"], ["T1F1"])
        self.assertEqual(sections[0]["facts"], [])
        self.assertIn("量化记录", sections[0]["gaps"][0])

    def test_later_correction_replaces_earlier_scope(self):
        table = [["time", "depth", "A_minus_B", "A_coverage", "B_coverage"],
                 ["2023-10-02", "4", "1", "1", "1"]]
        turns = [{"id": turn, "status": "succeeded", "goal": goal, "runs": [],
                  "assets": [{"id": turn + "F1", "kind": "csv"}]}
                 for turn, goal in [("T1", "比较旧区"), ("T2", "改用新边界重算")]]
        assets = {turn + "F1": {"rows": table, "analysis": {"variable": "盐度", "mode": "profile"}}
                  for turn in ("T1", "T2")}
        sections, skipped = prepare_sections(turns, assets)
        self.assertEqual(skipped, ["T1"])
        self.assertEqual([section["id"] for section in sections], ["T2F1"])
        with self.assertRaisesRegex(ValueError, "不存在"):
            validate_selection({"title": "剖面", "sections": [
                {"section_id": "T1F1", "heading": "旧剖面", "fact_ids": []}
            ]}, sections)
