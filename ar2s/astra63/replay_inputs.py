"""CP2-M1: immutable replay inputs on the recorded clock; no MuJoCo or model calls."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import importlib.util
import os
from pathlib import Path
import platform
import shutil
import tempfile
import xml.etree.ElementTree as ET

import cv2
import h5py
import numpy as np

from ar2s.droid_sim.scene.robot_profile import FRANKA_PANDA
from .astra_client import write_json
from .checkpoint_contract import load_json, local_file, verify_inventory
from .measurements import checksum_directory
from .observations import load_calibration, load_timestamps, verify_sample
from .replay_timing import DATASETS, align_frames, load_streams, make_schedule
from .scene_spec import require, sha256


SCHEMA = 'ar2s.astra63.replay_inputs.v1'


def reference(path, output):
    return {'path': os.path.relpath(path.resolve(), output), 'sha256': sha256(path), 'bytes': path.stat().st_size}


def check_reference(item, root):
    path = (root/item['path']).resolve()
    require(path.is_file() and path.stat().st_size == item['bytes'] and sha256(path) == item['sha256'],
            'Replay source missing/changed: ' + item['path'])
    return path


def robot_assets(repo, output, profile=FRANKA_PANDA):
    """Audit the supplied split Panda/Robotiq files; do not generate robot geometry."""
    require(profile.name == 'franka_panda' and not profile.is_combined, 'First CP2-M1 supports the supplied DROID Panda profile')
    paths = set()
    joint_names, body_names = set(), set()
    for relative in (profile.arm_mjcf, profile.gripper_mjcf):
        xml = repo/relative
        require(xml.is_file(), 'Missing supplied robot XML: ' + relative)
        root = ET.parse(xml).getroot()
        require(root.tag == 'mujoco' and not root.findall('.//include'), 'Robot includes need explicit dependency resolution')
        compiler = root.find('compiler')
        meshdir = compiler.get('meshdir', '') if compiler is not None else ''
        paths.update((xml, xml.parent/'LICENSE'))
        for mesh in root.findall('.//asset/mesh'):
            require(mesh.get('file') is not None, 'Unsupported inline robot mesh')
            asset = (xml.parent/meshdir/mesh.get('file')).resolve()
            require(asset.is_relative_to(repo) and asset.is_file(), 'Missing/escaping robot mesh')
            with asset.open('rb') as stream:
                require(not stream.read(80).startswith(b'version https://git-lfs.github.com/spec/'), 'Robot asset is an unresolved LFS pointer')
            paths.add(asset)
        require(not root.findall('.//asset/texture'), 'Textured robot needs explicit texture dependency audit')
        joint_names.update(x.get('name') for x in root.findall('.//joint') if x.get('name'))
        body_names.update(x.get('name') for x in root.findall('.//body') if x.get('name'))
    require(set(profile.arm_joint_names) <= joint_names
            and {x[0] for x in profile.gripper_seed_joints} <= joint_names, 'Robot profile joints missing in XML')
    require({profile.arm_root_body,profile.arm_attach_body,profile.gripper_attach_body,profile.ee_site_body} <= body_names,
            'Robot profile bodies missing in XML')
    return {'schema_version':'ar2s.astra63.replay_robot.v1', 'profile':asdict(profile),
            'assets':[{**reference(p,output),'repo_relative_path':str(p.relative_to(repo))} for p in sorted(paths)],
            'base_pose':{'T_world_from_robot_base':np.eye(4).tolist(), 'source':'original DROID identity-base convention',
                         'status':'initial_assumption_pending_CP2_M4_alignment_check'},
            'validation':{'file_presence_hashes_and_named_joints':True, 'model_compiled':False,
                          'forward_kinematics_verified':False,'matches_recorded_gripper_hardware':'not_independently_verified'}}


def verify_video(path, expected_count, expected_size, cp1_reference):
    capture = cv2.VideoCapture(str(path))
    require(capture.isOpened(), 'Cannot decode prepared video')
    fps = capture.get(cv2.CAP_PROP_FPS)
    count, first = 0, None
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            require([frame.shape[1],frame.shape[0]] == expected_size, 'Unexpected SBS frame size')
            if count == 0:
                first = frame[:, :frame.shape[1]//2]
            count += 1
    finally:
        capture.release()
    require(count == expected_count and count > 0, 'Video frame count differs from timestamp CSV')
    reference_image = cv2.imread(str(cp1_reference))
    require(reference_image is not None and np.array_equal(first,reference_image), 'CP1 first image differs from prepared video')
    require(np.isfinite(fps) and fps > 0, 'Invalid container FPS')
    return {'decoded_frame_count':count,'container_fps':fps,'sbs_size':expected_size,'first_left_pixels_equal_CP1':True}


def build(package_path, prepared, output):
    package_path, prepared, output = (p.resolve() for p in (package_path,prepared,output))
    require(not output.exists(), 'Replay output already exists; use a fresh directory')
    require(not output.is_relative_to(prepared) and not output.is_relative_to(package_path.parent), 'Output cannot be inside source inputs')
    repo = Path(__file__).resolve().parents[2]
    frozen = verify_sample(prepared)
    package = load_json(package_path)
    verify_inventory(package,package_path.parent)
    validation_path = package_path.parent/'validation_report.json'
    prior = load_json(validation_path)
    require(prior['success'] and prior['acceptance']['package_ready']
            and prior['package_manifest_sha256'] == sha256(package_path), 'CP1 technical verification missing/mismatched')
    episode = package['episode_uuid']
    metadata_path = prepared/f'metadata_{episode}.json'
    cameras_path = prepared/f'{episode}_cameras.json'
    require(metadata_path.name in frozen and cameras_path.name in frozen and 'trajectory.h5' in frozen,
            'Prepared inputs must be checksummed')
    metadata, cameras = load_json(metadata_path), load_json(cameras_path)
    require(metadata['uuid'] == episode == load_json(prepared/'preparation_provenance.json')['uuid'], 'CP1/prepared episode mismatch')
    require(cameras['uuid'] == episode and set(package['cameras']) == {'ext1','ext2'}, 'Camera identity mismatch')
    require(str(metadata['robot_serial']).startswith('panda-'), 'Sample robot is not the selected Panda family')
    profile = FRANKA_PANDA
    with h5py.File(prepared/'trajectory.h5') as h5:
        streams = load_streams(h5,profile.arm_dof)
        require(metadata['trajectory_length'] == len(streams['skip_action']), 'Metadata/H5 row count mismatch')
        controller_key = 'observation/controller_info/movement_enabled'
        if controller_key in h5:
            movement = np.asarray(h5[controller_key][:])
            require(movement.shape == streams['skip_action'].shape
                    and np.array_equal(~movement.astype(bool),streams['skip_action']), 'Controller movement/skip flags disagree')
        controller_flags_verified = controller_key in h5
        timestamp_rows = {}
        for role, camera in package['cameras'].items():
            serial = camera['serial']
            require(str(metadata[f'{role}_cam_serial']) == serial, 'Camera role/serial mismatch')
            for name in (f'{serial}-stereo.mp4',f'{serial}-timestamps.csv',f'{serial}-stereo.K.txt'):
                require(name in frozen, 'Camera source not in prepared checksum manifest')
            source_calibration = load_calibration(prepared,serial,cameras)
            for key in ('K_left','T_left_camera_from_world'):
                require(source_calibration[key] == camera[key], 'CP1/prepared calibration changed: ' + key)
            timestamp_rows[role] = load_timestamps(prepared/f'{serial}-timestamps.csv',serial,h5,len(streams['skip_action']))
    origin = package['target']['t_init_estimated_capture_ms']
    schedule = make_schedule(streams,origin,profile)
    cp1_observations = {x['camera_role']:x for x in package['observations']}
    require(set(cp1_observations) == set(package['cameras']) and len(package['observations']) == 2, 'CP1 observation coverage mismatch')
    alignment = {'schema_version':'ar2s.astra63.replay_alignment.v1','origin_estimated_capture_ms':origin,
        'clock':'host estimated_capture and control timestamps in milliseconds; SVO clock retained separately',
        'exact_exposure_synchronization_verified':False,
        'video_matching':{'policy':'nearest within coverage only, earlier on ties; no endpoint extrapolation',
                          'max_error_ms':50.,'interpretation':'display pairing tolerance, not calibration/synchronization accuracy'},
        'cameras':{}, 'h5_rows':[]}
    for role, camera in package['cameras'].items():
        rows = timestamp_rows[role]
        observation = cp1_observations[role]
        require(observation['frame_index'] == 0 and observation['eye'] == 'left'
                and observation['timing']['estimated_capture_ms'] == rows[0]['h5_estimated_capture_ms'],
                'First M1 version requires the CP1 first-frame initial scene')
        if observation['observation_id'] == package['target']['reference_observation_id']:
            require(origin == rows[0]['h5_estimated_capture_ms'], 'CP1 time origin mismatch')
        video = prepared/f"{camera['serial']}-stereo.mp4"
        info = verify_video(video,len(rows),[2*camera['eye_size'][0],camera['eye_size'][1]],local_file(package_path.parent,observation['path']))
        frames = align_frames(rows,schedule,streams)
        alignment['cameras'][role] = {**info,'serial':camera['serial'],'video_source_key':video.name,
            'timestamp_source_key':f"{camera['serial']}-timestamps.csv",'frames':frames,
            'capture_coverage_s':[frames[0]['capture_time_s'],frames[-1]['capture_time_s']],
            'h5_rows_without_video':sorted(set(range(len(streams['skip_action'])))-{r['h5_row'] for r in rows})}
    for i in range(len(streams['skip_action'])):
        alignment['h5_rows'].append({'h5_row':i,'skip_action':bool(streams['skip_action'][i]),
            **{key:int(streams[key][i]) for key in ('step_start_ms','dispatch_start_ms','step_end_ms','state_read_start_ms','state_read_end_ms')},
            'dispatch_time_s':float((streams['dispatch_start_ms'][i]-origin)/1000),
            'state_read_midpoint_time_s':float(((float(streams['state_read_start_ms'][i])+int(streams['state_read_end_ms'][i]))/2-origin)/1000)})
    alignment['both_cameras_coverage_s'] = [max(c['capture_coverage_s'][0] for c in alignment['cameras'].values()),
                                            min(c['capture_coverage_s'][1] for c in alignment['cameras'].values())]
    robot = robot_assets(repo,output,profile)
    robot['recorded_robot_serial'] = metadata['robot_serial']
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m1-',dir=output.parent) as temp:
        work = Path(temp)/'bundle';work.mkdir()
        write_json(work/'control_schedule.json',schedule)
        write_json(work/'time_alignment.json',alignment)
        write_json(work/'robot_manifest.json',robot)
        shutil.copyfile(Path(__file__).with_name('replay_semantics.json'),work/'collector_semantics.json')
        np.savez_compressed(work/'recorded_streams.npz',**streams)
        payloads = {name:{'path':name,'sha256':sha256(work/name),'bytes':(work/name).stat().st_size,
                         'required':name != 'recorded_streams.npz'} for name in
                    ('control_schedule.json','time_alignment.json','robot_manifest.json','collector_semantics.json','recorded_streams.npz')}
        sources = {'cp1_package':reference(package_path,output),'cp1_validation':reference(validation_path,output),
                   'prepared':{name:reference(prepared/name,output) for name in frozen}}
        inherited = prior['acceptance']
        manifest = {'schema_version':SCHEMA,'module':'CP2-M1','status':'inputs_prepared_pending_physics_and_preflight',
                    'episode_uuid':episode,'target':package['target'],'time_policy':'recorded_dispatch_clock_v1',
                    'sources':sources,'payloads':payloads,'h5_dataset_map':DATASETS,
                    'object_state_policy':'CP1 initial poses only; no fabricated object tracking or kinematic replay',
                    'coordinate_policy':'CP1 world and metre units retained; object mesh scale is already applied',
                    'robot_profile':profile.name,'inherited_CP1_acceptance':inherited,
                    'readiness':{'M1_input_integrity_passed':True,'dynamic_replay_ready':False,
                                 'robot_alignment_verified':False,'physics_assets_ready':False,'CP2_completed':False},
                    'remaining':[
                        'CP1 geometry/metric accuracy still lacks independent acceptance.',
                        'Robot/gripper asset identity, FK, base pose and initial qvel require M3/M4 validation.',
                        'Mass, inertia, friction and collision assets belong to M2; they are not invented here.',
                        'Initial measured state is near t_init, not an exact synchronized state; read interval and offset are retained.',
                        'Native dispatch/hold policy differs from original 15 Hz interpolation and five-point gripper smoothing.',
                        'Legacy RobotSceneSim does not consume this schedule directly; M3/M5 must preserve timing and apply profile conversion only once.',
                        'Control-start is not a measured hardware actuation timestamp; dataset collector Git commit is unknown.']}
        write_json(work/'replay_inputs.json',manifest)
        report = {'module':'CP2-M1','success':True,'model_calls':0,'simulation_executed':False,
                  'recorded_rows':schedule['recorded_rows'],'dispatched_commands':len(schedule['commands']),
                  'skipped_rows':schedule['skipped_source_rows'],'controller_movement_flag_crosscheck':controller_flags_verified,
                  'replay_duration_s':schedule['replay_interval_s'][1],
                  'first_command_time_s':schedule['commands'][0]['time_s'],'last_command_time_s':schedule['commands'][-1]['time_s'],
                  'initial_observation_offset_ms':schedule['initial_state']['source_midpoint_offset_ms'],
                  'robot_asset_files':len(robot['assets']),
                  'video_checks':{role:{k:v for k,v in entry.items() if k != 'frames'} for role,entry in alignment['cameras'].items()},
                  'software':{'python':platform.python_version(),'numpy':np.__version__,'opencv':cv2.__version__,'h5py':h5py.__version__,
                              'optional_packages_present':{m:bool(importlib.util.find_spec(m)) for m in ('mujoco','coacd','trimesh')}},
                  'source_code_sha256':{name:sha256(Path(__file__).with_name(name)) for name in
                                        ('replay_inputs.py','replay_timing.py','replay_semantics.json')},
                  'robot_profile_source_sha256':sha256(repo/'ar2s/droid_sim/scene/robot_profile.py')}
        write_json(work/'run.json',report)
        checksum_directory(work)
        # Audit the complete temporary bundle using final-relative source paths
        # before publishing, so a failed validation leaves no output directory.
        load_replay_inputs(work/'replay_inputs.json', _source_root=output)
        work.rename(output)
    return report


def load_replay_inputs(path, *, verify_sources=True, _source_root=None):
    path = path.resolve();root = path.parent
    value = load_json(path)
    require(value['schema_version'] == SCHEMA and value['time_policy'] == 'recorded_dispatch_clock_v1', 'Unsupported ReplayInputs')
    required = {'control_schedule.json','time_alignment.json','robot_manifest.json','collector_semantics.json'}
    require(required <= set(value['payloads']), 'Missing replay payload declaration')
    payloads = {}
    for name,item in value['payloads'].items():
        require(item['path'] == name and Path(name).name == name, 'Replay payload path mismatch')
        if name not in required and not (root/name).is_file():
            continue
        file = local_file(root,name)
        require(file.stat().st_size == item['bytes'] and sha256(file) == item['sha256'], 'Replay payload changed: '+name)
        if name.endswith('.json'):
            payloads[name] = load_json(file)
    require(payloads['control_schedule.json']['origin_estimated_capture_ms'] == value['target']['t_init_estimated_capture_ms']
            == payloads['time_alignment.json']['origin_estimated_capture_ms'], 'Replay time origin mismatch')
    require(payloads['robot_manifest.json']['profile']['name'] == value['robot_profile'], 'Replay robot mismatch')
    if verify_sources:
        source_root = root if _source_root is None else _source_root
        sources = value['sources']
        require({'cp1_package','cp1_validation','prepared'} <= set(sources), 'Missing replay source declaration')
        require({'trajectory.h5','preparation_provenance.json'} <= set(sources['prepared']), 'Missing prepared source declaration')
        cp1 = check_reference(sources['cp1_package'],source_root)
        verify_inventory(load_json(cp1),cp1.parent)
        check_reference(sources['cp1_validation'],source_root)
        for item in sources['prepared'].values():check_reference(item,source_root)
        for item in payloads['robot_manifest.json']['assets']:check_reference(item,source_root)
    return value,payloads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path('samples/droid_one_rpl')
    parser.add_argument('--cp1-package',type=Path,default=base/'cp1_m6_checkpoint/scene_package.json')
    parser.add_argument('--prepared',type=Path,default=base/'prepared_episode')
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    report = build(args.cp1_package,args.prepared,args.output)
    print(f"CP2-M1 ready: {report['dispatched_commands']} commands / {report['replay_duration_s']:.3f}s; no simulation; {args.output}")


if __name__ == '__main__':
    main()
