"""M6 worker: reopen packaged scenes, inspect actual assets, and render anew."""
import importlib.util
import json
from pathlib import Path
import sys

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_obj(path):
    vertices, faces = [], []
    for line in path.read_text().splitlines():
        p = line.split()
        if p and p[0] == 'v':
            vertices.append([float(x) for x in p[1:4]])
        elif p and p[0] == 'f':
            faces.append([int(x.split('/')[0])-1 for x in p[1:]])
    return np.asarray(vertices), faces


def inspect_object(obj, path, transform, spec, helper):
    require(not obj.modifiers and not obj.data.shape_keys and not obj.constraints,
            'Unvalidated modifier/shape key/constraint: ' + obj.name)
    vertices, faces = read_obj(path)
    actual = np.array([v.co[:] for v in obj.data.vertices])
    require(actual.shape == vertices.shape and np.isfinite(actual).all()
            and np.allclose(actual, vertices, atol=1e-7, rtol=0), 'OBJ/Blend vertices mismatch: ' + obj.name)
    require(faces == [list(p.vertices) for p in obj.data.polygons], 'OBJ/Blend topology mismatch: ' + obj.name)
    require(np.allclose(np.array(obj.matrix_world), transform, atol=1e-6, rtol=0), 'Pose mismatch: ' + obj.name)
    report = helper.inspect_mesh(obj, spec)
    require(report['finite_closed_material_volume'], 'Invalid closed material volume: ' + obj.name)
    if 'parameters' in spec:
        p = spec['parameters']
        expected = [p['outer_diameter']['value_m']]*2 + [p['height']['value_m']]
        require(np.allclose(report['local_extent_m'], expected, atol=1e-6, rtol=0), 'Dimension mismatch: ' + obj.name)
    if 'cavity_axis_test' in report:
        require(report['cavity_axis_test']['open_to_floor'], 'Blocked bowl cavity')
    return actual, {**report, 'obj_matches_blend': True, 'pose_matches_manifest': True}


