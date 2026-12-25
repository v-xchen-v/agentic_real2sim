"""Search recovery at the two R1 interruption points and after settlement."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json
from ar2s.astra63.grasp_alignment import search
from astra_history_fixture import patience_history, seed_history


SAMPLE = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl/cp2_m9_grasp_alignment"


class HistoryInterrupted(Exception):
    """Stop at the first history write containing c004."""


class NextProposal(Exception):
    """Stop at entry to the next proposal, before serving a response."""


class SelectionReached(Exception):
    """Stop before publishing the selection or running holdout evaluation."""


class SearchRecovery(unittest.TestCase):
    def setUp(self):
        self.initial = patience_history(SAMPLE)
        self.proposal = load_json(SAMPLE / "calls/003/proposal.json")
        self.evaluation = load_json(SAMPLE / "candidates/c004/evaluation.json")
        self.assertEqual(search.CONFIG["patience"], 3)
        self.assertTrue(self.evaluation["valid"])
        self.prior = self.initial["candidates"]
        self.assertEqual([row["id"] for row in self.prior], ["c000", "c001", "c002", "c003"])
        self.assertEqual(self.evaluation["id"], "c004")
        self.assertEqual(search.best(self.prior)["id"], "c001")
        self.assertEqual(search.best(self.prior + [self.evaluation])["id"], "c001")
        self.attempts = self.initial["attempts"] + [
            dict(call=3, status="accepted", candidate="c004", proposal=self.proposal)
        ]

    def replay(self, interrupt=None):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        output = Path(tmp.name).resolve()
        history = output / "search_history.json"
        write_json(history, self.initial)
        evaluation = output / "candidates/c004/evaluation.json"
        evaluation.parent.mkdir(parents=True)
        write_json(evaluation, self.evaluation)
        override = load_json(SAMPLE / "candidates/c004/override.json")
        write_json(evaluation.parent / "override.json", override)
        completed = self.prior + [dict(self.evaluation, proposal=self.proposal)]

        def save(path, value):
            if path == output / "selected_alignment.json":
                raise SelectionReached
            if interrupt and path == history and value["candidates"][-1]["id"] == "c004":
                if interrupt == "legacy":
                    # R1 C: the old writer persisted the new row with the old counters.
                    write_json(path, dict(load_json(path), candidates=value["candidates"]))
                elif interrupt == "after":
                    write_json(path, value)
                else:
                    self.assertEqual(interrupt, "before")
                raise HistoryInterrupted
            write_json(path, value)

        with (
            redirect_stdout(StringIO()),
            patch.object(search, "Experiment") as experiment,
            patch.object(search, "Review"),
            patch.object(search, "execute") as execute,
            patch.object(search, "propose", side_effect=[self.proposal, NextProposal]) as propose,
            patch.object(search, "write_json", new=save),
        ):
            experiment.return_value = seed_history(output, self.prior)
            if interrupt:
                with self.assertRaises(HistoryInterrupted):
                    search.run(output)
                disk = load_json(history)
                self.assertEqual(disk["candidates"], self.prior if interrupt == "before" else completed)
                self.assertEqual(disk["attempts"], self.attempts)
                self.assertEqual(disk["calls"], 4)
                if interrupt == "after":
                    self.assertNotIn("pending", disk.keys())
                    self.assertEqual(disk["stale"], 3)
                else:
                    self.assertEqual(disk["stale"], self.initial["stale"])
                    self.assertEqual(
                        disk["pending"],
                        dict(id="c004", delta=self.evaluation["translation_world_m"], proposal=self.proposal),
                    )
                self.assertNotIn("stop_reason", disk.keys())
                self.assertEqual(load_json(evaluation), self.evaluation)
                self.assertEqual(propose.call_count, 1)
                interrupt = None

            with self.assertRaises((SelectionReached, NextProposal)) as boundary:
                search.run(output)
            execute.assert_not_called()
            saved = load_json(history)
            self.assertEqual(saved["candidates"], completed)
            self.assertEqual(saved["attempts"], self.attempts)
            self.assertEqual(saved["calls"], 4)
            self.assertNotIn("pending", saved.keys())
            return saved, [call.args[-1] for call in propose.call_args_list], boundary.exception

    def check_stopped(self, interrupt=None):
        saved, indices, boundary = self.replay(interrupt)
        self.assertEqual(indices, [3])
        self.assertIsInstance(boundary, SelectionReached)
        self.assertEqual(saved["stale"], 3)
        self.assertEqual(saved["stop_reason"], "no_improvement_patience")

    def test_normal_stops_at_patience(self):
        self.check_stopped()

    def test_resume_before_candidate_write(self):
        self.check_stopped("before")

    def test_resume_with_legacy_candidate_and_pending(self):
        self.check_stopped("legacy")

    def test_resume_after_settlement_does_not_count_twice(self):
        self.check_stopped("after")

    def check_continues(self, expected_stale):
        for interrupt in (None, "before", "legacy"):
            with self.subTest(interrupt=interrupt):
                saved, indices, boundary = self.replay(interrupt)
                self.assertEqual(saved["stale"], expected_stale)
                self.assertEqual(indices, [3, 4])
                self.assertIsInstance(boundary, NextProposal)
                self.assertNotIn("stop_reason", saved.keys())

    def test_improvement_resets_patience(self):
        self.evaluation["fit_loss"] = self.evaluation["fit_components"]["fit"]["loss"] = 1.0
        self.assertEqual(search.best(self.prior + [self.evaluation])["id"], "c004")
        self.check_continues(expected_stale=0)

    def test_invalid_candidate_leaves_patience_unchanged(self):
        self.evaluation.update(valid=False, eligible=False, fit_loss=None)
        self.check_continues(expected_stale=2)

    def test_valid_but_ineligible_candidate_consumes_patience(self):
        self.evaluation.update(eligible=False, fit_loss=1.0)
        self.evaluation["fit_components"]["fit"]["loss"] = 1.0
        self.evaluation["fit_components"]["static_bowl_median_px"] = 21.
        self.check_stopped("after")

    def test_non_improvement_below_threshold_counts_once(self):
        self.prior[2].update(valid=False, eligible=False, fit_loss=None)
        self.initial["stale"] = 1
        self.check_continues(expected_stale=2)

    def test_initial_baseline_does_not_consume_patience_or_calls(self):
        with (
            TemporaryDirectory() as tmp,
            redirect_stdout(StringIO()),
            patch.object(search, "Experiment") as experiment,
            patch.object(search, "Review"),
            patch.object(search, "execute") as execute,
            patch.object(search, "propose", side_effect=NextProposal) as propose,
        ):
            output = Path(tmp)
            zero = load_json(SAMPLE / "candidates/c000/evaluation.json")
            experiment.return_value = seed_history(output, [zero])
            with self.assertRaises(NextProposal):
                search.run(output)
            execute.assert_not_called()
            self.assertEqual([call.args[-1] for call in propose.call_args_list], [0])
            self.assertEqual(
                load_json(output / "search_history.json"),
                dict(candidates=[dict(zero, proposal=None)], calls=0, stale=0, attempts=[]),
            )
