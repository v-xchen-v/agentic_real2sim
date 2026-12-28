"""Run the DROID experiment from a prepared CP1 package or a complete CP2 handoff."""
import argparse
from dataclasses import asdict
import fcntl
import json
import os
from pathlib import Path
import shlex
from subprocess import CalledProcessError, run as run_command
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from scripts.astra_sample import check_cp2_inputs, cp2
from ar2s.astra63.pipeline_inputs import PipelineInputs


def steps(inputs, manifest, mode, sweep, mask_repair_budget=0):
    """Return ordered (stage, handoff file, command) tuples. Keep CP2 wiring in one place."""
    root = inputs.root
    plan = []

    def add(name, handoff, module, *args):
        cmd = [sys.executable, '-m', 'ar2s.astra63.' + module, *args]
        plan.append((name, root/handoff, list(map(str, cmd))))

    if mode == 'rebuild':
        if (inputs.baseline != root/'cp2/m5/replay_run.json'
                or inputs.background != root/'fine/background_package.json'):
            raise ValueError('Rebuild expects cp2/m5/replay_run.json and fine/background_package.json')
        outputs = {'m1': 'replay_inputs.json', 'm2': 'physics_assets.json', 'm3': 'sim_scene.json',
                   'm4': 'preflight.json', 'robot_alignment': 'robot_alignment.json', 'm5': 'replay_run.json',
                   'm6': 'replay_review.json', 'colored': 'textured_review.json', 'm7': 'background_package.json'}

        def collect(module, *args):
            folder = args[args.index('--output') + 1]
            name = {'m7': 'cp2', 'robot_alignment': 'robot_alignment'}.get(folder.name, 'cp2/' + folder.name)
            add(name, folder/outputs[folder.name], module, *args)

        cp2(root/'cp2', collect, inputs)
        masks = 'static_background.fine_masks'
        repair = ['--mask-repair-budget', mask_repair_budget] if mask_repair_budget else []
        add('masks', 'masks/annotations.json', masks, '--inputs', manifest, '--annotate-output', root/'masks', *repair)
        add('fine', inputs.background, masks, '--inputs', manifest, '--annotations',
            root/'masks/annotations.json', '--output', root/'fine')
        add('motion', 'motion/observations.json', 'parameter_identification',
            '--inputs', manifest, '--annotate-output', root/'motion')

    add('scan', 'scan/identification.json', 'parameter_identification', '--inputs', manifest,
        '--observations', root/'motion/observations.json', '--output', root/'scan')
    add('publish', 'published/working_friction.json', 'parameter_identification', '--inputs', manifest,
        '--publish-from', root/'scan/identification.json', '--output', root/'published')
    add('search', 'search/alignment_package.json', 'grasp_alignment', '--inputs', manifest,
        '--m8', root/'published', '--output', root/'search', '--friction-sweep', sweep)
    return plan


def read(path):
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f'Expected a JSON object in {path}')
    return value


def save(path, state):
    # An interruption must leave either the previous step or the new one readable.
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as temp:
        json.dump(state, temp, indent=2)
        temp.write('\n')
    os.replace(temp.name, path)


def delivery(folder):
    """Report primary and optional sweep separately. A diagnostic page is a valid delivery."""
    from ar2s.astra63.pipeline_sources import asset

    package = read(folder/'alignment_package.json')
    report = read(asset(folder, package, 'alignment_report.json'))
    selected = read(asset(folder, package, 'selected_alignment.json'))
    cid = report['selected_candidate']
    if not (package['selected_candidate'] == selected['candidate_id'] == cid
            and selected['status'] == report['selection_status']
            and read(asset(folder, package, 'validation.json'))['selected_candidate'] == cid):
        raise ValueError('Inconsistent M9 delivery')
    cache = f'candidates/{cid}/cache'
    scene = f'{cache}/scene.mjb'
    if package['loadable_scene'] != scene or package['viewer'] != 'index.html':
        raise ValueError('Unexpected M9 scene or viewer')
    for name in (scene, f'{cache}/states.npz', f'{cache}/contacts.npz',
                 'index.html', 'videos/ext1.mp4', 'videos/ext2.mp4'):
        asset(folder, package, name)
    return dict(viewer='search/index.html', selected_candidate=cid,
                selection_status=report['selection_status'], stop_reason=report['stop_reason'],
                primary_task_success=(report['selection_status'] == 'accepted_task_result'
                                      and report['task_success_demonstrated'] is True),
                friction_sweep=report.get('friction_sweep'))


