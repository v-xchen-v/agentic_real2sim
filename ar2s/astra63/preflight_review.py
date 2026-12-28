"""Kinematic observed-state overlays and bounded diagnostic plots; no task replay."""
from __future__ import annotations

from copy import deepcopy
import html
import cv2
import mujoco
import numpy as np

from .preflight_dynamics import isolated_robot
from .sim_robot import initialize, control_mapping
from .scene_spec import require
from .replay_inputs import check_reference


def observed_projections(scene_path, payload, physics, replay, replay_root, alignment, joints, gripper, indices):
    """Share the measured-state clock, pose and visible geometry between M4 and alignment."""
    model=isolated_robot(scene_path,[o['object_id'] for o in physics['objects']],physics['support']['object_id'])
    mapping=control_mapping(model)
    gripper_geoms = np.array([model.body(i).name.startswith('robot_gripper_') for i in model.geom_bodyid])
    opts=mujoco.MjvOption();opts.geomgroup[:]=[1,1,1,0,0,0];opts.sitegroup[:]=0
    for role,camera in payload['cameras'].items():
        width,height=camera['eye_size'];source=alignment['cameras'][role]
        video=check_reference(replay['sources']['prepared'][source['video_source_key']],replay_root)
        capture=cv2.VideoCapture(str(video))
        try:
            with mujoco.Renderer(model,height,width) as renderer:
                for index in indices:
                    require(index<len(source['frames']),'Overlay frame beyond video coverage')
                    frame=source['frames'][index];row=frame['last_available_observed_state_h5_row'];initial_approx=row is None
                    if initial_approx:row=payload['control_schedule']['initial_state']['source_h5_row']
                    schedule=deepcopy(payload['control_schedule']);initial=schedule['initial_state']
                    q=(joints[row]-schedule['conversion']['arm_zero_offsets_subtracted_once']).tolist();g=float(gripper[row])
                    initial.update(arm_qpos_sim_rad=q,arm_joint_target_sim_rad=q,gripper_target_norm=g,gripper_ctrl=g*255,
                                   gripper_qpos_by_joint={'right_driver_joint':.8*g,'left_driver_joint':.8*g})
                    data,_=initialize(model,mapping,schedule)
                    renderer.update_scene(data,camera=role,scene_option=opts);rgb=renderer.render().copy()
                    renderer.enable_segmentation_rendering();seg=renderer.render();renderer.disable_segmentation_rendering()
                    mask=(seg[:,:,1]==mujoco.mjtObj.mjOBJ_GEOM)&(seg[:,:,0]>=0)
                    capture.set(cv2.CAP_PROP_POS_FRAMES,index);ok,bgr=capture.read()
                    require(ok and bgr.shape[:2]==(height,2*width),'Cannot decode SBS source frame')
                    real=bgr[:,:width].copy();sim=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
                    offset=1000*(alignment['h5_rows'][row]['state_read_midpoint_time_s']-frame['capture_time_s'])
                    view = dict(camera=role, video_frame=index, capture_time_s=frame['capture_time_s'],
                                observed_h5_row=row, state_midpoint_minus_capture_ms=offset,
                                initial_nearest_state_approximation=initial_approx, rendered_robot_pixels=int(mask.sum()))
                    gripper_mask = np.zeros_like(mask)
                    gripper_mask[mask] = gripper_geoms[seg[:, :, 0][mask]]
                    yield view, real, sim, mask, gripper_mask
        finally:capture.release()


def projection_evidence(scene_path,payload,physics,replay,replay_root,alignment,joints,gripper,output,config):
    output.mkdir()
    items = []
    for view, real, sim, mask, _ in observed_projections(
            scene_path, payload, physics, replay, replay_root, alignment, joints, gripper, config['overlay_frames']):
        overlay = real.copy()
        overlay[mask] = (.55 * real[mask] + .45 * sim[mask]).astype(np.uint8)
        contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(overlay, contours, -1, (0, 255, 255), 1)
        prefix = f"{view['camera']}_{view['video_frame']:06d}"
        paths = {}
        for suffix, value in [('real',real), ('robot',sim), ('overlay',overlay)]:
            p = output / f'{prefix}_{suffix}.png'
            require(cv2.imwrite(str(p), value), 'Cannot save overlay')
            paths[suffix] = 'alignment/' + p.name
        items.append(dict(view, images=paths))
    return {'passed':all(i['rendered_robot_pixels']>0 for i in items),'views':items,
            'meaning':'passed means evidence rendered only. Kinematic measured robot states, not simulated task trajectories. No object pose invented beyond CP1. Real occluders absent; no silhouette/landmark accuracy threshold or independent image acceptance.',
            'independent_alignment_status':'unverified','hardware_identity':'Robotiq family supported by pinned collector source; exact episode variant not independently verified.'}


