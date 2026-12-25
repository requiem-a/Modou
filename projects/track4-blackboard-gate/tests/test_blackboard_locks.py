import os
import errno
import threading
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import blackboard as bb


class LockBoundaryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "blackboard.jsonl"
        self.lock_path = self.path.with_name(self.path.name + ".lock")

    def windows(self, locking):
        # Replace this module's os binding, not global os.name used by pathlib.
        return (patch.object(bb, "os", SimpleNamespace(name="nt", SEEK_END=os.SEEK_END)),
                patch.dict("sys.modules", msvcrt=SimpleNamespace(
                    locking=locking, LK_LOCK=1, LK_UNLCK=0)))

    def test_windows_lock_initializes_byte_and_unlocks_on_body_error(self):
        calls = []

        def locking(fd, mode, size):
            calls.append((mode, size, os.lseek(fd, 0, os.SEEK_CUR)))
            self.assertEqual(self.lock_path.read_bytes(), b"\0")

        platform, module = self.windows(locking)
        with platform, module:
            with self.assertRaisesRegex(RuntimeError, "body failed"):
                with bb._exclusive_log_lock(self.path):
                    raise RuntimeError("body failed")
            # Repeated use must not grow the persistent byte-lock file.
            with bb._exclusive_log_lock(self.path):
                pass
        self.assertEqual(calls, [(1, 1, 0), (0, 1, 0)] * 2)
        self.assertEqual(self.lock_path.read_bytes(), b"\0")

    def test_windows_existing_lock_file_is_preserved(self):
        self.lock_path.write_bytes(b"persistent-lock")
        locking = Mock()
        platform, module = self.windows(locking)
        with platform, module, bb._exclusive_log_lock(self.path):
            self.assertEqual(self.lock_path.read_bytes(), b"persistent-lock")
        self.assertEqual([call.args[1:] for call in locking.call_args_list], [(1, 1), (0, 1)])
        self.assertEqual(self.lock_path.read_bytes(), b"persistent-lock")

    def test_failed_windows_acquisition_never_enters_body_or_unlocks(self):
        locking = Mock(side_effect=OSError("lock unavailable"))
        platform, module = self.windows(locking)
        with platform, module, self.assertRaisesRegex(OSError, "unavailable"):
            with bb._exclusive_log_lock(self.path):
                self.fail("failed acquisition must not enter the critical section")
        self.assertEqual(locking.call_count, 1)
        self.assertFalse(self.path.exists())
        # A subsequent successful acquisition still has a matching unlock.
        locking = Mock()
        platform, module = self.windows(locking)
        with platform, module, bb._exclusive_log_lock(self.path):
            pass
        self.assertEqual(locking.call_count, 2)

    def test_posix_unlocks_after_error_but_not_after_acquisition_failure(self):
        locking = Mock()
        fake = SimpleNamespace(flock=locking, LOCK_EX=2, LOCK_UN=8)
        with patch.object(bb, "os", SimpleNamespace(name="posix")), patch.dict(
                "sys.modules", fcntl=fake):
            with self.assertRaisesRegex(RuntimeError, "body failed"):
                with bb._exclusive_log_lock(self.path):
                    raise RuntimeError("body failed")
            self.assertEqual([call.args[1] for call in locking.call_args_list], [2, 8])
            locking.reset_mock(side_effect=True)
            locking.side_effect = OSError("acquire failed")
            with self.assertRaisesRegex(OSError, "acquire failed"):
                with bb._exclusive_log_lock(self.path):
                    self.fail("must not enter")
            self.assertEqual(locking.call_count, 1)

    def test_thread_contention_times_out_and_allows_retry(self):
        held, release = threading.Event(), threading.Event()

        def holder():
            with bb._exclusive_log_lock(self.path):
                held.set()
                release.wait(5)

        worker = threading.Thread(target=holder)
        worker.start()
        try:
            self.assertTrue(held.wait(2))
            with self.assertRaises(TimeoutError):
                with bb._exclusive_log_lock(self.path, 0.02):
                    self.fail("must not acquire")
        finally:
            release.set()
            worker.join(2)
        with bb._exclusive_log_lock(self.path, 0):
            pass

    def test_windows_timed_lock_retries_contention_and_propagates_other_errors(self):
        fake = SimpleNamespace(LK_LOCK=1, LK_NBLCK=2, LK_UNLCK=0,
                               locking=Mock(side_effect=[OSError(errno.EACCES, "busy"), None, None]))
        with patch.object(bb, "os", SimpleNamespace(name="nt", SEEK_END=os.SEEK_END)), patch.dict(
                "sys.modules", msvcrt=fake):
            with bb._exclusive_log_lock(self.path, 1):
                pass
            self.assertEqual([c.args[1] for c in fake.locking.call_args_list], [2, 2, 0])
            fake.locking = Mock(side_effect=OSError(errno.EACCES, "busy"))
            with self.assertRaises(TimeoutError):
                with bb._exclusive_log_lock(self.path, 0):
                    self.fail("must not enter")
            self.assertEqual(fake.locking.call_count, 1)
            fake.locking = Mock(side_effect=OSError(errno.EIO, "disk error"))
            with self.assertRaisesRegex(OSError, "disk error"):
                with bb._exclusive_log_lock(self.path, 1):
                    self.fail("must not enter")

    @unittest.skipIf(os.name == "nt", "real flock test requires POSIX")
    def test_posix_file_contention_rejects_append_without_mutating_log(self):
        import fcntl
        self.path.write_bytes(b"")
        event = {"ts": "2026-12-16T12:00:00Z", "session": "主会话",
                 "type": "note", "task": None, "msg": "test"}
        with self.lock_path.open("a+b") as holder:
            fcntl.flock(holder.fileno(), fcntl.LOCK_EX)
            for operation in (lambda: bb.read_events(self.path, lock_timeout=0),
                              lambda: bb.query_events(self.path, lock_timeout=0),
                              lambda: bb.append_event(self.path, event, lock_timeout=0)):
                with self.assertRaises(TimeoutError):
                    operation()
            self.assertEqual(self.path.read_bytes(), b"")
        self.assertEqual(bb.read_events(self.path, lock_timeout=0), [])
        bb.append_event(self.path, event, lock_timeout=0)
        self.assertEqual(len(bb.read_events(self.path)), 1)

    def test_invalid_timeout_is_rejected_even_for_missing_log(self):
        for value in (True, -1, "1", float("inf"), float("nan"), 1e100):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bb.read_events(self.path, lock_timeout=value)
        self.assertFalse(self.lock_path.exists())

    def test_huge_integer_timeout_rejects_all_entries_before_file_creation(self):
        event = {"ts": "2026-12-16T12:00:00Z", "session": "主会话",
                 "type": "note", "task": None, "msg": "timeout boundary"}
        budget = 10 ** 1000
        operations = (
            lambda: bb.read_events(self.path, lock_timeout=budget),
            lambda: bb.query_events(self.path, lock_timeout=budget),
            lambda: bb.append_event(self.path, event, lock_timeout=budget),
        )
        for operation in operations:
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(ValueError, "lock_timeout"):
                    operation()
                self.assertFalse(self.path.exists())
                self.assertFalse(self.lock_path.exists())
                self.assertFalse(self.path.with_name("blackboard.head").exists())
        stored = bb.append_event(self.path, event, lock_timeout=0)
        self.assertEqual(bb.read_events(self.path, lock_timeout=0), [stored])
