"""Numerical, contact, relative-pose and closure evidence for every candidate."""
import math
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation
from ..astra_client import write_json
from ..dynamic_replay.diagnostics import summarize
from ..grasp_alignment_review.selection import POLICY
from ..parameter_identification.contacts import diagnose
from ..parameter_identification.scoring import score
from ..replay_review.events import analyze
from ..replay_review.render import set_recorded_state
from ..scene_spec import require
from .experiment import CONFIG


def _alignment_eligible(parts, source):
    """Use the same two pixel limits for fresh evaluations and saved results."""
    require(isinstance(parts, dict) and isinstance(parts.get('fit'), dict)
            and 'loss' in parts['fit'] and 'precontact_can_median_px' in parts
            and 'static_bowl_median_px' in parts, f"{source}: incomplete fit_components")
    pre, bowl = parts['precontact_can_median_px'], parts['static_bowl_median_px']
    require(all(v is None or (type(v) in (int, float) and math.isfinite(v) and v >= 0)
                for v in (pre, bowl, parts['fit']['loss'])), f"{source}: invalid fit_components")
    return (pre is not None and pre <= CONFIG['precontact_limit_px']
            and bowl is not None and bowl <= CONFIG['bowl_limit_px'])


def _valid_hold(interval):
    if not isinstance(interval, dict):
        return False
    start, end, duration, drift = (interval.get(k) for k in
                                   ('start_s', 'end_s', 'duration_s', 'max_COM_drift_in_TCP_m'))
    limits = POLICY['thresholds_inherited_from_evaluator']
    return (all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in (start, end, duration, drift))
            and math.isclose(end - start, duration)
            and duration >= limits['minimum_hold_duration_s']
            and drift <= limits['maximum_COM_drift_in_TCP_m'])


def check_evidence(ev, source):
    """Distinguish a negative task verdict from a missing one before ranking or retrying."""
    require(isinstance(ev, dict) and type(ev.get('valid')) is bool and type(ev.get('eligible')) is bool,
            f"{source}: invalid valid/eligible flags")
    require(not ev['eligible'] or ev['valid'], f"{source}: invalid candidate cannot be eligible")
    loss = ev.get('fit_loss')
    require(('fit_loss' in ev and loss is None and not ev['eligible']) or
            (type(loss) in (int, float) and math.isfinite(loss)),
            f"{source}: invalid fit_loss")
    task = ev.get('task', {})
    require(isinstance(task, dict) and isinstance(task.get('containment', {}), dict),
            f"{source}: invalid task evidence")
    if ev['valid']:
        containment = task.get('containment', {})
        tail = (containment.get('contained_all_tail_samples'), containment.get('rest_all_tail_samples'),
                containment.get('bowl_contact_all_tail_samples'), containment.get('gripper_released'))
        lift = task.get('lift_and_hold')
        require(all(type(flag) is bool for flag in (*tail, lift)), f"{source}: incomplete task evidence")
        # The two summaries are derived from the same checks in containment_evidence().
        settled = all(tail)
        success = lift and settled
        require(containment.get('final_settled_in_assumed_bowl') is settled
                and containment.get('task_success') is success and task.get('placement_success') is success,
                f"{source}: inconsistent task evidence")
        intervals = task.get('lift_intervals')
        require(isinstance(intervals, list) and bool(intervals) is lift and all(map(_valid_hold, intervals)),
                f"{source}: task evidence conflicts with lift_intervals")
        parts = ev.get('fit_components')
        require(_alignment_eligible(parts, source) is ev['eligible'],
                f"{source}: eligible conflicts with alignment errors")
        require(parts['fit']['loss'] == loss, f"{source}: fit_loss conflicts with fit_components")


