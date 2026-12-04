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
        if context["answers"]:
            return {"action": "finish", "answer": "已确认可用日期。"}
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

    def test_unavailable_date_resumes_same_task_and_unpublished_csv_is_private(self):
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
            self.assertEqual(state["status"], "waiting_input")
            self.assertIn("2023-10-02", state["question"]["text"])
            ref = state["steps"][1]["observation"]["result"]["artifacts"][0]["artifact_id"]
            self.assertEqual(client.get(f"{failed}/artifacts/{ref}").status_code, 404)
            continued = client.post(f"{failed}/answers", json={
                "question_id": state["question"]["id"], "answer": "用 10 月 2 日"})
            self.assertEqual(continued.json()["id"], failed.rsplit("/", 1)[-1])
            self.assertEqual(self.wait(client, failed)["status"], "succeeded")
            self.assertEqual(len(app.state.store.tasks(ident)), 1)
            self.assertNotIn(ref, app.state.store.context(ident, None)[1])

    def test_linked_retry_reuses_verified_checkpoint_once(self):
        with (tempfile.TemporaryDirectory() as root, patch("backend.api.main.STATE", Path(root)),
              patch("backend.api.main.require_model_key"), TestClient(app) as client):
            store = app.state.store
            cid = store.create()
            state = new_task("原任务", uploads={"input.csv": b"x"})
            tid = store.begin(cid, "DeepSeek V4.1 Flash", state)
            obs = {"tool": "inspect_numpy", "run_id": "inspect", "arguments": {}, "status": "succeeded", "result": {}}
            store.complete(tid, {**state, "model_calls": 24, "status": "blocked", "error": "预算已用完",
                                 "steps": [{"decision": {}, "observation": obs}]})
            with patch("backend.api.main.DeepSeek") as model:
                model.return_value.decide.return_value = {"action": "finish", "answer": "已复用检查结果"}
                path = f"/v1/conversations/{cid}/tasks/{tid}/retry"
                child = client.post(path).json()["id"]
                self.assertEqual(client.post(path).json()["id"], child)
                result = self.wait(client, f"/v1/conversations/{cid}/tasks/{child}")
                self.assertEqual((result["retry_of"], result["status"], result["tool_calls"]), (tid, "succeeded", 0))
                self.assertEqual(result["steps"][0]["observation"]["run_id"], "inspect")
                self.assertEqual(result["uploads"]["input.csv"]["size"], 1)
