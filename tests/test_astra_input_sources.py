"""R3 characterization of Astra source selection. No model, renderer or rollout."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts import astra_sample
from ar2s.astra63 import appearance, colorize_scene, refinement
from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json
from ar2s.astra63.grasp_alignment import experiment, proposer, review, search
from ar2s.astra63.parameter_identification import __main__ as identify
from ar2s.astra63.parameter_identification import artifacts, bundle, observations, working_friction
from ar2s.astra63.replay_inputs import check_reference, reference
from ar2s.astra63.scene_spec import sha256
from ar2s.astra63.static_background import observations as coarse_labels
from ar2s.astra63.static_background.fine_masks import bundle as fine
from astra_history_fixture import seed_scene


SAMPLE = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl"
MASKS = Path("cp1_m4_scene/appearance_m3_masks/region_inputs")
ALIGNMENT = Path("cp2_m1_replay_inputs/time_alignment.json")
COARSE = "cp2_m7_static_background"
FINE = "cp2_m7_static_background_fine_masks"
M8 = "cp2_m8_parameter_identification"
CANDIDATE_FILES = {
    "override": "override.json", "states": "cache/states.npz", "contacts": "cache/contacts.npz",
    "catalogue": "catalogue.json", "score": "score.json",
}


class RecordedInputs(unittest.TestCase):
    """Only read versioned sample metadata. No ignored cache files required."""

    def test_appearance_regions_require_the_same_source_images(self):
        dense = SAMPLE / "cp1_m4_scene/appearance_dense_2mm"
        source = SAMPLE / MASKS
        for name, digest in load_json(dense / "region_source.json")["files"].items():
            self.assertEqual(sha256(source / name), digest)
        regions = load_json(source / "regions.json")
        original = load_json(source / "image_inputs.json")
        images = load_json(dense / "image_inputs.json")
        spec = load_json(SAMPLE / "cp1_m2_scene_spec/scene_spec.json")
        self.assertEqual(appearance.reuse_measurement_regions(regions, original, images, spec),
                         load_json(dense / "color_regions.json"))
        images[0]["frame_index"] += 1
        with self.assertRaisesRegex(ValueError, "Mask source image mismatch: frame_index"):
            appearance.reuse_measurement_regions(regions, original, images, spec)

    def test_motion_uses_capture_times_and_fine_mask_crops(self):
        labels = load_json(SAMPLE / M8 / "real_observations/observations.json")
        self.assertEqual(labels["alignment_sha256"], sha256(SAMPLE / ALIGNMENT))
        self.assertEqual(labels["crop_source_sha256"], sha256(SAMPLE / FINE / "background_package.json"))
        cameras = load_json(SAMPLE / ALIGNMENT)["cameras"]
        motion = load_json(SAMPLE / M8 / "real_motion.json")["observations"]
        self.assertEqual(set(cameras), {"ext1", "ext2"})
        self.assertEqual(set(labels["cameras"]), set(cameras))
        config = load_json(SAMPLE / M8 / "config.json")
        indices = list(range(len(config["observation_times_s"])))
        self.assertEqual(len(indices), 16)
        self.assertCountEqual(config["fit_time_indices"] + config["holdout_time_indices"], indices)
        self.assertEqual(len(config["fit_time_indices"]), 7)
        self.assertCountEqual([(r["camera"], r["time_index"]) for r in motion],
                              [(role, i) for role in cameras for i in indices])
        recorded = {(r["camera"], r["time_index"]): r for r in motion}
        for role, camera in labels["cameras"].items():
            frames = cameras[role]["frames"]
            self.assertEqual([r["time_index"] for r in camera["mapping"]], indices)
            for row in camera["mapping"]:
                i = row["time_index"]
                self.assertEqual(row["requested_time_s"], config["observation_times_s"][i])
                nearest = min(frames, key=lambda f: abs(f["capture_time_s"] - config["observation_times_s"][i]))
                self.assertEqual((row["frame_index"], row["capture_time_s"]),
                                 (nearest["frame_index"], nearest["capture_time_s"]))
                self.assertEqual(row["crop_xywh"], observations.crop_for_frame(SAMPLE / FINE, role, row["frame_index"]))
                self.assertEqual(row["split"], "fit" if i in config["fit_time_indices"] else "holdout")
                self.assertEqual(row, {k: recorded[role, i][k] for k in row})

    def test_friction_handoff_is_separate_from_the_scan_manifest(self):
        root = SAMPLE / M8
        handoff = load_json(root / "working_friction.json")
        manifest = load_json(root / "identification.json")
        assets = {r["path"]: r["sha256"] for r in manifest["assets"]}
        self.assertNotIn("working_friction.json", assets)
        self.assertIn(sha256(root / "working_friction.json") + "  working_friction.json",
                      (root / "SHA256SUMS").read_text().splitlines())
        self.assertEqual({k: v["path"] for k, v in handoff["sources"].items()},
                         {"identification": "identification.json", "report": manifest["report"],
                          "frozen_search_config": "config.json"})
        for source in handoff["sources"].values():
            self.assertEqual(sha256(root / source["path"]), source["sha256"])
        report = load_json(root / manifest["report"])
        selection = report["selection"]
        working, = [r for r in handoff["candidate_inputs"] if r["role"] == "working_candidate"]
        candidate, = [r for r in report["candidates"] if r["id"] == selection["selected_by_fit_only"]]
        self.assertEqual((candidate["id"], candidate["multiplier"], selection["status"]),
                         ("mu_0p75", 0.75, "range_only"))
        self.assertEqual(handoff["original_identification_status"], selection["status"])
        self.assertEqual(handoff["selected_candidate_id"], candidate["id"])
        self.assertEqual(handoff["selected_multiplier"], candidate["multiplier"])
        self.assertEqual(selection["selected_multiplier"], candidate["multiplier"])
        self.assertEqual((working["id"], working["multiplier"]), (candidate["id"], candidate["multiplier"]))
        self.assertEqual(candidate["artifacts"], "candidates/" + candidate["id"])
        for key, filename in CANDIDATE_FILES.items():
            expected = candidate["artifacts"] + "/" + filename
            self.assertEqual(working[key]["path"], expected)
            self.assertEqual(working[key]["sha256"], assets[expected])
        self.assertEqual(working["states"]["sha256"], candidate["state_sha256"])
        for name, expected in (("baseline_run", "cp2_m5_dynamic_replay/replay_run.json"),
                               ("background_review", FINE + "/background_package.json")):
            self.assertEqual(check_reference(manifest["sources"][name], root), SAMPLE / expected)

    def test_background_chain_and_display_timeline(self):
        fine_manifest = load_json(SAMPLE / FINE / "background_package.json")
        coarse = check_reference(fine_manifest["sources"]["coarse_background"], SAMPLE / FINE)
        self.assertEqual(coarse, SAMPLE / COARSE / "background_package.json")
        self.assertEqual(load_json(SAMPLE / FINE / "annotations/annotations.json")["baseline_sha256"],
                         sha256(coarse))
        colored = check_reference(load_json(coarse)["sources"]["colored_review"], coarse.parent)
        self.assertEqual(colored, SAMPLE / "cp2_m6_textured_review/textured_review.json")
        timeline = SAMPLE / "cp2_m6_replay_review/timeline.json"
        self.assertEqual(len(load_json(timeline)["frames"]), 616)
        for manifest in (load_json(coarse), fine_manifest, load_json(SAMPLE / M8 / "identification.json")):
            assets = {r["path"]: r["sha256"] for r in manifest["assets"]}
            self.assertEqual(assets["timeline.json"], sha256(timeline))

    def test_coarse_annotations_and_supplement_share_the_recorded_inputs(self):
        folder = SAMPLE / COARSE / "annotations"
        config = load_json(folder / "config.json")
        self.assertEqual(config, load_json(coarse_labels.DEFAULT_CONFIG))
        labels = load_json(folder / "annotations.json")
        stereo = load_json(SAMPLE / "cp1_m3_measurements/rectified_stereo.json")
        self.assertEqual(labels["episode_uuid"], stereo["episode_uuid"])
        for role, camera in labels["cameras"].items():
            self.assertEqual(camera["video_sha256"], stereo["cameras"][role]["source_video_sha256"])
            self.assertEqual(camera["frames"], config["frame_indices"])
            self.assertEqual(sha256(folder / camera["reply"]), camera["annotation_sha256"])
        response = load_json(folder / "supplemental/response.json")
        self.assertTrue(response["success"])
        self.assertEqual(json.loads(response["text"]), load_json(folder / "supplemental/supplemental.json"))


class InputFixture:
    """A is the historical sample. B is a separate run under the same temporary root."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.a = Path.cwd() / "samples/droid_one_rpl"
        self.b = Path.cwd() / "run-B"
        self.a.mkdir(parents=True)
        self.b.mkdir()

    def cli(self, module, entry, *args):
        with (patch.object(sys, "argv", [module.__name__, *map(str, args)]),
              patch.object(module, entry) as receiver, redirect_stdout(StringIO())):
            module.main()
        receiver.assert_called_once()
        return receiver.call_args

    def make_search_inputs(self, *, published=True):
        # Reuse the real frozen grid and scores. Tiny distinct files stand in for ignored caches.
        def put(name, data):
            path = self.a / name
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, data)
            return path

        m8 = self.a / M8
        m8.mkdir()
        for name in ("config.json", "pre_search.json"):
            shutil.copyfile(SAMPLE / M8 / name, m8 / name)
        report = load_json(SAMPLE / M8 / "identification_report.json")
        for candidate in report["candidates"]:
            folder = Path(M8) / candidate["artifacts"]
            for key, filename in CANDIDATE_FILES.items():
                value = {"id": candidate["id"], "kind": key}
                if key in ("override", "score"):
                    value = load_json(SAMPLE / folder / filename)
                put(folder / filename, value)
            candidate["state_sha256"] = sha256(self.a / folder / "cache/states.npz")
            put(folder / "observed_robot.json", {})
            put(folder / "execution.json", {})
        put(M8 + "/identification_report.json", report)
        for filename in ("real_observations/observations.json", "search_history.json"):
            put(M8 + "/" + filename, {})
        shutil.copyfile(SAMPLE / M8 / "run.json", m8 / "run.json")
        put("cp1_m6_checkpoint/evidence/build_plan.json",
            {"objects": [{"object_id": "receiving_bowl", "source": "A"}]})
        put(M8 + "/features.json", {"local_features_m": {}})
        put(M8 + "/real_motion.json", {"observations": []})
        put(FINE + "/background_package.json", {"episode_uuid": "A"})
        put("cp2_m5_dynamic_replay/config.json", {})
        baseline = put("cp2_m5_dynamic_replay/replay_run.json", {"episode_uuid": "A"})
        scene = put("scene/sim_scene.json", {"scene": "mock.xml"})
        put("scene/mock.xml", {})
        manifest = {"schema_version": bundle.SCHEMA, "episode_uuid": "A", "status": report["status"],
                    "report": "identification_report.json", "physics_rollouts": report["physics_rollouts"],
                    "independent_physical_acceptance": False, "sources": {"baseline_run": reference(baseline, m8)}}
        if published:
            manifest['viewer'] = 'index.html'
            manifest['sources']['background_review'] = reference(self.a / FINE / 'background_package.json', m8)
            put(M8 + '/render.json', {'display_candidate': 'mu_0p75', 'videos': {}})
        self.seal_scan(m8, manifest)
        shutil.copytree(self.a, self.b, dirs_exist_ok=True)
        return (load_json(baseline), None, None, load_json(scene), {"cameras": {}}, None, None,
                {"objects": [], "support": {"object_id": "table"}}, {"sim_scene": scene}, [])

    def seal_scan(self, root, manifest):
        manifest["assets"] = [reference(p, root) for p in sorted(root.rglob("*"))
                              if p.is_file() and p.name not in ("identification.json", "working_friction.json")]
        working_friction.write_manifest(root, manifest)


