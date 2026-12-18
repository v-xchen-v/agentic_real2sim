"""R1 characterization of search.run at 53eea87. The two restarts miss a stop."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json
from ar2s.astra63.grasp_alignment import search


SAMPLE = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl/cp2_m9_grasp_alignment"


class HistoryInterrupted(Exception):
    """Simulate a crash on either side of the completed candidate write."""


class NextProposal(Exception):
    """Stop at entry to the next proposal, before serving a response."""


class SelectionReached(Exception):
    """Stop before publishing the selection or running holdout evaluation."""


class SearchRecovery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name).resolve()
        self.history = self.output / "search_history.json"
        prior = load_json(SAMPLE / "calls/003/memory.json")
        self.proposal = load_json(SAMPLE / "calls/003/proposal.json")
        self.evaluation = load_json(SAMPLE / "candidates/c004/evaluation.json")
        self.assertEqual(search.CONFIG["patience"], 3)
        self.assertTrue(self.evaluation["valid"])
        self.prior = prior["candidates"]
        self.completed = self.prior + [dict(self.evaluation, proposal=self.proposal)]
        self.assertEqual([row["id"] for row in self.completed], ["c000", "c001", "c002", "c003", "c004"])
        self.assertEqual(search.best(self.prior)["id"], "c003")
        self.assertEqual(search.best(self.completed)["id"], "c003")
        self.attempts = prior["attempts"] + [
            dict(call=3, status="accepted", candidate="c004", proposal=self.proposal)
        ]
        # Put the search one non-improvement short of stopping in a fresh directory.
        write_json(self.history, dict(candidates=self.prior, attempts=prior["attempts"], calls=3, stale=2))
        self.saved_evaluation = self.output / "candidates/c004/evaluation.json"
        self.saved_evaluation.parent.mkdir(parents=True)
        write_json(self.saved_evaluation, self.evaluation)

    def replay(self, interrupt=None):
        def save(path, value):
            if path == self.output / "selected_alignment.json":
                raise SelectionReached
            if (interrupt and path == self.history and value.get("pending")
                    and value["candidates"][-1]["id"] == "c004"):
                if interrupt == "after":
                    write_json(path, value)
                raise HistoryInterrupted
            write_json(path, value)

        with (
            redirect_stdout(StringIO()),
            patch.object(search, "Experiment"),
            patch.object(search, "Review"),
            patch.object(search, "execute") as execute,
            patch.object(search, "propose", side_effect=[self.proposal, NextProposal]) as propose,
            patch.object(search, "write_json", new=save),
        ):
            if interrupt:
                with self.assertRaises(HistoryInterrupted):
                    search.run(self.output)
                # Re-read the actual file. The in-memory list already contains c004 in both cases.
                disk = load_json(self.history)
                self.assertEqual(disk["candidates"], self.prior if interrupt == "before" else self.completed)
                self.assertEqual(disk["attempts"], self.attempts)
                self.assertEqual((disk["calls"], disk["stale"]), (4, 2))
                self.assertEqual(
                    disk["pending"],
                    dict(id="c004", delta=self.evaluation["translation_world_m"], proposal=self.proposal),
                )
                self.assertNotIn("stop_reason", disk)
                self.assertEqual(load_json(self.saved_evaluation), self.evaluation)
                self.assertEqual(propose.call_count, 1)
                interrupt = None  # Only crash the first invocation.

            with self.assertRaises((SelectionReached, NextProposal)) as boundary:
                search.run(self.output)
            execute.assert_not_called()
            saved = load_json(self.history)
            self.assertEqual(saved["candidates"], self.completed)
            self.assertEqual(saved["attempts"], self.attempts)
            self.assertEqual(saved["calls"], 4)
            self.assertNotIn("pending", saved)
            return saved, [call.args[-1] for call in propose.call_args_list], boundary.exception

    def test_normal_stops_at_patience(self):
        saved, indices, boundary = self.replay()
        self.assertIsInstance(boundary, SelectionReached)
        self.assertEqual(indices, [3])
        self.assertEqual(saved["stale"], 3)
        self.assertEqual(saved["stop_reason"], "no_improvement_patience")

    def check_missed_stop(self, interrupt):
        saved, indices, boundary = self.replay(interrupt)
        self.assertIsInstance(boundary, NextProposal)
        self.assertEqual(indices, [3, 4])
        self.assertEqual(saved["stale"], 2)
        self.assertNotIn("stop_reason", saved)

    def test_resume_before_candidate_write_misses_stop(self):
        self.check_missed_stop("before")

    def test_resume_after_candidate_write_misses_stop(self):
        self.check_missed_stop("after")
