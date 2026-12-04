import hashlib
import json
import logging
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import APIRouter, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from backend.api import reports
from backend.paths import WORKBENCH_DATA_DIR
from backend.react_agent.capabilities import ToolError
from backend.rag import documents
from backend.api.knowledge import library, document_status, knowledge_tool, router as knowledge_router
from backend.api.uploads import BoundedUploadRoute, stage_uploads
from backend.state_maintenance import state_lock
from backend.react_agent.agent import build_agent, new_task
from backend.react_agent.capabilities import dashscope_api_key, deepseek_api_key
from backend.react_agent.conversations import Conversations, conversation_title, deliveries
from backend.react_agent.data_formats import UploadTooLarge, validate_upload_sizes
from backend.react_agent.diagnostics import TERMINAL_FAILURES, diagnostic, error_state, safe_details, safe_message, task_error
from backend.react_agent.history import reusable_runs
from backend.react_agent.models import DeepSeek, Qwen
from backend.react_agent.workflow import standard_bindings

STATE = Path(os.environ.get("PISCES_REACT_STATE", WORKBENCH_DATA_DIR))
REPORT_BUTTON_HINT = "如需生成 HTML 结论报告，请点击「生成结论报告」，选择分析来源和报告模式。"
NOTES = {"demo": "海面平静，风速降低。", "short": "ABC"}
DEEPSEEK_MODEL = "DeepSeek V4.1 Flash"
QWEN_MODELS = {
    "Qwen 3.5 27B": "qwen3.5-27b",
    "Qwen 3.5 35B-A3B": "qwen3.5-35b-a3b",
    "Qwen 3.8 27B": "qwen3.8-27b",
}


@asynccontextmanager
async def lifespan(app):
    with state_lock(STATE):
        app.state.store = Conversations(STATE, recover=True)
        with app.state.store.database() as db:
            db.execute("CREATE TABLE IF NOT EXISTS idempotency (conversation_id TEXT NOT NULL, key TEXT NOT NULL, fingerprint TEXT NOT NULL, task_id TEXT NOT NULL, PRIMARY KEY (conversation_id, key))")
        with ThreadPoolExecutor(max_workers=4) as executor:
            app.state.executor = executor
            yield


app = FastAPI(title="Pisces Agent API", lifespan=lifespan)
app.include_router(knowledge_router)


def store():
    return app.state.store


def conversation(identifier):
    item = next ( (item for item in store().list() if item["id"] == identifier), None)
    if item is None:
        raise HTTPException(404, "会话不存在。")
    return item


def task(conversation_id, task_id):
    conversation(conversation_id)
    item = next((item for item in store().tasks(conversation_id) if item["id"] == task_id), None)
    if item is None:
        raise HTTPException(404, "任务不存在。")
    return item


def public(value):
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items() if key not in {"blob", "path", "device", "inode"}}
    if isinstance(value, list):
        return [public(item) for item in value]
    return value


def public_task(task):
    state = task["state"]
    failure = task_error(state)
    notice = state.get("report_notice")
    visible = {**state, **(failure or {})}
    if failure or notice:
        visible["diagnostic"] = diagnostic(failure or notice, task["id"], task["model"],
                                           artifacts=deliveries(state) if failure else ())
    visible.pop("report_notice", None)
    steps = []
    for step in visible["steps"]:
        observation = step.get("observation") or {}
        if observation.get("status") == "failed":
            observation = {**observation, "message": safe_message(observation.get("message")),
                           "details": safe_details(observation.get("details") or {})}
            step = {**step, "observation": observation}
        steps.append(step)
    return public({**task, "state": {**visible, "steps": steps}})


def require_model_key(model):
    key, variable = (dashscope_api_key, "DASHSCOPE_API_KEY") if model in QWEN_MODELS else (
        deepseek_api_key, "DEEPSEEK_API_KEY",
    )
    if not key():
        raise HTTPException(503, f"服务端尚未设置 {variable}。")


