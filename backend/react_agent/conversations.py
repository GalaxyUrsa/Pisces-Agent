"""Local conversation history and validated file storage."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from .agent import resume, upload_size
from .data_formats import validate_upload_sizes
from .diagnostics import diagnostic, task_error
from .history import ConversationHistory, reusable_runs
from .local_inputs import file_info, path_references


def conversation_title(state):
    goal = state["goal"]
    for reference in path_references(goal):
        goal = goal.replace(reference, "", 1)
    summary = " ".join(goal.split()).strip("「」“”`'\"、，。:： ")
    files = state.get("local_files", {}) or state.get("uploads", {})
    title = " · ".join(part for part in (next(iter(files), ""), summary) if part)
    return title[:55] or "新会话"


class Conversations:
    def __init__(self, directory: Path, *, recover=False):
        self.directory = directory.resolve()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.files = self.directory / "files"
        self.files.mkdir(mode=0o700, exist_ok=True)
        with self.database() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, custom_title TEXT
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id),
                    status TEXT NOT NULL, model TEXT NOT NULL, state TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS tasks_by_conversation ON tasks(conversation_id);
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_task
                    ON tasks(conversation_id) WHERE status IN ('running', 'waiting_input');
            """)
            db.execute("BEGIN IMMEDIATE")
            if "custom_title" not in {column["name"] for column in db.execute("PRAGMA table_info(conversations)")}:
                db.execute("ALTER TABLE conversations ADD COLUMN custom_title TEXT")
            if recover:
                db.execute("UPDATE tasks SET status = 'interrupted' WHERE status = 'running'")

    @contextmanager
    def database(self):
        with closing(sqlite3.connect(self.directory / "conversations.sqlite3", timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def create(self):
        identifier = uuid4().hex
        with self.database() as db:
            db.execute("INSERT INTO conversations (id, title) VALUES (?, ?)", (identifier, "新会话"))
        return identifier

    def rename(self, identifier, title):
        with self.database() as db:
            return db.execute("UPDATE conversations SET custom_title = ? WHERE id = ?", (title, identifier)).rowcount == 1

    def list(self):
        with self.database() as db:
            rows = db.execute("""
                SELECT c.id, COALESCE(c.custom_title, c.title) AS title, c.rowid AS number, last.status, last.state,
                    CASE WHEN c.custom_title IS NULL AND instr(c.title, '/') > 0 THEN first.state END AS original,
                    (SELECT json_extract(previous.state, '$.artifacts') FROM tasks previous
                     WHERE previous.conversation_id = c.id AND previous.status = 'succeeded'
                       AND json_array_length(previous.state, '$.artifacts') > 0
                     ORDER BY previous.rowid DESC LIMIT 1) AS deliveries
                FROM conversations c
                LEFT JOIN tasks last ON last.rowid = (SELECT MAX(rowid) FROM tasks WHERE conversation_id = c.id)
                LEFT JOIN tasks first ON first.rowid = (SELECT MIN(rowid) FROM tasks WHERE conversation_id = c.id)
                ORDER BY COALESCE(last.rowid, 0) DESC, c.rowid DESC
            """).fetchall()
        result = []
        for row in rows:
            state = json.loads(row["state"]) if row["state"] and row["status"] == "waiting_input" else {}
            result.append({
                "id": row["id"], "number": row["number"],
                "title": conversation_title(json.loads(row["original"])) if row["original"] else row["title"],
                "status": row["status"], "question": (state.get("question") or {}).get("text"),
                "deliveries": [file["name"] for file in json.loads(row["deliveries"] or "[]")],
            })
        return result

    def save_bytes(self, data):
        name = hashlib.sha256(data).hexdigest()
        destination = self.files / name
        if not destination.exists():
            with NamedTemporaryFile(dir=self.files, delete=False) as temporary:
                temporary.write(data)
            try:
                os.replace(temporary.name, destination)
            finally:
                Path(temporary.name).unlink(missing_ok=True)
        return {"blob": name, "size": len(data)}

    def bytes(self, entry):
        return (self.files / entry["blob"]).read_bytes()

    def upload_info(self, entry):
        return file_info(self.files / entry["blob"])

    def commit_uploads(self, db, staged):
        linked = []
        try:
            for blob, path in staged.items():
                destination = self.files / blob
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

    def _state(self, state, *, restore=False):
        def file_record(record):
            if restore:
                return {**record, "data": self.bytes(record)}
            data = record.get("data")
            return {**{k: v for k, v in record.items() if k != "data"}, **self.save_bytes(data)}

        def observation(item):
            if not item or "artifacts" not in item.get("result", {}):
                return item
            result = item["result"]
            return {**item, "result": {**result, "artifacts": [file_record(file) for file in result["artifacts"]]}}

        return {
            **state,
            "uploads": {
                name: self.save_bytes(item) if isinstance(item, bytes) else item
                for name, item in state.get("uploads", {}).items()
            },
            "artifacts": [file_record(file) for file in state.get("artifacts", [])],
            "outputs": [observation(item) for item in state.get("outputs", [])],
            "steps": [
                {**step, "observation": observation(step["observation"])} if "observation" in step else step
                for step in state.get("steps", [])
            ],
        }

    def tasks(self, conversation_id):
        with self.database() as db:
            rows = db.execute("SELECT id, status, model, state FROM tasks WHERE conversation_id = ? ORDER BY rowid",
                              (conversation_id,)).fetchall()
        return [
            {"id": row["id"], "model": row["model"], "state": {
                **json.loads(row["state"]), "status": row["status"],
                **({"error": "服务重启，任务已中断。可用同一目标重新运行。"} if row["status"] == "interrupted" else {}),
            }} for row in rows
        ]

    def begin(self, conversation_id, model, state):
        identifier = uuid4().hex
        payload = json.dumps(self._state(state), ensure_ascii=False)
        try:
            with self.database() as db:
                db.execute("INSERT INTO tasks VALUES (?, ?, 'running', ?, ?)", (identifier, conversation_id, model, payload))
                db.execute("UPDATE conversations SET title = ? WHERE id = ? AND title = '新会话'",
                           (conversation_title(state), conversation_id))
        except sqlite3.IntegrityError:
            raise ValueError("该会话仍有任务运行或等待补参。") from None
        return identifier

    def continue_task(self, conversation_id, task_id, question_id, answer, *, uploads=None, staged=None,
                      before_resume=None):
        uploads = uploads or {}
        answer_files = [{"name": name, "blob": file["blob"]} for name, file in sorted(uploads.items())]
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT status, state FROM tasks WHERE id = ? AND conversation_id = ?",
                (task_id, conversation_id),
            ).fetchone()
            if not row:
                raise ValueError("问题已失效，请刷新会话。")
            stored = json.loads(row["state"])
            previous = next((item for item in stored["answers"] if item["question_id"] == question_id), None)
            if previous:
                if previous["answer"] == answer.strip() and previous.get("files", []) == answer_files:
                    return None
                raise ValueError("此问题已补参，请使用当前问题。")
            if row["status"] != "waiting_input":
                raise ValueError("问题已失效，请刷新会话。")
            if before_resume:
                before_resume()
            state = self._state(stored, restore=True)
            current = state.get("uploads", {})
            if any(name in current and current[name] != file or name in state.get("local_files", {})
                   for name, file in uploads.items()):
                raise ValueError("补传文件与原任务的文件重名，请先重命名再上传。")
            combined = {**current, **uploads}
            validate_upload_sizes([(name, upload_size(file)) for name, file in combined.items()])
            state = resume({**state, "uploads": combined}, question_id, answer)
            if answer_files:
                state["answers"][-1]["files"] = answer_files
            payload = json.dumps(self._state(state), ensure_ascii=False)
            db.execute("UPDATE tasks SET state = ?, status = 'running' WHERE id = ?", (payload, task_id))
            if staged:
                self.commit_uploads(db, staged)
        return state

    def abandon_question(self, conversation_id, task_id):
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM tasks WHERE id = ? AND conversation_id = ?",
                             (task_id, conversation_id)).fetchone()
            if not row or row["status"] not in {"waiting_input", "cancelled"}:
                raise ValueError("只能放弃正在等待补参的任务。")
            db.execute("UPDATE tasks SET status = 'cancelled', state = json_set(state, '$.question', NULL) WHERE id = ?",
                       (task_id,))

    def complete(self, task_id, state):
        payload = json.dumps(self._state(state), ensure_ascii=False)
        with self.database() as db:
            db.execute("UPDATE tasks SET state = ?, status = ? WHERE id = ? AND status = 'running'",
                       (payload, state["status"], task_id))

    def checkpoint(self, task_id, state):
        payload = json.dumps(self._state(state), ensure_ascii=False)
        with self.database() as db:
            updated = db.execute("UPDATE tasks SET state = ? WHERE id = ? AND status = 'running'",
                                 (payload, task_id))
            if updated.rowcount != 1:
                raise RuntimeError("任务已停止接受运行记录。")

    def fail(self, task_id, message, *, code=None, details=None):
        error = {"error": message}
        if code:
            error.update(error_code=code, error_details=details or {})
        with self.database() as db:
            db.execute(
                """UPDATE tasks SET status = 'failed', state = json_patch(state, ?)
                   WHERE id = ? AND status = 'running'""", (json.dumps(error, ensure_ascii=False), task_id),
            )

    def context(self, conversation_id, before_task, *, with_lookup=False):
        turns, refs, prior = [], {}, []
        for task in self.tasks(conversation_id):
            task_id, state = task["id"], task["state"]
            if task_id == before_task:
                break
            prior.append(task)
            turn = len(turns) + 1
            for kind, files in (("upload", state["uploads"]), ("local", state.get("local_files", {}))):
                for index, (name, item) in enumerate(files.items()):
                    ref = f"{task_id}:{kind}:{index}"
                    refs[ref] = {"name": name, "kind": kind, "turn": turn, "size": item["size"], "file": item}
            files = deliveries(state)
            for file in files:
                refs[file["artifact_id"]] = {
                    "name": file["name"], "kind": file["kind"], "turn": turn, "size": file["size"], "file": file,
                }
            approved = reusable_runs(state)
            scripts = [
                {"code": (obs.get("arguments") or step.get("decision", {}).get("arguments", {})).get("code", ""), "stdout": obs.get("result", {}).get("stdout", "")[:2000]}
                for step in state["steps"]
                if (obs := step.get("observation", {})).get("tool") == "run_python" and obs.get("run_id") in approved
            ]
            analysis = [
                {"parameters": obs.get("arguments") or step.get("decision", {}).get("arguments", {}), "summary": obs.get("result", {}).get("stdout", "")[:2000]}
                for step in state["steps"]
                if (obs := step.get("observation", {})).get("tool") == "analyze_ocean_grid"
                and obs.get("run_id") in approved and obs.get("arguments", {}).get("mode") != "inspect"
            ]
            failure = task_error(state)
            turns.append({
                "turn": turn, "task_id": task_id, "goal": state["goal"], "answers": state["answers"],
                "answer": state.get("answer", ""), "status": state["status"], "python": scripts[-2:], "analysis": analysis[-2:],
                **({"failure": diagnostic(failure, task_id, task["model"], artifacts=files)} if failure else {}),
            })
        if with_lookup:
            return turns[-6:], refs, ConversationHistory(prior, refs)
        return turns[-6:], refs


def step_files(state):
    return [
        file for step in state.get("steps", [])
        for file in step.get("observation", {}).get("result", {}).get("artifacts", [])
    ]


def deliveries(state):
    approved = reusable_runs(state)
    return state.get("artifacts", []) if state["status"] == "succeeded" else [
        file for step in state.get("steps", []) if (obs := step.get("observation") or {}).get("run_id") in approved
        for file in obs["result"].get("artifacts", [])
    ]
