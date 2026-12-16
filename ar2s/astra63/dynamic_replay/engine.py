"""One fixed-clock physical replay. Only ctrl is written after the original reset."""
from __future__ import annotations

from itertools import combinations_with_replacement
import time

import mujoco
import numpy as np

from ..preflight_dynamics import equality_error
from ..replay_timing import command_targets_at
from ..scene_spec import require
from ..sim_runtime import reset_scene


def validate_config(config, dt, schedule):
    require(config.get('schema_version')=='ar2s.astra63.dynamic_replay_config.v1','Unsupported replay config')
    for key in ('contact_detail_stride_steps','progress_interval_steps'):
        require(type(config[key]) is int and config[key]>0,'Invalid stride: '+key)
    require(np.isfinite(config['absolute_qvel_guard']) and config['absolute_qvel_guard']>0,'Invalid qvel guard')
    for key in ('penetration_m','equality_connect_m','equality_joint_rad','arm_target_error_rad','object_lift_m'):
        value=config['diagnostic_limits'][key]
        require(np.isfinite(value) and value>0,'Invalid diagnostic budget: '+key)
    start,end=schedule['replay_interval_s']
    require(start==0 and np.isfinite(end) and end>0 and dt>0 and np.isfinite(dt),'Invalid replay time interval')
    steps=round(end/dt)
    require(abs(steps*dt-end)<1e-10,'Replay interval must fit physics steps')
    return steps


def catalogue(model,objects,support_name):
    names=[o['object_id'] for o in objects]
    roles=['arm','gripper_left','gripper_right','gripper_other',*names,support_name]
    require(len(roles)==len(set(roles)),'Duplicate replay role')
    pairs=list(combinations_with_replacement(range(len(roles)),2))
    lookup=np.zeros((len(roles),len(roles)),int)
    for i,(a,b) in enumerate(pairs):lookup[a,b]=lookup[b,a]=i
    geoms=[];role_ids=[]
    for gid in range(model.ngeom):
        body=model.body(int(model.geom_bodyid[gid])).name
        if body.startswith('robot_gripper_left'):role='gripper_left'
        elif body.startswith('robot_gripper_right'):role='gripper_right'
        elif body.startswith('robot_gripper_'):role='gripper_other'
        elif body.startswith('robot_'):role='arm'
        elif body in [*names,support_name]:role=body
        else:
            require(not (model.geom_contype[gid] or model.geom_conaffinity[gid]),'Unknown colliding body: '+body)
            role='arm'  # Non-colliding unnamed visuals never contribute contacts.
        role_ids.append(roles.index(role))
        geoms.append({'id':gid,'name':model.geom(gid).name,'body':body,'role':role,
                      'collision_enabled':bool(model.geom_contype[gid] or model.geom_conaffinity[gid])})
    public={'roles':roles,'pairs':[{'index':i,'roles':[roles[a],roles[b]]} for i,(a,b) in enumerate(pairs)],
            'geoms':geoms,'objects':names,'qpos_order':'Original M3 compiled model; no reordered or reduced physics state',
            'joints':[{'name':model.joint(i).name,'qpos_address':int(model.jnt_qposadr[i]),'qvel_address':int(model.jnt_dofadr[i]),'type':int(model.jnt_type[i])} for i in range(model.njnt)],
            'actuators':[model.actuator(i).name for i in range(model.nu)],
            'contact_convention':'Pair counts include detected contacts; active means efc_address>=0. Active constraint is not proof of positive force, grasp or task success. Detailed wrench is mj_contactForce [normal,tangent1,tangent2,torque_normal,torque_tangent1,torque_tangent2] in its recorded contact frame; first three in N, last three in Nm. Contact frame rows are world axes. No aggregate wrench is inferred across frames.'}
    return public,np.asarray(role_ids),lookup


def causal_targets(schedule, dt, steps):
    ticks=np.arange(steps+1,dtype=float)*dt
    # The validated integer horizon can differ from its decimal representation by an ulp.
    ticks[-1]=schedule['replay_interval_s'][1]
    values,rows=command_targets_at(schedule,ticks)
    times=np.asarray([e['time_s'] for e in schedule['commands']])
    require(np.isfinite(values).all() and np.all(np.diff(times)>0),'Invalid command ordering/values')
    dispatch=[]
    for i,event in enumerate(schedule['commands']):
        tick=int(np.searchsorted(ticks,event['time_s'],side='left'))
        require(tick<=steps and rows[tick]==event['source_h5_row'],'Command lost on physics grid')
        if tick>0:require(rows[tick-1]==(-1 if i==0 else schedule['commands'][i-1]['source_h5_row']),'Future command applied early')
        dispatch.append({'source_h5_row':event['source_h5_row'],'event_time_s':event['time_s'],'dispatch_tick':tick,'tick_time_s':float(ticks[tick]),'lag_s':float(ticks[tick]-event['time_s'])})
    return ticks,values,rows,dispatch


