"""Versioned final acceptance and canonical review; never reruns a search."""
import argparse
import html
import json
import shutil
from pathlib import Path
from ..astra_client import write_json
from ..checkpoint_contract import load_json
from ..scene_spec import require,sha256
from ..grasp_alignment.experiment import DEFAULT_OUTPUT
from .selection import select,POLICY


def refresh(root):
    assets=[{'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':sha256(p)}
            for p in sorted(root.rglob('*')) if p.is_file() and not p.is_symlink()
            and p!=root/'alignment_package.json' and p.name!='SHA256SUMS']
    selected=load_json(root/'selected_alignment.json')
    write_json(root/'alignment_package.json',{'schema_version':'ar2s.astra63.grasp_alignment.v1',
        'selection_revision':2,'selected_candidate':selected['candidate_id'],
        'loadable_scene':f'candidates/{selected["candidate_id"]}/cache/scene.mjb',
        'viewer':'index.html','historical_viewer':'selection_v1/index.html',
        'assets':assets,'report':'alignment_report.json','validation':'validation.json',
        'selection_audit':'selection_revision.json'})


def page(root,folder,history,chosen,render,historical=False):
    prefix='../' if historical else ''
    title=('历史图像拟合最优：' if historical else '已选定的稳定搬运结果：')+chosen['id']
    s='<!doctype html><meta charset="utf-8"><title>CP2-M9 · '+title+'</title><style>body{font:16px/1.6 system-ui;margin:28px;background:#f4f6f7;color:#18232c}video,img{width:100%;max-width:1600px}table{border-collapse:collapse}td,th{padding:9px;border:1px solid #bbb}button{padding:10px;margin:6px}.verdict{background:#e2eee8;padding:16px}</style>'
    s+=f'<h1>CP2-M9：{title}</h1>'
    if historical:
        s+='<p class="verdict">这是标准修正前按图像误差选出的 c009，保留作对照；当前正式结果是 <a href="../index.html">c008</a>。c009 未通过稳定夹持门槛，不能用更低的图像误差抵消。</p>'
    else:
        s+='<p class="verdict">当前结果：<strong id="selected-candidate">'+chosen['id']+'</strong>。先通过数值有效、真实对齐、稳定抓起搬运及释放后在碗内静止的门槛，再按拟合误差排序。<a href="selection_v1/index.html#entry">查看历史 c009 入碗对照</a>。</p>'
        s+='<p>已按用户对完整视频的复查修正选择标准。原模型回答、回放、搜索历史和 c009 的旧验证保留。c008 尚无单独的保留复查；不会把 c009 的分数移给它。</p>'
    multiplier = load_json(root/'experiment.json')['friction']['multiplier']
    s+=f'<p>从左到右依次为实拍、零偏移和 {chosen["id"]}。两组仿真均使用 {multiplier:g} 倍工作摩擦。彩色物体、透明碗和相机保持同一显示方法。蓝线为有限支撑范围。</p>'
    s+='<p id="video-status">正在加载视频…</p><p><button id="grasp">从抓取前 7s 播放</button><button id="entry">入碗阶段（16s，0.25×）</button><button id="settled">末态检查（19s）</button><button id="pause">暂停全部</button><button id="normal">正常速度</button></p>'
    for role,v in render['videos'].items():s+=f'<h2>{role}</h2><video controls preload="auto" data-src="{html.escape(v["path"])}"></video>'
    s+='<p>入碗本身需要接触碗壁或碗底；验收关注异常碰撞后的漂移、反弹及最终稳定性，不要求完全无接触。入碗冲击的自动阈值尚未标定，当前慢放属于显式审阅步骤。</p>'
    s+='<table><tr><th>候选</th><th>平移 mm</th><th>拟合损失</th><th>完整任务门槛</th><th>未通过原因</th></tr>'
    audit=select(history)
    for c,a in zip(history,audit['candidates']):
        s+=f'<tr><td><a href="{prefix}candidates/{c["id"]}/evaluation.json">{c["id"]}</a></td><td>{[round(x*1000,3) for x in c["translation_world_m"]]}</td><td>{c["fit_loss"]:.4f}</td><td>{"通过" if a["accepted"] else "未通过"}</td><td>{html.escape(", ".join(a["rejection_reasons"]))}</td></tr>'
    s+='</table><p><a href="alignment_report.json">结果报告</a> · <a href="validation.json">'+('c009 原保留复查' if historical else 'c008 当前验证状态')+'</a> · <a href="'+prefix+'search_memory.json">原搜索历史</a> · <a href="'+prefix+'selection_revision.json">标准变更记录</a></p>'
    for c in history:
        p=root/'candidates'/c['id']/'cache/evidence.jpg'
        if p.exists():s+=f'<details><summary>{c["id"]} 拟合时刻对照</summary><img src="{prefix}real_fit.jpg"><img src="{prefix}candidates/{c["id"]}/cache/evidence.jpg"></details>'
    s+='''<script>
const videos=()=>[...document.querySelectorAll('video')];
function seek(t,speed,play){videos().forEach(v=>{v.pause();v.playbackRate=speed;v.currentTime=t;if(play)v.play().catch(()=>{});});}
document.querySelector('#grasp').onclick=()=>seek(7,1,true);
document.querySelector('#entry').onclick=()=>seek(16,.25,true);
document.querySelector('#settled').onclick=()=>seek(19,.25,false);
document.querySelector('#pause').onclick=()=>videos().forEach(v=>v.pause());
document.querySelector('#normal').onclick=()=>videos().forEach(v=>v.playbackRate=1);
// Blob URLs support seeking even when the local HTTP server lacks Range responses.
const buttons=[...document.querySelectorAll('button')];buttons.forEach(b=>b.disabled=true);
Promise.all(videos().map(async v=>{
 const response=await fetch(v.dataset.src);if(!response.ok)throw Error('HTTP '+response.status);
 const blob=await response.blob();
 await new Promise((resolve,reject)=>{
  v.addEventListener('loadedmetadata',resolve,{once:true});v.addEventListener('error',reject,{once:true});
  v.src=URL.createObjectURL(blob);v.load();
 });
})).then(()=>{
 buttons.forEach(b=>b.disabled=false);document.querySelector('#video-status').textContent='双机位视频已就绪';
 if(location.hash==='#entry')seek(16,.25,false);
}).catch(()=>{document.querySelector('#video-status').textContent='视频加载失败，请刷新或检查视频文件。';});
</script>'''
    (folder/'index.html').write_text(s)


