"""Direct M3 contract: estimates remain estimates; adoption preserves image identity."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from ar2s.astra63.astra_metric import adopt_prediction, validate_prediction
from ar2s.astra63.astra_client import write_json


def fixture():
    obj = {"id": "object", "label": "synthetic", "scope": "reconstruct", "initial_state_description": "on support"}
    spec = {"objects": [obj], "episode": {"uuid": "test"},
            "target": {"pair_id": "pair_000", "t_init_estimated_capture_ms": 100},
            "cameras": {"ext1": {"T_left_camera_from_world": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}}}
    image = {"observation_id": "ext1_000000", "eye": "left", "width": 100, "height": 80, "sha256": "test-image-sha"}
    raw = {"schema_version": "ar2s.astra63.direct_metric_prediction.v2",
           "objects": [{"object_id": "object", "height_m": .1, "outer_diameter_m": .05,
                        "inner_opening_diameter_m": None, "cavity_depth_m": None, "center_world_m": None,
                        "basis": "calibrated_image_geometry_estimate", "method_explanation": "test", "uncertainty": "unknown"}],
           "pixel_depths": [{"probe_id": "p0", "observation_id": "ext1_000000", "object_id": "object", "left_xy_px": [50., 40.],
                             "z_camera_m": .6, "plausible_range_m": [.5, .7], "estimated_disparity_px": None,
                             "right_correspondence_xy_px": None, "basis": "appearance_prior", "explanation": "test prior"}],
           "support_plane_normal_world": None, "support_plane_offset_m": None,
           "assumptions": [], "limitations": ["not ground truth"]}
    return spec, [image], raw


class DirectMetricTests(unittest.TestCase):
    def test_unknowns_and_prior_provenance_preserved(self):
        spec, images, raw = fixture()
        result = validate_prediction(raw, spec, images)
        self.assertIsNone(result["objects"][0]["cavity_depth_m"])
        self.assertEqual(result["pixel_depths"][0]["basis"], "appearance_prior")
        self.assertIsNone(result["support_plane_normal_world"])

    def test_invalid_metric_values_and_references_rejected(self):
        spec, images, raw = fixture()
        changes = [lambda r: r["objects"][0].update(height_m=-.1),
                   lambda r: r["objects"][0].update(center_world_m=[1., 2.]),
                   lambda r: r["pixel_depths"][0].update(observation_id="ext1_000283"),
                   lambda r: r["pixel_depths"][0].update(left_xy_px=[100., 40.]),
                   lambda r: r["pixel_depths"][0].update(plausible_range_m=[.7, .8]),
                   lambda r: r["pixel_depths"].append(deepcopy(r["pixel_depths"][0])),
                   lambda r: r.update(support_plane_normal_world=[0., 0., 2.], support_plane_offset_m=.1)]
        for change in changes:
            value = deepcopy(raw); change(value)
            with self.assertRaises(ValueError):
                validate_prediction(value, spec, images)

    def test_adoption_preserves_numbers_and_rejects_changed_images(self):
        spec, images, raw = fixture()
        stereo = {"cameras": {"ext1": {"test_calibration": True}}}
        original = deepcopy(raw); original["schema_version"] = "ar2s.astra63.direct_metric_prediction.v1"
        for p in original["pixel_depths"]:
            for key in ("observation_id", "object_id", "left_xy_px"):p.pop(key)
        context = {"episode_uuid": "test", "target": spec["target"], "objects": spec["objects"],
                   "cameras": {"ext1": {"rectified_stereo": stereo["cameras"]["ext1"],
                                         "T_left_camera_from_world": spec["cameras"]["ext1"]["T_left_camera_from_world"]}},
                   "probe_pixels": [{k: raw["pixel_depths"][0][k] for k in ("probe_id", "observation_id", "object_id", "left_xy_px")}]}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / "source"; source.mkdir()
            for name, value in {"request.json": {}, "response.json": {"success": True, "status": "completed", "model": "test-model", "text": json.dumps(original)},
                                "prediction.json": original, "run.json": {"success": True},
                                "probe_inputs.json": {"context": context, "images": images}}.items():
                write_json(source / name, value)
            output = root / "run"; output.mkdir()
            adopted = adopt_prediction(source, images, spec, stereo, output, "test-model")
            self.assertEqual(validate_prediction(adopted, spec, images), raw)
            changed = deepcopy(images); changed[0]["sha256"] = "different-episode-image"
            with self.assertRaisesRegex(ValueError, "images differ"):
                adopt_prediction(source, changed, spec, stereo, output, "test-model")
            self.assertEqual(json.loads((source / "prediction.json").read_text()), original)


if __name__ == "__main__":
    unittest.main()
