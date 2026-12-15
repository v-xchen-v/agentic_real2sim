"""M1: prepare timestamped, calibrated observations from a frozen DROID sample.

No model calls. All exported stereo frames become full-resolution eye PNGs;
selected time-matched left-eye previews form the proposed M2 image inputs.
Run with ``python -m ar2s.astra63.observations --help``.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import tempfile

import cv2
import h5py
import numpy as np


SCHEMA_VERSION = "ar2s.astra63.observations.v1"
ROLES = ("ext1", "ext2")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def verify_sample(sample: Path) -> dict:
    """Verify the frozen sample's checksum list, including its preparation record."""
    verified = {}
    for line in (sample / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        path = (sample / name).resolve()
        require(path.is_relative_to(sample) and path.is_file(), f"Invalid sample member: {name}")
        require(name not in verified, f"Duplicate checksum entry: {name}")
        require(sha256(path) == digest, f"Sample checksum mismatch: {name}")
        verified[name] = {"sha256": digest, "bytes": path.stat().st_size}
    require("preparation_provenance.json" in verified, "Preparation record must be checksummed")
    provenance = json.loads((sample / "preparation_provenance.json").read_text())
    for item in provenance["files"]:
        require(verified.get(item["name"]) == {"sha256": item["sha256"], "bytes": item["bytes"]},
                f"Conflicting preparation hash: {item['name']}")
    verified["SHA256SUMS"] = {"sha256": sha256(sample / "SHA256SUMS"),
                               "bytes": (sample / "SHA256SUMS").stat().st_size}
    return verified


def nearest_index(times: list[int], target: int) -> int:
    """Nearest timestamp; on an exact tie prefer the earlier frame."""
    pos = bisect_left(times, target)
    choices = [index for index in (pos - 1, pos) if 0 <= index < len(times)]
    return min(choices, key=lambda index: (abs(times[index] - target), index))


def select_frames(times: list[int], count: int, explicit: list[int] | None) -> list[int]:
    if explicit is not None:
        selected = sorted(set(explicit))
        require(bool(selected) and all(0 <= index < len(times) for index in selected),
                "Reference frame indices must be within the exported video")
        return selected
    require(count >= 2, "--num-frames must be at least 2 to include beginning and end")
    count = min(count, len(times))
    # Sample actual estimated-capture time, not constant-rate MP4 playback time.
    targets = [times[0] + round(i * (times[-1] - times[0]) / (count - 1))
               for i in range(count)] if count > 1 else [times[0]]
    return sorted({nearest_index(times, target) for target in targets})


def load_timestamps(path: Path, serial: str, h5: h5py.File, action_count: int) -> list[dict]:
    received = h5[f"observation/timestamp/cameras/{serial}_frame_received"][:]
    captured = h5[f"observation/timestamp/cameras/{serial}_estimated_capture"][:]
    control = h5["observation/timestamp/control/step_start"][:]
    require(all(len(values) == action_count for values in (received, captured, control)),
            f"{serial}: H5 timestamp/action lengths differ")
    rows = []
    with path.open(newline="") as stream:
        for item in csv.DictReader(stream):
            row = {key: (float(value) if key in ("video_time_seconds", "capture_relative_seconds")
                         else int(value)) for key, value in item.items()}
            require(row["frame_index"] == len(rows), f"{serial}: non-contiguous video frame indices")
            index = row["h5_row"]
            require(0 <= index < action_count, f"{serial}: H5 row out of range")
            for name, values in (("h5_frame_received_ms", received),
                                 ("h5_estimated_capture_ms", captured),
                                 ("control_step_start_ms", control)):
                require(row[name] == int(values[index]), f"{serial}: CSV/H5 mismatch for {name}")
            residual_ms = (row["svo_timestamp_ns"] - row["h5_frame_received_ms"] * 1_000_000) / 1e6
            require(abs(residual_ms) < 1.1, f"{serial}: SVO/received timestamp mismatch")
            if rows:
                require(all(row[key] > rows[-1][key] for key in (
                    "svo_timestamp_ns", "h5_estimated_capture_ms", "h5_row")),
                    f"{serial}: timestamps or H5 rows are not strictly increasing")
            rows.append(row)
    require(bool(rows), f"{serial}: empty timestamps")
    for row in rows:
        expected = (row["h5_estimated_capture_ms"] - rows[0]["h5_estimated_capture_ms"]) / 1000
        require(math.isclose(row["capture_relative_seconds"], expected, abs_tol=1e-8),
                f"{serial}: capture_relative_seconds must match H5 estimated_capture")
    return rows


def load_calibration(sample: Path, serial: str, cameras: dict) -> dict:
    lines = (sample / f"{serial}-stereo.K.txt").read_text().splitlines()
    require(len(lines) == 2, f"{serial}: expected K and baseline on two lines")
    K = np.asarray([float(value) for value in lines[0].split()]).reshape(3, 3)
    baseline = float(lines[1])
    require(np.isfinite(K).all() and K[0, 0] > 0 and K[1, 1] > 0
            and np.allclose(K[2], [0, 0, 1]) and math.isfinite(baseline) and baseline > 0,
            f"{serial}: invalid intrinsics or baseline")
    entry = cameras[serial]
    key = next((name for name in ("refined_extrinsics", "optimized_extrinsics", "vggt_extrinsics")
                if name in entry), None)
    require(key is not None, f"{serial}: missing camera extrinsics")
    T = np.asarray(entry[key], dtype=float)
    require(T.shape == (4, 4) and np.isfinite(T).all(), f"{serial}: invalid extrinsics shape/values")
    require(np.allclose(T[3], [0, 0, 0, 1])
            and np.allclose(T[:3, :3].T @ T[:3, :3], np.eye(3), atol=1e-4)
            and np.isclose(np.linalg.det(T[:3, :3]), 1, atol=1e-4),
            f"{serial}: extrinsics are not a rigid transform")
    return {"K_left": K.tolist(), "baseline_m": baseline,
            "T_left_camera_from_world": T.tolist(), "extrinsics_source_field": key,
            "K_right": None, "right_calibration_note": "Not supplied by prepared K.txt; not inferred from left K",
            "camera_axes": "OpenCV: x right, y down, z forward; translation in metres",
            "extrinsics_quality": "source calibration retained; projection accuracy not yet verified"}


def image_record(root: Path, path: Path, image: np.ndarray) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    require(cv2.imwrite(str(path), image), f"Could not write image: {path.name}")
    return {"path": path.relative_to(root).as_posix(), "sha256": sha256(path),
            "width": int(image.shape[1]), "height": int(image.shape[0])}


def preview_geometry(width: int, height: int, preview_width: int, K: list) -> tuple[int, int, np.ndarray, np.ndarray]:
    out_width = min(width, preview_width)
    out_height = max(1, round(height * out_width / width))
    sx, sy = out_width / width, out_height / height
    # Pixel-centre mapping used by OpenCV resize: u'=(u+0.5)*sx-0.5.
    A = np.array([[sx, 0, (sx - 1) / 2], [0, sy, (sy - 1) / 2], [0, 0, 1]])
    return out_width, out_height, A, A @ np.asarray(K)


def export_camera(sample: Path, root: Path, role: str, serial: str, rows: list[dict],
                  calibration: dict, selected: set[int], preview_width: int,
                  origin_ms: int, origin_svo_ns: int) -> tuple[dict, list[dict], dict[int, dict]]:
    cap = cv2.VideoCapture(str(sample / f"{serial}-stereo.mp4"))
    require(cap.isOpened(), f"{role}: cannot open video")
    observations, previews = [], {}
    shape = None
    fps = cap.get(cv2.CAP_PROP_FPS)
    require(math.isfinite(fps) and fps > 0, f"{role}: invalid nominal FPS")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            index = len(observations)
            require(index < len(rows), f"{role}: video has more frames than the timestamp CSV")
            height, width = frame.shape[:2]
            require(width % 2 == 0, f"{role}: odd side-by-side video width")
            require(shape is None or shape == frame.shape, f"{role}: changing video resolution")
            shape = frame.shape
            eye_width = width // 2
            row = rows[index]
            require(math.isclose(row["video_time_seconds"], index / fps, abs_tol=1e-6),
                    f"{role}: CSV playback time disagrees with video FPS")
            observation = {"id": f"{role}_{index:06d}", "camera_role": role, "serial": serial,
                           "frame_index": index, "h5_row": row["h5_row"],
                           "timing": {"video_time_seconds": row["video_time_seconds"],
                                      "estimated_capture_ms": row["h5_estimated_capture_ms"],
                                      "estimated_capture_relative_seconds": (row["h5_estimated_capture_ms"] - origin_ms) / 1000,
                                      "estimated_capture_camera_relative_seconds": row["capture_relative_seconds"],
                                      "svo_timestamp_ns": str(row["svo_timestamp_ns"]),
                                      "svo_relative_seconds": (row["svo_timestamp_ns"] - origin_svo_ns) / 1e9,
                                      "frame_received_ms": row["h5_frame_received_ms"],
                                      "control_step_start_ms": row["control_step_start_ms"]}}
            for eye, offset in (("left", 0), ("right", eye_width)):
                observation[eye] = image_record(root, root / "frames" / role / eye / f"frame_{index:06d}.png",
                                                 frame[:, offset:offset + eye_width])
            observations.append(observation)
            if index in selected:
                pw, ph, A, K_preview = preview_geometry(eye_width, height, preview_width, calibration["K_left"])
                preview = cv2.resize(frame[:, :eye_width], (pw, ph), interpolation=cv2.INTER_AREA)
                record = image_record(root, root / "previews" / f"{role}_{index:06d}_left.jpg", preview)
                record.update({"observation_id": observation["id"], "eye": "left",
                               "label": f"{role} / {serial} / left / frame {index} / estimated capture t={(row['h5_estimated_capture_ms'] - origin_ms) / 1000:.3f}s",
                               "pixel_transform_preview_from_full_eye": A.tolist(),
                               "pixel_transform_full_eye_from_preview": np.linalg.inv(A).tolist(),
                               "K_preview": K_preview.tolist()})
                previews[index] = record
    finally:
        cap.release()
    require(len(observations) == len(rows), f"{role}: decoded {len(observations)} frames, expected {len(rows)}")
    height, width = shape[:2]
    calibration.update({"serial": serial, "source_video": f"{serial}-stereo.mp4",
                        "side_by_side_size": [width, height], "eye_size": [width // 2, height],
                        "decoded_frames": len(observations), "nominal_fps": fps,
                        "pixel_transform_sbs_from_eye": {
                            "left": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                            "right": [[1, 0, width // 2], [0, 1, 0], [0, 0, 1]]}})
    return calibration, observations, previews


def build_observations(sample: Path, output: Path, *, num_frames: int = 8,
                       reference_frames: list[int] | None = None,
                       reference_camera: str = "ext1", preview_width: int = 640) -> dict:
    sample, output = sample.resolve(), output.resolve()
    require(reference_camera in ROLES, "Reference camera must be ext1 or ext2")
    require(preview_width >= 64, "Preview width must be at least 64")
    require(not output.exists(), f"Output already exists: {output}; choose a new run directory")
    require(not output.is_relative_to(sample), "Output must not be inside the read-only sample")
    verified = verify_sample(sample)
    metadata_files = list(sample.glob("metadata_*.json"))
    camera_files = list(sample.glob("*_cameras.json"))
    require(len(metadata_files) == len(camera_files) == 1, "Expected one metadata and one camera JSON")
    metadata = json.loads(metadata_files[0].read_text())
    cameras = json.loads(camera_files[0].read_text())
    require(metadata["uuid"] == cameras["uuid"], "Metadata/camera episode identity mismatch")
    serials = {role: str(metadata[f"{role}_cam_serial"]) for role in ROLES}
    require(len(set(serials.values())) == 2, "External cameras must have distinct serials")
    required = [metadata_files[0].name, camera_files[0].name, "trajectory.h5"]
    required += [f"{serial}{suffix}" for serial in serials.values()
                 for suffix in ("-stereo.mp4", "-stereo.K.txt", "-timestamps.csv")]
    require(all(name in verified for name in required), "All consumed inputs must be checksummed")
    with h5py.File(sample / "trajectory.h5", "r") as h5:
        action_count = len(h5["action/joint_position"])
        require(action_count == metadata["trajectory_length"], "H5/metadata action length mismatch")
        timestamps = {role: load_timestamps(sample / f"{serial}-timestamps.csv", serial, h5, action_count)
                      for role, serial in serials.items()}
    calibrations = {role: load_calibration(sample, serial, cameras) for role, serial in serials.items()}
    times = {role: [row["h5_estimated_capture_ms"] for row in rows] for role, rows in timestamps.items()}
    chosen = select_frames(times[reference_camera], num_frames, reference_frames)
    matches = [{role: (index if role == reference_camera else nearest_index(times[role], times[reference_camera][index]))
                for role in ROLES} for index in chosen]
    origin_ms = times[reference_camera][0]
    origin_svo_ns = timestamps[reference_camera][0]["svo_timestamp_ns"]
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".m1-", dir=output.parent))
    try:
        all_observations, preview_maps = [], {}
        for role, serial in serials.items():
            selected = {match[role] for match in matches}
            calibration, observations, previews = export_camera(
                sample, staging, role, serial, timestamps[role], calibrations[role],
                selected, preview_width, origin_ms, origin_svo_ns)
            calibrations[role], preview_maps[role] = calibration, previews
            all_observations.extend(observations)
            print(f"{role}: {len(observations)} stereo frames -> {2 * len(observations)} eye PNGs", flush=True)
        groups, model_images, sheet_rows = [], [], []
        for group_index, match in enumerate(matches):
            a, b = (timestamps[role][match[role]] for role in ROLES)
            group = {"id": f"pair_{group_index:03d}",
                     "reference_observation_id": f"{reference_camera}_{match[reference_camera]:06d}",
                     "observation_ids": [f"{role}_{match[role]:06d}" for role in ROLES],
                     "ext2_minus_ext1_estimated_capture_ms": b["h5_estimated_capture_ms"] - a["h5_estimated_capture_ms"],
                     "ext2_minus_ext1_svo_ms": (b["svo_timestamp_ns"] - a["svo_timestamp_ns"]) / 1e6}
            groups.append(group)
            tiles = []
            for role in ROLES:
                preview = preview_maps[role][match[role]]
                model_images.append({"pair_id": group["id"], **preview})
                tile = cv2.imread(str(staging / preview["path"]))
                tile = cv2.copyMakeBorder(tile, 54, 0, 0, 0, cv2.BORDER_CONSTANT)
                cv2.putText(tile, f"{role} {serials[role]} frame {match[role]}", (8, 20),
                            cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
                t = (timestamps[role][match[role]]["h5_estimated_capture_ms"] - origin_ms) / 1000
                cv2.putText(tile, f"estimated capture t={t:.3f}s; pair delta={group['ext2_minus_ext1_estimated_capture_ms']}ms", (8, 42),
                            cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
                tiles.append(tile)
            # Pad rather than distort when camera resolutions/aspect ratios differ.
            max_height = max(tile.shape[0] for tile in tiles)
            sheet_rows.append(np.concatenate([cv2.copyMakeBorder(tile, 0, max_height - tile.shape[0],
                                                                0, 0, cv2.BORDER_CONSTANT) for tile in tiles], axis=1))
        sheet = image_record(staging, staging / "contact_sheet.jpg", np.concatenate(sheet_rows, axis=0))
        missing = {role: sorted(set(range(action_count)) - {row["h5_row"] for row in rows})
                   for role, rows in timestamps.items()}
        warnings = ["MP4 playback time differs from capture time; use explicit timing fields.",
                    "Cross-camera matches are nearest estimated timestamps, not simultaneous exposures.",
                    "Frame zero is only an initial-state candidate; semantics, occlusion and projection accuracy remain unverified.",
                    "Right-eye K/extrinsics are not present in the prepared sample and are not fabricated."]
        if any(missing.values()):
            warnings.append("Some action rows have no exported image; actions are not trimmed and images are not padded.")
        bundle = {"schema_version": SCHEMA_VERSION, "created_at": datetime.now(timezone.utc).isoformat(),
                  "episode": {"uuid": metadata["uuid"], "task": metadata["current_task"],
                              "success_from_metadata": metadata["success"], "action_rows": action_count},
                  "source": {"sample_root_relative_to_bundle": os.path.relpath(sample, output),
                             "files": verified},
                  "software": {"python": platform.python_version(), "opencv": cv2.__version__,
                               "numpy": np.__version__, "h5py": h5py.__version__},
                  "time_basis": {"matching": "H5 estimated_capture_ms; same epoch, nearest timestamp, earlier on ties",
                                 "relative_origin_camera": reference_camera, "estimated_capture_origin_ms": origin_ms,
                                 "svo_origin_ns": str(origin_svo_ns),
                                 "ns_encoding": "decimal strings to avoid JSON consumer integer precision loss",
                                 "exposure_time_accuracy": "estimated; exact exposure synchronization not established"},
                  "selection": {"strategy": "explicit_reference_frames" if reference_frames is not None else "uniform_estimated_capture_time",
                                "reference_camera": reference_camera, "reference_frames": chosen,
                                "requested_num_frames": None if reference_frames is not None else num_frames,
                                "preview_width_limit": preview_width},
                  "cameras": calibrations, "observations": all_observations,
                  "selected_pairs": groups, "contact_sheet": sheet,
                  "validation": {"source_checksums": "passed", "full_video_decode": "passed",
                                 "timestamp_h5_agreement": "passed", "calibration_matrix_checks": "passed",
                                 "action_rows_without_images": missing,
                                 "semantic_review": "pending", "calibration_projection_review": "pending"},
                  "warnings": warnings, "model_called": False}
        write_json(staging / "model_inputs.json", {
            "schema_version": SCHEMA_VERSION, "episode_uuid": metadata["uuid"],
            "task_description": metadata["current_task"], "observation_manifest": "observations.json",
            "status": "proposed_inputs_not_sent_to_model", "images": model_images,
            "guidance": "Labels use estimated capture time, not video playback. Later frames show shape/motion; do not combine their positions into the initial scene.",
        })
        write_json(staging / "observations.json", bundle)
        # Publish only a complete bundle. Never overwrite another run or source data.
        require(not output.exists(), f"Output was created by another process: {output}")
        staging.rename(output)
    except BaseException:
        shutil.rmtree(staging)
        raise
    return bundle


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=Path("samples/droid_one_rpl/prepared_episode"))
    parser.add_argument("--output", type=Path, required=True, help="New directory; existing runs are never overwritten")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--num-frames", type=int, default=8, help="Number of reference-camera times for M2 (default 8)")
    selection.add_argument("--frames", type=int, nargs="+", help="Explicit reference-camera frame indices")
    parser.add_argument("--reference-camera", choices=ROLES, default="ext1")
    parser.add_argument("--preview-width", type=int, default=640)
    args = parser.parse_args()
    bundle = build_observations(args.sample, args.output, num_frames=args.num_frames,
                                reference_frames=args.frames, reference_camera=args.reference_camera,
                                preview_width=args.preview_width)
    print(f"M1 complete: {args.output / 'observations.json'}")
    print(f"{len(bundle['observations'])} stereo observations; {len(bundle['selected_pairs'])} selected pairs; no model calls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
