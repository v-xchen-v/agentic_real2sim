"""Pure geometry and model-plan contract for the optional CP1-M4 builder."""
from __future__ import annotations

import math
from typing import Literal

import numpy as np

from .scene_contract import Record
from .scene_spec import require


class Parameter(Record):
    value_m: float | None
    source: Literal["m3_estimate", "modeling_assumption", "not_applicable"]
    explanation: str


class Landmark(Record):
    observation_id: str
    base_axis_center_xy_px: list[float] | None
    visibility: Literal["visible", "inferred", "unknown"]
    explanation: str


class ObjectPlan(Record):
    object_id: str
    geometry: Literal["closed_revolution", "open_bowl"]
    height: Parameter
    outer_diameter: Parameter
    inner_opening_diameter: Parameter
    cavity_depth: Parameter
    # Ascending [height_fraction, radius_fraction], normalized by height/max radius.
    outer_profile_zr: list[list[float]]
    color_rgb: list[float]
    roughness: float
    initial_landmarks: list[Landmark]
    shape_evidence_observation_ids: list[str]
    explanation: str
    unresolved: list[str]


class BuildPlan(Record):
    schema_version: Literal["ar2s.astra63.build_plan.v1"]
    objects: list[ObjectPlan]
    support_extent_xy_m: list[float]
    support_extent_explanation: str
    assumptions: list[str]


DIMENSION_FIELDS = {"height": "height_m", "outer_diameter": "outer_diameter_m",
                    "inner_opening_diameter": "inner_opening_diameter_m", "cavity_depth": "cavity_depth_m"}


def validate_plan(raw: dict, spec: dict, measurements: dict, images: list[dict]) -> dict:
    plan = BuildPlan.model_validate(raw).model_dump()
    objects = {o["object_id"]: o for o in measurements["objects"]}
    require(len(plan["objects"]) == len(objects) and {o["object_id"] for o in plan["objects"]} == set(objects),
            "M4 object scope differs from M3")
    available = {i["observation_id"] for i in images}
    initial = {i["observation_id"]: i for i in spec["target"]["initial_frames"]}
    require(len(plan["support_extent_xy_m"]) == 2 and all(math.isfinite(x) and .1 <= x <= 3 for x in plan["support_extent_xy_m"]),
            "Invalid support patch extent")
    for obj in plan["objects"]:
        semantic = next((o for o in spec.get("objects", []) if o["id"] == obj["object_id"]), {})
        if "destination_container" in semantic.get("roles", []):
            require(obj["geometry"] == "open_bowl", "Destination container must have an open cavity")
        measured = objects[obj["object_id"]]["dimensions_m"]
        for key, source_key in DIMENSION_FIELDS.items():
            entry = obj[key]
            value, known = entry["value_m"], measured[source_key]
            require(value is None or math.isfinite(value) and 0 < value <= 2, "Invalid object dimension")
            require(bool(entry["explanation"].strip()), "Missing parameter explanation")
            if known is not None:
                require(entry["source"] == "m3_estimate" and value is not None and math.isclose(value, known, abs_tol=1e-9, rel_tol=0),
                        "M4 cannot silently change a retained M3 dimension")
            elif value is not None:
                require(entry["source"] == "modeling_assumption", "Unknown M3 dimension must remain an explicit modeling assumption")
            else:
                require(entry["source"] == "not_applicable", "Null parameter must be not_applicable")
        h, diameter = obj["height"]["value_m"], obj["outer_diameter"]["value_m"]
        require(h is not None and diameter is not None, "Missing exterior build dimensions")
        if obj["geometry"] == "open_bowl":
            inner, depth = obj["inner_opening_diameter"]["value_m"], obj["cavity_depth"]["value_m"]
            require(inner is not None and depth is not None and 0 < inner < diameter and 0 < depth < h,
                    "Bowl must have finite wall and bottom thickness")
        else:
            require(obj["inner_opening_diameter"]["value_m"] is None and obj["cavity_depth"]["value_m"] is None,
                    "Closed solid cannot claim a cavity")
        profile = np.asarray(obj["outer_profile_zr"], dtype=float)
        require(profile.ndim == 2 and profile.shape[1] == 2 and 2 <= len(profile) <= 32
                and np.isfinite(profile).all() and np.all(profile[:, 1] > 0) and np.all(profile[:, 1] <= 1)
                and np.all(np.diff(profile[:, 0]) > 0) and np.isclose(profile[0, 0], 0)
                and np.isclose(profile[-1, 0], 1) and np.isclose(profile[:, 1].max(), 1), "Invalid normalized outer profile")
        if obj["geometry"] == "open_bowl":
            require(np.isclose(profile[-1, 1], 1), "Bowl rim must match outer diameter")
            floor_z = 1 - obj["cavity_depth"]["value_m"] / h
            thickness_fraction = 1 - obj["inner_opening_diameter"]["value_m"] / diameter
            relevant = [floor_z] + [float(z) for z in profile[:, 0] if z > floor_z]
            require(min(np.interp(relevant, profile[:, 0], profile[:, 1])) > thickness_fraction,
                    "Bowl inner wall collapses before cavity floor")
        require(len(obj["color_rgb"]) == 3 and all(math.isfinite(x) and 0 <= x <= 1 for x in obj["color_rgb"])
                and math.isfinite(obj["roughness"]) and 0 <= obj["roughness"] <= 1, "Invalid material")
        require(set(obj["shape_evidence_observation_ids"]) <= available and bool(obj["shape_evidence_observation_ids"]),
                "Missing/unknown shape evidence")
        landmarks = obj["initial_landmarks"]
        require(len(landmarks) == len(initial) and {v["observation_id"] for v in landmarks} == set(initial),
                "Placement evidence must use exactly the initial observations")
        for landmark in landmarks:
            point = landmark["base_axis_center_xy_px"]
            require((point is None) == (landmark["visibility"] == "unknown"), "Landmark visibility/value mismatch")
            if point is not None:
                # The supplied M4 eye images are full resolution, not M2 preview pixels.
                image = next(i for i in images if i["observation_id"] == landmark["observation_id"] and i["eye"] == "left")
                require(len(point) == 2 and np.isfinite(point).all() and 0 <= point[0] < image["width"]
                        and 0 <= point[1] < image["height"], "Landmark outside full image")
    return plan


