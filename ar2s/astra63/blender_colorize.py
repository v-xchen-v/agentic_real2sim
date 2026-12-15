"""Blender worker: visible calibrated projection to actual per-vertex colors."""
import importlib.util
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from mathutils import Vector


def refine_object(obj, config, helper, spec, density_module):
    before = helper.inspect_mesh(obj, spec)
    mesh = obj.data
    mesh.calc_loop_triangles()
    polygons = np.array([t.polygon_index for t in mesh.loop_triangles])
    vertices, triangles, parents, report = density_module.refine_mesh(
        [v.co[:] for v in mesh.vertices], [t.vertices[:] for t in mesh.loop_triangles],
        max_edge_m=config["max_edge_m"], max_faces=config["max_faces_per_object"],
        metric_linear=np.array(obj.matrix_world)[:3, :3])
    refined = bpy.data.meshes.new(obj.name + "_metric_visual_mesh")
    refined.from_pydata(vertices.tolist(), [], triangles.tolist())
    refined.update()
    for material in mesh.materials:
        refined.materials.append(material)
    for p, source in zip(refined.polygons, polygons[parents]):
        p.material_index = mesh.polygons[int(source)].material_index
        p.use_smooth = mesh.polygons[int(source)].use_smooth
    obj.data = refined
    bpy.context.view_layer.update()
    after = helper.inspect_mesh(obj, spec)
    if (not after["finite_closed_material_volume"]
            or not np.allclose(before["local_extent_m"], after["local_extent_m"], atol=1e-7, rtol=0)
            or not np.isclose(before["signed_volume_m3"], after["signed_volume_m3"], rtol=1e-5, atol=1e-12)):
        raise ValueError(f"Metric refinement changed geometry or topology: {obj.name}")
    actual = np.array([v.co[:] for v in refined.vertices])
    lengths = density_module.edge_data(actual, triangles, np.array(obj.matrix_world)[:3, :3])[2]
    report["stored_max_edge_m"] = float(lengths.max())
    if report["target_met"] and lengths.max() > config["max_edge_m"] * (1 + 1e-5):
        raise ValueError("Stored mesh exceeds requested edge length beyond float tolerance")
    report["geometry_preserved"] = True
    report["signed_volume_relative_change"] = after["signed_volume_m3"] / before["signed_volume_m3"] - 1
    return report


def transmission_material(obj, item):
    material = obj.data.materials[0]
    shader = material.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*item["base_color_linear_rgb"], 1.)
    shader.inputs["Transmission Weight"].default_value = item["transmission_weight"]
    shader.inputs["Roughness"].default_value = item["roughness"]
    shader.inputs["IOR"].default_value = item["ior"]
    shader.inputs["Alpha"].default_value = 1.  # Physical transmission, not alpha cutout.
    material.node_tree.links.new(shader.outputs["BSDF"], material.node_tree.nodes.get("Material Output").inputs["Surface"])


