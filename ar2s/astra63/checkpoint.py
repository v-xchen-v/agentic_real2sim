"""CP1-M6 export and deterministic verification; never auto-accept real geometry."""
from __future__ import annotations

import argparse
from copy import deepcopy
import os
from pathlib import Path
import shutil
import subprocess
import time

import cv2
import numpy as np

from .astra_client import write_json
from .checkpoint_contract import acceptance, load_json, local_file, validate_candidate, validate_observations, verify_inventory
from .measurements import load_inputs, checksum_directory
from .refinement_contract import validate_review
from .scene_builder import load_measurements
from .scene_spec import require, sha256


def verify_package(manifest_path, output, blender):
    """Only package-local data is required; output is fresh and scenes read-only."""
    manifest_path, output = manifest_path.resolve(), output.resolve()
    require(not output.exists(), 'Verification output exists; use a fresh directory')
    root = manifest_path.parent
    package = load_json(manifest_path)
    verify_inventory(package, root)
    evidence = package['evidence']
    candidate, geometry, spec, measurements = [load_json(local_file(root, evidence[k])) for k in
        ('source_candidate', 'source_geometry', 'scene_spec', 'measurements')]
    assumed = validate_candidate(candidate, geometry, spec, measurements)
    for key in ('episode_uuid', 'target', 'units', 'world_frame', 'cameras', 'support'):
        require(package[key] == candidate[key], 'Package/candidate metadata mismatch: ' + key)
    require(package['objects'] == [{k:v for k,v in obj.items() if k != 'mesh'} for obj in candidate['objects']],
            'Package object metadata differs from source candidate')
    require(package['appearance'] == {key:candidate['appearance'][key] for key in ('method','shader','coverage','materials')},
            'Package appearance differs from source candidate')
    require(set(package['scenes']) == {'appearance','geometry'}, 'Both scene variants are required')
    review = load_json(local_file(root, evidence['m5_review']))
    validate_review(review, {**candidate, 'review_observations': {
        i['camera_role']: i['observation_id'] for i in package['observations']}})
    validate_observations(package['observations'], spec)
    for image in package['observations']:
        require(sha256(local_file(root, image['path'])) == image['sha256'], 'Observation hash mismatch')
    executable = shutil.which(blender)
    require(executable is not None, 'Missing Blender executable')
    output.mkdir(parents=True)
    started = time.monotonic()
    report = {'schema_version': 'ar2s.astra63.checkpoint_validation.v1', 'module': 'CP1-M6', 'success': False,
              'model_calls': 0, 'package_manifest_sha256': sha256(manifest_path),
              'thresholds': {'mesh_dimension_tolerance_m': 1e-6, 'support_contact_tolerance_m': 1e-6,
                             'camera_conversion_max_error_px': .01},
              'limitations': ['Technical checks test internal consistency; they are not independent real-world geometry measurements.',
                  'The two initial fitting cameras are reused; no held-out view is available.',
                  'Support is a finite assumed patch, not reconstructed full background.',
                  'No robot, collision decomposition, mass, inertia or friction has been validated for MuJoCo.'],
              'source_code_sha256': {name: sha256(Path(__file__).with_name(name)) for name in
                                    ('checkpoint.py', 'checkpoint_contract.py', 'blender_checkpoint.py', 'blender_scene.py')}}
    try:
        for name in ('blender_checkpoint.py', 'blender_scene.py'):
            shutil.copyfile(Path(__file__).with_name(name), output/name)
        command = [executable, '--background', '--factory-startup', '--python', str(output/'blender_checkpoint.py'),
                   '--', str(manifest_path), str(output)]
        write_json(output/'blender_command.json', command)
        with (output/'blender.log').open('w') as stream:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=600)
        require(result.returncode == 0 and (output/'inspection.json').is_file(), 'Blender package verification failed; see blender.log')
        inspection = load_json(output/'inspection.json')
        require(inspection['success'], 'Blender inspection incomplete')
        verify_inventory(package, root)  # Ensure loading/rendering never mutates packaged assets.
        comparisons = []
        for image in package['observations']:
            role = image['camera_role']
            real = cv2.imread(str(local_file(root, image['path'])))
            render = cv2.imread(str(output/'renders'/f'appearance_{role}.png'))
            require(real is not None and render is not None and real.shape == render.shape
                    and [real.shape[1], real.shape[0]] == package['cameras'][role]['eye_size'], 'Comparison size mismatch')
            panels = []
            for label, frame in (('REAL INITIAL FRAME', real), ('REOPENED PACKAGED SCENE', render)):
                panel = cv2.copyMakeBorder(frame, 36, 0, 0, 0, cv2.BORDER_CONSTANT, value=(245,245,245))
                cv2.putText(panel, label, (12,25), cv2.FONT_HERSHEY_SIMPLEX, .7, (20,20,20), 1)
                panels.append(panel)
            name = f'renders/{role}_comparison.jpg'
            require(cv2.imwrite(str(output/name), np.hstack(panels), [cv2.IMWRITE_JPEG_QUALITY, 90]), 'Comparison write failed')
            comparisons.append({'camera_role': role, 'path': name, 'observation_id': image['observation_id'], 'sha256': sha256(output/name)})
        report.update({'success': True, 'asset_count_verified': len(package['assets']), 'source_assets_unchanged': True,
                       'inspection': 'inspection.json', 'comparisons': comparisons,
                       'acceptance': acceptance(True, review, assumed)})
        return report
    except Exception as exc:
        report['error'] = str(exc)
        report['acceptance'] = acceptance(False, review, assumed)
        raise
    finally:
        report['elapsed_seconds'] = round(time.monotonic()-started, 3)
        write_json(output/'validation_report.json', report)