def closure_trace(model,states,cat,payload,observed):
    data=mujoco.MjData(model);fk=mujoco.MjData(model);rows=[]
    times=np.unique(np.r_[np.arange(0,20.5,.5),np.arange(6.5,10.05,.1)])
    k=cat['objects'].index('beverage_can')
    for t in times:
        idx=int(np.argmin(abs(states['time_s']-t)))
        set_recorded_state(model,data,states,idx,cat['objects'])
        tcp=data.site('robot_tcp');rot=tcp.xmat.reshape(3,3)
        center=data.body('beverage_can').xipos
        canrot=data.body('beverage_can').xmat.reshape(3,3)
        fk.qpos[:]=data.qpos
        for a in payload['control_mapping']['arm']:fk.qpos[a['qpos_address']]=data.ctrl[a['actuator_id']]
        mujoco.mj_fwdPosition(model,fk)
        gaps=[]
        for n in (1,2):
            a=model.geom(f'robot_gripper_left_pad{n}').id;b=model.geom(f'robot_gripper_right_pad{n}').id
            d=data.geom_xpos[b]-data.geom_xpos[a];distance=float(np.linalg.norm(d));axis=d/distance
            radii=[float(np.abs(data.geom_xmat[g].reshape(3,3).T@axis)@model.geom_size[g]) for g in (a,b)]
            gaps.append((distance-sum(radii))*1000)
        nearest=min(observed['rows'],key=lambda r:abs(r['state_read_midpoint_time_s']-t))
        rows.append({'time_s':float(states['time_s'][idx]),'can_COM_in_TCP_mm':((center-tcp.xpos)@rot*1000).tolist(),
                     'can_axis_in_TCP':(canrot[:,2]@rot).tolist(),'TCP_world_m':tcp.xpos.tolist(),
                     'command_FK_TCP_world_m':fk.site('robot_tcp').xpos.tolist(),
                     'command_FK_minus_actual_TCP_mm':((fk.site('robot_tcp').xpos-tcp.xpos)*1000).tolist(),
                     'pad_pair_projected_surface_gap_mm':gaps,
                     'actual_driver_rad':[float(data.qpos[int(model.joint(f'robot_gripper_{s}_driver_joint').qposadr[0])]) for s in ('left','right')],
                     'command_norm':float(data.ctrl[7]/255),'actuator_force':float(states['actuator_force'][idx,7]),
                     'real_observed_norm':nearest['observed_gripper_norm'],'real_observation_time_s':nearest['state_read_midpoint_time_s']})
    return rows


def containment_evidence(states,cat,vertices,plan,contact,lift):
    """Conservative final settled placement under the assumed bowl profile, not real truth."""
    ci=cat['objects'].index('beverage_can');bi=cat['objects'].index('receiving_bowl')
    h=plan['height']['value_m'];radius=plan['outer_diameter']['value_m']/2
    floor=h-plan['cavity_depth']['value_m'];thickness=radius-plan['inner_opening_diameter']['value_m']/2
    profile=np.asarray(plan['outer_profile_zr']);indices=np.flatnonzero(states['time_s']>=states['time_s'][-1]-.5)[::20]
    geometric=[];rests=[]
    for i in indices:
        can=states['object_pose_world_xyz_wxyz'][i,ci];bowl=states['object_pose_world_xyz_wxyz'][i,bi]
        cr=Rotation.from_quat(can[[4,5,6,3]]).as_matrix();br=Rotation.from_quat(bowl[[4,5,6,3]]).as_matrix()
        local=(vertices@cr.T+can[:3]-bowl[:3])@br
        z=local[:,2];allowed=(np.interp(np.clip(z,floor,h),profile[:,0]*h,profile[:,1]*radius)-thickness)*np.cos(np.pi/48)
        geometric.append(bool(z.min()>=floor-.001 and z.min()<h-.005 and np.all(np.linalg.norm(local[:,:2],axis=1)<=allowed+.0005)))
        vel=states['object_free_qvel'][i,ci];rests.append(bool(np.linalg.norm(vel[:3])<=.02 and np.linalg.norm(vel[3:])<=.2))
    pair=next(p['index'] for p in cat['pairs'] if sorted(p['roles'])==['beverage_can','receiving_bowl'])
    supported=bool(np.all(states['pair_active_count'][indices,pair]>0))
    released=not any(r['positive_force'] and r['time_s']>=states['time_s'][-1]-.5 for r in contact['contacts'])
    placed=bool(len(indices) and all(geometric) and all(rests) and supported and released)
    return {'final_settled_in_assumed_bowl':placed,'contained_all_tail_samples':bool(all(geometric)),
            'rest_all_tail_samples':bool(all(rests)),'bowl_contact_all_tail_samples':supported,'gripper_released':released,
            'tail_duration_s':.5,'geometry_tolerance_m':.001,'task_success':bool(placed and lift),
            'meaning':'Conservative profile/convex-hull check with collision-polygon inradius; can may protrude above rim. Requires preceding sustained lift/hold, final rest, bowl support and no positive gripper force. Simulation evidence only.'}


