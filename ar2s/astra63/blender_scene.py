"""Standalone Blender executor. Run with --background --python this_file -- job.json."""
import json
from pathlib import Path
import sys

import bpy
import bmesh
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector


def material(name, color, roughness):
    value = bpy.data.materials.new(name)
    value.use_nodes = True
    shader = value.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1.)
    shader.inputs["Roughness"].default_value = roughness
    # Opaque neutral geometry preview, not a reconstruction of transparent optics.
    return value


def build_object(scene, item):
    mesh = bpy.data.meshes.new(item["object_id"] + "_mesh")
    mesh.from_pydata(item["vertices"], [], item["faces"])
    mesh.update()
    obj = bpy.data.objects.new(item["object_id"], mesh)
    scene.collection.objects.link(obj)
    obj.data.materials.append(material(item["object_id"], item["color_rgb"], item["roughness"]))
    # Flat caps, smooth outer/inner walls; no modifier changes metric dimensions.
    for polygon in mesh.polygons:
        polygon.use_smooth = abs(polygon.normal.z) < .99
    place_object(obj, item["T_world_from_object"])
    return obj


def place_object(obj, transform):
    obj.matrix_world = Matrix(transform)


def apply_edit(obj, *, transform=None, color=None):
    """Pose/material edits leave the existing mesh intact; M5 can reuse this operation."""
    if transform is not None:
        place_object(obj, transform)
    if color is not None:
        obj.data.materials[0].node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*color, 1.)


def camera(scene, role, entry):
    data = bpy.data.cameras.new(role)
    data.type = "PERSP"
    data.sensor_fit = "HORIZONTAL"
    data.sensor_width = 36.
    width, height = entry["eye_size"]
    k = entry["K_left"]
    aspect = k[0][0] / k[1][1]
    data.lens = k[0][0] * data.sensor_width / width
    data.shift_x = (width / 2 - k[0][2]) / width
    data.shift_y = (k[1][2] - height / 2) * aspect / width
    data.clip_start, data.clip_end = .01, 100.
    obj = bpy.data.objects.new(role, data)
    scene.collection.objects.link(obj)
    obj.matrix_world = Matrix(entry["T_world_from_blender_camera"])
    return obj


def configure_view(scene, obj, entry):
    scene.camera = obj
    scene.render.resolution_x, scene.render.resolution_y = entry["eye_size"]
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.
    scene.render.pixel_aspect_y = entry["K_left"][0][0] / entry["K_left"][1][1]
    bpy.context.view_layer.update()


def inspect_mesh(obj, item):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    nonmanifold = sum(not edge.is_manifold for edge in bm.edges)
    volume = bm.calc_volume(signed=True)
    bm.free()
    points = [v.co for v in obj.data.vertices]
    extents = [max(p[i] for p in points) - min(p[i] for p in points) for i in range(3)]
    result = {"vertices": len(points), "faces": len(obj.data.polygons), "nonmanifold_edges": nonmanifold,
              "signed_volume_m3": volume, "local_extent_m": extents,
              "finite_closed_material_volume": nonmanifold == 0 and volume > 0}
    if item.get("geometry") == "open_bowl":
        h = item["height_m"]
        hit, location, _, _ = obj.ray_cast(Vector((0, 0, h + .1)), Vector((0, 0, -1)))
        expected = h - item["cavity_depth_m"]
        result["cavity_axis_test"] = {"hit": bool(hit), "hit_z_m": float(location.z) if hit else None,
                                      "expected_floor_z_m": expected,
                                      "open_to_floor": bool(hit and abs(location.z - expected) < 1e-6)}
    return result


def main(job_path):
    root = job_path.parent
    job = json.loads(job_path.read_text())
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 12
    scene.view_settings.view_transform = "Standard"
    scene.world = bpy.data.worlds.new("neutral_world")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (.75, .75, .75, 1.)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = .7
    objects = {item["object_id"]: build_object(scene, item) for item in job["objects"]}
    support = build_object(scene, job["support"])
    lamp_data = bpy.data.lights.new("area_key", "AREA")
    lamp_data.energy, lamp_data.size = 120., 2.
    lamp = bpy.data.objects.new("area_key", lamp_data)
    scene.collection.objects.link(lamp)
    center = Vector(tuple(job["support"]["T_world_from_object"][i][3] for i in range(3)))
    lamp.location = center + Vector((0, 0, 1.8))
    cameras = {role: camera(scene, role, data) for role, data in job["cameras"].items()}
    bpy.context.view_layer.update()
    report = {"blender_version": bpy.app.version_string, "objects": {}, "camera_projection_tests": {},
              "render_engine": scene.render.engine, "render_samples": scene.cycles.samples,
              "physical_robot_created": False, "physics_properties_assigned": False}
    for item in job["objects"]:
        report["objects"][item["object_id"]] = inspect_mesh(objects[item["object_id"]], item)
    report["support"] = inspect_mesh(support, job["support"])
    (root / "renders").mkdir(exist_ok=True)
    for role, entry in job["cameras"].items():
        configure_view(scene, cameras[role], entry)
        errors = []
        for test in entry["projection_test_points"]:
            ndc = world_to_camera_view(scene, cameras[role], Vector(test["world_m"]))
            uv = [ndc.x * entry["eye_size"][0], (1 - ndc.y) * entry["eye_size"][1]]
            error = sum((uv[i] - test["expected_px"][i]) ** 2 for i in range(2)) ** .5
            errors.append(error)
        report["camera_projection_tests"][role] = {"max_error_px": max(errors), "points": len(errors)}
        scene.render.filepath = str(root / "renders" / (role + ".png"))
        scene.render.image_settings.file_format = "PNG"
        bpy.ops.render.render(write_still=True)
    # Keep a calibrated camera active in the saved file.
    configure_view(scene, cameras["ext1"], job["cameras"]["ext1"])
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "scene.blend"))
    (root / "blender_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("CP1_M4_BLENDER_COMPLETE", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
