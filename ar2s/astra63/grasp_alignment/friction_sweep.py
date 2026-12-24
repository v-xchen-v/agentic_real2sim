"""Optional physical replays at one failed translation. No proposals or holdout ranking."""
from ..astra_client import write_json
from ..checkpoint_contract import load_json, local_file
from ..grasp_alignment_review.selection import accepted, eligible, rank, task_reasons
from ..parameter_identification.working_friction import check_assets
from ..scene_spec import require, sha256
from .experiment import CONFIG
from .evaluator import check_evidence, evaluate
from .executor import execute


def alternatives(exp):
    """Use only the near-equivalent grid from this scan, ordered by fit loss."""
    name = 'identification_report.json'
    check_assets(exp.m8, exp.manifest, [name])
    rows = load_json(exp.m8 / name)['candidates']
    return sorted((row for row in rows if row['multiplier'] in exp.near_multipliers
                   and row['multiplier'] != exp.working['multiplier']),
                  key=lambda row: row['score']['fit']['loss'])


def _override(exp, row):
    multiplier = row['multiplier']
    cid = 'mu_' + format(multiplier, '.2f').replace('.', 'p')
    require(row['id'] == cid and row['artifacts'] == f'candidates/{cid}',
            'M8 sweep candidate directory mismatch')
    name = f'candidates/{cid}/override.json'
    check_assets(exp.m8, exp.manifest, [name])
    value = load_json(exp.m8 / name)
    # The primary override already identifies the four checked, unscaled pads.
    pads = exp.override['overrides']
    expected = [dict(p, after=[p['before'][0] * multiplier, *p['before'][1:]]) for p in pads]
    require(value['multiplier'] == multiplier and value['overrides'] == expected,
            f'{cid}: invalid M8 sweep friction')
    return value


def _trial(exp, folder, delta, override, report, recorded):
    require(not folder.parent.is_symlink() and not folder.is_symlink(),
            f'{folder}: expected a local sweep directory')
    if folder.exists():
        # Never silently repeat an interrupted physical replay.
        saved = load_json(local_file(folder, 'override.json'))
        require(saved == dict(translation_world_m=delta, friction=override),
                f'{folder}: conflicting sweep parameters')
        require((folder / 'evaluation.json').is_file(), f'{folder}: incomplete sweep, inspect before retry')
        run = load_json(local_file(folder, 'run.json'))
        for name, key in (('states.npz', 'states'), ('contacts.npz', 'contacts'), ('scene.mjb', 'model')):
            path = local_file(folder, f'cache/{name}')
            require(sha256(path) == run[f'{key}_sha256'], f'{path}: changed sweep cache')
        ev = load_json(local_file(folder, 'evaluation.json'))
        require(isinstance(ev, dict) and ev.get('id') == folder.name and ev.get('translation_world_m') == delta,
                f'{folder}: conflicting sweep evaluation')
        return ev
    require(not recorded, f'{folder}: missing recorded sweep, refusing another replay')
    # Reserve the attempt outside the trial directory before spending physics budget.
    write_json(folder.parents[1] / 'alignment_report.json',
               dict(status='sweep_in_progress', friction_sweep=dict(report, pending=folder.name)))
    result = execute(exp, folder, delta, override=override)
    return evaluate(exp, folder, delta, result)


def sweep(exp, output, history):
    path = output / 'alignment_report.json'
    require(not path.is_symlink(), 'Expected a local alignment report')
    previous = load_json(path)['friction_sweep'] if path.exists() else None
    require(not path.exists() or isinstance(previous, dict), 'Invalid saved sweep report')
    require(previous is not None or not (output / 'alignment_package.json').exists(),
            'Missing sweep report for an existing package')
    recorded = [item['id'] for item in previous['attempts']] if previous else []
    if previous and 'pending' in previous:
        recorded.append(previous['pending'])
    # Reject even an unexpected later trial before spending the first replay.
    root = output / 'friction_sweep'
    require(not root.is_symlink(), f'{root}: expected a local sweep directory')
    if root.exists():
        for child in root.iterdir():
            if child.is_dir():
                require(child.name in recorded, f'{child}: unregistered sweep directory')
    result = _sweep(exp, output, history, previous, recorded)
    if previous is not None:
        if 'pending' in previous:
            require(any(item['id'] == previous['pending'] for item in result['attempts']),
                    'Saved pending sweep conflicts with primary result')
        else:
            require(result == previous, 'Saved sweep conflicts with completed report')
    return result


def _sweep(exp, output, history, previous, recorded):
    report = dict(budget=exp.friction_sweep, attempts=[], task_success_demonstrated=False)
    if any(accepted(row) for row in history):
        return dict(report, stop_reason='primary_success')
    moves = [row for row in history if eligible(row) and any(row['translation_world_m'])]
    if not moves:
        return dict(report, stop_reason='no_eligible_translation')
    source = min(moves, key=rank)
    delta = source['translation_world_m']
    require(len(delta) == 3 and all(abs(v) <= CONFIG['abs_limit_mm'] / 1000 + 1e-12 for v in delta),
            'Sweep translation exceeds search bounds')
    report.update(source_candidate=source['id'], translation_world_m=delta)
    rows = alternatives(exp)
    if previous is not None:
        require(all(previous.get(k) == report[k] for k in ('budget', 'source_candidate', 'translation_world_m')),
                'Saved sweep source or budget changed')
        require(recorded == [row['id'] for row in rows[:len(recorded)]]
                and len(recorded) <= exp.friction_sweep, 'Saved sweep order or count changed')
    for index, row in enumerate(rows[:exp.friction_sweep]):
        override = _override(exp, row)
        folder = output / 'friction_sweep' / row['id']
        reserved = index < len(recorded) or (previous is not None and 'pending' not in previous)
        ev = _trial(exp, folder, delta, override, report, reserved)
        check_evidence(ev, folder / 'evaluation.json')
        report['attempts'].append(dict(id=row['id'], multiplier=row['multiplier'],
                                       evaluation=str((folder / 'evaluation.json').relative_to(output)),
                                       fit_loss=ev['fit_loss'], rejection_reasons=task_reasons(ev)))
        if previous is not None and index < len(previous['attempts']):
            require(report['attempts'][-1] == previous['attempts'][index], 'Saved sweep evaluation changed')
        if accepted(ev):
            return dict(report, stop_reason='task_success', task_success_demonstrated=True,
                        selected_multiplier=row['multiplier'], selected_candidate=row['id'])
        if not ev['valid']:
            return dict(report, stop_reason='invalid_execution')
    reason = 'budget_exhausted' if len(rows) > exp.friction_sweep else 'alternatives_exhausted'
    return dict(report, stop_reason=reason)
