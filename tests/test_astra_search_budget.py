"""R8: observe proposal accounting through selection, before holdout or rendering."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from ar2s.astra63.astra_client import write_json
from ar2s.astra63.checkpoint_contract import load_json
from ar2s.astra63.grasp_alignment import proposer, search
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


class SavedCallRecovery(unittest.TestCase):
    """Stop between saving the model reply and registering the attempt."""

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve()
        memory = load_json(CALL / "memory.json")
        self.state = dict(candidates=memory["candidates"], attempts=memory["attempts"], calls=7, stale=0)
        self.exp = seed_history(self.out, self.state["candidates"])
        self.history = self.out / "search_history.json"
        self.call = self.out / "calls/007"
        self.call.mkdir(parents=True)
        self.transport = load_json(CALL / "request_transport.json")
        write_json(self.call / "request_transport.json", self.transport)
        self.proposal = load_json(CALL / "proposal.json")
        self.stop = dict(self.proposal, decision="stop", delta_world_mm=[0, 0, 0])

        # Exercise the real proposal path, stopping before network, physics or holdout.
        self.exp.working_friction = dict(multiplier=0.75, id="mu_0p75")
        self.exp.fit = []
        image = self.out / "sheet.jpg"
        image.write_bytes(b"stand-in")
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(redirect_stdout(StringIO()))
        stack.enter_context(patch.object(search, "Experiment", return_value=self.exp))
        viewer = stack.enter_context(patch.object(search, "Review")).return_value
        viewer.sheet.return_value = viewer.real_sheet.return_value = image
        stack.enter_context(patch.object(proposer, "request_json", side_effect=AssertionError("unexpected request")))
        self.execute = stack.enter_context(patch.object(search, "execute", side_effect=InterruptedError))
        stack.enter_context(patch.object(search, "arrays", side_effect=BeforeHoldout))

    def response(self, proposal):
        return dict(success=True, model=search.CONFIG["model"], text=json.dumps(proposal),
                    request_bytes=self.transport["bytes"], request_payload_sha256=self.transport["payload_sha256"])

    def check_blocked(self, message):
        write_json(self.history, self.state)

        def snapshot():
            return {p: p.read_bytes() for p in self.out.rglob("*") if p.is_file()}

        before = snapshot()
        with (patch.object(search, "propose", wraps=proposer.propose) as entry,
              self.assertRaisesRegex(ValueError, message)):
            search.run(self.out)
        self.assertEqual(entry.call_count, 0)
        self.assertEqual(snapshot(), before)

    def test_unregistered_proposal_must_match_model_response(self):
        write_json(self.call / "response.json", load_json(CALL / "response.json"))
        write_json(self.call / "proposal.json", self.stop)
        self.check_blocked(r"calls/007/.*proposal.json")

    def test_unregistered_candidate_conflict_does_not_create_pending(self):
        write_json(self.call / "proposal.json", self.proposal)
        candidate = self.out / "candidates/c008"
        candidate.mkdir()
        write_json(candidate / "proposal.json", dict(self.proposal, delta_world_mm=[8, 1, 0]))
        self.check_blocked(r"c008/proposal.json")

    def test_broken_call_files_do_not_spend_the_last_attempt(self):
        self.state["attempts"].extend(dict(call=i, status="rejected_or_call_failed", reason="failed")
                                      for i in range(7, 11))
        self.state["calls"] = 11
        folder = self.out / "calls/011"
        folder.mkdir()
        for name in ("proposal.json", "response.json"):
            path = folder / name
            with self.subTest(file=name):
                path.write_text('{"decision":')
                self.check_blocked("calls/011/" + name)
                write_json(path, {})
                self.check_blocked("calls/011/" + name)
                path.unlink()
                path.symlink_to("missing")
                self.check_blocked("calls/011/" + name)
                self.assertTrue(path.is_symlink())
                path.unlink()
        write_json(folder / "request_transport.json", self.transport)
        for text in ("{", "[]", "null"):
            with self.subTest(text=text):
                write_json(folder / "response.json", dict(self.response(self.stop), text=text))
                self.check_blocked("calls/011/response.json")

    def test_failed_response_cannot_supply_a_move(self):
        write_json(self.call / "proposal.json", self.proposal)
        write_json(self.call / "response.json", dict(success=False, request_bytes=self.transport["bytes"]))
        self.check_blocked("calls/007/response.json")

    def test_rejection_cannot_hide_a_valid_move_or_stop(self):
        self.state["attempts"].append(dict(call=7, status="rejected_or_call_failed", reason="failed"))
        self.state["calls"] = 8
        for proposal in (self.proposal, self.stop):
            for name in ("proposal.json", "response.json"):
                with self.subTest(decision=proposal["decision"], file=name):
                    path = self.call / name
                    write_json(path, proposal if name == "proposal.json" else self.response(proposal))
                    self.check_blocked(r"search_history.json.*rejected.*7")
                    path.unlink()

    def test_saved_response_is_checked_after_accounting(self):
        self.state["attempts"].append(dict(call=7, status="stop", proposal=self.stop))
        self.state.update(calls=8, stop_reason="astra_stop")
        write_json(self.call / "response.json", load_json(CALL / "response.json"))
        self.check_blocked("calls/007/response.json")

    def test_response_only_move_is_recovered_without_a_new_request(self):
        response = self.call / "response.json"
        write_json(response, load_json(CALL / "response.json"))
        original = response.read_bytes()
        write_json(self.history, self.state)
        with self.assertRaises(InterruptedError):
            search.run(self.out)
        self.execute.assert_called_once()
        np.testing.assert_allclose(self.execute.call_args.args[2], [-0.007, -0.007, 0.003])
        self.assertEqual(response.read_bytes(), original)
        self.assertFalse((self.call / "memory.json").exists())
        self.assertEqual(load_json(self.call / "proposal.json"), self.proposal)
        self.state = load_json(self.history)
        self.assertEqual(self.state["calls"], 8)
        self.assertEqual(self.state["pending"]["proposal"], self.proposal)
        # A later restart must also check the response when pending is already on disk.
        write_json(response, self.response(self.stop))
        self.check_blocked("calls/007/response.json")

    def test_real_rejection_failed_request_and_response_only_stop_are_consumed_once(self):
        bad = dict(self.proposal, delta_world_mm=[11, 0, 0])
        write_json(self.call / "proposal.json", bad)
        write_json(self.call / "response.json", self.response(bad))
        failed = self.out / "calls/008"
        failed.mkdir()
        write_json(failed / "request_transport.json", self.transport)
        write_json(failed / "response.json", dict(success=False, error_type="Timeout",
                                                  request_bytes=self.transport["bytes"],
                                                  request_payload_sha256=self.transport["payload_sha256"]))
        last = self.out / "calls/009"
        last.mkdir()
        write_json(last / "request_transport.json", self.transport)
        write_json(last / "response.json", self.response(self.stop))
        write_json(self.history, self.state)
        for _ in range(2):
            with self.assertRaises(BeforeHoldout):
                search.run(self.out)
            saved = load_json(self.history)
            self.assertEqual((saved["calls"], saved["stale"], saved["stop_reason"]), (10, 0, "astra_stop"))
            self.assertEqual([a["status"] for a in saved["attempts"][7:]],
                             ["rejected_or_call_failed", "rejected_or_call_failed", "stop"])
            self.assertEqual(load_json(last / "proposal.json"), self.stop)
            self.assertFalse((failed / "proposal.json").exists())
            self.assertFalse((last / "memory.json").exists())

    def test_foreign_response_blocked_even_with_matching_size_and_proposal(self):
        foreign = load_json(CALL.parent / "002/request_transport.json")
        self.assertNotEqual(foreign["payload_sha256"], self.transport["payload_sha256"])
        reply = dict(self.response(self.proposal), request_payload_sha256=foreign["payload_sha256"])
        write_json(self.call / "response.json", reply)
        for paired in (False, True):
            with self.subTest(paired=paired):
                if paired:
                    write_json(self.call / "proposal.json", self.proposal)
                self.check_blocked(r"calls/007/response.json.*different request")

    def test_legacy_response_still_requires_the_original_request_size(self):
        legacy = load_json(CALL / "response.json")
        self.assertNotIn("request_payload_sha256", legacy)
        write_json(self.call / "response.json", dict(legacy, request_bytes=legacy["request_bytes"] + 1))
        self.check_blocked(r"calls/007/response.json.*different request")

    def test_wrong_model_and_missing_or_broken_transport_do_not_spend_a_call(self):
        reply = self.response(self.proposal)
        write_json(self.call / "response.json", dict(reply, model="other"))
        self.check_blocked(r"calls/007/response.json.*model")
        write_json(self.call / "response.json", reply)
        path = self.call / "request_transport.json"
        path.unlink()
        self.check_blocked("calls/007/request_transport.json")
        path.write_text('{"bytes":')
        self.check_blocked("calls/007/request_transport.json")

    def test_foreign_failure_does_not_count_as_this_request(self):
        write_json(self.call / "response.json", dict(success=False, error_type="Timeout",
                   request_bytes=self.transport["bytes"], request_payload_sha256="a" * 64))
        self.check_blocked(r"calls/007/response.json.*different request")

    def test_recorded_stop_cannot_use_a_different_request(self):
        self.state["attempts"].append(dict(call=7, status="stop", proposal=self.stop))
        self.state.update(calls=8, stop_reason="astra_stop")
        write_json(self.call / "response.json", dict(self.response(self.stop), request_payload_sha256="b" * 64))
        self.check_blocked(r"calls/007/response.json.*different request")
