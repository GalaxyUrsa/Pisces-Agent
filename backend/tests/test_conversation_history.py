import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.react_agent.agent import build_agent, new_task
from backend.react_agent.conversations import Conversations
from backend.react_agent.history import comparison_scope, inspected_scope, ordinal_runs
from backend.api.report_facts import chat_evidence
from backend.tests.test_agent import Script as Decisions


def call(name, **args):
    return {"action": "call_tool", "tool": name, "arguments": args}


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.store = Conversations(Path(self.enterContext(TemporaryDirectory())))
        self.cid = self.store.create()

    def add(self, goal, *steps, uploads=None):
        state = new_task(goal, uploads=uploads)
        task = self.store.begin(self.cid, "test", state)
        self.store.complete(task, {**state, "status": "succeeded", "steps": list(steps)})
        return task

    def test_lookup_multiple_runs_duplicate_files_and_legacy_conditions(self):
        def step(run, metadata, status="succeeded"):
            return {"observation": {"tool": "analyze_ocean_grid", "status": status, "run_id": run,
                                    "arguments": {"mode": "map", "depth": 0, "files": ["input.nc"]},
                                    "result": {"stdout": metadata, "artifacts": []}}}
        first = self.add("南海表层", step("shallow", json.dumps({"preview": "x" * 5000, "actual_depth": .5})),
                         step("deep", "{}"), step("bad", "", "failed"), uploads={"input.nc": b"first"})
        self.add("北部", step("later", "old text"), uploads={"input.nc": b"second"})
        for i in range(10):
            self.add(str(i))
        recent, refs, history = self.store.context(self.cid, None, with_lookup=True)
        self.assertEqual(len(recent), 6)
        matches = history.lookup(ref="input.nc", order="first")["matches"]
        self.assertEqual([r["run_id"] for r in matches], ["shallow", "deep", "later"])
        ordinal = history.lookup(kind="analysis", terms=["海域", "深度", "变量"], order="first", status="succeeded")
        self.assertEqual(ordinal["matches"][0]["run_id"], "shallow")
        self.assertFalse(history.lookup(terms=["海域", "从未分析的海湾"])["matches"])
        missing = history.lookup(terms=["不匹配"])
        self.assertEqual(missing["matches"], [])
        self.assertEqual(missing["alternatives"][0]["run_id"], "later")
        self.assertEqual([r["run_id"] for r in ordinal_runs(history, "第一次的海域")["first"]], ["shallow", "deep"])
        detail = history.lookup(run_id="shallow")["detail"]
        self.assertEqual((detail["task_id"], detail["parameters"]["depth"], detail["observed"]["actual_depth"]),
                         (first, 0, .5))
        self.assertNotIn("actual_depth", history.lookup(run_id="later")["detail"]["observed"])
        self.assertEqual(history.lookup(status="failed")["matches"][0]["run_id"], "bad")
        self.assertEqual(history.lookup(ref="input.nc", kind="file")["total"], 2)
        self.assertEqual(history.lookup(terms=["南海"], ref=first)["total"], 2)
        self.assertEqual(self.store.context(self.cid, first, with_lookup=True)[2].lookup()["total"], 0)
        other = self.store.context(self.store.create(), None, with_lookup=True)[2]
        self.assertNotIn("detail", other.lookup(run_id="shallow"))
        ref = detail["files"][0]["id"]
        def check_hidden(ctx):
            self.assertEqual(ctx["historical_files"], [])
            return call("lookup_conversation_history", run_id="shallow")
        def read(ctx):
            self.assertEqual(ctx["historical_files"][0]["id"], ref)
            return call("run_python", input_data=ref, input_ref_ids=[ref],
                        code="print(input_refs[input_data].read_bytes().decode())")
        def finish(ctx):
            self.assertEqual(ctx["observations"][-1]["result"]["stdout"].strip(), "first")
            return {"action": "finish", "answer": "完成"}
        result = build_agent(Decisions(check_hidden, read, finish), {}, history=history, conversation_history=recent,
                             history_refs=refs, read_upload=self.store.upload_info)(new_task("读最早的输入"))
        self.assertEqual(result["status"], "succeeded")

    def test_preferences_follow_session_and_support_replacement_and_removal(self):
        def record(text, operation, quote=None):
            state = new_task(text)
            task = self.store.begin(self.cid, "test", state)
            recent, refs, history = self.store.context(self.cid, task, with_lookup=True)
            model = Decisions(call("record_session_preference", subject="温度图/色标", quote=quote or text,
                                   operation=operation), {"action": "finish", "answer": "已处理"})
            out = build_agent(model, {}, history=history, conversation_history=recent,
                              history_refs=refs)({**state, "task_id": task})
            self.store.complete(task, out)
            return self.store.context(self.cid, None, with_lookup=True)[2].preferences
        initial = record("以后温度图统一色标", "set")
        self.assertEqual(initial["温度图/色标"]["quote"], "以后温度图统一色标")
        self.assertEqual(record("这张图用蓝色", "set", "以后都用蓝色"), initial)
        updated = record("接下来温度图固定零到十度", "set")
        self.assertNotEqual(updated["温度图/色标"]["task_id"], initial["温度图/色标"]["task_id"])
        self.assertFalse(self.store.context(self.store.create(), None, with_lookup=True)[2].preferences)
        self.assertEqual(record("取消这个色标约定", "remove"), {})

    def test_compare_statistics_and_chat_source_coordinates(self):
        a = {"time_start": "2025-07-01", "time_end": "2025-07-31", "time_count": 31,
             "units": "degC", "sample_window_hours": [24]}
        b = {**a, "time_start": "2025-08-01", "time_end": "2025-08-01", "time_count": 1}
        check = comparison_scope(a, b)
        self.assertEqual({f["field"] for f in check["differences"]}, {"采样数", "实际采样时间跨度"})
        self.assertIn("实际层位", check["unknown"])
        file = {"variables": {"thetao": "K"}, "axes": {"depth": [1, 9, "m"]}}
        _, inspected = next(inspected_scope(json.dumps(file), "thetao"))
        self.assertEqual(inspected, {"variable": "thetao", "units": "K"})
        evidence = chat_evidence({"artifact_id": "run:1", "kind": "csv",
                                  "data": b"time,region_mean\n2025-08-01,1.200\n"}, {"units": "degC"})
        self.assertIn("1.2 degC", evidence[0]["statement"])
        self.assertEqual(evidence[0]["cells"][-1], {"row": 1, "column": "region_mean", "index": 2, "value": "1.200"})

class WeightedTableTests(unittest.TestCase):
    def test_weighted_result_requires_finite_mean_only_when_supported(self):
        from backend.api.report_facts import check_weighted_means
        file = {"artifact_id": "x", "kind": "csv",
                "data": b"date,area_weighted_mean_thetao,unit,valid_area_fraction\n2023-10-02,NaN,degC,0.9"}
        with self.assertRaisesRegex(ValueError, "area_weighted_mean_thetao"):
            check_weighted_means(file)
        check_weighted_means({**file, "data": file["data"].replace(b"0.9", b"0")})
        file["data"] = file["data"].replace(b"NaN", b"29.887")
        facts = chat_evidence(file, {})
        self.assertIn("degC", facts[0]["statement"])
        self.assertEqual(facts[0]["cells"][-1]["column"], "area_weighted_mean_thetao")
