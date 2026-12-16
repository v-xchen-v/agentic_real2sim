"""Evidence-based simulated task review; real video events remain unannotated."""
import numpy as np
from scipy.spatial.transform import Rotation

from ..dynamic_replay.diagnostics import intervals
from ..scene_spec import require


def matrices(poses):return Rotation.from_quat(poses[:,[4,5,6,3]]).as_matrix()


def mesh_clearance(poses,vertices,support):
    """Signed distance to the finite support's top plane, plus XY footprint overlap."""
    transform=np.asarray(support['T_world_from_object']);r=transform[:3,:3];origin=transform[:3,3]
    center=np.asarray(support['local_center_m']);extent=np.asarray(support['extent_xyz_m'])
    top=center[2]+extent[2]/2;lo=center[:2]-extent[:2]/2;hi=center[:2]+extent[:2]/2
    clearance=np.empty(len(poses));overlap=np.empty(len(poses),bool);rot=matrices(poses)
    for start in range(0,len(poses),256):
        stop=min(start+256,len(poses));world=np.einsum('nij,vj->nvi',rot[start:stop],vertices)+poses[start:stop,None,:3]
        local=(world-origin)@r
        clearance[start:stop]=local[:,:,2].min(axis=1)-top
        overlap[start:stop]=np.all((local[:,:,:2].max(axis=1)>=lo)&(local[:,:,:2].min(axis=1)<=hi),axis=1)
    return clearance,overlap


def outside_container(target_pose,vertices,container_pose,outer_radius):
    tr=matrices(target_pose[None])[0];cr=matrices(container_pose[None])[0]
    local=(vertices@tr.T+target_pose[:3]-container_pose[:3])@cr
    lo=local[:,:2].min(axis=0);hi=local[:,:2].max(axis=0)
    closest=np.maximum(lo,0)+np.minimum(hi,0);bound=float(np.linalg.norm(closest))
    return {'status':'outside_outer_envelope' if bound>outer_radius else 'undetermined',
            'target_aabb_in_container_xy_m':[lo.tolist(),hi.tolist()],
            'radial_lower_bound_m':bound,'container_outer_radius_m':outer_radius,
            'method':'Distance from container axis to the target mesh XY AABB in container coordinates. Disjoint from outer-radius cylinder proves outside assumed bowl geometry. Overlap does not prove containment; no positive success inferred.'}


