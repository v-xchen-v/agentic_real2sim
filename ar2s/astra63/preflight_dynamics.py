"""Bounded M4 diagnostics. Every trial starts from the frozen initial state."""
from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
import mujoco

from .scene_spec import require
from .sim_robot import control_mapping, initialize
from .sim_runtime import reset_scene


def fixture_root(scene_path, keep_bodies):
    root=ET.parse(scene_path).getroot()
    for tag in ('keyframe','actuator','equality','tendon','sensor'):
        child=root.find(tag)
        if child is not None:root.remove(child)
    world=root.find('worldbody')
    for child in list(world):
        if child.tag in ('body','frame') and child.get('name') not in keep_bodies:world.remove(child)
    for node in root.findall('.//*[@file]'):
        node.set('file',str((scene_path.parent/node.get('file')).resolve()))
    # Robot-only excludes reference removed bodies in object fixtures.
    contact=root.find('contact')
    if contact is not None:root.remove(contact)
    return root


def isolated_robot(scene_path, object_names, support_name):
    root=ET.parse(scene_path).getroot();world=root.find('worldbody')
    for child in list(world):
        if child.tag=='body' and child.get('name') in [*object_names,support_name]:world.remove(child)
    for key in root.findall('keyframe'):root.remove(key)
    for node in root.findall('.//*[@file]'):node.set('file',str((scene_path.parent/node.get('file')).resolve()))
    return mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'))


def equality_error(model,data):
    out={'connect_m':0.,'joint_rad':0.}
    for i in np.flatnonzero(data.efc_type==mujoco.mjtConstraint.mjCNSTR_EQUALITY):
        kind=model.eq_type[data.efc_id[i]]
        key='connect_m' if kind==mujoco.mjtEq.mjEQ_CONNECT else 'joint_rad'
        out[key]=max(out[key],abs(float(data.efc_pos[i])))
    return out


def simulate(model,data,duration,control,output,config):
    dt=float(model.opt.timestep);steps=round(duration/dt)
    require(steps>0 and abs(steps*dt-duration)<1e-10,'Probe duration must be an integer number of physics steps')
    times=[];positions=[];velocities=[];controls=[];contacts=[];equalities=[]
    failure=None
    for step in range(steps+1):
        control(step*dt,data)
        if step%config['trace_stride_steps']==0 or step==steps:
            mujoco.mj_forward(model,data)
            times.append(float(data.time));positions.append(data.qpos.copy());velocities.append(data.qvel.copy());controls.append(data.ctrl.copy())
            contacts.append(min((float(c.dist) for c in data.contact[:data.ncon]),default=0.))
            eq=equality_error(model,data);equalities.append([eq['connect_m'],eq['joint_rad']])
        warning=any(w.number for w in data.warning)
        if warning or not (np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()) or np.max(np.abs(data.qvel),initial=0)>config['limits']['absolute_qvel_limit']:
            failure='MuJoCo warning, non-finite state or qvel guard exceeded';break
        if step<steps:mujoco.mj_step(model,data)
    trace={'time_s':np.array(times),'qpos':np.array(positions),'qvel':np.array(velocities),'ctrl':np.array(controls),
           'min_contact_distance_m':np.array(contacts),'equality_connect_m_joint_rad':np.array(equalities)}
    np.savez_compressed(output,**trace)
    report={'completed':failure is None and step==steps,'requested_duration_s':duration,'simulated_duration_s':float(data.time),
            'physics_steps':step,'sample_interval_s':dt*config['trace_stride_steps'],
            'minimum_sampled_contact_distance_m':float(min(contacts,default=0)),
            'max_sampled_equality_connect_m':float(trace['equality_connect_m_joint_rad'][:,0].max()),
            'max_sampled_equality_joint_rad':float(trace['equality_connect_m_joint_rad'][:,1].max()),
            'warnings':{mujoco.mjtWarning(i).name:int(w.number) for i,w in enumerate(data.warning) if w.number},'failure':failure}
    report['numerical_passed']=bool(report['completed'] and report['minimum_sampled_contact_distance_m']>=-config['limits']['dynamic_penetration_m']
                                   and report['max_sampled_equality_connect_m']<=config['limits']['equality_connect_m']
                                   and report['max_sampled_equality_joint_rad']<=config['limits']['equality_joint_rad'])
    return report,trace


def quaternion_angles(q,reference):
    norm=np.linalg.norm(q,axis=-1)*np.linalg.norm(reference)
    return 2*np.arccos(np.clip(np.abs(np.sum(q*reference,axis=-1))/norm,0,1))


