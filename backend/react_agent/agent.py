import json
import logging
import re
from datetime import date
from collections import Counter
from typing import Annotated, Literal, Protocol
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, TypeAdapter, ValidationError, model_validator

from backend.api.report_facts import chat_evidence, check_weighted_means
from backend.rag.ocean_rag import variable_definition_answer, variable_definition_symbol

from .capabilities import ToolError, web_fetch, web_search
from .data_formats import validate_upload_sizes
from .diagnostics import error_state, model_error_state, tool_error_state
from .history import HistoryQuery, Preference, apply_preferences, bound_history, comparison_scope, inspected_scope, measured_scope, ordinal_runs, public_ref
from .local_inputs import path_references, user_files
from .skill_catalog import ListSkills, SearchSkills, list_skills, search_skills
from .ocean_analysis import AnalyzeOceanGrid, InspectNumpy, LoadAnalysisSkill, analyze_ocean_grid, inspect_numpy, load_analysis_skill
from .plan_executor import bind_call, dependency_artifacts, observed_step, replace_step, submit_plan, verify_step
from .planner import SubmitPlan, UpgradeToPlan, VerifyStep
from .router import Route, needs_analysis_before_report, proposal_only
from .state import AgentState
from .workflow import (
    GridResolution, Intent, StandardLookup, StandardRequest, exact_knowledge_answer, grid_arguments, grid_selection,
    inspect_rows, next_plan_step, standard_for_grid,
)
from .sandbox import MAX_ARTIFACTS, MAX_CODE, MAX_FILES, installed_basemap, run_python


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Action(StrictModel):
    required_artifacts: dict[Literal["png", "csv", "json", "data"], Annotated[int, Field(ge=1, le=5)]] = Field(default_factory=dict)


class CallTool(Action):
    action: Literal["call_tool"]
    tool: str
    arguments: dict
    step_id: str | None = None


class AskUser(Action):
    action: Literal["ask_user"]
    question: str = Field(min_length=1)


class Finish(Action):
    action: Literal["finish"]
    answer: str = Field(default="", max_length=8000)
    run_ids: list[str] = Field(default_factory=list, max_length=12)
    source_ids: list[str] = Field(default_factory=list, max_length=60)
    artifact_ids: list[str] = Field(default_factory=list, max_length=MAX_FILES)

    @model_validator(mode="after")
    def check_deliverable(self):
        if not (self.answer.strip() or self.run_ids or self.source_ids or self.artifact_ids):
            raise ValueError("请提交回答、产物、工具运行或来源。")
        return self


class ReportBlocked(Action):
    action: Literal["report_blocked"]
    reason: str = Field(min_length=1)


ACTION = TypeAdapter(
    Annotated[CallTool | AskUser | Finish | ReportBlocked | SubmitPlan | UpgradeToPlan | VerifyStep, Field(discriminator="action")]
)


class ReadNote(StrictModel):
    note_id: str = Field(min_length=1)


class CountChars(StrictModel):
    text: str


class Search(StrictModel):
    query: str = Field(min_length=1, max_length=128)


class SearchOceanKnowledge(StrictModel):
    document_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    product: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None


class Fetch(StrictModel):
    url: str = Field(min_length=1, max_length=8192)


class RunPython(StrictModel):
    code: str = Field(min_length=1, max_length=MAX_CODE)
    input_data: JsonValue
    input_ref_ids: list[str] = Field(default_factory=list, max_length=10)


class ModelError(ToolError):
    pass


class Model(Protocol):
    def decide(self, context: dict) -> dict: ...


def new_task(
    goal: str, *, uploads: dict[str, bytes | dict] | None = None,
    required_artifacts: dict[str, int] | None = None,
) -> AgentState:
    if not goal.strip():
        raise ValueError("请输入任务目标。")
    uploads = dict(uploads or {})
    validate_upload_sizes([(name, upload_size(file)) for name, file in uploads.items()])
    local_files, local_file_issues = user_files(goal, upload_names=uploads)
    return {
        "goal": goal.strip(), "status": "running", "answers": [], "steps": [],
        "tool_calls": 0, "model_calls": 0, "decision": None,
        "observation": None, "question": None, "outputs": [], "answer": "", "sources": [], "error": None,
        "uploads": uploads, "required_artifacts": dict(required_artifacts or {}),
        "local_files": local_files, "local_file_issues": local_file_issues,
        "explicit_requirements": required_artifacts is not None, "artifacts": [],
    }


def make_tools(notes: dict[str, str]) -> dict:
    def read_note(note_id: str) -> dict:
        if note_id not in notes:
            raise ToolError(f"找不到便签 {note_id}。")
        return {"note_id": note_id, "text": notes[note_id]}

    def count_chars(text: str) -> dict:
        return {"count": len(text)}

    return {
        "read_note": ("按 ID 读取内存便签，返回 note_id 和 text。", ReadNote, read_note),
        "count_chars": ("统计文本的 Unicode 字符数，包含空格和换行，返回 count。", CountChars, count_chars),
        "web_search": ("搜索公开网页，返回标题、摘要、日期和来源引用。", Search, web_search),
        "web_fetch": ("读取公开网页正文，返回正文片段和来源引用。", Fetch, web_fetch),
        "run_python": (
            "运行当前 .venv 的 Python，可导入 NumPy、pandas、Matplotlib、xarray 和 h5netcdf。"
            "内联 JSON 是 input_data，用户上传或明确点名的文件通过 input_files[文件名] 读取。"
            "通过 input_ref_ids 选择同一会话的历史数据或产物，脚本用 input_refs[引用ID] 读取。"
            "真实海岸线直接调用沙箱已注入的 draw_basemap(ax)，返回布尔值。轨迹用 plot_map_track(ax, longitude, latitude)。"
            "在 output_dir 下保存 PNG、CSV 或 JSON 后，工具返回可提交的 artifact_id。",
            RunPython, run_python,
        ),
        "inspect_numpy": (
            "检查已授权的 NPY 或 NPZ 文件，获取维数、形状、类型和 NPZ 数组键。"
            "files 选择本轮文件，input_ref_ids 选择历史文件。",
            InspectNumpy, inspect_numpy,
        ),
    }


def upload_size(file):
    return len(file) if isinstance(file, bytes) else file["size"]


def validation_message(error: ValidationError) -> str:
    return "。".join(
        f"{'.'.join(map(str, item['loc'])) or '请求'}：{item['msg']}"
        for item in error.errors(include_url=False, include_input=False)
    )