def prepare(args, manifest, inputs):
    root = inputs.root
    progress = root/'pipeline.json'
    plan = steps(inputs, manifest, args.mode, args.friction_sweep, args.mask_repair_budget)
    config = dict(mode=args.mode, friction_sweep=args.friction_sweep, mask_repair_budget=args.mask_repair_budget,
                  inputs={k: str(v) for k, v in asdict(inputs).items()})
    if args.mode == 'rebuild':
        config['robot_alignment'] = True
    if progress.is_symlink() or manifest == progress:
        raise ValueError(f'Expected a separate local progress file: {progress}')
    if args.resume:
        state = read(progress)
        recorded = {'mask_repair_budget': 0, **state['config']}  # Original R13 runs authorized no repairs.
        if args.mode == 'rebuild' and 'robot_alignment' not in recorded:
            # R13/R13.1 runs have no such evidence. Preserve their original stage order.
            config.pop('robot_alignment')
            plan = [step for step in plan if step[0] != 'robot_alignment']
        if recorded != config:
            raise ValueError('Inputs, mode or budget changed since the first run')
    else:
        if progress.exists():
            raise ValueError(f'Run already exists. Use --resume with {manifest}')
        state = dict(config=config, completed=[], current=None, until='search')
    # Continuing a short run must not silently authorize later model calls.
    names = [name for name, _, _ in plan]
    until = args.until or state['until']
    if until not in names:
        raise ValueError('reuse starts at scan' if args.mode == 'reuse' else 'Legacy run lacks robot_alignment')
    done = state['completed']
    active = state['current']
    if (not isinstance(done, list) or done != names[:len(done)]
            or (active is not None and [active] != names[len(done):len(done)+1])):
        raise ValueError(f'Invalid stage order in {progress}')
    inputs.output(progress)
    for name, handoff, _ in plan:
        folder = handoff.parent
        inputs.output(root/'cp2' if name.startswith('cp2') else folder, building_background=name == 'fine')
        if folder.resolve() != folder or handoff.is_symlink():
            raise ValueError(f'Unexpected link: {handoff}')
        if name in done:
            if not handoff.is_file():
                raise ValueError(f'Missing completed {name} output: {handoff}')
        elif name == active == 'robot_alignment' and handoff.is_file():
            continue  # Atomic publication completed before pipeline.json was advanced.
        elif folder.exists() and not (name == active and name in ('masks', 'motion', 'search')):
            raise ValueError(f'Refusing to overwrite {folder}. Inspect the previous run or use a new directory.')
    if args.mode == 'reuse':
        for path in (inputs.baseline, inputs.background, root/'motion/observations.json'):
            if not inputs.product(path).is_file():
                raise ValueError(f'Missing reuse input: {path}')
    elif not args.dry_run:
        check_cp2_inputs(inputs)
    if 'robot_alignment' in done and not args.dry_run:
        verify_alignment(inputs)
    if names.index(until) + 1 < len(done) or (active and names.index(until) < len(done)):
        raise ValueError(f'Cannot go back to {until}. Inspect {progress} for the current stage.')
    return state, until, plan[len(done):names.index(until) + 1]


def verify_alignment(inputs):
    from ar2s.astra63.robot_alignment import validate_checkpoint
    cp2_root = inputs.root/'cp2'
    validate_checkpoint(cp2_root/'robot_alignment/robot_alignment.json', cp2_root/'m4/preflight.json',
                        inputs.coarse_annotations/'annotations.json')


