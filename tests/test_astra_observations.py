"""M1 tests with intentionally irregular and offset camera timestamps."""
import csv
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import h5py
import numpy as np

from ar2s.astra63.observations import (
    build_observations, nearest_index, preview_geometry, select_frames, sha256,
)


def freeze(sample):
    names = sorted(p.name for p in sample.iterdir()
                   if p.name not in ("SHA256SUMS", "preparation_provenance.json"))
    (sample / "preparation_provenance.json").write_text(json.dumps({
        "uuid": "test-episode", "files": [
            {"name": name, "bytes": (sample / name).stat().st_size, "sha256": sha256(sample / name)}
            for name in names]}))
    names.append("preparation_provenance.json")
    (sample / "SHA256SUMS").write_text("".join(f"{sha256(sample / name)}  {name}\n" for name in sorted(names)))


def make_sample(sample):
    sample.mkdir()
    (sample / "metadata_test.json").write_text(json.dumps({
        "uuid": "test-episode", "ext1_cam_serial": "100", "ext2_cam_serial": "200",
        "trajectory_length": 6, "current_task": "test", "success": True}))
    (sample / "test_cameras.json").write_text(json.dumps({
        "uuid": "test-episode", **{serial: {"refined_extrinsics": np.eye(4).tolist()}
                                    for serial in ("100", "200")}}))
    with h5py.File(sample / "trajectory.h5", "w") as h5:
        h5["action/joint_position"] = np.zeros((6, 7))
        h5["observation/timestamp/control/step_start"] = np.arange(6) * 100 + 1050
        for serial, times in (("100", [1000, 1010, 1100, 1200]), ("200", [1004, 1096, 1105, 1204])):
            h5[f"observation/timestamp/cameras/{serial}_estimated_capture"] = times + [1300, 1400]
            h5[f"observation/timestamp/cameras/{serial}_frame_received"] = [t + 41 for t in times + [1300, 1400]]
            with (sample / f"{serial}-timestamps.csv").open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["frame_index", "video_time_seconds", "capture_relative_seconds", "svo_timestamp_ns",
                                 "h5_row", "h5_frame_received_ms", "h5_estimated_capture_ms", "control_step_start_ms"])
                for i, t in enumerate(times):
                    writer.writerow([i, i / 60, (t - times[0]) / 1000, (t + 41) * 1_000_000 + 500_000,
                                     i, t + 41, t, 1050 + i * 100])
            (sample / f"{serial}-stereo.K.txt").write_text("50 0 32 0 50 24 0 0 1\n0.12\n")
            video = cv2.VideoWriter(str(sample / f"{serial}-stereo.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 60, (128, 48))
            if not video.isOpened():
                raise RuntimeError("Test requires OpenCV mp4v writer")
            for i in range(4):
                frame = np.zeros((48, 128, 3), dtype=np.uint8)
                frame[:, :64] = [20 + i * 30, 60, 200]
                frame[:, 64:] = [200, 30 + i * 20, 20]
                video.write(frame)
            video.release()
    freeze(sample)


class ObservationsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sample = self.root / "sample"
        make_sample(self.sample)

    def test_time_selection_and_pairing_are_not_frame_index_pairing(self):
        self.assertEqual(select_frames([1000, 1010, 1100, 1200], 3, None), [0, 2, 3])
        self.assertEqual(nearest_index([1000, 1100], 1050), 0)
        output = self.root / "output"
        before = {p.name: sha256(p) for p in self.sample.iterdir()}
        bundle = build_observations(self.sample, output, reference_frames=[0, 1, 2, 3])
        self.assertEqual(len(bundle["observations"]), 8)
        self.assertEqual(bundle["selected_pairs"][1]["observation_ids"], ["ext1_000001", "ext2_000000"])
        self.assertEqual(bundle["selected_pairs"][2]["observation_ids"], ["ext1_000002", "ext2_000001"])
        self.assertEqual(bundle["selected_pairs"][2]["ext2_minus_ext1_estimated_capture_ms"], -4)
        self.assertEqual(bundle["validation"]["action_rows_without_images"], {"ext1": [4, 5], "ext2": [4, 5]})
        self.assertFalse(bundle["model_called"])
        self.assertEqual(bundle["cameras"]["ext1"]["K_right"], None)
        self.assertEqual(before, {p.name: sha256(p) for p in self.sample.iterdir()})
        # PNG halves must equal the decoded source pixels, including channel order.
        for role, serial in (("ext1", "100"), ("ext2", "200")):
            video = cv2.VideoCapture(str(self.sample / f"{serial}-stereo.mp4"))
            try:
                for obs in (o for o in bundle["observations"] if o["camera_role"] == role):
                    ok, source = video.read()
                    self.assertTrue(ok)
                    for eye, offset in (("left", 0), ("right", 64)):
                        image = cv2.imread(str(output / obs[eye]["path"]))
                        np.testing.assert_array_equal(image, source[:, offset:offset + 64])
                        self.assertEqual(sha256(output / obs[eye]["path"]), obs[eye]["sha256"])
            finally:
                video.release()
        inputs = json.loads((output / "model_inputs.json").read_text())
        for image in inputs["images"]:
            self.assertTrue((output / image["path"]).is_file())
        with self.assertRaisesRegex(ValueError, "already exists"):
            build_observations(self.sample, output)

    def test_resize_projection_and_inverse_mapping(self):
        K = np.array([[525, 0, 648], [0, 525, 374], [0, 0, 1]])
        width, height, A, preview_K = preview_geometry(1280, 720, 640, K.tolist())
        self.assertEqual((width, height), (640, 360))
        point = np.array([.2, -.1, 2.])
        full = K @ point; full /= full[2]
        reduced = preview_K @ point; reduced /= reduced[2]
        np.testing.assert_allclose(reduced, A @ full)
        np.testing.assert_allclose(np.linalg.inv(A) @ reduced, full)
        np.testing.assert_allclose(A @ [0, 0, 1], [-.25, -.25, 1])

    def test_hash_corruption_rejected_before_output(self):
        with (self.sample / "100-stereo.mp4").open("ab") as stream:
            stream.write(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            build_observations(self.sample, self.root / "output")
        self.assertFalse((self.root / "output").exists())

    def test_csv_h5_disagreement_rejected_even_with_updated_hashes(self):
        path = self.sample / "100-timestamps.csv"
        text = path.read_text().replace("1041,1000,1050", "1041,1001,1050")
        path.write_text(text)
        freeze(self.sample)
        with self.assertRaisesRegex(ValueError, "CSV/H5 mismatch"):
            build_observations(self.sample, self.root / "output")

    def test_truncated_video_rejected_and_partial_output_removed(self):
        path = self.sample / "100-stereo.mp4"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 60, (128, 48))
        writer.write(np.zeros((48, 128, 3), dtype=np.uint8)); writer.release()
        freeze(self.sample)
        with self.assertRaisesRegex(ValueError, "decoded 1 frames, expected 4"):
            build_observations(self.sample, self.root / "output")
        self.assertFalse((self.root / "output").exists())
        self.assertEqual(list(self.root.glob(".m1-*")), [])

    def test_bad_extrinsics_rejected(self):
        path = self.sample / "test_cameras.json"
        data = json.loads(path.read_text()); data["100"]["refined_extrinsics"][0][0] = 2
        path.write_text(json.dumps(data)); freeze(self.sample)
        with self.assertRaisesRegex(ValueError, "not a rigid transform"):
            build_observations(self.sample, self.root / "output")


if __name__ == "__main__":
    unittest.main()
