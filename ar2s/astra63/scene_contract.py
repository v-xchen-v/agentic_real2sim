"""Versioned model-output contract and deterministic reference validation for CP1-M2."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Evidence(Record):
    observation_id: str
    description: str = Field(min_length=1)


class SceneObject(Record):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1)
    category: str = Field(min_length=1)
    roles: list[Literal["manipulated_target", "destination_container", "support_surface",
                        "robot", "context", "unknown"]] = Field(min_length=1)
    scope: Literal["reconstruct", "support_geometry", "provided_robot_asset", "exclude"]
    scope_reason: str = Field(min_length=1)
    identity_evidence: list[Evidence] = Field(min_length=1)
    initial_state_evidence: list[Evidence]
    shape_reference_observation_ids: list[str]
    initial_state_description: str = Field(min_length=1)
    occlusion_and_unknowns: list[str]
    modeling_suggestion: str = Field(min_length=1)
    measurement_needs: list[str]


class InitialRelation(Record):
    subject_id: str
    relation: Literal["supported_by", "inside", "held_by", "touching", "near"]
    object_id: str
    evidence: list[Evidence] = Field(min_length=1)
    certainty: Literal["visible", "inferred", "uncertain"]
    uncertainty: str


class Target(Record):
    pair_id: str
    suitability: Literal["suitable", "uncertain", "insufficient"]
    reason: str = Field(min_length=1)
    motion_and_timing_uncertainty: str = Field(min_length=1)


class AdditionalObservation(Record):
    object_id: str | None
    camera_role: Literal["ext1", "ext2", "either"]
    request: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class SceneUnderstanding(Record):
    schema_version: Literal["ar2s.astra63.scene_understanding.v1"]
    task_interpretation: str = Field(min_length=1)
    action_evidence: list[Evidence]
    target: Target
    objects: list[SceneObject] = Field(min_length=1)
    initial_relations: list[InitialRelation]
    additional_observations: list[AdditionalObservation]
    unresolved_questions: list[str]


def validate_understanding(value: dict, bundle: dict) -> dict:
    result = SceneUnderstanding.model_validate(value).model_dump()
    images = {item["observation_id"]: item for item in bundle["images"]}
    pairs = {item["id"]: item for item in bundle["selected_pairs"]}
    pair_id = result["target"]["pair_id"]
    if pair_id not in pairs:
        raise ValueError("Unknown target pair")
    initial_ids = set(pairs[pair_id]["observation_ids"])
    object_ids = [obj["id"] for obj in result["objects"]]
    if len(set(object_ids)) != len(object_ids):
        raise ValueError("Duplicate object IDs")

    def evidence(items: list[dict], *, initial: bool = False) -> None:
        for item in items:
            oid = item["observation_id"]
            if oid not in images:
                raise ValueError(f"Unknown observation: {oid}")
            if initial and oid not in initial_ids:
                raise ValueError("Initial-state evidence must come from the target pair")

    evidence(result["action_evidence"])
    for obj in result["objects"]:
        evidence(obj["identity_evidence"])
        evidence(obj["initial_state_evidence"], initial=True)
        if len(set(obj["shape_reference_observation_ids"])) != len(obj["shape_reference_observation_ids"]):
            raise ValueError("Duplicate shape reference")
        if not set(obj["shape_reference_observation_ids"]) <= images.keys():
            raise ValueError("Unknown shape reference")
        if "robot" in obj["roles"] and obj["scope"] not in {"provided_robot_asset", "exclude"}:
            raise ValueError("Robot geometry must use a provided asset or be excluded")
        if obj["scope"] == "provided_robot_asset" and "robot" not in obj["roles"]:
            raise ValueError("Provided robot scope requires robot role")
        if obj["scope"] == "support_geometry" and "support_surface" not in obj["roles"]:
            raise ValueError("Support geometry requires support role")
        if obj["scope"] in {"reconstruct", "support_geometry"} and not obj["initial_state_evidence"]:
            raise ValueError("Reconstructed objects need initial evidence; mark occlusion explicitly")
    for relation in result["initial_relations"]:
        if relation["subject_id"] not in object_ids or relation["object_id"] not in object_ids:
            raise ValueError("Unknown object in relation")
        if relation["subject_id"] == relation["object_id"]:
            raise ValueError("Self-relation is invalid")
        evidence(relation["evidence"], initial=True)
    # A supported_by cycle cannot define a meaningful support hierarchy.
    supports: dict[str, list[str]] = {}
    for relation in result["initial_relations"]:
        if relation["relation"] == "supported_by":
            supports.setdefault(relation["subject_id"], []).append(relation["object_id"])

    def visit(node: str, active: set[str]) -> None:
        if node in active:
            raise ValueError("Cyclic support relations")
        for parent in supports.get(node, []):
            visit(parent, active | {node})

    for node in supports:
        visit(node, set())
    for request in result["additional_observations"]:
        if request["object_id"] is not None and request["object_id"] not in object_ids:
            raise ValueError("Unknown object in additional observation request")
    return result