def publish(root):
    root=root.resolve();archive=root/'selection_v1';archive.mkdir(exist_ok=True)
    history=load_json(root/'search_history.json')['candidates'];audit=select(history)
    require(audit['status']=='accepted_task_result','No accepted task result; do not promote a diagnostic candidate')
    chosen=next(c for c in history if c['id']==audit['selected_candidate'])
    old=load_json(archive/'selected_alignment.json');old_id=old['candidate_id']
    # The historical experiment and all decision inputs remain byte-identical.
    frozen=load_json(root/'experiment.json')
    for name,digest in frozen['source_code'].items():require(sha256(archive/'source_code'/name)==digest,'Historical source snapshot mismatch: '+name)
    old_candidate=next(c for c in history if c['id']==old_id)
    example=load_json(archive/'task_example.json')
    require(example['candidate_id']==chosen['id'],'A matching pre-rendered accepted candidate is required; no silent substitute')
    rendered=load_json(root/'task_example/render.json')
    if not (archive/'original_task_example_report.json').exists():shutil.copyfile(root/'task_example/alignment_report.json',archive/'original_task_example_report.json')
    for role,v in rendered['videos'].items():
        src=root/'task_example'/v['path'];dst=root/v['path'];dst.parent.mkdir(parents=True,exist_ok=True)
        if not dst.exists() or sha256(dst)!=sha256(src):shutil.copyfile(src,dst)
    rendered={**rendered,'selected_candidate':chosen['id'],'selection_revision':2,
              'copied_existing_video_only':True,'video_sha256':{k:sha256(root/v['path']) for k,v in rendered['videos'].items()}}
    write_json(root/'render.json',rendered)
    revision={**audit,'revision':2,'previous_selected_candidate':old_id,
        'reason':'User reviewed c009 bowl-entry collision/misalignment and preferred c008; task acceptance must gate image-fit ranking.',
        'posthoc_after_user_video_review':True,'previous_holdout_already_seen':True,
        'new_model_calls':0,'new_physics_rollouts':0,'new_holdout_evaluations':0,
        'historical_search_and_observations_rewritten':False,
        'fit_observation_coverage':'Last fit images near 15s; release/entry occurs after 17s, outside the old fit-time coverage.',
        'impact_causality':'User reports entry collision/misalignment. Whole-hold COM drift supports task rejection but does not by itself prove a specific collision caused it.',
        'inputs':{'search_history_sha256':sha256(root/'search_history.json'),
                  'original_selected_sha256':sha256(archive/'selected_alignment.json')},
        'source_code':{p.name:sha256(p) for p in Path(__file__).parent.glob('*.py')}}
    write_json(root/'selection_revision.json',revision)
    write_json(root/'selection_policy.json',POLICY)
    write_json(root/'release_review.json',{'selected_candidate':chosen['id'],'window_s':[16.,20.475],
        'source':'user_video_review','selected_visual_acceptance':True,
        'user_observation':'c008 was preferred; c009 bowl-entry collision appeared less aligned.',
        'automatic_impact_threshold_calibrated':False,'new_physics_polish_performed':False})
    write_json(root/'selected_alignment.json',{'candidate_id':chosen['id'],'translation_world_m':chosen['translation_world_m'],
        'selection_revision':2,'selection_rule':POLICY['id'],'status':audit['status'],
        'posthoc_selection':True,'locked_before_validation':False,'previous_selection':'selection_v1/selected_alignment.json'})
    report=load_json(archive/'alignment_report.json')
    report.update(selected_candidate=chosen['id'],selected_translation_mm=[x*1000 for x in chosen['translation_world_m']],
        fit_loss_after=chosen['fit_loss'],selected_task=chosen['task'],task_success_demonstrated=True,
        selection_revision=2,selection_policy=POLICY['id'],previous_selected_candidate=old_id,
        selection_status=audit['status'],selection_revision_record='selection_revision.json',
        posthoc_user_review=True,selected_candidate_holdout_status='not_evaluated')
    write_json(root/'alignment_report.json',report)
    write_json(root/'validation.json',{'selected_candidate':chosen['id'],'selection_revision':2,'status':'not_evaluated',
        'summary':None,'reason':'Selection standard changed after user video review; c009 historical validation cannot be attributed to c008.',
        'historical_validation':{'candidate_id':old_id,'path':'selection_v1/validation.json'},
        'new_holdout_evaluations':0,'independent_validation_claimed':False})
    write_json(root/'task_example.json',{'candidate_id':chosen['id'],'role':'canonical_selected_result_alias',
        'historical_fit_winner':old_id,'canonical_viewer':'index.html','selection_revision':2})
    write_json(root/'task_example/alignment_report.json',{'candidate_id':chosen['id'],'role':'alias','canonical_report':'../alignment_report.json','selection_revision':2})
    page(root,root,history,chosen,rendered)
    page(root,archive,history,old_candidate,load_json(archive/'render.json'),historical=True)
    (root/'task_example/index.html').write_text('<!doctype html><meta charset="utf-8"><title>CP2-M9 · 当前结果</title><p>c008 已成为正式结果。<a href="../index.html">打开结果页面</a></p><script>location.replace("../index.html"+location.hash)</script>')
    refresh(root)
    print(json.dumps({'selected_candidate':chosen['id'],'previous':old_id,'status':audit['status'],'new_physics_rollouts':0,'new_model_calls':0},ensure_ascii=False))


def main():
    parser=argparse.ArgumentParser(description='Post-search task acceptance and result publication')
    parser.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
    parser.add_argument('--refresh-manifest',action='store_true')
    args=parser.parse_args()
    if args.refresh_manifest:refresh(args.output.resolve())
    else:publish(args.output)