def analyze(states,raw,catalogue,physics,vertices,config,execution,observed,mapping,schedule):
    target=config['target_object'];container=config['container_object'];names=catalogue['objects']
    require(target in names and container in names,'Review target/container absent')
    k=names.index(target);b=names.index(container);times=states['time_s'];dt=execution['dt_s'];pose=states['object_pose_world_xyz_wxyz'][:,k]
    obj=next(o for o in physics['objects'] if o['object_id']==target);bowl=next(o for o in physics['objects'] if o['object_id']==container)
    support=physics['support'];rotation=matrices(pose);normal=np.asarray(support['T_world_from_object'])[:3,2]
    tilt=np.degrees(np.arccos(np.clip(rotation[:,:,2]@normal,-1,1)))
    clearance,overlap=mesh_clearance(pose,vertices,support)
    com=pose[:,:3]+np.einsum('nij,j->ni',rotation,np.asarray(obj['inertia']['center_of_mass_local_m']))
    def pair_id(a,b):
        matches=[p['index'] for p in catalogue['pairs'] if sorted(p['roles'])==sorted([a,b])]
        require(len(matches)==1,'Missing unique contact pair');return matches[0]
    left=pair_id('gripper_left',target);right=pair_id('gripper_right',target);supported=states['pair_active_count'][:,pair_id(target,support['object_id'])]>0
    lactive=states['pair_active_count'][:,left]>0;ractive=states['pair_active_count'][:,right]>0
    # Force comparisons use only actual detailed samples, without extending them over gaps.
    indices=raw['sample_state_index'];offsets=raw['offsets'];forces=np.zeros((len(indices),2))
    for i,(lo,hi) in enumerate(zip(offsets[:-1],offsets[1:])):
        pairs=raw['pair_index'][lo:hi];force=np.maximum(raw['wrench_contact_frame'][lo:hi,0],0)
        for j,p in enumerate((left,right)):forces[i,j]=force[pairs==p].sum()
    sampled_t=times[indices];lift=(clearance[indices]>config['lift_clearance_m'])&overlap[indices]&~supported[indices]
    bilateral=np.all(forces>=config['normal_force_min_N'],axis=1)
    candidates=[]
    for interval in intervals(lift&bilateral,sampled_t,dt*config['evidence_stride_steps']):
        if interval['duration_s']<config['sustained_duration_s']:continue
        selection=(sampled_t>=interval['start_s'])&(sampled_t<interval['end_s']);ii=indices[selection]
        tcp=states['tcp_pose_world_xyz_wxyz'][ii];relative=np.einsum('nji,nj->ni',matrices(tcp),com[ii]-tcp[:,:3])
        drift=float(np.linalg.norm(relative-relative[0],axis=1).max())
        if drift<=config['relative_hold_drift_m']:candidates.append({**interval,'max_COM_drift_in_TCP_m':drift})
    tips=[x for x in intervals(tilt>=config['tip_angle_deg'],times,dt) if x['duration_s']>=config['sustained_duration_s']]
    relation=outside_container(pose[-1],vertices,states['object_pose_world_xyz_wxyz'][-1,b],bowl['parameters']['outer_diameter']['value_m']/2)
    velocities=states['object_free_qvel'][:,k];rest=(np.linalg.norm(velocities[:,:3],axis=1)<=config['rest_linear_speed_m_s'])&(np.linalg.norm(velocities[:,3:],axis=1)<=config['rest_angular_speed_rad_s'])&supported
    tail=times>=times[-1]-config['final_rest_duration_s'];rest_final=bool(times[-1]-times[0]>=config['final_rest_duration_s'] and np.all(rest[tail]))
    if not execution['baseline_complete']:outcome='incomplete_replay'
    elif relation['status']=='outside_outer_envelope' and tips and tilt[-1]>=config['tip_angle_deg'] and rest_final:outcome='can_tipped_and_not_in_bowl'
    elif relation['status']=='outside_outer_envelope':outcome='not_in_bowl'
    else:outcome='uncertain'
    events=[]
    def event(key,label,t,source,resolution):
        events.append({'id':key,'label':label,'time_s':float(t),'source':source,'resolution_s':resolution,'domain':'simulation'})
    event('initial','开始：原 M3 初态',times[0],'M5 state log',dt)
    for key,label,mask in [('left_contact','左夹爪首次接触约束',lactive),('right_contact','右夹爪首次接触约束',ractive)]:
        ids=np.flatnonzero(mask)
        if len(ids):event(key,label,times[ids[0]],'M5 active contact constraint, not a grasp claim',dt)
    ctrl=states['ctrl'][:,mapping['gripper']['actuator_id']]/schedule['conversion']['gripper_ctrl_scale']
    closed=np.flatnonzero(ctrl>=config['gripper_closed_command_norm'])
    if len(closed):
        event('close_command','夹爪闭合指令达到阈值',times[closed[0]],'Recorded commanded gripper normalization, not measured aperture',dt)
        reopened=np.flatnonzero((np.arange(len(times))>closed[0])&(ctrl<=config['gripper_open_command_norm']))
        if len(reopened):event('open_command','夹爪张开指令（释放是否发生另判）',times[reopened[0]],'Recorded command; not a physical release event',dt)
    contact=np.flatnonzero(lactive|ractive)
    if len(contact) and contact[-1]<len(times)-1:event('contact_end','最后一次夹爪接触后',times[contact[-1]+1],'M5 contact log; no claim that an object was released from a stable grasp',dt)
    for label,series in [('tip','持续侧倾达到阈值'),('lift','抬离支撑且双侧受力的候选')]:
        values=tips if label=='tip' else candidates
        if values:event(label,series,values[0]['start_s'],'Declared post-run review criteria',dt if label=='tip' else float(np.max(np.diff(sampled_t),initial=0)))
    event('final','末态：检查姿态、支撑与碗的位置关系',times[-1],'M5 terminal valid state',dt)
    report={'schema_version':'ar2s.astra63.replay_review_events.v1','task_outcome':outcome,'baseline_complete':execution['baseline_complete'],
            'method_status':config['criteria_status'],'events':sorted(events,key=lambda e:e['time_s']),
            'target_object':target,'container_object':container,'simulated_evidence':{
                'max_mesh_bottom_clearance_m':float(clearance.max()),'minimum_mesh_clearance_m':float(clearance.min()),
                'max_body_origin_elevation_m':float((pose[:,2]-pose[0,2]).max()),'max_COM_elevation_m':float((com[:,2]-com[0,2]).max()),
                'max_tilt_deg':float(tilt.max()),'final_tilt_deg':float(tilt[-1]),'sustained_tip_intervals':tips,
                'unsupported_intervals':intervals(~supported,times,dt),'lift_and_hold_candidates':candidates,
                'final_rest_on_support':rest_final,'final_relation_to_container':relation,
                'container_active_contact_samples':int(np.count_nonzero(states['pair_active_count'][:,pair_id(target,container)])),
                'max_force_sampling_gap_s':float(np.max(np.diff(sampled_t),initial=0))},
            'real_events':{'status':'unannotated','events':[],'reason':'No independent manual or model real-event annotation/3D tracking is claimed. Timestamped real video is supplied for review.'},
            'robot_observation_error':{k:v for k,v in observed.items() if k!='rows'},
            'limitations':['Criteria are descriptive and declared after M5, not a pre-registered success-rate benchmark.',
                           'Lift-and-hold candidates require mesh clearance, finite-support overlap, no support constraint, sustained bilateral positive sampled force and bounded relative COM drift. This is supporting evidence, not proof of force closure.',
                           'Container classification can prove outside a conservative outer envelope; overlapping geometry remains uncertain.',
                           'Contact forces and geometry are simulated under unmeasured assumptions. No physical calibration, causal failure attribution or real success rate is established.']}
    ii=np.unique(np.r_[np.arange(0,len(times),config['evidence_stride_steps']),len(times)-1]).astype(int)
    traces={'time_s':times[ii].tolist(),'origin_height_delta_m':(pose[ii,2]-pose[0,2]).tolist(),'COM_height_delta_m':(com[ii,2]-com[0,2]).tolist(),
            'mesh_bottom_clearance_m':clearance[ii].tolist(),'finite_support_projection_overlap':overlap[ii].tolist(),'tilt_deg':tilt[ii].tolist(),
            'support_active':supported[ii].tolist(),'gripper_command_norm':ctrl[ii].tolist(),
            'force_sample_time_s':sampled_t.tolist(),'left_normal_sum_N':forces[:,0].tolist(),'right_normal_sum_N':forces[:,1].tolist()}
    return report,traces
