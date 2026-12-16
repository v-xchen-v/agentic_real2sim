"""Compare identical times: real / frozen baseline / separately simulated candidate."""
import json
from pathlib import Path
import cv2
import mujoco
import numpy as np
from ..astra_client import write_json
from ..checkpoint_contract import load_json,local_file
from ..replay_inputs import check_reference
from ..replay_review.bundle import sources
from ..replay_review.page import write_page
from ..replay_review.render import Encoder,check_video,set_recorded_state
from ..static_background.fine_masks.bundle import validate as validate_background
from ..static_background.model import make_model,set_background_mode,scene_options,hide_support
from ..scene_spec import require
from .bundle import arrays


def render(identification_path,background_path,output,progress=print):
    root=identification_path.parent;manifest=load_json(identification_path);report=load_json(root/'identification_report.json')
    background=validate_background(background_path)
    coarse=check_reference(background['sources']['coarse_background'],background_path.parent)
    colored_path=check_reference(load_json(coarse)['sources']['colored_review'],coarse.parent)
    run_path=check_reference(manifest['sources']['baseline_run'],root)
    run,ex,diag,scene,payload,replay,original,physics,paths,forbidden=sources(run_path)
    chosen=next(c for c in report['candidates'] if c['id']==report['selection']['display_candidate'])
    states=arrays(root/chosen['artifacts']/'cache/states.npz');catalogue=load_json(root/chosen['artifacts']/'catalogue.json')
    timeline=load_json(background_path.parent/'timeline.json');events=load_json(background_path.parent/'events.json');traces=load_json(background_path.parent/'evidence_traces.json')
    output.mkdir(parents=True,exist_ok=True);require(not (output/'render.json').exists(),'Review already exists')
    (output/'videos').mkdir(exist_ok=True);(output/'stills').mkdir(exist_ok=True)
    # Model uses M7's frozen visual meshes and original physical layout. Candidate friction
    # is immaterial to positional rendering; recorded object/TCP poses are checked each frame.
    model,invariants=make_model(local_file(paths['sim_scene'].parent,scene['scene']),colored_path.parent/'visual',load_json(colored_path.parent/'appearance.json'),background_path.parent,payload['cameras'])
    data=mujoco.MjData(model);videos={};stills=[];background_render=load_json(background_path.parent/'render.json')
    selected={min(range(len(timeline['frames'])),key=lambda i:abs(timeline['frames'][i]['review_time_s']-t)) for t in (0,7.8,8.4,9,10,15,20.475)}
    for role,cam in payload['cameras'].items():
        source=background_path.parent/background_render['variants']['filled'][role]['path'];decoder=cv2.VideoCapture(str(source));require(decoder.isOpened(),'Cannot decode baseline review')
        set_background_mode(model,role,'filled');options=scene_options(role,payload['cameras']);width,height=cam['eye_size'];destination=output/'videos'/f'{role}_real_baseline_candidate.mp4';encoder=Encoder(destination,1920,424,30,18)
        try:
            with mujoco.Renderer(model,height,width) as renderer:
                for frame in timeline['frames']:
                    ok,base=decoder.read();require(ok and base.shape==(424,1280,3),'Baseline video/timeline mismatch')
                    set_recorded_state(model,data,states,frame['state_index'],catalogue['objects']);renderer.update_scene(data,camera=role,scene_option=options);hide_support(renderer.scene,model,model.body(physics['support']['object_id']).id)
                    sim=cv2.resize(cv2.cvtColor(renderer.render(),cv2.COLOR_RGB2BGR),(640,360),interpolation=cv2.INTER_AREA)
                    image=np.full((424,1920,3),24,np.uint8);image[64:,:1280]=base[64:];image[64:,1280:]=sim
                    for j,label in enumerate((f'REAL {role}', 'BASELINE pad friction x1',f'CANDIDATE pad friction x{chosen["multiplier"]:g}')):
                        cv2.putText(image,label,(j*640+12,23),cv2.FONT_HERSHEY_SIMPLEX,.6,(230,230,230),1,cv2.LINE_AA)
                        cv2.putText(image,f't={frame["sim_time_s"]:.4f}s | {report["status"]}',(j*640+12,48),cv2.FONT_HERSHEY_SIMPLEX,.43,(230,230,230),1,cv2.LINE_AA)
                    encoder.write(image)
                    if frame['frame_index'] in selected:
                        p=output/'stills'/f'{role}_{frame["frame_index"]:06d}.png';require(cv2.imwrite(str(p),image),'Cannot save comparison still')
                        stills.append({'camera':role,'frame_index':frame['frame_index'],'review_time_s':frame['review_time_s'],'path':str(p.relative_to(output))})
                    if progress and frame['frame_index']%150==0:progress(f'M8 comparison {role}: {frame["frame_index"]+1}/616')
                require(not decoder.read()[0],'Extra baseline frames')
        finally:decoder.release();encoder.close()
        videos[role]={'path':str(destination.relative_to(output)),'poster':f'stills/{role}_000000.png','probe':check_video(destination,616,1920,424,30)}
    metadata={'videos':videos,'stills':stills,'display_candidate':chosen['id'],'physics_steps':0,'rendered_candidate_frames':1232,
              'baseline_panel':'Copied and decoded frozen M7 fine-mask composite at the same frame; includes its H264 compression.',
              'candidate_panel':'Fresh MuJoCo render of separately simulated saved states, same visual geometry/cameras/background.',
              'state_validation':'Recorded object/TCP poses checked; no mj_step during rendering.'}
    for name,value in [('render',metadata),('timeline',timeline),('events',events),('evidence_traces',traces),('render_invariants',invariants)]:write_json(output/(name+'.json'),value)
    write_review_page(output,timeline,events,traces,metadata,run,report)
    return metadata