def main(job_path):
    root = job_path.parent
    job = json.loads(job_path.read_text())
    bpy.ops.wm.open_mainfile(filepath=job["source_scene"])
    scene = bpy.context.scene
    module_spec = importlib.util.spec_from_file_location("m4_helpers", root / "blender_scene.py")
    helper = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(helper)
    density_spec = importlib.util.spec_from_file_location("metric_mesh_density", root / "mesh_density.py")
    density_module = importlib.util.module_from_spec(density_spec)
    density_spec.loader.exec_module(density_module)
    density = job.get("density", {"mode": "legacy-simple"})
    materials = job.get("materials", {})
    sources = []
    for camera in job["sources"]:
        arrays = np.load(root / camera["arrays"])
        sources.append((camera, arrays))
    report = {"method": "calibrated_visible_vertex_projection", "objects": {},
              "shader": "unlit observed colors with baked illumination; explicit tinted transmission materials use Principled BSDF, optical values are assumptions",
              "unobserved_surface_policy": "retain base material color; mark unobserved, never hallucinate photo evidence",
              "geometry_policy": "metric triangle edge refinement for all target objects, or explicit legacy SIMPLE; no smoothing/shape/pose or camera changes",
              "density": {"config": density, "objects": {}, "scope": "all reconstructed target objects; support patch excluded"},
              "blender_version": bpy.app.version_string}
    original_matrices = {name: [list(row) for row in bpy.data.objects[name].matrix_world] for name in job["object_ids"]}
    for name in job["object_ids"]:
        obj = bpy.data.objects[name]
        eligible = any(arrays[name].any() for _, arrays in sources)
        if density["mode"] == "max-edge":
            report["density"]["objects"][name] = refine_object(obj, density, helper, job["object_specs"][name], density_module)
            print(f"DENSITY {name}: {json.dumps(report['density']['objects'][name])}", flush=True)
        elif eligible:
            bpy.context.view_layer.objects.active = obj
            modifier = obj.modifiers.new("color_sampling_density", "SUBSURF")
            modifier.subdivision_type = "SIMPLE"
            modifier.levels = 3
            bpy.ops.object.modifier_apply(modifier=modifier.name)
    report["density"]["all_targets_met"] = (all(v["target_met"] for v in report["density"]["objects"].values())
                                                 if density["mode"] == "max-edge" else None)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    (root / "meshes").mkdir()
    for name in job["object_ids"]:
        obj = bpy.data.objects[name]
        n = len(obj.data.vertices)
        local = np.array([v.co[:] for v in obj.data.vertices])
        normals = np.array([v.normal[:] for v in obj.data.vertices])
        transform = np.array(obj.matrix_world)
        points = local @ transform[:3, :3].T + transform[:3, 3]
        normals = normals @ transform[:3, :3].T
        shader = obj.data.materials[0].node_tree.nodes.get("Principled BSDF")
        base_color = list(shader.inputs["Base Color"].default_value)
        if name in materials:
            base_color = [*materials[name]["base_color_linear_rgb"], 1.]
        colors = np.tile(base_color, (n, 1)).astype(np.float32)
        winners = np.zeros(n, np.int32)
        scores = np.zeros(n)
        rejection = {}
        for source_index, (camera, arrays) in enumerate(sources, start=1):
            mask = arrays[name]
            image = arrays["rgb_linear"]
            height, width = mask.shape
            t = np.array(camera["T_left_camera_from_world"])
            k = np.array(camera["K_left"])
            cp = points @ t[:3, :3].T + t[:3, 3]
            q = cp @ k.T
            uv = q[:, :2] / q[:, 2:3]
            center = np.linalg.inv(t)[:3, 3]
            directions = center - points
            distance = np.linalg.norm(directions, axis=1)
            facing = np.sum(normals * directions / distance[:, None], axis=1)
            valid = (cp[:, 2] > 0) & (uv[:, 0] >= 0) & (uv[:, 0] < width-1) & (uv[:, 1] >= 0) & (uv[:, 1] < height-1) & (facing > .15)
            ids = np.where(valid)[0]
            xy = np.floor(uv[ids]).astype(int)
            inside = mask[xy[:, 1], xy[:, 0]] & mask[xy[:, 1]+1, xy[:, 0]] & mask[xy[:, 1], xy[:, 0]+1] & mask[xy[:, 1]+1, xy[:, 0]+1]
            ids = ids[inside]
            visible_count = 0
            for idx in ids:
                if facing[idx] <= scores[idx]:
                    continue
                ray = points[idx] - center
                ray /= distance[idx]
                hit, location, _, _, hit_obj, _ = scene.ray_cast(depsgraph, Vector(center), Vector(ray), distance=float(distance[idx] + .0002))
                if not hit or hit_obj.original != obj.original or np.linalg.norm(np.array(location) - points[idx]) > .0002:
                    continue
                visible_count += 1
                x, y = uv[idx]
                ix, iy = int(x), int(y)
                ax, ay = x - ix, y - iy
                rgb = ((1-ax)*(1-ay)*image[iy, ix] + ax*(1-ay)*image[iy, ix+1]
                       + (1-ax)*ay*image[iy+1, ix] + ax*ay*image[iy+1, ix+1])
                colors[idx, :3] = rgb
                scores[idx], winners[idx] = facing[idx], source_index
            rejection[camera["role"]] = {"eligible_mask_pixels": int(mask.sum()), "vertices_in_mask_and_front_facing": len(ids),
                                          "visible_updates": visible_count}
        observed = winners > 0
        area = sum(poly.area for poly in obj.data.polygons)
        observed_area = sum(poly.area * float(observed[list(poly.vertices)].mean()) for poly in obj.data.polygons)
        if observed.any():
            attr = obj.data.color_attributes.new(name="observed_color", type="FLOAT_COLOR", domain="POINT")
            attr.data.foreach_set("color", colors.ravel())
            source_attr = obj.data.attributes.new(name="color_source_view", type="INT", domain="POINT")
            source_attr.data.foreach_set("value", winners)
            nodes = obj.data.materials[0].node_tree.nodes
            links = obj.data.materials[0].node_tree.links
            color_node = nodes.new("ShaderNodeVertexColor")
            color_node.layer_name = "observed_color"
            emission = nodes.new("ShaderNodeEmission")
            emission.inputs["Strength"].default_value = 1.
            links.new(color_node.outputs["Color"], emission.inputs["Color"])
            links.new(emission.outputs["Emission"], nodes.get("Material Output").inputs["Surface"])
        if name in materials:
            if observed.any():
                raise ValueError("Translucent material cannot be mixed with projected background colors")
            transmission_material(obj, materials[name])
        report["objects"][name] = {"vertices": n, "observed_vertices": int(observed.sum()),
            "observed_vertex_fraction": float(observed.mean()), "approx_observed_area_fraction": observed_area/area,
            "view_assignment": {camera["role"]: int((winners == i).sum()) for i, (camera, _) in enumerate(sources, start=1)},
            "diagnostics": rejection, "status": "partially_observed_vertex_colors" if observed.any() else "base_color_only_no_eligible_surface",
            "unique_observed_rgb_8bit": len(np.unique(np.uint8(np.clip(colors[observed, :3], 0, 1)*255), axis=0)) if observed.any() else 0,
            "local_extent_m": (local.max(axis=0) - local.min(axis=0)).tolist(),
            "transform_unchanged": original_matrices[name] == [list(row) for row in obj.matrix_world]}
        report["objects"][name]["mesh_check"] = helper.inspect_mesh(obj, job["object_specs"][name])
        if name in materials:
            report["objects"][name]["status"] = "assumed_tinted_transmission_material"
            report["objects"][name]["material"] = materials[name]
            report["objects"][name]["material_export"] = "scene.blend and scene_candidate.json; OBJ RGB contains tint only, not transmission"
        if job["object_specs"][name]["geometry"] == "closed_revolution":
            top = np.isclose(local[:, 2], job["object_specs"][name]["height_m"], atol=1e-7, rtol=0)
            top_faces = [p for p in obj.data.polygons if top[list(p.vertices)].all()]
            top_area = sum(p.area for p in top_faces)
            report["objects"][name]["lid_diagnostic"] = {
                "vertices": int(top.sum()), "observed_vertices": int((observed & top).sum()),
                "approx_observed_area_fraction": sum(p.area * float(observed[list(p.vertices)].mean())
                    for p in top_faces) / top_area if top_area else 0.,
                "interpretation": "Flat geometric lid; observed highlights/tab appearance are baked colors, not recovered relief or metal BRDF"}
        # RGB on OBJ vertex records is a common extension; .blend stores explicit attributes.
        rgb = np.clip(colors[:, :3], 0, 1)
        srgb = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * rgb ** (1/2.4) - .055)
        with (root / "meshes" / (name + ".obj")).open("w") as stream:
            stream.write("# object-local metres; vertex RGB in sRGB; not a UV texture\n")
            for xyz, color in zip(local, srgb):
                stream.write("v " + " ".join(f"{v:.9g}" for v in [*xyz, *color]) + "\n")
            for face in obj.data.polygons:
                stream.write("f " + " ".join(str(v+1) for v in face.vertices) + "\n")
        np.savez_compressed(root / (name + "_color_evidence.npz"), source_view=winners, incidence_score=scores)
    (root / "renders").mkdir()
    if materials:
        scene.cycles.samples = 64
        scene.cycles.transmission_bounces = 8
    report["render_samples"] = scene.cycles.samples
    report["transmission_bounces"] = scene.cycles.transmission_bounces
    for role, entry in job["cameras"].items():
        helper.configure_view(scene, bpy.data.objects[role], entry)
        scene.render.filepath = str(root / "renders" / (role + ".png"))
        bpy.ops.render.render(write_still=True)
    helper.configure_view(scene, bpy.data.objects["ext1"], job["cameras"]["ext1"])
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "scene.blend"))
    (root / "appearance_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("CP1_M4_VERTEX_COLOR_COMPLETE", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--") + 1]).resolve())
