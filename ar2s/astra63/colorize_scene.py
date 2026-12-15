"""Optional M4 appearance path: Astra regions + calibrated observed vertex colors."""
from __future__ import annotations

import argparse
import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess

import cv2
import numpy as np

from .appearance import ColorRegions, PROMPT, prepare_masks, reuse_measurement_regions, srgb_to_linear, validate_material_plan
from .astra_client import request_json, write_json
from .measurements import checksum_directory, extract_initial_frames, load_inputs
from .scene_spec import require, sha256


def run(candidate_path: Path, output: Path, *, blender: str, base_url: str, model: str,
        regions_file: Path | None = None, measurement_regions: Path | None = None,
        density_mode: str = "max-edge", max_edge_mm: float = 2., max_faces_per_object: int = 500000,
        material_plan: Path | None = None):
    require(not (regions_file and measurement_regions), "Choose one region source")
    require(density_mode in {"max-edge", "legacy-simple"} and np.isfinite(max_edge_mm)
            and max_edge_mm > 0 and max_faces_per_object > 0, "Invalid visual mesh density settings")
    candidate_path, output = candidate_path.resolve(), output.resolve()
    root = candidate_path.parent
    require(not output.exists() and not output.is_relative_to(root), "Use a fresh output outside the source candidate")
    candidate = json.loads(candidate_path.read_text())
    require(candidate["schema_version"] == "ar2s.astra63.scene_candidate.v1", "Unsupported scene candidate")
    require("appearance" not in candidate, "Use the original uncolored geometry candidate; do not stack coloring/density runs")
    scene_path = root / candidate["scene"]
    require(scene_path.is_file(), "Build the source candidate's scene.blend first")
    sample = Path("samples/droid_one_rpl").resolve()
    spec, bundle, _ = load_inputs(sample / "cp1_m2_scene_spec/scene_spec.json", sample / "cp1_m3_measurements/rectified_stereo.json")
    require(candidate["episode_uuid"] == spec["episode"]["uuid"] and candidate["target"]["pair_id"] == spec["target"]["pair_id"]
            and candidate["target"]["t_init_estimated_capture_ms"] == spec["target"]["t_init_estimated_capture_ms"], "Source initial scene mismatch")
    for role, cam in candidate["cameras"].items():
        require(all(cam[key] == bundle["cameras"][role][key] for key in ("K_left", "T_left_camera_from_world", "eye_size")),
                "Candidate calibration differs from source sample")
    executable = shutil.which(blender)
    require(executable is not None, "Missing Blender executable")
    output.mkdir(parents=True)
    report = {"module": "CP1-M4-appearance", "success": False, "model": model, "model_calls": 0 if regions_file or measurement_regions else 1,
              "max_output_tokens": 128000, "reasoning_effort_requested": None,
              "source_candidate": {"path": os.path.relpath(candidate_path, output), "sha256": sha256(candidate_path)},
              "source_scene_sha256": sha256(scene_path),
              "code_sha256": {name: sha256(Path(__file__).with_name(name)) for name in ("colorize_scene.py", "appearance.py", "blender_colorize.py", "mesh_density.py")}}
    try:
        all_images = extract_initial_frames(spec, bundle, output)
        images = [i for i in all_images if i["eye"] == "left"]
        write_json(output / "image_inputs.json", all_images)
        object_ids = [o["object_id"] for o in candidate["objects"]]
        density = {"mode": density_mode, "max_edge_m": max_edge_mm / 1000., "max_faces_per_object": max_faces_per_object}
        write_json(output / "density_config.json", density)
        materials = {"schema_version": "ar2s.astra63.appearance_materials.v1", "objects": [], "limitations": []}
        if material_plan:
            materials = validate_material_plan(json.loads(material_plan.read_text()), object_ids)
            write_json(output / "material_source.json", {"path": os.path.relpath(material_plan.resolve(), output),
                       "sha256": sha256(material_plan), "note": "Explicit assumed materials, no intrinsic optical measurements"})
        write_json(output / "appearance_materials.json", materials)
        erosion = 2
        if measurement_regions:
            source = measurement_regions.resolve().parent
            source_images = source / "image_inputs.json"
            source_run = source / "run.json"
            prior_run = json.loads(source_run.read_text())
            require(prior_run["module"] == "CP1-M3", "Expected M3 region source")
            erosion = prior_run["geometry_config"]["boundary_erosion_px"]
            require(isinstance(erosion, int) and 0 <= erosion <= 10, "Invalid source erosion")
            raw = reuse_measurement_regions(json.loads(measurement_regions.read_text()),
                    json.loads(source_images.read_text()), images, spec)
            # Keep the source evidence portable: copied unchanged, with hashes.
            (output / "region_inputs").mkdir()
            for name, path in (("regions.json", measurement_regions), ("image_inputs.json", source_images), ("run.json", source_run)):
                shutil.copyfile(path, output / "region_inputs" / name)
            write_json(output / "region_source.json", {"mode": "reuse_M3_object_silhouettes", "model_calls": 0,
                "files": {p.name: sha256(p) for p in (output / "region_inputs").iterdir()},
                "original_regions_sha256": sha256(measurement_regions), "erosion_px": erosion,
                "source_image_identity": "exact PNG hash, eye, frame, time, dimensions and pixel transform checked",
                "depth_validity_mask_used": False, "mask_acceptance": "pending_visual_review"})
        elif regions_file:
            raw = json.loads(regions_file.read_text())
            write_json(output / "region_source.json", {"path": str(regions_file.resolve()), "sha256": sha256(regions_file), "mode": "explicit_reuse_or_edit"})
        else:
            content = [{"type": "input_text", "text": PROMPT + "\n" + json.dumps({"object_ids": object_ids})}]
            sent = []
            for item in images:
                name = Path(item["path"]).stem + "_api.jpg"
                require(cv2.imwrite(str(output / name), cv2.imread(str(output / item["path"])), [cv2.IMWRITE_JPEG_QUALITY, 90]), "JPEG encoding failed")
                data = (output / name).read_bytes()
                label = {**item, "path": name, "sha256": sha256(output / name), "source_png": item["path"], "source_png_sha256": item["sha256"]}
                sent.append(label)
                content += [{"type": "input_text", "text": json.dumps(label)}, {"type": "input_image", "detail": "high",
                            "image_url": "data:image/jpeg;base64," + base64.b64encode(data).decode()}]
            write_json(output / "sent_images.json", sent)
            (output / "model_call").mkdir()
            raw = request_json(base_url=base_url, model=model, content=content, schema=ColorRegions.model_json_schema(),
                               schema_name="cp1_m4_color_regions", output=output / "model_call", timeout=300, max_output_tokens=128000)
        write_json(output / "color_regions.json", raw)
        regions, masks = prepare_masks(raw, images, object_ids, erosion=erosion)
        # A supplied translucent material owns its appearance. Never mix that
        # material with a diffuse projection of the background visible through it.
        for material in materials["objects"]:
            for item in images:
                masks[(item["observation_id"], material["object_id"])][:] = False
        report["mask_erosion_px"] = erosion
        job = {"source_scene": str(scene_path), "object_ids": object_ids, "cameras": candidate["cameras"], "sources": [],
               "density": density, "materials": {o["object_id"]: o for o in materials["objects"]},
               "object_specs": {o["object_id"]: {"geometry": o["geometry"], "height_m": o["parameters"]["height"]["value_m"],
                                 "cavity_depth_m": o["parameters"]["cavity_depth"]["value_m"]} for o in candidate["objects"]}}
        for item in images:
            camera = candidate["cameras"][item["camera_role"]]
            arrays = {"rgb_linear": srgb_to_linear(cv2.imread(str(output / item["path"]))[:, :, ::-1] / 255.).astype(np.float32)}
            overlay = cv2.imread(str(output / item["path"]))
            for oid in object_ids:
                mask = masks[(item["observation_id"], oid)]
                arrays[oid] = mask
                cv2.imwrite(str(output / f"{item['camera_role']}_{oid}_color_mask.png"), np.uint8(mask)*255)
                contours, _ = cv2.findContours(np.uint8(mask), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(overlay, contours, -1, (0, 255, 0), 2)
            cv2.imwrite(str(output / f"{item['camera_role']}_color_regions.jpg"), overlay)
            name = item["camera_role"] + "_color_sources.npz"
            np.savez_compressed(output / name, **arrays)
            job["sources"].append({"role": item["camera_role"], "observation_id": item["observation_id"], "arrays": name,
                                   "K_left": camera["K_left"], "T_left_camera_from_world": camera["T_left_camera_from_world"]})
        write_json(output / "color_job.json", job)
        for name in ("blender_colorize.py", "blender_scene.py", "mesh_density.py"):
            shutil.copyfile(Path(__file__).with_name(name), output / name)
        command = [executable, "--background", "--factory-startup", "--python", str(output / "blender_colorize.py"), "--", str(output / "color_job.json")]
        write_json(output / "blender_command.json", command)
        print("CP1-M4 appearance: regions validated; projecting colors in Blender", flush=True)
        with (output / "blender.log").open("w") as log:
            finished = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=600)
        require(finished.returncode == 0 and (output / "appearance_report.json").exists(), "Color projection failed; inspect blender.log")
        appearance = json.loads((output / "appearance_report.json").read_text())
        write_json(output / "density_report.json", appearance["density"])
        for obj in candidate["objects"]:
            check = appearance["objects"][obj["object_id"]]
            require(check["transform_unchanged"] and check["mesh_check"]["finite_closed_material_volume"], "Coloring changed pose or broke mesh")
            expected = [obj["parameters"]["outer_diameter"]["value_m"]]*2 + [obj["parameters"]["height"]["value_m"]]
            require(np.allclose(check["local_extent_m"], expected, atol=1e-6), "Coloring changed dimensions")
            if obj["geometry"] == "open_bowl":
                require(check["mesh_check"]["cavity_axis_test"]["open_to_floor"], "Coloring blocked bowl mouth")
        (output / "meshes").mkdir(exist_ok=True)
        shutil.copyfile(root / "meshes" / (candidate["support"]["object_id"] + ".obj"), output / "meshes" / (candidate["support"]["object_id"] + ".obj"))
        for item in images:
            role = item["camera_role"]
            real = cv2.imread(str(output / item["path"]))
            colored = cv2.imread(str(output / "renders" / (role + ".png")))
            flat = cv2.imread(str(root / candidate["renders"][role]["render"]))
            cv2.imwrite(str(output / "renders" / (role + "_comparison.jpg")), np.hstack((real, colored)))
            cv2.imwrite(str(output / "renders" / (role + "_flat_vs_color.jpg")), np.hstack((real, flat, colored)))
            # Enlarged local comparisons expose texture alignment without implying
            # that upscaling creates additional observed detail.
            for oid in object_ids:
                mask = masks[(item["observation_id"], oid)]
                # Material-only objects still need visual comparisons, even
                # though their image colors are not projected onto the mesh.
                display_mask = mask
                if not mask.any():
                    from .measurement_geometry import polygon_mask
                    region = next(r for r in regions["regions"] if r["object_id"] == oid and r["observation_id"] == item["observation_id"])
                    display_mask = polygon_mask(region["polygons"], (item["width"], item["height"]))
                ys, xs = np.where(display_mask)
                if not len(xs):
                    continue
                x0, x1 = max(0, int(xs.min())-25), min(real.shape[1], int(xs.max())+26)
                y0, y1 = max(0, int(ys.min())-35), min(real.shape[0], int(ys.max())+26)
                panels = []
                for label, frame in (("REAL", real), ("FLAT", flat), ("NEW APPEARANCE", colored)):
                    panel = cv2.resize(frame[y0:y1, x0:x1], None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
                    panel = cv2.copyMakeBorder(panel, 30, 0, 0, 0, cv2.BORDER_CONSTANT, value=(245, 245, 245))
                    cv2.putText(panel, label, (5, 21), cv2.FONT_HERSHEY_SIMPLEX, .5, (20, 20, 20), 1)
                    panels.append(panel)
                cv2.imwrite(str(output / "renders" / f"{role}_{oid}_detail.jpg"), np.hstack(panels))
                # The same crop exposes the actual mask rather than implying
                # that a textured render proves the source segmentation correct.
                overlay = real.copy()
                overlay[mask] = (overlay[mask] * .6 + np.array([0, 255, 0]) * .4).astype(np.uint8)
                contours, _ = cv2.findContours(np.uint8(mask), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(overlay, contours, -1, (0, 255, 0), 1)
                detail = np.hstack([cv2.resize(frame[y0:y1, x0:x1], None, fx=3, fy=3,
                                              interpolation=cv2.INTER_NEAREST) for frame in (real, overlay)])
                cv2.imwrite(str(output / "renders" / f"{role}_{oid}_mask_detail.jpg"), detail)
        result = deepcopy(candidate)
        result["appearance"] = {"method": appearance["method"], "report": "appearance_report.json", "regions": "color_regions.json",
                                "shader": appearance["shader"], "coverage": appearance["objects"], "validation": "pending_visual_review"}
        result["mesh_density"] = appearance["density"]
        result["appearance"]["materials"] = materials
        if measurement_regions:
            result["appearance"]["region_source"] = "region_source.json"
        result["assumptions"] = [a for a in result["assumptions"] if not a.startswith("Simple opaque colors, neutral light")]
        result["assumptions"].append("Opaque visible surfaces use projected observed colors with baked illumination; explicit translucent materials are assumptions, not recovered optics; other unobserved surfaces retain base color; no background reconstruction")
        result["build_plan"] = "build_plan.json"
        result["blender_job"] = "color_job.json"
        shutil.copyfile(root / candidate["build_plan"], output / "build_plan.json")
        write_json(output / "scene_candidate.json", result)
        lines = ["# M4 彩色网格实验", "", "从初始双视角实拍投影取色；Astra 选区域，几何工具检查可见性并写入顶点颜色。", "",
                 "| 对象 | 顶点取色覆盖率 | 近似表面积覆盖率 | 状态 |", "| --- | ---: | ---: | --- |"]
        for oid, info in appearance["objects"].items():
            lines.append(f"| {oid} | {info['observed_vertex_fraction']:.1%} | {info['approx_observed_area_fraction']:.1%} | {info['status']} |")
        lines += ["", "三联图依次是真实画面、原纯色几何、新外观。未观察到的区域保留底色；半透明对象可使用显式假设的带色透射材质，不从透射背景取色。",
                  "颜色包含实拍光照，使用无光照颜色预览以避免重复着色；不是物理反照率或完整纹理恢复。", ""]
        (output / "summary.md").write_text("\n".join(lines))
        report["success"] = True
        return result
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        write_json(output / "run.json", report)
        checksum_directory(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=Path("samples/droid_one_rpl/cp1_m4_scene/scene_candidate.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"))
    parser.add_argument("--base-url", default=os.environ.get("ASTRA_BASE_URL", "http://127.0.0.1:4142/v1"))
    parser.add_argument("--model", default=os.environ.get("ASTRA_MODEL", "gpt-6.3-astra"))
    parser.add_argument("--density-mode", choices=("max-edge", "legacy-simple"), default="max-edge")
    parser.add_argument("--max-edge-mm", type=float, default=2.)
    parser.add_argument("--max-faces-per-object", type=int, default=500000)
    parser.add_argument("--material-plan", type=Path, help="Explicit assumed tint/transmission/roughness/IOR per object")
    region_source = parser.add_mutually_exclusive_group(required=True)
    region_source.add_argument("--regions-file", type=Path, help="Replay existing M4 color regions")
    region_source.add_argument("--measurement-regions", type=Path, help="Reuse M3 regions.json with sibling image_inputs.json and run.json; no model call")
    region_source.add_argument("--annotate-regions", action="store_true", help="Explicitly request a fresh Astra color annotation")
    args = parser.parse_args()
    run(args.candidate, args.output, blender=args.blender, base_url=args.base_url, model=args.model,
        regions_file=args.regions_file, measurement_regions=args.measurement_regions,
        density_mode=args.density_mode, max_edge_mm=args.max_edge_mm,
        max_faces_per_object=args.max_faces_per_object, material_plan=args.material_plan)
    print(f"Colored candidate saved to {args.output}")


if __name__ == "__main__":
    main()
