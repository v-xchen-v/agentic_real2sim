"""M4 coordinate, initial-contact, inherited-geometry and clock checks."""
from __future__ import annotations

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from .preflight_dynamics import equality_error
from .replay_timing import command_targets_at
from .sim_runtime import reset_scene, apply_recorded_targets
from .sim_robot import control_mapping
from .sim_scene import collision_audit, check_options
from .scene_spec import require

REQUIRED_CHECKS = ('initial', 'physics_inheritance', 'fk', 'timing', 'standstill', 'controls', 'mixed_contacts', 'projection_evidence')


def execution_gate(reports):
    return all(reports.get(key, {}).get('passed') is True for key in REQUIRED_CHECKS)


def validate_config(config, dt):
    require(config.get('schema_version') == 'ar2s.astra63.preflight_config.v1', 'Unsupported preflight config')
    for key in ('standstill_s','joint_baseline_s','joint_step_s','joint_return_s','gripper_phase_s','contact_probe_s'):
        value=config[key]
        require(np.isfinite(value) and value > 0 and abs(round(value/dt)*dt-value)<1e-10, 'Invalid duration: '+key)
    for key in ('joint_step_rad','contact_approach_m_s','contact_start_gap_m'):
        require(np.isfinite(config[key]) and config[key]>0,'Invalid probe: '+key)
    require(type(config['trace_stride_steps']) is int and config['trace_stride_steps']>0,'Invalid trace stride')
    require(np.isfinite(config['gripper_closed_norm']) and 0<config['gripper_closed_norm']<=.975,'Invalid grip target')
    require(config['overlay_frames'] and all(type(i) is int and i>=0 for i in config['overlay_frames']),'Invalid frame selection')
    for key,value in config['limits'].items():require(np.isfinite(value) and value>0,'Invalid limit: '+key)


def initial_check(model,payload,physics,config):
    data=reset_scene(model,payload['initial_state']);limits=config['limits']
    audit=collision_audit(model,data,physics['objects'],physics['support']['object_id'])
    joint_violations=[]
    for j in range(model.njnt):
        if model.jnt_limited[j]:
            value=float(data.qpos[model.jnt_qposadr[j]]);lo,hi=model.jnt_range[j]
            if not lo-1e-7<=value<=hi+1e-7:joint_violations.append(model.joint(j).name)
    unexpected=[c for c in audit['initial_contacts'] if any(r in ('arm','gripper','unknown') for r in c['roles'])]
    eq=equality_error(model,data);warnings={str(i):int(w.number) for i,w in enumerate(data.warning) if w.number}
    support_contacts={o['object_id']:sum(o['object_id'] in c['roles'] and 'support' in c['roles'] for c in audit['initial_contacts']) for o in physics['objects']}
    minimum=audit['initial_min_distance_m'] or 0.
    return {'passed':bool(not joint_violations and not unexpected and not warnings and all(support_contacts.values())
             and minimum>=-limits['initial_penetration_m'] and eq['connect_m']<=limits['equality_connect_m']
             and eq['joint_rad']<=limits['equality_joint_rad'] and control_mapping(model)==payload['control_mapping']),
            'joint_limit_violations':joint_violations,'unexpected_initial_robot_contacts':unexpected,
            'support_contact_counts':support_contacts,'min_contact_distance_m':minimum,'equality_errors':eq,'warnings':warnings,
            'contact_count':data.ncon,'qvel_policy':'Original M3 all-zero velocity assumption retained.'}


def inherited_physics(source,model,physics):
    """Re-use M2 probes only with exact collision mesh and numerical inheritance."""
    options=check_options(source,model);checked=0
    for obj in [*physics['objects'],physics['support']]:
        sid=source.body(obj['object_id']).id;tid=model.body(obj['object_id']).id
        for attr in ('body_mass','body_inertia','body_ipos','body_iquat','body_pos','body_quat'):
            require(np.allclose(getattr(source,attr)[sid],getattr(model,attr)[tid],rtol=0,atol=2e-6),'M2 body changed: '+attr)
        gids=np.flatnonzero(source.geom_bodyid==sid)
        for gid in gids:
            target=model.geom(source.geom(int(gid)).name).id
            for attr in ('geom_type','geom_size','geom_pos','geom_quat','geom_contype','geom_conaffinity','geom_condim','geom_priority','geom_friction','geom_solref','geom_solimp','geom_solmix'):
                require(np.allclose(getattr(source,attr)[gid],getattr(model,attr)[target],rtol=0,atol=2e-6),'M2 collision changed: '+attr)
            if source.geom_type[gid]==mujoco.mjtGeom.mjGEOM_MESH:
                a=int(source.geom_dataid[gid]);b=int(model.geom_dataid[target])
                for field in ('vert','face'):
                    start_a=getattr(source,'mesh_'+field+'adr')[a];start_b=getattr(model,'mesh_'+field+'adr')[b]
                    n=getattr(source,'mesh_'+field+'num')[a]
                    require(n==getattr(model,'mesh_'+field+'num')[b] and np.array_equal(getattr(source,'mesh_'+field)[start_a:start_a+n],getattr(model,'mesh_'+field)[start_b:start_b+n]),'M2 mesh changed')
            checked+=1
    return {'passed':True,'collision_geoms_checked':checked,'global_options':options,
            'cavity_probe':'Inherited M2 finite bowl-cavity and drop tests under preserved geometry/parameters; not rerun here. New robot mixed pairs tested separately.'}