def excerpt(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return text[:half] + "\n[中间内容已省略]\n" + text[-half:]


def summarize_observation(observation: dict) -> dict:
    summary = dict(observation)
    if details := observation.get("details"):
        diagnostic = {key: value for key, value in details.items() if key not in {"stdout", "stderr"}}
        stderr = details.get("stderr", "").strip()
        if stderr and not stderr.endswith(observation.get("message") or stderr):
            diagnostic["stderr"] = stderr[-1200:]
        if stdout := details.get("stdout"):
            diagnostic["stdout"] = excerpt(stdout, 1200)
        summary["details"] = diagnostic
    result = observation.get("result", {})
    if "artifacts" not in result:
        return summary
    artifacts = [{key: val for key, val in file.items() if key not in {"data", "blob"}} for file in result["artifacts"]]
    compact = {**result, "artifacts": artifacts}
    if isinstance(result.get("stderr"), str):
        compact["stderr"] = result["stderr"][-1200:]
    if observation["tool"] == "run_python" and isinstance(result.get("stdout"), str):
        compact["stdout"] = excerpt(result["stdout"], 4000)
    return {**summary, "result": compact}


def missing_artifacts(required: dict, files: list[dict]) -> dict:
    counts = Counter(file["kind"] for file in files)
    missing = {kind: required[kind] - counts[kind] for kind in ("png", "csv", "json")
               if required.get(kind, 0) > counts[kind]}
    remaining_data = sum(max(0, counts[kind] - required.get(kind, 0)) for kind in ("csv", "json"))
    if required.get("data", 0) > remaining_data:
        missing["data"] = required["data"] - remaining_data
    return missing


def requested_file_counts(goal):
    counts = {}
    digits = dict(zip("一二三四五六七八九", range(1, 10)))
    digits["两"] = 2
    for match in re.finditer(r"([1-9]\d*|[一二两三四五六七八九])\s*(?:张|个|份|幅|套)?\s*"
                             r"(png|csv|json|图片文件|图像文件|图片|图)(?!表)", goal, re.I):
        raw, kind = match.groups()
        kind = kind.lower() if kind.isascii() else "png"
        counts[kind] = max(counts.get(kind, 0), int(raw) if raw.isdigit() else digits[raw])
    if re.search(r"(?:分别|独立|单独|各(?:出|给|导出)?)[^。；\n]{0,20}(?:png|图)", goal, re.I):
        days = re.search(r"([2-9]|[二两三四五六七八九])\s*天", goal)
        if days and counts.get("png", 0) <= 1:
            raw = days[1]
            counts["png"] = int(raw) if raw.isdigit() else digits[raw]
    if re.search(r"(?:合成|合为|合在|放在|排在)\s*(?:同一|一|1)\s*(?:张|个)", goal):
        counts["png"] = 1
    return counts


def missing_daily_figures(goal, counts, selected, results):
    count = counts.get("png", 0)
    if count < 2 or not re.search(r"(?:每天|逐日|天各|天分别|日期分别|每日)", goal):
        return False
    dates = set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", goal))
    month_days = {(int(month), int(day)) for month, day in re.findall(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", goal)}
    if len(month_days) < count:
        month_days = set()
    covered = set()
    for file in selected:
        if file["kind"] != "png":
            continue
        obs = results.get(file["artifact_id"].rsplit(":", 1)[0], {})
        day = None
        if obs.get("tool") == "analyze_ocean_grid":
            try:
                metadata = json.loads(obs["result"].get("stdout", ""))
                stamps = metadata.get("map_dates", []) if metadata.get("mode") == "map" else []
                if len(stamps) == 1:
                    day = stamps[0][:10]
            except (ValueError, AttributeError):
                pass
        elif obs.get("tool") == "run_python":
            stamps = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", file["name"])
            if len(stamps) == 1:
                day = stamps[0]
        if day:
            try:
                stamp = date.fromisoformat(day)
            except ValueError:
                continue
            if (not dates or day in dates) and (not month_days or (stamp.month, stamp.day) in month_days):
                covered.add(day)
    return len(covered) < count or bool(dates - covered)


def build_agent(
    model: Model, notes: dict[str, str], *, tool_limit: int = 12, model_limit: int = 24,
    conversation_history=(), history_refs=None, read_blob=None, read_upload=None, checkpoint=None, search_knowledge=None,
    ocean_skill=False, history=None, route_model=None, route_attempts=1,
    interpret_model=None, resolve_grid=None, search_standard=None,
):
    tools = make_tools(notes)
    if history is not None:
        tools["lookup_conversation_history"] = (
            "查询本会话早期的运行、任务或文件。按时间顺序返回至多五项，offset 可翻页，run_id 可读取详情。",
            HistoryQuery, history.lookup,
        )
        tools["record_session_preference"] = (
            "保存、更新或取消用户明确要求在本会话持续使用的设置，quote 必须来自本轮用户原话。",
            Preference, lambda **event: event,
        )
    if search_knowledge is not None:
        tools["search_ocean_knowledge"] = (
            "在本地海洋资料中查询产品手册、质量报告或 CF 标准。返回带来源 ID 的原文。"
            "question 为具体知识问题，product 可填确知的产品名或 ID。",
            SearchOceanKnowledge,
            search_knowledge,
        )
    if ocean_skill:
        tools["search_skills"] = (
            "按名称、ID、别名及分类查询技能摘要；查上游方法时设置 include_reference=true。",
            SearchSkills, search_skills,
        )
        tools["list_skills"] = (
            "搜索无合适候选时展开技能轻量目录。默认列出 Pisces 技能；include_reference=true 也列出 OceanMind 参考方法。"
            "挑选后用 search_skills 查询技能 ID 的详情。",
            ListSkills, list_skills,
        )
        tools["load_analysis_skill"] = (
            "按目录 entry 的 name/topic 加载一个本地规程。省略 topic 加载主技能。",
            LoadAnalysisSkill, load_analysis_skill,
        )
        tools["analyze_ocean_grid"] = (
            "按已加载的海洋技能检查或分析经纬度网格 NetCDF。inspect 只列元数据。"
            "支持 map、time_series、compare、overview、profile、change（两期差分，带两期原图）、"
            "section（定经或定纬断面）和 threshold（范围、频次、最少连续样本和持续时长判定）。"
            "change、双区 compare 和双区 profile 默认一张 A、B、差值三联图。"
            "time_series 和 profile 用 variables 指定多项；时序省略变量时自动选要素。"
            "按中间纬度分南北时传一个区域并设 split_latitude=true。"
            "使用 variable 读取单项原值，或用 current 合成海流、sound_speed 按 TEOS-10 推算声速。",
            AnalyzeOceanGrid, analyze_ocean_grid,
        )
    if search_standard is not None:
        tools["lookup_analysis_standard"] = ("", StandardLookup, search_standard)
    history_refs = {} if history_refs is None else history_refs
    model_history = [
        {**turn, "answer": excerpt(turn.get("answer") or "", 1600)}
        for turn in conversation_history[:-2]
    ] + list(conversation_history[-2:])
    catalog = [
        {"name": name, "description": description, "arguments_schema": schema.model_json_schema()}
        for name, (description, schema, _) in tools.items() if name != "lookup_analysis_standard"
    ]

    def save_progress(state, updates):
        if checkpoint is not None:
            checkpoint({**state, **updates})
        return updates

    def select_route(state, context, count):
        try:
            route = Route.model_validate(route_model({
                "goal": context["goal"], "answers": context["answers"],
                "input_files": context["input_files"], "historical_files": context["historical_files"][-24:],
                "conversation_history": [{k: v for k, v in turn.items() if k != "python"}
                                         for turn in context["conversation_history"]],
                "available_tools": [item["name"] for item in catalog],
                "required_artifacts": context["required_artifacts"],
                "validation_error": state.get("route_error", ""),
            })).model_dump()
        except (ValidationError, ToolError) as error:
            message = validation_message(error) if isinstance(error, ValidationError) else str(error)
            code = error.code if isinstance(error, ToolError) else "INVALID_ROUTE"
            retryable = {"INVALID_ROUTE", "INVALID_MODEL_RESPONSE", "MODEL_OUTPUT_TRUNCATED",
                         "NETWORK_ERROR", "UPSTREAM_TIMEOUT", "CONNECT_ERROR", "CONNECT_TIMEOUT",
                         "READ_TIMEOUT", "WRITE_TIMEOUT", "REQUEST_INTERRUPTED", "TLS_ERROR"}
            if not state.get("route_error") and route_attempts > 1 and code in retryable:
                return {"model_calls": count, "decision": None, "route_error": message}
            return {"model_calls": count, "status": "failed",
                    **error_state(message, code, "routing", getattr(error, "details", None))}
        plan_only = proposal_only(state["goal"])
        workflow_report = needs_analysis_before_report(state["goal"]) and not plan_only
        mode = "PLAN" if plan_only else route["mode"]
        return save_progress(state, {"model_calls": count, "route": route, "route_error": "",
                                     "execution_mode": mode, "decision": None, "plan_only": plan_only,
                                     "workflow_report": workflow_report})

    def interpret_intent(state, context, count):
        try:
            intent = Intent.model_validate(interpret_model({
                key: context[key] for key in (
                    "goal", "answers", "input_files", "local_file_issues", "historical_files",
                    "required_artifacts", "session_preferences",
                ) if key in context
            } | {"selected_document": context.get("selected_document"),
                 "conversation_history": [{key: value for key, value in turn.items() if key != "python"}
                                          for turn in context["conversation_history"]],
                 "ordinal_runs": context.get("ordinal_runs", {}),
                 "validation_error": state.get("route_error", "")}))
        except (ValidationError, ToolError) as error:
            message = validation_message(error) if isinstance(error, ValidationError) else str(error)
            code = error.code if isinstance(error, ToolError) else "INVALID_ROUTE"
            if not state.get("route_error") and route_attempts > 1 and code in {
                "INVALID_ROUTE", "INVALID_MODEL_RESPONSE", "MODEL_OUTPUT_TRUNCATED",
                "NETWORK_ERROR", "UPSTREAM_TIMEOUT", "CONNECT_ERROR", "CONNECT_TIMEOUT", "READ_TIMEOUT",
            }:
                return {"model_calls": count, "decision": None, "route_error": message}
            return {"model_calls": count, "status": "failed",
                    **error_state(message, code, "routing", getattr(error, "details", None))}
        updates = {
            "intent": intent.model_dump(), "model_calls": count, "decision": None, "route_error": "",
            "execution_mode": "PLAN" if intent.operation == "compose" else "DIRECT",
            "plan_only": intent.proposal, "workflow_report": intent.html_report and intent.operation != "report",
        }
        if intent.formats and not state["explicit_requirements"] and intent.grid_mode != "inspect" and not intent.proposal:
            updates.update(required_artifacts=dict.fromkeys(intent.formats, 1), explicit_requirements=True)
        if intent.operation == "report":
            updates.update(status="succeeded", report_prompt=True)
        return save_progress(state, updates)

    def same_grid_selection(observation, selection):
        args = observation["arguments"]
        return all(set(args.get(key, [])) == set(values) for key, values in selection.items())

    def decide_grid(state, intent, observations, context):
        grid = [obs for obs in observations if obs["tool"] == "analyze_ocean_grid"]
        resolved = state.get("grid_resolution") or {}
        arguments = resolved.get("arguments", intent["arguments"])
        selection, issue = grid_selection(arguments, {item["name"] for item in context["input_files"]}, history_refs)
        inspected = next((obs for obs in reversed(grid) if obs["arguments"]["mode"] == "inspect"
                          and same_grid_selection(obs, selection)), None) if not issue else None
        inspected_ok = inspected and inspected["status"] == "succeeded"
        answers = len(state["answers"])
        correction = answers > resolved.get("answer_count", 0)
        if issue and not correction:
            return AskUser(action="ask_user", question=issue), {}
        if not issue and not inspected and not correction:
            return CallTool(action="call_tool", tool="analyze_ocean_grid",
                            arguments={"mode": "inspect", **selection}), {}
        if inspected and not inspected_ok and not correction:
            return ReportBlocked(action="report_blocked", reason=inspected["message"]), {}

        # Document text never enters parameter resolution. Only validated bindings do.
        standard = StandardRequest.model_validate(intent["standard"]) if intent["standard"] else None
        bindings = []
        failed_run_id = None
        validation_issue = issue or ""
        if inspected_ok and not correction:
            if intent["grid_mode"] == "inspect":
                return None, {}
            if standard:
                if not standard.fields:
                    return AskUser(action="ask_user", question=f"请指定《{standard.document}》中要采用的计算参数。"), {
                        "standard_blocked": True,
                    }
                if (any(f.startswith("threshold.") for f in standard.fields)
                        and not isinstance(arguments.get("variable"), str)):
                    return AskUser(action="ask_user", question="请指定规范阈值适用的文件变量。"), {
                        "standard_blocked": True,
                    }
                if not standard.requested_by([state["goal"], *(a["answer"] for a in state["answers"])]):
                    return AskUser(action="ask_user", question=f"请确认是否按《{standard.document}》执行。"), {"standard_blocked": True}
                query = standard_for_grid(standard, arguments, inspected)
                found = next((obs for obs in reversed(observations) if obs["tool"] == "lookup_analysis_standard"
                              and obs["arguments"] == query
                              and (obs.get("result", {}).get("status") == "matched"
                                   or obs.get("answer_count") == answers)), None)
                if found is None and search_standard is not None:
                    return CallTool(action="call_tool", tool="lookup_analysis_standard", arguments=query), {}
                if found and found["status"] == "succeeded":
                    bindings = found["result"]["bindings"]
                if not bindings:
                    return AskUser(action="ask_user", question=(
                        f"《{standard.document}》缺少可与文件核对的唯一结构化参数。"
                        "请补充规范原表，或明确指定本次采用的计算参数。"
                    )), {"standard_blocked": True}
            params = grid_arguments(intent["grid_mode"], arguments, selection, bindings)
            try:
                AnalyzeOceanGrid.model_validate(params)
            except ValidationError as error:
                validation_issue = validation_message(error)
            else:
                result = next((obs for obs in reversed(grid) if obs["arguments"] == params), None)
                if result and result["status"] == "succeeded":
                    return None, {}
                if not result:
                    return CallTool(action="call_tool", tool="analyze_ocean_grid", arguments=params), {
                        "standard_bindings": bindings,
                    }
                validation_issue = result["message"]
                failed_run_id = result["run_id"]
                if resolved.get("inspection_id") == failed_run_id:
                    return ReportBlocked(action="report_blocked", reason=validation_issue), {}
        inspection_id = failed_run_id or (inspected["run_id"] if inspected_ok else None)
        if (resolved.get("answer_count") == answers and resolved.get("inspection_id") == inspection_id) or resolve_grid is None:
            return AskUser(action="ask_user", question=validation_issue or "请补充计算所需的变量、区域或时间。"), {}
        result = GridResolution.model_validate(resolve_grid({
            "goal": state["goal"], "answers": state["answers"], "mode": intent["grid_mode"],
            "arguments": arguments, "input_files": context["input_files"], "historical_files": context["historical_files"],
            "inspection": inspect_rows(inspected) if inspected_ok else [],
            "validation_error": validation_issue or next(
                (obs["message"] for obs in reversed(grid) if obs["status"] == "failed"), ""),
        }))
        changes = {"grid_resolution": {"arguments": result.arguments if result.arguments is not None else arguments,
                                       "answer_count": answers, "inspection_id": inspection_id}}
        if result.question:
            return AskUser(action="ask_user", question=result.question), changes
        return None, {**changes, "decision": None}

    def decide(state: AgentState) -> dict:
        controlled = bool(state.get("workflow_version") and interpret_model)
        symbol = None
        if not controlled and search_knowledge is not None and not (
            state.get("uploads") or state.get("local_files") or state.get("local_file_issues")
            or state.get("knowledge_version") or state["answers"] or state.get("required_artifacts")
            or state.get("execution_mode") == "PLAN"
        ):
            symbol = variable_definition_symbol(state["goal"])
        if symbol and not state["steps"] and state["tool_calls"] < tool_limit:
            route = Route(mode="DIRECT", task_type="海洋变量释义", complexity="low",
                          reason="按变量标识符查询本地海洋知识库。",
                          requires_tools=True, requires_skill=False, requires_clarification=False,
                          missing_information=[], expected_deliverables=["变量定义与来源"]).model_dump()
            decision = CallTool(action="call_tool", tool="search_ocean_knowledge",
                                arguments={"question": state["goal"]}).model_dump(exclude_none=True)
            return save_progress(state, {"route": route, "execution_mode": "DIRECT",
                                         "route_error": "", "action_error": None,
                                         "decision": decision, "steps": [{"decision": decision}]})
        lookup = next((obs for step in state["steps"] if (obs := step.get("observation"))
                       and obs["tool"] == "search_ocean_knowledge"), None) if symbol else None
        if lookup is None and state["model_calls"] >= model_limit:
            return {"status": "blocked", **error_state("模型调用预算已用完。", "MODEL_BUDGET_EXHAUSTED", "model_action")}
        count = state["model_calls"] + (lookup is None)
        observations = [step["observation"] for step in state["steps"] if "observation" in step]
        request = "。".join([state["goal"], *(answer["answer"] for answer in state["answers"])])
        requested_counts = requested_file_counts(request)
        latest_turn = max((t.get("turn", 0) for t in model_history), default=0)
        selected_refs = set()
        for obs in observations:
            selected_refs.update(obs.get("arguments", {}).get("input_ref_ids", []))
            if obs["tool"] == "lookup_conversation_history":
                found = obs.get("result", {})
                selected_refs.update(f["id"] for f in found.get("detail", {}).get("files", []))
                for record in found.get("matches", []):
                    if record.get("file"):
                        selected_refs.add(record["file"]["id"])
        recent_files = [public_ref(ref, record) for ref, record in history_refs.items()
                        if record["turn"] > latest_turn - 6 and ref not in selected_refs]
        recent, recent_files, summaries = bound_history(
            model_history, recent_files, [summarize_observation(item) for item in observations])
        context = {
            "goal": state["goal"], "answers": state["answers"], "tools": catalog,
            **({"retry_reason": state["retry_reason"]} if state.get("retry_reason") else {}),
            **({"corrects_task": state["supersedes_task_id"]} if state.get("supersedes_task_id") else {}),
            "natural_earth_installed": installed_basemap() is not None,
            "today": date.today().isoformat(),
            "observations": summaries,
            "remaining_tool_calls": tool_limit - state["tool_calls"],
            "input_files": [
                *({"name": name, "size": upload_size(data)} for name, data in state.get("uploads", {}).items()),
                *({"name": name, "size": file["size"]} for name, file in state.get("local_files", {}).items()),
            ],
            "local_file_issues": state.get("local_file_issues", []),
            "required_artifacts": state.get("required_artifacts", {}),
            "requested_file_counts": requested_counts,
            "planned_artifacts": state.get("planned_artifacts", {}),
            "explicit_requirements": state.get("explicit_requirements", False),
            "conversation_history": recent,
            "historical_files": recent_files + [public_ref(ref, history_refs[ref]) for ref in sorted(selected_refs)
                                               if ref in history_refs],
        }
        if state.get("knowledge_version"):
            context["selected_document"] = {"name":state["knowledge_name"],"version":state["knowledge_version"]}
        checks = []
        if history is not None:
            ordinals = ordinal_runs(history, request)
            if ordinals:
                context["ordinal_runs"] = ordinals
            if re.search(r"对比|比较|差值|差异|(?:和|跟|与|比).{0,12}(?:上次|第一次)|(?:上次|第一次).{0,8}比", request):
                # An ordinal used just to inherit a region is not necessarily the comparison baseline.
                baseline = re.search(r"(?:和|跟|与|相比于?|相较于?|对比|比较)\s*(上一次|上次|最近一次|第一次|最早一次)", request)
                chosen = ordinals.get("first" if baseline and baseline[1] in {"第一次", "最早一次"} else "latest", []) if baseline else []
                detailed = {r["run_id"]: r for o in observations if o["tool"] == "lookup_conversation_history"
                            and (r := o.get("result", {}).get("detail"))}
                if len(chosen) == 1:
                    rid = chosen[0]["run_id"]
                    reference = detailed.get(rid) or history.lookup(run_id=rid).get("detail")
                elif not chosen and len(detailed) == 1:
                    reference = next(iter(detailed.values()))
                else:
                    reference = None
                if reference:
                    context["comparison_reference"] = {k: reference[k] for k in ("turn", "run_id", "observed", "files")}
                    inspected = []
                    for obs in observations:
                        if (obs["tool"] == "analyze_ocean_grid" and obs["status"] == "succeeded"
                                and obs.get("arguments", {}).get("mode") == "inspect"):
                            for filename, scope in inspected_scope(obs["result"].get("stdout", ""), reference["observed"].get("variable")):
                                inspected.append({"file": filename, **comparison_scope(reference["observed"], scope)})
                        if (obs["tool"] == "analyze_ocean_grid" and obs["status"] == "succeeded"
                                and obs.get("arguments", {}).get("mode") != "inspect"):
                            after = measured_scope(obs["result"].get("stdout"))
                            checks.append({"turn": reference["turn"], "baseline_run_id": reference["run_id"],
                                           "run_id": obs["run_id"], **comparison_scope(reference["observed"], after)})
                    context["comparison_preflight"] = inspected
                    context["comparison_checks"] = checks
            context["session_preferences"] = apply_preferences(dict(history.preferences), state["steps"], state.get("task_id"))
        if controlled and not state.get("intent"):
            return interpret_intent(state, context, count)
        if not controlled and route_model is not None and not state.get("route") and not state["steps"]:
            return select_route(state, context, count)
        plan = state.get("plan")
        mode = state.get("execution_mode", "DIRECT")
        if state.get("route") or controlled:
            context.update(execution_mode=mode, route=state.get("route"), plan=plan,
                           plan_only=state.get("plan_only", False), workflow_report=state.get("workflow_report", False))
            if plan:
                retained = {entry["run_id"] for entry in plan["steps"] if entry.get("run_id")
                            and entry["status"] in {"review", "succeeded"}}
                context["observations"] = [summarize_observation(obs) if obs.get("run_id") in retained else compact
                                           for obs, compact in zip(observations, summaries)]
        if state.get("action_error"):
            context["action_error"] = state["action_error"]
        intent = state.get("intent") if controlled else None
        operation = intent["operation"] if intent else None
        ready = next_plan_step(plan) if controlled and plan else None
        changes = {}
        automatic = None
        try:
            if intent:
                context.update(controlled_workflow=True, intent=intent, ready_step=ready,
                               standard_bindings=state.get("standard_bindings", []))
                query = intent["knowledge_query"] or (state["goal"] if operation == "knowledge" else None)
                if operation == "clarify":
                    automatic = AskUser(action="ask_user", question=intent["question"])
                elif (query and search_knowledge is not None
                      and (operation != "grid" or any(obs["tool"] == "analyze_ocean_grid"
                          and obs["status"] == "succeeded" for obs in observations))
                      and not any(obs["tool"] == "search_ocean_knowledge"
                                  and obs["arguments"]["question"] == query for obs in observations)
                      and not plan):
                    automatic = CallTool(action="call_tool", tool="search_ocean_knowledge",
                                         arguments={"question": query, "product": intent["product"]})
                elif operation == "knowledge":
                    if answer := exact_knowledge_answer(observations):
                        automatic = Finish(action="finish", answer=answer[0], source_ids=answer[1])
                elif operation == "grid":
                    automatic, changes = decide_grid(state, intent, observations, context)
                    if "decision" in changes:
                        return save_progress(state, {**changes, "model_calls": count})
                elif ready and ready["arguments"] is not None:
                    automatic = CallTool(action="call_tool", tool=ready["tool"], step_id=ready["id"],
                                         arguments=ready["arguments"])
            if automatic is not None:
                action = automatic
                if "grid_resolution" not in changes:
                    count -= 1
            elif lookup is None:
                action = ACTION.validate_python(model.decide(context))
            else:
                match = variable_definition_answer(symbol, lookup.get("result", {}))
                if match:
                    answer, refs = match
                    action = Finish(action="finish", answer=answer, source_ids=refs)
                elif lookup["status"] == "failed":
                    action = ReportBlocked(action="report_blocked", reason=lookup["message"])
                else:
                    action = Finish(action="finish",
                                    answer=f"本地资料未找到 `{symbol}` 的精确定义。可以提供产品名或文件变量属性供核对。")
        except ValidationError as error:
            message = validation_message(error)
            updates = {"model_calls": count, "decision": None, "action_error": message}
            if state.get("action_error"):
                updates.update(status="failed", **error_state(message, "INVALID_MODEL_ACTION", "model_action"))
            return updates
        except ToolError as error:
            return {"model_calls": count, "status": "failed",
                    **model_error_state(str(error), error.code, error.details)}
        except Exception as error:
            logging.getLogger("uvicorn.error.pisces").error(
                "模型动作内部错误 task_id=%s type=%s", state.get("task_id"), type(error).__name__,
            )
            return {"model_calls": count, "status": "failed",
                    **error_state("处理模型动作时遇到内部异常。", "INTERNAL_ERROR", "model_action")}

        def invalid_action(message):
            if state.get("action_error") == message:
                return {"model_calls": count, "decision": None, "status": "blocked",
                        **error_state(message, "INVALID_MODEL_ACTION", "model_action")}
            return {"model_calls": count, "decision": None, "action_error": message}

        files = set(state.get("uploads", {})) | set(state.get("local_files", {}))
        try:
            if controlled and isinstance(action, CallTool):
                if action.tool == "lookup_analysis_standard" and (automatic is None or operation != "grid"):
                    raise ValueError("只有后端可依据用户授权绑定规范参数。")
                if operation == "grid" and automatic is None:
                    raise ValueError("固定网格流程已由后端执行，请依据计算结果交付。")
                if operation == "knowledge" and action.tool not in {
                    "search_ocean_knowledge", "web_search", "web_fetch", "lookup_conversation_history",
                }:
                    raise ValueError("资料问答只使用检索和来源读取工具。")
                if operation == "document_data" and action.tool == "run_python":
                    refs = action.arguments.get("input_ref_ids", [])
                    knowledge_refs = [ref for ref in refs if isinstance(ref, str) and ref.startswith("knowledge:")]
                    pinned = state.get("knowledge_version")
                    if len(knowledge_refs) != 1 or (pinned and knowledge_refs[0] != "knowledge:" + pinned):
                        raise ValueError("统计须读取选定版本的完整知识库 CSV 或 JSON。")
                if (action.tool == "analyze_ocean_grid" and action.arguments.get("mode") != "inspect"
                        and operation not in {"grid", "compose"}):
                    raise ValueError("计算网格前需明确网格操作。")
                if action.step_id is not None and (not ready or action.step_id != ready["id"]):
                    raise ValueError("请为后端选定的就绪步骤补齐参数。")
            if isinstance(action, UpgradeToPlan):
                if controlled or not state.get("route") or mode != "DIRECT":
                    raise ValueError("只有已路由的 DIRECT 任务可以升级。")
                return save_progress(state, {"model_calls": count, "decision": None, "action_error": None,
                                             "execution_mode": "PLAN",
                                             "plan": {"version": 0, "steps": [], "revision_reason": action.reason}})
            if isinstance(action, SubmitPlan):
                if mode != "PLAN":
                    raise ValueError("先将任务升级为 PLAN，再提交计划。")
                if controlled and any(step.tool == "lookup_analysis_standard" for step in action.steps):
                    raise ValueError("规范参数由后端在固定网格流程中处理。")
                previous = plan if plan and plan["version"] else None
                revised = submit_plan(action, previous, tools, files, history_refs, observations, controlled=controlled)
                if plan and not previous and not revised["revision_reason"]:
                    revised["revision_reason"] = plan["revision_reason"]
                updates = {"model_calls": count, "decision": None, "action_error": None, "plan": revised}
                if state.get("plan_only"):
                    return {**updates, "status": "succeeded", "answer": "分析方案已生成。"}
                return save_progress(state, updates)
            if isinstance(action, VerifyStep):
                if controlled:
                    raise ValueError("后端根据工具结果核验步骤。")
                if mode != "PLAN" or not plan:
                    raise ValueError("请先提交科学计划。")
                return save_progress(state, {"model_calls": count, "decision": None, "action_error": None,
                                             "plan": verify_step(plan, action)})
            discovery = (isinstance(action, CallTool) and action.tool in
                         ({"search_skills", "list_skills", "search_ocean_knowledge"} if controlled
                          else {"search_skills", "list_skills"})
                         and action.step_id is None
                         and (not plan or not plan["steps"]))
            if controlled and state.get("plan_only") and isinstance(action, CallTool) and not discovery:
                raise ValueError("仅方案任务可以查询方法资料，请提交方案。")
            if mode == "PLAN" and isinstance(action, CallTool) and not discovery:
                if not plan or not plan["steps"]:
                    raise ValueError("请先提交可执行计划。")
                bind_call(plan, action.step_id, action.tool, action.arguments, tools, files, history_refs)
            elif isinstance(action, CallTool) and action.step_id is not None:
                raise ValueError("DIRECT 调用无需计划步骤 ID。")
            if mode == "PLAN" and isinstance(action, Finish):
                if not plan or not plan["steps"] or any(entry["status"] != "succeeded" for entry in plan["steps"]):
                    raise ValueError("所有必要步骤均通过核验后才能交付。")
        except ValueError as error:
            return invalid_action(str(error))

        layer_map = ("表层" in request and re.search(r"对比|比较|差值|差异", request)
                     and re.search(r"深度|层位|那一层", request) and re.search(r"图|分布", request))
        if ocean_skill and layer_map:
            names = [*state.get("uploads", {}), *state.get("local_files", {}),
                     *(item["name"] for item in context["historical_files"] if item["kind"] in {"upload", "local"})]
            layer_map = any(name.lower().endswith((".nc", ".nc4")) for name in names)
        if not controlled and ocean_skill and layer_map and isinstance(action, CallTool) and action.tool == "run_python":
            loaded = any(obs["tool"] == "load_analysis_skill" and obs["status"] == "succeeded"
                         and obs["arguments"].get("topic") == "change_section" for obs in observations)
            if not loaded:
                return invalid_action("先用 load_analysis_skill 加载 ocean-spatiotemporal 的 change_section 专题，再写两层对比脚本。")

        if isinstance(action, AskUser) and ocean_skill and not controlled:
            inspections = [obs for obs in observations if obs["tool"] == "analyze_ocean_grid"
                           and obs["arguments"].get("mode") == "inspect"]
            filenames = [*state.get("local_files", {}), *state.get("uploads", {})]
            attempted_history = any(obs["arguments"].get("input_ref_ids") for obs in inspections)
            has_netcdf = any(name.lower().endswith((".nc", ".nc4")) for name in filenames) or attempted_history
            if has_netcdf and not any(obs["status"] == "succeeded" for obs in inspections[-1:]):
                return invalid_action("先调用 analyze_ocean_grid 并成功完成 inspect，再按数据内容补问。"
                                      "若失败可修正选文件参数；文件确实无法读取时报告具体阻碍。")

        decision = action.model_dump()
        if isinstance(action, CallTool) and action.step_id is None:
            decision.pop("step_id")
        required = dict(state.get("required_artifacts", {}))
        if not state.get("explicit_requirements"):
            required = {kind: 1 for kind in required}
            if (controlled and operation == "grid" and isinstance(action, CallTool)
                    and action.tool == "analyze_ocean_grid" and action.arguments["mode"] != "inspect"):
                required.update(png=1, csv=1)
            if ocean_skill and layer_map:
                required.update(png=1, csv=1)
            for kind in action.required_artifacts:
                required[kind] = 1
        for kind, count_required in requested_counts.items():
            required[kind] = count_required
        updates = {
            **changes, "model_calls": count, "decision": decision, "action_error": None,
            "steps": [*state["steps"], {"decision": decision}],
            "required_artifacts": required,
            "planned_artifacts": action.required_artifacts or state.get("planned_artifacts", {}),
        }
        if isinstance(action, CallTool) and mode == "PLAN" and action.step_id and state["tool_calls"] < tool_limit:
            updates["plan"] = replace_step(plan, action.step_id, status="running")
        if isinstance(action, AskUser):
            updates.update(status="waiting_input", question={"id": uuid4().hex, "text": action.question})
        elif isinstance(action, ReportBlocked):
            updates.update(status="blocked", **error_state(action.reason, "MODEL_REPORTED_BLOCK", "model_action"))
        elif isinstance(action, Finish):
            if controlled and operation == "grid":
                calculated = next((obs for obs in reversed(observations)
                                   if obs["tool"] == "analyze_ocean_grid" and obs["status"] == "succeeded"
                                   and obs["arguments"]["mode"] == intent["grid_mode"]), None)
                if not calculated:
                    return invalid_action("网格操作尚未执行。")
                action.run_ids = [calculated["run_id"]]
                action.artifact_ids = [item["artifact_id"] for item in calculated["result"]["artifacts"]]
            if controlled and operation == "document_data":
                calculations = [obs for obs in observations if obs["status"] == "succeeded" and obs["tool"] == "run_python"
                                and any(ref.startswith("knowledge:") for ref in obs["arguments"].get("input_ref_ids", []))]
                if not calculations:
                    return invalid_action("知识库统计需要完整源文件的成功计算记录。")
                action.run_ids = list(dict.fromkeys([*action.run_ids, *(obs["run_id"] for obs in calculations)]))
            results = {
                obs["run_id"]: obs for obs in observations if obs["status"] == "succeeded"
            }
            if mode == "PLAN":
                verified = {entry["run_id"] for entry in plan["steps"] if entry.get("run_id")}
                rejected = {step["observation"]["run_id"] for step in state["steps"]
                            if step.get("decision", {}).get("step_id") and step.get("observation")}
                rejected.update(plan.get("superseded_run_ids", []))
                results = {rid: obs for rid, obs in results.items() if rid in verified or rid not in rejected}
            sources = {
                source["source_id"]: source for obs in results.values()
                for source in obs["result"].get("sources", [])
            }
            bound_chunks = {item["chunk_id"] for item in state.get("standard_bindings", [])}
            if bound_chunks:
                action.source_ids = list(dict.fromkeys([*action.source_ids,
                    *(ref for ref, source in sources.items() if source.get("chunk_id") in bound_chunks)]))
            delivery = action.model_dump()
            updates.update(decision=delivery, steps=[*state["steps"], {"decision": delivery}])
            artifacts = {
                file["artifact_id"]: file for obs in results.values()
                for file in obs["result"].get("artifacts", [])
            }
            selected = [artifacts[ref] for ref in dict.fromkeys(action.artifact_ids) if ref in artifacts]
            missing = missing_artifacts(required, selected)
            daily_missing = not missing and missing_daily_figures(request, requested_counts, selected, results)
            if any(run_id not in results for run_id in action.run_ids):
                updates.update(status="failed", **error_state("完成请求引用了不存在或未成功的工具运行。",
                                                             "INVALID_DELIVERY", "delivery"))
            elif any(source_id not in sources for source_id in action.source_ids):
                message = "文档版本号不能作为 source_id。请先检索原记录，引用返回的 source_id；全表计算引用实际 run_id。"
                if state.get("knowledge_version") and state.get("action_error") != message and state["tool_calls"] < tool_limit:
                    updates.update(decision=None, action_error=message)
                else:
                    updates.update(status="failed", **error_state("完成请求引用了本次任务中不存在的来源。",
                                                                 "INVALID_DELIVERY", "delivery"))
            elif any(ref not in artifacts for ref in action.artifact_ids):
                updates.update(status="failed", **error_state("完成请求引用了本次任务中不存在的文件。",
                                                             "INVALID_DELIVERY", "delivery"))
            elif missing or daily_missing:
                message = ("按要求分别交付每个日期的 PNG。内置地图每次选择一个日期，自写图文件名标明实际日期。"
                           if daily_missing else "仍需交付已验证的文件：" + "、".join(f"{kind} × {n}" for kind, n in missing.items()))
                if state["tool_calls"] >= tool_limit or state.get("action_error") == message:
                    updates.update(status="blocked", **error_state(message, "MISSING_ARTIFACTS", "delivery",
                                                                  {"missing_artifacts": missing}))
                else:
                    updates.update(decision=None, action_error=message)
            else:
                cited_pages = {}
                for source_id in action.source_ids:
                    source = sources[source_id]
                    chunk_id = source.get("chunk_id")
                    key = ("knowledge", chunk_id) if chunk_id else ("web", source["url"])
                    if key not in cited_pages or "content" in source:
                        cited_pages[key] = source
                updates.update(
                    status="succeeded", answer=action.answer.strip(),
                    outputs=[results[run_id] for run_id in dict.fromkeys(action.run_ids)],
                    sources=list(cited_pages.values()),
                    artifacts=selected, comparison_checks=checks,
                    table_evidence=[e for obs in results.values() for e in obs["result"].get("table_evidence", [])
                                    if e["artifact_id"] in action.artifact_ids],
                )
        elif state["tool_calls"] >= tool_limit:
            updates.update(status="blocked", **error_state("工具调用预算已用完。", "TOOL_BUDGET_EXHAUSTED", "tool"))
        elif checkpoint is not None:
            checkpoint({**state, **updates})
        return updates

    def execute(state: AgentState) -> dict:
        decision = state["decision"]
        name, arguments = decision["tool"], decision["arguments"]
        observation = {"tool": name, "arguments": arguments, "run_id": None, "status": "failed"}
        if name == "lookup_analysis_standard":
            observation["answer_count"] = len(state["answers"])
        if name not in tools:
            observation.update(code="UNKNOWN_TOOL", message=f"工具未注册：{name}")
        else:
            _, schema, handler = tools[name]
            try:
                params = schema.model_validate(arguments)
            except ValidationError as error:
                observation.update(code="INVALID_ARGUMENTS", message=validation_message(error))
            else:
                observation["run_id"] = uuid4().hex
                try:
                    if (state.get("intent") and name == "analyze_ocean_grid" and params.mode != "inspect"
                            and not any(obs["tool"] == name and obs["status"] == "succeeded"
                                        and obs["arguments"]["mode"] == "inspect"
                                        and same_grid_selection(obs, {"files": params.files, "input_ref_ids": params.input_ref_ids})
                                        for step in state["steps"] if (obs := step.get("observation")))):
                        raise ToolError("计算前须检查同一组文件及引用。", "GRID_INSPECTION_REQUIRED")
                    if name == "list_skills" and any(
                        obs.get("tool") == name and obs["status"] == "succeeded"
                        and obs["arguments"].get("include_reference", False) == params.include_reference
                        for step in state["steps"] if (obs := step.get("observation"))
                    ):
                        raise ToolError("本任务已展开这一范围，请沿用清单并按 ID 查询详情。", "SKILL_LIST_ALREADY_SHOWN")
                    if name in {"run_python", "analyze_ocean_grid", "inspect_numpy"}:
                        if name == "analyze_ocean_grid" and params.mode != "inspect":
                            skill = "ocean-threshold-events" if params.mode == "threshold" else "ocean-spatiotemporal"
                            topic = (None if params.mode == "threshold" else "currents" if params.current else "sound_speed" if params.sound_speed else
                                     "change_section" if params.mode in {"change", "section"} else None)
                            for procedure in dict.fromkeys([None, topic]):
                                if not any(obs.get("tool") == "load_analysis_skill" and obs["status"] == "succeeded"
                                           and obs["arguments"].get("name") == skill
                                           and obs["arguments"].get("topic") == procedure
                                           for step in state["steps"] if (obs := step.get("observation"))):
                                    load_analysis_skill(skill, procedure)
                            observation["procedure"] = {"name": skill, "topic": topic}
                        params_dict = params.model_dump()
                        refs = {}
                        selected_uploads = []
                        copied_size = 0
                        available = history_refs
                        if state.get("execution_mode") == "PLAN":
                            entries = {entry["spec"]["id"]: entry for entry in state["plan"]["steps"]}
                            allowed = set(dependency_artifacts(entries[decision["step_id"]], entries))
                            intermediate = {file["artifact_id"]: {"name": file["name"], "size": file["size"],
                                            "kind": file["kind"], "file": file}
                                            for step in state["steps"]
                                            for file in step.get("observation", {}).get("result", {}).get("artifacts", [])
                                            if file["artifact_id"] in allowed}
                            available = {**history_refs, **intermediate}
                        for ref in dict.fromkeys(params_dict.pop("input_ref_ids")):
                            if ref not in available:
                                raise ToolError("所选文件引用不属于当前会话。", "UNKNOWN_INPUT_REF")
                            record = available[ref]
                            if record["kind"] == "local":
                                refs[ref] = (record["name"], record["file"])
                                continue
                            if record["kind"] == "upload" and read_upload is not None:
                                try:
                                    refs[ref] = (record["name"], read_upload(record["file"]))
                                except (OSError, ValueError):
                                    raise ToolError(f"历史上传文件 {record['name']} 不可读取。", "INPUT_UNAVAILABLE") from None
                                selected_uploads.append((record["name"], record["size"]))
                                continue
                            copied_size += record["size"]
                            if copied_size > MAX_ARTIFACTS:
                                raise ToolError("所选历史文件合计不得超过 20 MiB。", "INPUT_LIMIT")
                            try:
                                data = record["file"].get("data")
                                refs[ref] = (record["name"], data if data is not None else read_blob(record["file"]))
                            except OSError:
                                raise ToolError(f"历史文件 {record['name']} 不可读取。", "INPUT_UNAVAILABLE") from None
                        previous = [
                            file for step in state["steps"]
                            for file in step.get("observation", {}).get("result", {}).get("artifacts", [])
                        ]
                        if state.get("execution_mode") == "PLAN":
                            # Only published, verified dependencies and current deliveries count toward active artifacts.
                            active = {ref for entry in state["plan"]["steps"] if entry["status"] == "succeeded"
                                      for ref in entry.get("artifact_ids", [])}
                            previous = [file for file in previous if file["artifact_id"] in active]
                        if name == "analyze_ocean_grid":
                            mode = params_dict["mode"]
                            default = ["png", "csv"]
                            requested = state["required_artifacts"]
                            formats = [kind for kind in ("png", "csv", "json") if kind in requested]
                            if "data" in requested and not {"csv", "json"}.intersection(formats):
                                formats.append("csv")
                            if not state["explicit_requirements"]:
                                formats = list(dict.fromkeys([*default, *formats]))
                            params_dict["formats"] = [] if mode == "inspect" else formats
                        uploads, local_files = {}, dict(state.get("local_files", {}))
                        selections = params_dict.get("files")
                        for filename, file in state.get("uploads", {}).items():
                            if selections is not None and filename not in selections:
                                continue
                            selected_uploads.append((filename, upload_size(file)))
                            if isinstance(file, bytes):
                                uploads[filename] = file
                            else:
                                try:
                                    local_files[filename] = read_upload(file)
                                except (OSError, ValueError):
                                    raise ToolError(f"上传文件 {filename} 不可读取。", "INPUT_UNAVAILABLE") from None
                        try:
                            validate_upload_sizes(selected_uploads)
                        except ValueError as error:
                            raise ToolError(str(error), "INPUT_LIMIT") from error
                        result = handler(
                            **params_dict, uploads=uploads, references=refs,
                            local_files=local_files,
                            file_limit=MAX_FILES - len(previous),
                            byte_limit=MAX_ARTIFACTS - sum(file["size"] for file in previous),
                        )
                        if name == "run_python":
                            if (state.get("intent") or {}).get("operation") == "compose":
                                result["custom_analysis"] = True
                            try:
                                for file in result["artifacts"]:
                                    check_weighted_means(file)
                            except (UnicodeError, ValueError) as error:
                                raise ToolError(str(error), "INVALID_RESULT_TABLE") from error
                    else:
                        if name == "record_session_preference":
                            words = [state["goal"], *(a["answer"] for a in state["answers"])]
                            if not any(params.quote in word for word in words):
                                raise ToolError("偏好必须逐字引用本轮用户的持续要求或取消指令。", "INVALID_PREFERENCE")
                        result = handler(**params.model_dump(exclude_none=True)) if name == "search_ocean_knowledge" else handler(**params.model_dump())
                except ToolError as error:
                    observation.update(code=error.code, message=str(error))
                    if error.details is not None:
                        observation["details"] = error.details
                except Exception as error:
                    logging.getLogger("uvicorn.error.pisces").error(
                        "工具内部错误 task_id=%s run_id=%s type=%s",
                        state.get("task_id"), observation["run_id"], type(error).__name__,
                    )
                    observation.update(code="INTERNAL_ERROR", message="工具执行时遇到内部异常。")
                else:
                    if name in {"run_python", "analyze_ocean_grid"}:
                        for index, file in enumerate(result["artifacts"], 1):
                            file["artifact_id"] = f"{observation['run_id']}:{index}"
                        scope = measured_scope(result.get("stdout")) if name == "analyze_ocean_grid" else {}
                        evidence = [item for file in result["artifacts"] for item in chat_evidence(file, scope)]
                        if evidence:
                            result["table_evidence"] = evidence
                        missing = missing_artifacts(state.get("required_artifacts", {}), [*previous, *result["artifacts"]])
                        if missing:
                            result["missing_artifacts"] = missing
                    if "sources" in result:
                        result = {
                            **result,
                            "sources": [
                                {**source, "source_id": f"{observation['run_id']}:{index}"}
                                for index, source in enumerate(result["sources"], 1)
                            ],
                        }
                    observation.update(status="succeeded", result=result)
        return {"tool_calls": state["tool_calls"] + 1, "observation": observation}

    def signature(obs: dict) -> tuple:
        return (
            obs["tool"], json.dumps(obs["arguments"], sort_keys=True, ensure_ascii=False),
            obs.get("code"), obs.get("message"),
        )

    def feedback(state: AgentState) -> dict:
        observation = state["observation"]
        steps = [*state["steps"][:-1], {**state["steps"][-1], "observation": observation}]
        updates = {"steps": steps, "observation": None}
        if state.get("execution_mode") == "PLAN" and (step_id := state["decision"].get("step_id")):
            plan = state["plan"]
            entry = next(item for item in plan["steps"] if item["spec"]["id"] == step_id)
            updates["plan"] = replace_step(plan, step_id, **observed_step(entry, observation, controlled=bool(state.get("intent"))))
        if observation["status"] == "succeeded" and observation["tool"] == "analyze_ocean_grid":
            required = dict(state["required_artifacts"])
            for file in observation["result"]["artifacts"]:
                required[file["kind"]] = max(1, required.get(file["kind"], 0))
            updates["required_artifacts"] = required
        failure = tool_error_state(observation) if observation["status"] == "failed" else None
        if failure and failure["error_code"] == "NETCDF_DATE_UNAVAILABLE" and not any(
                item["question"].startswith("请求的日期缺少数据") for item in state["answers"]):
            reason = failure["error"]
            updates.update(status="waiting_input", question={"id": uuid4().hex,
                           "text": f"请求的日期缺少数据。{reason} 请指定要使用的日期，或补传覆盖原日期的文件。"})
        elif observation["status"] == "failed" and len(steps) > 1:
            previous = next((step["observation"] for step in reversed(steps[:-1]) if "observation" in step), None)
            if previous and signature(previous) == signature(observation):
                updates.update(status="blocked", **tool_error_state(observation, attempts=2))
        if checkpoint is not None:
            checkpoint({**state, **updates})
        return updates

    graph = StateGraph(AgentState)
    graph.add_node("decide", decide)
    graph.add_node("execute", execute)
    graph.add_node("feedback", feedback)
    graph.add_edge(START, "decide")
    def next_after_decision(state: AgentState):
        if state["status"] != "running":
            return END
        return "execute" if state["decision"] else "decide"

    graph.add_conditional_edges("decide", next_after_decision)
    graph.add_edge("execute", "feedback")
    graph.add_conditional_edges("feedback", lambda s: "decide" if s["status"] == "running" else END)
    compiled = graph.compile()

    def run(state: AgentState) -> AgentState:
        if state["status"] != "running":
            return state
        return compiled.invoke(state, config={"recursion_limit": model_limit * 3 + 2})

    return run


def resume(state: AgentState, question_id: str, answer: str) -> AgentState:
    question = state.get("question")
    if state["status"] != "waiting_input" or not question or question["id"] != question_id:
        raise ValueError("问题已失效，请使用当前问题。")
    if not answer.strip():
        raise ValueError("请输入补充信息。")
    answers = [*state["answers"], {"question_id": question_id, "question": question["text"], "answer": answer.strip()}]
    updated = {**state, "status": "running", "question": None, "answers": answers}
    if state.get("standard_blocked") or (state.get("intent") or {}).get("operation") == "clarify":
        updated.update(intent=None, plan=None, grid_resolution=None, standard_blocked=False, standard_bindings=[])
    if path_references(answer):
        files, issues = user_files(answer, existing=state.get("local_files"), upload_names=state.get("uploads", {}))
        updated.update(local_files=files, local_file_issues=issues)
    return updated
