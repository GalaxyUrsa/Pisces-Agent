import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.api.main import app
from backend.api.reports import generate, prepare_sections, report_intent, snapshot, validate_selection
from backend.api.report_facts import Cell, extract_facts
from backend.react_agent.agent import new_task
from backend.react_agent.capabilities import ToolError
from backend.react_agent.conversations import Conversations


class Editor:
    fail_review = False

    def interpret(self, context):
        assert context["goal"] == "把刚才的分析整理成最终报告"
        return {"operation": "report"}

    def request(self, payload):
        material = json.loads(payload["messages"][1]["content"])
        if reviews := material.get("interpretation_review"):
            if self.fail_review:
                raise ToolError("证据复核服务暂不可用。", "MODEL_TIMEOUT")
            accepted = {item["id"]: item["interpretation"] for item in reviews if item["interpretation"].startswith("表格")}
            reply = {"approved_ids": list(accepted), "explanations": accepted}
        elif "clarification" not in material:
            reply = {"analyses": [
                {"section_id": section["section_id"], "heading": "现有记录的适用时次",
                 "fact_ids": [section["facts"][0]["id"]],
                 "text": "表格记录只适用于所列时次。" if material["report_mode"] == "full" else "表格仅覆盖已有时次。"}
                for section in material["evidence"] if section["facts"]
            ]}
        elif not material["clarification"] and len({s["turn"] for s in material["evidence"]}) > 1:
            reply = {"question": "报告写过程图对应的专题，还是新边界的分析？"}
        else:
            if material["clarification"]:
                assert len(material["conversation"]) >= 8 and material["conversation"][0]["goal"] == "最早目标"
            reply = {"title": "<script>报告</script>", "sections": [
                {"section_id": section["section_id"], "heading": "新边界分析",
                 "fact_ids": [fact["id"] for fact in section["facts"]],
                 "paragraphs": [[fact["id"]] for fact in section["facts"]],
                 "asset_ids": [file["id"] for file in section["assets"] if file["name"] == "最终配色.png"]}
                for section in material["evidence"]
            ]}
            if material["report_mode"] == "full":
                for section in reply["sections"]:
                    section["interpretations"] = [
                        {"fact_ids": group, "text": "表格记录只适用于所列时次。" if index == 0 else "风场导致变化。"}
                        for index, group in enumerate(section["paragraphs"])
                    ]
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
                return ident

            def wait(ident):
                for _ in range(150):
                    state = client.get(f"{base}/tasks/{ident}").json()["state"]
                    if state["status"] != "running":
                        return state
                    sleep(.01)
                self.fail("报告任务未结束")

            def submit(key, **options):
                response = client.post(base + "/reports", json=options, headers={"Idempotency-Key": key})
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
            source = add("采用新边界", files=[{"artifact_id": "sheet", "kind": "csv", "name": "数值.csv",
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
            self.assertIn("短摘要", state["question"]["text"])
            client.post(f"{base}/tasks/{ident}/answers", json={"question_id": state["question"]["id"],
                                                               "answer": "完整分析"}).raise_for_status()
            state = wait(ident)
            self.assertIn("新边界", state["question"]["text"])
            client.post(f"{base}/tasks/{ident}/answers", json={"question_id": state["question"]["id"],
                                                               "answer": "你决定"}).raise_for_status()
            state = wait(ident)
            self.assertEqual((state["status"], state["report_mode"]), ("succeeded", "full"))
            html = client.get(f"{base}/tasks/{ident}/artifacts/report-html").text
            for text in ("下载原表", ">1.3</a>", ">0.042</a>", "数据行 14", "2023-10-02 00:00:00",
                         "&lt;script&gt;", 'href="#T8F1-r14-c2"', 'id="T8R1-r1-c2"', "data:image/png;base64,"):
                self.assertIn(text, html)
            self.assertNotIn("过程图.png", html)
            self.assertNotIn("过程2", html)
            self.assertNotIn('id="T8F1-r13-c2"', html)
            self.assertIn('<p class="analysis-paragraph">表格记录只适用于所列时次。</p>', html)
            self.assertNotIn("风场导致变化。", html)
            targets = re.findall(r'\bid="([^"]+)"', html)
            self.assertEqual(len(targets), len(set(targets)))
            self.assertLessEqual(set(re.findall(r'href="#([^"]+)"', html)), set(targets))
            anchors = [html.index(f'id="{name}"') for name in
                       ("summary", "methods", "evidence", "sources")]
            self.assertEqual(anchors, sorted(anchors))
            self.assertLess(anchors[0], html.index('id="T8F2"'))
            self.assertLess(html.index('id="T8F2"'), anchors[1])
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
            with patch.object(Editor, "fail_review", True):
                full = submit("full", report_mode="full", source_task_ids=[source])
                self.assertEqual(wait(full)["status"], "succeeded")
                self.assertEqual(submit("full-reuse", report_mode="full", source_task_ids=[source]), full)
            fallback_html = client.get(f"{base}/tasks/{full}/artifacts/report-html").text
            self.assertNotIn("表格记录只适用于所列时次。", fallback_html)
            self.assertIn(">1.3</a>", fallback_html)
            self.assertEqual(client.post(base + "/reports", json={"report_mode": "brief", "source_task_ids": [source]},
                                         headers={"Idempotency-Key": "full"}).status_code, 409)
            brief = submit("brief", report_mode="brief", source_task_ids=[source])
            self.assertNotEqual(brief, full)
            self.assertEqual(wait(brief)["report_mode"], "brief")
            self.assertEqual(submit("brief-reuse", report_mode="brief", source_task_ids=[source]), brief)
            short_html = client.get(f"{base}/tasks/{brief}/artifacts/report-html").text
            self.assertIn('class="mode">短摘要', short_html)
            self.assertNotIn("表格记录只适用于所列时次。", short_html)
            self.assertIn("下载原表", short_html)
            add("追加了新的结果")
            result = client.post(base + "/tasks", data={"goal": "把刚才的分析整理成最终报告"},
                                 headers={"Idempotency-Key": "three"})
            result.raise_for_status()
            second = result.json()["id"]
            self.assertNotEqual(second, ident)
            state = wait(second)
            self.assertEqual(state["status"], "succeeded")
            self.assertIn("点击「生成结论报告」", state["answer"])
            self.assertEqual(state["artifacts"], [])
            self.assertEqual(client.get(f"{base}/tasks/{second}/artifacts/report-html").status_code, 404)
            self.assertEqual(client.get(f"{base}/tasks/{ident}/artifacts/report-html").text, html)
            self.assertFalse(report_intent("谢谢，可以了"))
            self.assertFalse(report_intent("如何生成报告？"))
            self.assertTrue(report_intent("把刚才的分析整理成短摘要"))

    def test_analyze_and_report_chat_stops_after_analysis(self):
        with (TemporaryDirectory() as directory, patch("backend.api.main.STATE", Path(directory)),
              patch("backend.api.main.require_model_key"),
              patch("backend.api.main.build_agent") as builder,
              patch("backend.api.reports.generate") as render,
              TestClient(app) as client):
            builder.return_value.side_effect = lambda state: {
                **state, "workflow_report": True, "status": "succeeded", "answer": "区域均值为 12。"
            }
            base = f"/v1/conversations/{app.state.store.create()}"
            response = client.post(base + "/tasks", data={
                "goal": "先用本地文件计算区域均值，再生成短摘要结论报告"
            }, headers={"Idempotency-Key": "analysis"})
            response.raise_for_status()
            task_id = response.json()["id"]
            for _ in range(150):
                state = client.get(f"{base}/tasks/{task_id}").json()["state"]
                if state["status"] != "running":
                    break
                sleep(.01)
            self.assertEqual(state["status"], "succeeded")
            self.assertIn("区域均值为 12。", state["answer"])
            self.assertIn("点击「生成结论报告」", state["answer"])
            render.assert_not_called()

    def test_scripted_daily_temperature_report_uses_verified_original_cells(self):
        header = "date A_mean_degC A_coverage B_mean_degC B_coverage A_minus_B_degC note".split()
        rows = [["2020-01-01", 21, 1, 18, 1, 3, "ok"],
                ["2020-01-02", 21, 1, 19, 1, 2, "ok"],
                ["2020-01-03", 22, 1, 18, 1, 4, "ok"],
                ["2020-01-04", 20, .5, 18, 1, "", "blank: A coverage 0.50 < 0.80"]]

        def facts_for(data, columns=header):
            facts, gaps = extract_facts("F", [columns, *data], {}, full=True)
            text = ["".join(p.shown if isinstance(p, Cell) else p for p in fact.text) for fact in facts]
            for fact in facts:
                for part in fact.text:
                    if isinstance(part, Cell):
                        self.assertEqual(part.value, str(data[part.row-1][part.index-1]))
            return text, gaps

        facts, gaps = facts_for(rows)
        self.assertFalse(gaps)
        self.assertIn("3 个可比较日，A 区均较暖，温差为 2–4 °C", facts[0])
        self.assertIn("两区温差缩小到 2 °C", facts[1])
        self.assertIn("两区温差扩大到 4 °C", facts[1])
        self.assertIn("21 升至 22", facts[1])
        self.assertIn("19 降至 18", facts[1])
        self.assertIn("50%，低于 80%", facts[2])
        swapped = [[day, b, bc, a, ac, -d, note] for day, a, ac, b, bc, d, note in rows[:3]]
        self.assertIn("B 区均较暖", facts_for(swapped)[0][0])
        self.assertIn("4 个可比较日", facts_for([*rows[:3], [*rows[3][:5], 2, "ok"]])[0][0])
        self.assertNotIn("升至", "".join(facts_for(rows[:1])[0]))
        self.assertIn("未通过核对", facts_for([[*rows[0][:5], -3, "ok"]])[1][0])
        self.assertIn("单位", facts_for(rows, [*header[:3], "B_mean_K", *header[4:]])[1][0])

    def test_wave_report_links_verified_days_and_removes_duplicate_unanswered(self):
        goal = "根据整月观测判断最值得关注的变化。"
        paragraph = "当天的日中位数和日最大值均居首，说明较高的浪况有多次读数支持。"
        claims = [{"key": "2024-01-02.max", "value": "6", "rank": "highest"},
                  {"key": "2024-01-02.median", "value": "5.5", "rank": "highest"}]

        class WaveEditor:
            model = "qwen3.8-27b"

            def request(self, payload):
                data = json.loads(payload["messages"][1]["content"])
                if "previous_attempts" in data:
                    reply = {"heading": "同一天出现最高的两项日统计", "paragraph": paragraph, "claims": claims}
                elif "paragraph" in data:
                    reply = {"approved": True, "claims": claims, "explanation": paragraph}
                else:
                    reply = {"title": "波高报告", "sections": [
                        {"section_id": "T1F1", "heading": "浮标", "fact_ids": []}],
                        "unanswered": [{"turn_id": "T1", "heading": goal}]}
                return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(reply)}}]}

        with TemporaryDirectory() as directory:
            store = Conversations(Path(directory))
            cid = store.create()
            task = new_task(goal)
            tid = store.begin(cid, "x", task)
            csv = (b"UTC,WVHT_m\n2024-01-01T23:00Z,2\n2024-01-01T23:30Z,3\n"
                   b"2024-01-02T00:00Z,5\n2024-01-02T00:30Z,6\n")
            store.complete(tid, {**task, "status": "succeeded", "artifacts": [
                {"artifact_id": "raw", "name": "波高.csv", "kind": "csv", "mime": "text/csv", "data": csv}]})
            state = {**new_task("制作完整分析报告"), "report_mode": "full", "report_source_tasks": [tid]}
            result = generate(store, cid, "new", state, WaveEditor())
            self.assertTrue(result["observation_audit"]["T1F1"]["published"])
            html = result["artifacts"][0]["data"].decode()
            self.assertIn(paragraph, html)
            self.assertNotIn("缺少可核对的分析证据", html)
            self.assertIn('href="#result-T1F1-2024-01-02"', html)
            self.assertIn('id="result-T1F1-2024-01-02"', html)
            self.assertIn('class="asset report-chart"', html)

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
        turns = [{"id": turn, "task_id": turn, "status": "succeeded", "goal": goal, "runs": [],
                  "assets": [{"id": turn + "F1", "kind": "csv"}]}
                 for turn, goal in [("T1", "比较旧区"), ("T2", "改用新边界重算")]]
        assets = {turn + "F1": {"rows": table, "analysis": {"variable": "盐度", "mode": "profile"}}
                  for turn in ("T1", "T2")}
        sections, skipped = prepare_sections(turns, assets)
        self.assertEqual(skipped, [])
        self.assertEqual([section["id"] for section in sections], ["T1F1", "T2F1"])
        turns[-1]["supersedes_task_id"] = "T1"
        sections, skipped = prepare_sections(turns, assets)
        self.assertEqual(skipped, ["T1"])
        self.assertEqual([section["id"] for section in sections], ["T2F1"])
        with self.assertRaisesRegex(ValueError, "不存在"):
            validate_selection({"title": "剖面", "sections": [
                {"section_id": "T1F1", "heading": "旧剖面", "fact_ids": []}
            ]}, sections)
