"""Public failure summaries shared by the workbench and follow-up turns."""

import re
from pathlib import PurePosixPath

TERMINAL_FAILURES = {"failed", "blocked", "interrupted"}
MODEL_RESPONSE_CODES = {
    "MODEL_OUTPUT_TRUNCATED", "MODEL_CONTENT_FILTERED", "INCOMPLETE_MODEL_RESPONSE",
    "INVALID_MODEL_RESPONSE", "INVALID_MODEL_ENVELOPE",
}

SUGGESTIONS = {
    "CONNECT_ERROR": "检查网络或代理后重试，也可以切换模型。",
    "CONNECT_TIMEOUT": "检查网络或代理后重试，也可以切换模型。",
    "NETWORK_ERROR": "检查网络或代理后重试，也可以切换模型。",
    "READ_TIMEOUT": "可以稍后重试、切换模型，或把本次分析拆成较小的步骤。",
    "WRITE_TIMEOUT": "检查网络后重试。也可以缩小本轮分析范围。",
    "RATE_LIMITED": "请稍后重试，或切换模型。",
    "AUTH_REQUIRED": "请检查所选模型的服务端 API Key，或切换到另一个已配置的模型。",
    "REQUEST_DENIED": "请核对所选模型的访问权限，或切换模型。",
    "INSUFFICIENT_BALANCE": "请核对模型服务余额，或切换模型。",
    "TLS_ERROR": "请检查服务端证书和代理配置，或切换模型。",
    "REQUEST_INTERRUPTED": "请检查网络后重试，或切换模型。",
    "MODEL_OUTPUT_TRUNCATED": "缩小本轮范围，例如先分析表层温度，只输出差值图。",
    "MODEL_CONTENT_FILTERED": "请调整请求内容后再试。",
    "INVALID_MODEL_RESPONSE": "可以把本轮任务拆成更短的步骤，或切换模型。",
    "INVALID_MODEL_ENVELOPE": "请稍后重试，或切换模型。",
    "INCOMPLETE_MODEL_RESPONSE": "请稍后重试，或切换模型。",
    "INVALID_MODEL_ACTION": "可以明确本轮所需步骤与交付格式，或切换模型。",
    "INVALID_REPORT_SELECTION": "可以缩小报告范围，或明确要采用的图表后重新生成。",
    "INTERNAL_ERROR": "可以重试。若再次失败，请把任务编号提供给维护人员。",
    "SERVICE_INTERRUPTED": "可以在本会话里从已经完成的步骤接着处理。",
    "TOOL_FAILURE": "请按提示修改参数或补充数据，再继续处理。",
    "INVALID_ARGUMENTS": "请根据上面的字段提示修改参数，再继续处理。",
    "UNKNOWN_INPUT_REF": "请指定当前会话中的文件，或重新上传。",
    "LOCAL_INPUT_CHANGED": "请重新指定可读取的文件或重新上传。",
    "INPUT_UNAVAILABLE": "请确认文件仍可读取，必要时重新上传。",
    "PYTHON_TIMEOUT": "可以缩小时间、深度或空间范围，再继续处理。",
    "NETCDF_DATE_UNAVAILABLE": "可改用上面列出的日期，或上传覆盖所请求日期的文件。",
    "MISSING_ARTIFACTS": "可以沿用已生成的产物补齐缺少的格式，或指定本轮先交付哪些文件。",
    "INVALID_DELIVERY": "请明确本轮要交付的图表或来源，再继续处理。",
    "TOOL_BUDGET_EXHAUSTED": "把剩余工作拆成较小的步骤，按顺序继续处理。",
    "MODEL_BUDGET_EXHAUSTED": "把剩余工作拆成较小的步骤，按顺序继续处理。",
    "REPORT_EVIDENCE_MISSING": "请指定可用的分析结果、原表或图件，再生成报告。",
}

PHASES = {"connect", "write_request", "wait_headers", "read_body", "decode_response", "http_response"}
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,79}")
SECRET = re.compile(
    r"\b(?:Bearer\s+[^\s,;]+|sk-[A-Za-z0-9._-]+|"
    r"(?:api[_ -]?key|token|authorization|password|secret|credential)[\"']?\s*[:=]\s*"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s，。;,]+))", re.I
)
HOST_PATH = re.compile(r'(?<![\w:/])(?:/(?:Users|home|private|tmp|var|etc|Volumes|opt)|[A-Za-z]:[\\/])[^\s"\'，。；、,)]+')
MISSING_DATES = re.compile(r"请求日期缺失或超出时间覆盖。可用日期（最多前 20 个）：(.*)")