def evaluate(exp,folder,delta,result):
    model,payload,physics,execution,states,raw,cat=result
    numerical=summarize(execution,states,raw,cat,payload['control_mapping'],exp.replay_config)
    write_json(folder/'numerical.json',numerical)
    if not execution['baseline_complete']:
        ev={'id':folder.name,'translation_world_m':list(delta),'valid':False,'eligible':False,'fit_loss':None,'failure':execution['failure']}
        write_json(folder/'evaluation.json',ev);return ev
    contact=diagnose(model,states,raw,cat,exp.m8config)
    # Add correct reference frames to saved contact points without recomputing dynamics.
    for row in contact['contacts']:
        i=row['state_index'];tcp=states['tcp_pose_world_xyz_wxyz'][i];can=states['object_pose_world_xyz_wxyz'][i,cat['objects'].index('beverage_can')]
        def local(p):return ((np.asarray(row['world_point_m'])-p[:3])@Rotation.from_quat(p[[4,5,6,3]]).as_matrix()).tolist()
        row['point_TCP_m']=local(tcp);row['point_can_m']=local(can);row['surface_role']='pad' if row['pad'] else 'shell'
    events,traces=analyze(states,raw,cat,physics,exp.vertices['beverage_can'],exp.review_config,execution,{},payload['control_mapping'],payload['control_schedule'])
    loss=score(states,cat,payload['cameras'],exp.features,exp.fit,exp.m8config)
    loss['summary'].pop('holdout')
    closure=closure_trace(model,states,cat,payload,exp.observed)
    summary={k:v for k,v in contact['summary'].items() if k!='actual_contact_parameters'}
    positive=[r for r in contact['contacts'] if r['positive_force']]
    compact_contacts=[]
    for side in ('left','right','other'):
        r=next((r for r in positive if r['side']==side),None)
        if r:compact_contacts.append({k:r[k] for k in ('time_s','side','surface_role','world_point_m','point_TCP_m','point_can_m','normal_force_N','tangent_speed_m_s')})
    valid=numerical['numerical_budget_status']=='within_declared_diagnostic_budgets'
    eligible=valid and _alignment_eligible(loss['summary'], folder)
    evidence=events['simulated_evidence'];lift=evidence['lift_and_hold_candidates']
    placement=containment_evidence(states,cat,exp.vertices['beverage_can'],exp.bowl_plan,contact,lift)
    task={'lift_and_hold':bool(lift),'lift_intervals':lift,'max_mesh_bottom_clearance_mm':evidence['max_mesh_bottom_clearance_m']*1000,
          'final_relation':evidence['final_relation_to_container'],'outcome':events['task_outcome'],
          'placement_success':placement['task_success'],'containment':placement,'placement_status':'not_demonstrated' if evidence['final_relation_to_container']['status']=='outside_outer_envelope' else 'requires_containment_review',
          'container_contact_samples':evidence['container_active_contact_samples']}
    if placement['task_success']:task['outcome']='lifted_and_placed_in_bowl';task['placement_status']='supported_by_simulation_evidence'
    ev={'id':folder.name,'translation_world_m':list(delta),'valid':valid,'eligible':eligible,'fit_loss':loss['summary']['fit']['loss'],
        'fit_components':loss['summary'],'task':task,'contact_summary':summary,'first_positive_contacts':compact_contacts,
        'closure_and_pose_samples':[r for r in closure if 6.9<=r['time_s']<=9.1],
        'gap_definition':'Signed projected separation of two oriented pad boxes along their centers; pair1/pair2 separately. Not calibrated real jaw aperture.',
        'real_gripper_note':'Observed normalization has no verified metric aperture mapping; not interchangeable with commanded_norm or driver_rad.'}
    for name,value in [('contacts',contact),('events',events),('evidence_traces',traces),('closure',closure)]:write_json(folder/'cache'/(name+'.json'),value)
    write_json(folder/'fit_score.json',loss);write_json(folder/'evaluation.json',ev)
    return ev
