import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend.react_agent.agent import build_agent, new_task, resume
from backend.react_agent.capabilities import ToolError, web_fetch, web_search
from backend.react_agent.conversations import Conversations
from backend.react_agent.local_inputs import path_references, user_files
from backend.react_agent.sandbox import run_python
from backend.tests.model_fixtures import EXAMPLES, OfflineModel


class Script:
    def __init__(self, *actions):
        self.actions = iter(actions)

    def decide(self, context):
        action = next(self.actions)
        return action(context) if callable(action) else action


class AgentTests(unittest.TestCase):
    def test_observation_changes_outcome(self):
        for text in ("海面", "ABCDEF"):
            run = build_agent(OfflineModel(), {"demo": text})
            claim = run(new_task(EXAMPLES["combine"]))
            self.assertEqual(claim["status"], "succeeded")
            self.assertEqual(claim["steps"][1]["decision"]["arguments"], {"text": text})
            self.assertEqual(claim["outputs"][0]["result"], {"count": len(text)})

    def test_parameters_can_be_repaired(self):
        def fix(context):
            self.assertEqual(context["observations"][-1]["code"], "INVALID_ARGUMENTS")
            return OfflineModel.call("count_chars", text="ABC")

        model = Script(
            OfflineModel.call("count_chars", wrong="ABC"),
            fix,
            lambda ctx: {"action": "finish", "run_ids": [ctx["observations"][-1]["run_id"]]},
        )
        result = build_agent(model, {})(new_task("统计字符"))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["tool_calls"], 2)

    def test_pause_preserves_progress_and_budget(self):
        def check(context):
            self.assertEqual(context["remaining_tool_calls"], 11)
            self.assertEqual(len(context["observations"]), 1)
            return OfflineModel.call("count_chars", text=context["answers"][-1]["answer"])

        model = Script(
            OfflineModel.call("read_note", note_id="demo"),
            {"action": "ask_user", "question": "统计哪段文字？"},
            check,
            lambda ctx: {"action": "finish", "run_ids": [ctx["observations"][-1]["run_id"]]},
        )
        run = build_agent(model, {"demo": "ABC"})
        paused = run(new_task("统计字符"))
        self.assertEqual(paused["status"], "waiting_input")
        with self.assertRaises(ValueError):
            resume(paused, "wrong", "海面")
        result = run(resume(paused, paused["question"]["id"], "海面"))
        self.assertEqual(result["steps"][0], paused["steps"][0])
        self.assertEqual(result["tool_calls"], 2)
        self.assertEqual(result["outputs"][0]["result"], {"count": 2})

    def test_repeat_unknown_tool_never_dispatches(self):
        call = OfflineModel.call("unknown")
        result = build_agent(Script(call, call), {})(new_task("试运行"))
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["tool_calls"], 2)
        for step in result["steps"]:
            self.assertIsNone(step["observation"]["run_id"])
            self.assertEqual(step["observation"]["code"], "UNKNOWN_TOOL")

    def test_budget_prevents_second_execution(self):
        call = OfflineModel.call("count_chars", text="ABC")
        result = build_agent(Script(call, call), {}, tool_limit=1)(new_task("统计"))
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["tool_calls"], 1)
        self.assertNotIn("observation", result["steps"][-1])

    def test_fabricated_reference_is_rejected(self):
        model = Script({"action": "finish", "run_ids": ["invented"]})
        result = build_agent(model, {})(new_task("统计"))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["outputs"], [])

    def test_direct_answer_without_tools(self):
        model = Script({"action": "finish", "answer": "可以直接回答。"})
        result = build_agent(model, {})(new_task("改写这句话"))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["tool_calls"], 0)
        self.assertEqual(result["answer"], "可以直接回答。")

    def test_invalid_model_action_can_be_repaired(self):
        def repair(context):
            self.assertIn("web_search", context["action_error"])
            return {"action": "finish", "answer": "已修正。"}

        result = build_agent(Script({"action": "web_search"}, repair), {})(new_task("试运行"))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["model_calls"], 2)
        self.assertEqual(result["tool_calls"], 0)

    def test_retrieval_observation_supplies_valid_source(self):
        url = "https://www.data.jma.go.jp/example"

        def fetch(context):
            return OfflineModel.call("web_fetch", url=context["observations"][0]["result"]["sources"][0]["url"])

        def finish(context):
            source = context["observations"][-1]["result"]["sources"][0]
            self.assertEqual(source["content"], "Official count: 32")
            return {"action": "finish", "answer": "32 个", "source_ids": [source["source_id"]]}

        model = Script(OfflineModel.call("web_search", query="2026 台风统计"), fetch, finish)
        with patch("backend.react_agent.capabilities.deepseek_request", side_effect=[
            {"results": [{"title": "年度统计", "url": url}]},
            {"title": "年度统计", "content": "Official count: 32"},
        ]) as request:
            result = build_agent(model, {})(new_task("查询台风统计"))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["sources"][0]["url"], url)
        self.assertEqual([call.args[0] for call in request.call_args_list], [
            "/v1/tools/search", "/v1/tools/fetch",
        ])

    def test_knowledge_tool_preserves_two_evidence_items_from_the_same_pdf(self):
        def search_knowledge(question, product=None):
            self.assertEqual(product, "GLORYS12V1")
            self.assertIn("so", question)
            return {"status": "matched", "sources": [
                {"chunk_id": chunk, "url": "https://example.com/pum.pdf", "excerpt": text}
                for chunk, text in (("one", "so [psu]"), ("two", "thetao [°C]"))
            ]}

        def first(context):
            self.assertIn("search_ocean_knowledge", [tool["name"] for tool in context["tools"]])
            return OfflineModel.call("search_ocean_knowledge", question=context["goal"], product="GLORYS12V1")

        def finish(context):
            sources = context["observations"][0]["result"]["sources"]
            return {"action": "finish", "answer": "分别是 psu 和 °C。",
                    "source_ids": [source["source_id"] for source in sources]}

        result = build_agent(Script(first, finish), {}, search_knowledge=search_knowledge)(
            new_task("说明 GLORYS12V1 的 so 和 thetao 在手册里的单位")
        )
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual([source["chunk_id"] for source in result["sources"]], ["one", "two"])

    def test_standalone_ocean_variable_definition_searches_before_model_routing(self):
        identifier = "manual-so"
        source = {"chunk_id": identifier, "kind": "variable", "url": "https://example.com/pum.pdf",
                  "symbol": "so", "excerpt": "so [psu]\nSalinity\nsea_water_salinity",
                  "fields": {"units": "psu", "description": "Salinity", "standard_name": "sea_water_salinity"}}

        def route(_):
            self.fail("明确的变量释义应先走本地检索")

        for goal in (
            "so是什么？", "请问 `so` 指的是什么？", "什么是 so？", "解释一下 so 的含义",
            "what is so", 'What does "SO" stand for in ocean data?',
            "Could you tell me what the variable SO is?", "What are the units of so?",
        ):
            with self.subTest(goal=goal):
                def search(question):
                    self.assertEqual(question, goal)
                    return {"sources": [source], "requests": [{"exact": True, "evidence_ids": [identifier]}]}

                result = build_agent(Script(), {}, search_knowledge=search, route_model=route)(
                    new_task(goal))
                self.assertEqual((result["status"], result["model_calls"], result["tool_calls"]),
                                 ("succeeded", 0, 1))
                self.assertEqual(result["steps"][0]["observation"]["tool"], "search_ocean_knowledge")
                self.assertEqual(result["sources"][0]["chunk_id"], identifier)
                self.assertIn("海水盐度", result["answer"])
                self.assertNotIn("海表盐度", result["answer"])

    def test_variable_definition_keeps_actual_file_and_nonexact_queries_scoped(self):
        source = {"chunk_id": "other", "symbol": "thetao", "kind": "variable"}
        result = build_agent(Script(), {}, search_knowledge=lambda **_: {
            "sources": [source], "requests": [{"exact": False, "evidence_ids": ["other"]}],
        })(new_task("so是什么？"))
        self.assertIn("未找到", result["answer"])
        self.assertEqual(result["sources"], [])
        result = build_agent(Script({"action": "finish", "answer": "以文件属性为准。"}), {},
                             search_knowledge=lambda **_: self.fail("文件需走现有分析流程"))(
            new_task("so是什么？", uploads={"data.nc": b"metadata"})
        )
        self.assertEqual(result["tool_calls"], 0)
        self.assertEqual(result["model_calls"], 1)

    def test_variable_definition_does_not_capture_english_or_compound_analysis(self):
        for goal in ("What does so mean in English?", "What is so good about this?",
                     "so I went to the store", "what is so and show a chart", "画 so 的分布"):
            with self.subTest(goal=goal):
                result = build_agent(Script({"action": "finish", "answer": "按问题原意处理"}), {},
                                     search_knowledge=lambda **_: self.fail("此问法不属于独立变量释义"))(new_task(goal))
                self.assertEqual(result["tool_calls"], 0)
                self.assertEqual(result["model_calls"], 1)

    def test_knowledge_is_optional_and_file_results_still_work(self):
        with patch("backend.api.knowledge.search", side_effect=OSError("index unavailable")):
            from backend.api.knowledge import knowledge_tool
            hello = build_agent(Script({"action": "finish", "answer": "你好"}), {},
                                search_knowledge=knowledge_tool)(new_task("你好"))
            self.assertEqual(hello["tool_calls"], 0)

            def inspect_file(context):
                self.assertEqual(context["observations"][0]["code"], "KNOWLEDGE_UNAVAILABLE")
                return OfflineModel.call("run_python", code="print(input_files['sample.csv'].read_text())",
                                         input_data=None)

            def finish(context):
                observation = context["observations"][-1]
                self.assertIn("kg/m3", observation["result"]["stdout"])
                return {"action": "finish", "answer": "手册暂不可用，文件中登记 kg/m3。",
                        "run_ids": [observation["run_id"]]}

            model = Script(OfflineModel.call("search_ocean_knowledge", question="查手册 so 的定义"),
                           inspect_file, finish)
            result = build_agent(model, {}, search_knowledge=knowledge_tool)(
                new_task("查手册，再读文件属性", uploads={"sample.csv": b"variable,units\nso,kg/m3\n"})
            )
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(result["sources"], [])

    def test_unknown_source_rejected(self):
        model = Script({"action": "finish", "answer": "32 个", "source_ids": ["invented"]})
        self.assertEqual(build_agent(model, {})(new_task("查询"))["status"], "failed")

    def test_retrieval_errors_and_empty_results(self):
        with patch("backend.react_agent.capabilities.deepseek_request", return_value={"results": []}) as request:
            self.assertEqual(web_search("test")["outcome"], "no_matches")
            with self.assertRaises(ToolError) as invalid:
                web_fetch("http://127.0.0.1/private")
            self.assertEqual(invalid.exception.code, "INVALID_URL")
            self.assertEqual(request.call_count, 1)
        with patch("backend.react_agent.capabilities.deepseek_request", side_effect=ToolError("限流", "RATE_LIMITED")):
            action = OfflineModel.call("web_search", query="test")
            model = Script(action, {"action": "report_blocked", "reason": "暂时限流"})
            result = build_agent(model, {})(new_task("查询"))
        self.assertEqual(result["steps"][0]["observation"]["code"], "RATE_LIMITED")

    def test_sandbox_calculates_from_supplied_values(self):
        code = "print(len({number for year, number, wind in input_data if year == 2026 and wind >= 34}))"
        rows = [[2026, 1, 40], [2026, 1, 60], [2026, 2, 30], [2025, 2, 60], [2026, 3, 45]]
        self.assertEqual(run_python(code, rows)["stdout"], "2\n")
        self.assertEqual(run_python(code, rows[:-1])["stdout"], "1\n")

    def test_matplotlib_renders_chinese_labels_with_default_fonts(self):
        result = run_python(
            """
import warnings
import matplotlib.pyplot as plt

warnings.filterwarnings("error", message=r"Glyph .* missing from font")
fig, ax = plt.subplots()
ax.plot([-1, 0, 1], [34, 35, 36], label="观测值")
ax.set(title="海水盐度", xlabel="经度", ylabel="纬度")
ax.legend()
fig.savefig(output_dir / "salinity.png")
""", None,
        )
        self.assertEqual([item["name"] for item in result["artifacts"]], ["salinity.png"])

    def test_agent_requires_actual_files_and_keeps_partial_results(self):
        plot = (
            "import numpy as np\nimport matplotlib.pyplot as plt\n"
            "x = np.array([-np.pi / 2, 0, np.pi / 2])\n"
            "y = np.sin(x) + 3\nprint(y.tolist())\nplt.plot(x, y)\n"
            "plt.savefig(output_dir / 'sine.png')"
        )

        def finish_with_chart_only(context):
            feedback = context["observations"][-1]["result"]
            self.assertEqual(feedback["stdout"], "[2.0, 3.0, 4.0]\n")
            self.assertEqual(feedback["missing_artifacts"], {"csv": 1})
            artifact = feedback["artifacts"][0]
            self.assertNotIn("data", artifact)
            return {"action": "finish", "artifact_ids": [artifact["artifact_id"]]}

        def deliver_table(context):
            self.assertIn("csv", context["action_error"])
            return OfflineModel.call(
                "run_python", code="(output_dir / 'values.csv').write_text('x,y\\n0,3\\n')", input_data=None
            )

        def finish(context):
            ids = [file["artifact_id"] for step in context["observations"] for file in step["result"]["artifacts"]]
            return {"action": "finish", "artifact_ids": ids}

        model = Script(
            {**OfflineModel.call("run_python", code=plot, input_data=None), "required_artifacts": {"png": 1, "csv": 1}},
            finish_with_chart_only, deliver_table, finish,
        )
        result = build_agent(model, {})(new_task("画正弦函数图并导出 CSV"))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual([file["kind"] for file in result["artifacts"]], ["png", "csv"])
        self.assertTrue(result["artifacts"][0]["data"].startswith(b"\x89PNG"))

    def test_tool_can_read_uploaded_csv_without_mutating_input(self):
        code = (
            "import pandas as pd\n"
            "frame = pd.read_csv(input_files['temperatures.csv'])\n"
            "frame.groupby('date')['temperature'].mean().to_csv(output_dir / 'daily.csv')"
        )
        fixed = b"date,temperature\n2026-01-01,4\n"
        for value, expected in [(6, b"2026-01-01,5.0"), (8, b"2026-01-01,6.0")]:
            uploads = {"temperatures.csv": fixed + f"2026-01-01,{value}\n".encode()}
            result = run_python(code, None, uploads=uploads)
            self.assertIn(expected, result["artifacts"][0]["data"])

    def test_resolve_user_paths_and_recover_from_missing_file(self):
        self.assertEqual(
            path_references("分析 /tmp/first.nc 和 `/tmp/second file.nc`，忽略 https://example.org/foo.nc"),
            ["/tmp/second file.nc", "/tmp/first.nc"],
        )
        self.assertEqual(path_references("/tmp/two words.nc\n请画图"), ["/tmp/two words.nc"])
        self.assertEqual(path_references("/tmp/a.csv /tmp/b.csv"), ["/tmp/a.csv", "/tmp/b.csv"])
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            actual = root / "input.json"
            actual.write_text('{"value": 3}')
            with patch("backend.react_agent.local_inputs.PROJECT_ROOT", root):
                relative, errors = user_files("读取 ./input.json")
            self.assertFalse(errors)
            self.assertEqual(relative["input.json"]["path"], str(actual))

            def ask(context):
                self.assertIn("文件不存在", context["local_file_issues"][0])
                return {"action": "ask_user", "question": "请补充可读的文件路径。"}

            def use_file(context):
                self.assertEqual(context["local_file_issues"], [])
                self.assertEqual(context["input_files"], [{"name": "input.json", "size": actual.stat().st_size}])
                return OfflineModel.call("run_python", code="print(input_files['input.json'].read_text())", input_data=None)

            model = Script(ask, use_file, lambda context: {
                "action": "finish", "run_ids": [context["observations"][-1]["run_id"]],
            })
            run = build_agent(model, {})
            paused = run(new_task(f"读取 {root / 'missing.json'}"))
            result = run(resume(paused, paused["question"]["id"], str(actual)))
            self.assertEqual(result["status"], "succeeded")
            self.assertEqual(result["outputs"][0]["result"]["stdout"], '{"value": 3}\n')

    def test_sandbox_grants_only_the_named_file(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            allowed, other, link = (root / name for name in ("allowed.nc", "other.nc", "link.nc"))
            allowed.write_bytes(b"authorized bytes")
            other.write_bytes(b"unmentioned")
            link.symlink_to(other)
            files, issues = user_files(f"读取 {allowed} 和 {link}")
            self.assertEqual(list(files), [allowed.name])
            self.assertIn("符号链接", issues[0])
            code = """
path = input_files['allowed.nc']
print(path.read_bytes().decode())
for operation in (lambda: path.write_bytes(b'overwrite'), lambda: path.with_name('other.nc').read_bytes()):
    try:
        operation()
    except PermissionError:
        print('denied')
    else:
        raise RuntimeError('unexpected access')
"""
            result = run_python(code, None, local_files=files)
            self.assertEqual(result["stdout"], "authorized bytes\ndenied\ndenied\n")
            self.assertEqual(allowed.read_bytes(), b"authorized bytes")

    def test_no_file_cannot_finish_required_output(self):
        finish = {"action": "finish", "answer": "已画图。"}
        task = new_task("生成图", required_artifacts={"png": 1})
        model = Script(OfflineModel.call("run_python", code="print(1)", input_data=None), finish, finish)
        result = build_agent(model, {})(task)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["steps"][0]["observation"]["result"]["missing_artifacts"], {"png": 1})

    def test_artifact_checks_and_output_bounds(self):
        programs = [
            ("(output_dir / 'broken.png').write_text('not an image')", "INVALID_ARTIFACT"),
            ("(output_dir / 'bad.csv').symlink_to(input_files['mock.csv'])", "INVALID_ARTIFACT"),
            ("print('a' * 34000)", "OUTPUT_LIMIT"),
        ]
        for code, expected in programs:
            with self.subTest(code=code), self.assertRaises(ToolError) as error:
                run_python(code, None, uploads={"mock.csv": b"x\n1\n"})
            self.assertEqual(error.exception.code, expected)

    def test_sandbox_stops_over_budget_script(self):
        with self.assertRaises(ToolError) as timed_out:
            run_python("while True: pass", None, timeout=0.3)
        self.assertEqual(timed_out.exception.code, "PYTHON_TIMEOUT")

    def test_conversation_recovers_artifact_and_rejects_foreign_reference(self):
        with TemporaryDirectory() as folder:
            store = Conversations(Path(folder))
            conversation = store.create()
            state = new_task("生成数据", uploads={"input.csv": b"x\n3\n"})
            first = store.begin(conversation, "离线样例", state)
            code = "(output_dir / 'a.json').write_text('{\"value\":3}')"
            model = Script(
                OfflineModel.call("run_python", code=code, input_data=None),
                lambda ctx: {"action": "finish", "artifact_ids": [
                    ctx["observations"][-1]["result"]["artifacts"][0]["artifact_id"]
                ]},
            )
            store.complete(first, build_agent(model, {})(state))
            store = Conversations(Path(folder))
            artifact = store.tasks(conversation)[0]["state"]["artifacts"][0]
            self.assertEqual(store.bytes(artifact), b'{"value":3}')
            second = store.begin(conversation, "离线样例", new_task("读取之前的文件"))
            turns, refs = store.context(conversation, second)
            self.assertEqual(turns[0]["goal"], "生成数据")
            ref = artifact["artifact_id"]
            call = OfflineModel.call("run_python", code=f"print(input_refs[{ref!r}].read_text())",
                                     input_data=None, input_ref_ids=[ref])
            final = lambda ctx: {"action": "finish", "run_ids": [ctx["observations"][-1]["run_id"]]}
            result = build_agent(Script(call, final), {}, conversation_history=turns, history_refs=refs,
                                 read_blob=store.bytes)(new_task("读取之前的文件"))
            self.assertIn('{"value":3}', result["outputs"][0]["result"]["stdout"])
            other = store.create()
            self.assertFalse(store.context(other, None)[1])
            rejected = build_agent(Script(call, {"action": "report_blocked", "reason": "没有文件"}), {})(new_task("读文件"))
            self.assertEqual(rejected["steps"][0]["observation"]["code"], "UNKNOWN_INPUT_REF")
            self.assertEqual(Conversations(Path(folder), recover=True).tasks(conversation)[-1]["state"]["status"], "interrupted")

    def test_completed_steps_survive_interruption_before_next_tool(self):
        with TemporaryDirectory() as directory:
            store = Conversations(Path(directory))
            conversation = store.create()
            state = new_task("生成文件后继续")
            task_id = store.begin(conversation, "离线样例", state)
            model = Script(
                OfflineModel.call("read_note", note_id="unknown"),
                OfflineModel.call(
                    "run_python", input_data=None,
                    code="""(output_dir / 'result.json').write_text('{"value": 3}')""",
                ),
                OfflineModel.call("count_chars", text="ABC"),
            )

            def interrupt(snapshot):
                store.checkpoint(task_id, snapshot)
                steps = snapshot["steps"]
                if len(steps) == 3 and "observation" not in steps[-1]:
                    raise RuntimeError("simulated interruption")

            with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
                build_agent(model, {}, checkpoint=interrupt)(state)
            reopened = Conversations(Path(directory), recover=True)
            saved = reopened.tasks(conversation)[0]["state"]
            self.assertEqual(saved["status"], "interrupted")
            failed, succeeded, pending = saved["steps"]
            self.assertEqual(failed["observation"]["status"], "failed")
            artifact = succeeded["observation"]["result"]["artifacts"][0]
            self.assertEqual(reopened.bytes(artifact), b'{"value": 3}')
            self.assertNotIn("observation", pending)
