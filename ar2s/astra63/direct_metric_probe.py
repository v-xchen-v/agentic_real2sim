"""Experiment: Astra directly predicts metric depth/dimensions from calibrated images.

No stereo/depth solver is run for the prediction. Previously computed SGBM values
are read only AFTER the response for comparison, never supplied to the model.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from pydantic import Field

from .astra_client import request_json, write_json
from .measurements import checksum_directory, load_inputs
from .scene_contract import Record
from .scene_spec import require, sha256


class DimensionPrediction(Record):
    object_id: str
    height_m: float | None
    outer_diameter_m: float | None
    inner_opening_diameter_m: float | None
    cavity_depth_m: float | None
    center_world_m: list[float] | None
    basis: Literal["stereo_correspondence_estimate", "calibrated_image_geometry_estimate", "appearance_prior", "unknown"]
    method_explanation: str
    uncertainty: str


class PixelPrediction(Record):
    probe_id: str
    z_camera_m: float | None
    plausible_range_m: list[float] | None
    estimated_disparity_px: float | None
    right_correspondence_xy_px: list[float] | None
    basis: Literal["stereo_correspondence_estimate", "calibrated_image_geometry_estimate", "appearance_prior", "unknown"]
    explanation: str


class DirectPrediction(Record):
    schema_version: Literal["ar2s.astra63.direct_metric_prediction.v1"]
    objects: list[DimensionPrediction]
    pixel_depths: list[PixelPrediction]
    support_plane_normal_world: list[float] | None
    support_plane_offset_m: float | None
    assumptions: list[str]
    limitations: list[str]


PROMPT = """Controlled CP1-M3 experiment: directly predict metric depth and object
dimensions from the supplied calibrated stereo images, with NO external tools.
Do your best to give quantitative estimates where the evidence allows; use null
when a quantity is unobservable. Separate inferred values from appearance priors.
Explain in Chinese. Return the provided JSON schema, no code/tool requests.

You receive BOTH rectified eyes from EACH of two cameras at the initial time,
their exact intrinsics, stereo baselines in metres, world-to-left-camera extrinsics,
and the M2 object descriptions. The two camera viewpoints are NOT the two eyes of
one stereo camera. Pixel coordinates use the original 1280x720 images, x right,
y down. z_camera_m means optical-axis depth Z, NOT Euclidean camera-to-point range.

For every labelled left-image probe pixel predict Z if possible. If you genuinely
locate a stereo correspondence, provide its right-image [x,y] and disparity xL-xR;
otherwise keep those fields null. Do not invent a correspondence merely to justify
a guessed depth. Z=fx*baseline/(disparity-(cx_left-cx_right)). You may reason with
this formula, but no calculation/vision tools will be executed on your behalf.
Report plausible ranges as subjective ranges, not statistical confidence intervals.

For each reconstruct object estimate height and outer diameter in metres, and for
the container inner opening diameter and cavity depth if supported. Center means
estimated object volume center in the supplied world frame (not a surface point).
Do not silently treat standard commercial can dimensions as measured truth; if
you rely on such a prior, label it appearance_prior and describe that limitation.
Hidden bottom/wall thickness/cavity geometry may be unknowable. Translucent pixels
may depict background, not the bowl surface: identify what your depth refers to.
If estimating the support plane, use n dot p_world + offset = 0, unit normal
pointing above the table. Null is preferable to unsupported numerical certainty.

