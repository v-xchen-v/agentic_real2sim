"""Saved-force contact diagnostics at the same contact points, with actual mixed parameters."""
import mujoco
import numpy as np
from ..scene_spec import require


def utilization(wrench, friction, dimension, cone, min_force):
    if wrench[0] < min_force:
        return None
    force = np.asarray(wrench[1:dimension]); mu = np.asarray(friction[:dimension-1])
    if not len(force): return 0.
    if np.any(mu <= 0): return None
    scaled = force / mu
    if int(cone) == int(mujoco.mjtCone.mjCONE_PYRAMIDAL):
        return float(np.abs(scaled).sum() / wrench[0])
    return float(np.linalg.norm(scaled) / wrench[0])


def relative_contact_velocity(model, data, geom_ids, point, frame):
    velocities = []
    for gid in geom_ids:
        jac = np.zeros((3, model.nv)); angular = np.zeros_like(jac)
        mujoco.mj_jac(model, data, jac, angular, np.asarray(point), int(model.geom_bodyid[gid]))
        velocities.append(jac @ data.qvel)
    return np.asarray(frame).reshape(3,3) @ (velocities[1] - velocities[0])


def longest_interval(times, mask, maximum_gap):
    selected = np.asarray(times)[np.asarray(mask, bool)]
    if not len(selected): return 0.
    runs = np.split(selected, np.flatnonzero(np.diff(selected) > maximum_gap + 1e-9) + 1)
    return float(max(x[-1] - x[0] for x in runs))


