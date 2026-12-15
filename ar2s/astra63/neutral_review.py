"""Render neutral diagnostic views without changing the delivered scene."""
import json
from pathlib import Path
import shutil
import subprocess

from .astra_client import write_json
from .refinement_evidence import asset
from .scene_spec import require, sha256


def render_neutral(geometry_path, output, blender):
    geometry = json.loads(geometry_path.read_text())
    require(not output.exists(), "Use a fresh neutral-render directory")
    output.mkdir(parents=True)
    source_scene = asset(geometry_path.parent, geometry["scene"])
    original_hash = sha256(source_scene)
    job = {"source_scene": str(source_scene), "source_candidate_sha256": sha256(geometry_path),
           "object_ids": [o["object_id"] for o in geometry["objects"]], "cameras": geometry["cameras"]}
    write_json(output/"neutral_job.json", job)
    for name in ("blender_neutral_review.py", "blender_scene.py"):
        shutil.copyfile(Path(__file__).with_name(name), output/name)
    command = [blender, "--background", "--factory-startup", "--python", str(output/"blender_neutral_review.py"),
               "--", str(output/"neutral_job.json")]
    write_json(output/"blender_command.json", command)
    with (output/"blender.log").open('w') as stream:
        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=600)
    require(result.returncode == 0 and (output/"neutral_report.json").is_file(), "Neutral rendering failed; see blender.log")
    report = json.loads((output/"neutral_report.json").read_text())
    require(sha256(source_scene) == original_hash == report["source_scene_sha256"], "Source scene changed during review")
    require(all(report[key] for key in ("geometry_and_poses_unchanged", "cameras_unchanged", "source_scene_unchanged")),
            "Neutral render violated invariants")
    for role in geometry["cameras"]:
        require((output/"renders"/f"{role}_scene.png").is_file(), "Missing neutral scene render")
        for oid in job["object_ids"]:
            require((output/"renders"/f"{role}_{oid}.png").is_file(), "Missing isolated neutral render")
    return output
