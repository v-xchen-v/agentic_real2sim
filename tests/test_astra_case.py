"""DROID case in normal Astra test discovery. No ignored sample caches or model service."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import astra_case as case
from scripts import astra_case_checks as checks


class DroidCaseTests(unittest.TestCase):
    def test_tracked_sample_and_review_materials(self):
        with tempfile.TemporaryDirectory() as temp, patch('socket.socket.connect', side_effect=AssertionError('network')):
            root = Path(temp)
            rows = case.evaluate(out=root)
            self.assertEqual(len(rows), 21)
            self.assertEqual({r['key']: r['errors'] for r in rows if r['errors']}, {})
            self.assertTrue(all(r['actual'] and r['inputs'] and r['output'] and r['question'] for r in rows))
            self.assertEqual(checks.cv2.imread(str(root/'masks.jpg')).shape, (720, 1280, 3))
            self.assertEqual(checks.cv2.imread(str(root/'motion.jpg')).shape, (1440, 2560, 3))
            case.write_page(root, dict(mode='quick', check_revision='test', passed=True, stages=rows, errors=[]))
            html = (root/'index.html').read_text()
            self.assertEqual(html.count('<article '), len(rows))
            self.assertIn('视觉质量与真实物理精度未签收', html)
            self.assertIn('can_tipped_and_not_in_bowl', html)

    def test_changed_decision_and_missing_evidence_fail_without_overwriting_baseline(self):
        # Simulate a broken ranking rule and a missing output on a second stage.
        path = case.SAMPLE/'regression/expected.json'
        before = path.read_bytes()
        stages = list(case.stages(case.SAMPLE))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            stages[0] = replace(stages[0], image=root/'missing.jpg')
            original = checks.measure

            def changed(key, *args):
                if key == 'search':
                    return dict(json.loads(before)['stages']['search'], 选择='c009')
                return original(key, *args)

            with patch.object(case, 'stages', return_value=stages), patch.object(case, 'measure', changed), \
                 patch.object(case.tempfile, 'mkdtemp', return_value=temp), redirect_stdout(io.StringIO()), \
                 redirect_stderr(io.StringIO()):
                self.assertEqual(case.main([]), 1)
            report = json.loads((root/'result.json').read_text())
            self.assertFalse(report['passed'])
            failed = {r['key']: r for r in report['stages'] if r['errors']}
            self.assertEqual(set(failed), {'observations', 'search'})
            self.assertIn('missing.jpg', str(failed['observations']['errors']))
            self.assertEqual(failed['search']['expected']['选择'], 'c008')
            self.assertEqual(failed['search']['actual']['选择'], 'c009')
            self.assertIn('首个差异', (root/'index.html').read_text())
            self.assertEqual(before, path.read_bytes())

    def test_rebuild_is_bounded_and_uses_separate_fixed_inputs(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(case.subprocess, 'run') as execute:
            run = Path(temp).resolve()
            with redirect_stdout(io.StringIO()):
                case.rebuild(run)
            cp2, fixed = [c.args[0] for c in execute.call_args_list]
            self.assertEqual(cp2[1:], ['scripts/astra_pipeline.py', '--mode', 'rebuild', '--inputs',
                                       run/'inputs.json', '--until', 'cp2'])
            self.assertEqual(fixed[1:], ['scripts/astra_sample.py', 'c008', run/'fixed'])
            inputs = case.PipelineInputs.load(run/'inputs.json')
            self.assertEqual(inputs.prepared, case.SAMPLE/'prepared_episode')
            self.assertEqual(inputs.baseline, run/'cp2/m5/replay_run.json')
            steps = {r.key: r for r in case.stages(case.SAMPLE, run)}
            self.assertEqual(steps['cp2'].output, run/'cp2/m7/background_package.json')
            self.assertNotIn(steps['cp2'].output, steps['masks'].inputs)
            self.assertTrue(steps['masks'].inputs[0].is_relative_to(case.SAMPLE))
            self.assertEqual(steps['fixed'].output, run/'fixed/alignment_report.json')

    def test_wrong_projection_at_one_view_is_not_hidden_by_mean(self):
        source = case.SAMPLE/'regression/projections.png'
        sheet = checks.cv2.imread(str(source), checks.cv2.IMREAD_GRAYSCALE)
        sheet[360:720, :640] = sheet[360:720, 640:]
        with patch.object(checks.cv2, 'imread', return_value=sheet):
            changed = checks.check_alignment(case.SAMPLE, None)
        self.assertNotEqual(changed, case.read(case.SAMPLE/'regression/expected.json')['stages']['robot_alignment'])
