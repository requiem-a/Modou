import errno
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agentspec import atomic_write_at


@unittest.skipUnless(hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW"),
                     "requires directory-relative opens")
class AtomicWriteAtTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.agent = self.root / "agent"
        self.agent.mkdir()
        self.target = self.agent / "blackboard.head"
        self.target.write_text("old")
        self.fd = os.open(self.agent, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.fd)

    def test_published_in_pinned_directory_after_path_replacement(self):
        replace = os.replace
        backup = self.root / "saved"
        calls = []

        def swap(source, target, **kwargs):
            self.agent.rename(backup)
            self.agent.mkdir()
            self.target.write_text("replacement")
            calls.append(kwargs)
            return replace(source, target, **kwargs)

        with patch("agentspec.os.replace", side_effect=swap):
            atomic_write_at(self.fd, "blackboard.head", "新链头\n")
        self.assertEqual(self.target.read_text(), "replacement")
        self.assertEqual((backup / "blackboard.head").read_text(), "新链头\n")
        self.assertEqual(calls, [{"src_dir_fd": self.fd, "dst_dir_fd": self.fd}])
        self.assertEqual(list(backup.iterdir()), [backup / "blackboard.head"])

    def test_sync_failure_preserves_target_and_closes_temp_handle(self):
        handles = []
        real_open = os.open

        def opened(*args, **kwargs):
            fd = real_open(*args, **kwargs)
            handles.append(fd)
            return fd

        with patch("agentspec.os.open", side_effect=opened), \
                patch("agentspec.os.fsync", side_effect=OSError("sync failed")):
            with self.assertRaisesRegex(OSError, "sync failed"):
                atomic_write_at(self.fd, "blackboard.head", "new")
        self.assertEqual(self.target.read_text(), "old")
        self.assertEqual(list(self.agent.iterdir()), [self.target])
        self.assertEqual(len(handles), 1)
        with self.assertRaises(OSError) as error:
            os.fstat(handles[0])
        self.assertEqual(error.exception.errno, errno.EBADF)

    def test_invalid_filenames_rejected_without_writes(self):
        for name in (None, "", ".", "..", "../escape", "/absolute", "a/b", "a\\b", "a\0b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                atomic_write_at(self.fd, name, "new")
        self.assertEqual(self.target.read_text(), "old")
        self.assertEqual(list(self.agent.iterdir()), [self.target])
