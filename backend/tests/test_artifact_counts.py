import json
from unittest import TestCase
from unittest.mock import patch

from backend.react_agent.agent import build_agent, new_task
from backend.tests.test_agent import Script


class RequestedArtifactTests(TestCase):
    def analysis(self, requested_goal, stamps):
        name = "x.nc"
        call = {"action": "call_tool", "tool": "analyze_ocean_grid",
                "arguments": {"mode": "map", "variable": "thetao", "files": [name]},
                "required_artifacts": {"png": 3}}
        loaded = {"action": "call_tool", "tool": "load_analysis_skill",
                  "arguments": {"name": "ocean-spatiotemporal"}}

        def finish(context):
            files = [file["artifact_id"] for obs in context["observations"] for file in obs["result"].get("artifacts", [])]
            return {"action": "finish", "answer": "完成", "artifact_ids": files}

        replies = [{"stdout": json.dumps({"mode": "map", "map_dates": dates}),
                    "artifacts": [{"kind": "png", "name": "图.png", "size": 3, "data": b"png"}]}
                   for dates in stamps]
        with patch("backend.react_agent.agent.analyze_ocean_grid", side_effect=replies):
            return build_agent(Script(loaded, *([call] * len(stamps)), finish, finish),
                               {}, ocean_skill=True)(new_task(requested_goal, uploads={name: b"nc"}))

    def test_panel_count_is_planning_only(self):
        result = self.analysis("附两天的温度图", [["2023-10-02T00:00:00", "2023-10-03T00:00:00"]])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["planned_artifacts"], {"png": 3})
        self.assertEqual(len(result["artifacts"]), 1)

    def test_two_files_and_distinct_dates_required(self):
        goal = "两天分别导出两个 PNG"
        first, second = "2023-10-02T00:00:00", "2023-10-03T00:00:00"
        self.assertEqual(self.analysis(goal, [[first, second]])["status"], "blocked")
        duplicate = self.analysis(goal, [[first], [first]])
        self.assertEqual(duplicate["status"], "blocked")
        self.assertIn("每个日期", duplicate["error"])
        self.assertEqual(self.analysis(goal, [[first], [second]])["status"], "succeeded")
