"""M4 local executor used by M5; only named objects are rebuilt or moved."""
import importlib.util
import json
from pathlib import Path
import sys

import bpy


def main(path):
    root = path.parent
    job = json.loads(path.read_text())
    bpy.ops.wm.open_mainfile(filepath=job["source_scene"])
    module_spec = importlib.util.spec_from_file_location("m4_edit_helpers", root/"blender_scene.py")
    helper = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(helper)
    scene = bpy.context.scene
    for edit in job["operations"]:
        obj = bpy.data.objects[edit["object_id"]]
        if edit["geometry_changed"]:
            bpy.data.objects.remove(obj, do_unlink=True)
            helper.build_object(scene, edit)
        else:
            helper.place_object(obj, edit["T_world_from_object"])
    bpy.context.view_layer.update()
    report = {"objects": {}, "modified_object_ids": [e["object_id"] for e in job["operations"]],
              "camera_parameters_changed": False, "support_changed": False}
    for spec in job["object_specs"]:
        report["objects"][spec["object_id"]] = helper.inspect_mesh(bpy.data.objects[spec["object_id"]], spec)
    (root/"renders").mkdir()
    for role, camera in job["cameras"].items():
        helper.configure_view(scene, bpy.data.objects[role], camera)
        scene.render.filepath = str(root/"renders"/(role+".png"))
        bpy.ops.render.render(write_still=True)
    helper.configure_view(scene, bpy.data.objects["ext1"], job["cameras"]["ext1"])
    bpy.ops.wm.save_as_mainfile(filepath=str(root/"scene.blend"))
    (root/"blender_edit_report.json").write_text(json.dumps(report, indent=2)+'\n')


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--")+1]).resolve())
