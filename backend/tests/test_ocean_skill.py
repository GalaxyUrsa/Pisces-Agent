from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.react_agent.agent import build_agent, new_task, resume
from backend.react_agent.conversations import Conversations
from backend.tests.test_agent import Script


def tool(tool_name, **arguments):
    return {"action": "call_tool", "tool": tool_name, "arguments": arguments}


class OceanSkillTests(unittest.TestCase):
    def test_threshold_skill_delivers_derived_events_and_report_evidence(self):
        import json

        import numpy as np
        import xarray as xr

        from backend.api.reports import prepare_sections, snapshot
        from backend.react_agent.ocean_analysis import load_analysis_skill

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "events.nc"
            dims = ("time", "depth", "latitude", "longitude")
            shape = (4, 1, 2, 2)
            data = xr.Dataset({
                "uo": (dims, np.broadcast_to(np.array([.9, .8, .3, .95])[:, None, None, None], shape), {"units": "m/s"}),
                "vo": (dims, np.zeros(shape), {"units": "m/s"}),
                "ct": (dims, np.full(shape, 25.), {"standard_name": "sea_water_conservative_temperature", "units": "degC"}),
                "sa": (dims, np.full(shape, 35.), {"standard_name": "sea_water_absolute_salinity", "units": "g/kg"}),
            }, coords={"time": np.arange("2023-10-01", "2023-10-05", dtype="datetime64[D]"),
                       "depth": ("depth", [5.], {"units": "m", "positive": "down"}),
                       "latitude": [30., 40.], "longitude": [130., 140.]})
            data.to_netcdf(path, engine="h5netcdf")
            store = Conversations(root / "state")
            conversation = store.create()

            def run(load, expected, **options):
                def finish(context):
                    observation = context["observations"][-1]
                    self.assertEqual(observation["status"], "succeeded", observation)
                    summary = json.loads(observation["result"]["stdout"])
                    self.assertEqual((summary["event_status"], summary["event_count"]), expected)
                    self.assertEqual({file["kind"] for file in observation["result"]["artifacts"]}, {"png", "csv"})
                    return {"action": "finish", "answer": summary["event_status"], "run_ids": [observation["run_id"]],
                            "artifact_ids": [file["artifact_id"] for file in observation["result"]["artifacts"]]}

                model = Script(load, tool("analyze_ocean_grid", mode="inspect", files=[path.name]),
                               tool("analyze_ocean_grid", mode="threshold", files=[path.name], **options), finish)
                state = new_task(f"判定 `{path}` 的海洋超阈值事件")
                task = store.begin(conversation, "替身", state)
                result = build_agent(model, {}, ocean_skill=True)(state)
                self.assertEqual(result["status"], "succeeded", result.get("error"))
                store.complete(task, result)

            new = load_analysis_skill("ocean-threshold-events")
            legacy = load_analysis_skill("ocean-spatiotemporal", "threshold_events")
            self.assertEqual(new["instructions"], legacy["instructions"])
            self.assertIn("海洋热浪", load_analysis_skill("ocean-threshold-events", "event_definitions")["instructions"])
            run(tool("load_analysis_skill", name="ocean-threshold-events"), ("occurred", 1),
                current={"eastward": "uo", "northward": "vo"}, threshold={
                    "operator": ">", "value": .6, "units": "m/s", "min_samples": 2,
                    "area_gate": {"metric": "fraction", "operator": ">=", "value": .5},
                })
            run(tool("load_analysis_skill", name="ocean-spatiotemporal", topic="threshold_events"), ("not_occurred", 0),
                sound_speed={"temperature": "ct", "salinity": "sa"},
                threshold={"operator": ">", "value": 1450, "units": "m/s", "min_samples": 5})

            turns, assets = snapshot(store, conversation, None)
            sections, _ = prepare_sections(turns, assets)
            flow, sound = sections
            event, = [fact for fact in flow["facts"] if fact.title == "范围超限事件"]
            self.assertEqual([part.value for part in event.text if getattr(part, "column", None) == "event_end"],
                             ["2023-10-02T00:00:00"])
            self.assertFalse(flow["gaps"])
            negative, = [fact for fact in sound["facts"] if fact.title == "区域均值超限事件"]
            self.assertTrue(any(isinstance(part, str) and "4 个超限采样，合格事件数为 0" in part for part in negative.text))

            from backend.api.reports import generate
            from backend.tests.test_v1_patch import Editor
            report = generate(store, conversation, "pending-report", {
                **new_task("生成完整报告"), "report_mode": "full", "report_source_tasks": [flow["turn"]["task_id"]],
            }, Editor())
            html = report["artifacts"][0]["data"].decode()
            summary = html.split('id="summary">', 1)[1].split("</section>", 1)[0]
            self.assertIn("发生范围超限事件", summary)
            self.assertIn("2023-10-02", summary)
            self.assertIn("采样", summary)

    def test_skill_and_file_inspection_survive_clarification_and_feed_followup(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "salinity.nc"
            path.touch()
            a = {"west": 120, "east": 125, "south": 20, "north": 25}
            b = {"west": 126, "east": 131, "south": 20, "north": 25}
            inspect_result = {"stdout": '{"variables":{"so":null,"thetao":null}}', "artifacts": []}
            analysis_result = {"stdout": '{"actual_depth":0.5,"units":null}', "artifacts": [
                {"name": "comparison.png", "kind": "png", "size": 3, "data": b"png"},
                {"name": "comparison.csv", "kind": "csv", "size": 3, "data": b"csv"},
            ]}

            def ask_once(context):
                self.assertEqual(context["observations"][0]["result"]["name"], "ocean-spatiotemporal")
                self.assertIn("thetao", context["observations"][-1]["result"]["stdout"])
                return {"action": "ask_user", "question": "请补充 B 区的经纬度范围。"}

            def compare(context):
                self.assertEqual(len(context["observations"]), 2)
                self.assertEqual(context["answers"][-1]["answer"], "126–131°E，20–25°N")
                return tool("analyze_ocean_grid", mode="compare", files=[path.name], variable="so", regions=[a, b])

            def finish(context):
                observed = context["observations"][-1]
                return {"action": "finish", "answer": "## 区域差异\n文件未声明单位。",
                        "run_ids": [observed["run_id"]],
                        "artifact_ids": [file["artifact_id"] for file in observed["result"]["artifacts"]]}

            def inspect_first(context):
                self.assertIn("先调用", context["action_error"])
                return tool("analyze_ocean_grid", mode="inspect", files=[path.name])

            model = Script(tool("load_analysis_skill", name="ocean-spatiotemporal"),
                           {"action": "ask_user", "question": "请提供文件和 B 区。"},
                           inspect_first, ask_once, compare, finish)
            store = Conversations(root / "state")
            conversation = store.create()
            initial = new_task(f"用 `{path}` 对比 A 区 120–125°E, 20–25°N 与 B 区的表层盐度")
            identifier = store.begin(conversation, "Qwen 3.5 35B-A3B", initial)
            with patch("backend.react_agent.agent.analyze_ocean_grid",
                       side_effect=[inspect_result, analysis_result]) as analyze:
                run = build_agent(model, {}, ocean_skill=True)
                paused = run(initial)
                self.assertEqual(paused["question"]["text"], "请补充 B 区的经纬度范围。")
                result = run(resume(paused, paused["question"]["id"], "126–131°E，20–25°N"))
                self.assertEqual(result["status"], "succeeded")
                self.assertEqual(analyze.call_args.kwargs["formats"], ["png", "csv"])
            store.complete(identifier, result)
            history, refs = store.context(conversation, "next")
            parameters = history[-1]["analysis"][0]["parameters"]
            ref = next(ref for ref, entry in refs.items() if entry["kind"] == "local")

            def replace_variable(context):
                self.assertEqual(context["conversation_history"][-1]["analysis"][0]["parameters"]["regions"],
                                 parameters["regions"])
                return tool("analyze_ocean_grid", mode="compare", input_ref_ids=[ref],
                            variable="thetao", regions=parameters["regions"])

            followup = Script(tool("load_analysis_skill", name="ocean-spatiotemporal"), replace_variable, finish)
            with patch("backend.react_agent.agent.analyze_ocean_grid", return_value=analysis_result) as analyze:
                run = build_agent(followup, {}, ocean_skill=True, conversation_history=history, history_refs=refs)
                result = run(new_task("按刚才范围把盐度改成位温"))
                self.assertEqual(result["status"], "succeeded")
                self.assertEqual(analyze.call_args.kwargs["variable"], "thetao")
                self.assertIn(ref, analyze.call_args.kwargs["references"])

    def test_real_netcdf_salinity_current_and_sound_followups(self):
        import json

        with TemporaryDirectory() as directory:
            root = Path(__file__).resolve().parents[2]
            files = sorted((root / "data" / "datasets").glob("target_2023100[2-5].nc"))
            self.assertEqual(len(files), 4)
            store = Conversations(Path(directory))
            cid = store.create()
            a = {"west": 120, "east": 122, "south": 18, "north": 20, "name": "A"}
            b = {"west": 125, "east": 127, "south": 18, "north": 20, "name": "B"}
            load = tool("load_analysis_skill", name="ocean-spatiotemporal")

            def finish(context):
                observation = context["observations"][-1]
                self.assertEqual(observation["status"], "succeeded", observation)
                summary = json.loads(observation["result"]["stdout"])
                self.assertEqual(summary["time_count"], 4)
                self.assertEqual([region["name"] for region in summary["regions"]], ["A", "B"])
                self.assertTrue(any(row["A_minus_B"] is not None for row in summary["preview"]))
                return {"action": "finish", "answer": summary["variable"], "run_ids": [observation["run_id"]],
                        "artifact_ids": [file["artifact_id"] for file in observation["result"]["artifacts"]]}

            def start(goal, script):
                state = new_task(goal)
                ident = store.begin(cid, "替身", state)
                history, refs = store.context(cid, ident)
                run = build_agent(script, {}, ocean_skill=True, conversation_history=history, history_refs=refs)
                return ident, run, run(state)

            names = [file.name for file in files]
            goal = "比较两个区域的盐度 " + " ".join(f"`{file}`" for file in files)
            ident, _, salt = start(goal, Script(load, tool("analyze_ocean_grid", mode="inspect", files=names),
                                                tool("analyze_ocean_grid", mode="compare", files=names,
                                                     regions=[a, b], variable="so"), finish))
            self.assertEqual(salt["status"], "succeeded", salt.get("error"))
            store.complete(ident, salt)
            refs = [ref for ref, value in store.context(cid, "next")[1].items() if value["kind"] == "local"]

            def use_previous(context):
                previous = context["conversation_history"][-1]["analysis"][-1]["parameters"]
                return tool("analyze_ocean_grid", mode="compare", input_ref_ids=refs, regions=previous["regions"],
                            current={"eastward": "uo", "northward": "vo", "confirmed_units": "m/s"})

            ident, _, flow = start("范围沿用刚才的，流速单位已确认是 m/s", Script(
                load, tool("load_analysis_skill", name="ocean-spatiotemporal", topic="currents"),
                tool("analyze_ocean_grid", mode="inspect", input_ref_ids=refs), use_previous, finish))
            self.assertEqual(flow["status"], "succeeded", flow.get("error"))
            store.complete(ident, flow)

            def repair_check(context):
                self.assertIn("成功完成 inspect", context["action_error"])
                return tool("analyze_ocean_grid", mode="inspect", input_ref_ids=refs)

            def clarify(context):
                self.assertEqual(context["observations"][-1]["status"], "succeeded")
                return {"action": "ask_user", "question": "请一次确认位温类型和单位、盐度类型和单位、深度单位和正方向。"}

            def run_sound(context):
                historical = context["conversation_history"][-1]["analysis"][-1]["parameters"]
                self.assertIn("实用盐度", context["answers"][-1]["answer"])
                return tool("analyze_ocean_grid", mode="profile", input_ref_ids=historical["input_ref_ids"],
                            regions=historical["regions"], sound_speed={
                                "temperature": "thetao", "salinity": "so", "temperature_type": "potential_at_zero",
                                "temperature_units": "degC", "salinity_type": "practical", "salinity_units": "1",
                                "vertical_units": "m", "depth_positive": "down",
                            })

            ident, run, pending = start("继续比较两区的声速剖面", Script(
                load, tool("load_analysis_skill", name="ocean-spatiotemporal", topic="sound_speed"),
                tool("analyze_ocean_grid", mode="inspect", input_ref_ids=["missing"]),
                {"action": "ask_user", "question": "请提供参数。"}, repair_check, clarify, run_sound, finish))
            self.assertEqual(pending["status"], "waiting_input")
            result = run(resume(pending, pending["question"]["id"],
                                "零海压参考位温，单位摄氏度，实用盐度，无量纲，深度单位米，向下为正。"))
            self.assertEqual(result["status"], "succeeded", result.get("error"))
            self.assertEqual(result["answer"], "声速")
            store.complete(ident, result)
