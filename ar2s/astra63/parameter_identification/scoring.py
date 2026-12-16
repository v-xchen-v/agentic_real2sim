"""Frozen pixel observations, robust fit loss, held-out validation and identifiability gates."""
import numpy as np
from scipy.spatial.transform import Rotation
from ..scene_spec import require


def project(local,pose,camera):
    r=Rotation.from_quat(np.asarray(pose)[[4,5,6,3]]).as_matrix();world=np.asarray(local)@r.T+pose[:3]
    t=np.asarray(camera['T_left_camera_from_world']);p=world@t[:3,:3].T+t[:3,3]
    require(p[2]>0,'Feature behind camera');q=np.asarray(camera['K_left'])@p
    return q[:2]/q[2]


def huber(value,delta):
    return .5*value*value if value<=delta else delta*(value-.5*delta)


def score(states,catalogue,cameras,features,observations,config):
    records=[];times=states['time_s'];target=catalogue['objects'].index(config['target']);bowl=catalogue['objects'].index('receiving_bowl')
    for observation in observations:
        t=observation['capture_time_s'];index=int(np.argmin(abs(times-t)))
        require(abs(times[index]-t)<=.001,'Real capture outside simulation coverage')
        for name in ('can_top','can_bottom','bowl_opening'):
            p=observation[name];usable=p['xy'] is not None and p['visibility']!='unobservable' and p['sigma_px']<=config['maximum_point_sigma_px']
            record={'camera':observation['camera'],'time_index':observation['time_index'],'frame_index':observation['frame_index'],
                    'capture_time_s':t,'state_index':index,'split':observation['split'],'feature':name,'usable':usable}
            if usable:
                prediction=project(features[name],states['object_pose_world_xyz_wxyz'][index,bowl if name=='bowl_opening' else target],cameras[observation['camera']])
                distance=float(np.linalg.norm(prediction-np.asarray(p['xy'])));sigma=max(config['minimum_point_sigma_px'],p['sigma_px'])
                record.update(observed_xy=p['xy'],predicted_xy=prediction.tolist(),residual_px=distance,sigma_px=sigma,loss=huber(distance/sigma,config['huber_delta_sigma']))
            records.append(record)
    results={}
    for split in ('fit','holdout'):
        selected=[r for r in records if r['usable'] and r['split']==split and r['feature'].startswith('can_')]
        results[split]={'count':len(selected),'loss':float(np.mean([r['loss'] for r in selected])) if selected else None,
                        'median_residual_px':float(np.median([r['residual_px'] for r in selected])) if selected else None}
    pre=[r['residual_px'] for r in records if r['usable'] and r['capture_time_s']<=config['precontact_end_s']+.1 and r['feature'].startswith('can_')]
    bowl_residual=[r['residual_px'] for r in records if r['usable'] and r['feature']=='bowl_opening']
    results['precontact_can_median_px']=float(np.median(pre)) if pre else None
    results['static_bowl_median_px']=float(np.median(bowl_residual)) if bowl_residual else None
    return {'summary':results,'points':records}


def select(results,config,robot_precontact_rms):
    valid=[r for r in results if r['execution_complete'] and r['numerically_accepted'] and r['score']['fit']['loss'] is not None]
    baseline=next(r for r in results if r['multiplier']==1)
    chosen=min(valid,key=lambda r:(r['score']['fit']['loss'],abs(r['multiplier']-1))) if valid else baseline
    # Only training data participates in selection. Held-out values are read afterwards.
    b=baseline['score'];c=chosen['score'];fit_gain=1-c['fit']['loss']/max(b['fit']['loss'],1e-12) if c['fit']['loss'] is not None and b['fit']['loss'] is not None else None
    hold_gain=1-c['holdout']['loss']/max(b['holdout']['loss'],1e-12) if c['holdout']['loss'] is not None and b['holdout']['loss'] is not None else None
    reasons=[]
    if b['precontact_can_median_px'] is None or b['precontact_can_median_px']>config['precontact_median_reprojection_limit_px']:reasons.append('precontact_geometry_or_camera_mismatch')
    if robot_precontact_rms>config['precontact_joint_rms_limit_rad']:reasons.append('robot_control_or_mapping_mismatch')
    if reasons:status='blocked_by_geometry_or_control'
    elif c['fit']['count']<config['minimum_fit_points'] or c['holdout']['count']<config['minimum_holdout_points']:status='not_identifiable';reasons.append('insufficient_visible_keypoints')
    elif not valid:status='numerically_invalid';reasons.append('no_numerically_accepted_candidate')
    elif chosen['multiplier']==1 or fit_gain<config['minimum_relative_fit_improvement'] or hold_gain is None or hold_gain<config['minimum_relative_holdout_improvement']:
        status='not_identifiable';reasons.append('no_material_improvement_on_fit_and_holdout')
    else:status='conditional_fit'
    near=[r['multiplier'] for r in valid if r['score']['fit']['loss']<=chosen['score']['fit']['loss']*(1+config['indistinguishable_relative_loss'])]
    if status=='conditional_fit' and len(near)>1:status='range_only';reasons.append('multiple_grid_candidates_indistinguishable_under_declared_tolerance')
    alternative=min([r for r in valid if r['multiplier']!=1],key=lambda r:r['score']['fit']['loss'],default=None)
    return {'status':status,'selected_by_fit_only':chosen['id'],'selected_multiplier':chosen['multiplier'],
            'display_candidate':chosen['id'] if chosen['multiplier']!=1 else alternative['id'] if alternative else baseline['id'],
            'relative_fit_improvement':fit_gain,'relative_holdout_improvement':hold_gain,'near_optimal_grid_multipliers':near,
            'reasons':reasons,'real_material_coefficient_identified':False,
            'meaning':'Conditional diagnostic grid experiment under fixed unmeasured mass/geometry/control. A grid interval is not a confidence interval. Model image observations and same-episode holdout are not independent sim2real validation.'}
