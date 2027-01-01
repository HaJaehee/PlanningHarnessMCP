"""A state file that cannot be read is not a corrupt one (D35).

Another program holding plan_state.json for a moment used to cost every plan in it: the
good file was quarantined, or - when even the rename was refused - overwritten by the next
save with the empty state load() had returned.
"""

from __future__ import annotations

import contextlib
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_server import HandlerTestCase  # noqa: E402

from planning import store as store_module  # noqa: E402
from planning.store import StoreReadError  # noqa: E402

REAL_READ = Path.read_bytes


@contextlib.contextmanager
def unreadable(times=None, after=0):
    """Refuse reads of the state file: `after` good ones first, then `times` (None = all)."""
    seen = {"n": 0}

    def read(path):
        if path.name != "plan_state.json":
            return REAL_READ(path)
        seen["n"] += 1
        turn = seen["n"] - after
        if turn > 0 and (times is None or turn <= times):
            raise PermissionError(13, "sharing violation")
        return REAL_READ(path)

    with mock.patch.object(Path, "read_bytes", read):
        yield seen


class TestStateReadErrors(HandlerTestCase):
    def setUp(self):
        super().setUp()
        for name, value in (("READ_RETRY_SEC", 0.05), ("READ_RETRY_INTERVAL_SEC", 0.005)):
            patcher = mock.patch.object(store_module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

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


@unittest.skipUnless(os.name == "nt", "Windows file sharing")
class TestRealWindowsLock(HandlerTestCase):
    """The same, with the operating system doing the refusing."""

    SHARE_NOTHING, SHARE_DELETE = 0, 4

    def hold(self, share):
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
            str(self.store.state_path), generic_read, share, None, open_existing, 0, None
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
