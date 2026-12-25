"""Persist before execution, retain failure budgets, select without validation leakage."""
import json
import math
from zipfile import BadZipFile

import requests
import numpy as np
from ..astra_client import write_json
from ..checkpoint_contract import load_json, local_file
from ..replay_inputs import check_reference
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
            f"{source}: translation_world_m does not match the expected move for {cid}")


def _check_evaluation(ev, cid, delta, source):
    require(ev.get('id') == cid, f"{source}: expected candidate id {cid}")
    _check_translation(ev, cid, delta, source)
    check_evidence(ev, source)


def _saved_result(folder, delta, proposal, recorded, history_path):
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
        require(ev.get('proposal') == proposal, f"{saved}: proposal differs from the accepted move")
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
    # A legacy pending row is present on disk but has not consumed patience yet.
    pending = state.get('pending')
    pending_id = pending.get('id') if isinstance(pending, dict) else None
    settled = history if pending_id is None else [row for row in history if row['id'] != pending_id]
    for row in settled:
        folder = output / 'candidates' / row['id']
        _saved_result(folder, row['translation_world_m'], row.get('proposal'), row, history_path)
        if row.get('valid'):  # Even a non-winning valid row can be a proposal parent.
            _check_saved_parameters(exp, folder, row['translation_world_m'])
    _check_progress(state, settled, history_path)

    def save():
        write_json(history_path, state)

    def candidate(cid, delta, proposal=None, reuse=False, recorded=None):
        folder = output / 'candidates' / cid
        action = proposal if proposal is not None else ZERO_BASELINE
        has_proposal = _check_proposal_file(folder / 'proposal.json', action)
        ev = _saved_result(folder, delta, proposal, recorded, history_path)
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
        if not has_proposal:
            write_json(folder / 'proposal.json', action)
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
        prior = history[:-1] if rows else history
        require(prior and cid == f'c{len(prior):03d}' and (not rows or history[-1]['id'] == cid),
                f"{history_path}: inconsistent pending id {cid}")
        if recovering:
            if rows:
                require(rows[0].get('proposal') == pending['proposal'],
                        f"{history_path}: {cid} proposal differs from pending")
            expected = _validated_proposal(pending['proposal'], prior, 'propose', f"{history_path}: pending {cid}")
            require(np.allclose(pending['delta'], expected, rtol=0, atol=1e-12),
                    f"{history_path}: pending delta differs from proposal for {cid}")
        ev = candidate(cid, pending['delta'], pending['proposal'], recorded=rows[0] if rows else None)
        if not rows:
            history.append(ev)
        state['stale'] = _stale_count(history)
        del state['pending']
        save()
        return ev

    # Check a persisted stop before settling anything or spending another call.
    selection_path = output / 'selected_alignment.json'
    published = (output / 'alignment_package.json').exists()
    reason = state.get('stop_reason')
    if 'stop_reason' in state or selection_path.exists() or published:
        require(history and 'pending' not in state and reason and reason == _stop_reason(state),
                f"{history_path}: inconsistent {reason} record")
        require(not published or selection_path.is_file(), 'Missing published selected_alignment.json')
    (output/'candidates').mkdir(exist_ok=True)
    if 'pending' in state:
        settle_pending(recovering=True)
    if not history:
        history.append(candidate('c000', np.zeros(3), reuse=True))
        save()
    review=Review(exp)
    if not selection_path.exists():
        while not _stop_reason(state):
            i = state['calls']
            current = best(history)
            # A saved reply may precede the attempt. Read errors must not spend a call.
            folder = output / 'calls' / f'{i:03d}'
            p, failed = _saved_call(folder)
            cid = f'c{len(history):03d}'
            move = p if p is not None and p['decision'] == 'propose' else None
            _check_proposal_file(output / 'candidates' / cid / 'proposal.json', move)
            if p is not None and not (folder / 'proposal.json').exists():
                write_json(folder / 'proposal.json', p)
            source = 'saved' if failed or p is not None else 'new'
            print(f'M9 Astra {source} call {i+1}, best={current["id"]}, rank={rank(current)}', flush=True)
            try:
                if failed:
                    raise RuntimeError('Previous failed call is consumed; record failure before continuing')
                if p is None:
                    p = propose(exp, review, output, history, attempts, i)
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
            attempts.append({'call': i, 'status': 'accepted', 'candidate': cid, 'proposal': p})
            state['pending'] = {'id': cid, 'delta': delta.tolist(), 'proposal': p}
            save()
            ev = settle_pending()
            print('M9 result',cid, 'fit=',ev.get('fit_loss'),'task=',ev.get('task'),flush=True)
        if 'stop_reason' not in state:
            state['stop_reason'] = _stop_reason(state)
            save()
    chosen = best(history)
    selection = dict(candidate_id=chosen['id'], translation_world_m=chosen['translation_world_m'],
                     locked_before_validation=True, selection_rule=CONFIG['selection_policy'],
                     status=select(history)['status'], stop_reason=state['stop_reason'])
    if selection_path.exists():
        require(_read_record(selection_path) == selection, 'Incomplete or conflicting primary selection')
    else:
        write_json(selection_path, selection)
    scene = _check_delivery(output, chosen['id'], published)
    if friction_sweep:
        from .friction_sweep import sweep
        supplement = sweep(exp, output, history)
    if published:
        # Page recovery must never replace the inventory with whatever files remain.
        report = _read_record(output / 'alignment_report.json')
        review.publish(output, history, chosen, sweep=report.get('friction_sweep'))
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
        return report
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
    write_json(output/'alignment_package.json',{'schema_version':'ar2s.astra63.grasp_alignment.v1','selected_candidate':chosen['id'],'loadable_scene':scene,'viewer':'index.html','assets':assets,'report':'alignment_report.json'})
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    return report


