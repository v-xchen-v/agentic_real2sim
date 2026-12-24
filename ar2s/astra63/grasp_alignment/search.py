"""Persist before execution, retain failure budgets, select without validation leakage."""
import json
import math
from zipfile import BadZipFile

import requests
import numpy as np
from ..astra_client import write_json
from ..checkpoint_contract import load_json
from ..parameter_identification.scoring import score
from ..scene_spec import sha256,require
from .experiment import Experiment,CONFIG,DEFAULT_OUTPUT,arrays
from .executor import execute,model_for
from .evaluator import check_evidence, evaluate
from .proposer import best,memory,propose,validate
from .review import Review
from ..grasp_alignment_review.selection import rank,select,accepted


def _read_record(path):
    try:
        record = load_json(path)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read {path}: {exc}") from exc
    require(isinstance(record, dict), f"{path}: expected a JSON object")
    return record


def _read_cache(path):
    try:
        return arrays(path)
    except (OSError, ValueError, EOFError, BadZipFile) as exc:
        raise ValueError(f"Cannot read {path}: {exc}") from exc


def _is_translation(value):
    return (isinstance(value, list) and len(value) == 3
            and all(type(v) in (int, float) and math.isfinite(v) for v in value))


def _check_translation(record, cid, delta, source):
    actual = record.get('translation_world_m')
    require(_is_translation(actual) and np.allclose(actual, delta, rtol=0, atol=1e-12),
            f"{source}: translation_world_m differs from {cid}")


def _check_evaluation(ev, cid, delta, source):
    require(ev.get('id') == cid, f"{source}: expected candidate id {cid}")
    _check_translation(ev, cid, delta, source)
    check_evidence(ev, source)


def _saved_result(folder, delta, recorded, history_path):
    """Read any completed outcome before writing status or starting another trial."""
    cid = folder.name
    if recorded is not None:
        _check_evaluation(recorded, cid, delta, f"{history_path} {cid}")
    saved = folder / 'evaluation.json'
    failure = folder / 'failure.json'
    if failure.exists():
        require(not saved.exists(), f"{folder}: both evaluation.json and failure.json exist")
        saved = failure
    if not saved.exists():
        require(recorded is None, f"{saved}: missing saved outcome for {cid} in search history")
        return None
    ev = _read_record(saved)
    _check_evaluation(ev, cid, delta, saved)
    if saved == failure:
        require(not ev['valid'] and isinstance(ev.get('failure'), str), f"{saved}: invalid failure")
    if recorded is not None:
        require(all(ev[k] == recorded[k] for k in ('valid', 'eligible', 'fit_loss'))
                and accepted(ev) == accepted(recorded),
                f"{saved}: ranking conflicts with search history {history_path}")
        return recorded
    return ev


def _check_saved_parameters(exp, folder, delta):
    path = folder / 'override.json'
    saved = _read_record(path)
    _check_translation(saved, folder.name, delta, path)
    require(saved.get('friction') == exp.override,
            f"{path}: saved friction differs from the M8 working candidate")
    if folder.name == 'c000':
        for key in ('states', 'contacts'):
            cache = folder / 'cache' / f'{key}.npz'
            require(cache.is_file() and sha256(cache) == exp.working[key]['sha256'],
                    f"{cache}: zero cache differs from the M8 working candidate")


