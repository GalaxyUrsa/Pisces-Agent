import hashlib
import io
import json
import struct
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import xarray as xr
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.react_agent.data_formats import MAX_UPLOAD


def numpy_bytes(arrays, archive=False):
    target = io.BytesIO()
    if archive:
        np.savez_compressed(target, **arrays)
    else:
        np.save(target, arrays)
    return target.getvalue()


class UploadModel:
    def decide(self, context):
        goal = context["goal"]
        previous = context["observations"]
        if goal in {"盐度对比", "沿用盐度文件"}:
            references = {"files": [item["name"] for item in context["input_files"]]} if goal == "盐度对比" else {
                "input_ref_ids": [item["id"] for item in context["historical_files"]
                                  if item["kind"] == "upload" and item["name"].lower().endswith(".nc")]}
            if not previous:
                return {"action": "call_tool", "tool": "load_analysis_skill", "arguments": {"name": "ocean-spatiotemporal"}}
            if len(previous) == 1:
                return {"action": "call_tool", "tool": "analyze_ocean_grid", "arguments": {"mode": "inspect", **references}}
            if len(previous) == 2 and previous[-1]["status"] == "succeeded":
                return {"action": "call_tool", "tool": "analyze_ocean_grid", "arguments": {
                    "mode": "compare", "variable": "so", **references, "regions": [
                        {"west": 120, "east": 121, "south": 18, "north": 20},
                        {"west": 125, "east": 126, "south": 18, "north": 20},
                    ]}}
        if goal == "查看并分析数组":
            if not previous:
                return {"action": "call_tool", "tool": "inspect_numpy", "arguments": {
                    "files": ["series.npy", "arrays.npz"]}}
            if len(previous) == 1 and previous[-1]["status"] == "succeeded":
                if not context["answers"]:
                    return {"action": "ask_user", "question": "请确认 NPZ 中要读取哪个键。"}
                key = context["answers"][-1]["answer"]
                return {"action": "call_tool", "tool": "run_python", "arguments": {"input_data": key, "code": """
import numpy as np
import matplotlib.pyplot as plt
a = np.load(input_files["series.npy"], allow_pickle=False)
with np.load(input_files["arrays.npz"], allow_pickle=False) as z:
    b = z[input_data]
plt.plot(a)
plt.savefig(output_dir / "series.png")
print(float(b.mean()))
""" }}
        if previous:
            last = previous[-1]
            if last["status"] != "succeeded":
                return {"action": "report_blocked", "reason": last.get("message", "文件未能读取。")}
            return {"action": "finish", "answer": "分析完成", "run_ids": [last["run_id"]],
                    "artifact_ids": [file["artifact_id"] for file in last["result"].get("artifacts", [])]}
        return {"action": "finish", "answer": "已收到文件"}


class UploadTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.root = Path(directory)
        self.enterContext(patch("backend.api.main.STATE", self.root))
        self.enterContext(patch("backend.api.main.DeepSeek", UploadModel))
        self.enterContext(patch("backend.api.main.require_model_key"))
        self.client = self.enterContext(TestClient(app))
        cid = self.client.post("/v1/conversations").json()["id"]
        self.tasks = f"/v1/conversations/{cid}/tasks"

    def submit(self, key, goal, *files):
        return self.client.post(self.tasks, data={"goal": goal}, headers={"Idempotency-Key": key},
                                files=[("files", file) for file in files])

    def wait(self, response):
        self.assertEqual(response.status_code, 202, response.text)
        url = self.tasks + "/" + response.json()["id"]
        for _ in range(300):
            state = self.client.get(url).json()["state"]
            if state["status"] != "running":
                return url, state
            time.sleep(.02)
        self.fail("上传任务未结束。")

    def test_uploaded_netcdf_engines_and_historical_reuse(self):
        files = []
        for index, engine in enumerate(("h5netcdf", "scipy")):
            path = self.root / f"{index}.nc"
            dataset = xr.Dataset(
                {"so": (("time", "latitude", "longitude"), np.arange(8.).reshape(1, 2, 4))},
                coords={"time": [np.datetime64(f"2023-10-0{index + 2}")], "latitude": [18., 20.],
                        "longitude": [120., 121., 125., 126.]},
            )
            dataset.to_netcdf(path, engine=engine)
            files.append((path.name, path.read_bytes()))
        response = self.submit("nc", "盐度对比", *files)
        url, state = self.wait(response)
        self.assertEqual(state["status"], "succeeded", state)
        for name, data in files:
            self.assertEqual(state["uploads"][name], {"size": len(data)})
            digest = hashlib.sha256(data).hexdigest()
            self.assertEqual((app.state.store.files / digest).read_bytes(), data)
        self.assertEqual(self.submit("nc", "盐度对比", *files).json(), response.json())
        uploaded_file = next(item for item in state["artifacts"] if item["kind"] == "csv")
        self.assertIn("A_minus_B", self.client.get(f"{url}/artifacts/{uploaded_file['artifact_id']}").text)
        _, repeated = self.wait(self.submit("reuse", "沿用盐度文件"))
        self.assertEqual(repeated["status"], "succeeded", repeated)
        self.assertTrue(repeated["outputs"][0]["arguments"]["input_ref_ids"])
        self.assertFalse(list(self.root.glob("uploads-*")))

    def test_numpy_inspection_selection_and_resume(self):
        response = self.submit("numpy", "查看并分析数组",
                               ("series.npy", numpy_bytes(np.arange(4.))),
                               ("arrays.npz", numpy_bytes({"depth": np.arange(3), "values": np.array([1., 3.])}, True)))
        url, pending = self.wait(response)
        self.assertEqual(pending["status"], "waiting_input", pending)
        output = pending["steps"][0]["observation"]["result"]["stdout"].splitlines()
        self.assertEqual(json.loads(output[0])["shape"], [4])
        self.assertEqual(json.loads(output[1])["keys"], ["depth", "values"])
        reply = self.client.post(url + "/answers", json={"question_id": pending["question"]["id"], "answer": "values"})
        _, completed = self.wait(reply)
        self.assertEqual(completed["status"], "succeeded", completed)
        self.assertEqual(completed["outputs"][0]["result"]["stdout"].strip(), "2.0")
        image = completed["artifacts"][0]
        self.assertTrue(self.client.get(f"{url}/artifacts/{image['artifact_id']}").content.startswith(b"\x89PNG"))

    def test_rejections_and_legacy_uploads(self):
        malformed = self.submit("invalid", "检查", ("broken.nc", b"CDF\x01"))
        self.assertEqual(malformed.status_code, 422, malformed.text)
        pickled = self.submit("objects", "检查", ("object.npy", numpy_bytes(np.array([{}], dtype=object))))
        self.assertEqual(pickled.status_code, 422, pickled.text)
        self.assertIn("pickle", pickled.json()["detail"])

        expanded = bytearray(numpy_bytes({"a": np.arange(3)}, True))
        offset = expanded.index(b"PK\x01\x02")
        struct.pack_into("<I", expanded, offset + 24, MAX_UPLOAD + 1)
        self.assertEqual(self.submit("expanded", "检查", ("large.npz", bytes(expanded))).status_code, 413)
        self.assertEqual(self.submit("too-many", "检查", *[(f"{i}.csv", b"x\n") for i in range(11)]).status_code, 413)
        self.assertEqual(self.submit("too-large", "检查", ("huge.csv", b" " * (10 * 1024**2 + 1))).status_code, 413)
        self.assertEqual(self.submit("wrong", "检查", ("wrong.exe", b"abc")).status_code, 422)
        self.assertFalse(list(self.root.glob("uploads-*")))
        self.assertFalse(list(app.state.store.files.iterdir()))
        _, legacy = self.wait(self.submit("legacy", "保留旧格式", ("old.csv", b"x\n1\n"), ("old.json", b"{}")))
        self.assertEqual(set(legacy["uploads"]), {"old.csv", "old.json"})