class InputSelection(InputFixture, unittest.TestCase):
    def test_m4_explicit_regions_and_m5_default(self):
        regions = self.b / "regions.json"
        args = ("--output", self.b / "colored", "--measurement-regions", regions)
        self.assertEqual(self.cli(colorize_scene, "run", *args).kwargs["measurement_regions"], regions)
        result = self.cli(refinement, "run", "--output", self.b / "m5")
        self.assertEqual(result.args[2].resolve(), self.a / MASKS / "regions.json")
        self.assertEqual(self.cli(refinement, "run", *args).args[2], regions)

    def test_new_geometry_still_resolves_sample_spec_and_stereo(self):
        candidate = self.b / "scene_candidate.json"
        write_json(candidate, {"schema_version": "ar2s.astra63.scene_candidate.v1", "scene": "mock.blend"})
        (self.b / "mock.blend").touch()
        expected = (self.a / "cp1_m2_scene_spec/scene_spec.json", self.a / "cp1_m3_measurements/rectified_stereo.json")
        options = dict(blender="unused", base_url="", model="")
        with (patch.object(colorize_scene, "load_inputs", side_effect=StopIteration) as load,
              self.assertRaises(StopIteration)):
            colorize_scene.run(candidate, self.b.parent / "out4", measurement_regions=self.b / "regions.json", **options)
        load.assert_called_once_with(*expected)
        with (patch.object(shutil, "which", return_value="unused"),
              patch.object(refinement, "load_inputs", side_effect=StopIteration) as load,
              self.assertRaises(StopIteration)):
            refinement.run(candidate, candidate, self.b / "regions.json", self.b.parent / "out5", **options)
        load.assert_called_once_with(*expected)

    def test_cp2_recipe_combines_new_colored_review_with_explicit_sample_labels(self):
        run = Mock()
        with patch.object(astra_sample, "SAMPLE", self.a):
            astra_sample.cp2(self.b, run)
        self.assertEqual(run.call_count, 8)
        first = run.call_args_list[0].args
        self.assertEqual(first[2], self.a / "cp1_m6_checkpoint/scene_package.json")
        last = run.call_args.args
        self.assertEqual(last[0], "static_background")
        inputs = dict(zip(last[1::2], last[2::2]))
        self.assertEqual(inputs["--colored-review"], self.b / "colored/textured_review.json")
        self.assertEqual(inputs["--annotations"], self.a / COARSE / "annotations/annotations.json")
        self.assertEqual(inputs["--supplemental-masks"], self.a / COARSE / "annotations/supplemental/supplemental.json")
        self.assertEqual(inputs["--stereo"], self.a / "cp1_m3_measurements/rectified_stereo.json")
        self.assertEqual(inputs["--output"], self.b / "m7")

    def test_fine_labels_reject_changed_coarse_manifest_even_for_same_episode(self):
        path = self.b / "background_package.json"
        shutil.copyfile(SAMPLE / COARSE / path.name, path)
        labels = SAMPLE / FINE / "annotations/annotations.json"
        # Isolate the actual digest gate from baseline video checks and downstream rendering.
        with (patch.object(fine, "validate_baseline", side_effect=load_json),
              patch.object(fine, "check_reference", side_effect=StopIteration) as next_source):
            with self.assertRaises(StopIteration):
                fine.build(path, labels, self.b / "fine")
            path.write_bytes(path.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Wrong baseline/episode"):
                fine.build(path, labels, self.b / "fine")
            next_source.assert_called_once()
        self.assertFalse((self.b / "fine").exists())

    def test_m8_annotation_and_build_follow_explicit_baseline(self):
        baseline = self.b / "m5/replay_run.json"
        background = self.b / "fine/background_package.json"
        video = self.b / "prepared/video.mp4"
        video.parent.mkdir()
        video.touch()
        alignment = self.b / ALIGNMENT
        alignment.parent.mkdir()
        write_json(alignment, {"cameras": {"ext1": {"video_source_key": video.name}}})
        replay = alignment.parent / "replay_inputs.json"
        write_json(replay, {"sources": {"prepared": {video.name: reference(video, replay.parent)}},
                            "payloads": {alignment.name: reference(alignment, replay.parent)}})
        baseline.parent.mkdir()
        write_json(baseline, {"sources": {"replay_inputs": reference(replay, baseline.parent)}})
        labels = self.b / "labels"
        call = self.cli(identify, "annotate", "--baseline", baseline, "--background", background,
                        "--annotate-output", labels)
        self.assertEqual([p.resolve() for p in call.args[:4]],
                         [video.parent, alignment, background, labels])
        source = labels / "observations.json"
        result = self.cli(identify, "build", "--baseline", baseline, "--observations", source,
                          "--output", self.b / "m8")
        self.assertEqual(result.args[:2], (baseline, source))
        published = self.cli(identify, "publish", "--publish-from", self.b / "m8/identification.json",
                             "--output", self.b / "published")
        self.assertEqual(published.args[2].resolve(), self.a / FINE / "background_package.json")

    def test_frozen_motion_checks_alignment_from_the_actual_replay(self):
        labels = SAMPLE / M8 / "real_observations/observations.json"
        path = self.b / "time_alignment.json"
        shutil.copyfile(SAMPLE / ALIGNMENT, path)
        args = (load_json(SAMPLE / ALIGNMENT.parent / "replay_inputs.json"),
                {"replay_inputs": self.b / "replay_inputs.json"}, {path.name: load_json(path)},
                load_json(SAMPLE / M8 / "config.json"), load_json(labels)["episode_uuid"])
        with patch.object(bundle, "check_reference", side_effect=StopIteration) as video:
            with self.assertRaises(StopIteration):
                bundle.save_observations(labels, self.b, *args)
            path.write_bytes(path.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Observation time alignment changed"):
                bundle.save_observations(labels, self.b, *args)
            video.assert_called_once()

    def test_new_search_output_still_freezes_sample_sources(self):
        inputs = self.make_search_inputs()
        output = self.b / "search"
        with (patch.object(experiment, "SAMPLE", self.a),
              patch.object(experiment, "sources", return_value=inputs) as upstream,
              patch.object(search, "execute", side_effect=InterruptedError("stop before physics")) as execute,
              patch.object(search, "propose") as propose):
            with self.assertRaisesRegex(InterruptedError, "stop before physics"):
                search.run(output)
            upstream.assert_called_once_with(self.a / "cp2_m5_dynamic_replay/replay_run.json")
            frozen = load_json(output / "experiment.json")
            paths = [check_reference(item, output) for item in frozen["sources"]]
            self.assertIn(self.a / M8 / "working_friction.json", paths)
            self.assertIn(self.a / "cp1_m6_checkpoint/evidence/build_plan.json", paths)
            self.assertEqual(check_reference(frozen["zero_source"], output),
                             self.a / M8 / "candidates/mu_0p75/cache/states.npz")
            self.assertTrue(all(p.is_relative_to(self.a) for p in paths))
            # B remains intact. Removing A cannot silently redirect the consumer to B.
            (self.a / M8 / "working_friction.json").rename(self.a / "held.json")
            with self.assertRaises(FileNotFoundError) as missing:
                search.run(self.b / "retry")
            self.assertEqual(Path(missing.exception.filename), self.a / M8 / "working_friction.json")
            execute.assert_called_once()
            propose.assert_not_called()

    def test_mixed_states_rejected_before_freeze_despite_valid_hashes(self):
        inputs = self.make_search_inputs()
        path = self.a / M8 / "working_friction.json"
        handoff = load_json(path)
        working, = handoff["candidate_inputs"]
        with (patch.object(experiment, "SAMPLE", self.a),
              patch.object(experiment, "sources", return_value=inputs)):
            control = experiment.Experiment().freeze(self.b / "control")
            self.assertEqual(control["friction"]["multiplier"], 0.75)
            self.assertEqual(check_reference(control["zero_source"], self.b / "control"),
                             path.parent / "candidates/mu_0p75/cache/states.npz")
            # Change only the states reference. Both caches belong to the same manifest.
            other = path.parent / "candidates/mu_0p50/cache/states.npz"
            working["states"] = {"path": str(other.relative_to(path.parent)), "sha256": sha256(other)}
            write_json(path, handoff)
            with self.assertRaisesRegex(ValueError, "states does not match mu_0p75"):
                search.run(self.b / "mixed")
            self.assertFalse((self.b / "mixed").exists())

    def test_publication_rebinds_handoff_to_final_manifest_before_search(self):
        inputs = self.make_search_inputs(published=False)
        raw, published = self.a / M8, self.b / "published"
        original = (raw / "working_friction.json").read_bytes()
        background = self.a / FINE / "background_package.json"

        def render(path, background_path, output):
            write_json(output / "render.json", {"display_candidate": "mu_0p75", "videos": {}})

        with (patch.object(artifacts, "render", side_effect=render),
              patch.object(artifacts, "observation_page"),
              patch.object(artifacts, "load_replay_run", return_value=(inputs[0], None, None))):
            manifest = artifacts.publish(raw / "identification.json", published, background)
        self.assertEqual((raw / "working_friction.json").read_bytes(), original)
        self.assertNotIn("working_friction.json", [a["path"] for a in manifest["assets"]])
        self.assertFalse((raw / "README.md").exists())
        self.assertIn("README.md", [a["path"] for a in manifest["assets"]])
        self.assertIn("identification_report.json", (published / "README.md").read_text())
        handoff = load_json(published / "working_friction.json")
        self.assertEqual(handoff["sources"]["identification"]["sha256"], sha256(published / "identification.json"))
        self.assertNotEqual(handoff["sources"]["identification"], json.loads(original)["sources"]["identification"])
        self.assertEqual(handoff["candidate_inputs"], json.loads(original)["candidate_inputs"])

        output = self.b / "search"
        with (patch.object(experiment, "SAMPLE", self.a),
              patch.object(experiment, "sources", return_value=inputs),
              patch.object(search, "execute", side_effect=InterruptedError("before physics")) as execute):
            with self.assertRaisesRegex(InterruptedError, "before physics"):
                search.run(output, m8=published)
            frozen = load_json(output / "experiment.json")
            self.assertEqual(frozen["working_friction"], {"id": "mu_0p75", "multiplier": 0.75,
                                                         "identification_status": "range_only"})
            self.assertEqual(check_reference(frozen["zero_source"], output),
                             published / "candidates/mu_0p75/cache/states.npz")
            (published / "working_friction.json").write_bytes(original)
            with self.assertRaisesRegex(ValueError, "mismatch in sources"):
                search.run(self.b / "stale", m8=published)
            self.assertFalse((self.b / "stale").exists())
            execute.assert_called_once()

    def test_handoff_ignores_display_and_better_holdout_for_another_candidate(self):
        self.make_search_inputs()
        root = self.a / M8
        report = load_json(root / "identification_report.json")
        other = next(c for c in report["candidates"] if c["id"] == "mu_0p50")
        other["score"]["holdout"]["loss"] = 0
        report["selection"]["display_candidate"] = other["id"]
        write_json(root / "identification_report.json", report)
        self.seal_scan(root, load_json(root / "identification.json"))
        handoff = load_json(root / "working_friction.json")
        self.assertEqual(handoff["selected_candidate_id"], "mu_0p75")
        self.assertEqual(handoff["original_identification_status"], "range_only")
        self.assertEqual(handoff["near_equivalent_grid_multipliers"], [0.5, 0.75, 2])
        self.assertFalse(handoff["real_material_coefficient_identified"])

    def test_handoff_rejects_inconsistent_report_and_override(self):
        self.make_search_inputs()
        root = self.a / M8
        manifest = load_json(root / "identification.json")
        path = root / "identification_report.json"
        report = load_json(path)
        report["selection"]["selected_by_fit_only"] = "mu_0p50"
        write_json(path, report)
        with self.assertRaisesRegex(ValueError, "selected_by_fit_only"):
            self.seal_scan(root, manifest)
        report["selection"]["selected_by_fit_only"] = "mu_0p75"
        write_json(path, report)
        override = root / "candidates/mu_0p75/override.json"
        changed = load_json(override)
        changed["overrides"][0]["after"][0] = 0.35
        write_json(override, changed)
        with self.assertRaisesRegex(ValueError, "friction differs"):
            self.seal_scan(root, manifest)

    def test_handoff_rejects_mixed_references_identity_status_and_duplicate_role(self):
        self.make_search_inputs()
        root = self.a / M8
        path = root / "working_friction.json"
        original = path.read_bytes()
        with patch.object(experiment, "SAMPLE", self.a), patch.object(experiment, "sources") as upstream:
            for key, filename in CANDIDATE_FILES.items():
                with self.subTest(key=key):
                    data = json.loads(original)
                    other = root / "candidates/mu_0p50" / filename
                    data["candidate_inputs"][0][key] = {"path": str(other.relative_to(root)), "sha256": sha256(other)}
                    write_json(path, data)
                    with self.assertRaisesRegex(ValueError, f"{key} does not match"):
                        experiment.Experiment()
            for key, value in (("selected_candidate_id", "mu_0p50"), ("selected_multiplier", 0.5),
                               ("original_identification_status", "conditional_fit"), ("episode_uuid", "B")):
                with self.subTest(key=key):
                    write_json(path, {**json.loads(original), key: value})
                    with self.assertRaisesRegex(ValueError, key):
                        experiment.Experiment()
            data = json.loads(original)
            data["candidate_inputs"] *= 2
            write_json(path, data)
            with self.assertRaisesRegex(ValueError, "candidate count"):
                experiment.Experiment()
            upstream.assert_not_called()

    def test_handoff_missing_or_changed_cache_stops_before_freeze(self):
        inputs = self.make_search_inputs()
        cache = self.a / M8 / "candidates/mu_0p75/cache"
        output = self.b / "aborted"
        with (patch.object(experiment, "SAMPLE", self.a), patch.object(experiment, "sources", return_value=inputs),
              patch.object(search, "execute") as execute, patch.object(search, "propose") as propose):
            contacts = cache / "contacts.npz"
            contacts.rename(cache / "held")
            with self.assertRaisesRegex(ValueError, "Missing M8 asset: .*contacts.npz"):
                search.run(output)
            (cache / "held").rename(contacts)
            payload = contacts.read_bytes()
            contacts.write_bytes(b"!" + payload[1:])
            with self.assertRaisesRegex(ValueError, "Changed M8 asset: .*contacts.npz"):
                search.run(output)
            execute.assert_not_called()
            propose.assert_not_called()
        self.assertFalse(output.exists())

    def test_historical_handoff_allows_diagnostic_entries_without_switching_candidate(self):
        inputs = self.make_search_inputs()
        root = self.a / M8
        manifest = load_json(root / "identification.json")
        del manifest["working_friction"]
        write_json(root / "identification.json", manifest)
        saved = load_json(SAMPLE / M8 / "working_friction.json")
        generated = load_json(root / "working_friction.json")
        saved["episode_uuid"] = manifest["episode_uuid"]
        saved["sources"] = generated["sources"]
        saved["sources"]["identification"]["sha256"] = sha256(root / "identification.json")
        for row in saved["candidate_inputs"]:
            if row["role"] == "working_candidate":
                row.update(generated["candidate_inputs"][0])
        write_json(root / "working_friction.json", saved)
        with patch.object(experiment, "SAMPLE", self.a), patch.object(experiment, "sources", return_value=inputs):
            frozen = experiment.Experiment().freeze(self.b / "legacy")
        self.assertEqual(frozen["working_friction"]["id"], "mu_0p75")

    def test_blocked_scan_is_saved_but_cannot_start_search(self):
        self.make_search_inputs()
        root = self.a / M8
        report = load_json(root / "identification_report.json")
        pre = load_json(root / "pre_search.json")
        pre["baseline_max_precontact_joint_rms_rad"] = 10
        write_json(root / "pre_search.json", pre)
        report["selection"] = bundle.select(report["candidates"], load_json(root / "config.json"), 10)
        report["status"] = report["selection"]["status"]
        write_json(root / "identification_report.json", report)
        manifest = load_json(root / "identification.json")
        manifest["status"] = report["status"]
        self.seal_scan(root, manifest)
        saved = load_json(root / "working_friction.json")
        self.assertEqual(saved["candidate_inputs"], [])
        self.assertEqual(saved["status"], "unavailable")
        with (patch.object(experiment, "SAMPLE", self.a),
              self.assertRaisesRegex(ValueError, "No working friction: blocked_by_geometry_or_control")):
            search.run(self.b / "blocked")
        self.assertFalse((self.b / "blocked").exists())

    def test_legacy_restore_preserves_provenance_and_checks_rebuilt_assets(self):
        self.make_search_inputs(published=False)
        root = self.a / M8
        path = root / "identification.json"
        manifest = load_json(path)
        del manifest["working_friction"]
        write_json(path, manifest)
        (root / "working_friction.json").unlink()  # old scan, before separate handoff
        original = sha256(root / "run.json")
        cache = Path("candidates/mu_0p75/cache/states.npz")
        (root / cache).unlink()
        changed = {"bundle.py": "new", "artifacts.py": "new", "working_friction.py": "added"}

        def rebuild(baseline, observations, dest, config):
            shutil.copytree(self.b / M8, dest)
            run = load_json(dest / "run.json")
            run["source_code"].update(changed)
            write_json(dest / "run.json", run)

        with (patch.object(artifacts, "build", side_effect=rebuild),
              patch.object(artifacts, "load_replay_run", return_value=({"episode_uuid": "A"}, None, None))):
            changed["scoring.py"] = "unexpected"
            with self.assertRaisesRegex(ValueError, "run metadata differs"):
                artifacts.restore_cache(path)
            self.assertFalse((root / cache).exists())
            del changed["scoring.py"]
            self.assertEqual(artifacts.restore_cache(path), 1)
            self.assertEqual(sha256(root / cache), sha256(self.b / M8 / cache))
            self.assertEqual(sha256(root / "run.json"), original)
            self.assertFalse((root / "working_friction.json").exists())
            (self.b / M8 / cache).write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "Rebuilt M8 differs: .*states.npz"):
                artifacts.restore_cache(path)

    def test_scan_requires_publication_for_m9_and_input_cannot_be_output(self):
        self.make_search_inputs(published=False)
        with patch.object(experiment, "SAMPLE", self.a):
            with self.assertRaisesRegex(ValueError, "published M8"):
                search.run(self.b / "raw")
            with self.assertRaisesRegex(ValueError, "published M8"):
                search.run(self.b / "raw", m8=self.a / M8)
            with self.assertRaisesRegex(ValueError, "outside the M8 input"):
                search.run(self.a / M8 / "other", m8=self.a / M8)
            self.assertFalse((self.b / "raw").exists())
            self.assertFalse((self.a / M8 / "other").exists())

    def test_search_hashes_only_the_working_cache_once_and_full_audit_checks_the_rest(self):
        inputs = self.make_search_inputs()
        root = self.a / M8
        other = root / "candidates/mu_0p50/cache/states.npz"
        other.unlink()
        with (patch.object(experiment, "SAMPLE", self.a), patch.object(experiment, "sources", return_value=inputs),
              patch.object(working_friction, "sha256", wraps=sha256) as digest,
              patch("ar2s.astra63.replay_inputs.sha256", digest),
              patch.object(search, "execute", side_effect=InterruptedError("stop"))):
            with self.assertRaises(InterruptedError):
                search.run(self.b / "search", m8=root)
            visited = [call.args[0] for call in digest.call_args_list]
            for name in CANDIDATE_FILES.values():
                self.assertEqual(visited.count(root / "candidates/mu_0p75" / name), 1)
        with self.assertRaisesRegex(ValueError, "Missing M8 asset: .*mu_0p50"):
            artifacts.validate(root / "identification.json")

    def test_resume_keeps_the_original_settings_and_refuses_changed_config(self):
        inputs = self.make_search_inputs()
        output = self.b / "search"
        with (patch.object(experiment, "SAMPLE", self.a),
              patch.object(experiment, "sources", return_value=inputs),
              patch.object(search, "execute", side_effect=InterruptedError("stop")) as execute):
            for _ in range(2):
                with self.assertRaises(InterruptedError):
                    search.run(output)
            saved = (output / "experiment.json").read_bytes()
            with patch.dict(experiment.CONFIG, max_model_calls=1), self.assertRaisesRegex(ValueError, "changed"):
                search.run(output)
            self.assertEqual((output / "experiment.json").read_bytes(), saved)
            self.assertEqual(execute.call_count, 2)

    def test_swapped_cache_at_freeze_stops_before_output(self):
        inputs = self.make_search_inputs()
        root = self.a / M8
        output = self.b / "search"
        with patch.object(experiment, "SAMPLE", self.a), patch.object(experiment, "sources", return_value=inputs):
            exp = experiment.Experiment()
            for name in ("contacts.npz", "states.npz"):
                target = exp.zero / "cache" / name
                original = target.read_bytes()
                shutil.copyfile(root / "candidates/mu_0p50/cache" / name, target)
                with self.assertRaisesRegex(ValueError, "Changed M8 asset: .*" + name):
                    exp.freeze(output)
                self.assertFalse(output.exists())
                target.write_bytes(original)

    def test_publication_cannot_replace_a_scan_cache(self):
        inputs = self.make_search_inputs(published=False)
        root = self.a / M8
        output = self.b / "published"

        def render(path, background, dest):
            shutil.copyfile(dest / "candidates/mu_0p50/cache/contacts.npz",
                            dest / "candidates/mu_0p75/cache/contacts.npz")
            write_json(dest / "render.json", {"display_candidate": "mu_0p75", "videos": {}})

        with (patch.object(artifacts, "render", side_effect=render), patch.object(artifacts, "observation_page"),
              patch.object(artifacts, "load_replay_run", return_value=(inputs[0], None, None)),
              self.assertRaisesRegex(ValueError, "Changed M8 asset: .*contacts.npz")):
            artifacts.publish(root / "identification.json", output, self.a / FINE / "background_package.json")
        self.assertFalse(output.exists())

    def test_bad_handoff_stops_before_restore(self):
        self.make_search_inputs()
        root = self.a / M8
        cache = root / "candidates/mu_0p75/cache/contacts.npz"
        cache.unlink()
        path = root / "working_friction.json"
        write_json(path, {**load_json(path), "selected_multiplier": 0.5})
        with patch.object(artifacts, "build") as rebuild:
            with self.assertRaisesRegex(ValueError, "selected_multiplier"):
                artifacts.restore_cache(root / "identification.json")
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                artifacts.restore_cache(root / "identification.json")
            rebuild.assert_not_called()
        self.assertFalse(cache.exists())

    def test_search_page_links_each_candidate_to_its_saved_result(self):
        chosen = {"id": "c000", "translation_world_m": [0, 0, 0], "fit_loss": 2.0}
        failed = {"translation_world_m": [0.001, 0, 0], "fit_loss": None, "failure": "incomplete"}
        history = [chosen, dict(failed, id="c001"), dict(failed, id="c002")]
        # Incomplete evaluations keep evaluation.json. Exceptions produce failure.json.
        for row, name in zip(history, ("evaluation.json", "evaluation.json", "failure.json")):
            folder = self.b / "candidates" / row["id"]
            folder.mkdir(parents=True)
            write_json(folder / name, row)
        review.Review.write_page(self.b, history, chosen, {}, multiplier=2)
        page = (self.b / "index.html").read_text()
        self.assertIn('2 倍工作摩擦', page)
        self.assertIn('href="candidates/c000/evaluation.json"', page)
        self.assertIn('href="candidates/c001/evaluation.json"', page)
        self.assertIn('href="candidates/c002/failure.json"', page)
        self.assertNotIn('href="candidates/c002/evaluation.json"', page)
        self.assertEqual(page.count("执行失败"), 2)

    def test_review_uses_sample_background_even_when_experiment_points_elsewhere(self):
        for root in (self.a, self.b):
            colored = root / "colored/textured_review.json"
            coarse = root / COARSE / "background_package.json"
            background = root / FINE / "background_package.json"
            for path in (colored, coarse, background):
                path.parent.mkdir(parents=True)
            write_json(colored, {})
            write_json(colored.parent / "appearance.json", {})
            write_json(coarse, {"sources": {"colored_review": reference(colored, coarse.parent)}})
            write_json(background, {"sources": {"coarse_background": reference(coarse, background.parent)}})
            write_json(background.parent / "timeline.json", {"root": root.name})
        exp = Mock(review_sources=None, m8=self.b / M8, scene_path=self.b / "scene.xml", payload={"cameras": {}},
                   physics={"support": {"object_id": "table"}})
        with (patch.object(review, "SAMPLE", self.a),
              patch.object(review, "make_model", return_value=(Mock(), {})) as make_model):
            viewer = review.Review(exp)
        self.assertEqual(viewer.timeline, {"root": self.a.name})
        make_model.assert_called_once_with(exp.scene_path, self.a / "colored/visual", {}, self.a / FINE, {})


class ObservationConsumption(unittest.TestCase):
    """Exercise save_observations with recorded videos and replies, before any rollout."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        source = SAMPLE / M8 / "real_observations"
        shutil.copytree(source, self.root / "input", ignore=shutil.ignore_patterns("images"))
        self.source = self.root / "input/observations.json"
        self.labels = load_json(self.source)
        baseline = SAMPLE / "cp2_m5_dynamic_replay/replay_run.json"
        run = load_json(baseline)
        replay_path = check_reference(run["sources"]["replay_inputs"], baseline.parent)
        replay = load_json(replay_path)
        alignment = check_reference(replay["payloads"][ALIGNMENT.name], replay_path.parent)
        self.inputs = dict(replay=replay, paths={"replay_inputs": replay_path},
                           original={ALIGNMENT.name: load_json(alignment)},
                           config=load_json(SAMPLE / M8 / "config.json"), episode=run["episode_uuid"])

    def consume(self, name):
        output = self.root / name
        output.mkdir()
        write_json(self.source, self.labels)
        return bundle.save_observations(self.source, output, **self.inputs)

    def test_missing_camera_is_rejected(self):
        del self.labels["cameras"]["ext2"]
        with self.assertRaisesRegex(ValueError, "camera"):
            self.consume("single")

    def test_duplicate_time_index_is_rejected(self):
        mapping = self.labels["cameras"]["ext1"]["mapping"]
        mapping[-1] = mapping[0]
        with self.assertRaisesRegex(ValueError, "Incomplete observation sampling"):
            self.consume("duplicate")

    def test_original_motion_is_identical_but_wrong_crop_digest_is_rejected(self):
        self.assertEqual(len(self.consume("control")), 32)
        expected = sha256(SAMPLE / M8 / "real_motion.json")
        self.assertEqual(sha256(self.root / "control/real_motion.json"), expected)
        self.assertEqual(self.labels["crop_source_sha256"], sha256(SAMPLE / FINE / "background_package.json"))
        self.labels["crop_source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "crop source"):
            self.consume("changed")

    def test_wrong_serial_or_rewritten_mapping_is_rejected(self):
        camera = self.labels["cameras"]["ext1"]
        other = self.labels["cameras"]["ext2"]
        for key, value in (("serial", other["serial"]), ("requested_time_s", 15),
                           ("frame_index", 1), ("capture_time_s", 0.5), ("split", "holdout"),
                           ("crop_xywh", [0, 0, 1280, 720])):
            with self.subTest(key=key):
                row = camera if key == "serial" else camera["mapping"][0]
                original, row[key] = row[key], value
                write_json(self.source.parent / "ext1/batch_00/mapping.json", camera["mapping"][:4])
                with self.assertRaises(ValueError):
                    self.consume("wrong-" + key)
                row[key] = original

    def test_repeated_batch_is_rejected_even_when_count_and_digests_match(self):
        first, *_, last = self.labels["cameras"]["ext1"]["batches"]
        shutil.copytree(self.source.parent / first["directory"], self.source.parent / last["directory"],
                        dirs_exist_ok=True)
        last["reply_sha256"] = first["reply_sha256"]
        with self.assertRaisesRegex(ValueError, "Batch"):
            self.consume("repeated")


class WorkingFrictionSearch(InputFixture, unittest.TestCase):
    """R10.4: exercise the real handoff, prompt and report without a model or rollout."""

    def setUp(self):
        super().setUp()
        upstream = self.make_search_inputs()
        self.root = self.a / M8
        for stub in (patch.object(experiment, "SAMPLE", self.a),
                     patch.object(experiment, "sources", return_value=upstream)):
            stub.start()
            self.addCleanup(stub.stop)

    def select_two(self, *, update_video=True):
        # Move 2x just ahead of 0.75x on fit only, then let M8 select and seal it.
        root = self.root
        report = load_json(root / "identification_report.json")
        row = next(c for c in report["candidates"] if c["multiplier"] == 2)
        row["score"]["fit"]["loss"] = 21.6
        score = root / row["artifacts"] / "score.json"
        write_json(score, {**load_json(score), "summary": row["score"]})
        pre = load_json(root / "pre_search.json")
        report["selection"] = bundle.select(report["candidates"], load_json(root / "config.json"),
                                             pre["baseline_max_precontact_joint_rms_rad"])
        self.assertEqual(report["selection"]["selected_by_fit_only"], "mu_2p00")
        write_json(root / "identification_report.json", report)
        if update_video:
            write_json(root / "render.json", {"display_candidate": "mu_2p00", "videos": {}})
        self.seal_scan(root, load_json(root / "identification.json"))

    def test_selected_friction_reaches_zero_proposal_and_report(self):
        for cid, multiplier in (("mu_0p75", 0.75), ("mu_2p00", 2)):
            if multiplier == 2:
                self.select_two()
            out = self.b / cid
            zero = dict(id="c000", valid=True, eligible=True, fit_loss=1., translation_world_m=[0, 0, 0])
            stop = dict(decision="stop", parent_candidate_id="c000", delta_world_mm=[0, 0, 0],
                        comparison_candidate_ids=["c000"])
            with (self.subTest(cid=cid), redirect_stdout(StringIO()),
                  patch.object(search, "execute") as execute,
                  patch.object(search, "evaluate", return_value=zero),
                  patch.object(search, "arrays"),
                  patch.object(search, "score", return_value={}),
                  patch.object(search, "Review") as viewer,
                  patch.object(proposer, "request_json", return_value=stop) as ask):
                image = out / "sheet.jpg"
                viewer.return_value.real_sheet.return_value = viewer.return_value.sheet.return_value = image

                def reuse(exp, folder, delta, reuse_zero):
                    self.assertTrue(reuse_zero)
                    self.assertEqual(exp.zero, self.root / "candidates" / cid)
                    self.assertEqual(exp.override["multiplier"], multiplier)
                    image.write_bytes(b"stand-in")
                    write_json(folder / "catalogue.json", {})
                    seed_scene(folder)

                execute.side_effect = reuse
                report = search.run(out, m8=self.root)
                execute.assert_called_once()
                ask.assert_called_once()
                prompt = ask.call_args.kwargs["content"][0]["text"]
                self.assertIn(f"pad friction x{multiplier:g}", prompt)
                frozen = load_json(out / "experiment.json")
                self.assertEqual(frozen["working_friction"]["id"], cid)
                self.assertEqual(frozen["working_friction"]["multiplier"], multiplier)
                self.assertEqual(report["working_friction"], frozen["working_friction"])
                self.assertIn(f"friction x{multiplier:g}", report["limitations"][0])
                self.assertEqual(check_reference(frozen["zero_source"], out),
                                 self.root / "candidates" / cid / "cache/states.npz")

    def test_changed_multiplier_cannot_resume_a_frozen_search(self):
        out = self.b / "same"
        experiment.Experiment(m8=self.root, output=out)
        before = (out / "experiment.json").read_bytes()
        self.select_two()
        with self.assertRaisesRegex(ValueError, "Experiment or code changed"):
            experiment.Experiment(m8=self.root, output=out)
        self.assertEqual((out / "experiment.json").read_bytes(), before)

    def test_sweep_uses_the_rebuilt_order_and_freezes_its_budget(self):
        from ar2s.astra63.grasp_alignment.friction_sweep import alternatives
        self.select_two()
        out = self.b / 'sweep'
        exp = experiment.Experiment(m8=self.root, output=out, friction_sweep=2)
        self.assertEqual([row['multiplier'] for row in alternatives(exp)], [0.75, 0.5])
        with self.assertRaisesRegex(ValueError, 'Experiment or code changed'):
            experiment.Experiment(m8=self.root, output=out, friction_sweep=3)
        self.assertEqual(load_json(out / 'experiment.json')['friction_sweep_budget'], 2)

    def test_mismatched_display_candidate_stops_before_freeze(self):
        self.select_two(update_video=False)
        out = self.b / "mismatch"
        with self.assertRaisesRegex(ValueError, "video does not show the working candidate"):
            experiment.Experiment(m8=self.root, output=out)
        self.assertFalse(out.exists())

    def test_changed_video_stops_without_inputs_manifest(self):
        experiment.sources.return_value[4]['cameras']['ext1'] = {}
        video = 'videos/ext1_real_baseline_candidate.mp4'
        (self.root / 'videos').mkdir()
        (self.root / video).write_bytes(b'original')
        write_json(self.root / 'render.json', dict(display_candidate='mu_0p75', videos={'ext1': {'path': video}}))
        self.seal_scan(self.root, load_json(self.root / 'identification.json'))
        (self.root / video).write_bytes(b'replaced')
        out = self.b / 'wrong-video'
        with self.assertRaisesRegex(ValueError, 'Changed M8 asset: videos'):
            experiment.Experiment(m8=self.root, output=out)
        self.assertFalse(out.exists())