def run(args, manifest, lock):
    inputs = PipelineInputs.load(manifest)
    root = inputs.root
    progress = root/'pipeline.json'
    state, until, remaining = prepare(args, manifest, inputs)
    done = state['completed']
    env = dict(os.environ, PYTHONUNBUFFERED='1')
    env.setdefault('MUJOCO_GL', 'egl')
    for name, handoff, cmd in remaining:
        if name == 'motion' and handoff.parent.exists():
            # Existing replies can be finalized offline. Never start a second batch.
            cmd = cmd[:3] + ['--finalize-observations', str(handoff.parent)]
        if name == 'search' and 'publish' in done:
            friction = read(root/'published/working_friction.json')
            if friction['status'] != 'provisional_working_candidate':
                raise ValueError('No M8 working friction. See published/working_friction.json')
        recover = name == state['current'] == 'robot_alignment' and handoff.is_file()
        action = f'Verify existing {handoff}' if recover else shlex.join(cmd)
        print(f'[{name}] {action}', flush=True)
        if args.dry_run:
            continue
        if PipelineInputs.load(manifest) != inputs:
            raise ValueError(f'Inputs changed while running: {manifest}')
        state.update(current=name, until=until)
        state.pop('exit_code', None)
        save(progress, state)
        try:
            if not recover:
                run_command(cmd, cwd=ROOT, env=env, check=True, pass_fds=(lock,))
        except CalledProcessError as exc:
            state['exit_code'] = exc.returncode
            save(progress, state)
            raise
        if not handoff.is_file() or handoff.is_symlink():
            raise ValueError(f'Missing {name} handoff: {handoff}')
        if name == 'robot_alignment':
            verify_alignment(inputs)
            print('Robot alignment (diagnostic only):', handoff.parent/'index.html')
        if name == 'search':
            state['delivery'] = delivery(handoff.parent)
        done.append(name)
        state['current'] = None
        save(progress, state)
    if not remaining:
        print('No remaining steps through', until)
        if 'search' in done and not args.dry_run and delivery(root/'search') != state['delivery']:
            raise ValueError('M9 delivery differs from recorded result')
        if not args.dry_run and until != state.get('until'):
            save(progress, dict(state, until=until))
    if not args.dry_run:
        print('Progress:', progress)
        if 'search' in done:
            print(json.dumps(state['delivery'], indent=2))
        else:
            print('Completed through:', done[-1])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, required=True, help='Experiment inputs.json, relative to repo')
    parser.add_argument('--mode', choices=('rebuild', 'reuse'), required=True)
    parser.add_argument('--until', choices=('robot_alignment', 'cp2', 'masks', 'fine', 'motion', 'scan', 'publish', 'search'),
                        help='Last stage (default search, resume keeps previous limit). Masks, motion and search call Astra.')
    parser.add_argument('--friction-sweep', type=int, default=0, metavar='N', help='Extra M9 replays, default 0')
    parser.add_argument('--mask-repair-budget', type=int, default=0, metavar='N',
                        help='Rebuild only: repair out-of-bounds holes in up to N frames, once each (default 0)')
    parser.add_argument('--dry-run', action='store_true', help='Show remaining commands without writes or requests')
    parser.add_argument('--resume', action='store_true', help='Continue the recorded run with the same inputs and budget')
    args = parser.parse_args(argv)
    if args.friction_sweep < 0:
        parser.error('--friction-sweep must be nonnegative')
    if args.mask_repair_budget < 0 or (args.mask_repair_budget and args.mode != 'rebuild'):
        parser.error('--mask-repair-budget must be nonnegative and is only available for rebuild')
    try:
        manifest = (ROOT/args.inputs).resolve()
        # Hold the directory during the child too. A second resume could duplicate paid requests.
        lock = os.open(manifest.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            if not args.dry_run:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError(f'Already running in {manifest.parent}') from None
            run(args, manifest, lock)
        finally:
            os.close(lock)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, KeyError, TypeError, CalledProcessError) as exc:
        print(f'Pipeline stopped: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