def state_failure(model,data,expected_time,guard):
    warnings={mujoco.mjtWarning(i).name:int(w.number) for i,w in enumerate(data.warning) if w.number}
    if warnings:return {'kind':'engine_warning','warnings':warnings}
    for key in ('qpos','qvel','act','qacc','ctrl','actuator_force','qacc_warmstart'):
        if not np.isfinite(getattr(data,key)).all():return {'kind':'nonfinite','field':key}
    if not np.isfinite(data.time) or abs(float(data.time)-expected_time)>1e-8:
        return {'kind':'time_discontinuity','expected_time_s':expected_time,'engine_time_s':float(data.time) if np.isfinite(data.time) else None}
    if np.max(np.abs(data.qvel),initial=0)>guard:return {'kind':'qvel_guard','max_abs_qvel':float(np.max(np.abs(data.qvel))),'guard':guard}
    return None


class Recorder:
    def __init__(self,model,objects,public,role_ids,lookup,capacity):
        self.model=model;self.role_ids=role_ids;self.lookup=lookup;self.count=0;self.details=[];self.detail_ticks=[];self.detail_offsets=[0]
        self.objects=[model.body(o['object_id']).id for o in objects]
        self.free_addresses=[int(model.joint(o['object_id']+'_free').dofadr[0]) for o in objects]
        self.tcp=model.site('robot_tcp').id;self.npairs=len(public['pairs'])
        fields={'time_s':(), 'engine_time_s':(),'source_h5_row':(), 'qpos':(model.nq,), 'qvel':(model.nv,),
                'act':(model.na,),'ctrl':(model.nu,),'actuator_force':(model.nu,), 'tcp_pose_world_xyz_wxyz':(7,),
                'object_pose_world_xyz_wxyz':(len(objects),7),'object_free_qvel':(len(objects),6),
                'contact_count':(),'pair_detected_count':(self.npairs,),'pair_active_count':(self.npairs,),
                'pair_min_distance_m':(self.npairs,),'equality_connect_m_joint_rad':(2,)}
        integers={'source_h5_row','contact_count','pair_detected_count','pair_active_count'}
        self.arrays={k:np.empty((capacity,*shape),dtype=np.int32 if k in integers else np.float64) for k,shape in fields.items()}

    def capture(self,data,tick_time,source_row,details):
        i=self.count;a=self.arrays;m=self.model;n=data.ncon
        require(np.isfinite(data.contact.dist[:n]).all(),'Nonfinite contact distance')
        a['time_s'][i]=tick_time;a['engine_time_s'][i]=data.time;a['source_h5_row'][i]=source_row
        for key in ('qpos','qvel','act','ctrl','actuator_force'):a[key][i]=getattr(data,key)
        q=np.empty(4);mujoco.mju_mat2Quat(q,data.site_xmat[self.tcp])
        a['tcp_pose_world_xyz_wxyz'][i]=np.r_[data.site_xpos[self.tcp],q]
        for j,(bid,addr) in enumerate(zip(self.objects,self.free_addresses)):
            a['object_pose_world_xyz_wxyz'][i,j]=np.r_[data.xpos[bid],data.xquat[bid]]
            a['object_free_qvel'][i,j]=data.qvel[addr:addr+6]
        gids=data.contact.geom[:n];pair=self.lookup[self.role_ids[gids[:,0]],self.role_ids[gids[:,1]]]
        a['contact_count'][i]=n
        a['pair_detected_count'][i]=np.bincount(pair,minlength=self.npairs)
        a['pair_active_count'][i]=np.bincount(pair[data.contact.efc_address[:n]>=0],minlength=self.npairs)
        a['pair_min_distance_m'][i]=0;np.minimum.at(a['pair_min_distance_m'][i],pair,data.contact.dist[:n])
        eq=equality_error(m,data);a['equality_connect_m_joint_rad'][i]=[eq['connect_m'],eq['joint_rad']]
        if details:
            force=np.zeros((n,6))
            for k in range(n):mujoco.mj_contactForce(m,data,k,force[k])
            require(np.isfinite(force).all(),'Nonfinite contact wrench')
            self.details.append({'geom_ids':gids.copy(),'pair_index':pair.copy(),'distance_m':data.contact.dist[:n].copy(),
                                 'position_world_m':data.contact.pos[:n].copy(),'frame_world_rows':data.contact.frame[:n].copy(),
                                 'dimension':data.contact.dim[:n].copy(),'constraint_address':data.contact.efc_address[:n].copy(),'wrench_contact_frame':force})
            self.detail_ticks.append(i);self.detail_offsets.append(self.detail_offsets[-1]+n)
        self.count+=1

    def save(self,output):
        states={k:v[:self.count] for k,v in self.arrays.items()};np.savez_compressed(output/'states.npz',**states)
        fields={'geom_ids':(2,),'pair_index':(),'distance_m':(),'position_world_m':(3,),'frame_world_rows':(9,),
                'dimension':(),'constraint_address':(),'wrench_contact_frame':(6,)}
        raw={k:np.concatenate([x[k] for x in self.details]) if self.details else np.empty((0,*shape)) for k,shape in fields.items()}
        np.savez_compressed(output/'contacts.npz',sample_state_index=np.array(self.detail_ticks,dtype=np.int64),offsets=np.array(self.detail_offsets,dtype=np.int64),**raw)
        return states,raw


