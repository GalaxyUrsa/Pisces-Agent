import unittest

from backend.react_agent.agent import build_agent, new_task, resume
from backend.react_agent.router import needs_analysis_before_report
from backend.tests.test_agent import Script


def route(mode):
    return dict(mode=mode, task_type="海洋分析", complexity="high" if mode == "PLAN" else "low",
                reason="核对分析依赖", requires_tools=True, requires_skill=False,
                requires_clarification=False, missing_information=[], expected_deliverables=[])


def step(ref, tool, dependencies=(), **options):
    return {"id": ref, "goal": ref, "tool": tool, "inputs": [], "depends_on": list(dependencies),
            "expected": ref, **options}


def call(tool, step_id=None, **arguments):
    data = {"action": "call_tool", "tool": tool, "arguments": arguments}
    return {**data, "step_id": step_id} if step_id else data


class PlanTests(unittest.TestCase):
    def test_route_repair_and_direct_budget(self):
        requests = []

        def router(context):
            requests.append(context)
            return route("DIRECT") if len(requests) > 1 else {"mode": "maybe"}

        model = Script({"action": "finish", "answer": "浮力频率表征水柱分层。"})
        result = build_agent(model, {}, route_model=router, route_attempts=2)(new_task("解释浮力频率"))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["model_calls"], 3)
        self.assertEqual(result["execution_mode"], "DIRECT")
        self.assertTrue(requests[-1]["validation_error"])
        exhausted = build_agent(model, {}, route_model=router, model_limit=1)(new_task("预算"))
        self.assertEqual(exhausted["error_code"], "MODEL_BUDGET_EXHAUSTED")

    def test_plan_only_rejects_cycles_then_validates_without_execution(self):
        checks = []
        invalid = {"action": "submit_plan", "steps": [step("a", "count_chars", ["a"])]}

        def fix(ctx):
            self.assertIn("循环", ctx["action_error"])
            return {"action": "submit_plan", "steps": [step("a", "count_chars")]}

        result = build_agent(Script(invalid, fix), {}, route_model=lambda _: route("DIRECT"),
                             checkpoint=checks.append)(new_task("只给我研究方案"))
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["tool_calls"], 0)
        self.assertEqual(result["plan"]["steps"][0]["status"], "pending")
        self.assertEqual(checks[0]["execution_mode"], "PLAN")

    def test_upgrade_reuses_observation_and_repairs_only_failed_step_after_resume(self):
        routes = []
        saved = []
        first = step("read", "read_note", arguments={"note_id": "source"})
        second = step("measure", "count_chars", ["read"], checks={"metadata": {"count": 7}})
        third = step("check", "count_chars", ["measure"], science_check="核验字符串和单位。")

        def plan(ctx):
            obs = ctx["observations"][0]
            return {"action": "submit_plan",
                    "steps": [{**first, "reuse_run_id": obs["run_id"]}, second, third]}

        def premature(ctx):
            self.assertIn("前置依赖", ctx["action_error"])
            return call("count_chars", "measure", text="ABC")

        def ask(ctx):
            self.assertEqual([s["status"] for s in ctx["plan"]["steps"]], ["succeeded", "failed", "pending"])
            return {"action": "ask_user", "question": "请给出待统计的正文。"}

        def revise(ctx):
            self.assertEqual(ctx["answers"][-1]["answer"], "ABCD")
            return {"action": "submit_plan", "revision_reason": "用户补充了待统计正文",
                    "steps": [ctx["plan"]["steps"][0]["spec"],
                              {**second, "checks": {"metadata": {"count": 4}}}, third]}

        def approve(ctx):
            return {"action": "verify_step", "step_id": "check", "run_id": ctx["observations"][-1]["run_id"],
                    "passed": True, "evidence": "工具按 Unicode 字符计数，返回 4。"}

        model = Script(call("read_note", note_id="source"), {"action": "upgrade_to_plan", "reason": "需要补充验证"},
                       plan, call("count_chars", "check", text="ABC"), premature, ask,
                       revise, call("count_chars", "measure", text="ABCD"),
                       call("count_chars", "check", text="ABCD"), approve, {"action": "finish", "answer": "4"})
        runner = build_agent(model, {"source": "ABC"}, route_model=lambda ctx: routes.append(ctx) or route("DIRECT"),
                             checkpoint=saved.append)
        result = runner(new_task("先读便签再统计"))
        self.assertEqual(result["status"], "waiting_input")
        rid = result["plan"]["steps"][0]["run_id"]
        final = runner(resume(result, result["question"]["id"], "ABCD"))
        self.assertEqual(final["status"], "succeeded")
        self.assertEqual(len(routes), 1)
        self.assertEqual(final["tool_calls"], 4)
        self.assertEqual(final["plan"]["steps"][0]["run_id"], rid)
        self.assertEqual(final["plan"]["version"], 2)
        self.assertTrue(any(step["status"] == "running" for entry in saved
                            for step in entry.get("plan", {}).get("steps", [])))

    def test_combined_report_intent(self):
        self.assertTrue(needs_analysis_before_report("先计算八月相对基准期的距平，再生成完整分析报告"))
        self.assertTrue(needs_analysis_before_report("计算两期温度并生成短摘要"))
        self.assertTrue(needs_analysis_before_report("先用本地文件计算区域均值，再生成短摘要结论报告"))
        self.assertFalse(needs_analysis_before_report("把刚才的分析整理成最终报告"))


    def test_invalid_binding_stops_after_one_repair(self):
        bad = call("count_chars", "wrong", text="abc")
        runner = build_agent(Script({"action": "submit_plan", "steps": [step("right", "count_chars")]}, bad, bad),
                             {}, route_model=lambda _: route("PLAN"))
        state = runner(new_task("统计字符"))
        self.assertEqual((state["status"], state["error_code"], state["model_calls"]),
                         ("blocked", "INVALID_MODEL_ACTION", 4))

    def test_report_wording_keeps_direct_route(self):
        state = build_agent(Script({"action": "finish", "answer": "已完成"}), {},
                            route_model=lambda _: route("DIRECT"))(new_task("用这两个文件算区域均值，再生成短摘要结论报告"))
        self.assertEqual((state["execution_mode"], state["workflow_report"]), ("DIRECT", True))
