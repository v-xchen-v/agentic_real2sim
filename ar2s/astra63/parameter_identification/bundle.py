"""Frozen observations, full-prefix parameter grid, diagnostics and independent candidate artifacts."""
import json
import platform
import shutil
import tempfile
from pathlib import Path
import cv2
import h5py
import mujoco
import numpy as np
import trimesh
from scipy.spatial import ConvexHull
from ..astra_client import write_json
from ..checkpoint_contract import load_json,local_file
from ..scene_spec import require,sha256
from ..replay_inputs import check_reference,reference
from ..replay_review.bundle import sources
from ..replay_review.events import analyze,mesh_clearance
from ..dynamic_replay.engine import run_once
from ..dynamic_replay.diagnostics import summarize,observed_robot_comparison
from ..static_background.observations import extract_frames
from .observations import CONFIG,make_images,validate_reply
from .contacts import diagnose
from .parameters import apply_friction
from .scoring import score,select
from .working_friction import write_manifest

SCHEMA='ar2s.astra63.parameter_identification.v1'


def arrays(path):
    with np.load(path,allow_pickle=False) as f:return {k:f[k] for k in f.files}


def save_observations(source,work,replay,paths,original,config,episode):
    manifest=load_json(source);require(manifest['schema_version']=='ar2s.astra63.real_motion_observations.v1' and manifest['episode_uuid']==episode,'Real-observation identity mismatch')
    require(load_json(source.parent/'config.json')==config and sha256(source.parent/'config.json')==manifest['config_sha256'],'Observation/search config changed after labeling')
    require(sha256(paths['replay_inputs'].parent/'time_alignment.json')==manifest['alignment_sha256'],'Observation time alignment changed')
    dest=work/'real_observations';dest.mkdir();shutil.copyfile(source,dest/'observations.json');shutil.copyfile(source.parent/'config.json',dest/'config.json')
    observations=[];event_evidence={}
    for role,camera in manifest['cameras'].items():
        mapping=camera['mapping'];require([r['time_index'] for r in mapping]==list(range(len(config['observation_times_s']))),'Incomplete observation sampling')
        video_key=original['time_alignment.json']['cameras'][role]['video_source_key'];video=check_reference(replay['sources']['prepared'][video_key],paths['replay_inputs'].parent)
        require(sha256(video)==camera['video_sha256'],'Real video changed');native=extract_frames(video,sorted(set(r['frame_index'] for r in mapping)),1280)
        actual_frames=original['time_alignment.json']['cameras'][role]['frames']
        for r in mapping:
            require(r['capture_time_s']==actual_frames[r['frame_index']]['capture_time_s'],'Forged capture timestamp')
            require(r['split']==('fit' if r['time_index'] in config['fit_time_indices'] else 'holdout'),'Fit/holdout split changed')
        for batch in camera['batches']:
            folder=local_file(source.parent,batch['directory']+'/observations.json').parent;reply=load_json(folder/'observations.json');response=load_json(folder/'response.json');records=load_json(folder/'mapping.json')
            require(sha256(folder/'observations.json')==batch['reply_sha256'] and response['success'] and response['model']==manifest['model'] and json.loads(response['text'])==reply,'Edited/failed real observation')
            require(records==[mapping[r['time_index']] for r in records],'Batch mapping differs')
            validate_reply(reply,[r['time_index'] for r in records]);target=dest/batch['directory'];target.mkdir(parents=True)
            for name in ('observations.json','response.json','request.json','request_transport.json','images.json','mapping.json'):shutil.copyfile(folder/name,target/name)
            images,_=make_images(native,records,target);require(images==load_json(target/'images.json'),'Observation JPEG differs')
            request=load_json(target/'request.json');require([x['image_url']['sha256'] for x in request['input'][0]['content'] if x['type']=='input_image']==[x['sha256'] for x in images],'Actual sent images differ')
            for frame,r in zip(reply['frames'],records):observations.append({**frame,**r,'camera':role,'evidence_directory':'real_observations/'+batch['directory']})
        frames=sorted([f for f in observations if f['camera']==role],key=lambda f:f['capture_time_s']);require(len(frames)==len(mapping),'Missing real observations')
        lifted=[f for f in frames if f['can_state']=='visibly_clear_of_table'];table=[f for f in frames if f['can_state']=='resting_on_table'];inside=[f for f in frames if f['can_state']=='inside_bowl_projection']
        first=lifted[0]['capture_time_s'] if lifted else None;previous=[f['capture_time_s'] for f in table if first is not None and f['capture_time_s']<first]
        event_evidence[role]={'first_sample_visibly_clear_s':first,'last_prior_on_table_s':max(previous) if previous else None,'inside_bowl_projection_samples_s':[f['capture_time_s'] for f in inside],
                              'meaning':'Model-observed image states at sparse captures; brackets are unresolved intervals, not exact contact/lift/containment truth.'}
    write_json(work/'real_motion.json',{'observations':observations,'event_evidence':event_evidence,'independent_acceptance':False})
    return observations


