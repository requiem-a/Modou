from datetime import datetime, timezone
import errno
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from metrics import export_report


class DirectorySyncTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.board = self.root / "blackboard.jsonl"
        self.board.write_bytes(b"")
        self.target = self.root / "report.html"

    def export(self, **options):
        return export_report(self.board, self.target, format="html",
                             now=datetime(2026, 12, 16, tzinfo=timezone.utc), **options)

    @unittest.skipUnless(os.name == "posix", "requires real POSIX directory fsync")
    def test_file_sync_precedes_link_and_directory_sync_follows_link(self):
        real_sync = os.fsync
        sequence = []

        def sync(fd):
            directory = stat.S_ISDIR(os.fstat(fd).st_mode)
            sequence.append("directory" if directory else "file")
            self.assertEqual(self.target.exists(), directory)
            real_sync(fd)

        with patch("metrics.os.fsync", side_effect=sync):
            result = self.export(sync_directory=True)
        self.assertEqual(sequence, ["file", "directory"])
        self.assertEqual(result["bytes_written"], self.target.stat().st_size)

    @unittest.skipUnless(os.name == "posix", "requires POSIX file descriptors")
    def test_directory_sync_failure_leaves_visible_report_and_closes_descriptor(self):
        real_sync, descriptors = os.fsync, []
        failure = OSError(errno.EIO, "directory sync failed")

        def sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                descriptors.append(fd)
                raise failure
            real_sync(fd)

        with patch("metrics.os.fsync", side_effect=sync):
            with self.assertRaises(OSError) as raised:
                self.export(sync_directory=True)
        self.assertIs(raised.exception, failure)
        self.assertTrue(self.target.read_text(encoding="utf-8").endswith("</html>"))
        self.assertEqual(len(descriptors), 1)
        with self.assertRaises(OSError):
            os.fstat(descriptors[0])
        with self.assertRaises(FileExistsError):
            self.export(sync_directory=True)

    def test_invalid_or_unsupported_request_does_not_create_artifacts(self):
        for value in (None, 0, 1, "yes"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.export(sync_directory=value)
        with patch("metrics.os.name", "nt"):
            with self.assertRaises(NotImplementedError):
                self.export(sync_directory=True)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob("*.pending")), [])

    def test_default_syncs_only_file(self):
        real_sync, kinds = os.fsync, []

        def sync(fd):
            kinds.append(stat.S_ISDIR(os.fstat(fd).st_mode))
            real_sync(fd)

        with patch("metrics.os.fsync", side_effect=sync):
            self.export()
        self.assertEqual(kinds, [False])
