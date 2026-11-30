import json
import logging
import re
from datetime import date
from collections import Counter
from typing import Annotated, Literal, Protocol, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, TypeAdapter, ValidationError, model_validator

from .capabilities import ToolError, web_fetch, web_search
from .data_formats import validate_upload_sizes
from .diagnostics import error_state, model_error_state, tool_error_state
from .local_inputs import LocalInput, path_references, user_files
from .ocean_analysis import AnalyzeOceanGrid, InspectNumpy, LoadAnalysisSkill, analyze_ocean_grid, inspect_numpy, load_analysis_skill
from .sandbox import MAX_ARTIFACTS, MAX_CODE, MAX_FILES, installed_basemap, run_python


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Action(StrictModel):
    required_artifacts: dict[Literal["png", "csv", "json", "data"], Annotated[int, Field(ge=1, le=5)]] = Field(default_factory=dict)


class CallTool(Action):
    action: Literal["call_tool"]
    tool: str
    arguments: dict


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
    Annotated[CallTool | AskUser | Finish | ReportBlocked, Field(discriminator="action")]
)


class ReadNote(StrictModel):
    note_id: str = Field(min_length=1)


class CountChars(StrictModel):
    text: str


class Search(StrictModel):
    query: str = Field(min_length=1, max_length=128)


class SearchOceanKnowledge(StrictModel):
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