def _stop_reason(state):
    """Use the same stopping rules for a live loop and a saved selection."""
    attempts = state['attempts']
    if attempts and attempts[-1].get('status') == 'stop':
        proposal = attempts[-1].get('proposal')
        require(isinstance(proposal, dict) and proposal.get('decision') == 'stop',
                'inconsistent astra_stop proposal')
        return 'astra_stop'
    if state['stale'] >= CONFIG['patience']:
        return 'no_improvement_patience'
    if len(state['candidates']) >= CONFIG['max_configurations'] or state['calls'] >= CONFIG['max_model_calls']:
        return 'budget_exhausted'
    return None


def _check_delivery(output, cid, published):
    """Verify the primary scene and any saved holdout before spending sweep budget."""
    scene = f'candidates/{cid}/cache/scene.mjb'
    require((output / scene).is_file(), f'Missing selected scene: {scene}')
    if published:
        package = _read_record(local_file(output, 'alignment_package.json'))
        require(package.get('selected_candidate') == cid and package.get('loadable_scene') == scene,
                'Published selection or scene.mjb path changed')
        assets = {item['path']: item for item in package['assets']}
        require(len(assets) == len(package['assets']), 'Duplicate published asset')
        for name in (scene, 'validation.json', 'alignment_report.json', 'render.json',
                     'search_history.json', 'selected_alignment.json'):
            require(name in assets and (output / name).is_file(), f'Missing published asset: {name}')
            local_file(output, name)
            check_reference(assets[name], output)
    else:
        run = _read_record(local_file(output, f'candidates/{cid}/run.json'))
        require(sha256(local_file(output, scene)) == run.get('model_sha256'), f'Changed selected scene: {scene}')
    if (output / 'validation.json').exists():
        validation = _read_record(local_file(output, 'validation.json'))
        require(validation.get('selected_candidate') == cid, 'validation.json belongs to another candidate')
    return scene


def _stale_count(settled):
    """The last strict improvement is the current winner. Invalid trials cost no patience."""
    if len(settled) < 2:
        return 0
    winner = best(settled)
    return sum(row['valid'] for row in settled[settled.index(winner) + 1:])


