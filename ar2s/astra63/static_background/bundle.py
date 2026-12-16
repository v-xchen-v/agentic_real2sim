"""M7 reproducible background package built on frozen CP2 contracts."""
from pathlib import Path
import json
import copy
import platform
import shutil
import tempfile
import cv2
import mujoco
import numpy as np
from ..astra_client import write_json
from ..checkpoint_contract import load_json,local_file
from ..replay_inputs import check_reference,reference
from ..replay_review.bundle import sources
from ..replay_review.render import check_video
from ..textured_review.bundle import load_colored_review
from ..scene_spec import require,sha256
from ..measurement_geometry import points_from_depth,validate_rectification
from .observations import DEFAULT_CONFIG,extract_frames,validate_reply
from .reconstruction import reconstruct,mesh_from_depth,write_obj,backdrop,cross_view_check,exclusion_mask,temporal_background
from .model import make_model
from .render import render_videos
from .page import write_background_page

SCHEMA='ar2s.astra63.static_background.v1'


def png(path,array):
    require(cv2.imwrite(str(path),array),'Cannot save '+str(path))


def save_camera(work,role,data,camera,config,support):
    folder=work/'background';folder.mkdir(exist_ok=True)
    for key in ('clean','filled','audit'):png(folder/f'{role}_{key}.png',data[key])
    for key in ('observed','depth_valid'):png(folder/f'{role}_{key}.png',data[key].astype(np.uint8)*255)
    z=data['depth'];valid=data['depth_valid'];color=np.zeros_like(data['clean'])
    value=(np.clip(np.nan_to_num(z),0,3)/3*255).astype(np.uint8)
    color=cv2.applyColorMap(value,cv2.COLORMAP_TURBO);color[~valid]=0;png(folder/f'{role}_depth_preview.png',color)
    overlays=[]
    for index,(image,mask) in enumerate(zip(data['images'],data['masks'])):
        view=image.copy();view[mask]=(view[mask]*.45+np.array([180,35,180])*.55).astype(np.uint8)
        cv2.putText(view,f'{role} f={config["frame_indices"][index]}',(10,22),cv2.FONT_HERSHEY_SIMPLEX,.6,(0,255,255),1,cv2.LINE_AA)
        overlays.append(view)
    png(folder/f'{role}_mask_sheet.png',np.concatenate([np.concatenate(overlays[i:i+2],axis=1) for i in range(0,len(overlays),2)],axis=0))
    np.savez_compressed(folder/f'{role}_evidence.npz',depth_m=z,depth_valid=valid,observed=data['observed'],
                        observation_count=data['count'],temporal_color_mad=data['mad'],depth_count=data['depth_count'],
                        depth_mad=data['depth_mad'],exclusion_masks=data['masks'],K=data['K'])
    world=np.linalg.inv(np.asarray(camera['T_left_camera_from_world']))
    v,uv,f=mesh_from_depth(z,data['K'],world,config['mesh_stride'],config['mesh_relative_edge_limit'])
    write_obj(folder/f'{role}_surface.obj',v,uv,f)
    height,width=z.shape
    bv,bu,bf=backdrop(data['K'],world,(width,height),config['display_backdrop_depth_m'])
    write_obj(folder/f'{role}_backdrop.obj',bv,bu,bf)
    # Full geometric round-trip: the mesh is actually in the shared metric frame.
    t=np.asarray(camera['T_left_camera_from_world']);projected=v@t[:3,:3].T+t[:3,3]
    pixels=projected@data['K'].T;pixels=pixels[:,:2]/pixels[:,2:]
    expected=np.c_[uv[:,0]*width-.5,(1-uv[:,1])*height-.5]
    error=float(np.max(np.linalg.norm(pixels-expected,axis=1)));require(error<1e-5,'Background camera/world projection mismatch')
    world_points=points_from_depth(z,data['K'],t)[valid]
    support_t=np.asarray(support['T_world_from_object']);local=(world_points-support_t[:3,3])@support_t[:3,:3]
    extent=np.asarray(support['extent_xyz_m']);near=(np.abs(local[:,0])<=extent[0]/2)&(np.abs(local[:,1])<=extent[1]/2)&(np.abs(local[:,2])<.15)
    heights=local[near,2]
    support_report={'near_support_points':int(len(heights)),'median_surface_minus_original_support_m':float(np.median(heights)) if len(heights) else None,
                    'meaning':'Read-only alignment diagnostic; no support/body/camera motion correction. Multi-surface points may include other static geometry.'}
    return {'observed_fraction':float(data['observed'].mean()),'synthetic_fill_fraction':float((~data['observed']).mean()),
            'metric_depth_fraction':float(valid.mean()),'depth_range_m':[float(np.nanmin(z)),float(np.nanmax(z))],
            'mesh':{'vertices':len(v),'triangles':len(f),'world_roundtrip_max_px':error,'path':f'background/{role}_surface.obj'},
            'backdrop':{'path':f'background/{role}_backdrop.obj','depth_m':config['display_backdrop_depth_m'],'metric_evidence':False},
            'stability':data['stability'],'stereo_frames':data['stereo_reports'],'support_alignment':support_report}


