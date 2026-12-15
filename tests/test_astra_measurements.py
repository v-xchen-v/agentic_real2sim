"""Synthetic metric truth and failure gates for CP1-M3; no model/network/SDK."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from ar2s.astra63.measurement_geometry import (GeometryConfig, compare_planes, disparity_to_depth,
    epipolar_report, fit_plane, points_from_depth, polygon_mask, stereo_depth, surface_measurement,
    validate_rectification)
from ar2s.astra63.measurements import validate_regions, extract_initial_frames
from ar2s.astra63.scene_spec import load_bundle


ROOT = Path(__file__).resolve().parents[1]


def camera_fixture():
    k = [[320., 0, 320.], [0, 320., 100.], [0, 0, 1.]]
    camera = {"serial": "test", "K_left": k, "baseline_m": .1, "eye_size": [640, 200]}
    eye = {"K": k, "distortion": [0.] * 5, "image_size": [640, 200]}
    evidence = {"serial": "test", "left": deepcopy(eye), "right": deepcopy(eye), "baseline_m": .1,
                "sdk_stereo_transform_mm": [[1, 0, 0, 100], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}
    return camera, evidence


class StereoMeasurementTests(unittest.TestCase):
    def test_metric_disparity_corrects_principal_point_offset(self):
        camera, stereo = camera_fixture()
        kl = np.array(camera["K_left"])
        kr = kl.copy(); kr[0, 2] -= 2
        depth = disparity_to_depth(np.array([[34., 2., np.nan]], np.float32), kl, kr, .1)
        self.assertAlmostEqual(float(depth[0, 0]), 1., places=6)
        self.assertTrue(np.isnan(depth[0, 1:]).all())
        world = points_from_depth(np.array([[1.]]), np.eye(3), np.array(
            [[0, -1, 0, 2], [1, 0, 0, 3], [0, 0, 1, 4], [0, 0, 0, 1]]))
        np.testing.assert_allclose(world[0, 0], [-3, 2, -3])

    def test_real_matcher_recovers_known_plane_and_rejects_textureless(self):
        rng = np.random.default_rng(42)
        left = cv2.GaussianBlur(rng.integers(0, 256, (200, 640), dtype=np.uint8), (3, 3), .6)
        right = np.zeros_like(left); right[:, :-32] = left[:, 32:]
        _, stereo = camera_fixture()
        cfg = GeometryConfig(num_disparities=64)
        arrays, stats = stereo_depth(left, right, stereo, cfg)
        center = arrays["depth_m"][20:-20, 100:-100]
        self.assertGreater(np.isfinite(center).mean(), .9)
        self.assertAlmostEqual(float(np.nanmedian(center)), 1., places=3)
        self.assertFalse(stats["filled_or_interpolated_depth"])
        flat = np.full_like(left, 127)
        arrays, _ = stereo_depth(flat, flat, stereo, cfg)
        self.assertFalse(arrays["valid"].any())
        self.assertTrue(np.isnan(arrays["depth_m"]).all())

    def test_sparse_epipolar_check_detects_vertical_misalignment(self):
        rng = np.random.default_rng(10)
        left = cv2.GaussianBlur(rng.integers(0, 256, (250, 640), dtype=np.uint8), (5, 5), 1.)
        right = np.roll(left, -32, axis=1)
        self.assertTrue(epipolar_report(left, right)["passed"])
        bad = epipolar_report(left, np.roll(right, 6, axis=0))
        self.assertFalse(bad["passed"])
        self.assertGreater(bad["median_abs_vertical_px"], 5)

    def test_calibration_rejects_unrectified_and_wrong_scale(self):
        camera, stereo = camera_fixture()
        validate_rectification(camera, stereo)
        mutations = [lambda s: s["right"]["K"][1].__setitem__(2, 102.),
                     lambda s: s["left"]["distortion"].__setitem__(0, .1),
                     lambda s: s.update(baseline_m=100.),
                     lambda s: s["sdk_stereo_transform_mm"][1].__setitem__(3, 1.)]
        for mutate in mutations:
            value = deepcopy(stereo); mutate(value)
            with self.assertRaises(ValueError):
                validate_rectification(camera, value)

    def test_plane_with_outliers_and_cross_view_conflict(self):
        rng = np.random.default_rng(0)
        points = np.column_stack((rng.uniform(-.3, .3, (700, 2)), rng.normal(.75, .001, 700)))
        points[:100] = rng.uniform(-1, 1, (100, 3))
        cfg = GeometryConfig()
        plane = fit_plane(points, np.array([0, 0, 2]), cfg)
        self.assertEqual(plane["status"], "candidate")
        self.assertLess(abs(plane["offset_m"] + .75), .002)
        self.assertGreater(plane["normal_world"][2], .99)
        self.assertTrue(compare_planes(plane, plane, cfg)["passed"])
        different = deepcopy(plane)
        different["offset_m"] -= .05
        different["centroid_world_m"][2] += .05
        self.assertFalse(compare_planes(plane, different, cfg)["passed"])
        self.assertEqual(fit_plane(points[:20], np.array([0, 0, 2]), cfg)["status"], "insufficient_points")

    def test_visible_bounds_do_not_become_complete_dimensions(self):
        points = np.random.default_rng(1).normal([0, 0, .1], .01, (200, 3))
        plane = {"status": "candidate", "normal_world": [0, 0, 1], "offset_m": 0}
        result = surface_measurement(points, plane, "opaque")
        self.assertEqual(result["status"], "visible_surface_candidate")
        self.assertIsNone(result["full_dimensions_m"])
        self.assertIsNone(result["T_world_from_object"])
        self.assertEqual(surface_measurement(points, plane, "transparent_or_specular")["status"], "untrusted_surface_depth")

    def test_regions_reject_unknown_or_later_observations_and_bad_pixels(self):
        spec = {"objects": [{"id": "thing", "scope": "reconstruct"}]}
        images = [{"observation_id": "ext1_000000", "eye": "left", "width": 100, "height": 80}]
        region = {"observation_id": "ext1_000000", "object_id": "thing", "visibility": "visible",
                  "surface_kind": "opaque", "polygons": [[[10., 10.], [30., 10.], [30., 30.], [10., 30.]]],
                  "explanation": "test", "uncertainties": []}
        raw = {"schema_version": "ar2s.astra63.measurement_regions.v1", "regions": [region], "limitations": []}
        validate_regions(raw, spec, images)
        for updates in [{"observation_id": "ext1_000040"}, {"object_id": "missing"},
                        {"polygons": [[[0., 0.], [101., 0.], [30., 30.]]]},
                        {"visibility": "not_visible"}, {"polygons": [[[0., 0.], [1., 1.], [2., 2.]]]}]:
            changed = deepcopy(raw); changed["regions"][0].update(updates)
            with self.assertRaises(ValueError):
                validate_regions(changed, spec, images)
        mask = polygon_mask(region["polygons"], (100, 80), erosion=3)
        self.assertTrue(mask[20, 20]); self.assertFalse(mask[10, 10])

    def test_only_initial_pairs_decode_and_match_frozen_m1_previews(self):
        bundle = load_bundle(ROOT / "samples/droid_one_rpl/cp1_m1_observations")
        spec = json.loads((ROOT / "samples/droid_one_rpl/cp1_m2_scene_spec/scene_spec.json").read_text())
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            images = extract_initial_frames(spec, bundle, output)
            self.assertEqual(len(images), 4)
            self.assertEqual({i["frame_index"] for i in images}, {0})
            # Compare uncompressed M1 frames if available; test remains portable without full/.
            for image in images:
                full = ROOT / "samples/droid_one_rpl/cp1_m1_observations/full/frames" / image["camera_role"] / image["eye"] / "frame_000000.png"
                if full.exists():
                    np.testing.assert_array_equal(cv2.imread(str(output / image["path"])), cv2.imread(str(full)))


if __name__ == "__main__":
    unittest.main()
