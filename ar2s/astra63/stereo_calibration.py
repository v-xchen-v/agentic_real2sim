"""Read both rectified eye calibrations with the original SVOReader settings.

Optional preparation command; only this command needs the ZED SDK. It does not
change the frozen M1 bundle, source calibration, or original exporter.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile

import numpy as np

from .astra_client import write_json
from .scene_spec import checked_file, load_bundle, require, sha256


def export(source: Path, observations: Path, output: Path) -> dict:
    source, output = source.resolve(), output.resolve()
    require(not output.exists(), "Choose a new calibration output file")
    bundle = load_bundle(observations)
    require(not any(output.is_relative_to(Path(p)) for p in
                    (str(source), bundle["input_root"], bundle["sample_root"])), "Input is read-only")
    manifest_path = source / "source_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    require(manifest["uuid"] == bundle["episode"]["uuid"], "Source episode mismatch")
    files = {item["path"]: checked_file(source, item) for item in manifest["files"]}
    # Import only here so the measurement pipeline runs without the SDK.
    import pyzed.sl as sl
    from scripts.svo_reader import SVOReader

    cameras = {}
    old_calib = os.environ.get("ZED_CALIB_DIR")
    with tempfile.TemporaryDirectory(prefix="ar2s-m3-calibration-") as temp:
        for role, camera in bundle["cameras"].items():
            serial = camera["serial"]
            conf = next(p for p in files.values() if p.name == f"SN{serial}.conf")
            shutil.copyfile(conf, Path(temp) / conf.name)
        try:
            os.environ["ZED_CALIB_DIR"] = temp
            for role, camera in bundle["cameras"].items():
                serial = camera["serial"]
                svo = next(p for p in files.values() if p.name == f"{serial}.svo")
                reader = SVOReader(str(svo), serial)
                try:
                    config = reader._cam.get_camera_information().camera_configuration
                    calibration = config.calibration_parameters
                    eyes = {}
                    for eye in ("left", "right"):
                        c = getattr(calibration, eye + "_cam")
                        eyes[eye] = {"K": [[c.fx, 0, c.cx], [0, c.fy, c.cy], [0, 0, 1]],
                                     "distortion": list(c.disto),
                                     "image_size": [c.image_size.width, c.image_size.height]}
                    baseline = abs(calibration.get_camera_baseline()) / 1000
                    require(np.allclose(eyes["left"]["K"], camera["K_left"], atol=1e-4, rtol=0),
                            "SDK left K does not match the exported images")
                    require(np.isclose(baseline, camera["baseline_m"], atol=1e-8, rtol=0), "Baseline mismatch")
                    require(eyes["left"]["image_size"] == camera["eye_size"], "Resolution mismatch")
                    cameras[role] = {"serial": serial, "left": eyes["left"], "right": eyes["right"],
                                     "baseline_m": baseline,
                                     "sdk_stereo_transform_mm": calibration.stereo_transform.m.tolist(),
                                     "source_video_sha256": sha256(Path(camera["source_video"]))}
                finally:
                    reader.disable_camera()
        finally:
            if old_calib is None:
                os.environ.pop("ZED_CALIB_DIR", None)
            else:
                os.environ["ZED_CALIB_DIR"] = old_calib
    # Detect accidental SDK/source mutations rather than rewriting the frozen files.
    for item in manifest["files"]:
        checked_file(source, item)
    result = {"schema_version": "ar2s.astra63.rectified_stereo.v1", "episode_uuid": manifest["uuid"],
              "sdk_version": sl.Camera.get_sdk_version(),
              "rectification": "Original SVOReader with DEPTH_MODE.NONE; calibration_parameters (rectified), VIEW.LEFT/RIGHT",
              "reader_sha256": sha256(Path(__file__).parents[2] / "scripts/svo_reader.py"),
              "export_code_sha256": sha256(Path(__file__)),
              "source_manifest_sha256": sha256(manifest_path),
              "source_files": [{"path": os.path.relpath(p, output.parent), "sha256": sha256(p)} for p in files.values()],
              "cameras": cameras,
              "limitations": ["Does not establish exposure synchronization or world extrinsics accuracy",
                               "M3 must also check epipolar residuals in actual exported images"]}
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("samples/droid_one_rpl/source_data"))
    parser.add_argument("--observations", type=Path, default=Path("samples/droid_one_rpl/cp1_m1_observations"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    export(args.source, args.observations, args.output)
    print(f"Rectified stereo calibration saved: {args.output}")


if __name__ == "__main__":
    main()
