import os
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