def safe_message(message):
    text = str(message or "").strip()
    if "Traceback (most recent call last):" in text or re.search(r'(?m)^\s*File ".+", line \d+', text):
        lines = text.splitlines()
        text = lines[-1] if lines else ""
        if not re.match(r"\w+(?:Error|Exception):", text):
            text = "Python 执行出错。"
    text = SECRET.sub("〈凭据已隐藏〉", text)
    text = HOST_PATH.sub(lambda match: PurePosixPath(match[0].replace("\\", "/")).name, text)
    return " ".join(text.split())[:480]


def safe_details(details):
    public = {}
    for key in ("http_status", "retry_count", "elapsed_ms", "attempts", "exit_status"):
        value = details.get(key)
        if type(value) is int:
            public[key] = value
    for key in ("tool", "finish_reason"):
        value = details.get(key)
        if isinstance(value, str) and TOKEN.fullmatch(value) and not SECRET.search(value):
            public[key] = value
    phase = details.get("phase")
    if isinstance(phase, str) and phase in PHASES:
        public["phase"] = phase
    request_id = details.get("request_id")
    if isinstance(request_id, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,128}", request_id) and not SECRET.search(request_id):
        public["request_id"] = request_id
    missing = details.get("missing_artifacts")
    if isinstance(missing, dict):
        public["missing_artifacts"] = {key: count for key, count in missing.items()
                                       if key in {"png", "csv", "json", "data"} and type(count) is int and count > 0}
    if isinstance(details.get("files"), list):
        public["files"] = [safe_message(name) for name in details["files"][:10] if isinstance(name, str)]
    return public


def error_state(message, code, stage, details=None):
    return {"error": safe_message(message), "error_code": code,
            "error_details": {"stage": stage, **safe_details(details or {})}}


def model_error_state(message, code, details=None):
    stage = "model_response" if code in MODEL_RESPONSE_CODES else "model_request"
    return error_state(message, code, stage, details)


def tool_error_state(observation, *, attempts=None):
    tool = observation["tool"]
    details = {**observation.get("details", {}), "tool": tool}
    if isinstance(files := (observation.get("arguments") or {}).get("files"), list):
        details["files"] = files
    code = observation.get("code", "TOOL_FAILURE")
    message = safe_message(observation.get("message")) or "工具执行失败。"
    if tool == "analyze_ocean_grid" and (match := MISSING_DATES.search(message)):
        dates = "、".join(dict.fromkeys(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", match[1])))
        code = "NETCDF_DATE_UNAVAILABLE"
        message = "NetCDF 文件中找不到请求的日期。"
        if dates:
            message += f"可用日期为 {dates}。"
    if attempts is not None:
        details["attempts"] = attempts
    return error_state(message, code, "tool", details)


def task_error(state):
    if state["status"] not in TERMINAL_FAILURES:
        return None
    if state["status"] == "interrupted":
        return error_state(state.get("error") or "服务重启时任务中断。", "SERVICE_INTERRUPTED", "runtime")
    # Historic runs stopped with this specific summary. The terminal observation has the cause.
    if state.get("error") == "同一工具请求连续两次失败。" and state.get("steps"):
        observation = state["steps"][-1].get("observation") or {}
        if observation.get("status") == "failed":
            return tool_error_state(observation, attempts=2)
    code = state.get("error_code") or "TASK_FAILED"
    details = state.get("error_details") or {}
    stage = details.get("stage")
    if not stage and state.get("error_code"):
        if code in MODEL_RESPONSE_CODES:
            stage = "model_response"
        elif details.get("model") or details.get("http_status") or code.startswith(("AUTH_", "READ_", "NETWORK_", "UPSTREAM_")):
            stage = "model_request"
    return error_state(state.get("error") or "任务未能完成。", code, stage or "task", details)


def diagnostic(error, task_id, model, *, artifacts=()):
    details = error["error_details"]
    code = error["error_code"]
    suggestion = SUGGESTIONS.get(code)
    if not suggestion:
        if code.startswith("UPSTREAM_"):
            suggestion = "请稍后重试，或切换模型。"
        elif details["stage"] == "tool":
            suggestion = SUGGESTIONS["TOOL_FAILURE"]
        else:
            suggestion = "你可以补充要求，或缩小本轮范围后再试。"
    return {"message": error["error"], "code": code, "stage": details["stage"],
            "suggestion": suggestion, "task_id": task_id, "model": model,
            "details": safe_details(details),
            "artifacts": [{"name": safe_message(file["name"]), "artifact_id": file["artifact_id"]}
                          for file in artifacts]}
