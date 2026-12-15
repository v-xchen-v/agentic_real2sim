"""Restore ignored CP1-M3 sample artifacts from saved responses and videos, offline."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import cv2

from .astra_client import write_json
from .dimension_consensus import aggregate_dimensions, build_consensus_outputs, validate_frame
from .measurements import extract_initial_frames, load_inputs
from .scene_spec import require, sha256


def read_json(path: Path):
    return json.loads(path.read_text())


def local_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    require(path.is_relative_to(root) and path != root, "Artifact path escapes sample")
    return path


def restore(sample: Path) -> dict:
    """Verify historical hashes before publishing any missing generated files.

    Does not read derived predictions, images or aggregates as inputs. Existing
    files must match; never overwrites a changed fixture or historical response.
    """
    sample = sample.resolve()
    require(sample.is_dir(), "Missing M3 sample directory")
    for row in (sample / "SHA256SUMS").read_text().splitlines():
        expected, name = row.split("  ", 1)
        path = local_path(sample, name)
        require(path.is_file() and sha256(path) == expected, f"Tracked sample checksum mismatch: {name}")
    inputs = read_json(sample / "inputs.json")
    paths = []
    for item in inputs["files"]:
        path = (sample / item["path"]).resolve()
        require(path.is_file() and sha256(path) == item["sha256"], f"Sample input checksum mismatch: {path.name}")
        paths.append(path)
    scenes = [p for p in paths if p.name == "scene_spec.json"]
    calibrations = [p for p in paths if p.name == "rectified_stereo.json"]
    require(len(scenes) == len(calibrations) == 1, "Expected one SceneSpec and stereo calibration")
    spec, bundle, _ = load_inputs(scenes[0], calibrations[0])
    run = read_json(sample / "run.json")
    require(run["success"] and run["method"] == "astra_direct_consensus", "Only completed consensus samples can be restored")
    pair_ids = run["completed_pairs"]
    require(len(pair_ids) == run["planned_calls"] and len(pair_ids) == len(set(pair_ids)), "Incomplete or duplicate time groups")
    pairs = {p["id"]: p for p in bundle["selected_pairs"]}
    require(set(pair_ids) <= pairs.keys() and spec["target"]["pair_id"] in pair_ids, "Invalid source time groups")
    sources = {i["observation_id"]: i for i in bundle["images"]}
    historical = read_json(sample / "reference_provenance.json")["original_run_sha256"]
    frames, verified = [], {}

    # Stage outside the sample so failed decoding/checks never publish partial caches.
    with tempfile.TemporaryDirectory(prefix="cp1-m3-restore-") as temporary:
        staging = Path(temporary)

        def verify_generated(relative: str, historical_name: str):
            path = staging / relative
            require(historical_name in historical, f"Missing historical hash: {historical_name}")
            digest = sha256(path)
            require(digest == historical[historical_name],
                    f"Restoration differs from recorded artifact: {historical_name}; check code/decoder/encoder versions")
            verified[relative] = digest

        for pair_id in pair_ids:
            require(Path(pair_id).name == pair_id, "Invalid pair directory")
            directory = sample / pair_id
            response = read_json(directory / "model_call/response.json")
            require(response["success"] and response["status"] == "completed" and response["model"] == run["model"],
                    f"Invalid saved response: {pair_id}")
            require(sha256(directory / "model_call/response.json") == historical[f"{pair_id}/model_call/response.json"],
                    f"Response differs from original run: {pair_id}")
            images = read_json(directory / "image_inputs.json")
            raw = json.loads(response["text"])
            pair = pairs[pair_id]
            frame = validate_frame(raw, spec, pair, images, pair_id == spec["target"]["pair_id"])
            frames.append(frame)
            prediction_dir = staging / pair_id
            prediction_dir.mkdir()
            write_json(prediction_dir / "prediction.json", raw)
            verify_generated(f"{pair_id}/prediction.json", f"{pair_id}/prediction.json")

            png_dir = staging / "full" / pair_id
            png_dir.mkdir(parents=True)
            extraction = {"target": {"initial_frames": [sources[oid] for oid in pair["observation_ids"]]}}
            decoded = extract_initial_frames(extraction, bundle, png_dir)
            recorded = {(i["observation_id"], i["eye"]): i for i in images}
            require(len(recorded) == len(images) == len(decoded), "Image index coverage mismatch")
            for image in decoded:
                original = recorded[(image["observation_id"], image["eye"])]
                require(all(image[k] == original[k] for k in
                            ("camera_role", "frame_index", "timing", "width", "height", "sha256")),
                        "Decoded PNG differs from recorded metadata/pixels; check decoder version")
                relative = f"full/{pair_id}/{image['path']}"
                require(local_path(sample, relative) == local_path(sample, f"{pair_id}/{original['path']}"),
                        "Unexpected source PNG location")
                verify_generated(relative, f"{pair_id}/{image['path']}")

            sent = read_json(directory / "sent_images.json")
            require(len(sent) == len(decoded) and {(i["observation_id"], i["eye"]) for i in sent} == set(recorded),
                    "Sent image coverage mismatch")
            request = read_json(directory / "model_call/request.json")
            require(request["model"] == run["model"], "Recorded request model mismatch")
            request_images = [part["image_url"] for message in request["input"] for part in message["content"]
                              if part["type"] == "input_image"]
            require(len(request_images) == len(sent), "Recorded request image count mismatch")
            for image, requested in zip(sent, request_images):
                original = recorded[(image["observation_id"], image["eye"])]
                require(image["encoding"] == "JPEG quality 90; no crop/resize", "Unsupported JPEG recipe")
                require(image["source_png_sha256"] == original["sha256"], "JPEG source identity mismatch")
                source_png = png_dir / Path(original["path"]).name
                name = image["path"]
                require(Path(name).name == name and name.endswith("_api.jpg"), "Unexpected JPEG path")
                jpeg = prediction_dir / name
                require(cv2.imwrite(str(jpeg), cv2.imread(str(source_png)), [cv2.IMWRITE_JPEG_QUALITY, 90]),
                        "JPEG restoration failed")
                require(sha256(jpeg) == image["sha256"] == requested["sha256"]
                        and jpeg.stat().st_size == requested["bytes"],
                        "JPEG differs from actual API input; use a matching OpenCV/JPEG encoder")
                verify_generated(f"{pair_id}/{name}", f"{pair_id}/{name}")

        aggregation = aggregate_dimensions(frames, spec["target"]["pair_id"])
        result, summary = build_consensus_outputs(spec, frames, aggregation)
        for name, value in (("dimension_aggregation.json", aggregation), ("measurements.json", result),
                            ("validation.json", result["validation"])):
            write_json(staging / name, value)
            verify_generated(name, name)
        (staging / "summary.md").write_text(summary)
        verify_generated("summary.md", "summary.md")

        # Check all destinations before writing any; the tracked M4 fixture must match too.
        for relative, digest in verified.items():
            destination = local_path(sample, relative)
            require(not destination.exists() or destination.is_file() and sha256(destination) == digest,
                    f"Existing artifact differs; refusing to overwrite: {relative}")
        created = []
        for relative in verified:
            destination = local_path(sample, relative)
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(staging / relative, destination)
                created.append(relative)

    report = {"schema_version": "ar2s.astra63.offline_restoration.v1", "success": True,
              "model_calls": 0, "time_groups": len(frames), "opencv_version": cv2.__version__,
              "opencv_build_sha256": hashlib.sha256(cv2.getBuildInformation().encode()).hexdigest(),
              "verified_artifacts": verified, "created_files": created,
              "downstream_measurements_match_recorded_fixture": True}
    write_json(sample / "restoration.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=Path("samples/droid_one_rpl/cp1_m3_measurements"))
    args = parser.parse_args()
    try:
        report = restore(args.sample)
    except (ValueError, KeyError, OSError) as exc:
        print(f"Offline restoration failed: {exc}")
        return 1
    print(f"Restored {len(report['created_files'])} missing files; verified {len(report['verified_artifacts'])} artifacts; 0 model calls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