def export(m5_root, spec_path, measurements_path, calibration_path, output, blender):
    m5_root, output = m5_root.resolve(), output.resolve()
    require(not output.exists() and not output.is_relative_to(m5_root), 'Use a fresh output outside M5 inputs')
    spec, _, _ = load_inputs(spec_path, calibration_path)
    measurements = load_measurements(measurements_path, spec)
    m5 = load_json(m5_root/'refinement_report.json')
    require(m5['schema_version'] == 'ar2s.astra63.refinement_report.v1' and m5['success'] and m5['rounds'], 'Incomplete M5 run')
    source_inputs = load_json(m5_root/'inputs.json')
    for key, path in (('M2', spec_path), ('M3', measurements_path)):
        require(sha256(path) == source_inputs[key]['sha256'], 'M6 evidence differs from M5 inputs: ' + key)
    candidate_path = local_file(m5_root, m5['selected_candidate'])
    geometry_path = local_file(m5_root, m5['selected_geometry'])
    candidate, geometry = load_json(candidate_path), load_json(geometry_path)
    validate_candidate(candidate, geometry, spec, measurements)
    review_path = local_file(m5_root, m5['rounds'][-1]['review'])
    review = load_json(review_path)
    require(review['decision'] == m5['rounds'][-1]['decision'], 'M5 final review mismatch')
    output.mkdir(parents=True)
    assets = []
    def copy(source, name, role):
        destination = output/name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        assets.append({'path': name, 'sha256': sha256(destination), 'bytes': destination.stat().st_size, 'role': role})
        return name
    evidence = {}
    for key, source in [('scene_spec',spec_path), ('measurements',measurements_path), ('calibration_record',calibration_path),
                        ('source_candidate',candidate_path), ('source_geometry',geometry_path),
                        ('m5_report',m5_root/'refinement_report.json'), ('m5_review',review_path),
                        ('m5_config',m5_root/'config.json'), ('build_plan',local_file(geometry_path.parent,geometry['build_plan']))]:
        evidence[key] = copy(source, f'evidence/{key}.json', 'immutable_upstream_record; embedded historical paths are provenance only')
    scenes = {}
    support_id = candidate['support']['object_id']
    for variant, path, source in (('appearance',candidate_path,candidate), ('geometry',geometry_path,geometry)):
        scenes[variant] = {'blend': copy(local_file(path.parent,source['scene']), f'assets/{variant}/scene.blend', variant+'_scene'), 'meshes': {}}
        for obj in source['objects']:
            scenes[variant]['meshes'][obj['object_id']] = copy(local_file(path.parent,obj['mesh']),
                f"assets/{variant}/meshes/{obj['object_id']}.obj", variant+'_object_local_metres')
        scenes[variant]['meshes'][support_id] = copy(local_file(geometry_path.parent,f'meshes/{support_id}.obj'),
                f'assets/{variant}/meshes/{support_id}.obj', 'local_support_patch')
    observations = []
    for item in load_json(m5_root/'observations/image_inputs.json'):
        if item['eye'] != 'left':
            continue
        source = local_file(m5_root/'observations', item['path'])
        require(sha256(source) == item['sha256'], 'M5 reference image changed')
        observations.append({**item, 'path': copy(source, 'evidence/observations/'+source.name, 'initial_reference_image')})
    # Keep M5's neutral and appearance panels as historical review evidence.
    evidence_dir = review_path.parent/'evidence'
    evidence['m5_image_inputs'] = copy(evidence_dir/'image_inputs.json', 'evidence/m5_panels/image_inputs.json', 'upstream_image_index')
    for image in load_json(evidence_dir/'image_inputs.json'):
        source = local_file(evidence_dir,image['path'])
        require(sha256(source) == image['sha256'], 'M5 request image changed')
        copy(source, 'evidence/m5_panels/'+image['path'], 'historical_M5_request_image')
    appearance = {key: deepcopy(candidate['appearance'][key]) for key in ('method','shader','coverage','materials')}
    package = {'schema_version':'ar2s.astra63.checkpoint_scene.v1', 'module':'CP1-M6',
               'status':'exported_pending_independent_acceptance',
               **{k:deepcopy(candidate[k]) for k in ('episode_uuid','target','units','world_frame','cameras','support')},
               'objects': [{k:v for k,v in o.items() if k != 'mesh'} for o in candidate['objects']],
               'scenes':scenes, 'appearance':appearance, 'observations':observations, 'evidence':evidence,
               'assumptions':candidate['assumptions'], 'provided_robot_asset':candidate['provided_robot_asset'],
               'scope': {'foreground_ids':[o['object_id'] for o in candidate['objects']],
                         'support':'finite assumed local patch', 'static_background':'not_reconstructed',
                         'robot':'not_supplied_not_reconstructed', 'mujoco_physics_ready':False},
               'asset_conventions': {'meshes':'object-local metres; apply T_world_from_object once; no extra scale',
                   'appearance':'Blend stores actual shaders/vertex colors; OBJ RGB extension does not encode transmission',
                   'evidence':'Upstream snapshots may retain historical paths; all operational asset paths are package-relative'},
               'assets':assets}
    write_json(output/'scene_package.json',package)
    write_json(output/'source_runs.json', {'M5_root':str(m5_root), 'M5_report_sha256':sha256(m5_root/'refinement_report.json'),
                'candidate_sha256':sha256(candidate_path), 'geometry_sha256':sha256(geometry_path),
                'model_calls':0, 'note':'Provenance only; source directories are not needed to load or verify this package.'})
    print('CP1-M6: exported package; reopening both scenes for verification', flush=True)
    report = verify_package(output/'scene_package.json',output/'verification',blender)
    report = deepcopy(report)
    report['inspection'] = 'verification/' + report['inspection']
    for comparison in report['comparisons']:
        comparison['path'] = 'verification/' + comparison['path']
    report['verification_report'] = 'verification/validation_report.json'
    write_json(output/'validation_report.json',report)
    checksum_directory(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path('samples/droid_one_rpl')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--m5-run',type=Path,default=base/'cp1_m5_refinement/neutral_geometry')
    source.add_argument('--verify-package',type=Path,help='Existing scene_package.json; no original inputs or API needed')
    parser.add_argument('--scene-spec',type=Path,default=base/'cp1_m2_scene_spec/scene_spec.json')
    parser.add_argument('--measurements',type=Path,default=base/'cp1_m3_measurements/measurements.json')
    parser.add_argument('--calibration',type=Path,default=base/'cp1_m3_measurements/rectified_stereo.json')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--blender',default=os.environ.get('BLENDER_BIN','blender'))
    args = parser.parse_args()
    if args.verify_package:
        result = verify_package(args.verify_package,args.output,args.blender)
    else:
        result = export(args.m5_run,args.scene_spec,args.measurements,args.calibration,args.output,args.blender)
    print(f"M6 technical={result['acceptance']['technical']}; CP1={result['acceptance']['checkpoint1']}; {args.output}")


if __name__ == '__main__':
    main()
