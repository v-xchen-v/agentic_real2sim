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
from ar2s.astra63.grasp_alignment import experiment, review, search
from ar2s.astra63.parameter_identification import __main__ as identify
from ar2s.astra63.parameter_identification import bundle, observations
from ar2s.astra63.replay_inputs import check_reference, reference
from ar2s.astra63.scene_spec import sha256
from ar2s.astra63.static_background import observations as coarse_labels
from ar2s.astra63.static_background.fine_masks import bundle as fine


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


class InputSelection(unittest.TestCase):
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

    def test_m8_annotation_ignores_baseline_but_build_uses_it(self):
        baseline = self.b / "m5/replay_run.json"
        background = self.b / "fine/background_package.json"
        labels = self.b / "labels"
        call = self.cli(identify, "annotate", "--baseline", baseline, "--background", background,
                        "--annotate-output", labels)
        self.assertEqual([p.resolve() for p in call.args[:4]],
                         [self.a / "prepared_episode", self.a / ALIGNMENT, background, labels])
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

    def make_search_inputs(self):
        # Minimal files for the real Experiment constructor and freeze(). Stop before execution.
        def put(name, data):
            path = self.a / name
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, data)
            return path

        m8 = self.a / M8
        assets, candidates = [], []
        for name, multiplier, role in (("mu_0p75", 0.75, "working_candidate"),
                                       ("mu_0p50", 0.50, "friction_sensitivity_comparison")):
            folder = Path(M8) / "candidates" / name
            candidate = {"id": name, "multiplier": multiplier, "role": role}
            for key, filename in CANDIDATE_FILES.items():
                path = put(folder / filename, {"multiplier": multiplier, "kind": key})
                candidate[key] = reference(path, m8)
                assets.append(candidate[key])
            put(folder / "observed_robot.json", {})
            candidates.append(candidate)
        put("cp1_m6_checkpoint/evidence/build_plan.json",
            {"objects": [{"object_id": "receiving_bowl", "source": "A"}]})
        put(M8 + "/features.json", {"local_features_m": {}})
        put(M8 + "/real_motion.json", {"observations": []})
        put(M8 + "/config.json", {})
        put("cp2_m5_dynamic_replay/config.json", {})
        baseline = put("cp2_m5_dynamic_replay/replay_run.json", {"episode_uuid": "A"})
        scene = put("scene/sim_scene.json", {"scene": "mock.xml"})
        put("scene/mock.xml", {})
        manifest = put(M8 + "/identification.json",
                       {"assets": assets, "sources": {"baseline_run": reference(baseline, m8)}})
        put(M8 + "/working_friction.json", {"candidate_inputs": candidates, "selected_candidate_id": "mu_0p75",
                                           "selected_multiplier": 0.75,
                                           "sources": {"identification": reference(manifest, m8)}})
        shutil.copytree(self.a, self.b, dirs_exist_ok=True)
        return (load_json(baseline), None, None, load_json(scene), {"cameras": {}}, None, None,
                {"objects": [], "support": {"object_id": "table"}}, {"sim_scene": scene}, [])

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

    def test_mixed_states_redirect_the_frozen_override_despite_valid_hashes(self):
        inputs = self.make_search_inputs()
        path = self.a / M8 / "working_friction.json"
        handoff = load_json(path)
        working, other = handoff["candidate_inputs"]
        with (patch.object(experiment, "SAMPLE", self.a),
              patch.object(experiment, "sources", return_value=inputs)):
            control = experiment.Experiment().freeze(self.b / "control")
            self.assertEqual(control["friction"]["multiplier"], 0.75)
            self.assertEqual(check_reference(control["zero_source"], self.b / "control"),
                             path.parent / "candidates/mu_0p75/cache/states.npz")
            # Change only the states reference. Both caches belong to the same manifest.
            working["states"] = other["states"]
            write_json(path, handoff)
            mixed = experiment.Experiment().freeze(self.b / "mixed")
        self.assertEqual(handoff["selected_candidate_id"], "mu_0p75")
        self.assertEqual(load_json(check_reference(working["override"], path.parent))["multiplier"], 0.75)
        self.assertEqual(check_reference(mixed["zero_source"], self.b / "mixed"),
                         path.parent / "candidates/mu_0p50/cache/states.npz")
        self.assertEqual(mixed["friction"]["multiplier"], 0.50)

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
        exp = Mock(m8=self.b / M8, scene_path=self.b / "scene.xml", payload={"cameras": {}},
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

    def test_missing_camera_is_accepted_with_only_16_observations(self):
        del self.labels["cameras"]["ext2"]
        rows = self.consume("single")
        self.assertCountEqual([(r["camera"], r["time_index"]) for r in rows],
                              [("ext1", i) for i in range(16)])

    def test_duplicate_time_index_is_rejected(self):
        mapping = self.labels["cameras"]["ext1"]["mapping"]
        mapping[-1] = mapping[0]
        with self.assertRaisesRegex(ValueError, "Incomplete observation sampling"):
            self.consume("duplicate")

    def test_changed_crop_digest_still_produces_identical_motion(self):
        self.assertEqual(len(self.consume("control")), 32)
        expected = sha256(SAMPLE / M8 / "real_motion.json")
        self.assertEqual(sha256(self.root / "control/real_motion.json"), expected)
        self.assertEqual(self.labels["crop_source_sha256"], sha256(SAMPLE / FINE / "background_package.json"))
        self.labels["crop_source_sha256"] = "0" * 64
        self.assertEqual(len(self.consume("changed")), 32)
        self.assertEqual(sha256(self.root / "changed/real_motion.json"), expected)
