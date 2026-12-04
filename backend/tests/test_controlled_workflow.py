from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from backend.create_sample import create_sample
from backend.rag import documents
from backend.react_agent.agent import build_agent, new_task, resume
from backend.react_agent.capabilities import ToolError
from backend.react_agent.workflow import StandardRequest, standard_bindings
from backend.tests.test_agent import Script
from backend.tests.test_planning import step


class ControlledWorkflowTests(TestCase):
    def state(self, goal, **options):
        return {**new_task(goal, **options), "workflow_version": 1}

    def test_grid_dispatch_and_report_use_measured_outputs(self):
        with TemporaryDirectory() as directory:
            path = create_sample(Path(directory) / "test.nc")
            goal = f"比较 {path} 的两个温度区域，写一份报告"
            args = {"variable": "thetao", "min_valid_area_fraction": .8, "regions": [
                {"west": 10, "east": 11, "south": -1, "north": 1},
                {"west": 11, "east": 12, "south": -1, "north": 1},
            ]}
            interpret = Mock(return_value={"operation": "grid", "grid_mode": "compare", "arguments": args,
                                           "html_report": True})
            search = Mock(side_effect=AssertionError("普通比较不读取知识库"))
            agent = build_agent(Script({"action": "finish", "answer": "计算已完成。"}), {}, ocean_skill=True,
                                search_knowledge=search, interpret_model=interpret)
            result = agent(self.state(goal))
            self.assertEqual(result["status"], "succeeded", result.get("error"))
            self.assertTrue(result["workflow_report"])
            self.assertEqual([step["decision"]["arguments"]["mode"] for step in result["steps"][:-1]],
                             ["inspect", "compare"])
            self.assertEqual({item["kind"] for item in result["artifacts"]}, {"png", "csv"})
            table = next(item for item in result["artifacts"] if item["kind"] == "csv")
            self.assertIn(b"coverage", table["data"])
            interpret.assert_called_once()
            search.assert_not_called()

    def test_missing_date_resumes_same_grid_and_reuses_inspection(self):
        with TemporaryDirectory() as directory:
            path = create_sample(Path(directory) / "test.nc")
            interpret = Mock(return_value={"operation": "grid", "grid_mode": "map",
                             "arguments": {"variable": "thetao", "dates": ["1990-01-01"]}})
            resolve = Mock(return_value={"arguments": {"variable": "thetao", "dates": ["2020-01-02"]}})
            agent = build_agent(Script({"action": "finish", "answer": "已计算。"}), {}, ocean_skill=True,
                                interpret_model=interpret, resolve_grid=resolve)
            waiting = agent(self.state(f"画出 {path} 1990-01-01 的位温。"))
            self.assertEqual(waiting["status"], "waiting_input", waiting.get("error"))
            final = agent(resume(waiting, waiting["question"]["id"], "改为 2020-01-02"))
            self.assertEqual(final["status"], "succeeded", final.get("error"))
            self.assertEqual(len([obs for item in final["steps"] if (obs := item.get("observation"))
                                  and obs["arguments"].get("mode") == "inspect"]), 1)
            resolve.assert_called_once()
            interpret.assert_called_once()

    def test_plan_scheduler_and_local_revision(self):
        first = step("read", "read_note", arguments={"note_id": "short"}, science_check="记录原文")
        failed = step("count", "count_chars", ["read"], arguments={"text": "ABC"},
                      checks={"metadata": {"count": 4}})
        fixed = {**failed, "checks": {"metadata": {"count": 3}}}
        model = Script({"action": "submit_plan", "steps": [first, failed]},
                       {"action": "submit_plan", "revision_reason": "按原文修正预期字数", "steps": [first, fixed]},
                       {"action": "finish", "answer": "已完成。"})
        agent = build_agent(model, {"short": "ABC"}, interpret_model=lambda _: {"operation": "compose"})
        result = agent(self.state("读便签后核对字数。"))
        self.assertEqual(result["status"], "succeeded", result.get("error"))
        self.assertEqual(result["plan"]["version"], 2)
        self.assertEqual([entry["status"] for entry in result["plan"]["steps"]], ["succeeded", "succeeded"])
        self.assertEqual([obs["tool"] for item in result["steps"] if (obs := item.get("observation"))],
                         ["read_note", "count_chars", "count_chars"])

    def test_proposal_never_executes_computations(self):
        proposal = {"action": "submit_plan", "steps": [step("count", "count_chars", arguments={"text": "ABC"})]}
        agent = build_agent(Script(proposal), {}, interpret_model=lambda _: {"operation": "compose", "proposal": True})
        result = agent(self.state("只给我方案。"))
        self.assertEqual((result["status"], result["tool_calls"]), ("succeeded", 0))
        self.assertEqual(result["plan"]["steps"][0]["status"], "pending")

    def test_knowledge_unavailable_does_not_block_independent_grid(self):
        with TemporaryDirectory() as directory:
            path = create_sample(Path(directory) / "test.nc")
            agent = build_agent(Script({"action": "finish", "answer": "已读取文件。"}), {}, ocean_skill=True,
                                interpret_model=lambda _: {"operation": "grid", "grid_mode": "inspect",
                                                           "knowledge_query": "查手册"},
                                search_knowledge=Mock(side_effect=ToolError("索引不可用", "KNOWLEDGE_UNAVAILABLE")))
            result = agent(self.state(f"检查 {path}，并查手册。"))
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(result["steps"][1]["observation"]["code"], "KNOWLEDGE_UNAVAILABLE")

    def test_pinned_standard_conflict_and_file_unit(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / "documents.sqlite3"
            labels = b"field,value,variable,units\n"
            logical, old = documents.ingest(db, "海温规范.csv", labels + b"threshold.value,18,thetao,degC\n")
            _, revised = documents.ingest(db, "海温规范.csv", labels + b"threshold.value,22,thetao,degC\n", logical)
            query = {"fields": ["threshold.value"], "variable": "thetao"}
            before = standard_bindings(documents.standard_records(db, "海温规范", old), **query, units="degC")
            after = standard_bindings(documents.standard_records(db, "海温规范"), **query, units="degC")
            self.assertEqual((before["bindings"][0]["value"], after["bindings"][0]["value"]), (18, 22))
            self.assertEqual(after["sources"][0]["document_version"], revised)
            for units in (None, "K"):
                result = standard_bindings(documents.standard_records(db, "海温规范", old), **query, units=units)
                self.assertEqual(result["status"], "no_match")
            records = documents.standard_records(db, "海温规范", old) + documents.standard_records(db, "海温规范", revised)
            self.assertEqual(standard_bindings(records, **query, units="degC")["status"], "no_match")
        request = StandardRequest(document="海温规范", quote="按海温规范判定", fields=["threshold.value"])
        self.assertTrue(request.requested_by(["请按海温规范判定，输出图表。"]))
        self.assertFalse(request.requested_by(["不要按海温规范判定。"]))

    def test_authorized_rule_is_bound_and_cited_by_actual_grid_run(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = create_sample(root / "test.nc")
            db = root / "documents.sqlite3"
            documents.ingest(db, "海温规范.csv", b"field,value,variable,units\n"
                             b"threshold.value,18,thetao,degC\nthreshold.operator,>,thetao,\n")
            selector = {"document": "海温规范", "quote": "按海温规范判定",
                        "fields": ["threshold.value", "threshold.operator"]}
            intent = {"operation": "grid", "grid_mode": "threshold", "standard": selector,
                      "arguments": {"variable": "thetao"}, "formats": ["csv"]}

            def lookup(document, fields, variable, units):
                return standard_bindings(documents.standard_records(db, document), fields, variable, units)

            agent = build_agent(Script({"action": "finish", "answer": "已完成。"}), {}, ocean_skill=True,
                                interpret_model=lambda _: intent, search_standard=lookup)
            final = agent(self.state(f"按海温规范判定，使用 {path} 文件。"))
            self.assertEqual(final["status"], "succeeded", final.get("error"))
            self.assertEqual(final["outputs"][0]["arguments"]["threshold"], {"value": 18, "operator": ">"})
            self.assertEqual(len(final["sources"]), 2)
            self.assertEqual({source["location"] for source in final["sources"]}, {"记录 1", "记录 2"})

            denied = agent(self.state(f"不要按海温规范判定。使用 {path} 文件。"))
            self.assertEqual(denied["status"], "waiting_input")
            self.assertEqual(denied["tool_calls"], 1)

    def test_custom_python_uses_sandbox_and_is_labelled(self):
        spec = step("custom", "run_python", arguments={
            "code": "(output_dir / 'summary.csv').write_text('score\\n3\\n')", "input_data": None,
        })
        model = Script({"action": "submit_plan", "steps": [spec]},
                       lambda context: {"action": "finish", "artifact_ids": [
                           context["observations"][-1]["result"]["artifacts"][0]["artifact_id"]
                       ]})
        result = build_agent(model, {}, interpret_model=lambda _: {"operation": "compose"})(
            self.state("用自定义方法输出 CSV。")
        )
        self.assertEqual(result["status"], "succeeded", result.get("error"))
        self.assertTrue(result["steps"][0]["observation"]["result"]["custom_analysis"])
        self.assertEqual(result["artifacts"][0]["data"], b"score\n3\n")
