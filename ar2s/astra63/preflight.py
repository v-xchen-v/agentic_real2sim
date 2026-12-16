"""CP2-M4: bounded preflight before the first recorded-task dynamic replay."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import shutil
import tempfile

import h5py
import mujoco
import numpy as np
import scipy

from .astra_client import write_json
from .checkpoint_contract import load_json,local_file
from .scene_spec import require,sha256
from .replay_inputs import check_reference,reference,load_replay_inputs
from .physics_assets import load_physics_assets
from .sim_scene import load_sim_scene
from .preflight_checks import (REQUIRED_CHECKS,execution_gate,validate_config,initial_check,inherited_physics,fk_check,timing_check)
from .preflight_dynamics import standstill,robot_controls,mixed_contact_probes
from .preflight_review import projection_evidence,write_review

SCHEMA='ar2s.astra63.preflight.v1'
DEFAULT_CONFIG=Path(__file__).with_name('preflight_config.json')
SEMANTICS=Path(__file__).with_name('preflight_semantics.json')


def build(scene_path,output,config_path=DEFAULT_CONFIG):
    scene_path,output,config_path=scene_path.resolve(),output.resolve(),config_path.resolve()
    require(not output.exists(),'M4 output exists; use a fresh directory')
    scene,payload=load_sim_scene(scene_path)
    physics_path=check_reference(scene['sources']['physics_assets'],scene_path.parent);physics,_=load_physics_assets(physics_path)
    replay_path=check_reference(scene['sources']['replay_inputs'],scene_path.parent);replay,replay_payload=load_replay_inputs(replay_path)
    h5path=check_reference(replay['sources']['prepared']['trajectory.h5'],replay_path.parent)
    cp1=check_reference(scene['sources']['cp1_package'],scene_path.parent)
    require(not any(output.is_relative_to(p) for p in (scene_path.parent,physics_path.parent,replay_path.parent,h5path.parent,cp1.parent)), 'Output inside input bundle')
    config=load_json(config_path);semantics=load_json(SEMANTICS)
    xml=local_file(scene_path.parent,scene['scene']);model=mujoco.MjModel.from_xml_path(str(xml));validate_config(config,float(model.opt.timestep))
    physical_model=mujoco.MjModel.from_xml_path(str(local_file(physics_path.parent,physics['collision_scene'])))
    with h5py.File(h5path,'r') as h5:
        group=h5['observation/robot_state'];joints=group['joint_positions'][:];cartesian=group['cartesian_position'][:]
        velocities=group['joint_velocities'][:];gripper=group['gripper_position'][:].reshape(-1)
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m4-',dir=output.parent) as temp:
        work=Path(temp)/'bundle';work.mkdir();(work/'traces').mkdir()
        reports={}
        reports['initial']=initial_check(model,payload,physics,config)
        reports['physics_inheritance']=inherited_physics(physical_model,model,physics)
        reports['fk']=fk_check(model,payload,joints,cartesian,velocities,semantics,config)
        reports['timing']=timing_check(model,payload)
        reports['standstill']=standstill(model,payload,physics['objects'],work/'traces/standstill.npz',config)
        reports['controls']=robot_controls(xml,payload,physics['objects'],physics['support']['object_id'],work/'traces',config)
        can=next(o for o in physics['objects'] if o['object_id']=='beverage_can')
        reports['mixed_contacts']=mixed_contact_probes(xml,model,can,work/'traces',config)
        reports['projection_evidence']=projection_evidence(xml,payload,physics,replay,replay_path.parent,replay_payload['time_alignment.json'],joints,gripper,work/'alignment',config)
        for name,value in reports.items():write_json(work/(name+'.json'),value)
        write_json(work/'config.json',config);write_json(work/'semantics.json',semantics)
        write_review(work,reports)
        success=execution_gate(reports)
        # Revalidate sources after all trials; diagnostic states never modify input assets.
        load_sim_scene(scene_path)
        run={'module':'CP2-M4','python':platform.python_version(),'mujoco':mujoco.__version__,'numpy':np.__version__,'scipy':scipy.__version__,
             'render_backend':os.environ.get('MUJOCO_GL','default'),'model_calls':0,'recorded_task_replay_executed':False,
             'source_code':{p.name:sha256(p) for p in sorted(Path(__file__).parent.glob('*.py'))},'semantics_sha256':sha256(SEMANTICS)}
        write_json(work/'run.json',run)
        assets=[{'path':str(p.relative_to(work)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(work.rglob('*')) if p.is_file()]
        result={'schema_version':SCHEMA,'module':'CP2-M4','episode_uuid':scene['episode_uuid'],
                'status':'passed_for_assumption_labeled_baseline' if success else 'blocked',
                'execution_checks_passed':success,'checks':{k:{'path':k+'.json','passed':reports[k]['passed']} for k in REQUIRED_CHECKS},
                'sources':{'sim_scene':reference(scene_path,output)},'config':'config.json','semantics':'semantics.json','viewer':'index.html','assets':assets,
                'handoff':{'M5_allowed_under_recorded_assumptions':success,'sim_scene':reference(scene_path,output),
                           'initial_keyframe':payload['initial_state']['keyframe'],'initial_state_sha256':sha256(scene_path.parent/scene['initial_state']),
                           'control_schedule_sha256':sha256(scene_path.parent/scene['control_schedule']),
                           'reset_policy':'Reset ORIGINAL M3 cp2_initial and time zero. Never use a rested/probed state; use integer physics ticks for target queries.'},
                'fidelity':{'independent_real_image_alignment':'unverified','exact_hardware_identity':'unverified',
                            'real_controller_equivalence':'unverified; supplied MuJoCo position servos are a modeling approximation',
                            'physical_parameters':'unmeasured baseline assumptions','CP1_acceptance':replay['inherited_CP1_acceptance'],
                            'task_success':'not_tested','predicts_real_success_rate':False},
                'limits':'Finite local probes establish execution readiness only. Contact/equality extrema sampled every 5 ms by default; warnings/nonfinite/qvel guard checked each step. No task replay or optimization.'}
        write_json(work/'preflight.json',result)
        load_preflight(work/'preflight.json',verify_sources=False)
        work.rename(output)
    return result


def load_preflight(path,*,verify_sources=True):
    path=path.resolve();root=path.parent;value=load_json(path)
    require(value['schema_version']==SCHEMA,'Unsupported preflight')
    names=[a['path'] for a in value['assets']];require(len(names)==len(set(names)),'Duplicate preflight assets')
    require({value[key] for key in ('config','semantics','viewer')}<=set(names),'Missing required preflight artifact')
    for item in value['assets']:
        p=local_file(root,item['path']);require(p.stat().st_size==item['bytes'] and sha256(p)==item['sha256'],'Changed preflight asset: '+item['path'])
    require(set(value['checks'])==set(REQUIRED_CHECKS),'Missing required preflight check')
    reports={}
    for key,item in value['checks'].items():
        require(item['path'] in names,'Check missing from asset inventory');reports[key]=load_json(local_file(root,item['path']))
        require(item['passed'] is reports[key]['passed'],'Check summary mismatch')
    passed=execution_gate(reports)
    require(value['execution_checks_passed'] is passed and value['handoff']['M5_allowed_under_recorded_assumptions'] is passed,'Invalid readiness gate')
    require(value['status']==('passed_for_assumption_labeled_baseline' if passed else 'blocked'),'Inconsistent preflight status')
    if verify_sources:
        source=check_reference(value['sources']['sim_scene'],root);scene,payload=load_sim_scene(source)
        require(source==check_reference(value['handoff']['sim_scene'],root) and scene['episode_uuid']==value['episode_uuid'],'Handoff source mismatch')
        require(value['handoff']['initial_keyframe']==payload['initial_state']['keyframe'],'Handoff keyframe changed')
        for key in ('initial_state','control_schedule'):
            require(sha256(source.parent/scene[key])==value['handoff'][key+'_sha256'],'Handoff changed: '+key)
    return value,reports


def restore_cache(path):
    path=path.resolve();root=path.parent;stored=load_json(path)
    require(stored['schema_version']==SCHEMA,'Unsupported preflight')
    scene=check_reference(stored['sources']['sim_scene'],root)
    with tempfile.TemporaryDirectory(prefix='.cp2-m4-restore-',dir=root.parent) as temp:
        regenerated=Path(temp)/'bundle';build(scene,regenerated,root/'config.json');copies=[]
        for item in stored['assets']:
            source=local_file(regenerated,item['path'])
            require(source.stat().st_size==item['bytes'] and sha256(source)==item['sha256'],'Rebuilt preflight differs: '+item['path'])
            relative=Path(item['path']);destination=(root/relative).resolve()
            require(not relative.is_absolute() and '..' not in relative.parts and destination.is_relative_to(root),'Unsafe restore path')
            if destination.exists():require(destination.is_file() and sha256(destination)==item['sha256'],'Existing preflight file changed')
            else:copies.append((source,destination))
        for source,destination in copies:
            destination.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(source,destination)
    load_preflight(path)
    return len(copies)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene',type=Path,default=Path('samples/droid_one_rpl/cp2_m3_sim_scene/sim_scene.json'))
    parser.add_argument('--config',type=Path,default=DEFAULT_CONFIG)
    operation=parser.add_mutually_exclusive_group(required=True);operation.add_argument('--output',type=Path);operation.add_argument('--restore-cache',type=Path)
    args=parser.parse_args()
    if args.restore_cache:print(f'Restored {restore_cache(args.restore_cache)} M4 cache files');return
    result=build(args.scene,args.output,args.config)
    print(f"CP2-M4: {result['status']}; {args.output}")
    if not result['execution_checks_passed']:raise SystemExit(2)


if __name__=='__main__':main()
