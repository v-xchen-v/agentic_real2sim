"""Frozen M5 run bundles, source checks, snapshot publication and exact cache restore."""
from __future__ import annotations

from pathlib import Path
import platform
import shutil
import tempfile

import h5py
import mujoco
import numpy as np

from ..astra_client import write_json
from ..checkpoint_contract import load_json,local_file
from ..preflight import load_preflight
from ..physics_assets import load_physics_assets
from ..replay_inputs import check_reference,reference,load_replay_inputs
from ..scene_spec import require,sha256
from ..sim_scene import load_sim_scene
from .engine import run_once
from .diagnostics import summarize,observed_robot_comparison
from .review import write_review

SCHEMA='ar2s.astra63.replay_run.v1'
DEFAULT_CONFIG=Path(__file__).with_name('config.json')


def source_paths(preflight_path):
    preflight,_=load_preflight(preflight_path)
    require(preflight['execution_checks_passed'] is True and preflight['handoff']['M5_allowed_under_recorded_assumptions'] is True,'M4 blocks replay')
    scene_path=check_reference(preflight['handoff']['sim_scene'],preflight_path.parent)
    scene,payload=load_sim_scene(scene_path)
    physics_path=check_reference(scene['sources']['physics_assets'],scene_path.parent);physics,_=load_physics_assets(physics_path)
    replay_path=check_reference(scene['sources']['replay_inputs'],scene_path.parent);replay,original=load_replay_inputs(replay_path)
    h5path=check_reference(replay['sources']['prepared']['trajectory.h5'],replay_path.parent)
    cp1=check_reference(scene['sources']['cp1_package'],scene_path.parent)
    paths={'preflight':preflight_path,'sim_scene':scene_path,'replay_inputs':replay_path}
    forbidden=[preflight_path.parent,scene_path.parent,physics_path.parent,replay_path.parent,h5path.parent,cp1.parent]
    return preflight,scene,payload,physics,original,h5path,paths,forbidden