def trace_svg(trace,columns,targets=None):
    t=trace['time_s'];values=trace['qpos'][:,columns];values=values.reshape(len(t),-1)
    lo=float(values.min());hi=float(values.max());span=max(hi-lo,.001);lo-=span*.05;hi+=span*.05
    def points(y):return ' '.join(f'{30+640*x/max(float(t[-1]),.001):.2f},{170-140*(v-lo)/(hi-lo):.2f}' for x,v in zip(t,y))
    colors=['#0369a1','#c2410c','#15803d','#a21caf','#475569','#d97706','#be123c']
    lines=''.join(f'<polyline fill="none" stroke="{colors[i%len(colors)]}" stroke-width="1.5" points="{points(values[:,i])}"/>' for i in range(values.shape[1]))
    if targets is not None:lines+=f'<polyline fill="none" stroke="#333" stroke-dasharray="5 3" points="{points(targets)}"/>'
    return f'<svg viewBox="0 0 700 200" role="img" aria-label="关节位置与目标曲线"><path d="M30 20V170H680" fill="none" stroke="#888"/>{lines}<text x="30" y="193">0 → {t[-1]:.2f} s；纵轴 {lo:.4f} → {hi:.4f} rad</text></svg>'


def write_review(output,reports):
    passed=all(r['passed'] for r in reports.values());rows=[]
    for key,value in reports.items():rows.append(f'<tr><td><a href="{key}.json">{html.escape(key)}</a></td><td>{"通过" if value["passed"] else "未通过"}</td></tr>')
    plots=[]
    for i,entry in enumerate(reports['controls']['fixture_mapping']['arm']):
        with np.load(output/'traces'/f'joint_{i+1}.npz') as trace:
            delta=reports['controls']['joint_trials'][i]['command_delta_rad']
            plots.append(f'<h3>Joint {i+1}：+{delta:g} rad 后返回</h3>'+trace_svg(trace,[entry['qpos_address']],trace['ctrl'][:,entry['actuator_id']]))
    views=[]
    for item in reports['projection_evidence']['views']:
        pictures=''.join(f'<figure><figcaption>{label}</figcaption><img loading="lazy" src="{item["images"][key]}"></figure>' for key,label in [('real','实拍左眼'),('robot','观测关节状态的运动学投影'),('overlay','叠加：黄色轮廓为模型')])
        views.append(f'<h3>{item["camera"]} · frame {item["video_frame"]} · {item["capture_time_s"]:.3f}s</h3><p>H5 状态行 {item["observed_h5_row"]}，状态中点 − 画面时间 = {item["state_midpoint_minus_capture_ms"]:.1f} ms。</p><div class="views">{pictures}</div>')
    page='''<!doctype html><meta charset="utf-8"><title>CP2-M4 回放前检查</title><style>
body{font:16px/1.6 system-ui;margin:28px;background:#f5f5f4;color:#222}table{border-collapse:collapse}td,th{padding:7px 25px;border:1px solid #ccc}.views{display:flex;gap:12px}figure{flex:1;min-width:0;margin:0}img{width:100%}svg{width:100%;max-width:750px;background:white}text{font-size:13px}@media(max-width:850px){.views{display:block}}</style>'''
    page+=f'<h1>CP2-M4：{"数值预检查通过" if passed else "存在未通过检查"}</h1>'
    page+='<p>这是首次动态回放之前的有限检查。没有执行任务轨迹、抓取优化或移动场景；正式 M5 必须重置到 M3 原始初态。<a href="preflight.json">结果入口</a></p>'
    page+='<p>质量、摩擦与零初速为建模假设；CP1 几何仍未独立验收。FK 一致来自相同关节观测，不能证明基座、相机标定或真实夹爪准确。MuJoCo 位置伺服并非真机控制器辨识结果。</p><table><tr><th>检查</th><th>结果</th></tr>'+''.join(rows)+'</table>'
    page+='<h2>局部控制响应</h2><p>移除物体和台面的独立夹具；实线为关节响应，虚线为控制目标。每项从原始机器人姿态重新开始，不是真机动作回放。</p>'+''.join(plots)
    page+='<h2>实拍与机器人运动学投影</h2><p>各视频独立按采集时间选择最后已读取的机器人观测；首帧使用声明的最近初态近似。这些叠加用于发现偏差，不自动判定图像对齐合格。机器人后方/前方的真实遮挡未建模；此处不显示伪造的物体运动。</p>'+''.join(views)
    (output/'index.html').write_text(page)
