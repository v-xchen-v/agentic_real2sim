"""M4 geometry contracts: preserve metric evidence and coordinate conventions."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from ar2s.astra63 import scene_builder
from ar2s.astra63.scene_geometry import (blender_camera_transform, place_object, project,
                                       revolution_mesh, validate_plan)


def fixture():
    param = lambda v, source: {"value_m": v, "source": source, "explanation": "test"}
    obj = {"object_id": "bowl", "geometry": "open_bowl", "height": param(.1, "modeling_assumption"),
           "outer_diameter": param(.2, "m3_estimate"), "inner_opening_diameter": param(.19, "modeling_assumption"),
           "cavity_depth": param(.09, "modeling_assumption"), "outer_profile_zr": [[0., .5], [.5, .8], [1., 1.]],
           "color_rgb": [.8, .8, .8], "roughness": .5,
           "initial_landmarks": [{"observation_id": name, "base_axis_center_xy_px": [50., 50.],
                                  "visibility": "visible", "explanation": "test"} for name in ("ext1_0", "ext2_0")],
           "shape_evidence_observation_ids": ["ext1_0"], "explanation": "test", "unresolved": ["cavity assumption"]}
    spec = {"target": {"initial_frames": [{"observation_id": name} for name in ("ext1_0", "ext2_0")]},
            "objects": [{"id": "bowl", "roles": ["destination_container"]}]}
    measurements = {"objects": [{"object_id": "bowl", "dimensions_m": {"height_m": None, "outer_diameter_m": .2,
                         "inner_opening_diameter_m": None, "cavity_depth_m": None}}]}
    images = [{"observation_id": name, "eye": "left", "width": 100, "height": 100} for name in ("ext1_0", "ext2_0")]
    plan = {"schema_version": "ar2s.astra63.build_plan.v1", "objects": [obj], "support_extent_xy_m": [.8, .6],
            "support_extent_explanation": "local patch", "assumptions": []}
    return plan, spec, measurements, images


class SceneBuilderTests(unittest.TestCase):
    def test_saved_plan_reaches_compilation_without_calling_model(self):
        sample = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl"
        m3 = sample / "cp1_m3_measurements"
        plan = sample / "cp1_m4_scene/build_plan.json"
        # Use a discoverable executable for preflight. Stop before any Blender work.
        with (TemporaryDirectory() as tmp,
              patch.object(scene_builder, "request_json", side_effect=AssertionError) as ask,
              patch.object(scene_builder, "compile_scene", side_effect=StopIteration) as compile_scene):
            output = Path(tmp) / "replay"
            with self.assertRaises(StopIteration):
                scene_builder.run(sample / "cp1_m2_scene_spec/scene_spec.json", m3 / "measurements.json",
                                  m3 / "rectified_stereo.json", output, plan_file=plan,
                                  blender=sys.executable, base_url="", model="gpt-6.3-astra")
            ask.assert_not_called()
            compile_scene.assert_called_once()
            self.assertEqual(compile_scene.call_args.args[0], json.loads(plan.read_text()))
            self.assertEqual(json.loads((output / "plan_source.json").read_text())["model_calls"], 0)

    def test_known_sizes_locked_unknowns_cannot_be_promoted(self):
        plan, spec, measured, images = fixture()
        self.assertEqual(validate_plan(plan, spec, measured, images), plan)
        changed = deepcopy(plan); changed["objects"][0]["outer_diameter"]["value_m"] = .21
        with self.assertRaisesRegex(ValueError, "change a retained"):
            validate_plan(changed, spec, measured, images)
        changed = deepcopy(plan); changed["objects"][0]["height"]["source"] = "m3_estimate"
        with self.assertRaisesRegex(ValueError, "explicit modeling assumption"):
            validate_plan(changed, spec, measured, images)

    def test_later_position_evidence_and_collapsed_cavity_rejected(self):
        plan, spec, measured, images = fixture()
        changed = deepcopy(plan); changed["objects"][0]["initial_landmarks"][0]["observation_id"] = "later_040"
        with self.assertRaisesRegex(ValueError, "initial observations"):
            validate_plan(changed, spec, measured, images)
        changed = deepcopy(plan); changed["objects"][0]["inner_opening_diameter"]["value_m"] = .2
        with self.assertRaisesRegex(ValueError, "finite wall"):
            validate_plan(changed, spec, measured, images)
        changed = deepcopy(plan); changed["objects"][0]["geometry"] = "closed_revolution"
        with self.assertRaisesRegex(ValueError, "open cavity"):
            validate_plan(changed, spec, measured, images)

    def test_bowl_mesh_has_manifold_positive_material_volume_and_cavity_floor(self):
        plan, *_ = fixture()
        vertices, faces = revolution_mesh(plan["objects"][0])
        edges = Counter(tuple(sorted((face[i], face[(i+1) % len(face)]))) for face in faces for i in range(len(face)))
        self.assertTrue(all(count == 2 for count in edges.values()))
        vertices = np.asarray(vertices)
        volume = sum(np.dot(vertices[f[0]], np.cross(vertices[f[i]], vertices[f[i+1]])) / 6
                     for f in faces for i in range(1, len(f)-1))
        self.assertGreater(volume, 0)
        self.assertLess(volume, np.pi * .1**2 * .1)
        np.testing.assert_allclose(np.ptp(vertices, axis=0), [.2, .2, .1], atol=1e-10)
        self.assertAlmostEqual(vertices[-1, 2], .01)
        # No face covers the top axis: annular rim only, floor is below the rim.
        self.assertTrue(all(not np.allclose(v, [0, 0, .1]) for v in vertices))

    def test_blender_camera_axes_match_cv_convention(self):
        cv = np.eye(4); cv[:3, 3] = [.4, -.1, 2.]
        blender = blender_camera_transform(cv.tolist())
        cv_point = np.array([.2, -.3, 1., 1.])
        world = np.linalg.inv(cv) @ cv_point
        np.testing.assert_allclose(np.linalg.inv(blender) @ world, [.2, .3, -1., 1.])

    def test_two_view_placement_recovers_known_supported_position(self):
        k = [[500., 0, 320.], [0, 500., 240.], [0, 0, 1.]]
        cameras = {}
        for role, tx in (("ext1", 0.), ("ext2", -.3)):
            t = np.eye(4); t[:3, 3] = [tx, 0, 1.]
            cameras[role] = {"K_left": k, "T_left_camera_from_world": t.tolist()}
        base = np.array([.15, .12, 0.])
        obj = {"initial_landmarks": [{"observation_id": role+"_0", "base_axis_center_xy_px": project(cam, base)[0].tolist(),
                                    "visibility": "visible", "explanation": "synthetic"} for role, cam in cameras.items()]}
        result = place_object(obj, {"initial_center_world_m": [.17, .1, .05]}, {"normal_world": [0., 0., 1.], "offset_m": 0.},
                              cameras, {role+"_0": role for role in cameras})
        np.testing.assert_allclose(np.asarray(result["T_world_from_object"])[:3, 3], base, atol=1e-10)
        self.assertTrue(result["fit"]["accepted"])
        self.assertLess(max(v["residual_px"] for v in result["landmark_reprojection"]), 1e-8)

    def test_large_landmark_correction_falls_back_to_recorded_m3_initialization(self):
        k = [[500., 0, 320.], [0, 500., 240.], [0, 0, 1.]]
        t = np.eye(4); t[2, 3] = 1.
        camera = {"K_left": k, "T_left_camera_from_world": t.tolist()}
        obj = {"initial_landmarks": [{"observation_id": role, "base_axis_center_xy_px": [620., 240.],
                                    "visibility": "inferred", "explanation": "inconsistent evidence"}
                                   for role in ("ext1", "ext2")]}
        result = place_object(obj, {"initial_center_world_m": [0., 0., .05]}, {"normal_world": [0., 0., 1.], "offset_m": 0.},
                              {"ext1": camera, "ext2": camera}, {"ext1": "ext1", "ext2": "ext2"})
        self.assertFalse(result["fit"]["accepted"])
        np.testing.assert_allclose(np.asarray(result["T_world_from_object"])[:3, 3], [0, 0, 0])


if __name__ == "__main__":
    unittest.main()
