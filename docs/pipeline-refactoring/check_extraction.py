"""Offline checks of saved DROID decisions and isolated control flow. No model requests."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
from astra_history_fixture import patience_history, seed_history
from ar2s.astra63 import scene_spec
from ar2s.astra63.dimension_consensus import aggregate_dimensions
from ar2s.astra63.grasp_alignment import proposer, search
from ar2s.astra63.grasp_alignment_review.selection import select
from ar2s.astra63.refinement_contract import compare_scores

SAMPLE = ROOT / "samples/droid_one_rpl"
ALIGN = SAMPLE / "cp2_m9_grasp_alignment"


def read(path):
    return json.loads(path.read_text())


class Extraction(unittest.TestCase):
    def test_scene(self):
        source = SAMPLE / "cp1_m2_scene_spec"
        inputs = read(source / "inputs.json")
        raw = read(source / "scene_understanding.json")
        request = read(source / "request.json")
        self.assertTrue(request["input"][0]["content"][0]["text"].startswith(scene_spec.PROMPT))
        parsed = scene_spec.validate_understanding(raw, inputs)
        spec = scene_spec.build_spec(parsed, inputs, request["model"])
        self.assertEqual(spec, read(source / "scene_spec.json"))
        self.assertEqual(spec["status"], "candidate_pending_independent_review")
        # The image exists, but it belongs to a later pair.
        can = next(obj for obj in raw["objects"] if obj["id"] == "beverage_can")
        can["initial_state_evidence"][0]["observation_id"] = "ext1_000040"
        with self.assertRaisesRegex(ValueError, "target pair"):
            scene_spec.validate_understanding(raw, inputs)

    def test_dimensions(self):
        source = SAMPLE / "cp1_m3_measurements"
        # Use the tracked responses. Per-frame prediction files are ignored.
        frames = [json.loads(read(source / f"pair_{i:03d}/model_call/response.json")["text"])
                  for i in range(8)]
        results = aggregate_dimensions(frames, "pair_000")["objects"]
        height = results["beverage_can"]["height_m"]
        self.assertEqual(height["retained_count"], 4)
        self.assertAlmostEqual(height["value_m"], 0.104)
        self.assertEqual(results["receiving_bowl"]["height_m"]["status"], "unknown")
        can = next(obj for obj in frames[1]["objects"] if obj["object_id"] == "beverage_can")
        dim = next(d for d in can["dimensions"] if d["dimension"] == "height_m")
        dim["value_m"] = height["reference_value_m"] * 1.15
        modified = aggregate_dimensions(frames, "pair_000")["objects"]["beverage_can"]["height_m"]
        self.assertEqual(modified["retained_count"], 3)
        self.assertEqual(modified["candidates"][1]["rejection_reason"], "reference_relative_difference")

    def test_edit(self):
        report = read(SAMPLE / "cp1_m5_refinement/refinement_report.json")
        before, after = report["initial_metrics"], report["selected_metrics"]
        gate = compare_scores(before, after)
        self.assertTrue(gate["accepted"])
        self.assertAlmostEqual(gate["mean_iou_gain"], 0.005617323385282508)
        changed = deepcopy(after)
        key = "ext1/receiving_bowl"
        changed["ext2/receiving_bowl"]["iou"] = before["ext2/receiving_bowl"]["iou"] + 0.04
        changed[key]["iou"] = before[key]["iou"] - 0.019
        self.assertTrue(compare_scores(before, changed)["accepted"])
        changed[key]["iou"] = before[key]["iou"] - 0.021
        gate = compare_scores(before, changed)
        self.assertGreater(gate["mean_iou_gain"], gate["min_mean_gain"])
        self.assertFalse(gate["accepted"])

    def test_proposal(self):
        history = read(ALIGN / "calls/007/memory.json")["candidates"]
        proposal = read(ALIGN / "calls/007/proposal.json")
        later = read(ALIGN / "calls/008/memory.json")["candidates"]
        delta = proposer.validate(proposal, history)
        np.testing.assert_allclose(delta * 1000, [-7, -7, 3])
        self.assertEqual(delta.tolist(), later[-1]["translation_world_m"])
        with self.assertRaisesRegex(ValueError, "Duplicate candidate"):
            proposer.validate(proposal, later)
        with self.assertRaisesRegex(ValueError, "Increment exceeds bound"):
            proposer.validate(dict(proposal, delta_world_mm=[11, 0, 0]), history)
        # The prompt asks for zero on stop. The current validator accepts a nonzero delta.
        np.testing.assert_array_equal(proposer.validate(dict(proposal, decision="stop"), history), delta)

    def test_rejection(self):
        prior = read(ALIGN / "calls/007/memory.json")
        bad = dict(read(ALIGN / "calls/007/proposal.json"), delta_world_mm=[11, 0, 0])
        state = dict(candidates=prior["candidates"], attempts=prior["attempts"], calls=7, stale=0)
        with TemporaryDirectory() as tmp, patch.object(search, "Experiment") as experiment, patch.object(search, "Review"), \
             patch.object(search, "execute") as run, patch.object(search, "propose", side_effect=[bad, StopIteration]) as ask:
            path = Path(tmp) / "search_history.json"
            experiment.return_value = seed_history(path.parent, state['candidates'])
            path.write_text(json.dumps(state))
            with redirect_stdout(StringIO()), self.assertRaises(StopIteration):
                search.run(Path(tmp))
            saved = read(path)
            self.assertEqual((ask.call_count, run.call_count, saved["calls"]), (2, 0, 8))
            self.assertEqual(saved["candidates"], state["candidates"])
            self.assertEqual(saved["attempts"][-1]["reason"], "Increment exceeds bound")

    def test_recovery(self):
        # Simulate interruption after the evaluation file was saved, before updating history.
        memory = read(ALIGN / "calls/007/memory.json")
        proposal = read(ALIGN / "calls/007/proposal.json")
        ev = read(ALIGN / "candidates/c008/evaluation.json")
        memory["attempts"].append(dict(call=7, status="accepted", candidate="c008", proposal=proposal))
        state = dict(candidates=memory["candidates"], calls=8, attempts=memory["attempts"], stale=0,
                     pending=dict(id="c008", delta=ev["translation_world_m"], proposal=proposal))
        with TemporaryDirectory() as tmp, patch.object(search, "Experiment") as experiment, \
             patch.object(search, "execute") as run, patch.object(search, "Review", side_effect=StopIteration):
            folder = Path(tmp) / "candidates/c008"
            folder.mkdir(parents=True)
            (folder / "evaluation.json").write_text(json.dumps(ev))
            override = read(ALIGN / "candidates/c008/override.json")
            search.write_json(folder / "override.json", override)
            experiment.return_value = seed_history(Path(tmp), state['candidates'])
            path = Path(tmp) / "search_history.json"
            path.write_text(json.dumps(state))
            with self.assertRaises(StopIteration):  # Stop after pending recovery.
                search.run(Path(tmp))
            saved = read(path)
            run.assert_not_called()
            self.assertNotIn("pending", saved)
            self.assertEqual([r["id"] for r in saved["candidates"]].count("c008"), 1)
            self.assertEqual(saved["calls"], 8)

    def test_interrupted_patience(self):
        # Interrupt before c004 reaches history. Recovery must preserve the stop decision.
        initial = patience_history(ALIGN)
        proposal = read(ALIGN / "calls/003/proposal.json")
        write = search.write_json

        def replay(interrupt):
            def save(path, value):
                if path.name == "selected_alignment.json":
                    raise StopIteration  # Stop before holdout / rendering.
                if (interrupt and path.name == "search_history.json"
                        and value["candidates"][-1]["id"] == "c004"):
                    raise InterruptedError("evaluation saved")
                write(path, value)

            with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), \
                 patch.object(search, "Experiment") as experiment, patch.object(search, "Review"), \
                 patch.object(search, "write_json", side_effect=save), patch.object(search, "execute") as run, \
                 patch.object(search, "propose", side_effect=[proposal, StopIteration]) as ask:
                path = Path(tmp) / "search_history.json"
                write(path, initial)
                folder = path.parent / "candidates/c004"
                folder.mkdir(parents=True)
                write(folder / "evaluation.json", read(ALIGN / "candidates/c004/evaluation.json"))
                override = read(ALIGN / "candidates/c004/override.json")
                write(folder / "override.json", override)
                experiment.return_value = seed_history(path.parent, initial['candidates'])
                if interrupt:
                    with self.assertRaises(InterruptedError):
                        search.run(path.parent)
                    interrupt = False
                with self.assertRaises(StopIteration):
                    search.run(path.parent)
                run.assert_not_called()
                saved = read(path)
                return saved, ask.call_count

        normal, normal_calls = replay(False)
        resumed, resumed_calls = replay(True)
        self.assertEqual(normal, resumed)
        self.assertEqual((normal["stale"], normal_calls, normal["stop_reason"]),
                         (3, 1, "no_improvement_patience"))
        self.assertEqual(resumed_calls, 1)
        self.assertNotIn("pending", resumed)

    def test_selection(self):
        rows = read(ALIGN / "search_history.json")["candidates"]
        frozen = read(ALIGN / "experiment.json")["source_code"]
        for name in ("proposer.py", "search.py"):
            archived = ALIGN / "selection_v1/source_code" / name
            self.assertEqual(sha256(archived.read_bytes()).hexdigest(), frozen[name])
            self.assertNotEqual(sha256((Path(search.__file__).parent / name).read_bytes()).hexdigest(), frozen[name])
        self.assertEqual(select(rows)["selected_candidate"], "c008")
        self.assertEqual(select([r for r in rows if r["id"] != "c008"])["selected_candidate"], "c007")
        rejected = select([r for r in rows if r["id"] == "c009"])
        self.assertEqual(rejected["status"], "diagnostic_only_no_task_success")
        self.assertIn("stable_lift_and_hold_failed", rejected["candidates"][0]["rejection_reasons"])

    def test_views(self):
        # Isolate the original AR2S tool bodies from LangChain, the model and the simulator.
        def tool(fn=None, **kwargs):
            return fn or (lambda func: func)

        substitutes = {
            "langchain_core.tools": SimpleNamespace(tool=tool),
            "langchain_core.messages": SimpleNamespace(HumanMessage=Mock(), SystemMessage=Mock()),
            "langgraph.prebuilt": SimpleNamespace(create_react_agent=Mock()),
            "ar2s.agents_sysid.skills.probe_grasp": SimpleNamespace(FrameCache=object),
        }
        with patch.dict(sys.modules, substitutes), TemporaryDirectory() as tmp:
            from ar2s.agents_sysid.agents.grasp_loop import view_sufficiency_agent as views
            cache = SimpleNamespace(engage_frame=10, frame_dt=1/60, n_frames=45)
            with patch.object(views, "_render_one_baseline_set", return_value=([], [])) as baseline:
                views.render_baseline_views(cache, "can", Path(tmp))
                self.assertEqual([call.args[-1] for call in baseline.call_args_list], [10, 40, 44])
            render, submit, state = views._make_tools(None, cache, "can", Path(tmp))
            with patch.object(views, "render_view_core", return_value=np.zeros((8, 8, 3), dtype=np.uint8)) as engine:
                self.assertIn("invalid camera pose", render(10, 0, 0, 0.1, 0, 0, 0)[0]["text"])
                self.assertEqual(state["custom_renders"], 0)
                for frame in (10, 20, 30):
                    self.assertEqual(render(frame, 0, 0, 0.5, 0, 0, 0)[1]["type"], "image_url")
                self.assertIn("max 3", render(40, 0, 0, 0.5, 0, 0, 0)[0]["text"])
                self.assertEqual((engine.call_count, len(state["custom_paths"])), (3, 3))
                self.assertFalse(state["submitted"])
                submit("fixture")
                self.assertTrue(state["submitted"])
            # A backend exception also receives the label "recursion_limit".
            scene = SimpleNamespace(bundle=SimpleNamespace(
                pickup_object="can", cameras=SimpleNamespace(camera_ids=(0, 1))))
            with patch.object(views, "render_baseline_views", return_value=([], [])), \
                 patch.object(views, "chat_model_for", return_value=Mock()):
                views.create_react_agent.return_value.invoke.side_effect = RuntimeError("fixture error")
                result = views.collect_diagnostic_views(scene, cache, Path(tmp))
            self.assertEqual(result.terminated_by, "recursion_limit")
            self.assertIn("fixture error", result.final_reasoning)


if __name__ == "__main__":
    unittest.main(verbosity=2)
