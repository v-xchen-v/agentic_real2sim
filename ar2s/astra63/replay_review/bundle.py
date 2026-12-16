"""CP2-M6 contracts and read-only review of the saved M5 baseline."""
from pathlib import Path
import os
import platform
import shutil
import tempfile

import cv2
import mujoco
import numpy as np
import trimesh

from ..astra_client import write_json
from ..checkpoint_contract import load_json,local_file
from ..dynamic_replay.bundle import load_replay_run
from ..physics_assets import load_physics_assets
from ..replay_inputs import check_reference,reference,load_replay_inputs
from ..scene_spec import require,sha256
from ..sim_scene import load_sim_scene
from .events import analyze
from .timeline import validate_config,build_timeline
from .render import render_videos,check_video
from .page import write_page

SCHEMA='ar2s.astra63.replay_review.v1'
DEFAULT_CONFIG=Path(__file__).with_name('config.json')


def sources(run_path):
    run,execution,diagnostics=load_replay_run(run_path)
    require(run['handoff']['M6_review_available'] is True,'M5 has no valid states to review')
    scene_path=check_reference(run['sources']['sim_scene'],run_path.parent);scene,payload=load_sim_scene(scene_path)
    replay_path=check_reference(run['sources']['replay_inputs'],run_path.parent);replay,original=load_replay_inputs(replay_path)
    physics_path=check_reference(scene['sources']['physics_assets'],scene_path.parent);physics,_=load_physics_assets(physics_path)
    paths={'replay_run':run_path,'sim_scene':scene_path,'replay_inputs':replay_path,'physics_assets':physics_path}
    forbidden=[p.parent for p in paths.values()]
    forbidden += [check_reference(run['sources']['preflight'],run_path.parent).parent,
                  check_reference(scene['sources']['cp1_package'],scene_path.parent).parent,
                  check_reference(replay['sources']['prepared']['trajectory.h5'],replay_path.parent).parent]
    return run,execution,diagnostics,scene,payload,replay,original,physics,paths,forbidden


