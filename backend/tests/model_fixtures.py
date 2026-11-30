EXAMPLES = {
    "direct": "统计 `ABC` 的字符数",
    "read": "读出 `demo` 便签",
    "combine": "读取 `demo` 便签并统计正文字符数",
    "clarify": "帮我统计那条便签的字符数",
}


class OfflineModel:
    """A deterministic model for agent and HTTP tests."""

    def decide(self, context: dict) -> dict:
        goal, observations = context["goal"], context["observations"]
        if goal not in EXAMPLES.values():
            return {"action": "report_blocked", "reason": "该目标不属于测试样例。"}
        if observations and observations[-1]["status"] == "failed":
            return {"action": "report_blocked", "reason": observations[-1]["message"]}
        if observations and (
            observations[-1]["tool"] == "count_chars" or goal == EXAMPLES["read"]
        ):
            return {"action": "finish", "run_ids": [observations[-1]["run_id"]]}
        if observations:
            return self.call("count_chars", text=observations[-1]["result"]["text"])
        if goal == EXAMPLES["direct"]:
            return self.call("count_chars", text="ABC")
        if goal == EXAMPLES["clarify"]:
            if not context["answers"]:
                return {"action": "ask_user", "question": "请提供需要读取的便签 ID。"}
            return self.call("read_note", note_id=context["answers"][-1]["answer"])
        return self.call("read_note", note_id="demo")

    @staticmethod
    def call(tool: str, **arguments: str) -> dict:
        return {"action": "call_tool", "tool": tool, "arguments": arguments}
