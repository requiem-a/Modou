from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from blackboard import append_event
from metrics import export_report


class ReportExportTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 10, tzinfo=timezone.utc)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.board = self.root / "blackboard.jsonl"
        for minute in (0, 1):
            append_event(self.board, {"ts": f"2026-12-16T12:0{minute}:00Z",
                                      "session": "二级-开发-01", "type": "progress",
                                      "task": "T-0001", "msg": "working"})

    def test_exports_markdown_and_html_without_overwrite(self):
        for extension, format, marker in (("md", "markdown", "# Agent run report"),
                                          ("html", "html", "<!doctype html>")):
            target = self.root / f"report.{extension}"
            result = export_report(self.board, target, format=format, now=self.NOW)
            encoded = target.read_bytes()
            relative = target.relative_to(Path.cwd()).as_posix()
            self.assertEqual(result, {"path": relative, "format": format,
                                      "bytes_written": len(encoded)})
            self.assertIn(marker.encode(), encoded)
            self.assertIn(b"Source: unspecified", encoded)
            before = encoded
            with self.assertRaises(FileExistsError):
                export_report(self.board, target, format=format, now=self.NOW)
            self.assertEqual(target.read_bytes(), before)

    def test_invalid_blackboard_and_options_create_no_report(self):
        target = self.root / "never-created.html"
        original = self.board.read_bytes()
        self.board.write_bytes(original.replace(b"working", b"tampered"))
        with self.assertRaises(ValueError):
            export_report(self.board, target, format="html", now=self.NOW)
        self.assertFalse(target.exists())
        self.board.write_bytes(original)
        for options in ({"format": "pdf"}, {"format": "html", "now": datetime(2026, 12, 16)}):
            with self.subTest(options=options), self.assertRaises((ValueError, TypeError)):
                export_report(self.board, target, now=self.NOW, **options)
            self.assertFalse(target.exists())
        for provenance in ("", "  ", None, 2):
            with self.subTest(provenance=provenance), self.assertRaises(ValueError):
                export_report(self.board, target, format="html", now=self.NOW,
                              provenance=provenance)
            self.assertFalse(target.exists())

    def test_source_is_visible_and_escaped_in_both_formats(self):
        for format, extension in (("markdown", "md"), ("html", "html")):
            target = self.root / f"tagged.{extension}"
            export_report(self.board, target, format=format, now=self.NOW,
                          provenance='auto:<script>alert("x")</script>')
            content = target.read_text(encoding="utf-8")
            self.assertIn("Source:", content)
            if format == "markdown":
                self.assertIn('Source: auto:<script>alert("x")</script>', content)
            else:
                self.assertIn("auto:&lt;script&gt;", content)
                self.assertNotIn("<script>", content)

    def test_export_is_project_scoped_and_blackboard_stays_unchanged(self):
        before = self.board.read_bytes()
        reports = self.root / "reports"
        reports.mkdir()
        result = export_report(self.board, reports / "run.html", format="html", now=self.NOW)
        self.assertEqual(result["path"], (reports / "run.html").relative_to(Path.cwd()).as_posix())
        self.assertEqual(self.board.read_bytes(), before)
        for output in ("../outside.html",):
            with self.subTest(output=output), self.assertRaises(ValueError):
                export_report(self.board, output, format="html", now=self.NOW)

    def test_missing_source_and_output_creation_failures_never_return_success(self):
        target = self.root / "not-written.html"
        missing_board = self.root / "missing.jsonl"
        with self.assertRaises(FileNotFoundError):
            export_report(missing_board, target, format="html", now=self.NOW)
        self.assertFalse(target.exists())

        missing_parent_target = self.root / "missing-directory" / "report.html"
        with self.assertRaises(FileNotFoundError):
            export_report(self.board, missing_parent_target, format="html", now=self.NOW)
        self.assertFalse(missing_parent_target.parent.exists())

        with patch("metrics.os.open", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(PermissionError, "denied"):
                export_report(self.board, target, format="html", now=self.NOW)
        self.assertFalse(target.exists())

    def test_write_error_retains_pending_but_creates_no_final_report(self):
        target = self.root / "write-failed.html"
        real_fdopen = os.fdopen

        class FailingWriter:
            def __init__(self, fd, mode):
                self.stream = real_fdopen(fd, mode)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.stream.close()

            def write(self, content):
                self.stream.write(content[:10])
                raise OSError("disk write failed")

        with patch("metrics.os.fdopen", side_effect=FailingWriter):
            with self.assertRaisesRegex(OSError, "disk write failed"):
                export_report(self.board, target, format="html", now=self.NOW)
        self.assertFalse(target.exists())
        pending = list(self.root.glob(".write-failed.html.*.pending"))
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].stat().st_size, 10)
        # A retry uses a different pending name and creates a complete report.
        export_report(self.board, target, format="html", now=self.NOW)
        self.assertTrue(target.read_text(encoding="utf-8").endswith("</html>"))
        self.assertEqual(pending[0].stat().st_size, 10)

    def test_sync_failure_never_exposes_final_report(self):
        target = self.root / "sync-failed.md"
        with patch("metrics.os.fsync", side_effect=OSError("sync failed")):
            with self.assertRaisesRegex(OSError, "sync failed"):
                export_report(self.board, target, format="markdown", now=self.NOW)
        self.assertFalse(target.exists())
        self.assertEqual(len(list(self.root.glob(".sync-failed.md.*.pending"))), 1)

    def test_final_name_appears_only_after_sync_and_no_overwrite_on_race(self):
        target = self.root / "complete.html"
        real_fsync, real_link = os.fsync, os.link

        def sync(fd):
            self.assertFalse(target.exists())
            return real_fsync(fd)

        with patch("metrics.os.fsync", side_effect=sync):
            export_report(self.board, target, format="html", now=self.NOW)
        pending = list(self.root.glob(".complete.html.*.pending"))
        self.assertEqual(len(pending), 1)
        self.assertTrue(os.path.samefile(pending[0], target))

        raced = self.root / "raced.html"

        def compete(source, destination):
            Path(destination).write_bytes(b"competing report")
            return real_link(source, destination)

        with patch("metrics.os.link", side_effect=compete):
            with self.assertRaises(FileExistsError):
                export_report(self.board, raced, format="html", now=self.NOW)
        self.assertEqual(raced.read_bytes(), b"competing report")
