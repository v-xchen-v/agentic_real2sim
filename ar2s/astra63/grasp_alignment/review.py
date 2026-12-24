"""Timestamp-matched evidence sheets and real / zero / selected videos."""
import base64
import html
import json
from pathlib import Path
import cv2
import mujoco
import numpy as np
from ..checkpoint_contract import load_json, local_file
from ..replay_inputs import check_reference
from ..replay_review.render import set_recorded_state,Encoder,check_video
from ..static_background.model import make_model,set_background_mode,scene_options,hide_support
from ..astra_client import write_json
from ..scene_spec import require,sha256
from .experiment import SAMPLE,arrays
from .executor import translate


class Review:
    def __init__(self,exp):
        self.exp = exp
        if getattr(exp, 'review_sources', None):
            self.background = exp.background_path.parent
            colored = exp.review_sources.colored
            self.timeline = load_json(exp.m8/'timeline.json')
        else:
            self.background = SAMPLE/'cp2_m7_static_background_fine_masks'
            manifest=load_json(self.background/'static_background.json') if (self.background/'static_background.json').exists() else None
            if manifest is None:
                # Fine-mask bundle contract uses a separate manifest name.
                candidates=[p for p in self.background.glob('*.json') if 'sources' in load_json(p) and 'coarse_background' in load_json(p).get('sources',{})]
                require(len(candidates)==1,'Cannot identify fine-mask manifest');manifest=load_json(candidates[0])
            coarse=check_reference(manifest['sources']['coarse_background'],self.background)
            colored=check_reference(load_json(coarse)['sources']['colored_review'],coarse.parent)
            self.timeline = load_json(self.background/'timeline.json')
        self.model,_=make_model(exp.scene_path,colored.parent/'visual',load_json(colored.parent/'appearance.json'),self.background,exp.payload['cameras'])
        self.original_support=self.model.body(exp.physics['support']['object_id']).pos.copy()

    def set_shift(self,delta):
        # Objects use recorded qpos; only static support needs explicit movement in renderer.
        self.model.body(self.exp.physics['support']['object_id']).pos[:]=self.original_support+delta

    def render(self,renderer,data,states,cat,index,role):
        set_recorded_state(self.model,data,states,index,cat['objects'])
        set_background_mode(self.model,role,'filled')
        renderer.update_scene(data,camera=role,scene_option=scene_options(role,self.exp.payload['cameras']))
        hide_support(renderer.scene,self.model,self.model.body(self.exp.physics['support']['object_id']).id)
        # A visible outline exposes the shifted finite support without hiding the background.
        support=self.exp.physics['support'];extent=np.asarray(support['extent_xyz_m']);origin=self.model.body(support['object_id']).pos
        corners=[origin+np.array([sx*extent[0]/2,sy*extent[1]/2,0]) for sx,sy in [(-1,-1),(1,-1),(1,1),(-1,1)]]
        for a,b in zip(corners,corners[1:]+corners[:1]):
            g=renderer.scene.geoms[renderer.scene.ngeom]
            mujoco.mjv_initGeom(g,mujoco.mjtGeom.mjGEOM_CAPSULE,np.zeros(3),np.zeros(3),np.eye(3).ravel(),np.array([.1,.8,1,.8],np.float32))
            mujoco.mjv_connector(g,mujoco.mjtGeom.mjGEOM_CAPSULE,.0007,a,b);renderer.scene.ngeom+=1
        return cv2.cvtColor(renderer.render(),cv2.COLOR_RGB2BGR)

    def sheet(self,folder,delta):
        path=folder/'cache/evidence.jpg'
        if path.exists():return path
        states=arrays(folder/'cache/states.npz');cat=load_json(folder/'catalogue.json');self.set_shift(delta)
        roles=list(self.exp.payload['cameras']);times=self.exp.m8config['fit_time_indices'];panels=[]
        data=mujoco.MjData(self.model)
        with mujoco.Renderer(self.model,720,1280) as renderer:
            for role in roles:
                tiles=[]
                for ti in times:
                    o=next(r for r in self.exp.fit if r['camera']==role and r['time_index']==ti)
                    idx=int(np.argmin(abs(states['time_s']-o['capture_time_s'])))
                    sim=self.render(renderer,data,states,cat,idx,role)
                    # Full calibrated view; no changing crop between candidates.
                    tile=cv2.resize(sim,(384,216),interpolation=cv2.INTER_AREA)
                    tile=cv2.copyMakeBorder(tile,30,0,0,0,cv2.BORDER_CONSTANT,value=(24,24,24))
                    cv2.putText(tile,f'{folder.name} {role} {o["capture_time_s"]:.3f}s',(5,20),0,.45,(255,255,255),1,cv2.LINE_AA);tiles.append(tile)
                panels.append(np.hstack(tiles))
        require(cv2.imwrite(str(path),np.vstack(panels),[cv2.IMWRITE_JPEG_QUALITY,90]),'Cannot write sheet');return path

    def real_sheet(self,output):
        path=output/'real_fit.jpg'
        if path.exists():return path
        panels=[]
        for role in self.exp.payload['cameras']:
            tiles=[]
            for ti in self.exp.m8config['fit_time_indices']:
                o=next(r for r in self.exp.fit if r['camera']==role and r['time_index']==ti)
                image=cv2.imread(str(self.exp.m8/o['evidence_directory']/'images'/f'{ti:02d}_full.jpg'));require(image is not None,'Missing real fit image')
                tile=cv2.resize(image,(384,216),interpolation=cv2.INTER_AREA);tile=cv2.copyMakeBorder(tile,30,0,0,0,cv2.BORDER_CONSTANT,value=(24,24,24))
                cv2.putText(tile,f'REAL {role} {o["capture_time_s"]:.3f}s',(5,20),0,.45,(255,255,255),1,cv2.LINE_AA);tiles.append(tile)
            panels.append(np.hstack(tiles))
        require(cv2.imwrite(str(path),np.vstack(panels),[cv2.IMWRITE_JPEG_QUALITY,90]),'Cannot write real sheet');return path

    def publish(self,output,history,selected,*,sweep=None):
        working = self.exp.working_friction
        if (output / 'render.json').exists():
            rendered = load_json(local_file(output, 'render.json'))
            require(rendered['source_M8_display_candidate'] == working['id'], 'Saved M9 video source changed')
            videos = rendered['videos']
            require(set(videos) == set(self.exp.payload['cameras']), 'Saved M9 camera set changed')
            # Prefer the published inventory. Before the first publication only render.json exists.
            if (output / 'alignment_package.json').exists():
                package = load_json(local_file(output, 'alignment_package.json'))
                require(package['selected_candidate'] == selected['id'], 'Published M9 candidate changed')
                assets = {item['path']: item['sha256'] for item in package['assets']}
                hashes = {role: assets.get(f'videos/{role}.mp4') for role in videos}
            else:
                require(rendered.get('selected_candidate') == selected['id'], 'Saved M9 candidate changed')
                hashes = rendered.get('video_sha256', {})
            for role, video in videos.items():
                name = f'videos/{role}.mp4'
                require(video['path'] == name and sha256(local_file(output, name)) == hashes.get(role),
                        f'{name}: saved M9 video changed')
        else:
            videos = self.render_videos(output, selected)
            write_json(output / 'render.json', dict(
                videos=videos, physics_steps=0, source_M8_display_candidate=working['id'],
                selected_candidate=selected['id'],
                video_sha256={role: sha256(output / v['path']) for role, v in videos.items()},
                support_outline='cyan; moved physical support, background/cameras fixed'))
        # Rendering can finish before the page is written. Rebuild the cheap page on resume.
        self.write_page(output, history, selected, videos, multiplier=working['multiplier'], sweep=sweep)

    def render_videos(self, output, selected):
        folder=output/'candidates'/selected['id'];states=arrays(folder/'cache/states.npz');cat=load_json(folder/'catalogue.json')
        self.set_shift(selected['translation_world_m'])
        (output/'videos').mkdir(exist_ok=True);data=mujoco.MjData(self.model);videos={}
        m8render=load_json(self.exp.m8/'render.json')
        working = self.exp.working_friction
        require(m8render['display_candidate'] == working['id'], 'M8 display candidate changed during search')
        friction = f'friction x{working["multiplier"]:g}'
        labels = ('REAL', f'ZERO SHIFT / {friction}', f'SELECTED {selected["id"]} / {friction}')
        for role in self.exp.payload['cameras']:
            source=self.exp.m8/m8render['videos'][role]['path'];decoder=cv2.VideoCapture(str(source));require(decoder.isOpened(),'Missing M8 comparison video')
            path=output/'videos'/f'{role}.mp4';encoder=Encoder(path,1920,424,30,18)
            try:
                with mujoco.Renderer(self.model,720,1280) as renderer:
                    for f in self.timeline['frames']:
                        ok,base=decoder.read();require(ok,'M8 timeline ended early')
                        # M8's right panel shows the verified zero-shift candidate.
                        sim=self.render(renderer,data,states,cat,f['state_index'],role)
                        image=np.full((424,1920,3),24,np.uint8)
                        image[64:,:640]=base[64:,:640];image[64:,640:1280]=base[64:,1280:1920]
                        image[64:,1280:]=cv2.resize(sim,(640,360),interpolation=cv2.INTER_AREA)
                        for j,label in enumerate(labels):
                            cv2.putText(image,label,(j*640+12,24),0,.56,(240,240,240),1,cv2.LINE_AA)
                            cv2.putText(image,f'{role} t={f["sim_time_s"]:.4f}s',(j*640+12,48),0,.48,(240,240,240),1,cv2.LINE_AA)
                        encoder.write(image)
                        if f['frame_index']%150==0:print(f'M9 video {role}: {f["frame_index"]}/616',flush=True)
            finally:decoder.release();encoder.close()
            videos[role]={'path':str(path.relative_to(output)),'probe':check_video(path,616,1920,424,30)}
        return videos

    @staticmethod
    def write_page(output, history, selected, videos, *, multiplier, sweep=None):
        rows=[]
        for r in history:
            if 'fit_loss' not in r:continue
            task=r.get('task',{});loss=r['fit_loss']
            folder = output / 'candidates' / r['id']
            result = 'failure.json' if (folder / 'failure.json').is_file() else 'evaluation.json'
            outcome = '执行失败' if 'failure' in r else task.get('outcome')
            rows.append(f'<tr><td><a href="candidates/{r["id"]}/{result}">{r["id"]}</a></td><td>{html.escape(str(np.round(np.array(r["translation_world_m"])*1000,3).tolist()))}</td><td>{loss}</td><td>{r.get("eligible")}</td><td>{task.get("max_mesh_bottom_clearance_mm")}</td><td>{task.get("lift_and_hold")}</td><td>{outcome}</td></tr>')
        page='''<!doctype html><meta charset="utf-8"><title>CP2-M9 Astra 抓取对齐</title><style>body{font:16px/1.6 system-ui;margin:28px;background:#f4f6f7;color:#18232c}video,img{width:100%;max-width:1600px}table{border-collapse:collapse}td,th{padding:9px;border:1px solid #bbb}button{padding:10px;margin:6px}</style><h1>CP2-M9：历史驱动的 Astra 场景对齐</h1>'''
        page+=f'<p>从左到右依次为实拍、零偏移和选定平移。两组仿真均使用 {multiplier:g} 倍工作摩擦。蓝线显示有限物理支撑范围。场景整体移动，机器人命令不变。</p>'
        page+=f'<p>选定：{selected["id"]}。抓起证据：{selected.get("task",{}).get("lift_and_hold")}；结果：{selected.get("task",{}).get("outcome")}。数值拟合改善不等于任务成功或真实参数恢复。</p>'
        for role,v in videos.items():page+=f'<h2>{role}</h2><video controls preload="metadata" src="{v["path"]}"></video>'
        page+='<p><button onclick="document.querySelectorAll(\'video\').forEach(v=>{v.currentTime=7;v.play()})">从抓取前 7s 播放</button><button onclick="document.querySelectorAll(\'video\').forEach(v=>v.pause())">暂停全部</button></p><table><tr><th>候选</th><th>绝对平移 mm</th><th>拟合损失</th><th>通过对齐门槛</th><th>最大底部离桌 mm</th><th>持续抓起</th><th>末态判断</th></tr>'+''.join(rows)+'</table>'
        page+='<p><a href="alignment_report.json">报告</a> · <a href="search_memory.json">尝试历史</a> · <a href="validation.json">锁定后的复查</a></p>'
        if sweep and sweep['attempts']:
            page += (f'<h2>摩擦补试</h2><p>固定主搜索 {sweep["source_candidate"]} 的位移。'
                     '上方视频和保留集复查仅对应主搜索。</p><ul>')
            for attempt in sweep['attempts']:
                outcome = '未通过' if attempt['rejection_reasons'] else '通过任务验收'
                page += f'<li><a href="{attempt["evaluation"]}">{attempt["multiplier"]:g} 倍</a> · {outcome}</li>'
            page += f'</ul><p>停止原因 {sweep["stop_reason"]}</p>'
        for r in history:
            p=output/'candidates'/r['id']/'cache/evidence.jpg'
            if p.exists():page+=f'<details><summary>{r["id"]} 拟合时刻对照</summary><img src="real_fit.jpg"><img src="{p.relative_to(output)}"></details>'
        (output/'index.html').write_text(page)


def image_part(path):
    return {'type':'input_image','image_url':'data:image/jpeg;base64,'+base64.b64encode(path.read_bytes()).decode()}
