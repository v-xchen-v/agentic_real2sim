"""Exercise the CLI as a caller would, without model requests, physics or rendering."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import astra_pipeline as pipeline


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def fake_delivery(root, passed):
    cid = 'c002' if passed else 'c000'
    status = 'accepted_task_result' if passed else 'diagnostic_only_no_task_success'
    scene = f'candidates/{cid}/cache/scene.mjb'
    write(root/'selected_alignment.json', dict(candidate_id=cid, status=status))
    write(root/'validation.json', dict(selected_candidate=cid))
    write(root/'alignment_report.json', dict(selected_candidate=cid, selection_status=status,
          task_success_demonstrated=passed, stop_reason='astra_stop',
          friction_sweep=dict(task_success_demonstrated=not passed)))
    for path in ('index.html', 'videos/ext1.mp4', 'videos/ext2.mp4', scene,
                 f'candidates/{cid}/cache/states.npz', f'candidates/{cid}/cache/contacts.npz'):
        write(root/path, 'fixture')
    assets = [dict(path=str(path.relative_to(root)), bytes=path.stat().st_size,
                   sha256=hashlib.sha256(path.read_bytes()).hexdigest())
              for path in root.rglob('*') if path.is_file()]
    write(root/'alignment_package.json', dict(selected_candidate=cid, loadable_scene=scene,
          viewer='index.html', assets=assets))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()/'experiment'
        self.inputs = self.root/'inputs.json'
        self.progress = self.root/'pipeline.json'
        write(self.inputs, dict(cp1_package='../shared/cp1/scene_package.json',
              prepared='../shared/episode', stereo='../shared/stereo.json',
              coarse_annotations='../shared/labels', baseline='cp2/m5/replay_run.json',
              background='fine/background_package.json'))
        self.calls = []
        self.fail = None
        self.available = True
        self.pass_task = False
        self.mode = 'rebuild'
        for mock in (patch.object(pipeline, 'check_cp2_inputs'),
                     patch.object(pipeline, 'verify_alignment'),
                     patch.object(pipeline, 'run_command', side_effect=self.launch)):
            mock.start()
            self.addCleanup(mock.stop)

    def reuse(self):
        self.mode = 'reuse'
        for path in ('cp2/m5/replay_run.json', 'fine/background_package.json', 'motion/observations.json'):
            write(self.root/path, {})

    def invoke(self, *args, expected=0):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = pipeline.main(['--inputs', str(self.inputs), '--mode', self.mode, *args])
        self.assertEqual(code, expected, output.getvalue())
        return output.getvalue()

    def launch(self, cmd, **kwargs):
        self.assertTrue(kwargs['check'])
        flag = next(flag for flag in ('--output', '--annotate-output', '--finalize-observations') if flag in cmd)
        directory = Path(cmd[cmd.index(flag)+1])
        name = str(directory.relative_to(self.root))
        self.calls.append((name, cmd))
        if self.fail == name:
            raise subprocess.CalledProcessError(2, cmd)
        if name == 'search':
            fake_delivery(directory, self.pass_task)
        elif name == 'published':
            write(directory/'working_friction.json', dict(
                status='provisional_working_candidate' if self.available else 'unavailable'))
        else:
            file = {'cp2/m1': 'replay_inputs.json', 'cp2/m2': 'physics_assets.json',
                    'cp2/m3': 'sim_scene.json', 'cp2/m4': 'preflight.json', 'cp2/m5': 'replay_run.json',
                    'cp2/robot_alignment': 'robot_alignment.json',
                    'cp2/m6': 'replay_review.json', 'cp2/colored': 'textured_review.json',
                    'cp2/m7': 'background_package.json', 'masks': 'annotations.json',
                    'fine': 'background_package.json', 'motion': 'observations.json',
                    'scan': 'identification.json'}[name]
            write(directory/file, {})

    def test_preview_runs_no_commands_and_does_not_reserve_outputs(self):
        preview = self.invoke('--dry-run')
        self.assertEqual(preview.count(' -m ar2s.astra63.'), 15)
        self.assertNotIn('--mask-repair-budget', preview)
        self.assertEqual(list(self.root.iterdir()), [self.inputs])
        self.assertFalse(self.calls)

    def test_mask_repair_budget_only_reaches_masks_and_is_fixed_across_resume(self):
        budget = ('--mask-repair-budget', '3')
        self.assertEqual(self.invoke(*budget, '--dry-run').count('--mask-repair-budget 3'), 1)
        self.fail = 'masks'
        self.invoke(*budget, '--until', 'fine', expected=1)
        self.assertEqual(pipeline.read(self.progress)['config']['mask_repair_budget'], 3)
        self.assertEqual(self.calls[-1][1][-2:], list(budget))
        self.fail = None
        for changed in ((), ('--mask-repair-budget', '4')):
            self.assertIn('budget changed', self.invoke('--resume', *changed, expected=1))
        self.invoke('--resume', *budget)
        self.invoke('--resume', *budget)
        self.assertEqual([name for name, _ in self.calls[9:]], ['masks', 'masks', 'fine'])
        self.assertEqual([name for name, cmd in self.calls if budget[0] in cmd], ['masks', 'masks'])

    def test_legacy_progress_allows_only_zero_mask_repair_budget(self):
        self.invoke('--until', 'cp2')
        state = pipeline.read(self.progress)
        del state['config']['mask_repair_budget']
        write(self.progress, state)
        self.invoke('--resume', '--mask-repair-budget', '1', '--until', 'fine', expected=1)
        self.invoke('--resume', '--until', 'masks')
        self.assertEqual(len(self.calls), 10)
        self.assertNotIn('--mask-repair-budget', self.calls[-1][1])

    def test_negative_or_reuse_mask_budget_rejected_before_running(self):
        for mode, value in (('rebuild', '-1'), ('reuse', '1')):
            self.mode = mode
            with self.assertRaises(SystemExit) as error:
                self.invoke('--mask-repair-budget', value)
            self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.calls)
        self.assertFalse(self.progress.exists())

    def test_rebuild_wiring_and_separate_diagnostic_delivery(self):
        self.invoke('--friction-sweep', '2')
        self.assertEqual([name for name, _ in self.calls],
                         ['cp2/m1', 'cp2/m2', 'cp2/m3', 'cp2/m4', 'cp2/robot_alignment', 'cp2/m5', 'cp2/m6', 'cp2/colored',
                          'cp2/m7', 'masks', 'fine', 'motion', 'scan', 'published', 'search'])
        for _, cmd in self.calls[9:]:
            self.assertEqual(cmd[cmd.index('--inputs')+1], str(self.inputs))
        for i, flag, source in ((10, '--annotations', 'masks/annotations.json'),
                                (12, '--observations', 'motion/observations.json'),
                                (13, '--publish-from', 'scan/identification.json'),
                                (14, '--m8', 'published')):
            cmd = self.calls[i][1]
            self.assertEqual(cmd[cmd.index(flag)+1], str(self.root/source))
        self.assertEqual(self.calls[-1][1][-2:], ['--friction-sweep', '2'])
        summary = pipeline.read(self.progress)['delivery']
        self.assertFalse(summary['primary_task_success'])
        self.assertTrue(summary['friction_sweep']['task_success_demonstrated'])

    def test_alignment_can_stop_resume_and_recheck_before_m5(self):
        self.invoke('--until', 'robot_alignment')
        self.assertEqual(self.calls[-1][0], 'cp2/robot_alignment')
        self.assertEqual(len(self.calls), 5)
        self.assertEqual(pipeline.read(self.progress)['completed'][-1], 'robot_alignment')
        self.invoke('--resume')
        with patch.object(pipeline, 'verify_alignment', side_effect=ValueError('bad alignment')):
            self.assertIn('bad alignment', self.invoke('--resume', '--until', 'cp2', expected=1))
        self.assertEqual(len(self.calls), 5)
        self.invoke('--resume', '--until', 'cp2')
        self.assertEqual(self.calls[5][0], 'cp2/m5')

    def test_failed_alignment_cannot_reach_m5_or_repeat_m4(self):
        self.fail = 'cp2/robot_alignment'
        self.invoke('--until', 'cp2', expected=1)
        self.assertEqual(pipeline.read(self.progress)['current'], 'robot_alignment')
        self.assertEqual(len(self.calls), 5)
        self.fail = None
        self.invoke('--resume')
        self.assertEqual(self.calls[5][0], 'cp2/robot_alignment')
        self.assertEqual(self.calls[6][0], 'cp2/m5')

    def test_recover_published_checkpoint_without_rerendering(self):
        self.invoke('--until', 'robot_alignment')
        state = pipeline.read(self.progress)
        state['current'] = state['completed'].pop()
        write(self.progress, state)
        with patch.object(pipeline, 'verify_alignment') as validate:
            self.invoke('--resume')
            validate.assert_called_once()
        self.assertEqual(len(self.calls), 5)
        self.assertIsNone(pipeline.read(self.progress)['current'])

    def test_legacy_cp2_preserves_progress_without_claiming_alignment(self):
        self.invoke('--until', 'cp2')
        state = pipeline.read(self.progress)
        del state['config']['robot_alignment']
        state['completed'].remove('robot_alignment')
        write(self.progress, state)
        self.invoke('--resume')
        self.assertEqual(pipeline.read(self.progress), state)
        self.assertIn('Legacy run', self.invoke('--resume', '--until', 'robot_alignment', expected=1))

    def test_preflight_stops_and_does_not_repeat_previous_steps(self):
        self.fail = 'cp2/m4'
        self.invoke('--until', 'cp2', expected=1)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(pipeline.read(self.progress)['current'], 'cp2/m4')
        self.assertEqual(pipeline.read(self.progress)['exit_code'], 2)
        self.fail = None
        self.invoke('--resume')
        self.assertNotIn('exit_code', pipeline.read(self.progress))
        self.assertEqual([name for name, _ in self.calls[4:]],
                         ['cp2/m4', 'cp2/robot_alignment', 'cp2/m5', 'cp2/m6', 'cp2/colored', 'cp2/m7'])
        self.invoke('--resume')
        self.assertEqual(len(self.calls), 10)

    def test_partial_motion_uses_offline_finalization_only(self):
        self.fail = 'motion'
        self.invoke('--until', 'motion', expected=1)
        write(self.root/'motion/observations.json', {})
        self.fail = None
        self.invoke('--resume')
        self.assertIn('--finalize-observations', self.calls[-1][1])
        self.assertEqual(sum('--annotate-output' in cmd for _, cmd in self.calls), 2)

    def test_m9_resume_preserves_budget_then_checks_delivery_without_relaunch(self):
        self.reuse()
        self.fail = 'search'
        self.invoke(expected=1)
        write(self.root/'search/experiment.json', {})
        self.invoke('--resume', '--friction-sweep', '1', expected=1)
        self.assertEqual(len(self.calls), 3)
        self.fail = None
        self.pass_task = True
        self.invoke('--resume')
        self.assertTrue(pipeline.read(self.progress)['delivery']['primary_task_success'])
        self.invoke('--resume')
        (self.root/'search/videos/ext1.mp4').write_text('replaced')
        self.invoke('--resume', expected=1)
        self.assertEqual([name for name, _ in self.calls], ['scan', 'published', 'search', 'search'])

    def test_unavailable_friction_never_launches_search(self):
        self.reuse()
        self.available = False
        self.assertIn('No M8 working friction', self.invoke(expected=1))
        self.invoke('--resume', expected=1)
        self.assertEqual([name for name, _ in self.calls], ['scan', 'published'])

    def test_missing_reuse_inputs_and_unowned_outputs_stop_before_spending(self):
        self.mode = 'reuse'
        self.invoke(expected=1)
        self.reuse()
        (self.root/'search').mkdir()
        self.invoke(expected=1)
        (self.root/'search').rmdir()
        (self.root/'published').symlink_to(self.root.parent/'absent')
        self.invoke(expected=1)
        self.assertFalse(self.progress.exists())
        self.assertFalse(self.calls)

    def test_resume_rejects_missing_or_swapped_inputs_and_unordered_history(self):
        self.reuse()
        self.invoke('--until', 'scan')
        self.invoke(expected=1)
        initial = pipeline.read(self.inputs)
        write(self.inputs, dict(initial, prepared='../different'))
        self.invoke('--resume', '--until', 'publish', expected=1)
        write(self.inputs, initial)
        state = pipeline.read(self.progress)
        write(self.progress, dict(state, completed=['publish']))
        self.invoke('--resume', expected=1)
        write(self.progress, state)
        (self.root/'scan/identification.json').unlink()
        self.invoke('--resume', '--until', 'publish', expected=1)
        self.assertEqual(len(self.calls), 1)

    def test_explicit_extension_after_scan_and_dry_resume(self):
        self.reuse()
        self.invoke('--until', 'scan')
        before = self.progress.read_bytes()
        preview = self.invoke('--resume', '--until', 'search', '--dry-run')
        self.assertEqual(preview.count(' -m ar2s.astra63.'), 2)
        self.assertEqual(before, self.progress.read_bytes())
        self.invoke('--resume')
        self.invoke('--resume', '--until', 'publish')
        self.invoke('--resume', '--until', 'scan', expected=1)
        self.assertEqual([name for name, _ in self.calls], ['scan', 'published'])

    def test_second_resume_cannot_run_while_first_owns_the_directory(self):
        self.reuse()
        with patch.object(pipeline, 'run_command') as child:
            def launch(cmd, **kwargs):
                self.assertIn('Already running', self.invoke('--resume', expected=1))
                self.launch(cmd, **kwargs)
            child.side_effect = launch
            self.invoke('--until', 'scan')
            self.assertEqual(child.call_count, 1)

    def test_failed_masks_reuse_same_directory_without_starting_motion(self):
        self.fail = 'masks'
        self.invoke('--until', 'masks', expected=1)
        write(self.root/'masks/annotations.json', {})
        self.fail = None
        self.invoke('--resume')
        self.assertEqual(self.calls[-2], self.calls[-1])
        self.assertEqual(len(self.calls), 11)

    def test_zero_exit_without_handoff_is_not_a_completed_step(self):
        self.reuse()
        with patch.object(pipeline, 'run_command') as child:
            self.assertIn('Missing scan handoff', self.invoke(expected=1))
            self.assertEqual(child.call_count, 1)
            self.assertEqual(pipeline.read(self.progress)['completed'], [])
