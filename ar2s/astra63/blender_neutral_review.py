"""Read-only geometry review renders: opaque magenta, scene and isolated objects.

Temporary shader/visibility changes exist only in this Blender process. Never
save the source scene or use neutral shaders as the delivered appearance.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import bpy
import numpy as np


def signature(obj):
    vertices = np.array([v.co[:] for v in obj.data.vertices], dtype=np.float32)
    # Include face boundaries as well as indices; material assignments excluded.
    topology = np.array([x for face in obj.data.polygons for x in (len(face.vertices), *face.vertices)], np.int32)
    return {"mesh_sha256": hashlib.sha256(vertices.tobytes()+topology.tobytes()).hexdigest(),
            "matrix_world": [list(row) for row in obj.matrix_world]}


def main(path):
    root = path.parent
    job = json.loads(path.read_text())
    bpy.ops.wm.open_mainfile(filepath=job["source_scene"])
    source_sha = hashlib.sha256(Path(job["source_scene"]).read_bytes()).hexdigest()
    module_spec = importlib.util.spec_from_file_location("m5_neutral_helpers", root/"blender_scene.py")
    helper = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(helper)
    scene = bpy.context.scene
    original = {name: signature(bpy.data.objects[name]) for name in job["object_ids"]}
    cameras_before = {role: {"transform": [list(row) for row in bpy.data.objects[role].matrix_world],
                            "intrinsics": [getattr(bpy.data.objects[role].data, name) for name in
                                           ("lens", "sensor_width", "shift_x", "shift_y")]}
                      for role in job["cameras"]}
    material = bpy.data.materials.new("M5_review_only_opaque_magenta")
    material.use_nodes = True
    material.node_tree.nodes.clear()
    diffuse = material.node_tree.nodes.new("ShaderNodeBsdfDiffuse")
    diffuse.inputs["Color"].default_value = (1., 0., 1., 1.)
    diffuse.inputs["Roughness"].default_value = 1.
    output = material.node_tree.nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(diffuse.outputs["BSDF"], output.inputs["Surface"])
    for name in job["object_ids"]:
        obj = bpy.data.objects[name]
        obj.data.materials.clear()
        obj.data.materials.append(material)
        for face in obj.data.polygons:
            face.material_index = 0
    meshes = [obj for obj in scene.objects if obj.type == "MESH"]
    visibility = {obj.name: obj.hide_render for obj in meshes}
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 32
    scene.cycles.use_denoising = False
    scene.render.image_settings.file_format = "PNG"
    (root/"renders").mkdir()
    for role, entry in job["cameras"].items():
        camera = bpy.data.objects[role]
        if not np.allclose(np.array(camera.matrix_world), entry["T_world_from_blender_camera"], atol=1e-6, rtol=0):
            raise ValueError("Neutral view camera transform disagrees with candidate")
        helper.configure_view(scene, camera, entry)
        for obj in meshes:
            obj.hide_render = visibility[obj.name]
        scene.render.filepath = str(root/"renders"/(role+"_scene.png"))
        bpy.ops.render.render(write_still=True)
        for name in job["object_ids"]:
            for obj in meshes:
                obj.hide_render = obj.name != name
            scene.render.filepath = str(root/"renders"/f"{role}_{name}.png")
            bpy.ops.render.render(write_still=True)
    for obj in meshes:
        obj.hide_render = visibility[obj.name]
    after = {name: signature(bpy.data.objects[name]) for name in job["object_ids"]}
    if original != after:
        raise ValueError("Neutral review changed geometry or pose")
    for role, before in cameras_before.items():
        cam = bpy.data.objects[role]
        assert before["transform"] == [list(row) for row in cam.matrix_world]
        assert before["intrinsics"] == [getattr(cam.data, name) for name in ("lens", "sensor_width", "shift_x", "shift_y")]
    assert source_sha == hashlib.sha256(Path(job["source_scene"]).read_bytes()).hexdigest()
    report = {"mode": "opaque_magenta_diffuse_geometry_review", "source_scene_sha256": source_sha,
              "source_scene_unchanged": True, "geometry_and_poses_unchanged": True, "cameras_unchanged": True,
              "objects": original, "color_linear_rgba": [1., 0., 1., 1.], "samples": 32,
              "scene_views": "all target objects plus original support", "isolated_views": "target only, support/other objects hidden",
              "appearance_policy": "No textures, transmission or specular material. Diagnostic only; source appearance retained.",
              "blender_version": bpy.app.version_string}
    (root/"neutral_report.json").write_text(json.dumps(report, indent=2)+'\n')
    print("M5_NEUTRAL_REVIEW_RENDERED", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--")+1]).resolve())
