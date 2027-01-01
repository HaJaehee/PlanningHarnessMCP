"""A shared file another program is holding must not change what was decided (D35-D37).

Another program holding plan_state.json for a moment used to cost every plan in it: the
good file was quarantined, or - when even the rename was refused - overwritten by the next
save with the empty state load() had returned. The approval queue and the run board did
the same to what the human had answered, been asked, or was typing.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_server import HandlerTestCase  # noqa: E402

from planning import store as store_module  # noqa: E402
from planning.approval import ApprovalServer, ApprovalStore, RunBoard  # noqa: E402
from planning.config import Config  # noqa: E402
from planning.handlers import PlanningHandlers  # noqa: E402
from planning.store import Store, StoreReadError, StoreWriteError  # noqa: E402

REAL_READ = Path.read_bytes
STATE, QUEUE, RUNS = "plan_state.json", "approval.json", "runs.json"


@contextlib.contextmanager
def unreadable(times=None, after=0, name=STATE):
    """Refuse reads of one file: `after` good ones first, then `times` (None = all)."""
    seen = {"n": 0}

    def read(path):
        if path.name != name:
            return REAL_READ(path)
        seen["n"] += 1
        turn = seen["n"] - after
        if turn > 0 and (times is None or turn <= times):
            raise PermissionError(13, "sharing violation")
        return REAL_READ(path)

    with mock.patch.object(Path, "read_bytes", read):
        yield seen


class ReadErrorCase(HandlerTestCase):
    def setUp(self):
        super().setUp()
        for name, value in (("READ_RETRY_SEC", 0.05), ("READ_RETRY_INTERVAL_SEC", 0.005)):
            patcher = mock.patch.object(store_module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class TestStateReadErrors(ReadErrorCase):
    def quarantined(self):
        return list(self.state_dir.glob("plan_state.corrupt.*.json"))

    def test_a_moment_of_refusal_is_waited_out(self):
        self.approve_flow(["a"])
        with unreadable(times=2):
            res = self.h.dispatch("get_current_plan", {"plan_id": "current"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["plan_status"], "APPROVED")
        self.assertEqual(self.quarantined(), [])

    def test_a_lasting_refusal_raises_and_leaves_the_file_alone(self):
        self.approve_flow(["a"])
        before = self.store.state_path.read_bytes()
        with unreadable(), self.assertRaises(StoreReadError):
            self.store.load()
        self.assertEqual(self.store.state_path.read_bytes(), before)
        self.assertEqual(self.quarantined(), [])

    def test_no_tool_call_writes_over_plans_it_could_not_read(self):
        self.approve_flow(["a"])
        before = self.store.state_path.read_bytes()
        calls = [
            ("plan_and_think", {"goal": "Another goal", "thought": "t", "step_number": 1,
                                "total_steps": 1, "need_more_thinking": False,
                                "task_list": ["x"]}),
            ("request_user_approval", {"decision": "APPROVED"}),
            ("update_task_progress", {"task_id": 1, "status": "IN_PROGRESS"}),
            ("get_current_plan", {"plan_id": "current"}),
        ]
        for name, args in calls:
            with self.subTest(name):
                with unreadable():
                    res = self.h.dispatch(name, args)
                self.assertContract(res)
                self.assertFalse(res["ok"])
                self.assertEqual(res["error_code"], "INTERNAL_ERROR")
                self.assertEqual(res["next_action"], "CALL_GET_CURRENT_PLAN")
                self.assertEqual(self.store.state_path.read_bytes(), before)
        res = self.h.dispatch("get_current_plan", {"plan_id": "current"})
        self.assertEqual(res["plan_status"], "APPROVED")
        self.assertEqual(self.quarantined(), [])

    def test_a_saved_call_is_not_reported_as_failed(self):
        """The loop breaker reads the file again after the work is saved."""
        self.approve_flow(["a"])
        with unreadable(after=1) as seen:
            res = self.h.dispatch("update_task_progress", {"task_id": 1, "status": "IN_PROGRESS"})
        self.assertGreater(seen["n"], 1, "the second read never happened")
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.store.load().active_plan.tasks[0].status, "IN_PROGRESS")

    def test_a_missing_file_is_still_an_empty_start(self):
        self.assertFalse(self.store.state_path.exists())
        self.assertEqual(self.store.load().plans, {})


class TestQueueReadErrors(ReadErrorCase):
    """approval.json: the questions on the page, and the answers not yet collected."""

    def setUp(self):
        super().setUp()
        self.queue = ApprovalStore(self.state_dir)
        self.first = self.queue.publish("p1", "goal 1", "d", [], "f1")
        self.second = self.queue.publish("p2", "goal 2", "d", [], "f2")
        self.assertTrue(self.queue.record_decision(self.second, "APPROVED", "좋습니다"))

    def test_nothing_that_writes_drops_what_it_could_not_read(self):
        before = self.queue.path.read_bytes()
        writers = {
            "publish": (lambda: self.queue.publish("p3", "goal 3", "d", [], "f3"), None),
            "decide": (lambda: self.queue.record_decision(self.first, "APPROVED", ""), False),
            "dismiss": (lambda: self.queue.dismiss(self.second), False),
            "claim": (lambda: self.queue.claim(self.second), None),
            "note": (lambda: self.queue.set_agent_note(self.first, "n"), None),
            "touch": (lambda: self.queue.touch_agent(self.first), None),
            "drop": (lambda: self.queue.drop_for_plan("p1"), None),
        }
        for name, (call, answer) in writers.items():
            with self.subTest(name):
                with unreadable(name=QUEUE):
                    self.assertEqual(call(), answer)
                self.assertEqual(self.queue.path.read_bytes(), before)

    def test_asking_whether_a_human_is_looking_never_answers_no(self):
        with unreadable(name=QUEUE), self.assertRaises(StoreReadError):
            self.queue.has_pending("p1", "f1")
        with unreadable(name=QUEUE), self.assertRaises(StoreReadError):
            self.queue.claim_for_plan("p2", "f2")

    def test_a_corrupt_queue_still_reads_as_empty(self):
        self.queue.path.write_text("{{{", encoding="utf-8")
        self.assertEqual(self.queue.peek(), [])


class TestRunBoardReadErrors(ReadErrorCase):
    """runs.json: the stop the human asked for must survive."""

    def setUp(self):
        super().setUp()
        self.board = RunBoard(self.state_dir)
        self.assertTrue(self.board.sync({"p1": {"plan_id": "p1", "rev": "1"}}))
        self.assertTrue(self.board.request("p1", "PAUSE", "잠깐"))

    def test_a_refresh_keeps_the_stop(self):
        with unreadable(name=RUNS):
            self.assertFalse(self.board.sync({"p1": {"plan_id": "p1", "rev": "2"}}))
        self.assertEqual(self.board.pending("p1")["comment"], "잠깐")

    def test_an_empty_refresh_says_it_did_not_happen(self):
        with unreadable(name=RUNS):
            self.assertFalse(self.board.sync({}))

    def test_asking_for_a_stop_never_answers_there_is_none(self):
        with unreadable(name=RUNS), self.assertRaises(StoreReadError):
            self.board.pending("p1")
        with unreadable(name=RUNS), self.assertRaises(StoreReadError):
            self.board.cancels()


class LivePage(ReadErrorCase):
    """Handlers over a real queue and board, with the page's port never opened."""

    TASKS = ["파일 찾기", "요약 쓰기"]

    def setUp(self):
        super().setUp()
        self.ui = ApprovalServer(ApprovalStore(self.state_dir), port=0, open_browser=False)
        self.config = Config(
            state_dir=self.state_dir, blocking_approval=True, approval_mode="return",
            auto_ask=False,
        )
        self.store = Store(self.state_dir)
        self.h = PlanningHandlers(self.store, self.config, approval_ui=self.ui)

    def ask(self):
        self.think(need_more_thinking=False, task_list=self.TASKS)
        return self.h.dispatch(
            "request_user_approval", {"decision": "ASK_USER", "plan_summary": "요약"})

    def click(self, decision="APPROVED", comment=""):
        (entry,) = self.ui.store.peek()
        self.assertTrue(self.ui.store.record_decision(entry["id"], decision, comment))

    def start_task(self, task_id=1):
        return self.h.dispatch(
            "update_task_progress", {"task_id": task_id, "status": "IN_PROGRESS"})

    def status(self):
        return self.store.load().active_plan.plan_status


