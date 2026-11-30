import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import xarray as xr
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.react_agent.agent import build_agent, new_task
from backend.react_agent.capabilities import ToolError
from backend.tests.model_fixtures import OfflineModel


class PartialAnalysis:
    def decide(self, context):
        if context["goal"] == "改用 10 月 2 日，查看上一轮的结果":
            failure = next(turn["failure"] for turn in reversed(context["conversation_history"]) if "failure" in turn)
            artifact = failure["artifacts"][0]
            assert failure["code"] == "NETCDF_DATE_UNAVAILABLE" and "2023-10-02" in failure["message"]
            ref = artifact["artifact_id"]
            assert ref in {file["id"] for file in context["historical_files"]}
            if not context["observations"]:
                return OfflineModel.call("run_python", input_data=None, input_ref_ids=[ref],
                                         code=f"print(input_refs[{ref!r}].read_text())")
            result = context["observations"][-1]
            assert "时间,温度" in result["result"]["stdout"]
            return {"action": "finish", "answer": "已复用上一轮 CSV", "run_ids": [result["run_id"]]}
        if not context["observations"]:
            return OfflineModel.call("load_analysis_skill", name="ocean-spatiotemporal")
        if len(context["observations"]) == 1:
            return OfflineModel.call("run_python", input_data=None,
                                     code="(output_dir / 'previous.csv').write_text('时间,温度\\n2023-10-02,18.5\\n')")
        return OfflineModel.call("analyze_ocean_grid", variable="thetao", mode="map", files=["two.nc"],
                                 dates=["2023-10-09"])

    def request(self, _):
        raise ToolError("阿里云百炼请求受到限流，请稍后再试。", "RATE_LIMITED",
                        {"http_status": 429, "request_id": "report-429", "phase": "http_response",
                         "prompt": "hidden upstream content"})


class FailureDiagnosticsTests(unittest.TestCase):
    def wait(self, client, path):
        for _ in range(300):
            state = client.get(path).json()["state"]
            if state["status"] != "running":
                return state
            time.sleep(.02)
        self.fail("任务未结束")

    def test_terminal_validation_and_internal_error(self):
        class BadAction:
            def decide(self, _):
                return {"action": "call_tool", "arguments": {}}
        result = build_agent(BadAction(), {})(new_task("诊断"))
        self.assertEqual(result["error_code"], "INVALID_MODEL_ACTION")
        self.assertIn("tool", result["error"])
        self.assertEqual(result["error_details"]["stage"], "model_action")

        with (tempfile.TemporaryDirectory() as root, patch("backend.api.main.STATE", Path(root)),
              patch("backend.api.main.require_model_key"),
              patch("backend.api.main.build_agent", side_effect=RuntimeError("private internal details")),
              TestClient(app) as client, self.assertLogs("uvicorn.error.pisces", level="ERROR") as logs):
            ident = client.post("/v1/conversations").json()["id"]
            endpoint = f"/v1/conversations/{ident}/tasks"
            task = client.post(endpoint, data={"goal": "诊断"}, headers={"Idempotency-Key": "one"}).json()["id"]
            failure = self.wait(client, f"{endpoint}/{task}")["diagnostic"]
            self.assertEqual((failure["code"], failure["stage"], failure["task_id"]),
                             ("INTERNAL_ERROR", "runtime", task))
            self.assertIn(task, "\n".join(logs.output))
            self.assertNotIn("private internal details", str(failure) + str(logs.output))

    def test_legacy_error_normalizes_without_inventing_a_cause(self):
        with (tempfile.TemporaryDirectory() as root, patch("backend.api.main.STATE", Path(root)),
              TestClient(app) as client):
            store = app.state.store
            cid = store.create()
            task_id = store.begin(cid, "历史模型", new_task("旧任务"))
            store.fail(task_id, "旧版提示。")
            state = client.get(f"/v1/conversations/{cid}").json()["tasks"][0]["state"]
            self.assertEqual(state["diagnostic"]["message"], "旧版提示。")
            self.assertEqual(state["diagnostic"]["stage"], "task")

    def test_failed_netcdf_step_can_be_continued_or_reported_from_saved_csv(self):
        with (tempfile.TemporaryDirectory() as root, patch("backend.api.main.STATE", Path(root) / "store"),
              patch("backend.api.main.require_model_key"), patch("backend.api.main.DeepSeek", PartialAnalysis),
              TestClient(app) as client):
            source = Path(root) / "two.nc"
            data = xr.Dataset({"thetao": (("time", "latitude", "longitude"), np.full((1, 2, 2), 18.5))},
                              coords={"time": np.array(["2023-10-02"], dtype="datetime64[D]"),
                                      "latitude": [10., 11.], "longitude": [120., 121.]})
            data.to_netcdf(source, engine="h5netcdf")
            ident = client.post("/v1/conversations").json()["id"]
            endpoint = f"/v1/conversations/{ident}/tasks"

            def submit(goal, key, **options):
                response = client.post(endpoint, data={"goal": goal}, headers={"Idempotency-Key": key}, **options)
                response.raise_for_status()
                return f'{endpoint}/{response.json()["id"]}'

            failed = submit("先生成统计表，再绘制请求时次地图", "first",
                            files=[("files", ("two.nc", source.read_bytes(), "application/octet-stream"))])
            state = self.wait(client, failed)
            self.assertEqual(state["status"], "blocked")
            failure = state["diagnostic"]
            self.assertEqual(failure["code"], "NETCDF_DATE_UNAVAILABLE")
            self.assertEqual(failure["details"]["tool"], "analyze_ocean_grid")
            self.assertEqual(failure["details"]["attempts"], 2)
            self.assertIn("2023-10-02", failure["message"])
            self.assertNotIn("Traceback", str(failure))
            self.assertNotIn("stderr", state["steps"][-1]["observation"]["details"])
            artifact = failure["artifacts"][0]
            self.assertEqual(artifact["name"], "previous.csv")
            self.assertIn("18.5", client.get(f"{failed}/artifacts/{artifact['artifact_id']}").text)

            report_path = submit("沿用已生成的 CSV，只出报告", "report")
            report = self.wait(client, report_path)
            self.assertEqual((report["status"], report["report_selection"]), ("succeeded", "automatic"))
            self.assertEqual(report["diagnostic"]["code"], "RATE_LIMITED")
            self.assertEqual(report["diagnostic"]["details"]["request_id"], "report-429")
            self.assertNotIn("hidden upstream content", str(report))
            html = client.get(f"{report_path}/artifacts/report-html")
            html.raise_for_status()
            self.assertIn("18.5", html.text)

            corrected = submit("改用 10 月 2 日，查看上一轮的结果", "second")
            continued = self.wait(client, corrected)
            self.assertEqual(continued["status"], "succeeded")
            self.assertEqual(continued["answer"], "已复用上一轮 CSV")
            self.assertNotIn("diagnostic", continued)