def build(preflight_path,output,config_path=DEFAULT_CONFIG,progress=print):
    preflight_path,output,config_path=preflight_path.resolve(),output.resolve(),config_path.resolve()
    require(not output.exists(),'M5 output already exists; preserve the first result and use a new directory')
    preflight,scene,payload,physics,original,h5path,paths,forbidden=source_paths(preflight_path)
    require(not any(output.is_relative_to(p) for p in forbidden),'Output inside upstream bundle')
    config=load_json(config_path);model=mujoco.MjModel.from_xml_path(str(local_file(paths['sim_scene'].parent,scene['scene'])))
    with h5py.File(h5path,'r') as h5:
        group=h5['observation/robot_state'];joints=group['joint_positions'][:];gripper=group['gripper_position'][:].reshape(-1)
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m5-',dir=output.parent) as temp:
        work=Path(temp)/'bundle';work.mkdir();cache=work/'cache';cache.mkdir()
        write_json(work/'config.json',config)
        execution,states,contacts,catalogue,dispatch=run_once(model,payload,physics['objects'],physics['support']['object_id'],cache,config,progress)
        diagnostics=summarize(execution,states,contacts,catalogue,payload['control_mapping'],config)
        observed=observed_robot_comparison(states,original['time_alignment.json'],joints,gripper,payload['control_mapping'],payload['control_schedule'])
        for name,value in [('execution',execution),('diagnostics',diagnostics),('observed_robot',observed),('contact_catalogue',catalogue),('command_dispatch',{'commands':dispatch,'policy':'Original M1 event targets, causal hold at integer simulation ticks; no interpolation/smoothing/second joint offset.'})]:
            write_json(work/(name+'.json'),value)
        write_review(work,execution,diagnostics,states,payload['control_mapping'])
        # Verify the original M4/M3/M2/M1/CP1 chain remains unchanged after dynamics.
        load_preflight(preflight_path)
        package=Path(__file__).parent;parent=package.parent
        source_files=sorted(parent.glob('*.py'))+sorted(package.glob('*.py'))
        run={'module':'CP2-M5','python':platform.python_version(),'mujoco':mujoco.__version__,'numpy':np.__version__,'h5py':h5py.__version__,
             'source_code':{str(p.relative_to(parent)):sha256(p) for p in source_files},
             'model_calls':0,'renderer_calls':0,'physics_rollouts_in_this_build':1,
             'environment_policy':'Existing CP2 physics environment; no model, randomization or hardware control.',
             'model_sizes':{'nq':model.nq,'nv':model.nv,'nu':model.nu,'na':model.na},'solver_options_inherited_from_M3':True}
        write_json(work/'run.json',run)
        assets=[{'path':str(p.relative_to(work)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(work.rglob('*')) if p.is_file()]
        manifest={'schema_version':SCHEMA,'module':'CP2-M5','episode_uuid':scene['episode_uuid'],
                  'status':'completed' if execution['baseline_complete'] else 'execution_failed',
                  'baseline_complete':execution['baseline_complete'],'task_outcome':diagnostics['task_outcome'],
                  'numerical_budget_status':diagnostics['numerical_budget_status'],
                  'sources':{k:reference(p,output) for k,p in paths.items()},'assets':assets,
                  'config':'config.json','execution':'execution.json','diagnostics':'diagnostics.json','observed_robot':'observed_robot.json',
                  'command_dispatch':'command_dispatch.json','contact_catalogue':'contact_catalogue.json','run':'run.json','viewer':'index.html',
                  'states':'cache/states.npz','contacts':'cache/contacts.npz','terminal_state':'cache/terminal_state.npz',
                  'initial_state_sha256':preflight['handoff']['initial_state_sha256'],'control_schedule_sha256':preflight['handoff']['control_schedule_sha256'],
                  'handoff':{'M6_review_available':bool(execution['valid_state_samples']),
                             'valid_time_coverage_s':[0.,execution['last_valid_time_s']] if execution['valid_state_samples'] else None,
                             'state_frame':'Original CP1/M3 world in metres; quaternions wxyz. Full physics qpos/qvel in original compiled order.',
                             'render_policy':'M6 must render recorded dynamic states with original M3 cameras; no independent object animation. Pair real video by M1 capture timestamps only within valid overlap; preserve any failed tail as missing.'},
                  'inherited_fidelity':preflight['fidelity'],
                  'interpretation':'One untouched baseline run. Completion only means the declared interval was integrated without a hard execution fault. Contact/equality budget exceedances remain explicit. Grasp/lift/release/containment and real/sim video review belong to M6.'}
        write_json(work/'replay_run.json',manifest)
        load_replay_run(work/'replay_run.json',verify_sources=False)
        work.rename(output)
    return manifest


def load_replay_run(path,*,verify_sources=True):
    path=path.resolve();root=path.parent;value=load_json(path)
    require(value['schema_version']==SCHEMA,'Unsupported replay run')
    names=[a['path'] for a in value['assets']];require(len(names)==len(set(names)),'Duplicate run assets')
    keys=('config','execution','diagnostics','observed_robot','command_dispatch','contact_catalogue','run','viewer','states','contacts','terminal_state')
    require({value[k] for k in keys}<=set(names),'Missing required run asset')
    for item in value['assets']:
        p=local_file(root,item['path']);require(p.stat().st_size==item['bytes'] and sha256(p)==item['sha256'],'Changed run asset: '+item['path'])
    report=load_json(local_file(root,value['execution']));diag=load_json(local_file(root,value['diagnostics']));run=load_json(local_file(root,value['run']))
    require(type(value['baseline_complete']) is bool and value['baseline_complete'] is report['baseline_complete'],'Completion summary mismatch')
    require(value['status']==('completed' if value['baseline_complete'] else 'execution_failed'),'Run status mismatch')
    require(value['task_outcome']==diag['task_outcome'] and value['numerical_budget_status']==diag['numerical_budget_status'],'Diagnostic summary mismatch')
    with np.load(local_file(root,value['states']),allow_pickle=False) as states:
        n=report['valid_state_samples'];times=states['time_s'];dt=report['dt_s']
        require(n==len(times) and all(len(states[k])==n for k in states.files),'Inconsistent state log lengths')
        require(np.isfinite(times).all() and (n==0 or (times[0]==0 and np.allclose(np.diff(times),dt,rtol=0,atol=1e-10))),'Broken state timeline')
        for k,size in [('qpos','nq'),('qvel','nv'),('ctrl','nu'),('act','na')]:
            require(states[k].shape==(n,run['model_sizes'][size]) and np.isfinite(states[k]).all(),'Invalid state array: '+k)
        if n:require(report['last_valid_time_s']==float(times[-1]),'Last valid time mismatch')
        if value['baseline_complete']:
            require(report['failure'] is None and report['steps_executed']==report['requested_steps'] and n==report['requested_steps']+1
                    and abs(times[-1]-report['requested_interval_s'][1])<1e-10,'Incomplete run labeled complete')
        require(value['handoff']['M6_review_available'] is bool(n),'Invalid M6 handoff')
        expected=[0.,report['last_valid_time_s']] if n else None
        require(value['handoff']['valid_time_coverage_s']==expected,'Handoff coverage mismatch')
        with np.load(local_file(root,value['contacts']),allow_pickle=False) as contacts:
            offsets=contacts['offsets'];indices=contacts['sample_state_index'];count=len(contacts['geom_ids'])
            require(len(offsets)==len(indices)+1 and offsets[0]==0 and offsets[-1]==count and np.all(np.diff(offsets)>=0),'Broken contact offsets')
            require(np.all((indices>=0)&(indices<n)) and np.all(np.diff(indices)>0),'Contact sample outside state log')
            require(all(len(contacts[k])==count for k in contacts.files if k not in ('offsets','sample_state_index')),'Broken contact field lengths')
        if verify_sources:
            preflight_path=check_reference(value['sources']['preflight'],root);preflight,_=load_preflight(preflight_path)
            require(preflight['handoff']['M5_allowed_under_recorded_assumptions'] is True,'M4 no longer permits baseline')
            scene_path=check_reference(value['sources']['sim_scene'],root)
            require(scene_path==check_reference(preflight['handoff']['sim_scene'],preflight_path.parent),'Run changed preflight scene')
            scene,payload=load_sim_scene(scene_path)
            require(scene['episode_uuid']==value['episode_uuid'],'Run episode mismatch')
            require(check_reference(value['sources']['replay_inputs'],root)==check_reference(scene['sources']['replay_inputs'],scene_path.parent),'Run replay input mismatch')
            for k in ('initial_state','control_schedule'):require(value[k+'_sha256']==preflight['handoff'][k+'_sha256'],'Run changed M4 handoff')
            if n:
                initial=payload['initial_state'];require(np.allclose(states['qpos'][0],initial['qpos'],rtol=0,atol=2e-6)
                      and np.array_equal(states['qvel'][0],initial['qvel']),'Run did not start at original M3 initial state')
    return value,report,diag


def publish_snapshot(source,output):
    """Copy the already executed baseline into samples; no second physics rollout."""
    source,output=source.resolve(),output.resolve();value,_,_=load_replay_run(source)
    require(not output.exists() and not output.is_relative_to(source.parent),'Publication must use a fresh independent directory')
    refs={k:check_reference(v,source.parent) for k,v in value['sources'].items()}
    # Avoid placing new data inside any upstream source bundle.
    _,_,_,_,_,_,_,forbidden=source_paths(refs['preflight'])
    require(not any(output.is_relative_to(p) for p in forbidden),'Publication inside input bundle')
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m5-publish-',dir=output.parent) as tmp:
        work=Path(tmp)/'bundle';shutil.copytree(source.parent,work)
        value['sources']={k:reference(p,output) for k,p in refs.items()}
        write_json(work/'replay_run.json',value);work.rename(output)
    load_replay_run(output/'replay_run.json')
    return value


def restore_cache(path):
    path=path.resolve();root=path.parent;stored=load_json(path)
    require(stored['schema_version']==SCHEMA,'Unsupported replay run')
    source=check_reference(stored['sources']['preflight'],root)
    with tempfile.TemporaryDirectory(prefix='.cp2-m5-restore-',dir=root.parent) as temp:
        regenerated=Path(temp)/'bundle';build(source,regenerated,root/'config.json');copies=[]
        for item in stored['assets']:
            source_file=local_file(regenerated,item['path'])
            require(source_file.stat().st_size==item['bytes'] and sha256(source_file)==item['sha256'],'Rebuilt replay differs: '+item['path'])
            relative=Path(item['path']);dest=(root/relative).resolve()
            require(not relative.is_absolute() and '..' not in relative.parts and dest.is_relative_to(root),'Unsafe restore destination')
            if dest.exists():require(dest.is_file() and sha256(dest)==item['sha256'],'Existing run asset changed; not overwriting')
            else:copies.append((source_file,dest))
        for src,dest in copies:
            dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(src,dest)
    load_replay_run(path)
    return len(copies)
