"""M5 safeguards: fixed evidence, bounded edits and conservative selection."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from ar2s.astra63.refinement import choose_review_mode
from ar2s.astra63.refinement_contract import apply_edits, compare_scores, validate_review
from ar2s.astra63.refinement_evidence import asset, make_evidence, mask_metrics, silhouette
from tests.test_astra_scene_builder import fixture


def setup():
    plan, spec, measurements, images = fixture()
    shape = plan["objects"][0]
    obj = {"object_id": "bowl", "geometry": "open_bowl", "parameters": {
        k: deepcopy(shape[k]) for k in ("height", "outer_diameter", "inner_opening_diameter", "cavity_depth")},
        "placement": {"T_world_from_object": np.eye(4).tolist(), "fit": {"old": True}, "landmark_reprojection": []}}
    candidate = {"objects": [obj], "support": {"T_world_from_object": np.eye(4).tolist()}, "validation": {},
                 "cameras": {"ext1": {}, "ext2": {}}, "review_observations": {"ext1": "ext1_0", "ext2": "ext2_0"}}
    edit = {"object_id": "bowl", "translation_in_support_plane_m": None, "height_m": None,
            "inner_opening_diameter_m": None, "cavity_depth_m": None, "outer_profile_zr": None,
            "evidence_observation_ids": ["ext1_0", "ext2_0"], "reason": "two-view shape", "expected_effect": "better outline"}
    return candidate, plan, spec, measurements, images, edit


class RefinementTests(unittest.TestCase):
    def test_review_mode_preserves_historical_replay(self):
        self.assertEqual(choose_review_mode(None), "neutral-geometry")
        self.assertEqual(choose_review_mode(None, {}), "appearance-only")
        self.assertEqual(choose_review_mode(None, {"review_mode": "neutral-geometry"}), "neutral-geometry")
        with self.assertRaisesRegex(ValueError, "different review mode"):
            choose_review_mode("neutral-geometry", {})

    def test_neutral_evidence_separates_appearance_without_changing_metrics(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            neutral = root/"neutral"; (neutral/"renders").mkdir(parents=True)
            real = np.full((100, 100, 3), 180, np.uint8)
            cv2.imwrite(str(root/"real.png"), real)
            cv2.imwrite(str(root/"appearance.png"), np.full_like(real, [20, 100, 200]))
            for name in ("ext1_scene.png", "ext1_bowl.png"):
                cv2.imwrite(str(neutral/"renders"/name), np.full_like(real, [200, 0, 200]))
            (root/"mesh.obj").write_text("v -0.1 -0.1 1\nv 0.1 -0.1 1\nv 0 0.1 1\nf 1 2 3\n")
            candidate = {"objects": [{"object_id": "bowl", "mesh": "mesh.obj", "placement": {"T_world_from_object": np.eye(4).tolist()}}],
                         "cameras": {"ext1": {"K_left": [[100,0,50],[0,100,50],[0,0,1]], "T_left_camera_from_world": np.eye(4).tolist(), "eye_size": [100,100]}},
                         "support": {}, "target": {}, "episode_uuid": "test", "renders": {"ext1": {"render": "appearance.png"}}}
            path = root/"candidate.json"; path.write_text(json.dumps(candidate))
            images = [{"eye": "left", "camera_role": "ext1", "path": "real.png", "observation_id": "ext1_0", "sha256": "test", "width": 100, "height": 100}]
            regions = {"regions": [{"object_id": "bowl", "observation_id": "ext1_0", "polygons": [[[40,40],[60,40],[50,60]]]}]}
            old_metrics, old = make_evidence(path, path, regions, images, root, root/"old")
            new_metrics, new = make_evidence(path, path, regions, images, root, root/"new", neutral_root=neutral)
            self.assertEqual(old_metrics, new_metrics)
            self.assertEqual([x["kind"] for x in new], ["real", "neutral_geometry_scene", "neutral_geometry_comparison", "appearance_comparison"])
            self.assertEqual(old[0]["sha256"], new[0]["sha256"])
            self.assertNotEqual(old[2]["sha256"], new[2]["sha256"])
            self.assertEqual(new[2]["source_crop_xyxy"], new[3]["source_crop_xyxy"])

    def test_initial_views_and_complete_coverage_required(self):
        candidate, _, _, _, _, _ = setup()
        review = {"schema_version": "ar2s.astra63.refinement_review.v1", "views": [
            {"object_id": "bowl", "camera_role": role, "observation_id": role+"_0", "geometry": "acceptable",
             "findings": "visible outline", "appearance_findings": "assumed optics", "evidence_limitations": "coarse mask"}
            for role in ("ext1", "ext2")], "support_and_relations": "supported",
            "decision": "visually_satisfactory", "decision_reason": "both views", "edits": [], "unresolved": []}
        self.assertEqual(validate_review(review, candidate), review)
        bad = deepcopy(review); bad["views"][1]["observation_id"] = "ext2_040"
        with self.assertRaisesRegex(ValueError, "another time"):
            validate_review(bad, candidate)
        bad = deepcopy(review); bad["views"].pop()
        with self.assertRaisesRegex(ValueError, "both cameras"):
            validate_review(bad, candidate)
        bad = deepcopy(review); bad["views"][0]["geometry"] = "uncertain"
        with self.assertRaisesRegex(ValueError, "conflicts"):
            validate_review(bad, candidate)

    def test_pose_edit_preserves_shape_and_enforces_cumulative_limit(self):
        c, p, s, m, images, e = setup()
        e["translation_in_support_plane_m"] = [.03, 0.]
        out, plan, ops = apply_edits(c, p, [e], c, p, s, m, images)
        self.assertEqual(p, plan)
        self.assertFalse(ops[0]["geometry_changed"])
        self.assertEqual(out["objects"][0]["placement"]["T_world_from_object"][0][3], .03)
        self.assertEqual(c["objects"][0]["placement"]["T_world_from_object"][0][3], 0.)
        self.assertNotIn("fit", out["objects"][0]["placement"])
        with self.assertRaisesRegex(ValueError, "cumulative"):
            apply_edits(out, plan, [e], c, p, s, m, images)
        e["translation_in_support_plane_m"] = [.01, 0.]
        again, _, _ = apply_edits(out, plan, [e], c, p, s, m, images)
        self.assertEqual(again["objects"][0]["placement"]["previous_fit"], {"old": True})

    def test_assumed_shape_can_change_but_locked_sizes_and_cavity_cannot_be_faked(self):
        c, p, s, m, images, e = setup()
        e["height_m"] = .095
        out, plan, ops = apply_edits(c, p, [e], c, p, s, m, images)
        self.assertEqual(out["objects"][0]["parameters"]["height"]["source"], "modeling_assumption")
        self.assertTrue(ops[0]["geometry_changed"])
        e["height_m"] = .08  # Cavity remains .09: impossible material geometry.
        with self.assertRaisesRegex(ValueError, "finite wall"):
            apply_edits(c, p, [e], c, p, s, m, images)
        e["height_m"] = .2
        with self.assertRaisesRegex(ValueError, "cumulative"):
            apply_edits(c, p, [e], c, p, s, m, images)
        p["objects"][0]["height"]["source"] = "m3_estimate"
        e["height_m"] = .095
        with self.assertRaisesRegex(ValueError, "locked"):
            apply_edits(c, p, [e], c, p, s, m, images)

    def test_profile_edits_stay_close_to_initial_shape(self):
        c, p, s, m, images, e = setup()
        e["outer_profile_zr"] = [[0., .9], [.5, .95], [1., 1.]]
        with self.assertRaisesRegex(ValueError, "normalized-radius"):
            apply_edits(c, p, [e], c, p, s, m, images)

    def test_selection_rejects_one_view_regression_and_no_gain(self):
        before = {"a": {"iou": .7}, "b": {"iou": .8}}
        self.assertTrue(compare_scores(before, {"a": {"iou": .72}, "b": {"iou": .81}})["accepted"])
        self.assertFalse(compare_scores(before, before)["accepted"])
        self.assertFalse(compare_scores(before, {"a": {"iou": .95}, "b": {"iou": .76}})["accepted"])

    def test_silhouette_uses_calibration_and_reports_known_pixel_translation(self):
        camera = {"K_left": [[100, 0, 50], [0, 100, 50], [0, 0, 1]], "T_left_camera_from_world": np.eye(4).tolist(), "eye_size": [100, 100]}
        vertices = np.array([[-.1, -.1, 1], [.1, -.1, 1], [.1, .1, 1], [-.1, .1, 1]])
        faces = [[0, 1, 2], [0, 2, 3]]
        a = silhouette(camera, vertices, faces, np.eye(4))
        t = np.eye(4); t[0, 3] = .05
        b = silhouette(camera, vertices, faces, t)
        self.assertEqual(mask_metrics(a, a)["iou"], 1.)
        np.testing.assert_allclose(mask_metrics(a, b)["centroid_delta_px"], [5., 0.])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)/"inside"; root.mkdir()
            (Path(d)/"outside").write_text("no")
            with self.assertRaisesRegex(ValueError, "escaping"):
                asset(root, "../outside")


if __name__ == "__main__":
    unittest.main()