def run(conversation_id, task_id, state, model):
    stage = "report" if state.get("kind") == "report" else "runtime"
    try:
        if state.get("report_prompt"):
            store().complete(task_id, {**state, "status": "succeeded", "answer": REPORT_BUTTON_HINT})
            return
        client = Qwen(QWEN_MODELS[model]) if model in QWEN_MODELS else DeepSeek()
        if state.get("kind") == "report":
            result = reports.generate(store(), conversation_id, task_id, state, client)
            store().complete(task_id, result)
            return
        result = state
        if not state.get("analysis_ready"):
            turns, refs, history = store().context(conversation_id, task_id, with_lookup=True)
            pinned = state.get("knowledge_version")

            def expose(version):
                ref = "knowledge:" + version
                if ref not in refs:
                    with documents.connect(library()) as db:
                        item = db.execute("SELECT name,content FROM revisions WHERE id=?", (version,)).fetchone()
                    if item and Path(item["name"]).suffix.lower() in {".csv", ".json"}:
                        blob = store().save_bytes(item["content"])
                        refs[ref] = {"name":item["name"], "kind":"local","file":store().upload_info(blob),
                                     "turn": max((t["turn"] for t in turns),default=0)+1, "size":blob["size"]}
                return ref if ref in refs else None

            def search_library(question, product=None, document_id=None):
                result = knowledge_tool(question,product,pinned or document_id)
                for source in result["sources"]:
                    if source.get("kind") == "uploaded":
                        source["input_ref_id"] = expose(source["document_version"])
                return result

            def lookup_standard(document, fields, variable, units):
                try:
                    records = documents.standard_records(library(), document, pinned)
                except (OSError, sqlite3.Error, ValueError) as error:
                    raise ToolError("无法读取规范原件。", "KNOWLEDGE_UNAVAILABLE") from error
                return standard_bindings(records, fields, variable, units)

            if pinned:
                expose(pinned)
            for step in state.get("steps", []):
                for source in step.get("observation", {}).get("result", {}).get("sources", []):
                    if source.get("kind") == "uploaded":
                        expose(source["document_version"])
            result = build_agent(
                client, NOTES,
                conversation_history=turns, history_refs=refs, history=history, read_blob=store().bytes,
                read_upload=store().upload_info,
                search_knowledge=search_library, ocean_skill=True,
                route_model=getattr(client, "route", None), route_attempts=getattr(client, "action_attempts", 1),
                interpret_model=client.interpret if hasattr(type(client), "interpret") else None,
                resolve_grid=client.resolve_grid if hasattr(type(client), "resolve_grid") else None,
                search_standard=lookup_standard,
                checkpoint=lambda snapshot: store().checkpoint(task_id, snapshot),
            )({**state, "task_id": task_id})
        if state.get("analysis_ready"):
            result = {**result, "status": "succeeded", "question": None}
        if result["status"] == "succeeded" and (
                result.get("report_prompt") or result.get("workflow_report") or state.get("analysis_ready")
                or (not state.get("workflow_version") and state.get("uploads") and reports.report_intent(state["goal"]))):
            result["answer"] = "\n\n".join(filter(None, (result.get("answer"), REPORT_BUTTON_HINT)))
        store().complete(task_id, result)
    except ToolError as error:
        failure = error_state(str(error), error.code, stage, error.details)
        store().fail(task_id, failure["error"], code=error.code, details=failure["error_details"])
    except Exception as error:
        logging.getLogger("uvicorn.error.pisces").error(
            "任务内部错误 task_id=%s stage=%s type=%s", task_id, stage, type(error).__name__,
        )
        message = "生成报告时遇到内部异常。" if stage == "report" else "执行任务时遇到内部异常。"
        store().fail(task_id, message, code="INTERNAL_ERROR", details={"stage": stage})


@app.get("/v1/conversations")
def list_conversations():
    return store().list()


@app.post("/v1/conversations", status_code=201)
def create_conversation():
    return {"id": store().create()}