def standstill(model,payload,objects,output,config):
    data=reset_scene(model,payload['initial_state']);initial=data.qpos.copy();ctrl=data.ctrl.copy()
    report,trace=simulate(model,data,config['standstill_s'],lambda t,d:d.ctrl.__setitem__(slice(None),ctrl),output,config)
    items=[]
    for obj in objects:
        joint=model.joint(obj['object_id']+'_free');q=int(joint.qposadr[0]);v=int(joint.dofadr[0])
        item={'object_id':obj['object_id'],
              'max_sampled_translation_m':float(np.linalg.norm(trace['qpos'][:,q:q+3]-initial[q:q+3],axis=1).max()),
              'max_sampled_rotation_rad':float(quaternion_angles(trace['qpos'][:,q+3:q+7],initial[q+3:q+7]).max()),
              'final_linear_speed_m_s':float(np.linalg.norm(data.qvel[v:v+3])),
              'final_angular_speed_rad_s':float(np.linalg.norm(data.qvel[v+3:v+6])),
              'final_minus_initial_position_m':(data.qpos[q:q+3]-initial[q:q+3]).tolist()}
        lim=config['limits'];item['passed']=bool(item['max_sampled_translation_m']<=lim['object_translation_m'] and item['max_sampled_rotation_rad']<=lim['object_rotation_rad']
               and item['final_linear_speed_m_s']<=lim['object_final_linear_speed_m_s'] and item['final_angular_speed_rad_s']<=lim['object_final_angular_speed_rad_s'])
        items.append(item)
    addresses=[a['qpos_address'] for a in payload['control_mapping']['arm']]
    error=float(np.abs(trace['qpos'][:,addresses]-initial[addresses]).max())
    report.update(objects=items,max_sampled_arm_hold_error_rad=error,
                  passed=bool(report['numerical_passed'] and all(i['passed'] for i in items) and error<=config['limits']['arm_hold_error_rad']),
                  scope='Full M3 scene, original contacts and frozen initial target; final state discarded, never substituted as M5 initial state.')
    return report


def robot_controls(scene_path,payload,objects,support_name,output,config):
    model=isolated_robot(scene_path,[o['object_id'] for o in objects],support_name)
    mapping=control_mapping(model);schedule=payload['control_schedule'];trials=[]
    baseline=config['joint_baseline_s'];step_end=baseline+config['joint_step_s'];duration=step_end+config['joint_return_s']
    for index,entry in enumerate(mapping['arm']):
        data,_=initialize(model,mapping,schedule);original=data.ctrl.copy();target=original.copy();aid=entry['actuator_id']
        target[aid]+=config['joint_step_rad'];lo,hi=model.actuator_ctrlrange[aid]
        require(lo<=target[aid]<=hi,'Local joint probe exceeds actuator range')
        def control(t,d):d.ctrl[:]=target if baseline<=t<step_end else original
        report,trace=simulate(model,data,duration,control,output/f'joint_{index+1}.npz',config)
        a=entry['qpos_address'];times=trace['time_s'];pre=int(np.argmin(abs(times-baseline)));post=int(np.argmin(abs(times-step_end)))
        response=float(trace['qpos'][post,a]-trace['qpos'][pre,a]);error=abs(float(trace['qpos'][post,a]-target[aid]))
        other=[x['qpos_address'] for x in mapping['arm'] if x['joint_name']!=entry['joint_name']]
        cross=float(np.abs(trace['qpos'][pre:post+1,other]-trace['qpos'][pre,other]).max())
        returned=abs(float(data.qpos[a]-original[aid]))
        report.update(joint_name=entry['joint_name'],command_delta_rad=config['joint_step_rad'],observed_delta_rad=response,
                      step_end_target_error_rad=error,return_target_error_rad=returned,max_other_joint_delta_rad=cross,
                      passed=bool(report['numerical_passed'] and response>=config['limits']['joint_response_min_rad']
                       and max(error,returned)<=config['limits']['joint_target_error_rad'] and cross<=config['limits']['joint_cross_coupling_rad']))
        trials.append(report)
    data,_=initialize(model,mapping,schedule);original=data.ctrl.copy();closed=original.copy()
    norm=config['gripper_closed_norm'];closed[mapping['gripper']['actuator_id']]=norm*schedule['conversion']['gripper_ctrl_scale']
    phase=config['gripper_phase_s']
    def gap(d):return float(np.linalg.norm(d.geom('robot_gripper_right_pad1').xpos-d.geom('robot_gripper_left_pad1').xpos))
    initial_gap=gap(data);closed_gap=None
    def grip_control(t,d):
        nonlocal closed_gap
        if closed_gap is None and t>=phase:
            mujoco.mj_forward(model,d);closed_gap=gap(d)
        d.ctrl[:]=closed if t<phase else original
    report,trace=simulate(model,data,2*phase,grip_control,output/'gripper.npz',config)
    drivers=[model.joint('robot_gripper_'+s+'_driver_joint').qposadr[0] for s in ('right','left')]
    end=int(np.argmin(abs(trace['time_s']-phase)));target_driver=.8*norm
    error=float(np.abs(trace['qpos'][end,drivers]-target_driver).max());final_gap=gap(data)
    reduction=initial_gap-closed_gap if closed_gap is not None else -1.
    report.update(closed_target_norm=norm,driver_target_rad=target_driver,driver_close_error_rad=error,
                  driver_final_rad=data.qpos[drivers].tolist(),pad_center_distance_initial_m=initial_gap,
                  pad_center_distance_closed_m=closed_gap,pad_center_distance_reopened_m=final_gap,
                  distance_interpretation='Distance between matching pad geom centers; not independently measured free jaw aperture.',
                  passed=bool(report['numerical_passed'] and error<=config['limits']['driver_target_error_rad']
                              and reduction>=config['limits']['gripper_gap_reduction_m'] and abs(final_gap-initial_gap)<=config['limits']['gripper_reopen_gap_error_m']))
    return {'passed':all(t['passed'] for t in trials) and report['passed'],'joint_trials':trials,'gripper_trial':report,
            'fixture_mapping':mapping,
            'scope':'Robot-only fixture removes objects/support, preserves authored self-collisions, starts each trial from the measured M3 robot initial state. Local steps and close/open only; not task trajectory replay.'}


