"""Attach the supplied Panda/Robotiq, preserving its mechanics and actuators."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import shutil

import mujoco
import numpy as np
from scipy.optimize import least_squares

from ar2s.droid_sim.scene.robot_profile import FRANKA_PANDA
from .replay_inputs import check_reference
from .scene_spec import require

ARM_PREFIX = 'robot_'
GRIPPER_PREFIX = 'robot_gripper_'


def robot_joint(name):
    return (ARM_PREFIX if name in FRANKA_PANDA.arm_joint_names else GRIPPER_PREFIX)+name


def attach_robot(scene, manifest, source_root, work):
    profile = FRANKA_PANDA
    # JSON serialization changes tuple containers to lists.
    import json
    require(manifest['profile'] == json.loads(json.dumps(asdict(profile))), 'M1/profile differs from supported Panda model')
    copied = {}
    for item in manifest['assets']:
        source = check_reference(item,source_root)
        relative = Path(item['repo_relative_path']).relative_to('assets/robot')
        destination = work/'robot'/relative
        require(destination.resolve().is_relative_to((work/'robot').resolve()),'Escaping robot asset')
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,destination)
        copied[item['repo_relative_path']] = destination
    specs = []
    for role, relative, meshdir in [('arm',profile.arm_mjcf,profile.arm_mesh_dir),
                                   ('gripper',profile.gripper_mjcf,profile.gripper_mesh_dir)]:
        spec = mujoco.MjSpec.from_file(str(copied[relative]))
        for mesh in spec.meshes:
            repo_path = str(Path(meshdir)/Path(mesh.file).name)
            require(repo_path in copied,'Robot mesh missing from M1 audit')
            mesh.file = str(copied[repo_path])
        for i,geom in enumerate(spec.geoms):
            if not geom.name:geom.name=f'{role}_geom_{i:03d}'
        for key in list(spec.keys):spec.delete(key)
        specs.append(spec)
    arm, gripper = specs
    # Prefix the gripper's default classes too. An empty prefix produces two
    # identically named "main" classes after to_xml and fails fresh XML loading.
    arm.body(profile.arm_attach_body).add_frame().attach_body(gripper.body(profile.gripper_attach_body),'gripper_','')
    site = arm.body('gripper_'+profile.ee_site_body).add_site()
    site.name='tcp';site.pos=profile.ee_site_pos;site.size=[.002,.002,.002];site.group=4
    robot_only = arm.compile()
    frame=scene.worldbody.add_frame();frame.name='robot_base'
    transform=np.asarray(manifest['base_pose']['T_world_from_robot_base'])
    from scipy.spatial.transform import Rotation
    q=Rotation.from_matrix(transform[:3,:3]).as_quat()
    frame.pos=transform[:3,3];frame.quat=q[[3,0,1,2]]
    frame.attach_body(arm.body(profile.arm_root_body),ARM_PREFIX,'')
    return robot_only


def control_mapping(model):
    arm=[]
    for name in FRANKA_PANDA.arm_joint_names:
        jid=model.joint(robot_joint(name)).id
        candidates=np.flatnonzero((model.actuator_trntype==mujoco.mjtTrn.mjTRN_JOINT)&(model.actuator_trnid[:,0]==jid))
        require(len(candidates)==1,'Arm joint needs exactly one named joint actuator')
        aid=int(candidates[0])
        arm.append({'source_joint':name,'joint_name':model.joint(jid).name,'joint_id':jid,
                    'qpos_address':int(model.jnt_qposadr[jid]),'qvel_address':int(model.jnt_dofadr[jid]),
                    'actuator_name':model.actuator(aid).name,'actuator_id':aid})
    aid=model.actuator(GRIPPER_PREFIX+'fingers_actuator').id
    require(model.actuator_trntype[aid]==mujoco.mjtTrn.mjTRN_TENDON,'Unexpected gripper transmission')
    require(model.tendon(int(model.actuator_trnid[aid,0])).name==GRIPPER_PREFIX+'split','Unexpected gripper tendon')
    ids=[a['actuator_id'] for a in arm]+[aid]
    require(len(set(ids))==model.nu==8,'Unexpected/duplicate actuator scope')
    return {'schema_version':'ar2s.astra63.sim_control_mapping.v1','arm':arm,
            'gripper':{'actuator_name':model.actuator(aid).name,'actuator_id':aid,
                       'tendon_name':GRIPPER_PREFIX+'split','units':'M1 converted 0..255 target, capped upstream'},
            'ordered_actuator_ids':ids,
            'conversion_policy':'M1 values already converted. No further joint offset, scaling, smoothing or resampling.',
            'actuator_parameters':[{'name':model.actuator(i).name,'id':i,'ctrlrange':model.actuator_ctrlrange[i].tolist(),
                                    'forcerange':model.actuator_forcerange[i].tolist(),
                                    'gainprm':model.actuator_gainprm[i].tolist(),'biasprm':model.actuator_biasprm[i].tolist()}
                                   for i in ids]}


def validate_targets(model, mapping, schedule):
    entries=[schedule['initial_state'],*schedule['commands']]
    values=np.array([[*e['arm_joint_target_sim_rad'],e['gripper_ctrl']] for e in entries])
    require(values.shape==(len(entries),8) and np.isfinite(values).all(),'Invalid converted targets')
    for col,aid in enumerate(mapping['ordered_actuator_ids']):
        if model.actuator_ctrllimited[aid]:
            lo,hi=model.actuator_ctrlrange[aid]
            require(np.all((values[:,col]>=lo)&(values[:,col]<=hi)), 'Recorded command outside supplied actuator limits; no silent clipping')
    return {'validated_entries':len(entries),'all_within_actuator_limits':True,'clipping_applied':False}


def initialize(model, mapping, schedule):
    data=mujoco.MjData(model)
    initial=schedule['initial_state']
    for entry,value in zip(mapping['arm'],initial['arm_qpos_sim_rad']):data.qpos[entry['qpos_address']]=value
    for name,value in initial['gripper_qpos_by_joint'].items():
        data.qpos[model.joint(robot_joint(name)).qposadr[0]]=value
    passive=[]
    for side in ('right','left'):
        for kind in ('coupler','spring_link','follower'):
            joint=model.joint(GRIPPER_PREFIX+f'{side}_{kind}_joint')
            passive.append((joint.name,int(joint.qposadr[0]),joint.id))
    addresses=[x[1] for x in passive]
    def residual(values):
        data.qpos[addresses]=values
        mujoco.mj_forward(model,data)
        return data.efc_pos[data.efc_type==mujoco.mjtConstraint.mjCNSTR_EQUALITY].copy()
    before=residual(data.qpos[addresses])
    solved=False
    if np.max(np.abs(before),initial=0)>1e-8:
        bounds=np.array([model.jnt_range[x[2]] for x in passive]).T
        # Driver states stay fixed; solve only passive closed-linkage positions.
        result=least_squares(residual,data.qpos[addresses],bounds=bounds,gtol=1e-13,ftol=1e-13,xtol=1e-13,max_nfev=300)
        require(result.success,'Passive gripper linkage initialization failed')
        residual(result.x);solved=True
    after=residual(data.qpos[addresses])
    require(np.max(np.abs(after),initial=0)<1e-7,'Gripper equality does not close at selected initial state')
    data.qvel[:]=0;data.act[:]=0
    data.ctrl[mapping['ordered_actuator_ids']]=[*initial['arm_joint_target_sim_rad'],initial['gripper_ctrl']]
    mujoco.mj_forward(model,data)
    return data,{'source_h5_row':initial['source_h5_row'],'observation_offset_ms':initial['source_midpoint_offset_ms'],
                 'qvel_policy':'All robot/object velocities set to zero; initialization assumption, not a velocity measurement.',
                 'passive_gripper_policy':'Reference configuration if closed; otherwise bounded equality solve with measured driver seeds fixed; no dynamics/settling.',
                 'passive_solve_used':solved,'equality_max_abs_before':float(np.max(np.abs(before),initial=0)),
                 'equality_max_abs_after':float(np.max(np.abs(after),initial=0)),
                 'passive_qpos':{name:float(data.qpos[addr]) for name,addr,_ in passive}}


def verify_robot_preserved(reference, assembled):
    """Check actual imported mechanics/servo/contact defaults after XML reload."""
    checked={}
    for kind, attrs in [
        ('body',['body_mass','body_inertia','body_ipos','body_iquat']),
        ('joint',['jnt_type','jnt_axis','jnt_range','jnt_stiffness','jnt_solref','jnt_solimp']),
        ('actuator',['actuator_trntype','actuator_ctrlrange','actuator_forcerange','actuator_gainprm','actuator_biasprm']),
        ('geom',['geom_type','geom_size','geom_friction','geom_solref','geom_solimp','geom_condim','geom_priority','geom_contype','geom_conaffinity'])]:
        count=0
        n=getattr(reference,{'body':'nbody','joint':'njnt','actuator':'nu','geom':'ngeom'}[kind])
        for i in range(1 if kind=='body' else 0,n):
            name=getattr(reference,kind)(i).name
            j=getattr(assembled,kind)(ARM_PREFIX+name).id
            for attr in attrs:
                require(np.allclose(getattr(reference,attr)[i],getattr(assembled,attr)[j],atol=2e-6,rtol=2e-6),
                        'Imported robot changed: '+name+'/'+attr)
            if kind=='body':
                parent=int(reference.body_parentid[i]);new_parent=int(assembled.body_parentid[j])
                expected_parent=ARM_PREFIX+reference.body(parent).name if parent else 'world'
                require(assembled.body(new_parent).name==expected_parent,'Robot hierarchy changed: '+name)
                # The root pose is deliberately supplied by M1; internal mounts are immutable.
                if parent:
                    for attr in ('body_pos','body_quat'):
                        require(np.allclose(getattr(reference,attr)[i],getattr(assembled,attr)[j],atol=2e-6,rtol=2e-6),
                                'Robot mounting transform changed: '+name)
            if kind=='joint':
                a=int(reference.jnt_dofadr[i]);b=int(assembled.jnt_dofadr[j])
                for attr in ('dof_armature','dof_damping','dof_frictionloss'):
                    require(np.isclose(getattr(reference,attr)[a],getattr(assembled,attr)[b],atol=1e-8,rtol=1e-5),
                            'Robot passive mechanics changed: '+name)
            count+=1
        checked[kind]=count
    require(assembled.neq==reference.neq and assembled.nexclude==reference.nexclude,'Robot constraints/exclusions lost')
    return {'checked_elements':checked,'source_mechanics_actuation_contact_preserved':True,
            'equality_constraints':assembled.neq,'authored_robot_self_exclusions':assembled.nexclude}