class TestHandlersWithAnUnreadableQueue(LivePage):
    def test_the_model_cannot_approve_its_own_plan(self):
        self.ask()
        with unreadable(name=QUEUE):
            res = self.h.dispatch("request_user_approval", {"decision": "APPROVED"})
        self.assertFalse(res["ok"])
        self.assertEqual(self.status(), "AWAITING_APPROVAL")

    def test_nor_when_only_the_guard_cannot_read_it(self):
        self.ask()
        with mock.patch.object(self.ui.store, "has_pending",
                               side_effect=StoreReadError("held")):
            res = self.h.dispatch("request_user_approval", {"decision": "APPROVED"})
        self.assertFalse(res["ok"])
        self.assertEqual(self.status(), "AWAITING_APPROVAL")

    def test_an_answer_waits_for_a_call_that_can_read_it(self):
        self.ask()
        self.click()
        with unreadable(name=QUEUE):
            self.assertFalse(self.start_task()["ok"])
        res = self.start_task()
        self.assertTrue(res["ok"], res)

    def test_a_stop_is_not_started_past(self):
        self.ask()
        self.click()
        pid = self.store.load().active_plan.plan_id
        self.start_task()
        self.h.dispatch("update_task_progress", {"task_id": 1, "status": "PENDING"})
        self.assertTrue(self.ui.runs.request(pid, "PAUSE", "잠깐"))
        with unreadable(name=RUNS):
            self.assertFalse(self.start_task()["ok"])
        self.assertEqual(self.store.load().active_plan.tasks[0].status, "PENDING")
        self.start_task()
        self.assertTrue(self.store.load().active_plan.halt)

    def test_finished_work_is_recorded_whatever_the_board_says(self):
        self.ask()
        self.click()
        self.assertTrue(self.start_task()["ok"])
        with mock.patch.object(self.ui.runs, "pending", side_effect=StoreReadError("held")):
            res = self.h.dispatch("update_task_progress", {
                "task_id": 1, "status": "DONE", "result_log": "out/list.txt 에 목록을 저장함"})
        self.assertTrue(res["ok"], res)
        plan = self.store.load().active_plan
        # Recorded, but the next task is not started for it: a stop may be waiting.
        self.assertEqual([t.status for t in plan.tasks], ["DONE", "PENDING"])
        self.assertEqual(res["next_task"]["task_id"], 2)


