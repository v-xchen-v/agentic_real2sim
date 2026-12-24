"""Astra proposes bounded numeric translations from persisted, fit-only history."""
import json
import numpy as np
from ..astra_client import request_json,write_json
from ..scene_spec import require,sha256
from .experiment import CONFIG
from .review import image_part
from ..grasp_alignment_review.selection import best

PROMPT='''You are proposing the next experiment in a fixed-command robot replay. Goal: reproduce the real action lifting the beverage can into the transparent bowl. You may ONLY translate can+bowl+finite support together in WORLD xyz. Units of your incremental delta are MILLIMETRES, relative to an evaluated parent. Robot commands/base, geometry, controller, cameras and pad friction x{multiplier:g} (M8 {id}) are fixed. Every candidate starts at t0 and runs the entire 20.475s.
Use ALL historical attempts, their hypotheses, actual changes, and current best; newest need not be best. You may branch from any valid evaluated parent. Explain testable hypotheses briefly, compare expectations to measured results, and shrink/change directions when warranted. Contact is not grasp; tipping is not lift. Actual driver angles and pad-box projected gaps are NOT real calibrated aperture; real normalized gripper observations are not mm. Distinguish shell contacts from pads, left/right hands from inner/outer surfaces.
Selection first requires numerical validity and precontact can/static bowl median residual <=20px, then sustained stable lift/hold and released settled placement inside the bowl; only among accepted task candidates minimize FIT-only can keypoint Huber loss. Until any task candidate passes, the best image-fit candidate is diagnostic guidance only. Real alignment remains mandatory. Fit observations stop near 15s and do not directly score entry after 17s; inspect full physical task evidence and flag impact/rebound uncertainty. Do not invent a successful result, change scores/friction/control, or treat a failed last candidate as best. All fit observations and fixed-frame real/sim sheets are provided; no held-out observations. Sheets columns are the same seven capture times; rows ext1/ext2. Cyan outline is moved finite support; static background remains fixed. World coordinate values and contact points are in supplied diagnostics, do not infer image-right equals world+x.
Max per-axis delta 10mm, max absolute per-axis translation 50mm. Do not repeat evaluated/rejected coordinates. 10 configurations including zero; 12 calls; stop after 3 executed valid configurations without improvement in this task-first ranking. You may stop early if translation cannot solve the evidence. Extra simulated views are unavailable in this initial implementation. Return JSON with an explicit valid parent even when stopping (zero delta then). hypothesis/expected_observable_change/trial_purpose must be brief verifiable statements, not private reasoning traces. evidence_refs refer to candidate IDs or labelled fit times. comparison_candidate_ids must exist. No code.
'''


def schema():
    p={k:{'type':'string'} for k in ('decision','parent_candidate_id','hypothesis','expected_observable_change','trial_purpose','reasoning','uncertainties')}
    p['decision']={'type':'string','enum':['propose','stop']}
    p['delta_world_mm']={'type':'array','items':{'type':'number'},'minItems':3,'maxItems':3}
    for k in ('comparison_candidate_ids','evidence_refs'):p[k]={'type':'array','items':{'type':'string'}}
    return {'type':'object','properties':p,'required':list(p),'additionalProperties':False}


def memory(history,attempts,calls):
    winner=best(history);lookup={r['id']:r for r in history};rows=[]
    for r in history:
        row=dict(r);parent=(r.get('proposal') or {}).get('parent_candidate_id','c000')
        if r.get('fit_loss') is not None:
            row['loss_differences']={label:r['fit_loss']-lookup[cid]['fit_loss'] for label,cid in [('zero','c000'),('best',winner['id']),('parent',parent)] if cid in lookup and lookup[cid].get('fit_loss') is not None}
        rows.append(row)
    return {'current_best':winner['id'],'latest':history[-1]['id'],'candidates':rows,'attempts':attempts,
            'remaining_configuration_budget':CONFIG['max_configurations']-len(history),
            'remaining_model_calls':CONFIG['max_model_calls']-calls,'facts_vs_hypotheses':'Numeric evaluations are program facts; proposal explanations are hypotheses.',
            'holdout_visible':False}


def validate(proposal,history):
    ids={r['id']:r for r in history};parent=proposal['parent_candidate_id']
    require(parent in ids and ids[parent].get('valid'),'Parent must be a valid evaluated candidate')
    require(all(i in ids for i in proposal['comparison_candidate_ids']),'Unknown comparison candidate')
    d=np.asarray(proposal['delta_world_mm'],float)
    require(d.shape==(3,) and np.isfinite(d).all() and (abs(d)<=CONFIG['step_limit_mm']+1e-10).all(),'Increment exceeds bound')
    absolute=np.asarray(ids[parent]['translation_world_m'])+d/1000
    require((abs(absolute)<=CONFIG['abs_limit_mm']/1000+1e-12).all(),'Absolute translation exceeds bound')
    if proposal['decision']=='propose':
        require(not any(np.allclose(absolute,r['translation_world_m'],rtol=0,atol=1e-12) for r in history),'Duplicate candidate')
    else:require(proposal['decision']=='stop','Unsupported decision')
    return absolute


def propose(exp,review,output,history,attempts,call_index):
    folder=output/'calls'/f'{call_index:03d}';folder.mkdir(parents=True,exist_ok=True)
    saved=folder/'proposal.json'
    if saved.exists():return json.loads(saved.read_text())
    mem=memory(history,attempts,call_index)
    write_json(output/'search_memory.json',mem);write_json(folder/'memory.json',mem)
    images=[review.real_sheet(output)]
    selected=list(dict.fromkeys(['c000',best(history)['id'],history[-1]['id']]))
    for cid in selected:
        r=next(r for r in history if r['id']==cid)
        if r.get('valid'):images.append(review.sheet(output/'candidates'/cid,r['translation_world_m']))
    write_json(folder/'images.json',[{'path':str(p.relative_to(output)),'sha256':sha256(p)} for p in images])
    prompt = PROMPT.format(**exp.working_friction)
    content=[{'type':'input_text','text':prompt+'\nFrozen configuration:\n'+json.dumps(CONFIG)+'\nHistory:\n'+json.dumps(mem,ensure_ascii=False)+'\nReal fit observations:\n'+json.dumps(exp.fit,ensure_ascii=False)}]
    for p in images:content.extend([{'type':'input_text','text':str(p.relative_to(output))},image_part(p)])
    # Persisted successful response is recoverable even if interrupted before proposal write.
    response=folder/'response.json'
    if response.exists():
        old=json.loads(response.read_text());require(old.get('success'),'Previous failed call is consumed; record failure before continuing')
        reply=json.loads(old['text'])
    else:
        reply=request_json(base_url=CONFIG['base_url'],model=CONFIG['model'],content=content,schema=schema(),output=folder,timeout=600,max_output_tokens=CONFIG['max_output_tokens'],schema_name='cp2_m9_translation')
    write_json(saved,reply);return reply
