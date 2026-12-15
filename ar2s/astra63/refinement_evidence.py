"""M5 input-view silhouette diagnostics and traceable comparison panels."""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from .astra_client import write_json
from .measurement_geometry import polygon_mask
from .scene_geometry import project
from .scene_spec import require, sha256


def asset(root, name):
    path = (root / name).resolve()
    require(path.is_relative_to(root.resolve()) and path.is_file(), "Missing/escaping candidate asset")
    return path


def read_obj(path):
    vertices, faces = [], []
    for line in path.read_text().splitlines():
        parts = line.split()
        if parts and parts[0] == "v":
            vertices.append([float(x) for x in parts[1:4]])
        elif parts and parts[0] == "f":
            face = [int(x.split('/')[0])-1 for x in parts[1:]]
            require(len(face) >= 3 and min(face) >= 0, "Unsupported OBJ indexing")
            faces.extend([[face[0], face[k], face[k+1]] for k in range(1, len(face)-1)])
    v, f = np.asarray(vertices, float), np.asarray(faces, int)
    require(v.ndim == 2 and v.shape[1] == 3 and len(f) and np.isfinite(v).all() and f.max() < len(v), "Invalid OBJ")
    return v, f


def silhouette(camera, vertices, faces, transform):
    transform = np.asarray(transform)
    world = vertices @ transform[:3, :3].T + transform[:3, 3]
    uv = project(camera, world)
    width, height = camera["eye_size"]
    mask = np.zeros((height, width), np.uint8)
    points = np.rint(uv * 16).astype(np.int32)
    for face in faces:
        cv2.fillConvexPoly(mask, points[face], 1, lineType=cv2.LINE_8, shift=4)
    return mask.astype(bool)