class TestADecisionOutlivesTheCallThatTookIt(LivePage):
    """Taken off the queue, then the plan could not be read or saved."""

    def break_after_taking(self, method, broken):
        """Run the next call with `broken` active from the moment a decision is taken."""
        real = getattr(self.ui.store, method)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)

        def take(*args):
            verdict = real(*args)
            if verdict is not None:
                stack.enter_context(broken())
            return verdict

        return mock.patch.object(self.ui.store, method, side_effect=take), stack

    @staticmethod
    def unwritable():
        real = os.replace

        def replace(src, dst):
            if Path(dst).name == STATE:
                raise PermissionError(13, "sharing violation")
            return real(src, dst)

        return mock.patch("planning.store.os.replace", side_effect=replace)

    def check(self, method, broken, call):
        patch, stack = self.break_after_taking(method, broken)
        with patch:
            res = call()
        stack.close()
        self.assertFalse(res["ok"], res)
        self.assertEqual(self.status(), "AWAITING_APPROVAL")
        # Nobody clicks again: the next call finds the answer where it was.
        res = self.start_task()
        self.assertTrue(res["ok"], res)
        plan = self.store.load().active_plan
        self.assertEqual(plan.approval.user_comment, "좋습니다")
        self.assertEqual(self.ui.store.peek(), [])

    def waiting_call(self):
        """An ASK_USER that finds the decision while it waits, not before."""
        real = self.h._apply_late_decision
        with mock.patch.object(self.h, "_apply_late_decision") as late:
            res = self.h.dispatch(
                "request_user_approval", {"decision": "ASK_USER", "plan_summary": "요약"})
        self.assertTrue(late.called)
        self.assertEqual(self.h._apply_late_decision, real)
        return res

    def decided_while_waiting(self, broken):
        self.ask()
        (entry,) = self.ui.store.peek()
        real_touch = self.ui.store.request_age

        def click_then_age(request_id):
            if self.ui.store.entry(entry["id"]).get("decision") is None:
                self.click(comment="좋습니다")
            return real_touch(request_id)

        with mock.patch.object(self.ui.store, "request_age", side_effect=click_then_age):
            self.check_waiting(broken)

    def check_waiting(self, broken):
        self.check("claim", broken, self.waiting_call)

    def test_the_waiting_call_cannot_read_the_plan(self):
        self.decided_while_waiting(unreadable)

    def test_the_waiting_call_cannot_save_the_plan(self):
        self.decided_while_waiting(self.unwritable)

    def test_the_late_collection_cannot_save_the_plan(self):
        self.ask()
        self.click(comment="좋습니다")
        self.check("claim_for_plan", self.unwritable, self.start_task)

    def test_a_newer_request_for_the_plan_is_not_pushed_aside(self):
        self.ask()
        self.click()
        (entry,) = self.ui.store.peek()
        verdict = self.ui.store.claim(entry["id"])
        newer = self.ui.store.publish(entry["plan_id"], "g", "d", [], "newer")
        self.assertFalse(self.ui.store.put_back(verdict))
        self.assertEqual([e["id"] for e in self.ui.store.peek()], [newer])


