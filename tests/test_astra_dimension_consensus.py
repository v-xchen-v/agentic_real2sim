"""Dimension aggregation must expose exclusions and preserve time boundaries."""
from copy import deepcopy
import unittest

from ar2s.astra63.dimension_consensus import DIMENSIONS, aggregate_dimensions, validate_frame


def frame(pair_id, value, evidence="sufficient", basis="calibrated_image_geometry_estimate"):
    return {"schema_version": "ar2s.astra63.dimension_frame.v1", "pair_id": pair_id,
            "objects": [{"object_id": "can", "shape_hypothesis": "cylinder",
                         "dimensions": [{"dimension": key, "value_m": value if key == "height_m" else None,
                                         "evidence": evidence if key == "height_m" else "not_applicable",
                                         "basis": basis, "observation_ids": [pair_id + "_left"],
                                         "explanation": "test evidence"} for key in DIMENSIONS]}],
            "initial_geometry": None}


class DimensionConsensusTests(unittest.TestCase):
    def test_reference_filter_excludes_occlusion_prior_and_outlier(self):
        frames = [frame("p0", .1), frame("p1", .11), frame("p2", .105), frame("p3", .14),
                  frame("p4", .101, "occluded"), frame("p5", .1, basis="appearance_prior")]
        original = deepcopy(frames)
        result = aggregate_dimensions(frames, "p0")["objects"]["can"]["height_m"]
        self.assertAlmostEqual(result["value_m"], .105)
        self.assertEqual((result["eligible_count"], result["retained_count"]), (4, 3))
        self.assertEqual([r["rejection_reason"] for r in result["candidates"]][3:],
                         ["reference_relative_difference", "insufficient_evidence", "not_geometry_based"])
        self.assertEqual(frames, original)

    def test_strict_fifteen_percent_boundary(self):
        result = aggregate_dimensions([frame("p0", .1), frame("p1", .115), frame("p2", .085)], "p0")
        self.assertEqual(result["objects"]["can"]["height_m"]["retained_count"], 1)
        self.assertEqual(result["objects"]["can"]["height_m"]["status"], "limited_evidence")

    def test_unusable_reference_falls_back_to_eligible_median_only(self):
        result = aggregate_dimensions([frame("p0", .1, "occluded"), frame("p1", .2), frame("p2", .3)], "p0")
        metric = result["objects"]["can"]["height_m"]
        self.assertEqual(metric["value_m"], .25)
        self.assertIsNone(metric["reference_value_m"])
        self.assertEqual(metric["rule"], "eligible_median_without_reference_filter")
        self.assertIsNone(result["objects"]["can"]["cavity_depth_m"]["value_m"])
        self.assertEqual(result["objects"]["can"]["cavity_depth_m"]["status"], "unknown")

    def test_duplicate_times_and_nonfinite_values_rejected(self):
        with self.assertRaises(ValueError):
            aggregate_dimensions([frame("p0", .1), frame("p0", .1)], "p0")
        with self.assertRaises(ValueError):
            aggregate_dimensions([frame("p0", float("nan"))], "p0")

    def test_cross_time_evidence_and_later_geometry_rejected(self):
        raw = frame("p1", .1)
        spec = {"objects": [{"id": "can", "scope": "reconstruct"}]}
        images = [{"observation_id": "p1_left"}]
        self.assertEqual(validate_frame(raw, spec, {"id": "p1"}, images, False), raw)
        changed = deepcopy(raw)
        changed["objects"][0]["dimensions"][0]["observation_ids"] = ["p0_left"]
        with self.assertRaisesRegex(ValueError, "Cross-time"):
            validate_frame(changed, spec, {"id": "p1"}, images, False)
        changed = deepcopy(raw)
        changed["initial_geometry"] = {"schema_version": "ar2s.astra63.direct_metric_prediction.v2",
            "objects": [], "pixel_depths": [], "support_plane_normal_world": None,
            "support_plane_offset_m": None, "assumptions": [], "limitations": []}
        with self.assertRaisesRegex(ValueError, "Later time"):
            validate_frame(changed, spec, {"id": "p1"}, images, False)


if __name__ == "__main__":
    unittest.main()