def pose_errors(recorded,position,rotation,expected_yaw):
    expected=Rotation.from_euler('xyz',recorded[3:]).as_matrix()@Rotation.from_euler('z',expected_yaw).as_matrix()
    return float(np.linalg.norm(position-recorded[:3])),float(Rotation.from_matrix(expected.T@rotation).magnitude())


def fk_check(model,payload,joints,cartesian,velocities,semantics,config):
    require(joints.shape==(len(cartesian),7) and cartesian.shape[1:]==(6,) and np.isfinite(cartesian).all() and np.isfinite(joints).all(),'Invalid FK source arrays')
    data=reset_scene(model,payload['initial_state']);addresses=[a['qpos_address'] for a in payload['control_mapping']['arm']]
    offsets=np.asarray(payload['control_schedule']['conversion']['arm_zero_offsets_subtracted_once'])
    yaw=semantics['frame_interpretation']['expected_local_z_rotation_rad'];items=[]
    for row,(joint,pose) in enumerate(zip(joints,cartesian)):
        data.qpos[addresses]=joint-offsets;mujoco.mj_forward(model,data)
        body=data.body('robot_attachment');p,r=pose_errors(pose,body.xpos,body.xmat.reshape(3,3),yaw)
        tcp_local=body.xmat.reshape(3,3).T@(data.site('robot_tcp').xpos-body.xpos)
        items.append({'h5_row':row,'position_error_m':p,'rotation_error_rad':r,'tcp_offset_error_m':float(np.linalg.norm(tcp_local-semantics['frame_interpretation']['tcp_offset_from_attachment_m']))})
    p=max(i['position_error_m'] for i in items);r=max(i['rotation_error_rad'] for i in items);tcp=max(i['tcp_offset_error_m'] for i in items)
    return {'passed':bool(p<=config['limits']['fk_position_m'] and r<=config['limits']['fk_rotation_rad'] and tcp<=config['limits']['fk_position_m']),
            'rows':items,'max_position_error_m':p,'max_rotation_error_rad':r,'max_tcp_offset_error_m':tcp,
            'fixed_attachment_yaw_rad':yaw,'source':'observation/robot_state/cartesian_position; Euler xyz radians',
            'initial_observed_joint_velocities_rad_s':velocities[0].tolist(),
            'meaning':'Software/frame consistency only: recorded Cartesian observation is itself FK from measured joints. No independent real calibration or base-pose validation.'}


def timing_check(model,payload):
    schedule=payload['control_schedule'];dt=float(model.opt.timestep);end=schedule['replay_interval_s'][1]
    require(abs(round(end/dt)*dt-end)<1e-10,'Replay end must lie on declared physics grid')
    ticks=np.arange(round(end/dt)+1)*dt;targets,rows=command_targets_at(schedule,ticks)
    data=reset_scene(model,payload['initial_state']);qpos=data.qpos.copy();qvel=data.qvel.copy();checks=[]
    for event_index,event in enumerate(schedule['commands']):
        index=int(np.searchsorted(ticks,event['time_s'],side='left'));lag=float(ticks[index]-event['time_s'])
        require(index<len(ticks) and 0<=lag<=dt+1e-12,'Invalid command dispatch tick')
        require(rows[index]==event['source_h5_row'],'Event skipped or dispatched out of order on physics grid')
        if index>0:
            previous=-1 if event_index==0 else schedule['commands'][event_index-1]['source_h5_row']
            require(rows[index-1]==previous,'Future command applied before its timestamp')
        for tick in (max(index-1,0),index):
            row=apply_recorded_targets(model,data,payload['control_mapping'],schedule,float(ticks[tick]))
            require(row==rows[tick] and np.array_equal(data.ctrl[payload['control_mapping']['ordered_actuator_ids']],targets[tick]),'Runtime target adapter mismatch')
        checks.append({'source_h5_row':event['source_h5_row'],'event_time_s':event['time_s'],'dispatch_tick':index,'tick_time_s':float(ticks[index]),'lag_s':lag})
    require(np.array_equal(qpos,data.qpos) and np.array_equal(qvel,data.qvel) and data.time==0,'Clock audit must not move state')
    skipped=set(schedule['skipped_source_rows']);valid={e['source_h5_row'] for e in schedule['commands']}
    require(not skipped&valid and len(valid)+len(skipped)==schedule['recorded_rows'],'Invalid skipped/valid row coverage')
    return {'passed':True,'dt_s':dt,'interval_s':schedule['replay_interval_s'],'grid_ticks':len(ticks),
            'max_dispatch_lag_s':max(c['lag_s'] for c in checks),'commands':checks,'skipped_rows_preserved':sorted(skipped),
            'policy':'Use integer tick*dt for control queries; data.time accumulation can be slightly below an exact event. No future interpolation, no repeated joint7 conversion. This checks assignment, not task dynamics.'}
