"""Calibrated MuJoCo cameras and actual raster projection validation."""
from __future__ import annotations

from pathlib import Path
import base64
import html
import json

import cv2
import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from .checkpoint_contract import rigid_transform
from .scene_spec import require


def add_camera(spec, role, camera):
    width,height=camera['eye_size'];k=np.asarray(camera['K_left'])
    require(k.shape==(3,3) and np.isfinite(k).all() and k[0,0]>0 and k[1,1]>0
            and k[0,1]==k[1,0]==0 and np.allclose(k[2],[0,0,1]),'Invalid pinhole camera')
    world_cv=np.linalg.inv(rigid_transform(camera['T_left_camera_from_world']))
    world_gl=world_cv@np.diag([1.,-1.,-1.,1.])
    q=Rotation.from_matrix(world_gl[:3,:3]).as_quat()
    cam=spec.worldbody.add_camera();cam.name=role;cam.pos=world_gl[:3,3];cam.quat=q[[3,0,1,2]]
    cam.resolution=[width,height]
    cam.sensor_size=[.036,.036*height/width]
    cam.focal_pixel=[k[0,0],k[1,1]]
    # Native principalpixel is an offset, with opposite x sign. The half pixel
    # converts framebuffer edges to OpenCV integer pixel-center coordinates.
    cam.principal_pixel=[(width-1)/2-k[0,2], k[1,2]-(height-1)/2]
    return {'K_left':camera['K_left'],'eye_size':camera['eye_size'],
            'T_left_camera_from_world':camera['T_left_camera_from_world'],
            'T_world_from_mujoco_camera':world_gl.tolist(),
            'native_principal_pixel':np.asarray(cam.principal_pixel).tolist(),'native_sensor_size_m':np.asarray(cam.sensor_size).tolist(),
            'pixel_convention':'OpenCV integer pixel centers; native principal offset includes half-pixel correction',
            'conversion':'world_from_cv @ diag(1,-1,-1,1); native fx/fy and off-center principal retained'}


def raster_projection_check(cameras, output):
    """Independent rendered fiducials catch handedness, principal-point and fx/fy errors."""
    results={}
    for role,source in cameras.items():
        width,height=source['eye_size']
        s=mujoco.MjSpec();s.visual.global_.offwidth=width;s.visual.global_.offheight=height
        add_camera(s,role,source)
        world_cv=np.linalg.inv(np.asarray(source['T_left_camera_from_world']))
        # Nine points span the viewport; use different depths to check projection.
        expected=[]
        k=np.asarray(source['K_left'])
        for i,(u,v) in enumerate((u,v) for u in [.2*width,.5*width,.8*width] for v in [.2*height,.5*height,.8*height]):
            z=.8+.1*(i%3);p=np.array([(u-k[0,2])*z/k[0,0],(v-k[1,2])*z/k[1,1],z,1])
            geom=s.worldbody.add_geom();geom.name=f'fiducial_{i}';geom.type=mujoco.mjtGeom.mjGEOM_SPHERE
            geom.size=[.003,.003,.003];geom.pos=(world_cv@p)[:3]
            expected.append([u,v])
        model=s.compile();data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        with mujoco.Renderer(model,height,width) as renderer:
            renderer.update_scene(data,camera=role);renderer.enable_segmentation_rendering();seg=renderer.render()
        checks=[]
        for i,point in enumerate(expected):
            ys,xs=np.where((seg[:,:,0]==i)&(seg[:,:,1]==mujoco.mjtObj.mjOBJ_GEOM))
            require(len(xs)>0,'Fiducial not rendered')
            measured=[float(xs.mean()),float(ys.mean())]
            error=float(np.linalg.norm(np.array(measured)-point))
            checks.append({'expected_px':point,'rendered_centroid_px':measured,'error_px':error})
        worst=max(x['error_px'] for x in checks)
        require(worst<=1.,'Native camera raster projection differs from calibrated K by more than 1 px')
        results[role]={'checks':checks,'max_error_px':worst,'passed':True,
                       'meaning':'Software projection convention test, not an independent calibration/robot alignment validation'}
    return results


def render_initial(model,data,cameras,cp1,cp1_root,output):
    output.mkdir(parents=True,exist_ok=True)
    opts=mujoco.MjvOption();opts.geomgroup[:]=[1,1,1,0,0,0];opts.sitegroup[:]=0
    rows=[]
    for role,camera in cameras.items():
        width,height=camera['eye_size']
        with mujoco.Renderer(model,height,width) as renderer:
            renderer.update_scene(data,camera=role,scene_option=opts);rgb=renderer.render()
        path=output/(role+'_sim.png')
        require(cv2.imwrite(str(path),cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)),'Cannot save sim render')
        reference=next(x for x in cp1['observations'] if x['camera_role']==role)
        real=cv2.imread(str(cp1_root/reference['path']))
        require(real is not None and real.shape==rgb.shape,'Real/sim initial image shape mismatch')
        real_path=output/(role+'_real.png');require(cv2.imwrite(str(real_path),real),'Cannot save real preview')
        def embedded(p):return 'data:image/png;base64,'+base64.b64encode(p.read_bytes()).decode()
        rows.append(f'<h2>{html.escape(role)}</h2><div class="pair"><figure><figcaption>真实左眼首帧</figcaption><img src="{embedded(real_path)}"></figure><figure><figcaption>MuJoCo 初态；简化颜色</figcaption><img src="{embedded(path)}"></figure></div>')
    page='''<!doctype html><meta charset="utf-8"><title>CP2-M3 初态装配</title>
<style>body{font:16px/1.6 system-ui;margin:28px;background:#eee;color:#222}.pair{display:flex;gap:12px}figure{margin:0;flex:1;min-width:0}img{width:100%;background:#ddd}figcaption{padding:8px}h2{margin-bottom:8px}@media(max-width:800px){.pair{display:block}}</style>
<h1>CP2-M3：机器人与场景的初态装配</h1><p>仅完成装配与初态渲染；未运行真机动作，尚未通过 M4 对齐/稳定性预检查。机器人采用已有 Panda + Robotiq；基座为待验证的 identity 约定。真实首帧与机器人实测状态并非严格同步，时间偏差保存在 initial_state.json；各机位保留自己的采集时间。</p><p>颜色为简化显示，不继承 CP1 的顶点纹理或玻璃材质；背景未重建。物体、支撑与相机保持 CP1 坐标，不为对齐机器人而移动。此页面用于发现差异，不是验收结论。</p>'''+''.join(rows)
    (output/'index.html').write_text(page)
    return {'views':list(cameras),'image_size':[1280,720],'viewer':'preview/index.html',
            'renderer':'MuJoCo native raster; uniform object colors; robot authored materials; collision geoms hidden',
            'simulation_time_s':float(data.time),'task_replay_executed':False}
