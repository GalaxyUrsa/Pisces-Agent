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
from backend.api.knowledge import knowledge_tool, router as knowledge_router
from backend.api.uploads import BoundedUploadRoute, stage_uploads
from backend.react_agent.agent import build_agent, new_task
from backend.react_agent.capabilities import dashscope_api_key, deepseek_api_key
from backend.react_agent.conversations import Conversations, conversation_title, deliveries
from backend.react_agent.data_formats import UploadTooLarge
from backend.react_agent.diagnostics import TERMINAL_FAILURES, diagnostic, error_state, safe_details, safe_message, task_error
from backend.react_agent.models import DeepSeek, Qwen

STATE = Path(os.environ.get("PISCES_REACT_STATE", WORKBENCH_DATA_DIR))
NOTES = {"demo": "海面平静，风速降低。", "short": "ABC"}
DEEPSEEK_MODEL = "DeepSeek V4.1 Flash"
QWEN_MODELS = {
    "Qwen 3.5 27B": "qwen3.5-27b",
    "Qwen 3.5 35B-A3B": "qwen3.5-35b-a3b",
    "Qwen 3.8 27B": "qwen3.8-27b",
}


@asynccontextmanager
async def lifespan(app):
    app.state.store = Conversations(STATE, recover=True)
    with app.state.store.database() as db:
        db.execute("CREATE TABLE IF NOT EXISTS idempotency (conversation_id TEXT NOT NULL, key TEXT NOT NULL, fingerprint TEXT NOT NULL, task_id TEXT NOT NULL, PRIMARY KEY (conversation_id, key))")
    app.state.executor = ThreadPoolExecutor(max_workers=4)
    yield
    app.state.executor.shutdown(wait=True)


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
        client = Qwen(QWEN_MODELS[model]) if model in QWEN_MODELS else DeepSeek()
        if state.get("kind") == "report":
            result = reports.generate(store(), conversation_id, task_id, state, client)
            store().complete(task_id, result)
            return
        turns, refs = store().context(conversation_id, task_id)
        result = build_agent(
            client, NOTES,
            conversation_history=turns, history_refs=refs, read_blob=store().bytes,
            read_upload=store().upload_info,
            search_knowledge=knowledge_tool, ocean_skill=True,
            checkpoint=lambda snapshot: store().checkpoint(task_id, snapshot),
        )({**state, "task_id": task_id})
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
            fingerprint = hashlib.sha256(json.dumps({"goal": goal, "model": model, "formats": selected,
                "files": sorted((name, file["blob"]) for name, file in uploads.items())},
                ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            state = new_task(goal, uploads=uploads, required_artifacts={item: 1 for item in selected} or None)
            if not uploads and reports.report_intent(goal):
                state["kind"] = "report"
            return enqueue(conversation_id, state, model, fingerprint, idempotency_key, staged=staged)
    except UploadTooLarge as error:
        raise HTTPException(413, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(507, "服务器无法保存上传文件，请检查可用磁盘空间。") from error


app.include_router(task_router)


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
                            and previous.get("report_template") == state["report_template"]):
                        db.execute("INSERT INTO idempotency VALUES (?, ?, ?, ?)",
                                   (conversation_id, idempotency_key, fingerprint, last["id"]))
                        return {"id": last["id"]}
                if not state.get("report_evidence_task") and not db.execute(
                    """SELECT 1 FROM tasks WHERE conversation_id=? AND status='succeeded'
                       AND COALESCE(json_extract(state,'$.kind'),'') != 'report' LIMIT 1""", (conversation_id,),
                ).fetchone():
                    raise HTTPException(409, "请先完成一轮分析。")
            require_model_key(model)
            payload = json.dumps(store()._state(state), ensure_ascii=False)
            db.execute("INSERT INTO tasks VALUES (?, ?, 'running', ?, ?)", (identifier, conversation_id, model, payload))
            db.execute("UPDATE conversations SET title = ? WHERE id = ? AND title = '新会话'", (conversation_title(state), conversation_id))
            db.execute("INSERT INTO idempotency VALUES (?, ?, ?, ?)", (conversation_id, idempotency_key, fingerprint, identifier))
            if staged:
                linked = []
                try:
                    for blob, path in staged.items():
                        destination = store().files / blob
                        try:
                            os.link(path, destination)
                        except FileExistsError:
                            continue
                        linked.append(destination)
                    db.commit()
                except (OSError, sqlite3.Error):
                    for path in linked:
                        path.unlink(missing_ok=True)
                    raise
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "该会话仍有任务运行或等待补参。") from error
    app.state.executor.submit(run, conversation_id, identifier, state, model)
    return {"id": identifier}


class ReportRequest(BaseModel):
    model: str = DEEPSEEK_MODEL


@app.post("/v1/conversations/{conversation_id}/reports", status_code=202)
def create_report(conversation_id: str, request: ReportRequest,
                  idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=200)):
    conversation(conversation_id)
    if request.model not in {DEEPSEEK_MODEL, *QWEN_MODELS}:
        raise HTTPException(422, "不支持所选模型。")
    state = {**new_task("生成结论报告"), "kind": "report"}
    return enqueue(conversation_id, state, request.model, "report:" + request.model, idempotency_key)


@app.get("/v1/conversations/{conversation_id}/tasks/{task_id}")
def get_task(conversation_id: str, task_id: str):
    return public_task(task(conversation_id, task_id))


class Answer(BaseModel):
    question_id: str
    answer: str


@app.post("/v1/conversations/{conversation_id}/tasks/{task_id}/answers", status_code=202)
def answer_task(conversation_id: str, task_id: str, answer: Answer):
    model = task(conversation_id, task_id)["model"]
    require_model_key(model)
    try:
        state = store().continue_task(conversation_id, task_id, answer.question_id, answer.answer)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    app.state.executor.submit(run, conversation_id, task_id, state, model)
    return {"id": task_id}


@app.get("/v1/conversations/{conversation_id}/tasks/{task_id}/artifacts/{artifact_id}")
def artifact(conversation_id: str, task_id: str, artifact_id: str):
    state = task(conversation_id, task_id)["state"]
    entry = next((item for item in deliveries(state) if item["artifact_id"] == artifact_id), None)
    if entry is None:
        raise HTTPException(404, "产物不存在。")
    try:
        content = store().bytes(entry)
    except OSError as error:
        raise HTTPException(404, "产物文件不可读取。") from error
    from urllib.parse import quote
    return Response(content, media_type=entry["mime"], headers={"Content-Disposition": "inline; filename*=UTF-8''" + quote(entry["name"])})