def support_basis(normal: list[float]) -> np.ndarray:
    n = np.asarray(normal, dtype=float)
    require(n.shape == (3,) and np.isfinite(n).all() and np.isclose(np.linalg.norm(n), 1, atol=1e-6), "Invalid support normal")
    axis = np.array([1., 0, 0]) if abs(n[0]) < .9 else np.array([0., 1, 0])
    x = axis - n * np.dot(axis, n)
    x /= np.linalg.norm(x)
    return np.column_stack((x, np.cross(n, x), n))


def blender_camera_transform(world_to_cv: list) -> np.ndarray:
    return np.linalg.inv(np.asarray(world_to_cv)) @ np.diag([1., -1., -1., 1.])


def project(camera: dict, points: np.ndarray) -> np.ndarray:
    points = np.atleast_2d(points)
    t = np.asarray(camera["T_left_camera_from_world"])
    p = points @ t[:3, :3].T + t[:3, 3]
    require(np.all(p[:, 2] > 0), "Point behind camera")
    q = p @ np.asarray(camera["K_left"]).T
    return q[:, :2] / q[:, 2:3]


def place_object(obj: dict, measured: dict, plane: dict, cameras: dict, observation_roles: dict) -> dict:
    rotation = support_basis(plane["normal_world"])
    normal = rotation[:, 2]
    center = np.asarray(measured["initial_center_world_m"], dtype=float)
    require(center.shape == (3,) and np.isfinite(center).all(), "Initial M3 center is required")
    offset = plane["offset_m"]
    require(offset is not None and math.isfinite(offset), "Initial support plane is required")
    prior_base = center - normal * (normal @ center + offset)
    plane_origin = -offset * normal
    rows, values, evidence = [], [], []
    for landmark in obj["initial_landmarks"]:
        xy = landmark["base_axis_center_xy_px"]
        if xy is None:
            continue
        role = observation_roles[landmark["observation_id"]]
        camera = cameras[role]
        p = np.asarray(camera["K_left"]) @ np.asarray(camera["T_left_camera_from_world"])[:3]
        weight = 1. if landmark["visibility"] == "visible" else .5
        for axis in (0, 1):
            constraint = p[axis] - xy[axis] * p[2]
            rows.append(weight * (constraint[:3] @ rotation[:, :2]))
            values.append(-weight * (constraint[:3] @ plane_origin + constraint[3]))
        evidence.append({**landmark, "camera_role": role})
    base = prior_base.copy()
    method = "m3_center_projected_onto_support"
    fit = None
    if len(evidence) >= 2:
        a = np.asarray(rows)
        coords, _, rank, _ = np.linalg.lstsq(a, values, rcond=None)
        proposed = plane_origin + rotation[:, :2] @ coords
        shift = float(np.linalg.norm(proposed - prior_base))
        fit = {"proposed_base_world_m": proposed.tolist(), "shift_from_projected_m3_center_m": shift,
               "rank": int(rank), "accepted": rank == 2 and shift <= .1,
               "guard": "Reject >10 cm lateral correction; retain M3 initialization and flag for M5"}
        if fit["accepted"]:
            base, method = proposed, "two_view_base_landmarks_with_fixed_support_plane"
    matrix = np.eye(4)
    matrix[:3, :3], matrix[:3, 3] = rotation, base
    residuals = []
    for item in evidence:
        pixel = project(cameras[item["camera_role"]], base)[0]
        residuals.append({"observation_id": item["observation_id"], "observed_px": item["base_axis_center_xy_px"],
                          "projected_px": pixel.tolist(), "residual_px": float(np.linalg.norm(pixel - item["base_axis_center_xy_px"]))})
    return {"T_world_from_object": matrix.tolist(), "method": method, "fit": fit, "landmark_reprojection": residuals,
            "initial_center_prior_world_m": center.tolist(), "projected_prior_base_world_m": prior_base.tolist(),
            "assumptions": ["Object local origin is bottom-axis center; +Z follows support normal",
                            "Initially upright and in contact with support; not independently measured",
                            "Yaw fixed to support basis; axisymmetric geometry cannot determine label-facing yaw"],
            "support_residual_m": float(normal @ base + offset)}


