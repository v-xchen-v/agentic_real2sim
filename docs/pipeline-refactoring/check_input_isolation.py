"""R6.3 offline acceptance. Run from the repo with the CP2 interpreter and Linux strace."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
from unittest.mock import Mock, patch

A = Path('samples/droid_one_rpl')
B = Path('outputs/B')
SHARED = Path('shared')
COARSE = 'cp2_m7_static_background'
FINE = 'cp2_m7_static_background_fine_masks'
M8 = 'cp2_m8_parameter_identification'
M9 = 'cp2_m9_grasp_alignment'
CONFIG = B/'inputs.json'


def read(path):
    return json.loads(path.read_text())


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def prepare(root):
    # Only copies are moved or edited. Relative references in the historical packages
    # keep their original depth. The aliases point exclusively to declared inputs.
    for name in ('ar2s', 'scripts', 'assets/robot'):
        shutil.copytree(name, root/name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copyfile(__file__, root/'probe.py')
    b = root/B
    b.mkdir(parents=True)
    for name in ('cp1_m6_checkpoint', 'cp1_m3_measurements', 'prepared_episode'):
        shutil.copytree(A/name, root/A/name)
        shutil.copytree(A/name, root/SHARED/name)
        (b/name).symlink_to(root/SHARED/name, target_is_directory=True)
    shutil.copytree(A/COARSE/'annotations', root/SHARED/'labels')
    for folder in A.glob('cp2_m[1-8]_*'):
        shutil.copytree(folder, root/A/folder.name)
        shutil.copytree(folder, b/folder.name)
    shutil.copytree(A/M9, root/A/M9)
    write(root/CONFIG, dict(cp1_package='../../shared/cp1_m6_checkpoint/scene_package.json',
                            prepared='../../shared/prepared_episode',
                            stereo='../../shared/cp1_m3_measurements/rectified_stereo.json',
                            coarse_annotations='../../shared/labels', baseline='cp2/m5/replay_run.json',
                            background=FINE+'/background_package.json'))


@contextmanager
def edited(path):
    """Restore the exact original bytes after one negative control."""
    original = path.read_bytes()
    try:
        yield
    finally:
        path.write_bytes(original)


class Boundary(BaseException):
    """Stop even if a pipeline stage catches normal execution failures."""


def worker(mode):
    # This function runs only in the disposable copy, in a new Python process.
    if Path(__file__).resolve() != Path.cwd()/'probe.py':
        raise RuntimeError('Only run in the temporary copy')
    from scripts import astra_sample, astra_replay_c008
    from ar2s.astra63.static_background.fine_masks import observations as masks, bundle as fine
    from ar2s.astra63.parameter_identification import observations as motion, bundle, artifacts, working_friction
    from ar2s.astra63.grasp_alignment import search, review, executor

    counters = Counter()
    info = {}
    results = {}

    @contextmanager
    def check(name, expected):
        counters.clear()
        info.clear()
        Path('begin-' + name).write_bytes(b'')
        outcome = 'completed'
        try:
            yield
        except Boundary as stopped:
            outcome = str(stopped)
        except ValueError as exc:
            outcome = 'rejected'
            info['reason'] = str(exc).replace(str(Path.cwd()) + '/', '')
        except BaseException:
            outcome = 'probe-error'
            raise
        finally:
            Path('end-' + name).write_bytes(b'')
            results[name] = dict(outcome=outcome, expected=expected, calls=dict(counters), **info)
            write(Path(mode+'.json'), results)
            print(name, results[name], flush=True)

    def stop(label):
        def interrupt(*args, **kwargs):
            counters[label] += 1
            raise Boundary(label)
        return interrupt

    def cli(module, *args):
        with patch.object(sys, 'argv', [module, '--inputs', str(CONFIG), *map(str, args)]):
            runpy.run_module('ar2s.astra63.'+module, run_name='__main__')

    def label_fine():
        cli('static_background.fine_masks', '--baseline', B/COARSE/'background_package.json',
            '--annotate-output', B/'masks')

    def label_motion():
        cli('parameter_identification', '--annotate-output', B/'motion')

    def scan():
        cli('parameter_identification', '--observations', B/'motion/observations.json', '--output', B/'new-scan')

    def publish():
        cli('parameter_identification', '--publish-from', B/'scan/identification.json', '--output', B/'published')

    def align():
        cli('grasp_alignment', '--m8', B/M8, '--output', B/'search')

    def candidate(exp, folder, delta, reuse):
        counters['execute'] += 1
        assert folder.name == 'c000' and reuse
        assert exp.plan_path == (SHARED/'cp1_m6_checkpoint/evidence/build_plan.json').resolve()
        assert exp.background_path == (B/FINE/'background_package.json').resolve()
        assert exp.review_sources.alignment == (B/'cp2_m1_replay_inputs/time_alignment.json').resolve()
        assert exp.review_sources.colored == (B/'cp2_m6_textured_review/textured_review.json').resolve()
        with patch.object(review, 'make_model', return_value=(Mock(), {})) as model:
            viewer = review.Review(exp)
            assert model.call_args.args[1] == exp.review_sources.colored.parent/'visual'
            assert viewer.timeline == read(B/M8/'timeline.json')
        info['frames'] = len(viewer.timeline['frames'])
        assert info['frames'] == 616
        info['friction'] = read(B/'search/experiment.json')['working_friction']
        assert info['friction'] == dict(id='mu_0p75', multiplier=0.75, identification_status='range_only')
        for role in ('ext1', 'ext2'):
            rows = [r for r in exp.observations if r['camera'] == role]
            assert sorted(r['time_index'] for r in rows) == list(range(16))
            info[role] = dict(Counter(r['split'] for r in rows))
            assert info[role] == {'fit': 7, 'holdout': 9}
        raise Boundary('c000')

    def cp2(fail=False):
        dispatched = []
        real_run = subprocess.run

        def dispatch(command, **kwargs):
            step = command[2].split('.')[-1]
            dispatched.append(step)
            assert all(not arg.startswith('/') or Path(arg).is_relative_to(B.resolve())
                       or Path(arg).is_relative_to(SHARED.resolve()) for arg in command[3:])
            if step == 'replay_inputs' and not fail:
                real_run(command, **kwargs)
            if step == 'preflight' and fail:
                raise subprocess.CalledProcessError(1, command)
            if step == 'static_background':
                for flag in ('--prepared', '--stereo', '--annotations', '--supplemental-masks'):
                    assert Path(command[command.index(flag)+1]).is_relative_to(SHARED.resolve())

        with patch.object(subprocess, 'run', side_effect=dispatch):
            code = astra_sample.main(['cp2', str(B/'cp2'), '--inputs', str(CONFIG)])
        info.update(steps=dispatched, exit=code)
        expected = ['replay_inputs', 'physics_assets', 'sim_scene', 'preflight', 'dynamic_replay',
                    'replay_review', 'textured_review', 'static_background']
        assert code == int(fail) and dispatched == (expected[:4] if fail else expected)
        if not fail:
            info['commands'] = len(read(B/'cp2/m1/control_schedule.json')['commands'])
            assert info['commands'] == 270
            assert read(B/'cp2/m1/time_alignment.json') == read(B/'cp2_m1_replay_inputs/time_alignment.json')

    # Stand in for remote calls. The real encoders and input selection still run.
    def replay(**kwargs):
        folder = kwargs['output']
        counters['model'] += 1
        if folder.is_relative_to((B/'masks').resolve()):
            source = B/FINE/'annotations'/folder.relative_to((B/'masks').resolve())
            name = 'polygons.json'
        else:
            source = B/M8/'real_observations'/folder.relative_to((B/'motion').resolve())
            name = 'observations.json'
        assert read(folder/'images.json') == read(source/'images.json')
        for item in ('request.json', 'response.json', 'request_transport.json'):
            shutil.copyfile(source/item, folder/item)
        return read(source/name)

    valid = mode != 'negative'
    request = replay if valid else stop('model')
    with (patch('requests.sessions.Session.request', side_effect=stop('network')),
          patch.object(masks, 'request_json', side_effect=request),
          patch.object(motion, 'request_json', side_effect=request),
          patch.object(fine, 'reconstruct', side_effect=stop('reconstruct')),
          patch.object(bundle, 'run_once', side_effect=stop('physics')),
          patch.object(artifacts, 'render', side_effect=stop('render')),
          patch.object(search, 'execute', side_effect=candidate if valid else stop('execute')),
          patch.object(search, 'propose', side_effect=stop('propose')),
          patch.object(executor, 'execute', side_effect=stop('fixed-execute'))):
        if valid:
            with check('m4-stop', 'completed'):
                cp2(fail=True)
            (B/'cp2').rmdir()
            with check('cp2', 'completed'):
                cp2()
            (B/'cp2/m5').symlink_to('../cp2_m5_dynamic_replay', target_is_directory=True)
            with check('fine-labels', 'completed'):
                label_fine()
                assert counters == {'model': 16}
            (B/FINE).rename(B/'stored-fine')
            try:
                with check('fine-build', 'reconstruct'):
                    cli('static_background.fine_masks', '--baseline', B/COARSE/'background_package.json',
                        '--annotations', B/'masks/annotations.json', '--output', B/FINE)
            finally:
                (B/'stored-fine').rename(B/FINE)
            with check('motion', 'completed'):
                label_motion()
                assert counters == {'model': 8}
                assert motion.finalize(B/'motion') == read(B/M8/'real_observations/observations.json')
            with check('scan', 'physics'):
                scan()

            # Recreate the pre-render inventory from the frozen M8 example, never run the grid.
            scanned = read(B/M8/'identification.json')
            scanned.pop('viewer')
            scanned.pop('observation_viewer')
            display = {'index.html', 'observations.html', 'events.json', 'evidence_traces.json', 'render.json',
                       'render_invariants.json', 'timeline.json', 'stills', 'videos', 'observation_overlays'}
            scanned['assets'] = [item for item in scanned['assets'] if item['path'].split('/')[0] not in display]
            for item in scanned['assets']:
                target = B/'scan'/item['path']
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(B/M8/item['path'], target)
            working_friction.write_manifest(B/'scan', scanned)
            with check('publish', 'render'):
                publish()
            with check('search', 'c000'):
                align()
            return

        def foreign(path, key, action, name):
            with edited(path):
                package = read(path)
                ref = package['sources'][key]
                original = (path.parent/ref['path']).resolve()
                other = A/original.relative_to(B.resolve())
                assert original.read_bytes() == other.read_bytes()
                ref['path'] = os.path.relpath(other, path.parent)
                write(path, package)
                with check(name, 'rejected'):
                    action()

        foreign(B/COARSE/'background_package.json', 'colored_review', label_fine, 'foreign-color')
        foreign(B/'scan/identification.json', 'baseline_run', publish, 'foreign-publish')
        foreign(B/M8/'identification.json', 'baseline_run', align, 'foreign-search')
        # An intact second background in B is still not the one named by this scan.
        shutil.copytree(B/FINE, B/'other-fine')
        with edited(CONFIG):
            write(CONFIG, {**read(CONFIG), 'background': 'other-fine/background_package.json'})
            with check('wrong-background', 'rejected'):
                publish()
            with check('wrong-background-search', 'rejected'):
                align()

        seed = B/FINE/'annotations/ext2/000000/images.json'
        with edited(seed):
            seed.write_bytes(seed.read_bytes() + b' ')
            with check('wrong-crop-images', 'rejected'):
                cli('parameter_identification', '--annotate-output', B/'new-motion')

        labels = B/'motion/observations.json'
        for case in ('missing-camera', 'wrong-serial', 'missing-batch', 'duplicate-batch', 'wrong-crop'):
            with edited(labels):
                data = read(labels)
                batches = data['cameras']['ext1']['batches']
                if case == 'missing-camera':
                    del data['cameras']['ext2']
                elif case == 'wrong-serial':
                    data['cameras']['ext1']['serial'] = data['cameras']['ext2']['serial']
                elif case == 'missing-batch':
                    batches.pop()
                elif case == 'duplicate-batch':
                    batches[-1] = batches[0]
                else:
                    data['crop_source_sha256'] = '0'*64
                write(labels, data)
                with check(case, 'rejected'):
                    scan()

        mapping = B/'motion/ext1/batch_00/mapping.json'
        with edited(labels), edited(mapping):
            data = read(labels)
            rows = data['cameras']['ext1']['mapping']
            rows[0]['requested_time_s'] = 15
            write(labels, data)
            write(mapping, rows[:4])
            with check('wrong-time', 'rejected'):
                scan()

        # Test an actual duplicated batch even when all eight names are present.
        last = B/'motion/ext1/batch_03'
        last.rename(B/'original-last')
        shutil.copytree(B/'motion/ext1/batch_00', last)
        with edited(labels):
            data = read(labels)
            batches = data['cameras']['ext1']['batches']
            batches[-1]['reply_sha256'] = batches[0]['reply_sha256']
            write(labels, data)
            with check('repeated-mapping', 'rejected'):
                scan()
        shutil.rmtree(last)
        (B/'original-last').rename(last)

        friction = B/M8/'working_friction.json'
        with edited(friction):
            data = read(friction)
            working, = [item for item in data['candidate_inputs'] if item['role'] == 'working_candidate']
            working['multiplier'] = 0.5
            write(friction, data)
            with check('wrong-friction', 'rejected'):
                align()

        # Keep B's valid experiment.json. Vary only where the same checkpoint is read.
        history = B/'search/search_history.json'
        other = A/'partial-history.json'
        first = read(A/M9/'search_history.json')['candidates'][0]
        zero = B/'search/candidates/c000'
        source = B/M8/'candidates/mu_0p75'
        shutil.copytree(source/'cache', zero/'cache')
        write(zero/'override.json', dict(translation_world_m=first['translation_world_m'],
                                         friction=read(source/'override.json')))
        write(zero/'evaluation.json', first)
        write(other, dict(candidates=[first], attempts=[], calls=0, stale=0))
        shutil.copyfile(other, history)
        with patch.object(search, 'Review'):
            with check('local-resume', 'propose'):
                align()
            history.unlink()
            history.symlink_to(other.resolve())
            with check('foreign-resume', 'rejected'):
                align()
            other.rename(A/'hidden-history.json')
            with check('dangling-resume', 'rejected'):
                align()
            history.unlink()

        # The fixed recipe legitimately reads A. Change only the disposable copy.
        with check('fixed-original', 'fixed-execute'):
            astra_replay_c008.alignment(B/'fixed-original')
        with check('fixed-inputs', 'rejected'):
            try:
                astra_sample.main(['c008', str(B/'fixed-other'), '--inputs', str(CONFIG), '--dry-run'])
            except SystemExit as exc:
                assert exc.code == 2
                raise ValueError('c008 CLI rejected --inputs') from exc
        choice = A/M9/'selected_alignment.json'
        package = A/M9/'alignment_package.json'
        with edited(choice), edited(package):
            write(choice, {**read(choice), 'candidate_id': 'c009'})
            data = read(package)
            item, = [a for a in data['assets'] if a['path'] == choice.name]
            item.update(sha256=hashlib.sha256(choice.read_bytes()).hexdigest(), bytes=choice.stat().st_size)
            write(package, data)
            with check('fixed-c009', 'rejected'):
                astra_replay_c008.alignment(B/'fixed-other')


def trace_paths(trace, root):
    # Linux strace -y prints the resolved path on the returned descriptor, including
    # opens from worker threads and M1. Only count inside checks, excluding fixture setup.
    pending = {}
    reads, violations = {}, {}
    stage = None
    with trace.open() as lines:
        for line in lines:
            pid, call = line.rstrip().split(maxsplit=1)
            if call.endswith('<unfinished ...>'):
                pending[pid] = call
                continue
            if ' resumed>' in call:
                call = pending.pop(pid) + call
            marker = re.search(r'"(begin|end)-([\w-]+)"', call)
            if marker:
                kind, label = marker.groups()
                if kind == 'begin':
                    assert stage is None and label not in reads
                    stage = label
                    reads[stage] = Counter()
                    violations[stage] = []
                else:
                    assert stage == label
                    stage = None
                continue
            if stage is None:
                continue
            match = re.search(r'= \d+<([^>]+)>$', call)
            if not match:
                if str(A) in call and not stage.startswith('fixed-'):
                    violations[stage].append('Attempted to open A: ' + call)
                continue
            path = match[1].removeprefix(str(root) + '/')
            if path == str(root):
                continue
            if not path.startswith(('samples/', 'outputs/', 'shared/', 'assets/')):
                if '/samples/droid_one_rpl/' in path or path.startswith(str(root.parent) + '/'):
                    violations[stage].append('Outside copy: ' + path)
                continue
            # TemporaryDirectory itself may also be opened while cleaning its contents.
            path = re.sub(r'/(\.cp2-[\w-]+)-[a-z0-9_]{8}(?=/|$)', r'/\1-*', path)
            if 'O_WRONLY' not in call:
                reads[stage][path] += 1
            if stage in ('foreign-resume', 'dangling-resume') and ('O_WRONLY' in call or 'O_RDWR' in call):
                violations[stage].append('Changed recovery state: ' + path)
            if path == str(B) or path.startswith('outputs/B/'):
                continue
            if 'O_WRONLY' in call or 'O_RDWR' in call:
                violations[stage].append('Unexpected write: ' + path)
            elif path.startswith('outputs/') or (path.startswith('samples/') and not stage.startswith('fixed-')):
                violations[stage].append('Unexpected read: ' + path)
    assert not pending and stage is None and reads
    return reads, violations


def summarize(out, root):
    issues = {}
    runs = {}
    for mode in ('present', 'absent', 'negative'):
        results = read(out/(mode+'.json'))
        paths, violations = trace_paths(out/(mode+'.trace'), root)
        assert results.keys() == paths.keys(), 'Missing trace markers'
        write(out/(mode+'.reads.json'), paths)
        runs[mode] = results, paths
        for name, row in results.items():
            problems = violations[name]
            if row['outcome'] != row['expected'] or (row['expected'] == 'rejected' and row['calls']):
                problems.append(f"Expected {row['expected']}, got {row['outcome']} {row['calls']}")
            if name == 'fixed-c009' and 'expects c008' not in row.get('reason', ''):
                problems.append('Did not reach the fixed candidate check')
            if problems:
                issues[f'{mode}/{name}'] = problems
            print(mode, name, row['outcome'], len(paths[name]), 'paths', problems or 'OK')
    before, after = runs['present'], runs['absent']
    if before[0] != after[0]:
        issues['boundaries'] = 'Different calls, inputs or outcomes without A'
    for stage, counts in before[1].items():
        if not counts or counts.keys() != after[1][stage].keys():
            issues['paths/' + stage] = 'Missing or different paths without A'
    if (out/'present.experiment.json').read_bytes() != (out/'absent.experiment.json').read_bytes():
        issues['experiment'] = 'Different frozen inputs without A'
    write(out/'issues.json', issues)
    print('Failed checks:', len(issues))
    return int(bool(issues))


def run_case(mode, root, out):
    env = dict(os.environ, PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1',
               MUJOCO_GL='egl', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    for name in ('PYTHONPATH', 'ASTRA_API_KEY', 'PYTHONOPTIMIZE'):
        env.pop(name, None)
    print('Running', mode, flush=True)
    command = ['strace', '-f', '--seccomp-bpf', '-y', '-qq', '-s', '512', '-e', 'trace=open,openat,openat2',
               '-o', str(out/(mode+'.trace')), sys.executable, '-B', '-c', f'import probe; probe.worker({mode!r})']
    with (out/(mode+'.log')).open('w') as log:
        result = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f'Probe error, see {log.name}')
    shutil.copyfile(root/(mode+'.json'), out/(mode+'.json'))
    if mode != 'negative':
        shutil.copyfile(root/B/'search/experiment.json', out/(mode+'.experiment.json'))


def main():
    if not __debug__ or not shutil.which('strace'):
        raise SystemExit('Use Python without -O and install strace')
    parent = Path('outputs/pipeline-refactoring')
    parent.mkdir(parents=True, exist_ok=True)
    out = Path(mkdtemp(prefix='r63-', dir=parent)).resolve()
    print('Evidence', out, flush=True)
    with TemporaryDirectory(prefix='r63-') as tmp:
        root = Path(tmp).resolve()/'repo'
        prepare(root)
        run_case('present', root, out)
        (root/A).rename(root.parent/'hidden')
        for stage in ('cp2', 'masks', 'motion', 'scan', 'search'):
            (root/B/stage).rename(root.parent/stage)
        run_case('absent', root, out)
        (root.parent/'hidden').rename(root/A)
        run_case('negative', root, out)
        return summarize(out, root)


if __name__ == '__main__':
    sys.exit(main())