def diagnose(model, states, raw, catalogue, config):
    geoms = catalogue['geoms']; target = config['target']; rows = []; data = mujoco.MjData(model)
    target_id = catalogue['objects'].index(target); target_body = model.body(target).id
    pad_names = set(config['pad_geom_names']); unexpected = {}; records = []
    for tick, lo, hi in zip(raw['sample_state_index'], raw['offsets'][:-1], raw['offsets'][1:]):
        ids = raw['geom_ids'][lo:hi]
        chosen = [lo+i for i,(a,b) in enumerate(ids) if target in (geoms[a]['role'],geoms[b]['role']) and any(geoms[g]['role'].startswith('gripper') for g in (a,b))]
        for a,b in ids:
            if any(geoms[g]['name'] in pad_names for g in (a,b)) and target not in (geoms[a]['role'],geoms[b]['role']):
                key=' / '.join(sorted((geoms[a]['role'],geoms[b]['role'])));unexpected[key]=unexpected.get(key,0)+1
        if not chosen: continue
        data.qpos[:]=states['qpos'][tick];data.qvel[:]=states['qvel'][tick];data.ctrl[:]=states['ctrl'][tick]
        if model.na:data.act[:]=states['act'][tick]
        data.time=states['time_s'][tick];mujoco.mj_fwdPosition(model,data)
        totals={'left':0.,'right':0.}; sliding={'left':False,'right':False}; high={'left':False,'right':False};pair_stats=[]
        for index in chosen:
            gids=raw['geom_ids'][index].astype(int);position=raw['position_world_m'][index];frame=raw['frame_world_rows'][index].reshape(3,3)
            matches=np.flatnonzero(np.all(data.contact.geom[:data.ncon]==gids,axis=1));require(len(matches)>0,'Saved contact pair missing at saved state')
            c=data.contact[int(min(matches,key=lambda k:np.linalg.norm(data.contact.pos[k]-position)))];require(np.linalg.norm(c.pos-position)<1e-6,'Contact point changed')
            wrench=raw['wrench_contact_frame'][index];velocity=relative_contact_velocity(model,data,gids,position,frame)
            fraction=utilization(wrench,c.friction,int(c.dim),model.opt.cone,config['minimum_normal_force_N'])
            gripper=next(g for g in gids if geoms[g]['role'].startswith('gripper'))
            side='left' if geoms[gripper]['role']=='gripper_left' else 'right' if geoms[gripper]['role']=='gripper_right' else 'other'
            positive=bool(wrench[0]>=config['minimum_normal_force_N'] and raw['constraint_address'][index]>=0)
            speed=float(np.linalg.norm(velocity[1:]));at_limit=bool(fraction is not None and fraction>=config['friction_utilization_threshold'])
            if side in totals:
                totals[side]+=max(float(wrench[0]),0)
                sliding[side] |= positive and speed>=config['sliding_speed_m_s'];high[side] |= positive and at_limit
            offset=position-data.xipos[target_body];axis=data.xmat[target_body].reshape(3,3)[:,2]
            row={'time_s':float(data.time),'state_index':int(tick),'geom_names':[geoms[g]['name'] for g in gids],
                 'side':side,'pad':geoms[gripper]['name'] in pad_names,'condim':int(c.dim),'effective_friction':c.friction.tolist(),
                 'positive_force':positive,'normal_force_N':float(wrench[0]),'tangent_force_N':float(np.linalg.norm(wrench[1:3])),
                 'tangent_speed_m_s':speed,'normal_relative_speed_m_s':float(velocity[0]),'friction_utilization':fraction,
                 'at_friction_limit':at_limit,'contact_axial_offset_from_COM_m':float(offset@axis),
                 'contact_radial_offset_from_axis_m':float(np.linalg.norm(offset-(offset@axis)*axis)),
                 'world_point_m':position.tolist(),'contact_frame_world_rows':frame.tolist()}
            rows.append(row);pair_stats.append(row)
        records.append({'time_s':float(data.time),'left_normal_N':totals['left'],'right_normal_N':totals['right'],
                        'left_sliding':bool(sliding['left']),'right_sliding':bool(sliding['right']),
                        'left_at_limit':bool(high['left']),'right_at_limit':bool(high['right'])})
    times=np.array([r['time_s'] for r in records]);bilateral=np.array([r['left_normal_N']>=config['minimum_normal_force_N'] and r['right_normal_N']>=config['minimum_normal_force_N'] for r in records],dtype=bool)
    slip=np.array([r['left_sliding'] or r['right_sliding'] for r in records],dtype=bool);positive=[r for r in rows if r['positive_force']]
    actual={}
    for r in rows:
        key=' / '.join(r['geom_names']);actual[key]={'condim':r['condim'],'effective_friction':r['effective_friction'],'pad':r['pad']}
    max_gap=float(np.max(np.diff(states['time_s'][raw['sample_state_index']]),initial=.005))*1.01
    summary={'sampled_target_gripper_contact_rows':len(rows),'positive_force_rows':len(positive),
             'first_contact_s':float(times[0]) if len(times) else None,'last_contact_s':float(times[-1]) if len(times) else None,
             'cone':'pyramidal' if int(model.opt.cone)==0 else 'elliptic',
             'positive_sliding_row_fraction':float(np.mean([r['tangent_speed_m_s']>=config['sliding_speed_m_s'] for r in positive])) if positive else None,
             'positive_friction_limit_row_fraction':float(np.mean([r['at_friction_limit'] for r in positive])) if positive else None,
             'longest_bilateral_positive_contact_s':longest_interval(times,bilateral,max_gap),
             'longest_bilateral_with_sliding_s':longest_interval(times,bilateral&slip,max_gap),
             'max_single_normal_force_N':max((r['normal_force_N'] for r in rows),default=0),
             'max_tangent_speed_m_s':max((r['tangent_speed_m_s'] for r in positive),default=0),
             'actual_contact_parameters':actual,'pad_contacts_with_other_roles':unexpected,
             'meaning':'Saved simulated contact forces; velocities use both body Jacobians at the identical saved contact point. Not measured real friction/force; sliding does not establish a stable grasp followed by slip.'}
    return {'summary':summary,'traces':records,'contacts':rows}
