import itertools
import json
import unittest
from unittest.mock import patch

import httpx

from backend.api.reports import ask_json
from backend.react_agent.agent import ModelError, build_agent, new_task
from backend.react_agent.capabilities import DASHSCOPE_LOG
from backend.react_agent.models import DeepSeek, Qwen


class DashScopeTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        real_client = httpx.Client
        self.responses = iter(())

        def transport(request):
            self.requests.append(request)
            response = next(self.responses)
            if isinstance(response, type) and issubclass(response, httpx.RequestError):
                raise response("test", request=request)
            return response

        self.enterContext(patch("backend.react_agent.capabilities.dashscope_api_key", return_value="secret-key"))
        self.enterContext(patch("backend.react_agent.capabilities.httpx.Client",
                                side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(transport), **kwargs)))
        self.pause = self.enterContext(patch("backend.react_agent.capabilities.sleep"))
        self.enterContext(patch("backend.react_agent.capabilities.monotonic",
                                side_effect=itertools.count(10, 0.25)))

    def responses_for(self, *items):
        self.responses = iter(items)

    def completed(self, result, reason="stop"):
        return httpx.Response(200, headers={"x-request-id": "qwen-123"},
                              json={"choices": [{"finish_reason": reason, "message": {"content": json.dumps(result)}}]})

    def test_agent_and_report_share_one_retry_and_log_safe_timing(self):
        model = Qwen("qwen3.5-27b")
        self.responses_for(httpx.ConnectTimeout, self.completed({"action": "finish", "answer": "ok"}),
                           httpx.Response(429, headers={"Retry-After": "2"}), self.completed({"title": "ok"}))
        with self.assertLogs(DASHSCOPE_LOG, level="INFO") as captured:
            self.assertEqual(model.decide({"goal": "private research details"})["answer"], "ok")
            self.assertEqual(ask_json(model, "提炼报告", {"data": "private research details"}), {"title": "ok"})
        self.assertEqual(len(self.requests), 4)
        self.assertEqual([call.args for call in self.pause.call_args_list], [(1,), (2,)])
        self.assertEqual(self.requests[0].extensions["timeout"], {"connect": 8, "read": 75, "write": 20, "pool": 8})
        records = [json.loads(record.getMessage().split(" ", 1)[1]) for record in captured.records]
        self.assertEqual([record["retry_count"] for record in records], [0, 1, 0, 1])
        self.assertEqual(records[0]["phase"], "connect")
        self.assertEqual(records[1]["request_id"], "qwen-123")
        self.assertEqual(records[1]["request_bytes"], len(self.requests[1].content))
        self.assertGreater(records[1]["elapsed_ms"], 0)
        self.assertNotIn("secret-key", str(records))
        self.assertNotIn("private research details", str(records))

    def test_read_timeout_rate_limit_auth_and_truncation_are_distinct(self):
        model = Qwen("qwen3.5-27b")
        cases = [
            (httpx.ReadTimeout, "READ_TIMEOUT", "75 秒"),
            (httpx.Response(429, headers={"Retry-After": "11"}), "RATE_LIMITED", "限流"),
            (httpx.Response(401), "AUTH_REQUIRED", "API Key"),
            (self.completed({}, "length"), "MODEL_OUTPUT_TRUNCATED", "截断"),
        ]
        for reply, code, message in cases:
            with self.subTest(code=code):
                self.responses_for(reply)
                with self.assertRaisesRegex(ModelError, message) as error:
                    model.decide({})
                self.assertEqual(error.exception.code, code)
                if code == "READ_TIMEOUT":
                    self.assertEqual(error.exception.details["phase"], "wait_headers")
        self.assertEqual(len(self.requests), 4)
        self.pause.assert_not_called()

    def test_no_extra_agent_retry_after_two_upstream_failures(self):
        self.responses_for(httpx.Response(504), httpx.Response(504))
        output = build_agent(Qwen("qwen3.5-27b"), {})(new_task("测试"))
        self.assertEqual(output["status"], "failed")
        self.assertEqual(output["error_code"], "UPSTREAM_TIMEOUT")
        self.assertEqual(output["error_details"]["retry_count"], 1)
        self.assertEqual(output["model_calls"], 1)
        self.assertEqual(len(self.requests), 2)

    def test_deepseek_connection_and_read_failures_have_distinct_stages(self):
        with patch("backend.react_agent.capabilities.deepseek_api_key", return_value="test-key"):
            for cause, code, phase in [
                (httpx.ConnectTimeout, "CONNECT_TIMEOUT", "connect"),
                (httpx.ReadTimeout, "READ_TIMEOUT", "wait_headers"),
                (httpx.WriteTimeout, "WRITE_TIMEOUT", "write_request"),
            ]:
                with self.subTest(code=code):
                    self.responses_for(cause, cause)
                    with self.assertRaises(ModelError) as error:
                        DeepSeek().decide({})
                    self.assertEqual(error.exception.code, code)
                    self.assertEqual(error.exception.details["phase"], phase)
                    self.assertEqual(error.exception.details["retry_count"], 1)

    def test_invalid_json_does_not_publish_model_response(self):
        self.responses_for(httpx.Response(200, headers={"x-request-id": "qwen-json-123"}, json={
            "choices": [{"finish_reason": "stop", "message": {"content": "private response body"}}],
        }))
        state = build_agent(Qwen("qwen3.5-27b"), {})(new_task("诊断"))
        self.assertEqual(state["error_code"], "INVALID_MODEL_RESPONSE")
        self.assertEqual(state["error_details"]["stage"], "model_response")
        self.assertEqual(state["error_details"]["request_id"], "qwen-json-123")
        self.assertNotIn("private response body", str(state))

    def test_failed_model_keeps_completed_tool_and_compacts_only_model_input(self):
        previous_answers = ["前一轮" * 900, "倒数第二轮" * 900, "最后一轮" * 900]
        history = [{"answer": item, "goal": "范围", "analysis": [{"parameters": {"regions": ["A"]}}]}
                   for item in previous_answers]
        refs = {"known": {"name": "temperature.csv", "kind": "csv", "size": 10, "turn": 1, "file": {}}}
        run_id = "completed-run"
        stdout = "开始\n" + "记录" * 5000 + "\n均值 18.5"
        artifact = {"kind": "csv", "name": "area.csv", "artifact_id": "completed-run:1", "data": b"a\n18.5"}
        observation = {"tool": "run_python", "status": "succeeded", "run_id": run_id,
                       "result": {"stdout": stdout, "artifacts": [artifact]}}
        diagnostic = "读文件出错"
        failure = {"tool": "run_python", "status": "failed", "run_id": "earlier-run", "message": diagnostic,
                   "details": {"stderr": "Traceback\n" * 200 + diagnostic, "exit_status": 1}}
        state = {**new_task("比较补充范围"), "steps": [{"observation": failure}, {"observation": observation}],
                 "answers": [{"answer": "区域 A，2023 年 10 月"}], "tool_calls": 2}
        self.responses_for(httpx.ReadTimeout)
        result = build_agent(Qwen("qwen3.5-27b"), {}, conversation_history=history, history_refs=refs)(state)
        context = json.loads(json.loads(self.requests[0].content)["messages"][1]["content"])
        self.assertLess(len(context["conversation_history"][0]["answer"]), len(previous_answers[0]))
        self.assertEqual([turn["answer"] for turn in context["conversation_history"][1:]], previous_answers[1:])
        self.assertEqual(context["conversation_history"][0]["analysis"], history[0]["analysis"])
        self.assertEqual(context["answers"], state["answers"])
        self.assertEqual(context["historical_files"][0]["id"], "known")
        self.assertNotIn("stderr", context["observations"][0]["details"])
        compact = context["observations"][1]["result"]
        self.assertIn("均值 18.5", compact["stdout"])
        self.assertLess(len(compact["stdout"]), len(stdout))
        self.assertEqual(compact["artifacts"][0]["artifact_id"], artifact["artifact_id"])
        self.assertEqual(result["steps"], state["steps"])
        self.assertEqual(result["error_code"], "READ_TIMEOUT")
        self.assertEqual(result["error_details"]["stage"], "model_request")
        self.assertNotIn(diagnostic, result["error"])