class AgentState(TypedDict, total=False):
    goal: str
    status: str
    answers: list[dict]
    steps: list[dict]
    tool_calls: int
    model_calls: int
    decision: dict | None
    observation: dict | None
    question: dict | None
    outputs: list[dict]
    answer: str
    sources: list[dict]
    error: str | None
    error_code: str
    error_details: dict
    action_error: str | None
    uploads: dict[str, bytes | dict]
    local_files: dict[str, LocalInput]
    local_file_issues: list[str]
    required_artifacts: dict[str, int]
    planned_artifacts: dict[str, int]
    explicit_requirements: bool
    artifacts: list[dict]
    task_id: str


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
    ocean_skill=False,
):
    tools = make_tools(notes)
    if search_knowledge is not None:
        tools["search_ocean_knowledge"] = (
            "在本地海洋资料中查询产品手册、质量报告或 CF 标准。返回带来源 ID 的原文。"
            "question 为具体知识问题，product 可填确知的产品名或 ID。",
            SearchOceanKnowledge,
            search_knowledge,
        )
    if ocean_skill:
        tools["load_analysis_skill"] = (
            "加载 ocean-spatiotemporal（时空分布、区域对比、剖面）或 ocean-threshold-events"
            "（超限面积、频次、连续事件和发生判定）。先省略 topic 加载技能。"
            "有正式事件定义时可查 ocean-threshold-events 的 event_definitions 专题。",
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
    history_refs = history_refs or {}
    model_history = [
        {**turn, "answer": excerpt(turn.get("answer") or "", 1600)}
        for turn in conversation_history[:-2]
    ] + list(conversation_history[-2:])
    catalog = [
        {"name": name, "description": description, "arguments_schema": schema.model_json_schema()}
        for name, (description, schema, _) in tools.items()
    ]

    def decide(state: AgentState) -> dict:
        if state["model_calls"] >= model_limit:
            return {"status": "blocked", **error_state("模型调用预算已用完。", "MODEL_BUDGET_EXHAUSTED", "model_action")}
        count = state["model_calls"] + 1
        observations = [step["observation"] for step in state["steps"] if "observation" in step]
        request = "。".join([state["goal"], *(answer["answer"] for answer in state["answers"])])
        requested_counts = requested_file_counts(request)
        context = {
            "goal": state["goal"], "answers": state["answers"], "tools": catalog,
            "natural_earth_installed": installed_basemap() is not None,
            "today": date.today().isoformat(),
            "observations": [summarize_observation(item) for item in observations],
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
            "conversation_history": model_history,
            "historical_files": [
                {"id": ref, **{key: value for key, value in record.items() if key != "file"}}
                for ref, record in history_refs.items()
            ],
        }
        if state.get("action_error"):
            context["action_error"] = state["action_error"]
        try:
            action = ACTION.validate_python(model.decide(context))
        except ValidationError as error:
            message = validation_message(error)
            updates = {"model_calls": count, "decision": None, "action_error": message}
            if state.get("action_error"):
                updates.update(status="failed", **error_state(message, "INVALID_MODEL_ACTION", "model_action"))
            return updates
        except ModelError as error:
            return {"model_calls": count, "status": "failed",
                    **model_error_state(str(error), error.code, error.details)}
        except Exception as error:
            logging.getLogger("uvicorn.error.pisces").error(
                "模型动作内部错误 task_id=%s type=%s", state.get("task_id"), type(error).__name__,
            )
            return {"model_calls": count, "status": "failed",
                    **error_state("处理模型动作时遇到内部异常。", "INTERNAL_ERROR", "model_action")}

        layer_map = ("表层" in request and re.search(r"对比|比较|差值|差异", request)
                     and re.search(r"深度|层位|那一层", request) and re.search(r"图|分布", request))
        if ocean_skill and layer_map:
            names = [*state.get("uploads", {}), *state.get("local_files", {}),
                     *(item["name"] for item in context["historical_files"] if item["kind"] in {"upload", "local"})]
            layer_map = any(name.lower().endswith((".nc", ".nc4")) for name in names)
        if ocean_skill and layer_map and isinstance(action, CallTool) and action.tool == "run_python":
            loaded = any(obs["tool"] == "load_analysis_skill" and obs["status"] == "succeeded"
                         and obs["arguments"].get("topic") == "change_section" for obs in observations)
            if not loaded:
                return {"model_calls": count, "decision": None,
                        "action_error": "先用 load_analysis_skill 加载 ocean-spatiotemporal 的 change_section 专题，再写两层对比脚本。"}

        if isinstance(action, AskUser) and ocean_skill:
            loaded = any(obs["tool"] == "load_analysis_skill" and obs["status"] == "succeeded"
                         for obs in observations)
            inspections = [obs for obs in observations if obs["tool"] == "analyze_ocean_grid"
                           and obs["arguments"].get("mode") == "inspect"]
            filenames = [*state.get("local_files", {}), *state.get("uploads", {})]
            attempted_history = any(obs["arguments"].get("input_ref_ids") for obs in inspections)
            has_netcdf = any(name.lower().endswith((".nc", ".nc4")) for name in filenames) or attempted_history
            if loaded and has_netcdf and not any(obs["status"] == "succeeded" for obs in inspections[-1:]):
                return {"model_calls": count, "decision": None,
                        "action_error": "先调用 analyze_ocean_grid 并成功完成 inspect，再按数据内容补问。"
                                        "若失败可修正选文件参数；文件确实无法读取时报告具体阻碍。"}

        decision = action.model_dump()
        required = dict(state.get("required_artifacts", {}))
        if not state.get("explicit_requirements"):
            required = {kind: 1 for kind in required}
            if ocean_skill and layer_map:
                required.update(png=1, csv=1)
            for kind in action.required_artifacts:
                required[kind] = 1
        for kind, count_required in requested_counts.items():
            required[kind] = count_required
        updates = {
            "model_calls": count, "decision": decision, "action_error": None,
            "steps": [*state["steps"], {"decision": decision}],
            "required_artifacts": required,
            "planned_artifacts": action.required_artifacts or state.get("planned_artifacts", {}),
        }
        if isinstance(action, AskUser):
            updates.update(status="waiting_input", question={"id": uuid4().hex, "text": action.question})
        elif isinstance(action, ReportBlocked):
            updates.update(status="blocked", **error_state(action.reason, "MODEL_REPORTED_BLOCK", "model_action"))
        elif isinstance(action, Finish):
            results = {
                obs["run_id"]: obs for obs in observations if obs["status"] == "succeeded"
            }
            sources = {
                source["source_id"]: source for obs in results.values()
                for source in obs["result"].get("sources", [])
            }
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
                    artifacts=selected,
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
                    if name in {"run_python", "analyze_ocean_grid", "inspect_numpy"}:
                        if name == "analyze_ocean_grid" and not any(
                            step.get("observation", {}).get("tool") == "load_analysis_skill"
                            and step["observation"]["status"] == "succeeded" for step in state["steps"]
                        ):
                            skill = "ocean-threshold-events" if params.mode == "threshold" else "ocean-spatiotemporal"
                            raise ToolError(f"请先加载 {skill} 技能。", "SKILL_REQUIRED")
                        params_dict = params.model_dump()
                        refs = {}
                        selected_uploads = []
                        copied_size = 0
                        for ref in dict.fromkeys(params_dict.pop("input_ref_ids")):
                            if ref not in history_refs:
                                raise ToolError("所选文件引用不属于当前会话。", "UNKNOWN_INPUT_REF")
                            record = history_refs[ref]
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
                                refs[ref] = (record["name"], read_blob(record["file"]))
                            except OSError:
                                raise ToolError(f"历史文件 {record['name']} 不可读取。", "INPUT_UNAVAILABLE") from None
                        previous = [
                            file for step in state["steps"]
                            for file in step.get("observation", {}).get("result", {}).get("artifacts", [])
                        ]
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
                    else:
                        result = handler(**params.model_dump())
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
        if observation["status"] == "succeeded" and observation["tool"] == "analyze_ocean_grid":
            required = dict(state["required_artifacts"])
            for file in observation["result"]["artifacts"]:
                required[file["kind"]] = max(1, required.get(file["kind"], 0))
            updates["required_artifacts"] = required
        if observation["status"] == "failed" and len(steps) > 1:
            previous = steps[-2].get("observation")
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
    if path_references(answer):
        files, issues = user_files(answer, existing=state.get("local_files"), upload_names=state.get("uploads", {}))
        updated.update(local_files=files, local_file_issues=issues)
    return updated
