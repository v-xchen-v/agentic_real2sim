"""A clean checkout can restore M3 caches without a model call or full archive."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import cv2

from ar2s.astra63.restore_measurements import restore
from ar2s.astra63.scene_spec import sha256


SAMPLE = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl/cp1_m3_measurements"


def copy_checkout(root):
    target = root / "cp1_m3_measurements"
    target.mkdir()
    shutil.copyfile(SAMPLE / "SHA256SUMS", target / "SHA256SUMS")
    for line in (SAMPLE / "SHA256SUMS").read_text().splitlines():
        _, name = line.split("  ", 1)
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SAMPLE / name, destination)
    for name in ("prepared_episode", "source_data", "cp1_m1_observations", "cp1_m2_scene_spec"):
        (root / name).symlink_to(SAMPLE.parent / name, target_is_directory=True)
    return target


class RestoreMeasurementsTests(unittest.TestCase):
    def test_clean_checkout_restores_original_bytes_without_network_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            target = copy_checkout(Path(temp))
            self.assertFalse((target / "full").exists())
            self.assertFalse((target / "pair_000/prediction.json").exists())
            self.assertFalse(list(target.glob("pair_*/*_api.jpg")))
            original_fixture = (target / "measurements.json").read_bytes()
            with patch("requests.Session.request", side_effect=AssertionError("Network forbidden")), \
                 patch("ar2s.astra63.dimension_consensus.request_json", side_effect=AssertionError("Model forbidden")):
                result = restore(target)
                again = restore(target)
            self.assertEqual(result["model_calls"], 0)
            self.assertEqual(len(result["created_files"]), 75)
            self.assertEqual(len(result["verified_artifacts"]), 76)
            self.assertEqual(again["created_files"], [])
            self.assertEqual((target / "measurements.json").read_bytes(), original_fixture)
            historical = json.loads((target / "reference_provenance.json").read_text())["original_run_sha256"]
            for name in ["dimension_aggregation.json", "summary.md", "validation.json", "pair_000/prediction.json"]:
                self.assertEqual(sha256(target / name), historical[name])

    def test_modified_evidence_fails_before_restoring_any_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            target = copy_checkout(Path(temp))
            response = target / "pair_000/model_call/response.json"
            response.write_text(response.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                restore(target)
            self.assertFalse((target / "full").exists())
            self.assertFalse((target / "dimension_aggregation.json").exists())

    def test_different_jpeg_encoding_is_rejected_without_publishing(self):
        original_imwrite = cv2.imwrite

        def altered_encoding(path, *args, **kwargs):
            ok = original_imwrite(path, *args, **kwargs)
            if str(path).endswith("_api.jpg"):
                with open(path, "ab") as stream:
                    stream.write(b"different encoder")
            return ok

        with tempfile.TemporaryDirectory() as temp:
            target = copy_checkout(Path(temp))
            with patch("cv2.imwrite", side_effect=altered_encoding):
                with self.assertRaisesRegex(ValueError, "JPEG differs"):
                    restore(target)
            self.assertFalse((target / "full").exists())
            self.assertFalse((target / "pair_000/prediction.json").exists())


if __name__ == "__main__":
    unittest.main()