def panel(report):
    selection=report['selection'];s='<section class="card"><h2>M8：垫片摩擦的有边界试验</h2>'
    s+=f'<p>状态：<strong>{report["status"]}</strong>。视频从左到右为 real / 原基线 / {selection["display_candidate"]}。参数按拟合集选取，保留观测只作验证；显示候选不等于已辨识的真实摩擦。</p>'
    s+='<p>下方事件按钮沿用原基线时间。背景复用M7，仅用于显示；模型标注、质量、几何和控制仍有不确定性。</p><table><tr><th>倍率</th><th>拟合损失</th><th>保留损失</th><th>仿真结果</th><th>双侧受力最长</th><th>双侧受力且滑动</th></tr>'
    for c in report['candidates']:
        def fmt(x):return '无有效观测' if x is None else f'{x:.3f}'
        d=c['contact_summary'];s+=f'<tr><td><a href="{c["artifacts"]}/score.json">{c["multiplier"]:g}</a></td><td>{fmt(c["score"]["fit"]["loss"])}</td><td>{fmt(c["score"]["holdout"]["loss"])}</td><td>{c["task_outcome"]}</td><td>{d.get("longest_bilateral_positive_contact_s",0):.3f}s</td><td>{d.get("longest_bilateral_with_sliding_s",0):.3f}s</td></tr>'
    s+='</table><p><a href="identification_report.json">辨识报告</a> · <a href="baseline_contact_diagnosis.json">接触面滑动与有效摩擦</a> · <a href="real_motion.json">真实观测与事件区间</a> · <a href="observations.html">原图上的测量点</a> · <a href="README.md">方法和限制</a></p></section>'
    return s


