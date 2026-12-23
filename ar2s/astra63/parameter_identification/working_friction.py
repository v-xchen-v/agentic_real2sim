"""The M8 report owns selection. M9 consumes one checked candidate from that report."""
from ..astra_client import write_json
from ..checkpoint_contract import load_json, local_file
from ..scene_spec import require, sha256
from .scoring import select


FILENAME = "working_friction.json"
FILES = {
    "override": "override.json", "states": "cache/states.npz", "contacts": "cache/contacts.npz",
    "catalogue": "catalogue.json", "score": "score.json",
}


def check_assets(root, manifest, names=None):
    """A full audit checks everything. Search only reads its own inputs."""
    assets = {item["path"]: item for item in manifest["assets"]}
    require(len(assets) == len(manifest["assets"]) and FILENAME not in assets, "Invalid M8 inventory")
    for name in assets if names is None else names:
        require(name in assets, f"Missing M8 asset declaration: {name}")
        require((root / name).is_file(), f"Missing M8 asset: {name}")
        path = local_file(root, name)
        item = assets[name]
        require(path.stat().st_size == item["bytes"] and sha256(path) == item["sha256"],
                f"Changed M8 asset: {name}")
    return assets


def _expected(root, manifest):
    """Derive the portable fields from the sealed inventory, never from a proposed handoff."""
    assets = {row["path"]: row["sha256"] for row in manifest["assets"]}

    def ref(name):
        require(name in assets, f"Missing M8 asset declaration: {name}")
        return {"path": name, "sha256": assets[name]}

    require(manifest["report"] == "identification_report.json", "Unexpected M8 report path")
    for name in (manifest["report"], "config.json", "pre_search.json"):
        require(name in assets, f"Missing M8 asset declaration: {name}")
    report = load_json(root / manifest["report"])
    config = load_json(root / "config.json")
    pre = load_json(root / "pre_search.json")
    require(pre["config_sha256"] == assets["config.json"], "M8 scan configuration changed")
    require(report["schema_version"] == manifest["schema_version"] and
            report["status"] == manifest["status"] == report["selection"]["status"],
            "M8 report and manifest disagree")
    candidates = report["candidates"]
    require([c["multiplier"] for c in candidates] == config["friction_multipliers"] and
            len(candidates) == report["physics_rollouts"] == manifest["physics_rollouts"] and
            len({c["id"] for c in candidates}) == len(candidates), "M8 candidate grid changed")
    # Reuse M8's fit-only ranking. Holdout affects the diagnosis only, never the winner.
    choice = report["selection"]
    verified = select(candidates, config, pre["baseline_max_precontact_joint_rms_rad"])
    for key in ("selected_by_fit_only", "selected_multiplier", "status", "near_optimal_grid_multipliers"):
        require(choice[key] == verified[key], f"Inconsistent M8 selection: {key}")

    cid, multiplier = choice["selected_by_fit_only"], choice["selected_multiplier"]
    candidate = next(c for c in candidates if c["id"] == cid)
    folder = f"candidates/{cid}"
    require(cid == "mu_" + format(multiplier, ".2f").replace(".", "p") and
            candidate["artifacts"] == folder, "M8 candidate directory mismatch")
    available = choice["status"] in ("range_only", "conditional_fit")
    result = {
        "schema_version": "ar2s.astra63.working_friction_handoff.v1",
        "episode_uuid": manifest["episode_uuid"],
        "status": "provisional_working_candidate" if available else "unavailable",
        "sources": {
            "identification": {"path": "identification.json", "sha256": sha256(root / "identification.json")},
            "report": ref(manifest["report"]), "frozen_search_config": ref("config.json"),
        },
        "original_identification_status": choice["status"],
        "near_equivalent_grid_multipliers": choice["near_optimal_grid_multipliers"],
        "real_material_coefficient_identified": False,
        "candidate_inputs": [],
    }
    if not available:
        return result  # Preserve unsuccessful scans without promoting a diagnostic candidate.

    working = {"role": "working_candidate", "id": cid, "multiplier": multiplier}
    for key, filename in FILES.items():
        working[key] = ref(f"{folder}/{filename}")
    require(working["states"]["sha256"] == candidate["state_sha256"], "M8 report state digest mismatch")
    override = load_json(local_file(root, working["override"]["path"]))
    require(override["multiplier"] == multiplier, f"{cid}: override multiplier mismatch")
    require([p["geom"] for p in override["overrides"]] == config["pad_geom_names"],
            f"{cid}: unexpected pad geometry")
    for pad in override["overrides"]:
        sliding, torsion, rolling = pad["before"]
        require(pad["after"] == [sliding * multiplier, torsion, rolling],
                f"{cid}: friction differs from multiplier for {pad['geom']}")
    require(load_json(local_file(root, working["score"]["path"]))["summary"] == candidate["score"],
            f"{cid}: score differs from report")
    result.update(selected_candidate_id=cid, selected_multiplier=multiplier, candidate_inputs=[working])
    return result


def write_manifest(root, manifest):
    """Only called inside a new, private staging directory before it is published."""
    manifest["working_friction"] = FILENAME
    write_json(root / "identification.json", manifest)
    # The handoff hashes the final manifest, so the manifest cannot also hash the handoff.
    write_json(root / FILENAME, _expected(root, manifest))


def read_handoff(root, manifest):
    """Compare the stored handoff with the report, allowing historical diagnostic entries."""
    require(manifest["schema_version"] == "ar2s.astra63.parameter_identification.v1", "Unsupported M8 bundle")
    require(manifest.get("working_friction", FILENAME) == FILENAME, "Unexpected M8 handoff filename")
    saved = load_json(root / FILENAME)
    expected = _expected(root, manifest)
    require(isinstance(saved, dict) and isinstance(saved.get("candidate_inputs"), list),
            f"{FILENAME}: missing candidate_inputs")
    for key, value in expected.items():
        if key != "candidate_inputs":
            require(saved.get(key) == value, f"{FILENAME}: mismatch in {key}")
    working = [c for c in saved["candidate_inputs"] if isinstance(c, dict) and c.get("role") == "working_candidate"]
    require(len(working) == len(expected["candidate_inputs"]), f"{FILENAME}: unexpected working candidate count")
    if working:
        for key, value in expected["candidate_inputs"][0].items():
            require(working[0].get(key) == value, f"{FILENAME}: {key} does not match {saved['selected_candidate_id']}")
    return expected
