"""Appearance evidence must not turn transparency or other times into color data."""
from copy import deepcopy
import unittest

import numpy as np

from ar2s.astra63.appearance import linear_to_srgb, prepare_masks, reuse_measurement_regions, srgb_to_linear, validate_material_plan
from ar2s.astra63.measurement_geometry import polygon_mask


def fixture():
    images = [{"observation_id": "ext1_0", "width": 100, "height": 80}]
    regions = {"schema_version": "ar2s.astra63.color_regions.v1", "limitations": [], "regions": [
        {"observation_id": "ext1_0", "object_id": name, "surface_kind": kind,
         "polygons": [[[10., 10.], [70., 10.], [70., 60.], [10., 60.]]],
         "exclusion_polygons": [[[30., 30.], [40., 30.], [40., 40.], [30., 40.]]], "explanation": "test"}
        for name, kind in [("can", "opaque"), ("bowl", "transparent_or_specular")]]}
    return images, regions


class AppearanceTests(unittest.TestCase):
    def test_translucent_materials_require_explicit_valid_assumptions(self):
        raw = {"schema_version": "ar2s.astra63.appearance_materials.v1", "limitations": [], "objects": [
            {"object_id": "bowl", "mode": "tinted_transmission", "base_color_linear_rgb": [.8, .8, .8],
             "transmission_weight": .65, "roughness": .3, "ior": 1.47,
             "source": "modeling_assumption", "explanation": "initial assumed tint"}]}
        self.assertEqual(validate_material_plan(raw, ["bowl"]), raw)
        for key, value in (("object_id", "unknown"), ("ior", .5), ("transmission_weight", float('nan')),
                           ("base_color_linear_rgb", [1.5, 0, 0]), ("source", "measured")):
            bad = deepcopy(raw); bad["objects"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_material_plan(bad, ["bowl"])

    def test_m3_mask_reuse_preserves_full_silhouette_and_source_erosion(self):
        images, raw = fixture()
        images[0].update(eye="left", sha256="abc", camera_role="ext1", frame_index=0,
                         timing={"capture_ms": 123}, pixel_transform_from_M1_eye=np.eye(3).tolist())
        spec = {"objects": [{"id": name, "scope": "reconstruct"} for name in ("can", "bowl")]}
        source = {"schema_version": "ar2s.astra63.measurement_regions.v1", "limitations": [], "regions": [
            {k: v for k, v in r.items() if k != "exclusion_polygons"} | {"visibility": "visible", "uncertainties": []}
            for r in raw["regions"]]}
        converted = reuse_measurement_regions(source, images, images, spec)
        _, masks = prepare_masks(converted, images, ["can", "bowl"], erosion=3)
        np.testing.assert_array_equal(masks[("ext1_0", "can")],
                                      polygon_mask(source["regions"][0]["polygons"], (100, 80), erosion=3))
        self.assertFalse(masks[("ext1_0", "bowl")].any())
        for field, change in (("sha256", "different"), ("frame_index", 1), ("eye", "right"),
                              ("timing", {"capture_ms": 124}), ("pixel_transform_from_M1_eye", [])):
            bad = deepcopy(images); bad[0][field] = change
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "source.*image"):
                reuse_measurement_regions(source, bad, images, spec)

    def test_transparency_exclusions_and_border_are_not_used_as_color_evidence(self):
        images, raw = fixture()
        _, masks = prepare_masks(raw, images, ["can", "bowl"])
        self.assertTrue(masks[("ext1_0", "can")][20, 20])
        self.assertFalse(masks[("ext1_0", "can")][35, 35])
        self.assertFalse(masks[("ext1_0", "can")][10, 10])
        self.assertFalse(masks[("ext1_0", "bowl")].any())

    def test_duplicate_or_later_color_evidence_rejected(self):
        images, raw = fixture()
        bad = deepcopy(raw); bad["regions"][0]["observation_id"] = "ext1_040"
        with self.assertRaisesRegex(ValueError, "identity/time"):
            prepare_masks(bad, images, ["can", "bowl"])
        bad = deepcopy(raw); bad["regions"].append(deepcopy(bad["regions"][0]))
        with self.assertRaisesRegex(ValueError, "identity/time"):
            prepare_masks(bad, images, ["can", "bowl"])

    def test_image_srgb_is_converted_to_linear_shader_values_and_back(self):
        values = np.array([0., .02, .1, .5, 1.])
        self.assertAlmostEqual(float(srgb_to_linear(.5)), .21404114048223255)
        np.testing.assert_allclose(linear_to_srgb(srgb_to_linear(values)), values, atol=1e-12)


if __name__ == "__main__":
    unittest.main()