def build(run_path,observation_path,output,config_path=CONFIG,progress=print):
    run_path,observation_path,output=map(lambda p:p.resolve(),(run_path,observation_path,output))
    require(not output.exists(),'Use a new M8 output directory')
    config=load_json(config_path);require(config['schema_version']=='ar2s.astra63.parameter_identification_config.v1','Unsupported config')
    multipliers=config['friction_multipliers'];require(len(multipliers)<=config['max_rollouts']==5 and multipliers[0]==1 and len(set(multipliers))==len(multipliers),'Invalid frozen rollout budget/grid')
    require(set(config['fit_time_indices']).isdisjoint(config['holdout_time_indices']) and sorted(config['fit_time_indices']+config['holdout_time_indices'])==list(range(len(config['observation_times_s']))),'Invalid fit/holdout partition')
    run,execution,diagnostics,scene,payload,replay,original,physics,paths,forbidden=sources(run_path)
    require(not any(output.is_relative_to(p) for p in [*forbidden,observation_path.parent]),'Output inside input bundle')
    original_states=arrays(local_file(run_path.parent,run['states']));original_contacts=arrays(local_file(run_path.parent,run['contacts']))
    catalogue=load_json(local_file(run_path.parent,run['contact_catalogue']));sim_path=local_file(paths['sim_scene'].parent,scene['scene'])
    baseline=mujoco.MjModel.from_xml_path(str(sim_path));replay_config=load_json(run_path.parent/'config.json');review_config=load_json(Path(__file__).parents[1]/'replay_review/config.json')
    h5path=check_reference(replay['sources']['prepared']['trajectory.h5'],paths['replay_inputs'].parent)
    with h5py.File(h5path,'r') as h5:
        group=h5['observation/robot_state'];joints=group['joint_positions'][:];gripper=group['gripper_position'][:].reshape(-1)
        torque_audit={k:{'shape':list(group[k].shape),'finite':bool(np.isfinite(group[k][:]).all()),'used_in_fit':False,'reason':'Units/compensation and relation to fingertip normal force are not independently calibrated.'} for k in ('motor_torques_measured','joint_torques_computed') if k in group}
    features={};meshes={}
    for obj in physics['objects']:
        mesh=trimesh.load(str(check_reference(obj['geometry_source'],paths['physics_assets'].parent)),force='mesh',process=False);v=np.asarray(mesh.vertices);meshes[obj['object_id']]=v;center=(v.min(0)+v.max(0))/2
        if obj['object_id']==config['target']:
            features['can_top']=[float(center[0]),float(center[1]),float(v[:,2].max())];features['can_bottom']=[float(center[0]),float(center[1]),float(v[:,2].min())]
        if obj['object_id']=='receiving_bowl':features['bowl_opening']=[float(center[0]),float(center[1]),float(v[:,2].max())]
    vertices=meshes[config['target']];hull=vertices[ConvexHull(vertices).vertices]
    poses=original_states['object_pose_world_xyz_wxyz'][::4095,catalogue['objects'].index(config['target'])]
    a,b=mesh_clearance(poses,vertices,physics['support']);c,d=mesh_clearance(poses,hull,physics['support']);require(np.allclose(a,c,rtol=0,atol=1e-10) and np.array_equal(b,d),'Convex hull changed support extrema')
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m8-',dir=output.parent) as tmp:
        work=Path(tmp)/'bundle';work.mkdir();(work/'candidates').mkdir();write_json(work/'config.json',config)
        observations=save_observations(observation_path,work,replay,paths,original,config,run['episode_uuid'])
        write_json(work/'features.json',{'local_features_m':features,'method':'Can cap/bottom and bowl opening centers from fixed source mesh extents. Image correspondences may be biased by occlusion/model annotations.','clearance_vertex_count':len(hull),'original_vertex_count':len(vertices),'extrema_equivalence_checked':True})
        write_json(work/'torque_audit.json',torque_audit)
        baseline_contact=diagnose(baseline,original_states,original_contacts,catalogue,config);write_json(work/'baseline_contact_diagnosis.json',baseline_contact)
        baseline_observed=load_json(run_path.parent/'observed_robot.json');rows=[r['sim_minus_observed_arm_rad'] for r in baseline_observed['rows'] if r['paired'] and r['state_read_midpoint_time_s']<=config['precontact_end_s']]
        robot_rms=float(np.max(np.sqrt(np.mean(np.asarray(rows)**2,axis=0))))
        write_json(work/'pre_search.json',{'observations_frozen_sha256':sha256(work/'real_motion.json'),'config_sha256':sha256(work/'config.json'),
                   'baseline_max_precontact_joint_rms_rad':robot_rms,'simulation_only_contact_diagnosis':baseline_contact['summary'],
                   'parameter_scope':'four pad sliding-friction material multipliers; mass remains 50g baseline assumption; all controllers and geometry frozen'})
        results=[]
        for multiplier in multipliers:
            name='mu_'+format(multiplier,'.2f').replace('.','p');folder=work/'candidates'/name;folder.mkdir();(folder/'cache').mkdir()
            model=mujoco.MjModel.from_xml_path(str(sim_path));overrides=apply_friction(model,baseline,config,multiplier);write_json(folder/'override.json',overrides)
            if progress:progress(f'M8 full replay {name} ({len(results)+1}/{len(multipliers)})')
            ex,states,contacts,cat,dispatch=run_once(model,payload,physics['objects'],physics['support']['object_id'],folder/'cache',replay_config,progress)
            # run_once returns contact fields without the on-disk sample/offset index.
            contacts=arrays(folder/'cache/contacts.npz')
            if multiplier==1:
                require(ex['baseline_complete'] and sha256(folder/'cache/states.npz')==sha256(local_file(run_path.parent,run['states'])) and sha256(folder/'cache/contacts.npz')==sha256(local_file(run_path.parent,run['contacts'])),'Baseline reproduction differs; parameter search stopped')
            numerical=summarize(ex,states,contacts,cat,payload['control_mapping'],replay_config)
            observed=observed_robot_comparison(states,original['time_alignment.json'],joints,gripper,payload['control_mapping'],payload['control_schedule'])
            contact=diagnose(model,states,contacts,cat,config) if ex['valid_state_samples'] else {'summary':{},'traces':[],'contacts':[]}
            if ex['baseline_complete']:
                events,traces=analyze(states,contacts,cat,physics,hull,review_config,ex,observed,payload['control_mapping'],payload['control_schedule'])
                loss=score(states,cat,payload['cameras'],features,observations,config)
            else:events={'task_outcome':'incomplete_replay','events':[]};traces={};loss={'summary':{'fit':{'loss':None,'count':0},'holdout':{'loss':None,'count':0}},'points':[]}
            for key,val in [('execution',ex),('numerical',numerical),('observed_robot',observed),('contacts',contact),('events',events),('evidence_traces',traces),('score',loss),('catalogue',cat),('command_dispatch',dispatch)]:write_json(folder/(key+'.json'),val)
            # Every pad-target contact must actually receive the requested mixed sliding coefficient.
            for record in contact['contacts']:
                if record['pad']:
                    pad=next(g for g in record['geom_names'] if g in config['pad_geom_names']);mu=float(model.geom(pad).friction[0])
                    require(record['condim']==3 and np.allclose(record['effective_friction'][:2],[mu,mu]),'Friction override not effective at actual contact')
            result={'id':name,'multiplier':multiplier,'execution_complete':ex['baseline_complete'],'numerically_accepted':numerical['numerical_budget_status']=='within_declared_diagnostic_budgets',
                    'task_outcome':events['task_outcome'],'score':loss['summary'],'contact_summary':{k:v for k,v in contact['summary'].items() if k!='actual_contact_parameters'},
                    'simulated_evidence':events.get('simulated_evidence',{}),'arm_observation_rms_rad':observed.get('rms_arm_error_rad'),
                    'artifacts':'candidates/'+name,'state_sha256':sha256(folder/'cache/states.npz')}
            results.append(result);write_json(work/'search_history.json',{'candidates':results,'budget':config['max_rollouts'],'selection_rule':'Minimum fit-only can-point Huber loss among complete numerically accepted runs; holdout never selects.'})
        selection=select(results,config,robot_rms)
        report={'schema_version':SCHEMA,'status':selection['status'],'selection':selection,'candidates':results,'physics_rollouts':len(results),
                'baseline_reproduced_exactly':True,'real_observation_acceptance':'model_proposals_not_independent_truth','independent_physical_acceptance':False,
                'fixed_assumptions':['original CP1/M3 geometry and camera calibration','original controller and command clock','unmeasured 50g can mass/inertia','original friction cone, condim, solver and timestep'],
                'unidentified_parameters':['real mass/inertia','actual fingertip normal force','controller/hardware equivalence','bowl/contact friction without sufficient real excitation'],
                'limitations':['Only a frozen one-dimensional grid, not a global joint fit.','Pad material override affects any existing non-can pad contacts; these are audited per candidate.','Pixel keypoints are uncertain model proposals; same-episode holdout is not external validation.','Sliding during a brief unstable contact does not prove a stable grasp followed by slip.']}
        write_json(work/'identification_report.json',report)
        source_files=sorted(Path(__file__).parent.glob('*.py'))+sorted(Path(__file__).parent.glob('*.json'))
        write_json(work/'run.json',{'python':platform.python_version(),'mujoco':mujoco.__version__,'numpy':np.__version__,'source_code':{p.name:sha256(p) for p in source_files},'new_model_calls_during_build':0,'retained_real_observation_calls':8,'physics_rollouts':len(results)})
        source_refs={'baseline_run':reference(run_path,output)}
        assets=[{'path':str(p.relative_to(work)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(work.rglob('*')) if p.is_file()]
        manifest={'schema_version':SCHEMA,'episode_uuid':run['episode_uuid'],'status':selection['status'],'sources':source_refs,'assets':assets,
                  'report':'identification_report.json','observations':'real_observations/observations.json','physics_rollouts':len(results),'independent_physical_acceptance':False}
        write_manifest(work, manifest)
        work.rename(output)
    return manifest
