"""Check recipe wiring and output safety without re-running expensive physics."""
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('astra_sample', Path(__file__).resolve().parents[1]/'scripts/astra_sample.py')
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


class SampleScriptsTests(unittest.TestCase):
    def test_cp2_reads_its_own_upstream_and_uses_saved_annotations(self):
        calls = []
        out = Path('/tmp/new-baseline')
        script.cp2(out, lambda *args: calls.append(args))
        self.assertEqual(len(calls), 8)
        self.assertEqual(calls[1][1:3], ('--replay-inputs', out/'m1/replay_inputs.json'))
        self.assertEqual(calls[4][1:3], ('--preflight', out/'m4/preflight.json'))
        self.assertEqual(calls[-1][1:3], ('--colored-review', out/'colored/textured_review.json'))
        self.assertIn('--annotations', calls[-1])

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