class TestADecisionThatCannotBeTaken(LivePage):
    """Readable, but not replaceable: the decision cannot leave the queue (D37)."""

    def setUp(self):
        super().setUp()
        self.ask()

    @staticmethod
    def held():
        real = os.replace

        def replace(src, dst):
            if Path(dst).name == QUEUE:
                raise PermissionError(5, "access denied")
            return real(src, dst)

        return mock.patch("planning.approval.os.replace", side_effect=replace)

    def look(self):
        return self.h.dispatch("get_current_plan", {"plan_id": "current"})

    def applied(self):
        lines = (self.state_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()
        return sum(json.loads(line)["event"] == "late_decision_applied" for line in lines)

    def test_it_is_applied_once_when_it_can_be(self):
        self.click()
        with self.held():
            for _ in range(3):
                res = self.look()
                self.assertFalse(res["ok"])
                self.assertEqual(res["error_code"], "INTERNAL_ERROR")
        self.assertEqual((self.applied(), self.status()), (0, "AWAITING_APPROVAL"))
        self.assertTrue(self.look()["ok"])
        self.look()
        self.assertEqual((self.applied(), self.status()), (1, "APPROVED"))

    def test_a_revision_does_not_undo_the_redraft_that_answered_it(self):
        self.click("REVISE", "근거를 보강해 주세요")
        with self.held():
            self.look()
        self.look()
        self.assertEqual(self.status(), "DRAFTING")
        self.think(need_more_thinking=False, task_list=self.TASKS)
        self.look()
        self.assertEqual((self.applied(), self.status()), (1, "AWAITING_APPROVAL"))

    def test_the_model_cannot_approve_over_a_rejection_stuck_on_the_queue(self):
        self.click("REJECTED")
        with self.held():
            res = self.h.dispatch("request_user_approval", {"decision": "APPROVED"})
        self.assertFalse(res["ok"])
        self.assertEqual(self.status(), "AWAITING_APPROVAL")
        self.look()
        (plan,) = self.store.load().plans.values()
        self.assertEqual(plan.plan_status, "CANCELLED")

    def test_a_waiting_call_asks_again_until_it_can(self):
        (entry,) = self.ui.store.peek()
        self.click()
        with self.held():
            self.assertIsNone(self.ui.store.claim(entry["id"]))
        self.assertEqual(self.ui.store.claim(entry["id"]).decision, "APPROVED")
        self.assertIsNone(self.ui.store.claim(entry["id"]))


class TestThePageWithAnUnreadableFile(ReadErrorCase):
    """An empty answer clears the cards and deletes what the human was typing."""

    def test_it_is_told_to_try_again_not_that_nothing_is_there(self):
        ui = ApprovalServer(ApprovalStore(self.state_dir), port=0, open_browser=False)
        self.assertTrue(ui.start())
        self.addCleanup(ui.shutdown)
        ui.store.publish("p1", "goal", "d", [], "f1")
        url = f"http://127.0.0.1:{ui._httpd.server_address[1]}/api/pending"
        for name in (QUEUE, RUNS):
            with self.subTest(name), unreadable(name=name):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(url, timeout=5)
                self.assertEqual(caught.exception.code, 503)
                # Not JSON, so a tab opened before this version keeps its cards too.
                with caught.exception as resp, self.assertRaises(ValueError):
                    json.loads(resp.read().decode("utf-8"))
        with urllib.request.urlopen(url, timeout=5) as resp:
            self.assertEqual(len(json.loads(resp.read())["requests"]), 1)


@unittest.skipUnless(os.name == "nt", "Windows file sharing")
class TestRealWindowsLock(HandlerTestCase):
    """The same, with the operating system doing the refusing."""

    SHARE_NOTHING, SHARE_READ, SHARE_DELETE = 0, 1, 4

    def hold(self, share, path=None):
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        ]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        generic_read, open_existing = 0x80000000, 3
        handle = k32.CreateFileW(
            str(path or self.store.state_path), generic_read, share, None, open_existing, 0, None
        )
        self.assertNotEqual(handle, wintypes.HANDLE(-1).value, ctypes.get_last_error())
        return lambda: k32.CloseHandle(handle)

    def test_a_held_file_is_neither_quarantined_nor_lost(self):
        self.approve_flow(["a"])
        before = self.store.state_path.read_bytes()
        for share in (self.SHARE_DELETE, self.SHARE_NOTHING):
            with self.subTest(share=share):
                release = self.hold(share)
                try:
                    with mock.patch.object(store_module, "READ_RETRY_SEC", 0.05):
                        with self.assertRaises(StoreReadError):
                            self.store.load()
                finally:
                    release()
                self.assertEqual(self.store.state_path.read_bytes(), before)
        self.assertEqual(list(self.state_dir.glob("plan_state.corrupt.*.json")), [])

    def test_a_held_queue_and_board_keep_what_the_human_said(self):
        queue, board = ApprovalStore(self.state_dir), RunBoard(self.state_dir)
        rid = queue.publish("p1", "g", "d", [], "f1")
        self.assertTrue(queue.record_decision(rid, "APPROVED", ""))
        board.sync({"p1": {"rev": "1"}})
        board.request("p1", "PAUSE", "")
        # Let go between the read and the write - the moment that lost the file.
        for store, call in (
            (queue, lambda: queue.publish("p2", "g", "d", [], "f2")),
            (board, lambda: board.sync({"p1": {"rev": "2"}})),
        ):
            with self.subTest(store.path.name):
                release = self.hold(self.SHARE_NOTHING, store.path)
                real = store._write

                def write(record):
                    release()
                    return real(record)

                with mock.patch.object(store_module, "READ_RETRY_SEC", 0.05), \
                        mock.patch.object(store, "_write", side_effect=write) as wrote:
                    call()
                if not wrote.called:
                    release()
        self.assertIsNotNone(queue.claim(rid))
        self.assertIsNotNone(board.pending("p1"))

    def test_a_decision_held_in_the_queue_is_taken_once(self):
        queue = ApprovalStore(self.state_dir)
        rid = queue.publish("p1", "g", "d", [], "f1")
        self.assertTrue(queue.record_decision(rid, "APPROVED", ""))
        release = self.hold(self.SHARE_READ, queue.path)
        try:
            self.assertIsNone(queue.claim(rid))
            with self.assertRaises(StoreWriteError):
                queue.claim_for_plan("p1", "f1")
        finally:
            release()
        self.assertIsNotNone(queue.claim_for_plan("p1", "f1"))
        self.assertIsNone(queue.claim_for_plan("p1", "f1"))

    def test_a_file_released_in_time_is_read(self):
        self.approve_flow(["a"])
        release = self.hold(self.SHARE_NOTHING)
        timer = threading.Timer(0.2, release)
        timer.start()
        self.addCleanup(timer.join)
        started = time.monotonic()
        with mock.patch.object(store_module, "READ_RETRY_SEC", 10.0):
            state = self.store.load()
        self.assertGreater(time.monotonic() - started, 0.1)
        self.assertEqual(state.active_plan.plan_status, "APPROVED")


if __name__ == "__main__":
    unittest.main()