def observation_page(root):
    data=load_json(root/'real_motion.json');(root/'observation_overlays').mkdir(exist_ok=True)
    cards=[]
    for observation in data['observations']:
        role=observation['camera'];i=observation['time_index'];folder=root/observation['evidence_directory'];p=folder/'images'/f'{i:02d}_full.jpg';image=cv2.imread(str(p));require(image is not None,'Missing real evidence')
        for name,color in [('can_top',(0,255,255)),('can_bottom',(0,180,255)),('bowl_opening',(255,255,0))]:
            value=observation[name]
            if value['xy'] is not None:
                x,y=np.rint(value['xy']).astype(int);cv2.circle(image,(x,y),max(3,round(value['sigma_px'])),color,2);cv2.drawMarker(image,(x,y),color,cv2.MARKER_CROSS,12,2)
        out=root/'observation_overlays'/f'{role}_{i:02d}.jpg';require(cv2.imwrite(str(out),image,[cv2.IMWRITE_JPEG_QUALITY,92]),'Cannot write point overlay')
        cards.append(f'<figure><a href="observation_overlays/{out.name}" target="_blank"><img loading="lazy" src="observation_overlays/{out.name}"></a><figcaption>{role} · 原帧{observation["frame_index"]} · {observation["capture_time_s"]:.3f}s · {observation["split"]} · {observation["can_state"]}</figcaption></figure>')
    (root/'observations.html').write_text('<!doctype html><meta charset="utf-8"><title>M8真实观测</title><style>body{font:16px/1.6 system-ui;margin:30px;background:#f4f6f7}.grid{display:grid;grid-template-columns:repeat(2,1fr);gap:20px}figure{margin:0}img{width:100%}</style><h1>真实视频上的模型测量候选</h1><p><a href="index.html">返回对比</a> · 黄色：罐顶中心；橙色：罐底中心；青色：碗口中心。圆半径为模型声明的像素不确定性；遮挡点不绘制。不是独立真值。</p><div class="grid">'+''.join(cards)+'</div>')


def write_review_page(output,timeline,events,traces,metadata,run,report):
    """Keep inherited controls while clearly separating M8 conclusions from baseline facts."""
    write_page(output,timeline,events,traces,metadata,run)
    p=output/'index.html';s=p.read_text()
    s=s.replace('href="replay_review.json"','href="identification.json"').replace('href="config.json">诊断条件','href="config.json">冻结实验条件')
    s=s.replace('<title>CP2 · 首次回放对照</title>','<title>CP2-M8 · 摩擦辨识对照</title>')
    s=s.replace('AGENTIC REAL2SIM · CP2 · M6','AGENTIC REAL2SIM · CP2 · M8')
    s=s.replace("$('headline').textContent='首次回放：'+outcomes[D.events.task_outcome];", "$('headline').textContent='摩擦辨识：实拍 / 原基线 / 独立候选';")
    verdict=f'状态：{report["status"]}。拟合选取 {report["selection"]["selected_multiplier"]:g} 倍；近等价网格点 {report["selection"]["near_optimal_grid_multipliers"]}。像素误差改善不等于复现抓取，也不等于测得真实摩擦。'
    old="$('verdict').textContent=(D.events.baseline_complete?'声明区间完整运行。':'本次仅有部分有效运行记录。')+' 任务判断来自保存的仿真几何、接触和运动证据；真实事件尚未独立标注。';"
    require(old in s,'Baseline viewer verdict changed')
    s=s.replace(old,"$('verdict').textContent="+json.dumps(verdict,ensure_ascii=False)+';')
    s=s.replace('同一次 M5 基线，原始场景与物理参数。左侧为真实左眼视频，右侧为保存的物理状态渲染；切换机位时保持同一时间位置。',
                '左侧为实拍，中间为原 M5 基线，右侧为单独执行的摩擦候选。显示同一时刻；切换机位时保持时间位置。')
    s=s.replace('<div class="summary" id="stats"></div>', '<h2>原基线摘要</h2><div class="summary" id="stats"></div>'+panel(report))
    s=s.replace('<h2>结果与诊断边界</h2>','<h2>原基线诊断（候选结果见 M8 表）</h2>')
    s=s.replace('本次没有根据结果调参。','原 M5 基线没有调参；M8 的独立摩擦试验见上表。')
    s=s.replace('左右画面预合成为同一个视频','三幅画面预合成为同一个视频')
    s=s.replace('<h2>事件跳转</h2>','<h2>原基线事件跳转</h2>')
    s=s.replace('<h2>为什么原点升高不等于抓住？</h2>','<h2>原基线曲线：原点升高不等于抓住</h2>')
    p.write_text(s)
