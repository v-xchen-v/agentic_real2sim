"""Exercise the conditional M9 sweep using recorded outcomes, without new physics or requests."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json
from ar2s.astra63.grasp_alignment import friction_sweep as fallback, search
from ar2s.astra63.grasp_alignment.review import Review
from ar2s.astra63.parameter_identification.working_friction import read_handoff

SAMPLE = Path(__file__).resolve().parents[1] / 'samples/droid_one_rpl'
M8 = SAMPLE / 'cp2_m8_parameter_identification'
M9 = SAMPLE / 'cp2_m9_grasp_alignment'


class FrictionSweep(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        manifest = load_json(M8 / 'identification.json')
        handoff = read_handoff(M8, manifest)
        working, = handoff['candidate_inputs']
        self.exp = SimpleNamespace(m8=M8, manifest=manifest, working=working,
                                   override=load_json(M8 / working['override']['path']),
                                   near_multipliers=handoff['near_equivalent_grid_multipliers'],
                                   friction_sweep=2)
        rows = load_json(M9 / 'search_history.json')['candidates']
        self.zero, self.success, self.failed = rows[0], rows[1], rows[2]
        self.source = rows[9]  # Low fit loss but failed sustained lift.
        self.history = [self.zero, self.failed, self.source]
        self.outcomes = []
        self.trials = []
        for name, effect in [('execute', self.execute), ('evaluate', self.evaluate)]:
            stub = patch.object(fallback, name, side_effect=effect)
            stub.start()
            self.addCleanup(stub.stop)

    def execute(self, exp, folder, delta, *, override):
        self.assertEqual(exp.override['multiplier'], 0.75)
        self.trials.append((override['multiplier'], delta))
        folder.mkdir(parents=True)
        write_json(folder / 'override.json', dict(translation_world_m=delta, friction=override))
        (folder / 'cache').mkdir()
        run = {}
        for name, key in [('states.npz', 'states'), ('contacts.npz', 'contacts'), ('scene.mjb', 'model')]:
            data = f'{folder.name}/{name}'.encode()
            (folder / 'cache' / name).write_bytes(data)
            run[key + '_sha256'] = sha256(data).hexdigest()
        write_json(folder / 'run.json', run)

    def evaluate(self, exp, folder, delta, result):
        ev = dict(self.outcomes.pop(0), id=folder.name, translation_world_m=delta)
        write_json(folder / 'evaluation.json', ev)
        return ev

    def test_earlier_success_skips_sweep_even_if_last_failed(self):
        with patch.object(fallback, 'alternatives', side_effect=AssertionError):
            result = fallback.sweep(self.exp, self.out, [self.zero, self.success, self.source])
        self.assertEqual(result['stop_reason'], 'primary_success')
        self.assertFalse(self.trials)

    def test_no_eligible_nonzero_translation(self):
        result = fallback.sweep(self.exp, self.out, [self.zero, dict(self.source, eligible=False)])
        self.assertEqual(result['stop_reason'], 'no_eligible_translation')
        self.assertFalse(self.trials)

    def test_first_success_stops_and_resume_does_not_repeat(self):
        self.outcomes = [self.success]
        result = fallback.sweep(self.exp, self.out, self.history)
        self.assertEqual(result, fallback.sweep(self.exp, self.out, self.history))
        self.assertEqual(result['selected_multiplier'], 2)
        self.assertEqual(result['source_candidate'], self.source['id'])
        self.assertEqual(self.trials, [(2, self.source['translation_world_m'])])
        folder = self.out / 'friction_sweep/mu_2p00'
        (folder / 'evaluation.json').unlink()
        with self.assertRaisesRegex(ValueError, 'incomplete sweep'):
            fallback.sweep(self.exp, self.out, self.history)
        self.assertEqual(len(self.trials), 1)

    def test_all_fail_or_budget_runs_out(self):
        for budget, stop, count in [(1, 'budget_exhausted', 1), (5, 'alternatives_exhausted', 2)]:
            with self.subTest(budget=budget):
                self.exp.friction_sweep = budget
                self.outcomes = [self.failed, self.failed]
                out = self.out / str(budget)
                out.mkdir()
                report = fallback.sweep(self.exp, out, self.history)
                self.assertEqual(report['stop_reason'], stop)
                self.assertEqual(len(report['attempts']), count)
                self.assertFalse(report['task_success_demonstrated'])
                self.assertNotIn('selected_multiplier', report)

    def test_invalid_simulation_is_not_a_failed_grasp(self):
        self.outcomes = [dict(valid=False, eligible=False, fit_loss=None, failure='incomplete execution')]
        report = fallback.sweep(self.exp, self.out, self.history)
        self.assertEqual(report['stop_reason'], 'invalid_execution')
        self.assertEqual(fallback.sweep(self.exp, self.out, self.history), report)
        self.assertEqual(len(self.trials), 1)

    def test_pending_trial_needs_task_evidence_before_another_attempt(self):
        self.outcomes = [self.success, self.failed]
        result = fallback.sweep(self.exp, self.out, self.history)
        # The first evaluation was saved, but the final report was not yet written.
        path = self.out / result['attempts'][0]['evaluation']
        report = self.out / 'alignment_report.json'
        before = report.read_bytes()
        original = load_json(path)
        for keys in (('task',), ('task', 'placement_success'), ('task', 'containment', 'gripper_released')):
            with self.subTest(keys=keys):
                ev = load_json(path)
                parent = ev
                for key in keys[:-1]:
                    parent = parent[key]
                del parent[keys[-1]]
                write_json(path, ev)
                try:
                    with self.assertRaisesRegex(ValueError, 'task evidence'):
                        fallback.sweep(self.exp, self.out, self.history)
                    self.assertEqual(report.read_bytes(), before)
                    self.assertEqual(len(self.trials), 1)
                finally:
                    write_json(path, original)
        self.assertEqual(fallback.sweep(self.exp, self.out, self.history), result)
        self.assertEqual(len(self.trials), 1)

    def test_unregistered_sweep_is_not_a_local_result(self):
        other = self.out / 'other'
        other.mkdir()
        self.outcomes = [self.success, self.failed]
        fallback.sweep(self.exp, other, self.history)
        (other / 'friction_sweep').rename(self.out / 'friction_sweep')
        self.trials.clear()
        with self.assertRaisesRegex(ValueError, 'unregistered sweep'):
            fallback.sweep(self.exp, self.out, self.history)
        self.assertFalse(self.trials)
        self.assertFalse((self.out / 'alignment_report.json').exists())

    def test_no_alternative_never_replays_current_multiplier(self):
        self.exp.near_multipliers = [0.75]
        result = fallback.sweep(self.exp, self.out, self.history)
        self.assertEqual(result['stop_reason'], 'alternatives_exhausted')
        self.assertFalse(self.trials)

    def test_changed_alternative_is_rejected_before_execution(self):
        name = 'candidates/mu_2p00/override.json'
        next(item for item in self.exp.manifest['assets'] if item['path'] == name)['sha256'] = 'wrong'
        with self.assertRaisesRegex(ValueError, 'Changed M8 asset'):
            fallback.sweep(self.exp, self.out, self.history)
        self.assertFalse(self.trials)

    def prepare_search(self):
        state = dict(candidates=self.history, attempts=[], calls=4, stale=3, stop_reason='no_improvement_patience')
        write_json(self.out / 'search_history.json', state)
        for row in self.history:
            folder = self.out / 'candidates' / row['id']
            folder.mkdir(parents=True)
            write_json(folder / 'catalogue.json', {})
            write_json(folder / 'evaluation.json', row)
            write_json(folder / 'override.json', dict(translation_world_m=row['translation_world_m'],
                                                       friction=self.exp.override))
        cache = self.out / 'candidates/c000/cache'
        cache.mkdir()
        for key in ('states', 'contacts'):
            (cache / f'{key}.npz').write_bytes(key.encode())
            self.exp.working[key]['sha256'] = sha256(key.encode()).hexdigest()
        self.exp.working_friction = dict(id='mu_0p75', multiplier=0.75, identification_status='range_only')
        self.exp.observations, self.exp.features, self.exp.m8config = [], {}, {}
        self.exp.payload = {'cameras': {'ext1': {}, 'ext2': {}}}
        return state

    def resume_search(self):
        viewer = Review.__new__(Review)
        viewer.exp = self.exp
        def render(output, chosen):
            videos = {}
            (output / 'videos').mkdir()
            for role in self.exp.payload['cameras']:
                name = f'videos/{role}.mp4'
                (output / name).write_bytes(role.encode())
                videos[role] = dict(path=name)
            return videos
        with (redirect_stdout(StringIO()), patch.object(search, 'Experiment', return_value=self.exp),
              patch.object(search, 'Review', return_value=viewer),
              patch.object(viewer, 'sheet'), patch.object(viewer, 'real_sheet'),
              patch.object(viewer, 'render_videos', side_effect=render) as renderer,
              patch.object(search, 'propose', side_effect=AssertionError),
              patch.object(search, 'execute', side_effect=AssertionError),
              patch.object(search, 'score', return_value={}), patch.object(search, 'arrays')):
            had_render = (self.out / 'render.json').exists()
            report = search.run(self.out, friction_sweep=2)
            self.assertEqual(renderer.call_count, int(not had_render))
            return report

    def test_search_keeps_primary_result_separate_and_tries_same_translation_twice(self):
        state = self.prepare_search()
        self.outcomes = [self.failed, self.success]
        report = self.resume_search()
        self.assertEqual(load_json(self.out / 'search_history.json'), state)
        self.assertEqual(report['selection_status'], 'diagnostic_only_no_task_success')
        self.assertFalse(report['task_success_demonstrated'])
        self.assertEqual(report['working_friction']['multiplier'], 0.75)
        sweep = report['friction_sweep']
        self.assertTrue(sweep['task_success_demonstrated'])
        self.assertEqual(sweep['selected_multiplier'], 0.5)
        self.assertEqual(self.trials, [(mu, self.source['translation_world_m']) for mu in (2, 0.5)])
        self.assertEqual(load_json(self.out / 'alignment_report.json')['friction_sweep'], sweep)
        self.assertEqual(report['total_physics_attempts'], 4)
        self.assertTrue(all((self.out / row['evaluation']).is_file() for row in sweep['attempts']))
        page = (self.out / 'index.html').read_text()
        self.assertIn('0.75 倍工作摩擦', page)
        self.assertIn('0.5 倍</a> · 通过任务验收', page)
        self.assertIn('friction_sweep/mu_2p00/evaluation.json', page)

    def test_missing_recorded_trial_cannot_reopen_budget(self):
        self.prepare_search()
        self.outcomes = [self.failed, self.success]
        report = self.resume_search()
        folder = self.out / 'friction_sweep/mu_0p50'
        folder.rename(self.out / 'removed')
        with self.assertRaisesRegex(ValueError, 'missing recorded sweep'):
            self.resume_search()
        self.assertEqual(len(self.trials), 2)
        self.assertEqual(load_json(self.out / 'alignment_report.json'), report)

    def test_missing_primary_evaluation_blocks_sweep(self):
        state = self.prepare_search()
        self.outcomes = [self.success]
        (self.out / 'candidates' / self.source['id'] / 'evaluation.json').unlink()
        with self.assertRaisesRegex(ValueError, 'evaluation.json'):
            self.resume_search()
        self.assertEqual(load_json(self.out / 'search_history.json'), state)
        self.assertFalse(self.trials)
        self.assertFalse((self.out / 'index.html').exists())

    def test_interrupted_trial_is_reserved_even_before_directory_creation(self):
        self.prepare_search()
        with patch.object(fallback, 'execute', side_effect=InterruptedError), self.assertRaises(InterruptedError):
            self.resume_search()
        report = load_json(self.out / 'alignment_report.json')
        self.assertEqual(report['friction_sweep']['pending'], 'mu_2p00')
        with self.assertRaisesRegex(ValueError, 'missing recorded sweep'):
            self.resume_search()
        self.assertFalse(self.trials)

    def test_damaged_sweep_cache_never_republishes_success(self):
        self.prepare_search()
        self.outcomes = [self.success]
        self.resume_search()
        package = self.out / 'alignment_package.json'
        before = package.read_bytes()
        for name in ('states.npz', 'contacts.npz', 'scene.mjb'):
            path = self.out / 'friction_sweep/mu_2p00/cache' / name
            original = path.read_bytes()
            for missing in (True, False):
                with self.subTest(name=name, missing=missing):
                    if missing:
                        path.unlink()
                    else:
                        path.write_bytes(b'wrong')
                    with self.assertRaises(ValueError):
                        self.resume_search()
                    self.assertEqual(before, package.read_bytes())
                    self.assertEqual(len(self.trials), 1)
                    path.write_bytes(original)

    def test_missing_page_is_restored_without_rendering_or_physics(self):
        self.prepare_search()
        self.outcomes = [self.failed, self.success]
        report = self.resume_search()
        page = self.out / 'index.html'
        before = page.read_bytes()
        page.unlink()
        self.assertEqual(self.resume_search(), report)
        self.assertEqual(page.read_bytes(), before)
        self.assertEqual(len(self.trials), 2)
        assets = load_json(self.out / 'alignment_package.json')['assets']
        self.assertIn('index.html', [asset['path'] for asset in assets])

    def test_replaced_video_cannot_be_resealed_on_page_recovery(self):
        self.prepare_search()
        self.outcomes = [self.success]
        result = self.resume_search()
        page = self.out / 'index.html'
        package = self.out / 'alignment_package.json'
        original = package.read_bytes()
        page.unlink()
        video = self.out / 'videos/ext2.mp4'
        video.write_bytes(b'ext1')
        for published in (True, False):
            with self.subTest(published=published):
                if not published:
                    package.unlink()
                with self.assertRaisesRegex(ValueError, 'ext2'):
                    self.resume_search()
                self.assertFalse(page.exists())
                self.assertEqual(package.read_bytes() if package.exists() else None, original if published else None)
        video.write_bytes(b'ext2')
        self.assertEqual(self.resume_search(), result)
        self.assertEqual(package.read_bytes(), original)
        self.assertEqual(len(self.trials), 1)
