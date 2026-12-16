"""Persist before execution, retain failure budgets, select without validation leakage."""
import json
import requests
from pathlib import Path
import numpy as np
from ..astra_client import write_json
from ..checkpoint_contract import load_json
from ..parameter_identification.scoring import score
from ..scene_spec import sha256,require
from .experiment import Experiment,CONFIG,DEFAULT_OUTPUT,arrays
from .executor import execute,model_for
from .evaluator import evaluate
from .proposer import best,memory,propose,validate
from .review import Review
from ..grasp_alignment_review.selection import rank,select,accepted


def run(output=DEFAULT_OUTPUT):
    output=output.resolve();exp=Experiment();exp.freeze(output)
    (output/'candidates').mkdir(exist_ok=True)
    history_path=output/'search_history.json';state=load_json(history_path) if history_path.exists() else {'candidates':[],'attempts':[],'calls':0,'stale':0}
    history=state['candidates'];attempts=state['attempts']
    def save():write_json(history_path,state)
    def candidate(cid,delta,proposal=None,reuse=False):
        folder=output/'candidates'/cid;folder.mkdir(exist_ok=True)
        write_json(folder/'proposal.json',proposal or {'decision':'zero_baseline','translation_world_m':[0,0,0]})
        write_json(folder/'status.json',{'status':'running','translation_world_m':list(delta)})
        try:
            # Completed result can be recovered after interruption without repeating physical run.
            if (folder/'evaluation.json').exists():ev=load_json(folder/'evaluation.json')
            elif (folder/'execution.json').exists():
                model,payload,physics=model_for(exp,delta)
                result=(model,payload,physics,load_json(folder/'execution.json'),arrays(folder/'cache/states.npz'),arrays(folder/'cache/contacts.npz'),load_json(folder/'catalogue.json'))
                ev=evaluate(exp,folder,delta,result)
            elif (folder/'cache/states.npz').exists():raise RuntimeError('Interrupted physical run retained; no implicit retry')
            else:ev=evaluate(exp,folder,delta,execute(exp,folder,delta,reuse))
            ev['proposal']=proposal;write_json(folder/'status.json',{'status':'evaluated'})
        except Exception as e:
            ev={'id':cid,'translation_world_m':list(delta),'valid':False,'eligible':False,'fit_loss':None,'failure':str(e),'proposal':proposal}
            write_json(folder/'failure.json',ev);write_json(folder/'status.json',{'status':'failed'})
            print('M9 candidate failed:',cid,str(e),flush=True)
        history.append(ev);save();return ev
    if state.get('pending'):
        pending=state['pending']
        if not any(r['id']==pending['id'] for r in history):candidate(pending['id'],pending['delta'],pending['proposal'])
        state.pop('pending');save()
    if not history:candidate('c000',np.zeros(3),reuse=True)
    review=Review(exp)
    if not (output/'selected_alignment.json').exists():
        while len(history)<CONFIG['max_configurations'] and state['calls']<CONFIG['max_model_calls'] and state['stale']<CONFIG['patience']:
            i=state['calls'];previous=rank(best(history))
            print(f'M9 Astra call {i+1}, best={best(history)["id"]}, rank={previous}',flush=True)
            try:
                p=propose(exp,review,output,history,attempts,i)
                delta=validate(p,history)
            except (ValueError,RuntimeError,requests.RequestException) as e:
                attempts.append({'call':i,'status':'rejected_or_call_failed','reason':str(e)})
                state['calls']+=1;save();continue
            state['calls']+=1
            if p['decision']=='stop':attempts.append({'call':i,'status':'stop','proposal':p});state['stop_reason']='astra_stop';save();break
            cid=f'c{len(history):03d}';attempts.append({'call':i,'status':'accepted','candidate':cid,'proposal':p});state['pending']={'id':cid,'delta':delta.tolist(),'proposal':p};save()
            ev=candidate(cid,delta.tolist(),p)
            state.pop('pending')
            if ev.get('valid'):
                state['stale']=0 if rank(best(history))<previous else state['stale']+1
            save()
            print('M9 result',cid, 'fit=',ev.get('fit_loss'),'task=',ev.get('task'),flush=True)
        chosen=best(history)
        state.setdefault('stop_reason','no_improvement_patience' if state['stale']>=CONFIG['patience'] else 'budget_exhausted');save()
        write_json(output/'selected_alignment.json',{'candidate_id':chosen['id'],'translation_world_m':chosen['translation_world_m'],'locked_before_validation':True,'selection_rule':CONFIG['selection_policy'],'status':select(history)['status'],'stop_reason':state['stop_reason']})
    selected=load_json(output/'selected_alignment.json');chosen=next(r for r in history if r['id']==selected['candidate_id'])
    if not (output/'validation.json').exists():
        folder=output/'candidates'/chosen['id'];states=arrays(folder/'cache/states.npz');cat=load_json(folder/'catalogue.json')
        held=[r for r in exp.observations if r['split']=='holdout'];validation=score(states,cat,exp.payload['cameras'],exp.features,held,exp.m8config)
        validation['policy']=CONFIG['validation'];validation['selected_candidate']=chosen['id'];write_json(output/'validation.json',validation)
    write_json(output/'search_memory.json',memory(history,attempts,state['calls']))
    report={'selected_candidate':chosen['id'],'selected_translation_mm':(np.array(chosen['translation_world_m'])*1000).tolist(),
            'fit_loss_before':history[0]['fit_loss'],'fit_loss_after':chosen['fit_loss'],'selected_task':chosen.get('task'),
            'physics_attempts':len(history)-1,'zero_reused':True,'proposal_attempts':state['calls'],'model_calls':len(list((output/'calls').glob('*/response.json'))),'stop_reason':state['stop_reason'],
            'configurations':len(history),'history_adaptation_used':True,'history_benefit_comparatively_validated':False,
            'selection_policy':CONFIG['selection_policy'],'selection_status':select(history)['status'],'task_success_demonstrated':accepted(chosen),
            'limitations':['Only whole-scene translation under fixed .75 friction; no hardware/control correction.','Real annotations and same-episode validation reused from M8; not independent truth.','Surface sweep and extra-view actions deferred.']}
    write_json(output/'alignment_report.json',report)
    for r in history:
        if r.get('valid'):review.sheet(output/'candidates'/r['id'],r['translation_world_m'])
    review.real_sheet(output)
    if not (output/'render.json').exists():review.publish(output,history,chosen)
    assets=[{'path':str(p.relative_to(output)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(output.rglob('*')) if p.is_file() and p.name!='alignment_package.json']
    write_json(output/'alignment_package.json',{'schema_version':'ar2s.astra63.grasp_alignment.v1','selected_candidate':chosen['id'],'loadable_scene':f'candidates/{chosen["id"]}/cache/scene.mjb','viewer':'index.html','assets':assets,'report':'alignment_report.json'})
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    return report
