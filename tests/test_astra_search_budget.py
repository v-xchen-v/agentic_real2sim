"""R8: observe proposal accounting through selection, before holdout or rendering."""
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


CALL = Path(__file__).resolve().parents[1] / "samples/droid_one_rpl/cp2_m9_grasp_alignment/calls/007"


class BeforeHoldout(Exception):
    """The real selection has been saved. Do not load or score the trajectory."""


class SearchBudget(unittest.TestCase):
    def setUp(self):
        memory = load_json(CALL / "memory.json")
        self.initial = dict(candidates=memory["candidates"], attempts=memory["attempts"], calls=7, stale=0)
        self.proposal = load_json(CALL / "proposal.json")
        self.zero = dict(self.proposal, decision="stop", delta_world_mm=[0, 0, 0])
        self.oversize = dict(self.proposal, delta_world_mm=[11, 0, 0])
        self.assertEqual(self.proposal["parent_candidate_id"], "c007")
        self.assertEqual(search.best(self.initial["candidates"])["id"], "c007")
        self.check_budget(self.initial, 5)

    def check_budget(self, state, remaining):
        self.assertEqual(state["candidates"], self.initial["candidates"])
        self.assertEqual(state["stale"], 0)
        self.assertNotIn("pending", state)
        self.assertEqual(state["calls"], len(state["attempts"]))
        memory = search.memory(state["candidates"], state["attempts"], state["calls"])
        self.assertEqual(memory["remaining_model_calls"], remaining)
        self.assertEqual(memory["remaining_configuration_budget"], 2)

    def replay(self, replies, reason):
        # Inspect the persisted rejection before supplying any follow-up answer.
        with TemporaryDirectory() as tmp:
            output = Path(tmp)
            history = output / "search_history.json"
            write_json(history, self.initial)

            def propose(exp, review, folder, candidates, attempts, index):
                prior = load_json(history)
                self.assertEqual(prior["calls"], index)
                self.assertEqual(prior["attempts"], attempts)
                self.assertNotIn("stop_reason", prior)
                if index > 7:
                    self.check_budget(prior, 12 - index)
                    self.assertEqual(prior["attempts"][-1], dict(
                        call=index - 1, status="rejected_or_call_failed", reason="Increment exceeds bound"))
                return replies[index - 7]

            with (
                redirect_stdout(StringIO()),
                patch.object(search, "Experiment", return_value=seed_history(output, self.initial['candidates'])),
                patch.object(search, "Review"),
                patch.object(search, "propose", side_effect=propose) as ask,
                patch.object(search, "execute") as execute,
                patch.object(search, "arrays", side_effect=BeforeHoldout),
                self.assertRaises(BeforeHoldout),
            ):
                search.run(output)

            self.assertEqual([c.args[-1] for c in ask.call_args_list], list(range(7, 7 + len(replies))))
            execute.assert_not_called()
            self.assertFalse((output / "candidates/c008").exists())
            state = load_json(history)
            self.check_budget(state, 5 - len(replies))
            self.assertEqual(state["attempts"][:7], self.initial["attempts"])
            self.assertEqual(state["stop_reason"], reason)
            selected = load_json(output / "selected_alignment.json")
            self.assertEqual(selected["stop_reason"], reason)
            self.assertEqual(selected["candidate_id"], "c007")
            self.assertEqual(selected["translation_world_m"], [-0.0075, -0.007, 0.003])
            return state["attempts"][7:]

    def test_zero_stop_spends_one_call(self):
        absolute = search.validate(self.zero, self.initial["candidates"])
        np.testing.assert_allclose(absolute * 1000, [-7.5, -7, 3])
        self.assertEqual(self.replay([self.zero], "astra_stop"), [dict(call=7, status="stop", proposal=self.zero)])

    def test_nonzero_stop_does_not_execute_the_validated_translation(self):
        stop = dict(self.proposal, decision="stop")
        absolute = search.validate(stop, self.initial["candidates"])
        np.testing.assert_allclose(absolute * 1000, [-7, -7, 3])
        self.assertEqual(self.replay([stop], "astra_stop"), [dict(call=7, status="stop", proposal=stop)])

    def test_rejection_continues_until_a_separate_stop(self):
        # The step bound is checked even if the reply says stop.
        for decision in ("propose", "stop"):
            with self.subTest(decision=decision):
                bad = dict(self.oversize, decision=decision)
                with self.assertRaisesRegex(ValueError, "Increment exceeds bound"):
                    search.validate(bad, self.initial["candidates"])
                self.assertEqual(self.replay([bad, self.zero], "astra_stop"), [
                    dict(call=7, status="rejected_or_call_failed", reason="Increment exceeds bound"),
                    dict(call=8, status="stop", proposal=self.zero),
                ])

    def test_five_rejections_exhaust_only_the_call_budget(self):
        self.assertEqual(self.replay([self.oversize] * 5, "budget_exhausted"), [
            dict(call=i, status="rejected_or_call_failed", reason="Increment exceeds bound") for i in range(7, 12)
        ])

    def test_resume_after_stop_before_and_after_selection(self):
        for stop in (self.zero, dict(self.proposal, decision="stop")):
            for selected in (False, True):
                with self.subTest(delta=stop["delta_world_mm"], selected=selected):
                    self.check_stop_resume(stop, selected)

    def check_stop_resume(self, stop, selected):
        with (
            TemporaryDirectory() as tmp,
            redirect_stdout(StringIO()),
            patch.object(search, "Experiment") as experiment,
            patch.object(search, "Review"),
            patch.object(search, "execute") as execute,
            patch.object(search, "arrays", side_effect=BeforeHoldout),
        ):
            output = Path(tmp).resolve()
            experiment.return_value = seed_history(output, self.initial['candidates'])
            history = output / "search_history.json"
            selection = output / "selected_alignment.json"
            write_json(history, self.initial)

            def interrupt(path, data):
                if path == selection:
                    if selected:
                        write_json(path, data)
                    raise InterruptedError("selection boundary")
                write_json(path, data)

            with (patch.object(search, "propose", return_value=stop) as ask,
                  patch.object(search, "write_json", side_effect=interrupt),
                  self.assertRaisesRegex(InterruptedError, "selection boundary")):
                search.run(output)
            ask.assert_called_once()
            saved = load_json(history)
            self.assertEqual(saved["stop_reason"], "astra_stop")
            self.assertEqual(saved["attempts"][-1], dict(call=7, status="stop", proposal=stop))
            self.check_budget(saved, 4)
            self.assertEqual(selection.exists(), selected)

            with (patch.object(search, "propose", side_effect=AssertionError("reopened stopped search")) as resume,
                  patch.object(search, "write_json", wraps=write_json) as save,
                  self.assertRaises(BeforeHoldout)):
                search.run(output)
            resume.assert_not_called()
            execute.assert_not_called()
            self.assertEqual([c.args[0] for c in save.call_args_list], [] if selected else [selection])
            self.assertEqual(load_json(history), saved)
            self.assertFalse((output / "candidates/c008").exists())
            result = load_json(selection)
            self.assertEqual(result["candidate_id"], "c007")
            self.assertEqual(result["translation_world_m"], [-0.0075, -0.007, 0.003])
            self.assertEqual(result["stop_reason"], "astra_stop")

    def test_conflicting_stop_cannot_start_or_settle_a_candidate(self):
        stop = dict(call=7, status="stop", proposal=self.zero)
        stopped = dict(self.initial, calls=8, attempts=self.initial["attempts"] + [stop], stop_reason="astra_stop")
        pending = dict(id="c008", delta=[-0.007, -0.007, 0.003], proposal=self.proposal)
        with (TemporaryDirectory() as tmp, patch.object(search, "Experiment") as experiment,
              patch.object(search, "Review"), patch.object(search, "propose", side_effect=AssertionError) as ask,
              patch.object(search, "execute") as execute):
            output = Path(tmp)
            experiment.return_value = seed_history(output, self.initial['candidates'])
            history = output / "search_history.json"
            for changes in (dict(pending=pending), dict(candidates=[]), dict(attempts=self.initial["attempts"])):
                with self.subTest(conflict=next(iter(changes))):
                    write_json(history, dict(stopped, **changes))
                    before = history.read_bytes()
                    with self.assertRaisesRegex(ValueError, "inconsistent astra_stop"):
                        search.run(output)
                    ask.assert_not_called()
                    execute.assert_not_called()
                    self.assertEqual(history.read_bytes(), before)
                    self.assertFalse((output / "selected_alignment.json").exists())
