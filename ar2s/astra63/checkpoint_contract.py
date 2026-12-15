"""CP1-M6 portable asset contract and acceptance boundaries."""
import json
from pathlib import Path
import re

import numpy as np

from .scene_geometry import DIMENSION_FIELDS, blender_camera_transform
from .scene_spec import require, sha256


def load_json(path):
    # Reject NaN/Infinity even in historical evidence.
    def invalid(value):
        raise ValueError(f"Non-finite JSON constant: {value}")
    return json.loads(path.read_text(), parse_constant=invalid)


def local_file(root, name):
    path = Path(name)
    require(not path.is_absolute() and '..' not in path.parts, "Package path must be relative and contained")
    resolved = (root/path).resolve()
    require(resolved.is_relative_to(root.resolve()) and resolved.is_file(), "Missing/escaping package asset")
    return resolved


def rigid_transform(value):
    t = np.asarray(value, float)
    require(t.shape == (4, 4) and np.isfinite(t).all(), "Invalid finite transform")
    require(np.allclose(t[3], [0, 0, 0, 1], atol=1e-7, rtol=0)
            and np.allclose(t[:3, :3].T @ t[:3, :3], np.eye(3), atol=1e-6, rtol=0)
            and np.isclose(np.linalg.det(t[:3, :3]), 1, atol=1e-6, rtol=0),
            "Transform must be rigid; no implicit mesh scale/reflection")
    return t


def validate_candidate(candidate, geometry, spec, measurements):
    require(candidate['schema_version'] == geometry['schema_version'] == 'ar2s.astra63.scene_candidate.v1',
            "Unsupported candidate schema")
    for key in ('objects', 'cameras', 'support', 'target', 'episode_uuid', 'units', 'world_frame'):
        require(candidate[key] == geometry[key], "Appearance/geometry companion mismatch: " + key)
    require(candidate['units'] == measurements['units'] == 'metres', "Units must be metres")
    require(candidate['episode_uuid'] == spec['episode']['uuid'] == measurements['episode_uuid'], "Episode mismatch")
    for key in ('pair_id', 't_init_estimated_capture_ms', 'reference_observation_id'):
        require(candidate['target'][key] == spec['target'][key] == measurements['target'][key], "Initial time mismatch")
    expected = {o['id'] for o in spec['objects'] if o['scope'] == 'reconstruct'}
    ids = [o['object_id'] for o in candidate['objects']]
    require(all(re.fullmatch(r'[A-Za-z0-9_]+', name) for name in ids + [candidate['support']['object_id']] + list(candidate['cameras'])),
            "Unsafe object/camera identifier")
    require(len(ids) == len(expected) and set(ids) == expected, "Object scope/duplicates mismatch")
    measured = {o['object_id']: o for o in measurements['objects']}
    require(set(measured) == expected, "M3 object scope mismatch")
    assumptions = []
    for obj in candidate['objects']:
        rigid_transform(obj['placement']['T_world_from_object'])
        for field, measured_field in DIMENSION_FIELDS.items():
            param = obj['parameters'][field]
            value, known = param['value_m'], measured[obj['object_id']]['dimensions_m'][measured_field]
            require(value is None or np.isfinite(value) and 0 < value <= 2, "Invalid dimension")
            if known is not None:
                require(param['source'] == 'm3_estimate' and value is not None
                        and np.isclose(value, known, atol=1e-9, rtol=0), "Retained M3 dimension changed")
            elif value is not None:
                require(param['source'] == 'modeling_assumption', "Unknown dimension cannot become a measurement")
                assumptions.append({'object_id': obj['object_id'], 'parameter': field, **param})
            else:
                require(param['source'] == 'not_applicable', "Null dimension source mismatch")
        p = obj['parameters']
        require(p['height']['value_m'] is not None and p['outer_diameter']['value_m'] is not None, "Missing exterior dimensions")
        if obj['geometry'] == 'open_bowl':
            require(0 < p['inner_opening_diameter']['value_m'] < p['outer_diameter']['value_m']
                    and 0 < p['cavity_depth']['value_m'] < p['height']['value_m'], "Invalid bowl cavity")
    support = candidate['support']
    require({support['object_id']} == {o['id'] for o in spec['objects'] if o['scope'] == 'support_geometry'},
            "Support scope mismatch")
    t = rigid_transform(support['T_world_from_object'])
    n = np.asarray(measurements['support_plane']['normal_world'])
    require(np.isfinite(n).all() and np.isclose(np.linalg.norm(n), 1, atol=1e-6), "Invalid support normal")
    require(np.allclose(t[:3, 2], n, atol=1e-6, rtol=0)
            and abs(n @ t[:3, 3] + measurements['support_plane']['offset_m']) < 1e-6, "M3 support plane changed")
    require(set(candidate['cameras']) == set(spec['cameras']), "Camera coverage mismatch")
    for role, cam in candidate['cameras'].items():
        for key in ('K_left', 'T_left_camera_from_world', 'eye_size', 'serial'):
            require(cam[key] == spec['cameras'][role][key], "Source calibration changed: " + key)
        rigid_transform(cam['T_left_camera_from_world'])
        k = np.asarray(cam['K_left'])
        require(k.shape == (3, 3) and np.isfinite(k).all() and k[0, 0] > 0 and k[1, 1] > 0
                and np.allclose(k[2], [0, 0, 1]) and k[0, 1] == k[1, 0] == 0, "Invalid pinhole intrinsics")
        require(np.allclose(cam['T_world_from_blender_camera'], blender_camera_transform(cam['T_left_camera_from_world']),
                            atol=1e-6, rtol=0), "OpenCV/Blender camera conversion mismatch")
    return assumptions