def _check_progress(state, settled, path):
    """Check each attempt against the history available when it was made."""
    attempts = state['attempts']
    error = f"{path}: inconsistent {state.get('stop_reason', 'search')} record:"
    require(state['calls'] == len(attempts),
            f"{error} calls={state['calls']}, expected {len(attempts)} from attempts")
    pending = state.get('pending')
    if 'pending' in state:
        require(isinstance(pending, dict) and attempts and attempts[-1].get('status') == 'accepted'
                and attempts[-1].get('candidate') == pending.get('id')
                and attempts[-1].get('proposal') == pending.get('proposal'),
                f"{error} pending candidate or proposal differs from the last accepted attempt")

    # A pending move can consume the final call. Check the limits *before* that call.
    prior = settled[:1]
    if settled or attempts:
        require(prior and prior[0]['id'] == 'c000', f"{error} calls must start from c000")
        require(prior[0].get('proposal') is None, f"{error} c000 cannot have a model proposal")
        _check_translation(prior[0], 'c000', ZERO_BASELINE['translation_world_m'], f"{path}: c000")
        _check_proposal_file(path.parent / 'candidates/c000/proposal.json', ZERO_BASELINE)
    for i, attempt in enumerate(attempts):
        require(type(attempt.get('call')) is int and attempt['call'] == i,
                f"{error} attempts[{i}].call={attempt.get('call')!r}, expected {i}")
        reason = _stop_reason(dict(candidates=prior, attempts=attempts[:i], calls=i, stale=_stale_count(prior)))
        require(not reason, f"{error} call {i} after {reason}")
        status = attempt.get('status')
        folder = path.parent / 'calls' / f'{i:03d}'
        saved, failed = _saved_call(folder)
        proposal = attempt.get('proposal')
        if proposal is not None:
            require(not failed and (saved is None or saved == proposal),
                    f"{error} {status} call {i} conflicts with {folder}/proposal.json or {folder}/response.json")
        if status == 'rejected_or_call_failed':
            # A failed request can leave no proposal. A saved reply must really have been invalid.
            rejected = saved if saved is not None else proposal
            if rejected is None:
                continue
            try:
                validate(rejected, prior)
            except ValueError:
                continue
            except (KeyError, TypeError, OverflowError) as exc:
                raise ValueError(f"{error} malformed rejected call {i}: {exc}") from exc
            raise ValueError(f"{error} rejected call {i} has a valid proposal in {folder}")
        require(status in ('accepted', 'stop'), f"{error} invalid status at call {i}")
        if status == 'stop':
            require(i == len(attempts) - 1, f"{error} invalid stop at call {i}")
            _validated_proposal(proposal, prior, 'stop', f"{error} stop at call {i}")
            continue
        if pending is not None and i == len(attempts) - 1:
            continue  # settle_pending checks the proposal before execution.

        index = len(prior)
        cid = f'c{index:03d}'
        require(index < len(settled) and attempt.get('candidate') == settled[index]['id'] == cid,
                f"{error} accepted call {i} does not match settled candidates")
        row = settled[index]
        source = f"{path}: {cid} at call {i}"
        require(row.get('proposal') == proposal, f"{source}: proposal differs from accepted attempt")
        expected = _validated_proposal(proposal, prior, 'propose', source)
        _check_translation(row, cid, expected, source)
        _check_proposal_file(path.parent / 'candidates' / cid / 'proposal.json', proposal)
        prior.append(row)
    require(len(prior) == len(settled), f"{error} missing accepted calls for settled candidates")
    stale = _stale_count(settled)
    require(state['stale'] == stale, f"{error} stale={state['stale']}, expected {stale} from settled candidates")


ZERO_BASELINE = {'decision': 'zero_baseline', 'translation_world_m': [0, 0, 0]}


def _saved_call(folder):
    """Read the proposal and failure flag without issuing a request or changing evidence."""
    path = folder / 'proposal.json'
    response = folder / 'response.json'
    proposal = _read_record(path) if path.exists() or path.is_symlink() else None
    if response.exists() or response.is_symlink():
        from ..pipeline_sources import saved_response
        try:
            reply = saved_response(folder.parents[1], f'calls/{folder.name}', CONFIG['model'], allow_failed=True)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Check {response} and {folder / 'request_transport.json'}: {exc}") from exc
        if reply is None:
            require(proposal is None, f"{response}: failed request conflicts with {path}")
            return None, True
        require(proposal is None or reply == proposal, f"{path}: proposal conflicts with {response}")
        proposal = reply
    if proposal is not None:
        require(proposal.get('decision') in ('propose', 'stop')
                and isinstance(proposal.get('parent_candidate_id'), str)
                and isinstance(proposal.get('comparison_candidate_ids'), list)
                and all(isinstance(cid, str) for cid in proposal['comparison_candidate_ids'])
                and _is_translation(proposal.get('delta_world_mm')),
                f"{path if path.exists() else response}: malformed saved proposal")
    return proposal, False


def _check_proposal_file(path, expected):
    """An interruption can precede the file write. Never replace an existing proposal."""
    if not path.exists() and not path.is_symlink():
        return False
    require(_read_record(path) == expected, f"search_history.json: proposal conflicts with {path}")
    return True


def _validated_proposal(proposal, prior, decision, source):
    """Reconstruct the absolute move using only candidates available before this call."""
    require(isinstance(proposal, dict) and proposal.get('decision') == decision,
            f"{source}: expected a {decision} proposal")
    try:
        return validate(proposal, prior)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{source}: invalid proposal: {exc}") from exc
