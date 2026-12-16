"""CP2-M3: supplied robot, physics assets and calibrated cameras in one scene."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import platform
import os
import shutil
import tempfile
import xml.etree.ElementTree as ET

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from .astra_client import write_json
from .checkpoint_contract import load_json, local_file
from .measurements import checksum_directory
from .physics_assets import load_physics_assets
from .physics_probes import check_compiled_scene
from .physics_xml import numbers
from .replay_inputs import check_reference, load_replay_inputs, reference
from .scene_spec import require, sha256
from .sim_camera import add_camera, raster_projection_check, render_initial
from .sim_robot import (ARM_PREFIX, GRIPPER_PREFIX, attach_robot, control_mapping, initialize,
                        validate_targets, verify_robot_preserved)
from .sim_runtime import reset_scene

SCHEMA='ar2s.astra63.sim_scene.v1'


def collision_audit(model,data,objects,support_id):
    object_names={o['object_id'] for o in objects}
    def role(gid):
        name=model.body(int(model.geom_bodyid[gid])).name
        if name.startswith(GRIPPER_PREFIX):return 'gripper'
        if name.startswith(ARM_PREFIX):return 'arm'
        if name in object_names:return name
        return 'support' if name==support_id else 'unknown'
    groups={};geoms=[]
    for i in range(model.ngeom):
        if not (model.geom_contype[i] or model.geom_conaffinity[i]):continue
        entry={'id':i,'name':model.geom(i).name,'role':role(i),'body':model.body(int(model.geom_bodyid[i])).name,
               'contype':int(model.geom_contype[i]),'conaffinity':int(model.geom_conaffinity[i]),
               'condim':int(model.geom_condim[i]),'priority':int(model.geom_priority[i]),
               'friction':model.geom_friction[i].tolist(),'solref':model.geom_solref[i].tolist(),
               'solimp':model.geom_solimp[i].tolist(),'solmix':float(model.geom_solmix[i])}
        require(entry['role']!='unknown','Unexpected collision geom role')
        key=json.dumps({k:entry[k] for k in ('role','contype','conaffinity','condim','priority','friction','solref','solimp','solmix')},sort_keys=True)
        group=groups.setdefault(key,{**{k:v for k,v in entry.items() if k not in ('id','name','body')},'geom_names':[]})
        group['geom_names'].append(entry['name']);geoms.append(entry)
    groups=list(groups.values());pair_rules=[]
    for a in range(len(groups)):
        for b in range(a+1,len(groups)):
            x,y=groups[a],groups[b]
            if x['role']==y['role']:continue
            enabled=bool((x['contype']&y['conaffinity']) or (y['contype']&x['conaffinity']))
            if x['priority']!=y['priority']:
                winner=x if x['priority']>y['priority'] else y
                friction=winner['friction'];solref=winner['solref'];condim=winner['condim']
            else:
                friction=np.maximum(x['friction'],y['friction']).tolist();condim=max(x['condim'],y['condim'])
                total=x['solmix']+y['solmix']
                weight=x['solmix']/total if total>0 else .5
                solref=(weight*np.asarray(x['solref'])+(1-weight)*np.asarray(y['solref'])).tolist()
            pair_rules.append({'groups':[a,b],'roles':[x['role'],y['role']],'mask_enabled':enabled,
                               'effective_condim':condim,'effective_friction_slide_spin_roll':friction,
                               'effective_solref':solref})
            require(enabled,'Required cross-role collision disabled')
    contacts=[]
    for c in data.contact[:data.ncon]:
        contacts.append({'geom1':model.geom(c.geom1).name,'geom2':model.geom(c.geom2).name,
                         'roles':[role(c.geom1),role(c.geom2)],'distance_m':float(c.dist),'position_world_m':c.pos.tolist(),
                         'dim':int(c.dim),'friction_5d':c.friction.tolist(),'solref':c.solref.tolist()})
    return {'groups':groups,'cross_role_pair_rules':pair_rules,
            'policy':'Original robot self-exclusions and parent filters retained; no new arm/object/support exclusions, no disabled contacts.',
            'initial_contacts':contacts,'initial_min_distance_m':min((x['distance_m'] for x in contacts),default=None),
            'note':'Mixing rules are for these positive solref geoms without explicit contact pairs. New robot pair parameters differ from M2 object-only pairs and require M4 validation.'}


def preserve_robot_geom_defaults(spec,reference):
    # Explicitly carry defaults across nested attachment and serialization.
    for i in range(reference.ngeom):
        geom=spec.geom(ARM_PREFIX+reference.geom(i).name)
        for name in ('contype','conaffinity','condim','priority','solmix','margin','gap'):
            setattr(geom,name,getattr(reference,'geom_'+name)[i])
        for name in ('friction','solref','solimp'):
            setattr(geom,name,getattr(reference,'geom_'+name)[i])


def patch_portable_xml(spec,work,physics,camera_records):
    root=ET.fromstring(spec.to_xml())
    root.set('model','CP2_M3_robot_scene')
    for node in root.findall('.//*[@file]'):
        path=Path(node.get('file')).resolve()
        require(path.is_relative_to(work),'Scene references asset outside its bundle')
        node.set('file',str(path.relative_to(work)))
    # Preserve CP1 pose and explicit M2 inertial precision through MjSpec's XML writer.
    for obj in physics['objects']:
        body=root.find(f".//body[@name='{obj['object_id']}']")
        t=np.asarray(obj['T_world_from_object']);q=Rotation.from_matrix(t[:3,:3]).as_quat()
        body.set('pos',numbers(t[:3,3]));body.set('quat',numbers(q[[3,0,1,2]]))
        inertial=body.find('inertial');inertial.attrib.clear()
        inertial.set('pos',numbers(obj['inertia']['center_of_mass_local_m']))
        inertial.set('mass',str(obj['mass']['value']))
        inertial.set('fullinertia',numbers(obj['inertia']['fullinertia_mujoco']))
    support=physics['support'];node=root.find(f".//body[@name='{support['object_id']}']")
    t=np.asarray(support['T_world_from_object']);q=Rotation.from_matrix(t[:3,:3]).as_quat()
    node.set('pos',numbers(t[:3,3]));node.set('quat',numbers(q[[3,0,1,2]]))
    for role,record in camera_records.items():
        node=root.find(f".//camera[@name='{role}']")
        t=np.asarray(record['T_world_from_mujoco_camera']);q=Rotation.from_matrix(t[:3,:3]).as_quat()
        node.set('pos',numbers(t[:3,3]));node.set('quat',numbers(q[[3,0,1,2]]))
    ET.indent(root)
    return root


def check_options(physics_model,scene):
    names=('timestep','gravity','integrator','solver','iterations','tolerance','cone','impratio','enableflags','disableflags')
    record={}
    for name in names:
        source=getattr(physics_model.opt,name);actual=getattr(scene.opt,name)
        require(np.array_equal(source,actual),'M2 numerical setting changed: '+name)
        record[name]=np.asarray(actual).tolist()
    require(not (scene.opt.disableflags & mujoco.mjtDisableBit.mjDSBL_CONTACT),'Contacts disabled')
    return record


def build(physics_path,output):
    physics_path,output=physics_path.resolve(),output.resolve()
    require(not output.exists(),'M3 output exists; use a fresh directory')
    physics,physics_report=load_physics_assets(physics_path)
    require(physics['readiness']['M2_asset_checks_passed'] and physics_report['success'],'M2 physics assets are blocked')
    replay_path=check_reference(physics['sources']['replay_inputs'],physics_path.parent)
    replay,payloads=load_replay_inputs(replay_path)
    cp1_path=check_reference(physics['sources']['cp1_package'],physics_path.parent);cp1=load_json(cp1_path)
    prepared=check_reference(replay['sources']['prepared']['trajectory.h5'],replay_path.parent).parent
    require(not any(output.is_relative_to(p) for p in (physics_path.parent,replay_path.parent,cp1_path.parent,prepared)),
            'Output inside input bundle')
    schedule=payloads['control_schedule.json'];robot=payloads['robot_manifest.json']
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.cp2-m3-',dir=output.parent) as tmp:
        work=Path(tmp)/'bundle';work.mkdir()
        for obj in physics['objects']:
            for item in obj['collision_pieces']:
                destination=work/item['path'];destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(local_file(physics_path.parent,item['path']),destination)
        source_xml=local_file(physics_path.parent,physics['collision_scene'])
        shutil.copyfile(source_xml,work/'scene.xml')
        source_model=mujoco.MjModel.from_xml_path(str(source_xml))
        spec=mujoco.MjSpec.from_file(str(work/'scene.xml'))
        for mesh in spec.meshes:mesh.file=str((work/mesh.file).resolve())
        for geom in spec.geoms:
            if geom.name!=physics['support']['object_id']:geom.group=3
        visual_colors={o['object_id']:o['color_rgb'] for o in load_json(local_file(cp1_path.parent,cp1['evidence']['build_plan']))['objects']}
        for obj in physics['objects']:
            key=obj['object_id'];source=check_reference(obj['geometry_source'],physics_path.parent)
            destination=work/'visual'/(key+'.obj');destination.parent.mkdir(exist_ok=True);shutil.copyfile(source,destination)
            mesh=spec.add_mesh();mesh.name=key+'_visual';mesh.file=str(destination)
            geom=spec.body(key).add_geom();geom.name=key+'_visual';geom.type=mujoco.mjtGeom.mjGEOM_MESH
            geom.meshname=mesh.name;geom.contype=0;geom.conaffinity=0;geom.mass=0.;geom.group=2
            geom.rgba=[*visual_colors[key],1.]
        reference_robot=attach_robot(spec,robot,replay_path.parent,work)
        preserve_robot_geom_defaults(spec,reference_robot)
        spec.visual.global_.offwidth=max(c['eye_size'][0] for c in cp1['cameras'].values())
        spec.visual.global_.offheight=max(c['eye_size'][1] for c in cp1['cameras'].values())
        light=spec.worldbody.add_light();light.name='scene_light';light.type=mujoco.mjtLightType.mjLIGHT_DIRECTIONAL
        light.pos=[0,0,2];light.dir=[.2,.1,-1];light.ambient=[.4,.4,.4];light.diffuse=[.7,.7,.7];light.castshadow=False
        texture=spec.add_texture();texture.name='plain_background';texture.type=mujoco.mjtTexture.mjTEXTURE_SKYBOX
        texture.builtin=mujoco.mjtBuiltin.mjBUILTIN_FLAT;texture.width=128;texture.height=128;texture.rgb1=[.92,.92,.92]
        cameras={role:add_camera(spec,role,camera) for role,camera in cp1['cameras'].items()}
        # Compile and then serialize; the reloaded XML, not an in-memory spec, is the deliverable.
        spec.compile()
        xml=patch_portable_xml(spec,work,physics,cameras)
        (work/'scene.xml').write_text(ET.tostring(xml,encoding='unicode')+'\n')
        model=mujoco.MjModel.from_xml_path(str(work/'scene.xml'))
        robot_checks=verify_robot_preserved(reference_robot,model)
        physical_checks=check_compiled_scene(model,physics['objects'])
        numeric=check_options(source_model,model)
        mapping=control_mapping(model);target_check=validate_targets(model,mapping,schedule)
        data,init_policy=initialize(model,mapping,schedule)
        require(np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all(),'Non-finite initial state')
        keyframe=ET.SubElement(xml,'keyframe')
        ET.SubElement(keyframe,'key',name='cp2_initial',time='0',qpos=numbers(data.qpos),qvel=numbers(data.qvel),ctrl=numbers(data.ctrl))
        ET.indent(xml);(work/'scene.xml').write_text(ET.tostring(xml,encoding='unicode')+'\n')
        initial={'schema_version':'ar2s.astra63.sim_initial_state.v1','keyframe':'cp2_initial',
                 'qpos':data.qpos.tolist(),'qvel':data.qvel.tolist(),'ctrl':data.ctrl.tolist(),
                 'act':data.act.tolist(),'policy':init_policy,'time_s':0.}
        model=mujoco.MjModel.from_xml_path(str(work/'scene.xml'));data=reset_scene(model,initial)
        require(control_mapping(model)==mapping,'Mapping changed on XML reload')
        robot_checks=verify_robot_preserved(reference_robot,model)
        physical_checks=check_compiled_scene(model,physics['objects'])
        audit=collision_audit(model,data,physics['objects'],physics['support']['object_id'])
        tcp=model.site('robot_tcp').id
        fk={'tcp_world_m':data.site_xpos[tcp].tolist(),'tcp_world_rotation':data.site_xmat[tcp].reshape(3,3).tolist(),
            'robot_base_transform':robot['base_pose'],
            'meaning':'FK from supplied model at initialized state; not validated against real robot alignment.'}
        projection=raster_projection_check(cp1['cameras'],work)
        preview=render_initial(model,data,cp1['cameras'],cp1,cp1_path.parent,work/'preview')
        for name,value in [('control_mapping.json',mapping),('initial_state.json',initial),('cameras.json',cameras),
                           ('collision_audit.json',audit),('control_schedule.json',schedule)]:write_json(work/name,value)
        warnings={mujoco.mjtWarning(i).name:int(w.number) for i,w in enumerate(data.warning) if w.number}
        require(not warnings,'MuJoCo initialization warnings')
        report={'schema_version':'ar2s.astra63.sim_scene_validation.v1','module':'CP2-M3','success':True,
                'compiled':{'nq':model.nq,'nv':model.nv,'nu':model.nu,'nbody':model.nbody,'ngeom':model.ngeom,'ncam':model.ncam},
                'robot':robot_checks,'objects':physical_checks,'M2_numerical_options':numeric,
                'targets':target_check,'initialization':init_policy,'forward_kinematics':fk,
                'camera_raster_checks':projection,'preview':preview,
                'initial_contact_count':len(audit['initial_contacts']),'initial_min_contact_distance_m':audit['initial_min_distance_m'],
                'simulation_steps':0,'dynamic_replay_executed':False,'M4_preflight_passed':False,
                'inherited_CP1_acceptance':replay['inherited_CP1_acceptance'],
                'remaining':['Validate base/FK/real-image alignment and recorded gripper hardware identity in M4.',
                             'Check all initial contacts, rest drift and robot control in M4; assembly does not establish stability.',
                             'Robot authored friction/soft-contact priority retained; mixed pairs differ from object-only M2 fixtures.',
                             'Object masses/friction and CP1 geometry remain assumptions; uniform preview colors are not photometric reproduction.']}
        write_json(work/'validation_report.json',report)
        files=[p for p in sorted(work.rglob('*')) if p.is_file()]
        manifest={'schema_version':SCHEMA,'module':'CP2-M3','status':'assembled_pending_M4_preflight',
                  'episode_uuid':physics['episode_uuid'],'target':physics['target'],'units':'metres','world_frame':physics['world_frame'],
                  'sources':{'physics_assets':reference(physics_path,output),'replay_inputs':reference(replay_path,output),
                             'cp1_package':reference(cp1_path,output)},
                  'scene':'scene.xml','initial_state':'initial_state.json','control_mapping':'control_mapping.json',
                  'control_schedule':'control_schedule.json','cameras':'cameras.json','collision_audit':'collision_audit.json',
                  'validation_report':'validation_report.json','preview':'preview/index.html',
                  'assets':[reference(p,work) for p in files],
                  'readiness':{'M3_assembly_passed':True,'M4_preflight_passed':False,'dynamic_replay_ready':False,'CP2_completed':False},
                  'inherited_CP1_acceptance':replay['inherited_CP1_acceptance'],
                  'runtime':'Use reset_scene or mj_resetDataKeyframe(cp2_initial); use apply_recorded_targets at physical sim time. Do not feed this to the legacy loader.',
                  'appearance':'CP1 low-poly geometry with uniform colors; original high-density color/transparent assets remain upstream unchanged.',
                  'object_state_policy':'Initial free-body poses only. No object tracking sequence, no kinematic task replay.'}
        write_json(work/'sim_scene.json',manifest)
        run={'module':'CP2-M3','success':True,'model_calls':0,'simulation_steps':0,
             'software':{'python':platform.python_version(),'mujoco':mujoco.__version__,'numpy':np.__version__},
             'render_backend':os.environ.get('MUJOCO_GL','default'),
             'source_code_sha256':{name:sha256(Path(__file__).with_name(name)) for name in
                                   ('sim_scene.py','sim_robot.py','sim_camera.py','sim_runtime.py')}}
        write_json(work/'run.json',run);checksum_directory(work)
        load_sim_scene(work/'sim_scene.json',verify_sources=False)
        work.rename(output)
    return report


def load_sim_scene(path,*,verify_sources=True):
    path=path.resolve();root=path.parent;value=load_json(path)
    require(value['schema_version']==SCHEMA and value['units']=='metres','Unsupported SimScene')
    names=[x['path'] for x in value['assets']]
    require(len(names)==len(set(names)),'Duplicate scene inventory')
    for item in value['assets']:
        file=local_file(root,item['path'])
        require(file.stat().st_size==item['bytes'] and sha256(file)==item['sha256'],'Scene asset missing/changed: '+item['path'])
    keys=('scene','initial_state','control_mapping','control_schedule','cameras','collision_audit','validation_report','preview')
    require({value[k] for k in keys}<=set(names),'Missing required scene declaration')
    # Every external-file reference in delivered XML must be bundled and hashed.
    xml=ET.parse(local_file(root,value['scene'])).getroot()
    require(not xml.findall('.//include'),'Unresolved scene include')
    for node in xml.findall('.//*[@file]'):
        local_file(root,node.get('file'));require(node.get('file') in names,'Untracked XML dependency')
    payload={k:load_json(local_file(root,value[k])) for k in keys if k not in ('scene','preview')}
    require(payload['control_schedule']['origin_estimated_capture_ms']==value['target']['t_init_estimated_capture_ms'],'Scene timing origin changed')
    require(payload['validation_report']['success'] and value['readiness']['M3_assembly_passed'],'Scene assembly blocked')
    if verify_sources:
        physics_path=check_reference(value['sources']['physics_assets'],root);physics,_=load_physics_assets(physics_path)
        replay_path=check_reference(value['sources']['replay_inputs'],root);replay,original=load_replay_inputs(replay_path)
        require(check_reference(physics['sources']['replay_inputs'],physics_path.parent)==replay_path,'Scene M1/M2 identity mismatch')
        require(payload['control_schedule']==original['control_schedule.json'],'Scene changed M1 control schedule')
        cp1=check_reference(value['sources']['cp1_package'],root)
        require(cp1==check_reference(physics['sources']['cp1_package'],physics_path.parent),'Scene changed CP1 source')
        require(value['episode_uuid']==physics['episode_uuid']==replay['episode_uuid'],'Episode mismatch')
    return value,payload


def restore_cache(path):
    """Rebuild under recorded inputs; fill only missing hash-identical assets."""
    path=path.resolve();root=path.parent;stored=load_json(path)
    require(stored['schema_version']==SCHEMA,'Unsupported SimScene')
    physics_path=check_reference(stored['sources']['physics_assets'],root)
    with tempfile.TemporaryDirectory(prefix='.cp2-m3-restore-',dir=root.parent) as tmp:
        regenerated=Path(tmp)/'bundle';build(physics_path,regenerated)
        copies=[]
        for item in stored['assets']:
            source=local_file(regenerated,item['path'])
            require(source.stat().st_size==item['bytes'] and sha256(source)==item['sha256'],
                    'Rebuilt scene asset differs; use recorded implementation/render environment: '+item['path'])
            relative=Path(item['path']);destination=(root/relative).resolve()
            require(not relative.is_absolute() and '..' not in relative.parts and destination.is_relative_to(root),
                    'Unsafe restoration destination')
            if destination.exists():
                require(destination.is_file() and sha256(destination)==item['sha256'],
                        'Existing asset changed; not overwriting: '+item['path'])
            else:copies.append((source,destination))
        for source,destination in copies:
            destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,destination)
    load_sim_scene(path)
    return len(copies)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--physics-assets',type=Path,default=Path('samples/droid_one_rpl/cp2_m2_physics_assets/physics_assets.json'))
    operation=parser.add_mutually_exclusive_group(required=True)
    operation.add_argument('--output',type=Path)
    operation.add_argument('--restore-cache',type=Path)
    args=parser.parse_args()
    if args.restore_cache:
        print(f'Restored {restore_cache(args.restore_cache)} missing M3 assets; no dynamics/model calls')
        return
    report=build(args.physics_assets,args.output)
    print(f"CP2-M3 assembled: {report['compiled']}; no dynamics; {args.output}")


if __name__=='__main__':main()