def revolution_mesh(obj: dict, segments: int = 96) -> tuple[list, list]:
    """Closed solid or open cavity with finite wall; local bottom axis is origin."""
    h, radius = obj["height"]["value_m"], obj["outer_diameter"]["value_m"] / 2
    outer = obj["outer_profile_zr"]
    profile = [(0., 0.)] + [(float(r) * radius, float(z) * h) for z, r in outer]
    if obj["geometry"] == "closed_revolution":
        profile.append((0., h))
    else:
        floor = h - obj["cavity_depth"]["value_m"]
        thickness = radius - obj["inner_opening_diameter"]["value_m"] / 2
        z_values = sorted(set([floor] + [z * h for z, _ in outer if z * h > floor]), reverse=True)
        for z in z_values:
            r = float(np.interp(z / h, [x[0] for x in outer], [x[1] for x in outer])) * radius - thickness
            profile.append((r, z))
        profile.append((0., floor))
    vertices, rings, faces = [], [], []
    for r, z in profile:
        if r == 0:
            rings.append([len(vertices)])
            vertices.append([0., 0., z])
        else:
            rings.append(list(range(len(vertices), len(vertices) + segments)))
            vertices += [[r * math.cos(2 * math.pi * i / segments), r * math.sin(2 * math.pi * i / segments), z] for i in range(segments)]
    for first, second in zip(rings, rings[1:]):
        for j in range(segments):
            k = (j + 1) % segments
            if len(first) == 1:
                faces.append([first[0], second[k], second[j]])
            elif len(second) == 1:
                faces.append([first[j], first[k], second[0]])
            else:
                faces.append([first[j], first[k], second[k], second[j]])
    return vertices, faces
