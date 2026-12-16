"""Facts about a recorded run; no success or physical-fidelity classifier."""
from __future__ import annotations

import numpy as np


def intervals(mask,times,dt):
    """Half-open intervals on the simulation grid; terminal sample has zero duration."""
    mask=np.asarray(mask,dtype=bool);times=np.asarray(times)
    if len(mask)==0:return []
    indices=np.flatnonzero(np.diff(np.r_[False,mask,False].astype(int)))
    return [{'start_s':float(times[a]),'end_s':float(times[b]) if b<len(times) else float(times[-1]),
             'duration_s':float((times[b] if b<len(times) else times[-1])-times[a])} for a,b in indices.reshape(-1,2)]


def summarize(result,states,contacts,catalogue,mapping,config):
    if not result['valid_state_samples']:
        return {'numerical_budget_status':'no_valid_samples','task_outcome':'unclassified_pending_M6_review','objects':[], 'contacts':[], 'failure':result['failure']}
    t=states['time_s'];dt=result['dt_s'];limits=config['diagnostic_limits'];pair_min=states['pair_min_distance_m'];min_distance=pair_min.min(axis=1)
    eq=states['equality_connect_m_joint_rad'];bad=(min_distance < -limits['penetration_m'])|(eq[:,0]>limits['equality_connect_m'])|(eq[:,1]>limits['equality_joint_rad'])
    a=[x['qpos_address'] for x in mapping['arm']];c=[x['actuator_id'] for x in mapping['arm']]
    error=states['qpos'][:,a]-states['ctrl'][:,c]
    pair_records=[]
    force=contacts['wrench_contact_frame'];pi=contacts['pair_index'].astype(int)
    for pair in catalogue['pairs']:
        j=pair['index'];detected=states['pair_detected_count'][:,j];active=states['pair_active_count'][:,j]
        if not np.any(detected):continue
        idx=np.flatnonzero(active>0);raw=force[pi==j]
        pair_records.append({'roles':pair['roles'],'first_detected_s':float(t[np.flatnonzero(detected)[0]]),
                             'first_active_s':float(t[idx[0]]) if len(idx) else None,
                             'max_simultaneous_detected_contacts':int(detected.max()),'minimum_distance_m':float(pair_min[:,j].min()),
                             'active_intervals':intervals(active>0,t,dt),
                             'maximum_sampled_single_contact_normal_force_N':float(np.max(raw[:,0],initial=0)) if len(raw) else None,
                             'maximum_sampled_single_contact_tangent_force_N':float(np.linalg.norm(raw[:,1:3],axis=1).max()) if len(raw) else None})
    object_records=[]
    for j,name in enumerate(catalogue['objects']):
        poses=states['object_pose_world_xyz_wxyz'][:,j];delta=poses[:,:3]-poses[0,:3];q=poses[:,3:];dot=np.abs(np.sum(q*q[0],axis=1))/(np.linalg.norm(q,axis=1)*np.linalg.norm(q[0]))
        angle=2*np.arccos(np.clip(dot,0,1));v=states['object_free_qvel'][:,j]
        lifted=delta[:,2]>limits['object_lift_m']
        object_records.append({'object_id':name,'initial_pose_xyz_wxyz':poses[0].tolist(),'final_pose_xyz_wxyz':poses[-1].tolist(),
                               'final_minus_initial_xyz_m':delta[-1].tolist(),'max_origin_displacement_m':float(np.linalg.norm(delta,axis=1).max()),
                               'max_origin_elevation_m':float(delta[:,2].max()),'min_origin_elevation_m':float(delta[:,2].min()),
                               'max_rotation_from_initial_rad':float(angle.max()),'final_linear_speed_m_s':float(np.linalg.norm(v[-1,:3])),
                               'final_angular_speed_rad_s':float(np.linalg.norm(v[-1,3:])),
                               'origin_above_elevation_threshold_intervals':intervals(lifted,t,dt),
                               'elevation_threshold_m':limits['object_lift_m'],
                               'interpretation':'Body-origin motion only. Tilt/push/fall can change height. No grasp, sustained carrying, release or containment classification.'})
    return {'numerical_budget_status':'exceeded' if np.any(bad) else 'within_declared_diagnostic_budgets',
            'numerical_budget_exceeded_intervals':intervals(bad,t,dt),'minimum_contact_distance_m':float(min_distance.min()),
            'max_equality_connect_m':float(eq[:,0].max()),'max_equality_joint_rad':float(eq[:,1].max()),
            'max_abs_qvel_mixed_units':float(np.max(np.abs(states['qvel']))),
            'arm_target_error_rad':{'joint_names':[x['joint_name'] for x in mapping['arm']],
                                    'max_absolute_per_joint':np.abs(error).max(axis=0).tolist(),
                                    'rms_per_joint':np.sqrt(np.mean(error**2,axis=0)).tolist(),
                                    'budget_rad':limits['arm_target_error_rad'],
                                    'exceeded_intervals':intervals(np.max(np.abs(error),axis=1)>limits['arm_target_error_rad'],t,dt),
                                    'meaning':'Actual sim qpos minus held command, including target jumps; not a sim-versus-real observation error.'},
            'objects':object_records,'contacts':pair_records,'task_outcome':'unclassified_pending_M6_review',
            'interpretation':'Full interval completion, local numerical budgets and task success are separate. No thresholds are tuned from this run; no object displacement alone is labeled grasped.'}


def observed_robot_comparison(states,alignment,joints,gripper,mapping,schedule):
    """Nearest physical tick at real read midpoint, within recorded run coverage only."""
    if not len(states['time_s']):return {'rows':[],'meaning':'No valid simulation states'}
    times=states['time_s'];rows=[];addresses=[x['qpos_address'] for x in mapping['arm']]
    offsets=np.asarray(schedule['conversion']['arm_zero_offsets_subtracted_once'])
    for source in alignment['h5_rows']:
        t=source['state_read_midpoint_time_s']
        if t<times[0] or t>times[-1]:
            rows.append({'h5_row':source['h5_row'],'state_read_midpoint_time_s':t,'paired':False,'reason':'outside valid run coverage'});continue
        i=int(np.searchsorted(times,t));choices=[max(0,i-1),min(i,len(times)-1)];index=min(choices,key=lambda k:(abs(times[k]-t),k))
        row=source['h5_row'];error=states['qpos'][index,addresses]-(joints[row]-offsets)
        rows.append({'h5_row':row,'state_read_midpoint_time_s':t,'paired':True,'simulation_state_index':index,
                     'simulation_time_s':float(times[index]),'pair_error_ms':float((times[index]-t)*1000),
                     'sim_minus_observed_arm_rad':error.tolist(),'observed_gripper_norm':float(gripper[row]),
                     'commanded_gripper_norm':float(states['ctrl'][index,mapping['gripper']['actuator_id']]/schedule['conversion']['gripper_ctrl_scale'])})
    errors=np.asarray([r['sim_minus_observed_arm_rad'] for r in rows if r['paired']])
    return {'rows':rows,'paired_rows':len(errors),
            'max_absolute_arm_error_rad':np.abs(errors).max(axis=0).tolist() if len(errors) else None,
            'rms_arm_error_rad':np.sqrt(np.mean(errors**2,axis=0)).tolist() if len(errors) else None,
            'meaning':'Simulated joints versus recorded observed joints, not action targets. Nearest tick to read-interval midpoint; timestamp is a host proxy. Both use the same one-time joint7 convention. Gripper observed/commanded normalization is reported separately, not used as a driver-angle ground truth.'}
