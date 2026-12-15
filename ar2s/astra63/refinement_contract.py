"""Bounded M5 reviews and edits; model opinions never become CP1 acceptance."""
from __future__ import annotations

from copy import deepcopy
from typing import Literal

import numpy as np

from .scene_contract import Record
from .scene_geometry import validate_plan, revolution_mesh
from .scene_spec import require


class ViewReview(Record):
    object_id: str
    observation_id: str
    camera_role: str
    geometry: Literal["acceptable", "needs_refinement", "uncertain"]
    findings: str
    appearance_findings: str
    evidence_limitations: str


class ObjectEdit(Record):
    object_id: str
    translation_in_support_plane_m: list[float] | None
    height_m: float | None
    inner_opening_diameter_m: float | None
    cavity_depth_m: float | None
    outer_profile_zr: list[list[float]] | None
    evidence_observation_ids: list[str]
    reason: str
    expected_effect: str


class RefinementReview(Record):
    schema_version: Literal["ar2s.astra63.refinement_review.v1"]
    views: list[ViewReview]
    support_and_relations: str
    decision: Literal["propose_edits", "visually_satisfactory", "needs_measurement", "insufficient_evidence"]
    decision_reason: str
    edits: list[ObjectEdit]
    unresolved: list[str]


def validate_review(raw, candidate):
    value = RefinementReview.model_validate(raw).model_dump()
    expected = {(o["object_id"], role) for o in candidate["objects"] for role in candidate["cameras"]}
    keys = [(v["object_id"], v["camera_role"]) for v in value["views"]]
    require(len(keys) == len(set(keys)) and set(keys) == expected, "Review must cover every object and both cameras")
    # M5's input image identity is explicit in the orchestration; frame zero is
    # not inferred from a video playback timestamp.
    initial = candidate["review_observations"]
    for view in value["views"]:
        require(view["observation_id"] == initial[view["camera_role"]], "Review references another time/view")
        require(bool(view["findings"].strip()), "Missing review evidence")
    edit_ids = [e["object_id"] for e in value["edits"]]
    require(len(edit_ids) == len(set(edit_ids)) and set(edit_ids) <= {o["object_id"] for o in candidate["objects"]},
            "Unknown/duplicate edit object")
    require(bool(value["edits"]) == (value["decision"] == "propose_edits"), "Decision/edit mismatch")
    for edit in value["edits"]:
        require(set(edit["evidence_observation_ids"]) == set(initial.values()), "Edits need both initial camera observations")
        require(bool(edit["reason"].strip()) and bool(edit["expected_effect"].strip()), "Edit needs reason and predicted effect")
    if value["decision"] == "visually_satisfactory":
        require(all(v["geometry"] == "acceptable" for v in value["views"]), "Satisfactory decision conflicts with view reviews")
    return value


