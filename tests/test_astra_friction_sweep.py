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
from astra_history_fixture import seed_scene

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
        # Replay just the two failed translations as proposals from zero.
        for i, row in enumerate(self.history[1:], 1):
            delta = [1000 * x for x in row['translation_world_m']]
            row.update(id=f'c{i:03d}', proposal=dict(self.success['proposal'], delta_world_mm=delta))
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

    def prepare_search(self, *, stopped=True):
        attempts = [dict(call=i, status='accepted', candidate=row['id'], proposal=row['proposal'])
                    for i, row in enumerate(self.history[1:])]
        state = dict(candidates=self.history, attempts=attempts, stale=0)
        if stopped:
            stop = dict(self.source['proposal'], decision='stop', delta_world_mm=[0, 0, 0])
            attempts.append(dict(call=len(attempts), status='stop', proposal=stop))
            state['stop_reason'] = 'astra_stop'
        state['calls'] = len(attempts)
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
        seed_scene(self.out / 'candidates' / search.best(self.history)['id'])
        self.exp.working_friction = dict(id='mu_0p75', multiplier=0.75, identification_status='range_only')
        self.exp.observations, self.exp.features, self.exp.m8config = [], {}, {}
        self.exp.payload = {'cameras': {'ext1': {}, 'ext2': {}}}
        return state

    def resume_search(self, budget=2):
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
            report = search.run(self.out, friction_sweep=budget)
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

    def test_conflicting_verdict_cannot_spend_a_second_attempt(self):
        self.outcomes = [self.success, self.failed]
        result = fallback.sweep(self.exp, self.out, self.history)
        path = self.out / result['attempts'][0]['evaluation']
        report = self.out / 'alignment_report.json'
        pending = report.read_bytes()
        original = path.read_bytes()
        for key in ('placement_success', 'lift_and_hold', 'task_success',
                    'final_settled_in_assumed_bowl', 'gripper_released'):
            with self.subTest(key=key):
                ev = load_json(path)
                task = ev['task']
                owner = task if key in task else task['containment']
                owner[key] = False
                write_json(path, ev)
                try:
                    with self.assertRaisesRegex(ValueError, 'task evidence'):
                        fallback.sweep(self.exp, self.out, self.history)
                    self.assertEqual(report.read_bytes(), pending)
                    self.assertEqual(len(self.trials), 1)
                finally:
                    path.write_bytes(original)
        self.assertEqual(fallback.sweep(self.exp, self.out, self.history), result)
        self.assertEqual(len(self.trials), 1)

    def test_unearned_stop_blocks_sweep_before_and_after_selection(self):
        state = self.prepare_search(stopped=False)
        chosen = search.best(self.history)
        selected = self.out / 'selected_alignment.json'
        history = self.out / 'search_history.json'
        self.outcomes = [self.success]
        for reason in ('no_improvement_patience', 'budget_exhausted'):
            write_json(history, dict(state, stop_reason=reason))
            before = history.read_bytes()
            for locked in (False, True):
                with self.subTest(reason=reason, locked=locked):
                    if locked:
                        write_json(selected, dict(candidate_id=chosen['id'], stop_reason=reason,
                                                  translation_world_m=chosen['translation_world_m'],
                                                  status=search.select(self.history)['status'],
                                                  locked_before_validation=True,
                                                  selection_rule=search.CONFIG['selection_policy']))
                    with self.assertRaisesRegex(ValueError, reason):
                        self.resume_search()
                    self.assertEqual(history.read_bytes(), before)
                    self.assertEqual(selected.exists(), locked)
                    self.assertFalse(self.trials)
                    self.assertFalse((self.out / 'alignment_report.json').exists())
            selected.unlink(missing_ok=True)

    def test_recovery_cannot_reseal_wrong_holdout_or_broken_scene(self):
        self.prepare_search()
        self.outcomes = [self.success]
        result = self.resume_search()
        page = self.out / 'index.html'
        package = self.out / 'alignment_package.json'
        prior = package.read_bytes()
        report = (self.out / 'alignment_report.json').read_bytes()
        scene = self.out / load_json(package)['loadable_scene']
        holdout = self.out / 'validation.json'
        page.unlink()
        for path, replacement in ((holdout, b'{"selected_candidate":"c007"}'),
                                  (holdout, b'{"selected_candidate":"c002","loss":0}'),
                                  (holdout, None), (scene, None), (scene, b'foreign scene')):
            with self.subTest(path=path, replacement=replacement):
                original = path.read_bytes()
                if replacement is None:
                    path.unlink()
                else:
                    path.write_bytes(replacement)
                try:
                    with self.assertRaisesRegex(ValueError, path.name):
                        self.resume_search()
                    self.assertFalse(page.exists())
                    self.assertEqual(package.read_bytes(), prior)
                    self.assertEqual((self.out / 'alignment_report.json').read_bytes(), report)
                finally:
                    path.write_bytes(original)
        self.assertEqual(self.resume_search(), result)
        self.assertEqual(package.read_bytes(), prior)
        self.assertEqual(len(self.trials), 1)

    def test_partial_delivery_checks_primary_inputs_before_sweep(self):
        self.prepare_search()
        self.outcomes = [self.success]
        holdout = self.out / 'validation.json'
        write_json(holdout, dict(selected_candidate='c007'))
        with self.assertRaisesRegex(ValueError, 'validation.json'):
            self.resume_search()
        holdout.unlink()
        scene = self.out / 'candidates' / self.source['id'] / 'cache/scene.mjb'
        scene.write_bytes(b'foreign scene')
        with self.assertRaisesRegex(ValueError, 'scene.mjb'):
            self.resume_search()
        self.assertFalse(self.trials)
        self.assertFalse((self.out / 'alignment_report.json').exists())

    def test_only_recorded_calls_exhaust_the_budget(self):
        state = self.prepare_search(stopped=False)
        history = self.out / 'search_history.json'
        limit = search.CONFIG['max_model_calls']
        attempts = state['attempts']
        attempts.extend(dict(call=i, status='rejected_or_call_failed', reason='Increment exceeds bound')
                        for i in range(len(attempts), limit))
        state.update(calls=limit, stale=0, stop_reason='budget_exhausted')
        write_json(history, dict(state, attempts=attempts[:-1]))
        self.outcomes = [self.success]
        with self.assertRaisesRegex(ValueError, 'budget_exhausted'):
            self.resume_search()
        self.assertFalse(self.trials)
        write_json(history, dict(state, attempts=attempts))
        self.assertEqual(self.resume_search()['stop_reason'], 'budget_exhausted')
        self.assertEqual(len(self.trials), 1)

    def test_no_sweep_still_protects_the_published_selection(self):
        self.prepare_search()
        report = self.resume_search(budget=0)
        self.assertNotIn('friction_sweep', report)
        self.assertEqual(self.resume_search(budget=0), report)
        page = self.out / 'index.html'
        page.unlink()
        write_json(self.out / 'validation.json', dict(selected_candidate='c007'))
        with self.assertRaisesRegex(ValueError, 'validation.json'):
            self.resume_search(budget=0)
        self.assertFalse(page.exists())
        self.assertFalse(self.trials)

    def test_false_patience_cannot_select_or_reserve_a_sweep(self):
        state = self.prepare_search(stopped=False)
        state['stale'] = search.CONFIG['patience']
        self.assertIs(search.best(self.history), self.source)
        self.outcomes = [self.success]
        history = self.out / 'search_history.json'
        for stopped in (False, True):
            with self.subTest(saved_stop=stopped):
                if stopped:
                    state['stop_reason'] = 'no_improvement_patience'
                write_json(history, state)
                before = history.read_bytes()
                with self.assertRaisesRegex(ValueError, 'search_history.json.*stale'):
                    self.resume_search()
                self.assertEqual(history.read_bytes(), before)
                self.assertFalse(self.trials)
                for name in ('selected_alignment.json', 'alignment_report.json', 'friction_sweep'):
                    self.assertFalse((self.out / name).exists())

    def check_rejected_history(self, state, message):
        def snapshot():
            return {p: p.read_bytes() for p in self.out.rglob('*') if p.is_file()}

        write_json(self.out / 'search_history.json', state)
        before = snapshot()
        with (patch.object(fallback, 'sweep', side_effect=AssertionError('unexpected sweep')),
              self.assertRaisesRegex(ValueError, 'search_history.json.*' + message)):
            self.resume_search()
        self.assertEqual(snapshot(), before)
        self.assertFalse(self.trials)

    def test_saved_stop_must_pass_the_live_validator_before_sweep(self):
        state = self.prepare_search()
        attempt = state['attempts'][-1]
        original = attempt['proposal']
        self.outcomes = [self.success]
        for change in (dict(delta_world_mm=[11, 0, 0]), dict(parent_candidate_id='absent'),
                       dict(comparison_candidate_ids=['unknown'])):
            with self.subTest(change=change):
                attempt['proposal'] = dict(original, **change)
                self.check_rejected_history(state, 'stop')
        attempt['proposal'] = dict(original, delta_world_mm=[0.5, 0, 0])
        write_json(self.out / 'search_history.json', state)
        self.assertEqual(self.resume_search()['stop_reason'], 'astra_stop')
        self.assertEqual(len(self.trials), 1)

    def test_invalid_attempts_cannot_exhaust_budget_and_start_sweep(self):
        state = self.prepare_search(stopped=False)
        attempts = state['attempts']
        limit = search.CONFIG['max_model_calls']
        attempts.extend(dict(call=i, status='rejected_or_call_failed', reason='failed')
                        for i in range(len(attempts), limit))
        state.update(calls=limit, stop_reason='budget_exhausted')
        self.outcomes = [self.success]
        stop = dict(self.source['proposal'], decision='stop', delta_world_mm=[0, 0, 0])
        for replacement in (dict(call=2), dict(call=2, status='unknown'),
                            dict(call=2, status='stop', proposal=stop)):
            with self.subTest(status=replacement.get('status')):
                self.check_rejected_history(dict(state, attempts=attempts[:2] + [replacement] + attempts[3:]),
                                            'budget_exhausted')
        extra = dict(attempts[-1], call=limit)
        self.check_rejected_history(dict(state, calls=limit + 1, attempts=attempts + [extra]), 'budget_exhausted')

    def test_sweep_cannot_use_a_move_that_differs_from_its_approval(self):
        state = self.prepare_search()
        move = dict(state['attempts'][1]['proposal'], delta_world_mm=[8, 1, 0])
        state['attempts'][1]['proposal'] = move
        self.check_rejected_history(state, 'c002.*proposal')
        # Matching proposal copies still have to explain the evaluated displacement.
        state['candidates'][2]['proposal'] = move
        self.check_rejected_history(state, 'c002.*translation_world_m')

    def test_saved_stop_cannot_disagree_with_the_call_file(self):
        state = self.prepare_search()
        saved = self.out / 'calls/002/proposal.json'
        saved.parent.mkdir(parents=True)
        write_json(saved, self.source['proposal'])
        self.check_rejected_history(state, 'calls/002/proposal.json')

    def test_corrupt_last_call_cannot_trigger_sweep_but_real_rejection_can(self):
        state = self.prepare_search(stopped=False)
        state['attempts'].extend(dict(call=i, status='rejected_or_call_failed', reason='failed')
                                 for i in range(state['calls'], 11))
        state['calls'] = 11
        history = self.out / 'search_history.json'
        write_json(history, state)
        saved = self.out / 'calls/011/proposal.json'
        saved.parent.mkdir(parents=True)
        saved.write_text('{"decision":')
        with self.assertRaisesRegex(ValueError, 'calls/011/proposal.json'):
            self.resume_search()
        self.assertEqual(load_json(history), state)
        self.assertFalse(self.trials)
        self.assertFalse((self.out / 'selected_alignment.json').exists())
        self.assertFalse((self.out / 'alignment_report.json').exists())

        write_json(saved, dict(self.source['proposal'], delta_world_mm=[11, 0, 0]))
        self.outcomes = [self.success]
        for _ in range(2):
            self.assertEqual(self.resume_search()['stop_reason'], 'budget_exhausted')
            self.assertEqual(load_json(history)['calls'], 12)
            self.assertEqual(len(self.trials), 1)

    def test_pending_sweep_rejects_inconsistent_fit_before_another_replay(self):
        self.outcomes = [self.failed, self.success]
        with patch.object(fallback, 'check_evidence', side_effect=InterruptedError), self.assertRaises(InterruptedError):
            fallback.sweep(self.exp, self.out, self.history)
        report = self.out / 'alignment_report.json'
        first = load_json(report)['friction_sweep']['pending']
        path = self.out / 'friction_sweep' / first / 'evaluation.json'
        write_json(path, dict(load_json(path), fit_loss=0.))
        before = report.read_bytes()
        with self.assertRaisesRegex(ValueError, 'fit_loss'):
            fallback.sweep(self.exp, self.out, self.history)
        self.assertEqual(report.read_bytes(), before)
        self.assertEqual(len(self.trials), 1)

    def test_three_non_improvements_release_one_sweep_after_restart(self):
        # All four moves failed the task. The last three fit worse than c001.
        self.history = [self.zero]
        parts = self.failed['fit_components']
        for i, x in enumerate((-7, -8, -9, -10), 1):
            proposal = dict(self.success['proposal'], delta_world_mm=[x, -6, 0])
            delta = search.validate(proposal, self.history).tolist()
            scores = dict(parts, fit=dict(parts['fit'], loss=float(i)))
            self.history.append(dict(self.failed, id=f'c{i:03d}', proposal=proposal, translation_world_m=delta,
                                     fit_loss=float(i), fit_components=scores))
        state = self.prepare_search(stopped=False)
        state.update(stale=3, stop_reason='no_improvement_patience')
        write_json(self.out / 'search_history.json', state)
        self.outcomes = [self.success]
        for _ in range(2):
            report = self.resume_search()
            self.assertEqual(report['stop_reason'], 'no_improvement_patience')
            self.assertEqual(report['friction_sweep']['source_candidate'], 'c001')
            self.assertEqual(len(self.trials), 1)