def run_once(model,payload,objects,support_name,output,config,progress=None):
    """Never edits model physics or writes qpos after reset; exceptions retain partial logs."""
    schedule=payload['control_schedule'];dt=float(model.opt.timestep);steps=validate_config(config,dt,schedule)
    ticks,targets,rows,dispatch=causal_targets(schedule,dt,steps)
    ids=payload['control_mapping']['ordered_actuator_ids']
    require(len(ids)==model.nu==8 and len(set(ids))==8,'Unexpected control mapping')
    for col,aid in enumerate(ids):
        if model.actuator_ctrllimited[aid]:
            lo,hi=model.actuator_ctrlrange[aid]
            require(np.all((targets[:,col]>=lo)&(targets[:,col]<=hi)),'Target outside control bounds; no clipping')
    public,role_ids,lookup=catalogue(model,objects,support_name)
    recorder=Recorder(model,objects,public,role_ids,lookup,len(ticks))
    data=reset_scene(model,payload['initial_state']);failure=None;steps_completed=0;tick=0
    start=time.monotonic()
    try:
        for tick,t in enumerate(ticks):
            failure=state_failure(model,data,float(t),config['absolute_qvel_guard'])
            if failure:break
            data.ctrl[ids]=targets[tick]
            # Consistent current-time poses, constraints and force solution at the new held target.
            mujoco.mj_forward(model,data)
            failure=state_failure(model,data,float(t),config['absolute_qvel_guard'])
            if failure:break
            recorder.capture(data,float(t),int(rows[tick]),tick%config['contact_detail_stride_steps']==0 or tick==steps)
            if progress and (tick%config['progress_interval_steps']==0 or tick==steps):
                progress(f'M5 {t:.3f}/{ticks[-1]:.3f}s; contacts={data.ncon}; wall={time.monotonic()-start:.1f}s')
            if tick<steps:
                mujoco.mj_step(model,data);steps_completed+=1
    except (Exception, KeyboardInterrupt) as exc:
        failure={'kind':'runtime_error','type':type(exc).__name__,'message':str(exc)}
    if failure:failure.update(attempted_tick=tick,attempted_time_s=float(ticks[tick]),last_valid_recorded_time_s=float(ticks[recorder.count-1]) if recorder.count else None)
    states,contacts=recorder.save(output)
    flag=mujoco.mjtState.mjSTATE_INTEGRATION
    terminal=np.empty(mujoco.mj_stateSize(model,flag));mujoco.mj_getState(model,data,terminal,flag)
    np.savez_compressed(output/'terminal_state.npz',integration_state=terminal,state_spec=np.array(int(flag)),qpos=data.qpos,qvel=data.qvel,ctrl=data.ctrl,time_s=np.array(data.time))
    result={'baseline_complete':failure is None and recorder.count==len(ticks) and steps_completed==steps,
            'requested_interval_s':schedule['replay_interval_s'],'requested_steps':steps,'steps_executed':steps_completed,
            'valid_state_samples':recorder.count,'last_valid_time_s':float(states['time_s'][-1]) if recorder.count else None,
            'dt_s':dt,'failure':failure,'warnings':{mujoco.mjtWarning(i).name:int(w.number) for i,w in enumerate(data.warning) if w.number},
            'terminal_state_trusted':failure is None,'state_logging':'Every physics tick, after held ctrl and mj_forward, before integration. No prescribed object motion.',
            'contact_detail_stride_steps':config['contact_detail_stride_steps'],'contact_detail_samples':len(recorder.detail_ticks),
            'contact_detail_rows':recorder.detail_offsets[-1],
            'body_velocity_convention':'object_free_qvel: free joint world linear velocity followed by local angular velocity; original qvel slices. Poses are body origins, not COM.',
            'randomization':'none; supplied model, solver, initial state and schedule are unchanged',
            'integration_policy':'One mj_step per integer physics tick; original integrator/solver/options. Extra mj_forward before each step supplies consistent current-state contact/force diagnostics.'}
    for event in dispatch:event['dispatched']=event['dispatch_tick']<recorder.count
    return result,states,contacts,public,dispatch
