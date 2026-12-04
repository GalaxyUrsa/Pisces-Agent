import unittest

from pydantic import ValidationError

from backend.api.reports import REPORT_INSTRUCTIONS
from backend.react_agent.agent import build_agent, new_task
from backend.react_agent.capabilities import ToolError
from backend.react_agent.ocean_analysis import LoadAnalysisSkill, load_analysis_skill
from backend.react_agent.skill_catalog import ROOT, list_skills, search_skills
from backend.tests.test_agent import Script
from backend.tests.test_planning import call, route, step


class SkillCatalogTests(unittest.TestCase):
    def test_discovery_and_boundaries(self):
        for query in ("算八月温度距平", "ANOMALY", "climatology-anomaly"):
            row = search_skills(query)["matches"][0]
            self.assertEqual(row["entry"]["topic"], "climatology_anomaly")
            self.assertEqual(row["status"], "已接入")
        self.assertEqual(search_skills("threshold_events")["matches"][0]["id"], "ocean-threshold-events")
        self.assertFalse(search_skills("距平", category="事件检测")["matches"])
        rows = search_skills("", "事件检测", True)["matches"]
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(r["category"] == "事件检测" for r in rows))
        self.assertIn("仅参考", search_skills("涡旋追踪")["notice"])
        row = search_skills("eddy tracking", include_reference=True)["matches"][0]
        self.assertEqual(row["id"], "ocean_eddy_tracking")
        self.assertEqual(row["reference_path"], "oceanmind-ant/ocean-eddy-tracking/SKILL.md")
        self.assertTrue((ROOT / row["reference_path"]).is_file())
        self.assertFalse({"entry", "instructions"} & row.keys())
        report = search_skills("结论报告")["matches"][0]
        self.assertEqual(report["entry"]["service"], "report")
        self.assertEqual(REPORT_INSTRUCTIONS, ROOT / "ocean-analysis-report/SKILL.md")
        for name in (row["id"], report["id"]):
            with self.assertRaises(ValidationError):
                LoadAnalysisSkill(name=name)
            with self.assertRaises(ToolError):
                load_analysis_skill(name)
        self.assertEqual(load_analysis_skill("ocean-spatiotemporal", "threshold_events")["instructions"],
                         load_analysis_skill("ocean-threshold-events")["instructions"])

    def test_plan_discovers_before_submission(self):
        def plan(context):
            found = context["observations"][0]["result"]["matches"][0]
            arguments = {k: v for k, v in found["entry"].items() if k != "tool"}
            return {"action": "submit_plan", "steps": [step("method", "load_analysis_skill", arguments=arguments)]}

        model = Script(call("search_skills", query="断面输运"), plan,
                       call("load_analysis_skill", "method", name="ocean-spatiotemporal", topic="transect_transport"),
                       {"action": "finish", "answer": "已取得断面输运规程。"})
        state = build_agent(model, {}, ocean_skill=True, route_model=lambda _: route("PLAN"))(new_task("查输运规程"))
        self.assertEqual(state["status"], "succeeded")
        self.assertEqual(len(state["plan"]["steps"]), 1)
        self.assertFalse(any(step["decision"].get("tool") == "list_skills" for step in state["steps"]))

    def test_complete_catalog_contains_only_discovery_fields(self):
        local = list_skills()["skills"]
        full = list_skills(include_reference=True)["skills"]
        self.assertEqual(len(local), 9)
        self.assertEqual(len(full), 72)
        self.assertEqual(len({row["id"] for row in full}), 72)
        self.assertEqual(sum(row["status"] == "仅参考" for row in full), 63)
        self.assertTrue(all(set(row) == {"id", "name", "description", "status"} for row in full))

    def test_fallback_after_unsuitable_candidates_and_scope_limit(self):
        for query in ("距坪", "比往年同月高多少", "两期差分"):
            with self.subTest(query=query):
                def expand(context):
                    matches = context["observations"][-1]["result"]["matches"]
                    if query == "两期差分":
                        self.assertEqual(matches[0]["id"], "change_section")
                    else:
                        self.assertFalse(matches)
                    return call("list_skills")

                def choose(context):
                    rows = context["observations"][-1]["result"]["skills"]
                    row = next(row for row in rows if row["id"] == "climatology_anomaly")
                    return call("search_skills", query=row["id"])

                model = Script(call("search_skills", query=query), expand, choose,
                               call("load_analysis_skill", name="ocean-spatiotemporal", topic="climatology_anomaly"),
                               call("list_skills", include_reference=False),
                               call("list_skills", include_reference=True),
                               {"action": "finish", "answer": "同期距平"})
                state = build_agent(model, {}, ocean_skill=True)(new_task("核对同月基准"))
                observations = [step["observation"] for step in state["steps"] if step.get("observation")]
                self.assertEqual(state["status"], "succeeded")
                self.assertEqual(observations[4]["code"], "SKILL_LIST_ALREADY_SHOWN")
                self.assertEqual(len(observations[5]["result"]["skills"]), 72)

    def test_plan_combines_only_selected_skills(self):
        def plan(context):
            self.assertEqual(len(context["observations"][1]["result"]["skills"]), 9)
            entries = [o["result"]["matches"][0]["entry"] for o in context["observations"][2:]]
            return {"action": "submit_plan", "steps": [
                step(entry["topic"], entry["tool"], arguments={
                    field: entry[field] for field in ("name", "topic")
                }) for entry in entries
            ]}

        model = Script(call("search_skills", query="暖水流经断面"),
                       call("list_skills"), call("search_skills", query="transect_transport"),
                       call("search_skills", query="climatology_anomaly"), plan,
                       call("load_analysis_skill", "transect_transport", name="ocean-spatiotemporal",
                            topic="transect_transport"),
                       call("load_analysis_skill", "climatology_anomaly", name="ocean-spatiotemporal",
                            topic="climatology_anomaly"),
                       {"action": "finish", "answer": "已核对两个规程"})
        state = build_agent(model, {}, ocean_skill=True, route_model=lambda _: route("PLAN"))(
            new_task("确定断面输运和温度距平方法"))
        self.assertEqual(state["status"], "succeeded")
        self.assertEqual([row["spec"]["id"] for row in state["plan"]["steps"]],
                         ["transect_transport", "climatology_anomaly"])