def apply_edits(candidate, plan, edits, initial_candidate, initial_plan, spec, measurements, images,
                *, max_translation_m=.05, max_assumed_fraction=.3):
    """Prepare bounded local updates; never change retained M3 dimensions/cameras."""
    result, updated = deepcopy(candidate), deepcopy(plan)
    initial_objects = {o["object_id"]: o for o in initial_candidate["objects"]}
    initial_shapes = {o["object_id"]: o for o in initial_plan["objects"]}
    basis = np.asarray(candidate["support"]["T_world_from_object"], float)[:3, :2]
    support_inverse = np.linalg.inv(np.asarray(candidate["support"]["T_world_from_object"], float))
    extent = np.asarray(plan["support_extent_xy_m"], float)/2
    operations = []
    for edit in edits:
        oid = edit["object_id"]
        obj = next(o for o in result["objects"] if o["object_id"] == oid)
        shape = next(o for o in updated["objects"] if o["object_id"] == oid)
        geometry_changed = False
        for field in ("height", "inner_opening_diameter", "cavity_depth"):
            value = edit[field + "_m"]
            if value is None:
                continue
            require(shape[field]["source"] == "modeling_assumption", "Cannot edit a locked M3 dimension")
            original = initial_shapes[oid][field]["value_m"]
            require(np.isfinite(value) and original*(1-max_assumed_fraction) <= value <= original*(1+max_assumed_fraction),
                    "Assumed dimension exceeds cumulative edit bound")
            shape[field]["value_m"] = value
            shape[field]["explanation"] = "M5 image-fit assumption: " + edit["reason"]
            obj["parameters"][field] = deepcopy(shape[field])
            geometry_changed = True
        if edit["outer_profile_zr"] is not None:
            shape["outer_profile_zr"] = edit["outer_profile_zr"]
            shape["explanation"] = "M5 normalized shape refinement: " + edit["reason"]
            geometry_changed = True
        transform = np.asarray(obj["placement"]["T_world_from_object"], float)
        delta = edit["translation_in_support_plane_m"]
        if delta is not None:
            require(len(delta) == 2 and np.isfinite(delta).all(), "Invalid support-plane translation")
            transform[:3, 3] += basis @ np.asarray(delta)
            origin = np.asarray(initial_objects[oid]["placement"]["T_world_from_object"], float)[:3, 3]
            require(np.linalg.norm(transform[:3, 3]-origin) <= max_translation_m+1e-10,
                    "Translation exceeds cumulative edit bound")
            obj["placement"]["T_world_from_object"] = transform.tolist()
            # M4 fit diagnostics describe the old pose and must not masquerade
            # as validation of the edited pose.
            if "fit" in obj["placement"]:
                obj["placement"]["previous_fit"] = obj["placement"].pop("fit")
            if "landmark_reprojection" in obj["placement"]:
                obj["placement"]["previous_landmark_reprojection"] = obj["placement"].pop("landmark_reprojection")
            obj["placement"]["method"] = "M5_bounded_support_plane_translation"
        require(geometry_changed or delta is not None and np.linalg.norm(delta) > 0, "Empty edit")
        validate_plan(updated, spec, measurements, images)
        if edit["outer_profile_zr"] is not None:
            old = np.asarray(initial_shapes[oid]["outer_profile_zr"])
            new = np.asarray(shape["outer_profile_zr"])
            levels = np.unique(np.concatenate((old[:, 0], new[:, 0])))
            require(np.max(np.abs(np.interp(levels, old[:, 0], old[:, 1])-
                                  np.interp(levels, new[:, 0], new[:, 1]))) <= .15+1e-10,
                    "Profile exceeds cumulative normalized-radius bound")
        vertices, faces = revolution_mesh(shape)
        local = np.asarray(vertices) @ (support_inverse @ transform)[:3, :3].T + (support_inverse @ transform)[:3, 3]
        require(abs(local[:, 2].min()) < 1e-7 and np.all(np.abs(local[:, :2]) <= extent+1e-8),
                "Edit violates support contact or patch containment")
        operations.append({"object_id": oid, "geometry_changed": geometry_changed, "vertices": vertices, "faces": faces,
                           "T_world_from_object": transform.tolist(), "color_rgb": shape["color_rgb"], "roughness": shape["roughness"],
                           "geometry": shape["geometry"], "height_m": shape["height"]["value_m"],
                           "cavity_depth_m": shape["cavity_depth"]["value_m"], "reason": edit["reason"]})
    validate_plan(updated, spec, measurements, images)
    result["validation"]["support_contact"] = [{"object_id": o["object_id"], "minimum_support_local_z_m": 0.,
                                               "inside_support_patch": True} for o in result["objects"]]
    result["validation"]["M5_render_review"] = "pending_after_edit"
    return result, updated, operations


def compare_scores(before, after, *, min_gain=.002, max_view_regression=.02):
    """A conservative mask-fit guard, not independent geometry acceptance."""
    require(set(before) == set(after) and bool(before), "Metrics coverage mismatch")
    deltas = {key: after[key]["iou"]-before[key]["iou"] for key in before}
    gain = float(np.mean(list(deltas.values())))
    accepted = gain >= min_gain and min(deltas.values()) >= -max_view_regression
    return {"accepted": bool(accepted), "mean_iou_gain": gain, "per_view_iou_delta": deltas,
            "min_mean_gain": min_gain, "max_view_regression": max_view_regression,
            "interpretation": "Fit to reused coarse input-view annotations, not ground truth or CP1 acceptance"}