def run(output=DEFAULT_OUTPUT, *, m8=None, inputs=None, friction_sweep=0):
    output = output.resolve()
    if m8 is not None:
        require(not output.is_relative_to(m8.resolve()) and not output.is_relative_to(DEFAULT_OUTPUT.parent),
                'Use a search output outside the M8 input and frozen sample')
    exp = Experiment(m8=m8, output=output, inputs=inputs, friction_sweep=friction_sweep)

    history_path = output / 'search_history.json'
    # A dangling link is a failed resume, even though exists() returns False.
    if history_path.is_symlink():
        require(history_path.is_file() and history_path.resolve().is_relative_to(output),
                f'{history_path}: link must point to a file inside this search directory')
    state = _read_record(history_path) if history_path.exists() else dict(candidates=[], attempts=[], calls=0, stale=0)
    for key in ('calls', 'stale'):
        require(type(state.get(key)) is int and state[key] >= 0, f"{history_path}: invalid {key}")
    for key in ('candidates', 'attempts'):
        require(isinstance(state.get(key), list) and all(isinstance(row, dict) for row in state[key]),
                f"{history_path}: invalid {key}")
    history = state['candidates']
    attempts = state['attempts']
    # The pending candidate is checked against its proposal by settle_pending below.
    pending = state.get('pending')
    for row in history:
        if isinstance(pending, dict) and row.get('id') == pending.get('id'):
            continue
        folder = output / 'candidates' / row['id']
        _saved_result(folder, row['translation_world_m'], row, history_path)
        if row.get('valid'):  # Even a non-winning valid row can be a proposal parent.
            _check_saved_parameters(exp, folder, row['translation_world_m'])

    def save():
        write_json(history_path, state)

    def candidate(cid, delta, proposal=None, reuse=False, recorded=None):
        folder = output / 'candidates' / cid
        ev = _saved_result(folder, delta, recorded, history_path)
        if ev is not None and not (folder / 'failure.json').exists():
            _check_saved_parameters(exp, folder, delta)
        if recorded is not None:
            return ev
        if ev is not None and (folder / 'failure.json').exists():
            write_json(folder / 'status.json', {'status': 'failed'})
            return ev

        execution_path = folder / 'execution.json'
        states_path = folder / 'cache/states.npz'
        if ev is None and execution_path.exists():
            execution = _read_record(execution_path)
            _check_saved_parameters(exp, folder, delta)
            catalogue = _read_record(folder / 'catalogue.json')
            states = _read_cache(states_path)
            contacts = _read_cache(folder / 'cache/contacts.npz')
            model, payload, physics = model_for(exp, delta)
            ev = evaluate(exp, folder, delta, (model, payload, physics, execution, states, contacts, catalogue))

        interrupted = ev is None and states_path.exists()
        if interrupted:
            # A readable partial run consumes its slot. A broken archive needs inspection.
            _read_cache(states_path)
        folder.mkdir(exist_ok=True)
        write_json(folder / 'proposal.json', proposal or {'decision': 'zero_baseline', 'translation_world_m': [0, 0, 0]})
        if ev is None:
            write_json(folder / 'status.json', {'status': 'running', 'translation_world_m': list(delta)})
            try:
                if interrupted:
                    raise RuntimeError('Interrupted physical run retained; no implicit retry')
                ev = evaluate(exp, folder, delta, execute(exp, folder, delta, reuse))
            except (OSError, json.JSONDecodeError):
                raise
            except Exception as exc:
                ev = {'id': cid, 'translation_world_m': list(delta), 'valid': False, 'eligible': False,
                      'fit_loss': None, 'failure': str(exc), 'proposal': proposal}
                write_json(folder / 'failure.json', ev)
                write_json(folder / 'status.json', {'status': 'failed'})
                print('M9 candidate failed:', cid, str(exc), flush=True)
                return ev
        ev['proposal'] = proposal
        write_json(folder / 'status.json', {'status': 'evaluated'})
        return ev

    def settle_pending(*, recovering=False):
        pending = state['pending']
        require(isinstance(pending, dict) and isinstance(pending.get('id'), str)
                and _is_translation(pending.get('delta')) and isinstance(pending.get('proposal'), dict),
                f"{history_path}: invalid pending record")
        cid = pending['id']
        # Older histories can contain the row while its patience update is still pending.
        rows = [row for row in history if row['id'] == cid]
        require(len(rows) <= 1, f"{history_path}: duplicate candidate {cid}")
        prior = history[:-1] if rows else history.copy()
        require(prior and cid == f'c{len(prior):03d}' and (not rows or history[-1]['id'] == cid),
                f"{history_path}: inconsistent pending id {cid}")
        if recovering:
            # Reconstruct the accepted absolute translation using only the pre-candidate history.
            try:
                require(pending['proposal'].get('decision') == 'propose', 'expected a proposal')
                expected = validate(pending['proposal'], prior)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{history_path}: invalid pending proposal for {cid}: {exc}") from exc
            require(np.allclose(pending['delta'], expected, rtol=0, atol=1e-12),
                    f"{history_path}: pending delta differs from proposal for {cid}")
        ev = candidate(cid, pending['delta'], pending['proposal'], recorded=rows[0] if rows else None)
        if not rows:
            history.append(ev)
        if ev.get('valid'):
            improved = rank(best(history)) < rank(best(prior))
            state['stale'] = 0 if improved else state['stale'] + 1
        del state['pending']
        save()
        return ev

    # A stop is saved before selection. A restart in that gap must not spend another call.
    resuming_stop = state.get('stop_reason') == 'astra_stop'
    if resuming_stop:
        require(history and 'pending' not in state and attempts and attempts[-1].get('status') == 'stop',
                f"{history_path}: inconsistent astra_stop record")
    (output/'candidates').mkdir(exist_ok=True)
    if 'pending' in state:
        settle_pending(recovering=True)
    if not history:
        history.append(candidate('c000', np.zeros(3), reuse=True))
        save()
    review=Review(exp)
    if not (output/'selected_alignment.json').exists():
        while (not resuming_stop and len(history) < CONFIG['max_configurations']
               and state['calls'] < CONFIG['max_model_calls'] and state['stale'] < CONFIG['patience']):
            i = state['calls']
            current = best(history)
            print(f'M9 Astra call {i+1}, best={current["id"]}, rank={rank(current)}',flush=True)
            try:
                p=propose(exp,review,output,history,attempts,i)
                delta=validate(p,history)
            except (ValueError,RuntimeError,requests.RequestException) as e:
                attempts.append({'call':i,'status':'rejected_or_call_failed','reason':str(e)})
                state['calls']+=1;save();continue
            state['calls']+=1
            if p['decision'] == 'stop':
                attempts.append({'call': i, 'status': 'stop', 'proposal': p})
                state['stop_reason'] = 'astra_stop'
                save()
                break
            cid = f'c{len(history):03d}'
            attempts.append({'call': i, 'status': 'accepted', 'candidate': cid, 'proposal': p})
            state['pending'] = {'id': cid, 'delta': delta.tolist(), 'proposal': p}
            save()
            ev = settle_pending()
            print('M9 result',cid, 'fit=',ev.get('fit_loss'),'task=',ev.get('task'),flush=True)
        chosen=best(history)
        if 'stop_reason' not in state:
            state['stop_reason'] = 'no_improvement_patience' if state['stale'] >= CONFIG['patience'] else 'budget_exhausted'
            save()
        write_json(output/'selected_alignment.json',{'candidate_id':chosen['id'],'translation_world_m':chosen['translation_world_m'],'locked_before_validation':True,'selection_rule':CONFIG['selection_policy'],'status':select(history)['status'],'stop_reason':state['stop_reason']})
    selected=load_json(output/'selected_alignment.json');chosen=next(r for r in history if r['id']==selected['candidate_id'])
    if friction_sweep:
        from .friction_sweep import sweep
        require(state.get('stop_reason') in ('astra_stop', 'budget_exhausted', 'no_improvement_patience')
                and 'pending' not in state and selected['stop_reason'] == state['stop_reason']
                and selected['translation_world_m'] == chosen['translation_world_m']
                and selected['candidate_id'] == best(history)['id']
                and selected['status'] == select(history)['status'], 'Incomplete or conflicting primary selection')
        supplement = sweep(exp, output, history)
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
            'working_friction':exp.working_friction,
            'limitations':[f'Only whole-scene translation under fixed pad friction x{exp.working_friction["multiplier"]:g}. No hardware/control correction.','Real annotations and same-episode validation reused from M8; not independent truth.','Surface sweep and extra-view actions deferred.']}
    if friction_sweep:
        report['friction_sweep'] = supplement
        report['total_physics_attempts'] = report['physics_attempts'] + len(supplement['attempts'])
    write_json(output/'alignment_report.json',report)
    for r in history:
        if r.get('valid'):review.sheet(output/'candidates'/r['id'],r['translation_world_m'])
    review.real_sheet(output)
    review.publish(output,history,chosen,sweep=report.get('friction_sweep'))
    assets=[{'path':str(p.relative_to(output)),'bytes':p.stat().st_size,'sha256':sha256(p)} for p in sorted(output.rglob('*')) if p.is_file() and p.name!='alignment_package.json']
    write_json(output/'alignment_package.json',{'schema_version':'ar2s.astra63.grasp_alignment.v1','selected_candidate':chosen['id'],'loadable_scene':f'candidates/{chosen["id"]}/cache/scene.mjb','viewer':'index.html','assets':assets,'report':'alignment_report.json'})
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    return report
