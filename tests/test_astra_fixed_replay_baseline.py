"""Phase 2 characterization through the caller's c008 entry; no physics or API.

Real: outer CLI parsing/dispatch, fixed replay orchestration, package checks,
JSON/hash handling, V2 acceptance, page labeling, and outer failure handling.
Simulated: subprocess boundary, Experiment, execute/evaluate, and successful Review.
The missing-review case invokes the real Review constructor against an empty
temporary sample and fails before model compilation, physics, or rendering.
Evaluation records are replayed from the tracked sample; state bytes and the
HTML renderer are tiny fixtures, not a physical trajectory or rendered media.

Set AR2S_BASELINE_EVIDENCE_DIR to a NEW directory to retain sanitized case traces.
Ordinary test runs leave only temporary files. Existing evidence is not replaced.
"""
import contextlib
import copy
import hashlib
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np

from ar2s.astra63.grasp_alignment_review.selection import select


ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / 'samples/droid_one_rpl/cp2_m9_grasp_alignment'


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def retain(case_id, evidence):
    directory = os.environ.get('AR2S_BASELINE_EVIDENCE_DIR')
    if directory:
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        with (root / (case_id + '.json')).open('x') as stream:
            json.dump(evidence, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')


class FixedReplayBaselineTests(unittest.TestCase):
    def run_case(self, *, missing_review=False, task_failed=False,
                 changed_states=False, corrupt_source=False, multiplier=0.75):
        outer = load_script('astra_sample')
        replay = load_script('astra_replay_c008')
        selected = read(HISTORY / 'selected_alignment.json')
        evaluations = {cid: read(HISTORY / 'candidates' / cid / 'evaluation.json')
                       for cid in ('c000', 'c008')}
        review_module = importlib.import_module('ar2s.astra63.grasp_alignment.review') if missing_review else None
        trace = []
        with tempfile.TemporaryDirectory(prefix='ar2s-phase2-') as temporary:
            sandbox = Path(temporary)
            sample = sandbox / 'sample'
            source = sample / 'cp2_m9_grasp_alignment'
            cache = source / 'candidates/c008/cache'
            cache.mkdir(parents=True)
            write(source / 'selected_alignment.json', selected)
            # Valid tiny NPZ fixture, explicitly not recorded physics. The
            # production fixed script only hashes these opaque state bytes.
            np.savez_compressed(cache / 'states.npz', fixture=np.array([0., 1.]))
            members = ['selected_alignment.json', 'candidates/c008/cache/states.npz']
            write(source / 'alignment_package.json', {'assets': [
                {'path': name, 'sha256': digest(source / name)} for name in members]})
            if corrupt_source:
                (cache / 'states.npz').write_bytes(b'changed test fixture')
            frozen = {str(p.relative_to(source)): digest(p) for p in source.rglob('*') if p.is_file()}
            output = sandbox / 'result'

            def experiment():
                trace.append('experiment')
                return types.SimpleNamespace(working={'multiplier': multiplier})

            def execute(exp, folder, delta, reuse):
                trace.append('execute:' + folder.name)
                self.assertEqual(reuse, folder.name == 'c000')
                self.assertEqual(list(delta), [0., 0., 0.] if reuse else selected['translation_world_m'])
                (folder / 'cache').mkdir(parents=True)
                data = (cache / 'states.npz').read_bytes()
                if changed_states and folder.name == 'c008':
                    data += b'changed simulated output'
                (folder / 'cache/states.npz').write_bytes(data)
                return object()

            def evaluate(exp, folder, delta, result):
                trace.append('evaluate:' + folder.name)
                value = copy.deepcopy(evaluations[folder.name])
                if task_failed and folder.name == 'c008':
                    value['task']['lift_and_hold'] = False
                write(folder / 'evaluation.json', value)
                return value

            class Review:
                def __init__(self, exp):
                    trace.append('review:init')
                    if missing_review:
                        # Exercise the actual missing-manifest check without
                        # deleting or moving any historical sample assets.
                        with patch.object(review_module, 'SAMPLE', sample):
                            review_module.Review(exp)
                        raise AssertionError('The real constructor unexpectedly accepted missing background input')

                def sheet(self, folder, delta):
                    trace.append('sheet:' + folder.name)

                def real_sheet(self, folder):
                    trace.append('real_sheet')

                def publish(self, folder, history, chosen):
                    trace.append('publish')
                    # Preserve the production label contract without pretending
                    # that a video or image was rendered by this test.
                    (folder / 'index.html').write_text(
                        '<title>CP2-M9 Astra 抓取对齐</title>'
                        '<h1>CP2-M9：历史驱动的 Astra 场景对齐</h1>'
                        '<p>SIMULATED RENDER FIXTURE</p>'
                        '<a>尝试历史</a><a>锁定后的复查</a>')
                    write(folder / 'render.json', {'simulated_fixture': True, 'videos': {}})

            replacements = {}
            for name, attributes in (
                ('experiment', {'Experiment': experiment}),
                ('executor', {'execute': execute}),
                ('evaluator', {'evaluate': evaluate}),
                ('review', {'Review': Review}),
            ):
                fullname = 'ar2s.astra63.grasp_alignment.' + name
                module = types.ModuleType(fullname)
                module.__dict__.update(attributes)
                replacements[fullname] = module

            child_failure = []

            def launch(argv, *, cwd, env, check):
                # Emulate only the OS process boundary. Run the actual child's
                # alignment(), not a reimplementation of its orchestration.
                self.assertEqual(argv, [sys.executable, str(ROOT / 'scripts/astra_replay_c008.py'), str(output)])
                self.assertEqual(cwd, ROOT)
                self.assertTrue(check)
                self.assertEqual(env['MUJOCO_GL'], 'egl')
                self.assertEqual(env['PYTHONUNBUFFERED'], '1')
                trace.append('launch:c008')
                try:
                    replay.alignment(Path(argv[2]))
                except (ValueError, OSError) as exc:
                    child_failure.append({'type': type(exc).__name__, 'message': str(exc)})
                    raise subprocess.CalledProcessError(1, argv) from exc
                return subprocess.CompletedProcess(argv, 0)

            stdout, stderr = io.StringIO(), io.StringIO()
            with patch.object(outer, 'SAMPLE', sample), patch.object(replay, 'SAMPLE', sample), \
                    patch.dict(sys.modules, replacements), patch.dict(os.environ, {'MUJOCO_GL': 'egl'}), \
                    patch.object(outer.subprocess, 'run', side_effect=launch) as child, \
                    patch('requests.sessions.Session.request', side_effect=AssertionError('Network forbidden')) as network, \
                    contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                result = outer.main(['c008', str(output)])
            self.assertEqual(child.call_count, 1)
            self.assertEqual(network.call_count, 0)
            self.assertEqual(frozen, {str(p.relative_to(source)): digest(p)
                                     for p in source.rglob('*') if p.is_file()})
            files = sorted(str(p.relative_to(output)) for p in output.rglob('*') if p.is_file())
            report = read(output / 'alignment_report.json') if 'alignment_report.json' in files else None
            validation = read(output / 'validation.json') if 'validation.json' in files else None
            memory = read(output / 'search_memory.json') if 'search_memory.json' in files else None
            page = (output / 'index.html').read_text() if 'index.html' in files else ''
            evidence = {
                'schema_version': 'ar2s.tests.fixed_replay_baseline.v1',
                'mode': 'simulated_expensive_boundaries_with_recorded_evaluations',
                'entry': 'scripts/astra_sample.py c008 <new-output>',
                'process_boundary': 'subprocess.run replaced; real child alignment called in-process',
                'review_initialization': 'real_constructor_missing_manifest' if missing_review else 'simulated_constructor',
                'child_argparse_and_os_exit_status_tested': False,
                'return_code': result, 'trace': trace, 'child_failure': child_failure,
                'output_exists': output.exists(), 'output_files': files,
                'report': report, 'validation': validation,
                'memory_mode': memory['mode'] if memory else None,
                'new_search': memory['new_search'] if memory else None,
                'page_labeled_fixed': 'CP3-M2：固定 c008 的物理重放' in page,
                'sample_fixture_unchanged': True, 'network_calls': network.call_count,
                'actual_physics_rollouts': 0, 'actual_rendered_images_or_videos': 0,
                'model': None, 'prompt_consumed': None,
                'stderr_nonempty': bool(stderr.getvalue()),
                'source_sha256': {str(p.relative_to(ROOT)): digest(p) for p in [
                    ROOT / 'scripts/astra_sample.py', ROOT / 'scripts/astra_replay_c008.py',
                    ROOT / 'ar2s/astra63/grasp_alignment_review/selection.py',
                    HISTORY / 'selected_alignment.json',
                    *[HISTORY / 'candidates' / cid / 'evaluation.json' for cid in evaluations]]},
            }
            return evidence

    def test_normal_completion_replays_saved_evaluation_through_caller(self):
        e = self.run_case()
        self.assertEqual(e['return_code'], 0)
        self.assertEqual([x for x in e['trace'] if x.startswith('execute:')], ['execute:c000', 'execute:c008'])
        self.assertEqual(e['trace'].count('review:init'), 1)
        self.assertTrue(e['report']['task_accepted'])
        self.assertTrue(e['report']['states_byte_identical'])
        self.assertEqual(e['report']['new_model_calls'], 0)
        self.assertEqual(e['report']['physics_rollouts'], 1)  # declared recipe, execution is mocked
        self.assertEqual(e['validation']['status'], 'not_performed')
        self.assertEqual(e['memory_mode'], 'fixed_replay')
        self.assertFalse(e['new_search'])
        self.assertTrue(e['page_labeled_fixed'])
        self.assertFalse(e['stderr_nonempty'])
        retain('B1-sim', e)

    def test_fixed_c008_refuses_another_working_multiplier_before_execution(self):
        e = self.run_case(multiplier=2)
        self.assertEqual(e['return_code'], 1)
        self.assertIn('requires 0.75 working friction', e['child_failure'][0]['message'])
        self.assertFalse(e['output_exists'])
        self.assertFalse(any(item.startswith('execute:') for item in e['trace']))

    def test_missing_review_assets_currently_fail_after_execution(self):
        e = self.run_case(missing_review=True)
        self.assertEqual(e['return_code'], 1)
        self.assertTrue(e['stderr_nonempty'])
        self.assertEqual(e['child_failure'][0]['type'], 'ValueError')
        self.assertIn('Cannot identify fine-mask manifest', e['child_failure'][0]['message'])
        # Characterize the pre-D18 defect; change this assertion only when D18
        # is deliberately implemented, retaining the Phase 2 evidence file.
        self.assertLess(e['trace'].index('evaluate:c008'), e['trace'].index('review:init'))
        self.assertTrue(e['output_exists'])
        self.assertTrue(e['report']['task_accepted'])
        self.assertNotIn('index.html', e['output_files'])
        self.assertNotIn('render.json', e['output_files'])
        retain('B2-missing-review-before', e)

    def test_task_failure_remains_nonzero_even_after_page_publication(self):
        e = self.run_case(task_failed=True)
        self.assertEqual(e['return_code'], 1)
        self.assertFalse(e['report']['task_accepted'])
        self.assertTrue(e['report']['states_byte_identical'])
        self.assertTrue(e['page_labeled_fixed'])
        self.assertEqual(e['child_failure'][0]['type'], 'ValueError')
        retain('B1-task-rejection', e)

    def test_changed_state_bytes_remain_nonzero_even_when_task_passes(self):
        e = self.run_case(changed_states=True)
        self.assertEqual(e['return_code'], 1)
        self.assertTrue(e['report']['task_accepted'])
        self.assertFalse(e['report']['states_byte_identical'])
        self.assertTrue(e['page_labeled_fixed'])
        self.assertEqual(e['child_failure'][0]['type'], 'ValueError')
        retain('B2-state-mismatch', e)

    def test_changed_historical_input_stops_before_execution(self):
        e = self.run_case(corrupt_source=True)
        self.assertEqual(e['return_code'], 1)
        self.assertEqual(e['trace'], ['launch:c008'])
        self.assertFalse(e['output_exists'])
        self.assertIsNone(e['report'])
        self.assertIn('Changed historical artifact', e['child_failure'][0]['message'])
        retain('B2-changed-source', e)

    def test_actual_cli_dry_run_and_existing_output_exit_codes(self):
        # A real OS process verifies the public CLI without invoking physics.
        with tempfile.TemporaryDirectory(prefix='ar2s-phase2-cli-') as temporary:
            output = Path(temporary) / 'new'
            command = [sys.executable, '-B', str(ROOT / 'scripts/astra_sample.py'), 'c008', str(output)]
            preview = subprocess.run(command + ['--dry-run'], cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn('astra_replay_c008.py', preview.stdout)
            self.assertFalse(output.exists())
            output.mkdir()
            refused = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=15)
            self.assertEqual(refused.returncode, 1)
            self.assertIn('Choose a new directory', refused.stderr)
            self.assertEqual(list(output.iterdir()), [])
            retain('B2-cli-guard', {
                'mode': 'real_cli_process_dry_run_and_input_rejection',
                'dry_run_exit': preview.returncode, 'existing_output_exit': refused.returncode,
                'output_unchanged': True, 'new_model_calls': 0, 'new_physics_rollouts': 0,
            })

    def test_saved_c008_c009_selection_uses_real_v2_policy(self):
        paths = [HISTORY / 'candidates' / cid / 'evaluation.json' for cid in ('c008', 'c009')]
        history = [read(p) for p in paths]
        result = select(history)
        self.assertLess(history[1]['fit_loss'], history[0]['fit_loss'])
        self.assertEqual(result['selected_candidate'], 'c008')
        self.assertEqual(result['status'], 'accepted_task_result')
        self.assertFalse(result['candidates'][1]['accepted'])
        self.assertEqual(read(HISTORY / 'selection_v1/selected_alignment.json')['candidate_id'], 'c009')
        self.assertTrue(read(HISTORY / 'selected_alignment.json')['posthoc_selection'])
        self.assertFalse(read(HISTORY / 'selected_alignment.json')['locked_before_validation'])
        self.assertEqual(read(HISTORY / 'validation.json')['status'], 'not_evaluated')
        retain('B3-recorded-selection', {
            'mode': 'recorded_evaluation_replay_with_current_selection_code',
            'result': result, 'new_model_calls': 0, 'new_physics_rollouts': 0,
            'input_sha256': {str(p.relative_to(ROOT)): digest(p) for p in paths},
        })


if __name__ == '__main__':
    unittest.main()