def mask_metrics(reference, rendered):
    union = np.count_nonzero(reference | rendered)
    require(union > 0 and reference.any() and rendered.any(), "Empty geometry/reference silhouette")
    def center(m):
        y, x = np.where(m)
        return np.array([x.mean(), y.mean()])
    contour_a = reference & ~cv2.erode(reference.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    contour_b = rendered & ~cv2.erode(rendered.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    da = cv2.distanceTransform((~contour_a).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    db = cv2.distanceTransform((~contour_b).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return {"iou": float(np.count_nonzero(reference & rendered)/union),
            "centroid_delta_px": (center(rendered)-center(reference)).tolist(),
            "symmetric_boundary_distance_px": float((da[contour_b].mean()+db[contour_a].mean())/2),
            "reference_pixels": int(reference.sum()), "rendered_pixels": int(rendered.sum())}


def make_evidence(candidate_path, geometry_path, regions, images, image_root, output, *, neutral_root=None):
    """Use low-poly companion for identical surfaces; dense color mesh is a subdivision.

    Both candidate contracts must agree exactly on shape parameters and transforms.
    Geometry silhouettes are isolated object projections, not alpha/optical masks.
    """
    output.mkdir(parents=True)
    current = json.loads(candidate_path.read_text())
    geometry = json.loads(geometry_path.read_text())
    for key in ("objects", "cameras", "support", "target", "episode_uuid"):
        require(current[key] == geometry[key], "Appearance/geometry companion mismatch")
    metrics, sent = {}, []
    meshes = {o["object_id"]: read_obj(asset(geometry_path.parent, o["mesh"])) for o in geometry["objects"]}
    for item in images:
        if item["eye"] != "left":
            continue
        role = item["camera_role"]
        real = cv2.imread(str(image_root / item["path"]))
        render_path = asset(candidate_path.parent, current["renders"][role]["render"])
        render = cv2.imread(str(render_path))
        require(real is not None and render is not None and real.shape == render.shape, "Bad render/reference shape")
        comparison_path, comparison_render, comparison_kind = render_path, render, "render"
        if neutral_root is not None:
            comparison_path = asset(neutral_root, f"renders/{role}_scene.png")
            comparison_render = cv2.imread(str(comparison_path))
            require(comparison_render is not None and comparison_render.shape == real.shape, "Bad neutral scene render")
            comparison_kind = "neutral_geometry_scene"
        overlay = real.copy()
        # Full-resolution source/reference images plus enlarged object panels.
        for kind, frame in (("real", real), (comparison_kind, comparison_render)):
            name = f"{role}_{kind}.jpg"
            require(cv2.imwrite(str(output/name), frame, [cv2.IMWRITE_JPEG_QUALITY, 90]), "JPEG write failed")
            sent.append({"path": name, "kind": kind, "observation_id": item["observation_id"], "camera_role": role,
                         "size": [frame.shape[1], frame.shape[0]], "sha256": sha256(output/name),
                         "source_sha256": item["sha256"] if kind == "real" else sha256(comparison_path)})
        for obj in geometry["objects"]:
            oid = obj["object_id"]
            region = next(r for r in regions["regions"] if r["object_id"] == oid and r["observation_id"] == item["observation_id"])
            reference = polygon_mask(region["polygons"], (item["width"], item["height"]), erosion=0)
            vertices, faces = meshes[oid]
            rendered = silhouette(geometry["cameras"][role], vertices, faces, obj["placement"]["T_world_from_object"])
            key = f"{role}/{oid}"
            metrics[key] = mask_metrics(reference, rendered)
            masks = [(reference, (0, 255, 0)), (rendered, (255, 0, 255))]
            local = real.copy()
            for mask, color in masks:
                contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(local, contours, -1, color, 1)
                cv2.drawContours(overlay, contours, -1, color, 1)
            y, x = np.where(reference | rendered)
            x0, x1 = max(0, int(x.min())-20), min(real.shape[1], int(x.max())+21)
            y0, y1 = max(0, int(y.min())-20), min(real.shape[0], int(y.max())+21)
            object_render = render
            if neutral_root is not None:
                object_render = cv2.imread(str(asset(neutral_root, f"renders/{role}_{oid}.png")))
                require(object_render is not None and object_render.shape == real.shape, "Bad isolated neutral render")
            panels = []
            for label, frame in (("REAL", real), ("NEUTRAL GEOMETRY" if neutral_root else "RENDER", object_render), ("GREEN REF / MAGENTA GEO", local)):
                panel = cv2.resize(frame[y0:y1, x0:x1], None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
                panel = cv2.copyMakeBorder(panel, 30, 0, 0, 0, cv2.BORDER_CONSTANT, value=(245, 245, 245))
                cv2.putText(panel, label, (3, 21), cv2.FONT_HERSHEY_SIMPLEX, .38, (20, 20, 20), 1)
                panels.append(panel)
            name = f"{role}_{oid}_detail.jpg"
            cv2.imwrite(str(output/name), np.hstack(panels), [cv2.IMWRITE_JPEG_QUALITY, 90])
            sent.append({"path": name, "kind": "neutral_geometry_comparison" if neutral_root else "object_comparison", "camera_role": role, "object_id": oid,
                         "observation_id": item["observation_id"], "source_crop_xyxy": [x0, y0, x1, y1],
                         "scale": 3, "header_height": 30, "panels": ["real", "neutral_isolated" if neutral_root else "render", "reference_green_geometry_magenta"],
                         "sha256": sha256(output/name)})
            if neutral_root is not None:
                panels = []
                for label, frame in (("REAL", real), ("APPEARANCE ONLY", render)):
                    panel = cv2.resize(frame[y0:y1, x0:x1], None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
                    panel = cv2.copyMakeBorder(panel, 30, 0, 0, 0, cv2.BORDER_CONSTANT, value=(245, 245, 245))
                    cv2.putText(panel, label, (3, 21), cv2.FONT_HERSHEY_SIMPLEX, .38, (20, 20, 20), 1)
                    panels.append(panel)
                name = f"{role}_{oid}_appearance.jpg"
                cv2.imwrite(str(output/name), np.hstack(panels), [cv2.IMWRITE_JPEG_QUALITY, 90])
                sent.append({"path": name, "kind": "appearance_comparison", "camera_role": role, "object_id": oid,
                             "observation_id": item["observation_id"], "source_crop_xyxy": [x0, y0, x1, y1],
                             "scale": 3, "header_height": 30, "panels": ["real", "appearance_only"],
                             "source_render_sha256": sha256(render_path), "sha256": sha256(output/name)})
            cv2.imwrite(str(output/f"{role}_{oid}_geometry_mask.png"), rendered.astype(np.uint8)*255)
        cv2.imwrite(str(output/f"{role}_overlay.jpg"), overlay)
    write_json(output/"image_inputs.json", sent)
    write_json(output/"metrics.json", {"by_view_object": metrics, "mean_iou": float(np.mean([v["iou"] for v in metrics.values()])),
        "reference": "Reused M3 un-eroded coarse polygons, including transparent object silhouettes; not independent labels",
        "geometry": "Isolated opaque geometric silhouettes; no robot/background occlusion or transparency modeling in this metric"})
    return metrics, sent
