"""Check recipe wiring and output safety without re-running expensive physics."""
import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('astra_sample', Path(__file__).resolve().parents[1]/'scripts/astra_sample.py')
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


class SampleScriptsTests(unittest.TestCase):
    def test_cp2_reads_its_own_upstream_and_uses_saved_annotations(self):
        calls = []
        out = Path('/tmp/new-baseline')
        script.cp2(out, lambda *args: calls.append(args))
        self.assertEqual(len(calls), 9)
        self.assertEqual(calls[1][1:3], ('--replay-inputs', out/'m1/replay_inputs.json'))
        self.assertEqual(calls[4][1:3], ('--preflight', out/'m4/preflight.json'))
        self.assertEqual(calls[-1][1:3], ('--colored-review', out/'colored/textured_review.json'))
        self.assertEqual(calls[4][0], 'robot_alignment')
        self.assertEqual(calls[4][4], calls[-1][4])
        self.assertEqual(calls[5][:3], ('dynamic_replay', '--preflight', out/'m4/preflight.json'))
        self.assertIn('--annotations', calls[-1])

    def cp2_fixture(self, root):
        sample = root / 'sample'
        scene = sample / 'cp1_m6_checkpoint'
        scene.mkdir(parents=True)
        asset = 'assets/appearance/scene.blend'
        (scene / 'scene_package.json').write_text(json.dumps({'assets': [{'path': asset}]}))
        (scene / 'validation_report.json').write_text('{}')
        (scene / asset).parent.mkdir(parents=True)
        (scene / asset).touch()
        stereo = 'cp1_m3_measurements/rectified_stereo.json'
        (sample / stereo).parent.mkdir()
        shutil.copyfile(script.SAMPLE / stereo, sample / stereo)
        labels = 'cp2_m7_static_background/annotations'
        shutil.copytree(script.SAMPLE / labels, sample / labels, ignore=shutil.ignore_patterns('images'))
        return sample

    def test_cp2_checks_and_dispatches_the_declared_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            shared = self.cp2_fixture(Path(tmp))
            b = Path(tmp) / 'B'
            b.mkdir()
            config = b / 'inputs.json'
            config.write_text(json.dumps(dict(cp1_package='../sample/cp1_m6_checkpoint/scene_package.json',
                stereo='../sample/cp1_m3_measurements/rectified_stereo.json', prepared='../sample/prepared_episode',
                coarse_annotations='../sample/cp2_m7_static_background/annotations',
                baseline='cp2/m5/replay_run.json', background='fine/background_package.json')))
            args = ['cp2', str(b/'cp2'), '--inputs', str(config)]
            with (patch.object(script.subprocess, 'run') as launch,
                  contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(script.main(['cp2', str(b/'other'), '--inputs', str(config)]), 1)
                missing = shared / 'cp2_m7_static_background/annotations/ext2/response.json'
                missing.rename(shared/'held')
                self.assertEqual(script.main(args), 1)
                launch.assert_not_called()
                self.assertFalse((b/'cp2').exists())
                (shared/'held').rename(missing)
                self.assertEqual(script.main(args), 0)
                self.assertEqual(launch.call_count, 9)
                first, last = launch.call_args_list[0].args[0], launch.call_args_list[-1].args[0]
                self.assertIn(str(shared/'cp1_m6_checkpoint/scene_package.json'), first)
                self.assertIn(str(shared/'prepared_episode'), first)
                self.assertIn(str(shared/'prepared_episode'), last)
                self.assertIn(str(shared/'cp1_m3_measurements/rectified_stereo.json'), last)
                self.assertIn(str(missing.parent.parent/'supplemental/supplemental.json'), last)

    def test_missing_input_names_provider_before_launch_or_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = self.cp2_fixture(Path(tmp))
            cases = [
                ('cp1_m6_checkpoint/assets/appearance/scene.blend', 'CP1-M6'),
                ('cp1_m3_measurements/rectified_stereo.json', 'CP1-M3'),
                ('cp2_m7_static_background/annotations/ext2/response.json', 'CP2-M7'),
                ('cp2_m7_static_background/annotations/supplemental/supplemental.json', 'CP2-M7'),
            ]
            out = Path(tmp) / 'nested' / 'new'
            with patch.object(script, 'SAMPLE', sample), patch.object(script.subprocess, 'run') as run:
                for name, provider in cases:
                    with self.subTest(name=name), contextlib.redirect_stderr(io.StringIO()) as err:
                        missing = sample / name
                        missing.rename(sample / 'held')
                        self.assertEqual(script.main(['cp2', str(out)]), 1)
                        self.assertIn(name, err.getvalue())
                        self.assertIn(provider, err.getvalue())
                        self.assertFalse(out.parent.exists())
                        (sample / 'held').rename(missing)
                run.assert_not_called()

    def test_cp2_stops_at_failed_preflight_and_otherwise_runs_all_nine_steps(self):
        expected = ['replay_inputs', 'physics_assets', 'sim_scene', 'preflight', 'robot_alignment', 'dynamic_replay',
                    'replay_review', 'textured_review', 'static_background']
        with tempfile.TemporaryDirectory() as tmp:
            sample = self.cp2_fixture(Path(tmp))
            for blocked in (False, True):
                calls = []

                def launch(cmd, *, check, **kwargs):
                    self.assertTrue(check)
                    calls.append(cmd[2].split('.')[-1])
                    if blocked and calls[-1] == 'preflight':
                        raise subprocess.CalledProcessError(2, cmd)

                out = Path(tmp) / ('blocked' if blocked else 'normal')
                with (self.subTest(blocked=blocked), patch.object(script, 'SAMPLE', sample),
                      patch.object(script.subprocess, 'run', side_effect=launch),
                      contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
                    self.assertEqual(script.main(['cp2', str(out)]), 1 if blocked else 0)
                    self.assertEqual(calls, expected[:4] if blocked else expected)

    def test_dry_run_creates_nothing_and_existing_output_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            out = Path(tmp)/'new'
            self.assertEqual(script.main(['cp2', str(out), '--dry-run']), 0)
            self.assertFalse(out.exists())
            self.assertEqual(script.main(['c008', str(out), '--dry-run']), 0)
            self.assertFalse(out.exists())
            out.mkdir()
            self.assertEqual(script.main(['cp2', str(out)]), 1)
            self.assertEqual(script.main(['cp2', str(script.SAMPLE/'new')]), 1)


if __name__ == '__main__':
    unittest.main()
