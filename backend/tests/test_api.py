import sqlite3
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.react_agent.agent import new_task
from backend.tests.model_fixtures import EXAMPLES, OfflineModel


class ApiTests(unittest.TestCase):
    def test_conversation_title_can_be_edited_and_survives_first_task(self):
        with TemporaryDirectory() as directory, patch("backend.api.main.STATE", Path(directory)):
            database = Path(directory) / "conversations.sqlite3"
            with sqlite3.connect(database) as db:
                db.execute("CREATE TABLE conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL)")
                db.execute("INSERT INTO conversations VALUES (?, ?)", ("old", "菲律宾海温度对比"))

            with TestClient(app) as client:
                old_url = "/v1/conversations/old"
                self.assertEqual(client.get(old_url).json()["title"], "菲律宾海温度对比")
                title = "菲律宾海 / 表层降温"
                response = client.patch(old_url, json={"title": f" {title} "})
                self.assertEqual(response.json(), {"id": "old", "title": title})
                self.assertEqual(client.get(old_url).json()["title"], title)
                self.assertEqual(client.get("/v1/conversations").json()[0]["title"], title)
                for invalid in ("   ", "a" * 121, "第一行\n第二行"):
                    self.assertEqual(client.patch(old_url, json={"title": invalid}).status_code, 422)
                self.assertEqual(client.patch("/v1/conversations/missing", json={"title": title}).status_code, 404)

                identifier = client.post("/v1/conversations").json()["id"]
                url = f"/v1/conversations/{identifier}"
                client.patch(url, json={"title": "新会话"}).raise_for_status()
                store = app.state.store
                state = new_task("生成自动标题")
                task_id = store.begin(identifier, "测试模型", state)
                store.complete(task_id, {**state, "status": "succeeded"})
                self.assertEqual(client.get(url).json()["title"], "新会话")
            with TestClient(app) as client:
                self.assertEqual(client.get(old_url).json()["title"], title)
                detail = client.get(url).json()
                self.assertEqual(detail["title"], "新会话")
                self.assertEqual(detail["tasks"][0]["id"], task_id)

    def test_delete_conversation_preserves_running_tasks_and_removes_completed_history(self):
        with TemporaryDirectory() as directory, patch("backend.api.main.STATE", Path(directory)), TestClient(app) as client:
            store = app.state.store
            conversation = store.create()
            other = store.create()
            state = new_task("测试删除")
            task = store.begin(conversation, "DeepSeek V4.1 Flash", state)
            with store.database() as db:
                db.execute("INSERT INTO idempotency VALUES (?, ?, ?, ?)", (conversation, "key", "fingerprint", task))
            url = f"/v1/conversations/{conversation}"
            self.assertEqual(client.delete(url).status_code, 409)
            self.assertEqual(client.get(f"{url}/tasks/{task}").status_code, 200)
            store.complete(task, {**state, "status": "succeeded"})
            self.assertEqual(client.delete(url).status_code, 204)
            self.assertEqual(client.delete(url).status_code, 404)
            self.assertEqual(client.get(url).status_code, 404)
            self.assertEqual(client.get(f"{url}/tasks/{task}").status_code, 404)
            self.assertEqual([item["id"] for item in client.get("/v1/conversations").json()], [other])
            with store.database() as db:
                self.assertIsNone(db.execute("SELECT 1 FROM idempotency WHERE task_id = ?", (task,)).fetchone())

    def test_submission_idempotency_and_continuation(self):
        with (
            TemporaryDirectory() as directory,
            patch("backend.api.main.STATE", Path(directory)),
            patch("backend.api.main.DeepSeek", OfflineModel),
            patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test"}),
            TestClient(app) as client,
        ):
            conversation = client.post('/v1/conversations').json()['id']
            url = f'/v1/conversations/{conversation}/tasks'
            data = {'goal': EXAMPLES['clarify']}
            rejected = client.post(url, data={**data, 'model': '离线样例'}, headers={'Idempotency-Key': 'one'})
            self.assertEqual(rejected.status_code, 422)
            with (
                patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}),
                patch("backend.react_agent.capabilities.DEEPSEEK_KEY_FILE", Path(directory) / "missing-key"),
            ):
                self.assertEqual(client.post(url, data=data, headers={'Idempotency-Key': 'one'}).status_code, 503)
            first = client.post(url, data=data, headers={'Idempotency-Key': 'one'})
            self.assertEqual(first.status_code, 202)
            task_id = first.json()['id']
            self.assertEqual(client.post(url, data=data, headers={'Idempotency-Key': 'one'}).json()['id'], task_id)
            self.assertEqual(client.post(url, data={'goal': 'different'}, headers={'Idempotency-Key': 'one'}).status_code, 409)
            task_url = f'{url}/{task_id}'
            for attempt in range(100):
                state = client.get(task_url).json()['state']
                if state['status'] != 'running':
                    break
                time.sleep(0.01)
            self.assertEqual(state['status'], 'waiting_input')
            answer = {'question_id': state['question']['id'], 'answer': 'short'}
            self.assertEqual(client.post(f'{task_url}/answers', json=answer).status_code, 202)
            self.assertEqual(client.post(f'{task_url}/answers', json=answer).json()['id'], task_id)
            self.assertEqual(client.post(f'{task_url}/answers', json={**answer, 'answer': 'other'}).status_code, 409)
            for attempt in range(100):
                state = client.get(task_url).json()['state']
                if state['status'] != 'running':
                    break
                time.sleep(0.01)
            self.assertEqual(state['status'], 'succeeded')
            self.assertEqual(len(client.get(f'/v1/conversations/{conversation}').json()['tasks']), 1)