def build(run_path,output,config_path=DEFAULT_CONFIG,progress=print):
    run_path,output,config_path=run_path.resolve(),output.resolve(),config_path.resolve()
    require(not output.exists(),'Review output exists; use a fresh directory')
    run,execution,diagnostics,scene,payload,replay,original,physics,paths,forbidden=sources(run_path)
    require(not any(output.is_relative_to(p) for p in forbidden),'Output inside upstream bundle')
    config=load_json(config_path);validate_config(config)
    require(config['real_pair_tolerance_ms']<=original['time_alignment.json']['video_matching']['max_error_ms'],'Review cannot silently loosen M1 pairing tolerance')
    with np.load(local_file(run_path.parent,run['states']),allow_pickle=False) as f:states={k:f[k] for k in f.files}
    with np.load(local_file(run_path.parent,run['contacts']),allow_pickle=False) as f:raw={k:f[k] for k in f.files}
    catalogue=load_json(local_file(run_path.parent,run['contact_catalogue']));observed=load_json(local_file(run_path.parent,run['observed_robot']))
    obj=next(o for o in physics['objects'] if o['object_id']==config['target_object'])
    mesh_path=check_reference(obj['geometry_source'],paths['physics_assets'].parent)
    mesh=trimesh.load(str(mesh_path),force='mesh',process=False);vertices=np.asarray(mesh.vertices)
    require(vertices.ndim==2 and vertices.shape[1]==3 and len(vertices)>3 and np.isfinite(vertices).all(),'Invalid source geometry')
    timeline=build_timeline(states,original['time_alignment.json'],config)
    events,traces=analyze(states,raw,catalogue,physics,vertices,config,execution,observed,payload['control_mapping'],payload['control_schedule'])
    events['geometry_evidence']={'source':obj['geometry_source'],'relative_to':'physics_assets_manifest_directory','object_id':obj['object_id'],'vertex_count':len(vertices),'units':'metres'}
    if progress:progress(f"M6 simulated outcome: {events['task_outcome']}; mesh clearance max={events['simulated_evidence']['max_mesh_bottom_clearance_m']:.6f} m")
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m6-',dir=output.parent) as temp:
        work=Path(temp)/'bundle';work.mkdir()
        for name,value in [('config',config),('timeline',timeline),('events',events),('evidence_traces',traces)]:write_json(work/(name+'.json'),value)
        model=mujoco.MjModel.from_xml_path(str(local_file(paths['sim_scene'].parent,scene['scene'])))
        render=render_videos(model,states,catalogue,payload['cameras'],replay,paths['replay_inputs'].parent,original['time_alignment.json'],timeline,events,work,config,progress)
        write_json(work/'render.json',render);write_page(work,timeline,events,traces,render,run)
        # Source contracts and M5 asset hashes must be identical after rendering.
        load_replay_run(run_path)
        package=Path(__file__).parent;parent=package.parent
        files=sorted(parent.glob('*.py'))+sorted((parent/'dynamic_replay').glob('*.py'))+sorted(p for p in package.iterdir() if p.suffix in ('.py','.html','.json'))
        provenance={'module':'CP2-M6','python':platform.python_version(),'numpy':np.__version__,'mujoco':mujoco.__version__,'opencv':cv2.__version__,
                    'trimesh':trimesh.__version__,'MUJOCO_GL':os.environ.get('MUJOCO_GL','default'),'ffmpeg_version':render['ffmpeg_version'],
                    'source_code':{str(p.relative_to(parent)):sha256(p) for p in files},'model_calls':0,'physics_rollouts':0,
                    'baseline_policy':'Read only the first saved M5 baseline; no new dynamics, scene tuning, robot motion reconstruction or object animation.'}
        write_json(work/'run.json',provenance)
        assets=[{'path':str(p.relative_to(work)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(work.rglob('*')) if p.is_file()]
        manifest={'schema_version':SCHEMA,'module':'CP2-M6','episode_uuid':run['episode_uuid'],'status':'review_materials_complete',
                  'CP2_baseline_review_complete':execution['baseline_complete'],'baseline_complete':execution['baseline_complete'],
                  'simulated_task_outcome':events['task_outcome'],'real_task_outcome':'unannotated',
                  'physical_fidelity_accepted':False,'sources':{k:reference(v,output) for k,v in paths.items()},'assets':assets,
                  'config':'config.json','timeline':'timeline.json','events':'events.json','evidence_traces':'evidence_traces.json',
                  'render':'render.json','viewer':'index.html','run':'run.json','inherited_fidelity':run['inherited_fidelity'],
                  'meaning':'CP2 baseline completion means a recorded fixed-configuration replay and inspectable synchronized review, not task success or real-world fidelity. Outcome is based on simulated state/geometry/contact evidence; real event annotations and independent visual acceptance remain absent.'}
        write_json(work/'replay_review.json',manifest)
        load_review(work/'replay_review.json',verify_sources=False)
        work.rename(output)
    return manifest


def load_review(path,*,verify_sources=True):
    path=path.resolve();root=path.parent;value=load_json(path)
    require(value['schema_version']==SCHEMA,'Unsupported replay review')
    names=[a['path'] for a in value['assets']];require(len(names)==len(set(names)),'Duplicate review assets')
    for key in ('config','timeline','events','evidence_traces','render','viewer','run'):require(value[key] in names,'Missing review artifact')
    for item in value['assets']:
        p=local_file(root,item['path']);require(p.stat().st_size==item['bytes'] and sha256(p)==item['sha256'],'Changed review artifact: '+item['path'])
    timeline=load_json(local_file(root,value['timeline']));events=load_json(local_file(root,value['events']));render=load_json(local_file(root,value['render']))
    require(value['baseline_complete'] is events['baseline_complete'] and value['simulated_task_outcome']==events['task_outcome'],'Outcome mismatch')
    require(type(value['baseline_complete']) is bool and value['CP2_baseline_review_complete'] is value['baseline_complete'],'Invalid CP2 completion')
    require(value['real_task_outcome']=='unannotated' and value['physical_fidelity_accepted'] is False,'Unsupported real-fidelity claim')
    frames=timeline['frames'];fps=timeline['fps'];require(len(frames)>0,'Empty timeline')
    for i,f in enumerate(frames):
        require(f['frame_index']==i and f['presentation_time_s']==i/fps and f['sim_time_s']>=0,'Broken presentation timeline')
        if i:require(f['review_time_s']>frames[i-1]['review_time_s'] and f['state_index']>=frames[i-1]['state_index'],'Nonmonotonic review')
    for role,record in render['videos'].items():
        require(record['path'] in names and record['poster'] in names,'Missing video/poster inventory')
        probe=record['probe'];check_video(local_file(root,record['path']),len(frames),probe['width'],probe['height'],fps)
    require(render['physics_steps']==0 and render['rendered_frames']==len(frames)*len(render['videos']),'Unexpected render execution')
    if verify_sources:
        paths={k:check_reference(v,root) for k,v in value['sources'].items()}
        run,_,_=load_replay_run(paths['replay_run']);scene,payload=load_sim_scene(paths['sim_scene'])
        require(run['episode_uuid']==value['episode_uuid'] and run['baseline_complete'] is value['baseline_complete'],'Review identity changed')
        require(paths['sim_scene']==check_reference(run['sources']['sim_scene'],paths['replay_run'].parent),'Review uses different scene')
        require(paths['physics_assets']==check_reference(scene['sources']['physics_assets'],paths['sim_scene'].parent),'Review uses different physics')
        require(paths['replay_inputs']==check_reference(run['sources']['replay_inputs'],paths['replay_run'].parent),'Review uses different timeline')
        _,original=load_replay_inputs(paths['replay_inputs']);config=load_json(local_file(root,value['config']))
        with np.load(local_file(paths['replay_run'].parent,run['states']),allow_pickle=False) as states:
            require(build_timeline(states,original['time_alignment.json'],config)==timeline,'Review mapping differs from actual source timestamps')
        check_reference(events['geometry_evidence']['source'],paths['physics_assets'].parent)
    return value,events,timeline


def publish_snapshot(source,output):
    source,output=source.resolve(),output.resolve();value,_,_=load_review(source)
    require(not output.exists() and not output.is_relative_to(source.parent),'Publication requires a fresh independent directory')
    paths={k:check_reference(v,source.parent) for k,v in value['sources'].items()}
    *_,forbidden=sources(paths['replay_run'])
    require(not any(output.is_relative_to(p) for p in forbidden),'Publication inside input bundle')
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m6-publish-',dir=output.parent) as tmp:
        work=Path(tmp)/'bundle';shutil.copytree(source.parent,work)
        value['sources']={k:reference(v,output) for k,v in paths.items()}
        write_json(work/'replay_review.json',value);work.rename(output)
    load_review(output/'replay_review.json');return value


def restore_cache(path):
    path=path.resolve();root=path.parent;stored=load_json(path);require(stored['schema_version']==SCHEMA,'Unsupported review')
    source=check_reference(stored['sources']['replay_run'],root)
    with tempfile.TemporaryDirectory(prefix='.cp2-m6-rebuild-',dir=root.parent) as temp:
        regenerated=Path(temp)/'bundle';build(source,regenerated,root/'config.json');copies=[]
        for item in stored['assets']:
            p=local_file(regenerated,item['path'])
            require(p.stat().st_size==item['bytes'] and sha256(p)==item['sha256'],'Rebuilt review differs: '+item['path'])
            relative=Path(item['path']);dest=(root/relative).resolve()
            require(not relative.is_absolute() and '..' not in relative.parts and dest.is_relative_to(root),'Unsafe restore destination')
            if dest.exists():require(dest.is_file() and sha256(dest)==item['sha256'],'Existing review changed; not overwriting')
            else:copies.append((p,dest))
        for p,dest in copies:
            dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(p,dest)
    load_review(path);return len(copies)