@app.get("/v1/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    return {**conversation(conversation_id), "tasks": [public_task(item) for item in store().tasks(conversation_id)]}


class ConversationTitle(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120, pattern=r"^[^\r\n]+$")


@app.patch("/v1/conversations/{conversation_id}")
def rename_conversation(conversation_id: str, request: ConversationTitle):
    if not store().rename(conversation_id, request.title):
        raise HTTPException(404, "会话不存在。")
    return {"id": conversation_id, "title": request.title}


@app.delete("/v1/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str):
    with store().database() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)).fetchone():
            raise HTTPException(404, "会话不存在。")
        if db.execute(
            "SELECT 1 FROM tasks WHERE conversation_id = ? AND status = 'running'", (conversation_id,),
        ).fetchone():
            raise HTTPException(409, "该会话仍有任务运行，请等待任务结束。")
        db.execute("DELETE FROM idempotency WHERE conversation_id = ?", (conversation_id,))
        db.execute("DELETE FROM tasks WHERE conversation_id = ?", (conversation_id,))
        db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
    return Response(status_code=204)


task_router = APIRouter(route_class=BoundedUploadRoute)


@task_router.post("/v1/conversations/{conversation_id}/tasks", status_code=202)
def submit_task(conversation_id: str, goal: str = Form(), model: str = Form(DEEPSEEK_MODEL),
                formats: str = Form("[]"), files: list[UploadFile] = File(default=[]),
                document_id: str | None = Form(None),
                supersedes_task_id: str | None = Form(default=None, max_length=64),
                idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200)):
    conversation(conversation_id)
    model = next((label for label, identifier in QWEN_MODELS.items() if identifier == model), model)
    if model != DEEPSEEK_MODEL and model not in QWEN_MODELS:
        raise HTTPException(422, "不支持所选模型。")
    try:
        selected = json.loads(formats)
        if not isinstance(selected, list) or any(item not in ("png", "csv", "json") for item in selected):
            raise ValueError("输出格式无效。")
        staging = TemporaryDirectory(prefix="uploads-", dir=store().directory) if files else nullcontext()
        with staging as directory:
            uploads, staged = stage_uploads(files, Path(directory)) if files else ({}, {})
            pinned_doc = document_status(document_id) if document_id else None
            fingerprint = hashlib.sha256(json.dumps({**({"document_id":document_id} if document_id else {}),"goal": goal, "model": model, "formats": selected,
                **({"supersedes_task_id": supersedes_task_id} if supersedes_task_id else {}),
                "files": sorted((name, file["blob"]) for name, file in uploads.items())},
                ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            state = new_task(goal, uploads=uploads, required_artifacts={item: 1 for item in selected} or None)
            if pinned_doc:
                state.update(knowledge_version=pinned_doc["version"], knowledge_name=pinned_doc["name"])
            state["workflow_version"] = 1
            if supersedes_task_id:
                original = task(conversation_id, supersedes_task_id)["state"]
                replaced = set(state["uploads"]) | set(state["local_files"])
                for key in ("uploads", "local_files"):
                    state[key] = {**{name: item for name, item in original.get(key, {}).items()
                                     if name not in replaced}, **state[key]}
                validate_upload_sizes([(name, file["size"]) for name, file in state["uploads"].items()])
                state["supersedes_task_id"] = supersedes_task_id
            return enqueue(conversation_id, state, model, fingerprint, idempotency_key, staged=staged)
    except UploadTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(507, "服务器无法保存上传文件，请检查可用磁盘空间。") from error


def enqueue(conversation_id, state, model, fingerprint, idempotency_key, *, staged=None):
    if state.get("kind") == "report":
        state["report_template"] = hashlib.sha256(
            reports.REPORT_VERSION + b"\0" + reports.REPORT_TEMPLATE.read_bytes()
            + b"\0" + reports.REPORT_INSTRUCTIONS.read_bytes()
        ).hexdigest()
    try:
        identifier = uuid4().hex
        with store().database() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT fingerprint, task_id FROM idempotency WHERE conversation_id = ? AND key = ?", (conversation_id, idempotency_key)).fetchone()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise HTTPException(409, "幂等键已用于不同的请求。")
                return {"id": existing["task_id"]}
            selected_ids = state.get("report_source_tasks", [])
            if state.get("supersedes_task_id"):
                selected_ids = [state["supersedes_task_id"]]
            for selected_id in selected_ids:
                if not db.execute("""SELECT 1 FROM tasks WHERE id = ? AND conversation_id = ? AND status = 'succeeded'
                                     AND COALESCE(json_extract(state,'$.kind'),'') != 'report'""",
                                  (selected_id, conversation_id)).fetchone():
                    raise HTTPException(422, "请选择本会话中已完成的分析任务。")
            if state.get("kind") == "report":
                title = db.execute("SELECT custom_title FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
                state["report_topic"] = title["custom_title"] if title else None
                if reports.requests_saved_table(state["goal"]):
                    source = db.execute("""SELECT id,status,state FROM tasks WHERE conversation_id=?
                        AND COALESCE(json_extract(state,'$.kind'),'') != 'report' ORDER BY rowid DESC LIMIT 1""",
                        (conversation_id,)).fetchone()
                    if source and source["status"] in TERMINAL_FAILURES:
                        candidate = {**json.loads(source["state"]), "status": source["status"]}
                        if any(file["kind"] in {"csv", "json"} for file in deliveries(candidate)):
                            state["report_evidence_task"] = source["id"]
                last = db.execute("""SELECT id,status,state,model FROM tasks
                    WHERE conversation_id=? ORDER BY rowid DESC LIMIT 1""", (conversation_id,)).fetchone()
                if last and last["status"] in {"succeeded", "running", "waiting_input"} and last["model"] == model:
                    previous = json.loads(last["state"])
                    if (previous.get("kind") == "report" and previous["goal"] == state["goal"]
                            and previous.get("report_topic") == state["report_topic"]
                            and previous.get("report_evidence_task") == state.get("report_evidence_task")
                            and previous.get("report_template") == state["report_template"]
                            and previous.get("report_mode") == state.get("report_mode")
                            and previous.get("report_source_tasks", []) == state.get("report_source_tasks", [])):
                        db.execute("INSERT INTO idempotency VALUES (?, ?, ?, ?)",
                                   (conversation_id, idempotency_key, fingerprint, last["id"]))
                        return {"id": last["id"]}
                if not state.get("report_evidence_task") and not db.execute(
                    """SELECT 1 FROM tasks WHERE conversation_id=? AND status='succeeded'
                       AND COALESCE(json_extract(state,'$.kind'),'') != 'report' LIMIT 1""", (conversation_id,),
                ).fetchone():
                    raise HTTPException(409, "请先完成一轮分析。")
            if not state.get("report_prompt"):
                require_model_key(model)
            payload = json.dumps(store()._state(state), ensure_ascii=False)
            db.execute("INSERT INTO tasks VALUES (?, ?, 'running', ?, ?)", (identifier, conversation_id, model, payload))
            db.execute("UPDATE conversations SET title = ? WHERE id = ? AND title = '新会话'", (conversation_title(state), conversation_id))
            db.execute("INSERT INTO idempotency VALUES (?, ?, ?, ?)", (conversation_id, idempotency_key, fingerprint, identifier))
            if staged:
                store().commit_uploads(db, staged)
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "该会话仍有任务运行或等待补参。") from error
    app.state.executor.submit(run, conversation_id, identifier, state, model)
    return {"id": identifier}


class ReportRequest(BaseModel):
    model: str = DEEPSEEK_MODEL
    source_task_ids: list[str] = Field(default_factory=list, max_length=12)
    report_mode: reports.ReportMode | None = None


@app.post("/v1/conversations/{conversation_id}/reports", status_code=202)
def create_report(conversation_id: str, request: ReportRequest,
                  idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200)):
    conversation(conversation_id)
    if request.model not in {DEEPSEEK_MODEL, *QWEN_MODELS}:
        raise HTTPException(422, "不支持所选模型。")
    state = {**new_task("生成结论报告"), "kind": "report"}
    sources = sorted(set(request.source_task_ids))
    fingerprint = "report:" + request.model
    if sources:
        state["report_source_tasks"] = sources
        fingerprint += json.dumps(sources)
    if request.report_mode:
        state["report_mode"] = request.report_mode
        fingerprint += ":mode:" + request.report_mode
    return enqueue(conversation_id, state, request.model, fingerprint, idempotency_key)


@app.get("/v1/conversations/{conversation_id}/tasks/{task_id}")
def get_task(conversation_id: str, task_id: str):
    return public_task(task(conversation_id, task_id))


class Answer(BaseModel):
    question_id: str
    answer: str


def resume_response(conversation_id, task_id, question_id, answer, *, uploads=None, staged=None):
    previous = task(conversation_id, task_id)
    model = previous["model"]
    if uploads and (previous["state"].get("kind") == "report" or previous["state"].get("analysis_ready")):
        raise HTTPException(422, "报告补参请选择当前会话的已有分析。")
    try:
        state = store().continue_task(conversation_id, task_id, question_id, answer, uploads=uploads, staged=staged,
                                      before_resume=lambda: require_model_key(model))
    except UploadTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    if state is not None:
        app.state.executor.submit(run, conversation_id, task_id, state, model)
    return {"id": task_id}


@app.post("/v1/conversations/{conversation_id}/tasks/{task_id}/retry", status_code=202)
def retry_task(conversation_id: str, task_id: str):
    previous = task(conversation_id, task_id)
    stored = previous["state"]
    if stored["status"] not in TERMINAL_FAILURES or stored.get("kind") == "report":
        raise HTTPException(409, "请选择已中断或失败的分析。")
    approved = reusable_runs(stored)
    keep = [step for step in stored["steps"] if (step.get("observation") or {}).get("run_id") in approved]
    state = {**stored, "retry_of": task_id, "inherited_answers": len(stored["answers"]), "status": "running", "steps": keep, "model_calls": 0, "tool_calls": 0,
             "decision": None, "observation": None, "question": None, "answer": "", "outputs": [], "artifacts": [],
             "sources": [], "error": None, "action_error": None, "route_error": ""}
    for key in ("task_id", "error_code", "error_details", "table_evidence", "comparison_checks"):
        state.pop(key, None)
    if state.get("plan"):
        state["plan"] = {**state["plan"], "steps": [
            step if step["status"] == "succeeded" else {"spec": step["spec"], "status": "pending"}
            for step in state["plan"]["steps"]]}
    state["retry_reason"] = safe_message((task_error(stored) or {}).get("error"))
    state = store()._state(state, restore=True)
    return enqueue(conversation_id, state, previous["model"], "retry/" + task_id, "retry/" + task_id)


@app.post("/v1/conversations/{conversation_id}/tasks/{task_id}/answers", status_code=202)
def answer_task(conversation_id: str, task_id: str, answer: Answer):
    return resume_response(conversation_id, task_id, answer.question_id, answer.answer)


@task_router.post("/v1/conversations/{conversation_id}/tasks/{task_id}/answers/uploads", status_code=202)
def answer_with_uploads(conversation_id: str, task_id: str, question_id: str = Form(), answer: str = Form(),
                        files: list[UploadFile] = File()):
    task(conversation_id, task_id)
    try:
        with TemporaryDirectory(prefix="uploads-", dir=store().directory) as directory:
            uploads, staged = stage_uploads(files, Path(directory))
            return resume_response(conversation_id, task_id, question_id, answer, uploads=uploads, staged=staged)
    except UploadTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(507, "服务器无法保存上传文件，请检查可用磁盘空间。") from error


@app.post("/v1/conversations/{conversation_id}/tasks/{task_id}/abandon", status_code=204)
def abandon_task(conversation_id: str, task_id: str):
    task(conversation_id, task_id)
    try:
        store().abandon_question(conversation_id, task_id)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    return Response(status_code=204)


app.include_router(task_router)


@app.get("/v1/conversations/{conversation_id}/tasks/{task_id}/artifacts/{artifact_id}")
def artifact(conversation_id: str, task_id: str, artifact_id: str):
    state = task(conversation_id, task_id)["state"]
    entry = next((item for item in deliveries(state) if item["artifact_id"] == artifact_id), None)
    if entry is None and any(step["status"] == "succeeded" and artifact_id in step.get("artifact_ids", [])
                             for step in state.get("plan", {}).get("steps", [])):
        entry = next((item for step in state["steps"]
                      for item in step.get("observation", {}).get("result", {}).get("artifacts", [])
                      if item["artifact_id"] == artifact_id), None)
    if entry is None:
        raise HTTPException(404, "产物不存在。")
    try:
        content = store().bytes(entry)
    except OSError as error:
        raise HTTPException(404, "产物文件不可读取。") from error
    from urllib.parse import quote
    return Response(content, media_type=entry["mime"], headers={"Content-Disposition": "inline; filename*=UTF-8''" + quote(entry["name"])})

