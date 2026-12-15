"""M4 local scene edits with immutable source assets, called by M5."""
import json
from pathlib import Path
import shutil
import subprocess

import cv2
import numpy as np

from .astra_client import write_json
from .refinement_evidence import asset
from .scene_builder import write_obj
from .scene_spec import require, sha256


def execute(source_path, candidate, plan, operations, output, blender, reference_images):
    require(not output.exists(), "Use a fresh edit output")
    output.mkdir(parents=True)
    source = json.loads(source_path.read_text())
    require("appearance" not in source, "Edit the low-poly geometry companion, then regenerate appearance")
    (output/"meshes").mkdir()
    for obj in source["objects"]:
        shutil.copyfile(asset(source_path.parent, obj["mesh"]), output/obj["mesh"])
    support_name = source["support"]["object_id"] + ".obj"
    shutil.copyfile(asset(source_path.parent, "meshes/"+support_name), output/"meshes"/support_name)
    for edit in operations:
        if edit["geometry_changed"]:
            write_obj(output/"meshes"/(edit["object_id"]+".obj"), edit["vertices"], edit["faces"])
    job = {"source_scene": str(asset(source_path.parent, source["scene"])), "operations": operations,
           "cameras": candidate["cameras"], "object_specs": [
               {"object_id": obj["object_id"], "geometry": obj["geometry"], "height_m": obj["parameters"]["height"]["value_m"],
                "cavity_depth_m": obj["parameters"]["cavity_depth"]["value_m"]} for obj in candidate["objects"]]}
    write_json(output/"edit_job.json", job)
    write_json(output/"build_plan.json", plan)
    for name in ("blender_scene_edit.py", "blender_scene.py"):
        shutil.copyfile(Path(__file__).with_name(name), output/name)
    command = [blender, "--background", "--factory-startup", "--python", str(output/"blender_scene_edit.py"), "--", str(output/"edit_job.json")]
    write_json(output/"blender_command.json", command)
    with (output/"blender.log").open('w') as stream:
        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=600)
    require(result.returncode == 0, "Local Blender edit failed; see blender.log")
    report = json.loads((output/"blender_edit_report.json").read_text())
    for obj in candidate["objects"]:
        check = report["objects"][obj["object_id"]]
        require(check["finite_closed_material_volume"], "Edited mesh has invalid material volume/topology")
        expected = [obj["parameters"]["outer_diameter"]["value_m"]]*2 + [obj["parameters"]["height"]["value_m"]]
        require(np.allclose(check["local_extent_m"], expected, atol=1e-6), "Edited dimensions mismatch")
        if obj["geometry"] == "open_bowl":
            require(check["cavity_axis_test"]["open_to_floor"], "Edited bowl opening blocked")
    candidate["blender_job"] = "edit_job.json"
    for role, path in reference_images.items():
        real = cv2.imread(str(path))
        render = cv2.imread(str(output/candidate["renders"][role]["render"]))
        require(real is not None and render is not None and real.shape == render.shape, "Bad edited comparison images")
        cv2.imwrite(str(output/candidate["renders"][role]["comparison"]), np.hstack((real, render)))
    candidate["refinement_source"] = {"candidate_sha256": sha256(source_path), "edit_objects": [e["object_id"] for e in operations],
                                      "note": "Local edits; source plan landmarks are historical. Reproduce through M5 edits, not standalone M4 landmark fitting."}
    write_json(output/"scene_candidate.json", candidate)
    return output/"scene_candidate.json"