def mixed_contact_probes(scene_path,full_model,can,output,config):
    trials=[]
    specs=[('shell_proxy',next(i for i in range(full_model.ngeom) if full_model.geom(i).name.startswith('robot_')
                              and not full_model.geom(i).name.startswith('robot_gripper_') and full_model.geom_contype[i]),False),
           ('pad1',full_model.geom('robot_gripper_right_pad1').id,True),
           ('pad2',full_model.geom('robot_gripper_right_pad2').id,True)]
    for label,gid,actual_box in specs:
        root=fixture_root(scene_path,[can['object_id']]);world=root.find('worldbody')
        body=world.find(f"body[@name='{can['object_id']}']");body.set('pos','0 0 0');body.set('quat','1 0 0 0')
        root.find('option').set('gravity','0 0 0')
        radius=can['parameters']['outer_diameter']['value_m']/2
        size=full_model.geom_size[gid][[1,0,2]].tolist() if actual_box else [.004,.03,.06]
        attrs={'name':'test_surface','type':'box','size':' '.join(map(str,size)),
               'pos':f"{radius+size[0]+config['contact_start_gap_m']} 0 {can['inertia']['center_of_mass_local_m'][2]}",
               'mass':'0'}
        for field in ('contype','conaffinity','condim','priority','solmix','margin','gap'):attrs[field]=str(getattr(full_model,'geom_'+field)[gid])
        for field in ('friction','solref','solimp'):attrs[field]=' '.join(map(str,getattr(full_model,'geom_'+field)[gid]))
        ET.SubElement(world,'geom',**attrs)
        model=mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'));data=mujoco.MjData(model);data.qvel[0]=config['contact_approach_m_s']
        require(model.nq==7 and model.nv==6 and model.nu==0,'Contact fixture must contain only one free object')
        measured=[]
        def control(t,d):
            # Record actual engine-mixed contact parameters, not just a formula.
            if not measured:
                for c in d.contact[:d.ncon]:
                    if model.geom('test_surface').id in (c.geom1,c.geom2):
                        measured.append({'condim':int(c.dim),'solref':c.solref.tolist(),'friction_5d':c.friction.tolist()});break
        report,trace=simulate(model,data,config['contact_probe_s'],control,output/(label+'.npz'),config)
        report.update(source_geom=full_model.geom(gid).name,source_geometry='authored pad box size, axis aligned fixture' if actual_box else 'synthetic flat wall with authored arm contact parameters; NOT actual arm mesh',
                      effective_contacts=measured,final_can_x_m=float(data.qpos[0]),final_can_vx_m_s=float(data.qvel[0]),
                      passed=bool(report['numerical_passed'] and measured and data.qpos[0]<=config['contact_start_gap_m']+config['limits']['dynamic_penetration_m']))
        trials.append(report)
    return {'passed':all(t['passed'] for t in trials),'trials':trials,
            'scope':'Isolated 0.05 m/s no-gravity side-contact smoke tests. Preserve can collision cells and M3 pair parameters; no grip, grasp, physical friction identification or high-speed guarantee.'}