def build(colored_path,annotations_path,stereo_path,output,config_path=DEFAULT_CONFIG,progress=print,supplemental_path=None):
    colored_path,annotations_path,stereo_path,output=map(lambda p:p.resolve(),(colored_path,annotations_path,stereo_path,output))
    require(not output.exists(),'Use a new M7 output directory')
    config=load_json(config_path);require(config['schema_version']=='ar2s.astra63.static_background_config.v1','Unsupported config')
    require(config['width']==640 and len(config['frame_indices'])%2==0 and config['offscreen_samples']==0,'Unsupported display/config convention')
    require(config['display_backdrop_depth_m']>config['depth_range_m'][1],'Display carrier must be beyond reconstructed surfaces')
    require(config['min_observations']>=2 and config['min_depth_observations']>=2 and config['mesh_stride']>=1,'Invalid evidence requirements')
    require(config['mask_dilation_px']>=0 and config['lr_tolerance_px']>0 and config['mesh_relative_edge_limit']>0,'Invalid reconstruction settings')
    colored=load_colored_review(colored_path)
    review_path=check_reference(colored['sources']['baseline_review'],colored_path.parent);review=load_json(review_path)
    run_path=check_reference(review['sources']['replay_run'],review_path.parent)
    run,execution,diagnostics,scene,payload,replay,original,physics,paths,forbidden=sources(run_path)
    require(not any(output.is_relative_to(p) for p in [*forbidden,colored_path.parent,annotations_path.parent,stereo_path.parent]),'Output inside upstream bundle')
    supplemental=None
    if supplemental_path is not None:
        supplemental_path=supplemental_path.resolve();supplemental=load_json(supplemental_path)
        response=load_json(supplemental_path.parent/'response.json')
        require(response['success'] and response['model']=='gpt-6.3-astra' and json.loads(response['text'])==supplemental,'Supplemental reply edited or failed')
        require(set(supplemental)=={'ext1','ext2'},'Supplement must cover both cameras')
    annotations=load_json(annotations_path);stereo=load_json(stereo_path)
    require(annotations['schema_version']=='ar2s.astra63.background_annotations.v1','Unsupported annotation format')
    require(annotations['episode_uuid']==stereo['episode_uuid']==run['episode_uuid'],'Episode identity mismatch')
    require(set(annotations['cameras'])==set(stereo['cameras'])==set(payload['cameras'])=={'ext1','ext2'},'Expected two external cameras')
    require(load_json(annotations_path.parent/'config.json')==config,'Annotations/config differ')
    timeline=load_json(colored_path.parent/'timeline.json');events=load_json(colored_path.parent/'events.json');traces=load_json(colored_path.parent/'evidence_traces.json')
    require(config['fps']==timeline['fps'],'Cannot change original review timeline')
    with np.load(local_file(run_path.parent,run['states']),allow_pickle=False) as f:states={k:f[k] for k in f.files}
    catalogue=load_json(local_file(run_path.parent,run['contact_catalogue']))
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m7-',dir=output.parent) as tmp:
        work=Path(tmp)/'bundle';work.mkdir();ann=work/'annotations';ann.mkdir();camera_data={};camera_reports={}
        for name in ('annotations.json','config.json'):shutil.copyfile(annotations_path.parent/name,ann/name)
        if supplemental is not None:
            extra=ann/'supplemental';extra.mkdir();(extra/'images').mkdir()
            for name in ('supplemental.json','response.json','request.json','request_transport.json'):
                shutil.copyfile(supplemental_path.parent/name,extra/name)
            request=load_json(extra/'request.json')
            sent=[part['image_url']['sha256'] for part in request['input'][0]['content'] if part['type']=='input_image']
            regenerated=[]
        for role,camera in payload['cameras'].items():
            calibration=stereo['cameras'][role];a=annotations['cameras'][role]
            require(a['serial']==calibration['serial'] and a['frames']==config['frame_indices'],'Annotation camera/frame mismatch')
            video_key=original['time_alignment.json']['cameras'][role]['video_source_key']
            video=check_reference(replay['sources']['prepared'][video_key],paths['replay_inputs'].parent)
            require(sha256(video)==a['video_sha256']==calibration['source_video_sha256'],'Source video differs')
            validate_rectification({**camera,'serial':a['serial'],'baseline_m':calibration['baseline_m']},calibration)
            reply_path=local_file(annotations_path.parent,a['reply']);require(sha256(reply_path)==a['annotation_sha256'],'Changed annotation')
            reply=validate_reply(load_json(reply_path),config['frame_indices'],640,360)
            response=load_json(reply_path.parent/'response.json')
            require(response['success'] and response['model']==annotations['model'] and json.loads(response['text'])==reply,'Reply was edited or call failed')
            dest=ann/role;dest.mkdir();(dest/'images').mkdir()
            for name in ('annotations.json','response.json','request.json','request_transport.json','images.json'):shutil.copyfile(reply_path.parent/name,dest/name)
            frames=extract_frames(video,config['frame_indices'],config['width'])
            for record in a['images']:
                left=frames[record['frame_index']][0];ok,jpg=cv2.imencode('.jpg',left,[cv2.IMWRITE_JPEG_QUALITY,92]);require(ok,'Cannot encode evidence')
                path=dest/'images'/f'{record["frame_index"]:06d}.jpg';path.write_bytes(jpg.tobytes());require(sha256(path)==record['sha256'],'Sent annotation image changed')
            if supplemental is not None:
                # Recreate the exact first-pass images reviewed by Astra before applying additions.
                cv2.setNumThreads(1)
                images=np.stack([frames[i][0] for i in config['frame_indices']])
                masks=np.stack([exclusion_mask(f,images.shape[1:3],config['mask_dilation_px']) for f in reply['frames']])
                initial=temporal_background(images,masks,config)
                original_image=dest/'images'/f'{config["frame_indices"][0]:06d}.jpg'
                original_copy=extra/'images'/f'{role}_original.jpg';shutil.copyfile(original_image,original_copy)
                regenerated.append(sha256(original_copy))
                for kind in ('filled','audit'):
                    initial_path=extra/'images'/f'{role}_{kind}.png';png(initial_path,initial[kind]);regenerated.append(sha256(initial_path))
                reply=copy.deepcopy(reply)
                for frame in reply['frames']:frame['polygons'].extend(supplemental[role]['polygons'])
                validate_reply(reply,config['frame_indices'],640,360)
            if progress:progress('Reconstructing static background: '+role)
            data=reconstruct(frames,reply,calibration,camera,config,progress)
            camera_data[role]=data;camera_reports[role]=save_camera(work,role,data,camera,config,physics['support'])
        if supplemental is not None:require(regenerated==sent,'Supplemental input images differ from reviewed first-pass images')
        report={'cameras':camera_reports,'cross_view':{a+'_to_'+b:cross_view_check(camera_data[a],camera_data[b],payload['cameras'][a],payload['cameras'][b]) for a,b in [('ext1','ext2'),('ext2','ext1')]},
                'representation':'calibrated_view_conditioned_metric_surfaces','scene_fused':False,'novel_view_validated':False,
                'supplemental_exclusion_applied':supplemental is not None,'independent_mask_acceptance':False,'independent_visual_acceptance':False,
                'depth_method':'Rectified OpenCV SGBM, explicit left/right consistency, texture and temporal checks; invalid depth never filled.',
                'color_method':'Conservative Astra foreground exclusion + temporal median/MAD; fixed-camera assumption checked by static image features.',
                'fill_method':'OpenCV Telea, display-only synthesized pixels; audit mode exposes every filled pixel. Far carrier is not measured geometry.',
                'occlusion_scope':'Metric triangles provide depth occlusion only in source views; holes have no reconstructed occlusion. Requires human visual review.',
                'physical_background':False,'physics_steps':0,'simulated_task_outcome':events['task_outcome']}
        write_json(work/'config.json',config);write_json(work/'background_report.json',report)
        shutil.copyfile(stereo_path,work/'rectified_stereo.json')
        for name in ('timeline.json','events.json','evidence_traces.json'):shutil.copyfile(colored_path.parent/name,work/name)
        model,invariants=make_model(local_file(paths['sim_scene'].parent,scene['scene']),colored_path.parent/'visual',load_json(colored_path.parent/'appearance.json'),work,payload['cameras'])
        write_json(work/'physics_invariants.json',invariants)
        render=render_videos(model,states,catalogue,payload['cameras'],replay,paths['replay_inputs'].parent,original['time_alignment.json'],timeline,events,work,config,
                             colored_path.parent,load_json(colored_path.parent/'render.json'),model.body(physics['support']['object_id']).id,progress)
        write_json(work/'render.json',render);write_background_page(work,timeline,events,traces,render,run,report)
        load_colored_review(colored_path)
        files=sorted(p for p in Path(__file__).parent.iterdir() if p.suffix in ('.py','.json','.html'))
        write_json(work/'run.json',{'python':platform.python_version(),'numpy':np.__version__,'opencv':cv2.__version__,'mujoco':mujoco.__version__,
                   'source_code':{p.name:sha256(p) for p in files},'new_model_calls_during_build':0,'retained_annotation_calls':2+int(supplemental is not None),'physics_rollouts':0,
                   'policy':'Original M5 states and original M6 timeline/outcome; static visual background only. No hidden geometry/collision calibration.'})
        assets=[{'path':str(p.relative_to(work)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(work.rglob('*')) if p.is_file()]
        manifest={'schema_version':SCHEMA,'module':'CP2-M7','episode_uuid':run['episode_uuid'],
                  'status':'partial_metric_background_review_ready','background_3d_representation_available':True,'visual_acceptance':'pending',
                  'physical_fidelity_accepted':False,'physics_steps':0,'source_colored_review':reference(colored_path,output),
                  'sources':{'colored_review':reference(colored_path,output),'stereo_calibration':reference(stereo_path,output)},
                  'supplemental_masks':'annotations/supplemental/supplemental.json' if supplemental is not None else None,'annotation_manifest':'annotations/annotations.json','viewer':'index.html','report':'background_report.json',
                  'simulated_task_outcome':events['task_outcome'],'assets':assets,
                  'limits':['Partial per-view surfaces, not a fused room or arbitrary-camera reconstruction.','Unknown/unstable RGB is synthesized only for display and marked in audit view.','Background has no collision; original support and dynamics unchanged.']}
        write_json(work/'background_package.json',manifest);validate(work/'background_package.json',verify_sources=False);work.rename(output)
    return manifest


def validate(path,verify_sources=True):
    path=path.resolve();root=path.parent;m=load_json(path);require(m['schema_version']==SCHEMA,'Unsupported background package')
    names=[a['path'] for a in m['assets']];require(len(names)==len(set(names)),'Duplicate assets')
    for key in ('config.json','annotations/annotations.json','background_report.json','physics_invariants.json','render.json','index.html','timeline.json','events.json','run.json'):
        require(key in names,'Missing background artifact: '+key)
    for record in m['assets']:
        p=local_file(root,record['path']);require(p.stat().st_size==record['bytes'] and sha256(p)==record['sha256'],'Changed M7 asset: '+record['path'])
    require(m['physics_steps']==0 and not m['physical_fidelity_accepted'] and m['visual_acceptance']=='pending','Unsupported fidelity claim')
    require(load_json(root/'physics_invariants.json')['passed'],'Physical invariants failed')
    render=load_json(root/'render.json');timeline=load_json(root/'timeline.json')
    for variant in render['variants'].values():
        for record in variant.values():
            require(record['path'] in names and record['poster'] in names,'Missing video/poster')
            p=record['probe'];check_video(local_file(root,record['path']),len(timeline['frames']),p['width'],p['height'],timeline['fps'])
    if verify_sources:
        source=check_reference(m['sources']['colored_review'],root);old=load_colored_review(source)
        check_reference(m['sources']['stereo_calibration'],root)
        require(old['episode_uuid']==m['episode_uuid'] and old['simulated_task_outcome']==m['simulated_task_outcome'],'Changed baseline identity')
        require(load_json(source.parent/'timeline.json')==timeline and load_json(source.parent/'events.json')==load_json(root/'events.json'),'Changed timeline/outcome')
    return m


def restore_cache(path):
    path=path.resolve();root=path.parent;stored=load_json(path);require(stored['schema_version']==SCHEMA,'Unsupported M7')
    colored=check_reference(stored['sources']['colored_review'],root);stereo=check_reference(stored['sources']['stereo_calibration'],root)
    with tempfile.TemporaryDirectory(prefix='.cp2-m7-restore-',dir=root.parent) as tmp:
        dest=Path(tmp)/'bundle';build(colored,root/'annotations/annotations.json',stereo,dest,root/'config.json',supplemental_path=local_file(root,stored['supplemental_masks']) if stored.get('supplemental_masks') else None);copies=[]
        for item in stored['assets']:
            source=local_file(dest,item['path']);require(source.stat().st_size==item['bytes'] and sha256(source)==item['sha256'],'Regenerated M7 differs: '+item['path'])
            rel=Path(item['path']);target=(root/rel).resolve();require(not rel.is_absolute() and '..' not in rel.parts and target.is_relative_to(root),'Unsafe restore path')
            if target.exists():require(sha256(target)==item['sha256'],'Refusing to overwrite modified artifact')
            else:copies.append((source,target))
        for source,target in copies:target.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(source,target)
    validate(path);return len(copies)