Existing depth maps, point clouds, dimension measurements and earlier numeric
predictions are withheld. Probe pixel selection uses only previously saved image
regions, NOT the values/validity of any depth map. Do not claim independent accuracy.
"""


def select_probes(reference: Path, images: list[dict], spec: dict) -> list[dict]:
    probes = []
    for image in images:
        if image["eye"] != "left":
            continue
        for obj in spec["objects"]:
            if obj["scope"] not in {"reconstruct", "support_geometry"}:
                continue
            path = reference / f"{image['camera_role']}_{obj['id']}_mask.png"
            mask = cv2.imread(str(path), 0)
            require(mask is not None, "Missing region mask for probe selection")
            rows = np.flatnonzero(np.any(mask > 0, axis=1))
            if len(rows) == 0:
                continue
            for index, fraction in enumerate((.25, .5, .75)):
                y = int(rows[round((len(rows) - 1) * fraction)])
                columns = np.flatnonzero(mask[y] > 0)
                x = int(columns[len(columns) // 2])
                probes.append({"probe_id": f"{image['camera_role']}_{obj['id']}_{index}",
                               "observation_id": image["observation_id"], "camera_role": image["camera_role"],
                               "object_id": obj["id"], "left_xy_px": [x, y],
                               "selection": "row quartiles + median foreground column; no depth filtering"})
    return probes


def run(reference: Path, scene: Path, calibration: Path, output: Path, *, base_url: str,
        model: str, timeout: float) -> None:
    reference, output = reference.resolve(), output.resolve()
    require(not output.exists() and not output.is_relative_to(reference), "Choose a fresh isolated output")
    spec, bundle, stereo = load_inputs(scene, calibration)
    images = json.loads((reference / "image_inputs.json").read_text())
    require(len(images) == 4, "Expected two initial stereo pairs")
    for item in images:
        require(sha256(reference / item["path"]) == item["sha256"], "Image hash mismatch")
    probes = select_probes(reference, images, spec)
    context = {"episode_uuid": spec["episode"]["uuid"],
               "target": {k: spec["target"][k] for k in ("pair_id", "t_init_estimated_capture_ms")},
               "objects": [{k: obj[k] for k in ("id", "label", "scope", "initial_state_description")}
                           for obj in spec["objects"] if obj["scope"] in {"reconstruct", "support_geometry"}],
               "cameras": {role: {"rectified_stereo": stereo["cameras"][role],
                                   "T_left_camera_from_world": camera["T_left_camera_from_world"]}
                           for role, camera in bundle["cameras"].items()}, "probe_pixels": probes}
    content = [{"type": "input_text", "text": PROMPT + "\n" + json.dumps(context, ensure_ascii=False)}]
    for item in images:
        raw = (reference / item["path"]).read_bytes()
        content += [{"type": "input_text", "text": json.dumps(item)},
                    {"type": "input_image", "detail": "high",
                     "image_url": "data:image/png;base64," + base64.b64encode(raw).decode()}]
    output.mkdir(parents=True, exist_ok=False)
    run_report = {"experiment": "Astra direct metric prediction", "success": False, "model": model,
                  "max_output_tokens": 128000, "reasoning_effort_requested": None,
                  "solver_called_during_prediction": False, "depth_values_sent_to_model": False,
                  "code_sha256": sha256(Path(__file__)),
                  "source_inputs": [{"path": os.path.relpath(p.resolve(), output), "sha256": sha256(p)}
                                    for p in (scene, calibration, reference / "image_inputs.json", reference / "regions.json")]}
    try:
        write_json(output / "probe_inputs.json", {"context": context,
                   "images": [{**i, "path": os.path.relpath(reference / i["path"], output)} for i in images]})
        raw = request_json(base_url=base_url, model=model, content=content,
                           schema=DirectPrediction.model_json_schema(), schema_name="direct_metric_prediction",
                           output=output, timeout=timeout, max_output_tokens=128000)
        write_json(output / "prediction.json", raw)
        prediction = DirectPrediction.model_validate(raw).model_dump()
        expected = {o["id"] for o in spec["objects"] if o["scope"] == "reconstruct"}
        require({o["object_id"] for o in prediction["objects"]} == expected
                and len(prediction["objects"]) == len(expected), "Wrong predicted object IDs")
        answers = {p["probe_id"]: p for p in prediction["pixel_depths"]}
        require(len(answers) == len(probes) == len(prediction["pixel_depths"])
                and set(answers) == {p["probe_id"] for p in probes}, "Wrong probe IDs")
        # Only now open the precomputed depth maps, after the model response.
        comparisons = []
        for probe in probes:
            answer = answers[probe["probe_id"]]
            x, y = probe["left_xy_px"]
            with np.load(reference / f"{probe['camera_role']}_stereo.npz") as data:
                z = float(data["depth_m"][y, x])
            predicted = answer["z_camera_m"]
            if predicted is not None:
                require(np.isfinite(predicted) and predicted > 0, "Invalid predicted depth")
            c = stereo["cameras"][probe["camera_role"]]
            fx, baseline = c["left"]["K"][0][0], c["baseline_m"]
            offset = c["left"]["K"][0][2] - c["right"]["K"][0][2]
            disparity = answer["estimated_disparity_px"]
            formula_depth = fx * baseline / (disparity - offset) if disparity is not None and disparity > offset else None
            usable = np.isfinite(z) and predicted is not None
            comparisons.append({**probe, "predicted_z_m": predicted,
                "sgbm_z_m": z if np.isfinite(z) else None,
                "absolute_difference_m": abs(predicted - z) if usable else None,
                "relative_difference": abs(predicted - z) / z if usable else None,
                "depth_from_model_disparity_m": formula_depth,
                "formula_difference_m": abs(predicted - formula_depth) if predicted is not None and formula_depth is not None else None,
                "reference_is_ground_truth": False,
                "reference_caveat": "Bowl depth may be background/reflection; other SGBM depths are unverified estimates"})
        write_json(output / "comparison.json", {"points": comparisons,
                   "dimensions_ground_truth": None,
                   "conclusion_boundary": "Agreement with SGBM and formula consistency do not establish true metric accuracy or replacement capability"})
        lines = ["# Astra 直接预测深度与尺寸：试验结果", "",
                 "预测阶段只给图像、标定、对象说明和探针像素；没有给深度值或调用几何工具。", "",
                 "## 物体尺寸预测（模型估计，未验证）", ""]
        for obj in prediction["objects"]:
            lines += [f"- `{obj['object_id']}`：高度 {obj['height_m']} m，外径 {obj['outer_diameter_m']} m，"
                      f"口内径 {obj['inner_opening_diameter_m']} m，内腔深度 {obj['cavity_depth_m']} m。",
                      f"  依据：{obj['basis']}；{obj['method_explanation']}。不确定性：{obj['uncertainty']}"]
        lines += ["", "## 像素深度对照", "", "OpenCV SGBM 仅在响应后用于比较，不是真值。无有效深度处记为空。", "",
                  "| 探针 | Astra Z（m） | SGBM Z（m） | 相对差 |", "| --- | --- | --- | --- |"]
        for row in comparisons:
            def number(x):
                return "—" if x is None else f"{x:.4f}"
            lines.append(f"| {row['probe_id']} | {number(row['predicted_z_m'])} | {number(row['sgbm_z_m'])} | "
                         + ("—" if row["relative_difference"] is None else f"{row['relative_difference']:.1%}") + " |")
        lines += ["", "## 模型声明的假设与局限", ""] + [f"- {x}" for x in prediction["assumptions"] + prediction["limitations"]]
        lines += ["", "本例没有尺寸真值或 SAM 3D 参考网格，因此未验证尺寸误差，也未定义原算法含义的 mesh_scale。", ""]
        (output / "summary.md").write_text("\n".join(lines))
        run_report["success"] = True
    except Exception as exc:
        run_report["error_type"] = type(exc).__name__
        raise
    finally:
        write_json(output / "run.json", run_report)
        checksum_directory(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-run", type=Path, required=True)
    parser.add_argument("--scene-spec", type=Path, default=Path("samples/droid_one_rpl/cp1_m2_scene_spec/scene_spec.json"))
    parser.add_argument("--stereo-calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-url", default=os.environ.get("ASTRA_BASE_URL", "http://127.0.0.1:4142/v1"))
    parser.add_argument("--model", default=os.environ.get("ASTRA_MODEL", "gpt-6.3-astra"))
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    run(args.reference_run, args.scene_spec, args.stereo_calibration, args.output,
        base_url=args.base_url, model=args.model, timeout=args.timeout)
    print(f"Direct prediction and comparison saved: {args.output}")


if __name__ == "__main__":
    main()