def main(manifest_path, output):
    root = manifest_path.parent
    package = json.loads(manifest_path.read_text())
    helper_spec = importlib.util.spec_from_file_location('checkpoint_helpers', output/'blender_scene.py')
    helper = importlib.util.module_from_spec(helper_spec); helper_spec.loader.exec_module(helper)
    (output/'renders').mkdir()
    result = {'blender_version': bpy.app.version_string, 'scenes': {}, 'success': False}
    for variant, assets in package['scenes'].items():
        bpy.ops.wm.open_mainfile(filepath=str(root/assets['blend']))
        scene = bpy.context.scene
        require(scene.unit_settings.system == 'METRIC' and scene.unit_settings.scale_length == 1, 'Scene unit mismatch')
        require(not bpy.data.libraries, 'Linked Blender libraries prevent standalone use')
        external = [im.name for im in bpy.data.images if im.source in {'FILE', 'TILED', 'MOVIE', 'SEQUENCE'}
                    and not im.packed_file and not im.packed_files]
        require(not external and not bpy.data.cache_files and not bpy.data.movieclips and not bpy.data.sounds,
                'Unpackaged external scene dependencies')
        require(not scene.animation_data and not any(o.animation_data for o in scene.objects), 'Static CP1 scene has animation')
        expected_meshes = {o['object_id'] for o in package['objects']} | {package['support']['object_id']}
        require({o.name for o in scene.objects if o.type == 'MESH'} == expected_meshes, 'Scene mesh scope mismatch')
        require({o.name for o in scene.objects if o.type == 'CAMERA'} == set(package['cameras']), 'Scene camera scope mismatch')
        scene_report = {'objects': {}, 'cameras': {}, 'external_dependencies': [], 'units': 'metres'}
        support = package['support']
        support_matrix = np.asarray(support['T_world_from_object'])
        support_inv = np.linalg.inv(support_matrix)
        points, scene_report['support'] = inspect_object(bpy.data.objects[support['object_id']], root/assets['meshes'][support['object_id']],
                                                       support_matrix, support, helper)
        require(abs(points[:, 2].max()) < 1e-6 and np.isclose(np.ptp(points[:, 2]), support['thickness_m'], atol=1e-6),
                'Support top/thickness mismatch')
        support_min, support_max = points.min(axis=0), points.max(axis=0)
        world_bounds = {}
        for item in package['objects']:
            name = item['object_id']; obj = bpy.data.objects[name]
            transform = np.asarray(item['placement']['T_world_from_object'])
            spec = {**item, 'height_m': item['parameters']['height']['value_m'],
                    'cavity_depth_m': item['parameters']['cavity_depth']['value_m']}
            points, check = inspect_object(obj, root/assets['meshes'][name], transform, spec, helper)
            world = points @ transform[:3, :3].T + transform[:3, 3]
            local = world @ support_inv[:3, :3].T + support_inv[:3, 3]
            gap = float(local[:, 2].min())
            contained = bool(np.all(local[:, :2] >= support_min[:2]-1e-6) and np.all(local[:, :2] <= support_max[:2]+1e-6))
            require(abs(gap) <= 1e-6 and contained, 'Support contact/containment failed: ' + name)
            check['support_contact'] = {'minimum_support_local_z_m': gap, 'inside_patch': contained}
            world_bounds[name] = (world.min(axis=0), world.max(axis=0))
            if variant == 'appearance':
                check['materials'] = [m.name for m in obj.data.materials]
                declared = next((m for m in package['appearance']['materials']['objects'] if m['object_id'] == name), None)
                if declared:
                    shader = obj.data.materials[0].node_tree.nodes.get('Principled BSDF')
                    require(shader is not None, 'Missing transmission shader')
                    for field, socket in (('transmission_weight','Transmission Weight'), ('roughness','Roughness'), ('ior','IOR')):
                        require(np.isclose(shader.inputs[socket].default_value, declared[field], atol=1e-6), 'Material mismatch: ' + field)
                    require(np.allclose(shader.inputs['Base Color'].default_value[:3], declared['base_color_linear_rgb'], atol=1e-6)
                            and shader.inputs['Alpha'].default_value == 1, 'Tint/alpha mismatch')
                    material_output = obj.data.materials[0].node_tree.nodes.get('Material Output')
                    require(any(link.from_node == shader for link in material_output.inputs['Surface'].links), 'Transmission shader is not active')
                    check['assumed_transmission_material_preserved'] = True
                elif name in package['appearance']['coverage'] and package['appearance']['coverage'][name]['observed_vertices']:
                    attr = obj.data.color_attributes.get('observed_color')
                    require(attr is not None and attr.domain == 'POINT' and len(attr.data) == len(points), 'Missing vertex colors')
                    colors = np.array([c.color[:] for c in attr.data])
                    require(np.isfinite(colors).all(), 'Invalid vertex colors')
                    check['vertex_colors_present'] = True
            scene_report['objects'][name] = check
        scene_report['object_separation'] = []
        names = list(world_bounds)
        for i, a in enumerate(names):
            for b in names[i+1:]:
                lo1, hi1 = world_bounds[a]; lo2, hi2 = world_bounds[b]
                disjoint = bool(np.any(hi1 < lo2) or np.any(hi2 < lo1))
                scene_report['object_separation'].append({'objects': [a,b], 'aabb_disjoint': disjoint,
                    'interpretation': 'Disjoint bounds prove separation; overlapping bounds would need a further collision test.'})
        for role, camera in package['cameras'].items():
            obj = bpy.data.objects[role]
            require(np.allclose(np.array(obj.matrix_world), camera['T_world_from_blender_camera'], atol=1e-6, rtol=0), 'Camera pose mismatch')
            helper.configure_view(scene, obj, camera)
            # Fresh grid at multiple depths; expected pixels independently use K.
            cv_to_world = np.linalg.inv(np.asarray(camera['T_left_camera_from_world']))
            k = np.asarray(camera['K_left']); errors = []
            for z in (.5, 1., 2.):
                for x in (-.2, 0., .2):
                    for y in (-.15, 0., .15):
                        cp = np.array([x*z, y*z, z, 1.]); world = cv_to_world @ cp
                        q = k @ cp[:3]; expected = q[:2]/q[2]
                        ndc = world_to_camera_view(scene, obj, Vector(world[:3]))
                        actual = np.array([ndc.x*camera['eye_size'][0], (1-ndc.y)*camera['eye_size'][1]])
                        errors.append(float(np.linalg.norm(expected-actual)))
            require(max(errors) < .01, 'Camera reprojection error exceeds 0.01 px')
            scene_report['cameras'][role] = {'max_error_px': max(errors), 'test_points': len(errors),
                                           'scope': 'Coordinate conversion consistency, not independent calibration accuracy'}
            scene.render.filepath = str(output/'renders'/f'{variant}_{role}.png')
            scene.render.image_settings.file_format = 'PNG'
            bpy.ops.render.render(write_still=True)
        result['scenes'][variant] = scene_report
    result['success'] = True
    (output/'inspection.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    print('CP1_M6_REOPEN_AND_RENDER_VERIFIED', flush=True)


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:]
    main(Path(args[0]).resolve(), Path(args[1]).resolve())