def verify_inventory(package, root):
    require(package['schema_version'] == 'ar2s.astra63.checkpoint_scene.v1', "Unsupported scene package")
    entries = package['assets']
    require(len(entries) == len({x['path'] for x in entries}), "Duplicate package asset")
    for item in entries:
        path = local_file(root, item['path'])
        require(path.stat().st_size == item['bytes'] and sha256(path) == item['sha256'], "Package asset checksum mismatch: " + item['path'])
    required = {package['evidence'][k] for k in ('scene_spec', 'measurements', 'source_candidate', 'source_geometry', 'm5_report', 'm5_review', 'build_plan')}
    for variant in package['scenes'].values():
        required.add(variant['blend'])
        required.update(variant['meshes'].values())
    required.update(i['path'] for i in package['observations'])
    require(required <= {x['path'] for x in entries}, "Runtime/evidence reference missing from asset inventory")


def validate_observations(observations, spec):
    expected = {(i['camera_role'], i['observation_id']): i for i in spec['target']['initial_frames']}
    keys = [(i['camera_role'], i['observation_id']) for i in observations]
    require(len(keys) == len(expected) and set(keys) == set(expected), "Initial observation coverage/duplicates mismatch")
    for image in observations:
        reference = expected[(image['camera_role'], image['observation_id'])]
        require(image['eye'] == 'left' and image['frame_index'] == reference['frame_index']
                and image['timing'] == reference['timing'], "Observation time/eye mismatch")
        require([image['width'], image['height']] == spec['cameras'][image['camera_role']]['eye_size'], "Observation size mismatch")


def acceptance(technical_passed, review, assumptions):
    """Export validity never supplies missing real-world acceptance evidence."""
    return {'technical': 'passed' if technical_passed else 'failed',
            'package_ready': bool(technical_passed), 'checkpoint1': 'not_accepted',
            'independent_geometry_acceptance': 'not_performed', 'independent_metric_accuracy': 'not_verified',
            'mujoco_physics_ready': False, 'upstream_M5_decision': review['decision'],
            'unresolved': review['unresolved'], 'assumed_dimensions': assumptions,
            'next_evidence_needed': 'Independent review/measurement of real object shape and layout; M5 fitting views are not held-out validation.'}
