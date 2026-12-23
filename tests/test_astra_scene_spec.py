"""CP1-M2 boundary tests; offline tests never call a real model."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from ar2s.astra63.astra_client import request_json
from ar2s.astra63.scene_contract import validate_understanding
from ar2s.astra63.scene_spec import build_spec, load_bundle, run, sha256, write_json


REFERENCE = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl/cp1_m1_observations"


def prediction():
    # Deliberately synthetic: these objects are not claims about the real sample.
    return {
        "schema_version": "ar2s.astra63.scene_understanding.v1",
        "task_interpretation": "Synthetic test object on support",
        "action_evidence": [{"observation_id": "ext1_000283", "description": "later action"}],
        "target": {"pair_id": "pair_000", "suitability": "suitable", "reason": "first pair",
                   "motion_and_timing_uncertainty": "exposure alignment unverified"},
        "objects": [{"id": "test_object", "label": "test object", "category": "test",
                     "roles": ["manipulated_target"], "scope": "reconstruct", "scope_reason": "task",
                     "identity_evidence": [{"observation_id": "ext1_000283", "description": "identity"}],
                     "initial_state_evidence": [{"observation_id": "ext2_000000", "description": "initial"}],
                     "shape_reference_observation_ids": ["ext2_000283"], "initial_state_description": "on support",
                     "occlusion_and_unknowns": ["base not visible"], "modeling_suggestion": "measure first",
                     "measurement_needs": ["height"]},
                    {"id": "support", "label": "test support", "category": "surface",
                     "roles": ["support_surface"], "scope": "support_geometry", "scope_reason": "support",
                     "identity_evidence": [{"observation_id": "ext1_000000", "description": "surface"}],
                     "initial_state_evidence": [{"observation_id": "ext1_000000", "description": "surface"}],
                     "shape_reference_observation_ids": [], "initial_state_description": "stationary",
                     "occlusion_and_unknowns": [], "modeling_suggestion": "plane", "measurement_needs": ["plane"]}],
        "initial_relations": [{"subject_id": "test_object", "relation": "supported_by", "object_id": "support",
                               "evidence": [{"observation_id": "ext1_000000", "description": "contact"}],
                               "certainty": "inferred", "uncertainty": "not measured"}],
        "additional_observations": [], "unresolved_questions": ["visual review pending"],
    }


class SceneSpecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = load_bundle(REFERENCE)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def copy_reference(self):
        dest = self.root / "observations"
        shutil.copytree(REFERENCE / "previews", dest / "previews")
        manifest = json.loads((REFERENCE / "manifest.json").read_text())
        manifest["source"]["sample_root_relative_to_reference"] = str((REFERENCE / "../prepared_episode").resolve())
        for item in manifest["source"]["files"]:
            item["path"] = str((REFERENCE / item["path"]).resolve())
        for camera in manifest["cameras"].values():
            camera["source_video"] = str((REFERENCE / camera["source_video"]).resolve())
        write_json(dest / "manifest.json", manifest)
        return dest, manifest

    def test_initial_time_calibration_and_shape_evidence_remain_separate(self):
        value = validate_understanding(prediction(), self.bundle)
        spec = build_spec(value, self.bundle, "test-model")
        self.assertEqual(spec["target"]["t_init_estimated_capture_ms"], 1701398967154)
        self.assertEqual([x["offset_from_t_init_ms"] for x in spec["target"]["initial_frames"]], [0, 5])
        self.assertEqual(spec["cameras"], self.bundle["cameras"])
        self.assertEqual(spec["objects"][0]["shape_reference_observation_ids"], ["ext2_000283"])
        self.assertEqual(spec["validation"]["independent_semantic_review"], "pending")
        self.assertEqual(spec["validation"]["checkpoint1"], "not_reached")

    def test_later_frame_cannot_support_initial_state_or_relation(self):
        for field in ["object", "relation"]:
            with self.subTest(field=field):
                value = prediction()
                evidence = (value["objects"][0]["initial_state_evidence"] if field == "object"
                            else value["initial_relations"][0]["evidence"])
                evidence[0]["observation_id"] = "ext1_000283"
                with self.assertRaisesRegex(ValueError, "target pair"):
                    validate_understanding(value, self.bundle)

    def test_unknown_duplicate_and_cyclic_references_rejected(self):
        changes = [
            lambda v: v["objects"].append(deepcopy(v["objects"][0])),
            lambda v: v["objects"][0]["identity_evidence"][0].update(observation_id="missing"),
            lambda v: v["objects"][0].update(shape_reference_observation_ids=["missing"]),
            lambda v: v["initial_relations"][0].update(object_id="missing"),
            lambda v: v["target"].update(pair_id="missing"),
            lambda v: v["objects"][0].update(roles=["robot"]),
            lambda v: v["objects"][0].update(guessed_height_m=0.1),
            lambda v: v["initial_relations"].append({**v["initial_relations"][0],
                                                    "subject_id": "support", "object_id": "test_object"}),
        ]
        for i, change in enumerate(changes):
            with self.subTest(case=i):
                value = prediction()
                change(value)
                with self.assertRaises(ValueError):
                    validate_understanding(value, self.bundle)

    def test_corrupt_missing_and_escaping_image_paths_rejected_before_call(self):
        root, manifest = self.copy_reference()
        first = root / manifest["images"][0]["path"]
        with patch("ar2s.astra63.scene_spec.request_json") as call:
            first.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
                run(root, self.root / "run")
            first.unlink()
            with self.assertRaisesRegex(ValueError, "missing input"):
                run(root, self.root / "run")
            manifest["images"][0]["path"] = "../escape.jpg"
            write_json(root / "manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "Invalid or missing"):
                run(root, self.root / "run")
            call.assert_not_called()
        self.assertFalse((self.root / "run").exists())

    def test_pair_offsets_and_preview_calibration_checked(self):
        root, manifest = self.copy_reference()
        for mutation in ["timing", "calibration", "source"]:
            changed = deepcopy(manifest)
            if mutation == "timing":
                changed["selected_pairs"][0]["ext2_minus_ext1_estimated_capture_ms"] = 0
            elif mutation == "calibration":
                changed["images"][0]["K_preview"][0][0] += 10
            else:
                changed["source"]["files"][0]["sha256"] = "0" * 64
            write_json(root / "manifest.json", changed)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                load_bundle(root)

    def test_success_is_read_only_no_overwrite_and_logs_actual_images(self):
        root, _ = self.copy_reference()
        before = {str(p): sha256(p) for p in root.rglob("*") if p.is_file()}
        output = self.root / "run"
        with patch("ar2s.astra63.scene_spec.request_json", return_value=prediction()) as call:
            run(root, output)
            sent = call.call_args.kwargs["content"]
            self.assertEqual(sum(p["type"] == "input_image" for p in sent), 16)
            self.assertEqual(call.call_args.kwargs["max_output_tokens"], 128000)
            with self.assertRaisesRegex(ValueError, "already exists"):
                run(root, output)
            with self.assertRaisesRegex(ValueError, "read-only"):
                run(root, root / "bad_output")
            self.assertEqual(call.call_count, 1)
        self.assertEqual(before, {str(p): sha256(p) for p in root.rglob("*") if p.is_file()})
        for item in json.loads((output / "inputs.json").read_text())["images"]:
            self.assertEqual(sha256(output / item["path"]), item["sha256"])
        self.assertTrue(json.loads((output / "run.json").read_text())["success"])
        self.assertEqual(json.loads((output / "run.json").read_text())["budget"]["max_output_tokens"], 128000)

    def test_invalid_prediction_preserved_without_publishing_scene_spec(self):
        bad = prediction()
        bad["initial_relations"][0]["object_id"] = "nonexistent"
        output = self.root / "failed"
        with patch("ar2s.astra63.scene_spec.request_json", return_value=bad):
            with self.assertRaises(ValueError):
                run(REFERENCE, output)
        self.assertEqual(json.loads((output / "scene_understanding.json").read_text()), bad)
        self.assertFalse((output / "scene_spec.json").exists())
        self.assertFalse(json.loads((output / "run.json").read_text())["success"])

    def test_insufficient_model_assessment_is_not_promoted_to_acceptance(self):
        value = prediction()
        value["target"]["suitability"] = "insufficient"
        value["additional_observations"] = [{"object_id": "test_object", "camera_role": "either",
                                             "request": "initial full resolution", "reason": "occluded"}]
        spec = build_spec(validate_understanding(value, self.bundle), self.bundle, "test-model")
        self.assertIn("suitable initial", " ".join(spec["validation"]["blockers_and_dependencies"]))
        self.assertEqual(spec["status"], "candidate_pending_independent_review")


class ResponsesTests(unittest.TestCase):
    def test_oversize_payload_is_rejected_before_proxy_can_strip_images(self):
        with tempfile.TemporaryDirectory() as tmp, patch("ar2s.astra63.astra_client.requests.Session") as session:
            with self.assertRaisesRegex(ValueError, "exceeding local budget"):
                request_json(base_url="http://localhost:4142/v1", model="test-model", output=Path(tmp),
                             content=[{"type": "input_text", "text": "x" * 1000}], schema={}, max_request_bytes=500)
            session.assert_not_called()
            report = json.loads((Path(tmp) / "request_transport.json").read_text())
            self.assertFalse(report["under_limit"])

    def test_failures_have_evidence_and_never_fallback_or_retry(self):
        for case in ["http", "model", "incomplete", "json", "refusal", "timeout", "success"]:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                data = {"model": "gpt-6.3-astra", "status": "completed", "usage": {"total_tokens": 9},
                        "output": [{"type": "message", "content": [{"type": "output_text", "text": '{"ok":true}'}]}]}
                if case == "model": data["model"] = "other"
                if case == "incomplete": data["status"] = "incomplete"
                if case == "json": data["output"][0]["content"][0]["text"] = "not JSON"
                if case == "refusal": data["output"][0]["content"] = [{"type": "refusal", "refusal": "no"}]
                session = MagicMock()
                session.__enter__.return_value = session
                session.post.return_value.status_code = 500 if case == "http" else 200
                session.post.return_value.json.return_value = data
                if case == "timeout":
                    import requests
                    session.post.side_effect = requests.Timeout("secret gateway error")
                with patch("ar2s.astra63.astra_client.requests.Session", return_value=session), \
                        patch.dict(os.environ, {"ASTRA_API_KEY": "secret-test-key"}):
                    kwargs = dict(base_url="http://localhost:4142/v1", model="gpt-6.3-astra", output=Path(tmp),
                                  content=[{"type": "input_image", "image_url": "data:image/png;base64,YQ=="}], schema={})
                    if case == "success":
                        self.assertEqual(request_json(**kwargs), {"ok": True})
                    else:
                        with self.assertRaises(Exception):
                            request_json(**kwargs)
                self.assertEqual(session.post.call_count, 1)
                self.assertFalse(session.post.call_args.kwargs["allow_redirects"])
                self.assertFalse(session.trust_env)
                record = json.loads((Path(tmp) / "response.json").read_text())
                self.assertEqual(record["success"], case == "success")
                transport = json.loads((Path(tmp) / "request_transport.json").read_text())
                self.assertEqual(record["request_payload_sha256"], transport["payload_sha256"])
                logs = "".join(p.read_text() for p in Path(tmp).iterdir())
                self.assertNotIn("secret-test-key", logs)
                self.assertNotIn("secret gateway error", logs)
                self.assertNotIn("base64,YQ==", logs)
                self.assertIn("sha256", logs)


if __name__ == "__main__":
    unittest.main()
