"""Recovery must reject conflicting evidence without consuming the pending attempt."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json
from ar2s.astra63.grasp_alignment import search
from astra_history_fixture import seed_history


SAMPLE = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl/cp2_m9_grasp_alignment"


class SearchIntegrity(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name).resolve()
        self.history = self.output / "search_history.json"
        self.folder = self.output / "candidates/c004"
        self.folder.mkdir(parents=True)
        self.file = self.folder / "evaluation.json"
        self.ev = load_json(SAMPLE / "candidates/c004/evaluation.json")
        memory = load_json(SAMPLE / "calls/003/memory.json")
        self.proposal = load_json(SAMPLE / "calls/003/proposal.json")
        self.exp = seed_history(self.output, memory['candidates'])
        self.state = dict(
            candidates=memory["candidates"], calls=4, stale=2,
            attempts=memory["attempts"] + [dict(
                call=3, status="accepted", candidate="c004", proposal=self.proposal
            )],
            pending=dict(id="c004", delta=self.ev["translation_world_m"], proposal=self.proposal),
        )
        write_json(self.folder / "status.json", {"status": "running"})
        write_json(self.folder / "proposal.json", self.proposal)

    def snapshot(self):
        return {p.relative_to(self.output): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}

    def check_blocked(self, message, *, broken_history=False):
        if broken_history:
            self.history.write_text('{"pending":')
        else:
            write_json(self.history, self.state)
        before = self.snapshot()
        with (
            patch.object(search, "Experiment") as experiment,
            patch.object(search, "Review", side_effect=AssertionError("unexpected continuation")),
            patch.object(search, "execute") as execute,
            patch.object(search, "propose") as propose,
            self.assertRaisesRegex(ValueError, message),
        ):
            experiment.return_value = self.exp
            search.run(self.output)
        execute.assert_not_called()
        propose.assert_not_called()
        self.assertEqual(self.snapshot(), before)

    def test_reject_evaluation_for_other_candidate(self):
        write_json(self.file, load_json(SAMPLE / "candidates/c003/evaluation.json"))
        self.check_blocked(r"c004.*evaluation.json.*id")

    def test_reject_wrong_displacement(self):
        write_json(self.file, dict(self.ev, translation_world_m=[0, 0, 0]))
        self.check_blocked(r"c004.*evaluation.json.*translation_world_m")

    def test_reject_malformed_pending(self):
        pending = self.state["pending"]
        write_json(self.file, self.ev)
        for bad in (None, {}, dict(pending, id="c005"), dict(pending, delta=[0]),
                    dict(pending, delta=[False, 0, 0]), dict(pending, proposal=None)):
            with self.subTest(pending=bad):
                self.state["pending"] = bad
                self.check_blocked(r"search_history.json.*pending")

    def test_reject_delta_that_conflicts_with_accepted_proposal(self):
        self.state["pending"]["delta"] = [0, 0, 0]
        write_json(self.file, dict(self.ev, translation_world_m=[0, 0, 0]))
        self.check_blocked(r"search_history.json.*pending.*delta")

    def test_reject_conflicting_legacy_row(self):
        write_json(self.file, self.ev)
        self.state["candidates"].append(dict(self.ev, translation_world_m=[0, 0, 0], proposal=self.proposal))
        self.check_blocked(r"search_history.json.*c004.*translation_world_m")

    def test_reject_conflicting_file_even_with_matching_history(self):
        self.state["candidates"].append(dict(self.ev, proposal=self.proposal))
        write_json(self.file, dict(self.ev, translation_world_m=[0, 0, 0]))
        self.check_blocked(r"c004.*evaluation.json.*translation_world_m")

    def test_reject_duplicate_history_rows(self):
        self.state["candidates"].extend([dict(self.ev, proposal=self.proposal)] * 2)
        self.check_blocked(r"search_history.json.*c004")

    def test_reject_conflicting_scores(self):
        self.state["candidates"].append(dict(self.ev, proposal=self.proposal))
        for changes in (dict(fit_loss=1.0), dict(eligible=False),
                        dict(task=dict(self.ev['task'], lift_and_hold=False))):
            with self.subTest(changes=changes):
                write_json(self.file, dict(self.ev, **changes))
                self.check_blocked(r"c004.*evaluation.json.*history")
        write_json(self.file, dict(self.ev, task={}))
        self.check_blocked(r"c004.*evaluation.json.*task evidence")

    def test_reject_truncated_history(self):
        self.check_blocked(r"search_history.json", broken_history=True)

    def test_reject_missing_counter(self):
        del self.state["stale"]
        write_json(self.file, self.ev)
        self.check_blocked(r"search_history.json.*stale")

    def test_reject_truncated_evaluation(self):
        self.file.write_text('{"id":')
        self.check_blocked(r"c004.*evaluation.json")

    def test_reject_malformed_evaluation_fields(self):
        for changes in (dict(valid="false"), dict(translation_world_m=[0]), dict(fit_loss="unknown")):
            with self.subTest(changes=changes):
                write_json(self.file, dict(self.ev, **changes))
                self.check_blocked(r"c004.*evaluation.json")

    def test_reject_unreadable_execution_record(self):
        (self.folder / "execution.json").write_text('{"baseline_complete":')
        with patch.object(search, "model_for") as model_for:
            self.check_blocked(r"c004.*execution.json")
            model_for.assert_not_called()

    def test_reject_corrupt_failure_record(self):
        (self.folder / "failure.json").write_text('{"failure":')
        self.check_blocked(r"c004.*failure.json")

    def put_execution(self):
        for name in ("execution.json", "override.json", "catalogue.json"):
            write_json(self.folder / name, load_json(SAMPLE / "candidates/c004" / name))

    def test_reject_mismatched_execution_before_reevaluation(self):
        self.put_execution()
        write_json(self.folder / "override.json", {"translation_world_m": [0, 0, 0]})
        self.check_blocked(r"c004.*override.json.*translation_world_m")

    def test_reject_same_translation_from_another_working_friction(self):
        self.put_execution()
        other = SAMPLE.parent / "cp2_m8_parameter_identification/candidates/mu_2p00/override.json"
        record = load_json(self.folder / "override.json")
        write_json(self.folder / "override.json", dict(record, friction=load_json(other)))
        self.check_blocked(r"c004.*override.json.*friction")
        write_json(self.file, self.ev)
        self.check_blocked(r"c004.*override.json.*friction")
        self.state["candidates"].append(dict(self.ev, proposal=self.proposal))
        self.check_blocked(r"c004.*override.json.*friction")

    def test_default_resume_rejects_committed_history_with_wrong_friction(self):
        del self.state['pending']
        other = SAMPLE.parent / 'cp2_m8_parameter_identification/candidates/mu_2p00/override.json'
        self.exp.override = load_json(other)
        self.check_blocked(r'c000.*override.json.*friction')

    def test_zero_cache_mismatch_blocks_saved_execution_and_evaluation(self):
        folder = self.output / 'candidates/c000'
        (folder / 'evaluation.json').unlink()
        for name in ('execution.json', 'override.json'):
            write_json(folder / name, load_json(SAMPLE / 'candidates/c000' / name))
        self.state = dict(candidates=[], attempts=[], calls=0, stale=0)
        for key in ('states', 'contacts'):
            (folder / 'cache' / f'{key}.npz').write_bytes(key.encode())
        for saved in (False, True):
            if saved:
                write_json(folder / 'evaluation.json', load_json(SAMPLE / 'candidates/c000/evaluation.json'))
            for key in ('states', 'contacts'):
                path = folder / 'cache' / f'{key}.npz'
                path.write_bytes(b'wrong friction')
                with self.subTest(saved=saved, key=key):
                    self.check_blocked(rf'c000.*{key}.npz.*zero cache')
                path.write_bytes(key.encode())

    def test_reject_broken_cache(self):
        (self.folder / "cache").mkdir()
        (self.folder / "cache/states.npz").write_bytes(b"incomplete")
        for has_execution in (False, True):
            with self.subTest(has_execution=has_execution):
                if has_execution:
                    self.put_execution()
                self.check_blocked(r"c004.*states.npz")

    def test_reject_ambiguous_outcome(self):
        write_json(self.file, self.ev)
        write_json(self.folder / "failure.json", dict(
            self.ev, valid=False, eligible=False, fit_loss=None, failure="experiment failed",
        ))
        self.check_blocked(r"c004.*evaluation.json.*failure.json")

    def test_resume_from_saved_execution_without_rerunning(self):
        self.put_execution()
        write_json(self.history, self.state)
        with (
            patch.object(search, "Experiment") as experiment,
            patch.object(search, "Review", side_effect=StopIteration),
            patch.object(search, "arrays", return_value={}),
            patch.object(search, "model_for", return_value=(None, None, None)),
            patch.object(search, "execute") as execute,
            patch.object(search, "evaluate", return_value=self.ev) as evaluate,
            self.assertRaises(StopIteration),
        ):
            experiment.return_value = self.exp
            search.run(self.output)
        execute.assert_not_called()
        evaluate.assert_called_once()
        state = load_json(self.history)
        self.assertEqual((state["calls"], state["stale"]), (4, 3))
        self.assertNotIn("pending", state)
        self.assertEqual(state["candidates"][-1]["id"], "c004")

    def check_failed_attempt(self, *, already_failed=False, interrupted=False):
        failure = "experiment failed"
        if already_failed:
            write_json(self.folder / "failure.json", dict(
                id="c004", translation_world_m=self.state["pending"]["delta"], proposal=self.proposal,
                valid=False, eligible=False, fit_loss=None, failure=failure,
            ))
        if interrupted:
            (self.folder / "cache").mkdir()
            np.savez(self.folder / "cache/states.npz", time_s=[0.0])
            failure = "Interrupted physical run retained; no implicit retry"
        write_json(self.history, self.state)
        with (
            redirect_stdout(StringIO()),
            patch.object(search, "Experiment", return_value=self.exp),
            patch.object(search, "Review"),
            patch.object(search, "execute", side_effect=RuntimeError("experiment failed")) as execute,
            patch.object(search, "propose", side_effect=StopIteration) as propose,
            self.assertRaises(StopIteration),
        ):
            search.run(self.output)
        self.assertEqual(execute.call_count, 0 if already_failed or interrupted else 1)
        self.assertEqual([call.args[-1] for call in propose.call_args_list], [4])
        state = load_json(self.history)
        self.assertEqual(state["attempts"], self.state["attempts"])
        self.assertEqual((state["calls"], state["stale"]), (4, 2))
        self.assertNotIn("pending", state.keys())
        self.assertEqual(len(state["candidates"]), 5)
        self.assertFalse(state["candidates"][-1]["valid"])
        self.assertEqual(state["candidates"][-1]["failure"], failure)
        self.assertEqual(load_json(self.folder / "status.json"), {"status": "failed"})
        self.assertEqual(load_json(self.folder / "failure.json"), state["candidates"][-1])

    def test_experiment_failure_still_consumes_one_attempt(self):
        self.check_failed_attempt()

    def test_interrupted_failure_is_not_retried(self):
        self.check_failed_attempt(already_failed=True)

    def test_readable_partial_run_is_not_retried(self):
        self.check_failed_attempt(interrupted=True)
