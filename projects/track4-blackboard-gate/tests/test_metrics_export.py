from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import stat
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
            with self.subTest(provenance=provenance), patch("metrics.read_events") as reader, patch(
                    "metrics.os.open") as writer:
                with self.assertRaisesRegex(ValueError, "provenance"):
                    export_report(self.board, target, format="html", now=self.NOW,
                                  provenance=provenance)
                reader.assert_not_called()
                writer.assert_not_called()
            self.assertFalse(target.exists())

    def test_result_adapter_failure_prevents_publication_and_allows_retry(self):
        append_event(self.board, {"ts": "2026-12-16T12:02:00Z",
                                  "session": "二级-开发-01", "type": "test",
                                  "task": "T-0001", "msg": "actual test passed"})
        before = (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes())
        failure = RuntimeError("adapter unavailable")

        def fail_adapter(event):
            raise failure

        for index, adapter in enumerate((fail_adapter, lambda event: "passed")):
            with self.subTest(adapter=index):
                target = self.root / f"adapter-{index}.html"
                expected = RuntimeError if index == 0 else ValueError
                with patch("metrics.render_html") as render, patch("metrics.os.link") as link:
                    with self.assertRaises(expected) as raised:
                        export_report(self.board, target, format="html", now=self.NOW,
                                      test_result_of=adapter)
                    if index == 0:
                        self.assertIs(raised.exception, failure)
                    render.assert_not_called()
                    link.assert_not_called()
                self.assertFalse(target.exists())
                self.assertEqual(list(self.root.glob(f".{target.name}.*.pending")), [])
                export_report(self.board, target, format="html", now=self.NOW,
                              test_result_of=lambda event: True)
                self.assertIn("100.0%", target.read_text(encoding="utf-8"))
                self.assertEqual(
                    (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes()), before)

    def test_format_requires_supported_string_before_loading_blackboard(self):
        target = self.root / "format-check.html"
        before = (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes())
        for invalid in ([], {}, {"html"}, bytearray(b"html"), None, True, b"html", "pdf"):
            with self.subTest(format=invalid), patch("metrics.read_events") as reader, patch(
                    "metrics.os.open") as writer:
                with self.assertRaisesRegex(ValueError, "format must"):
                    export_report(self.board, target, format=invalid, now=self.NOW)
                reader.assert_not_called()
                writer.assert_not_called()
                self.assertFalse(target.exists())
                self.assertEqual(
                    (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes()),
                    before)
        result = export_report(self.board, target, format="html", now=self.NOW)
        self.assertEqual(result["format"], "html")
        self.assertEqual(result["bytes_written"], len(target.read_bytes()))

    def test_source_is_visible_and_escaped_in_both_formats(self):
        for format, extension in (("markdown", "md"), ("html", "html")):
            target = self.root / f"tagged.{extension}"
            export_report(self.board, target, format=format, now=self.NOW,
                          provenance='auto:<script>alert("x")</script>')
            content = target.read_text(encoding="utf-8")
            self.assertIn("Source:", content)
            if format == "markdown":
                self.assertIn('Source: auto:&lt;script&gt;alert("x")&lt;/script&gt;', content)
            else:
                self.assertIn("auto:&lt;script&gt;", content)
                self.assertNotIn("<script>", content)

    def test_markdown_source_cannot_inject_markup_or_report_sections(self):
        from html import unescape

        for index, source in enumerate(("auto:&lt;tag&gt;", "[source](https://invalid.test)",
                                        "auto:本文\r\n# Forged report\n<script>x</script>")):
            with self.subTest(source=source):
                target = self.root / f"source-{index}.md"
                export_report(self.board, target, format="markdown", now=self.NOW,
                              provenance=source)
                content = target.read_text(encoding="utf-8")
                line = next(line for line in content.splitlines() if line.startswith("Source: "))
                self.assertEqual(unescape(line[len("Source: "):]), source)
                self.assertNotIn("<script>", content)
                self.assertNotIn("[source]", content)
                self.assertEqual(content.count("\n# Forged report"), 0)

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

    def test_trailing_separator_cannot_turn_requested_file_into_normalized_path(self):
        target = self.root / "directory-shaped.html"
        requested = str(target) + os.sep
        before = (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes())
        with patch("metrics.read_events") as reader, patch("metrics.os.open") as writer:
            with self.assertRaisesRegex(ValueError, "report paths"):
                export_report(self.board, requested, format="html", now=self.NOW)
        reader.assert_not_called()
        writer.assert_not_called()
        self.assertFalse(target.exists())
        self.assertEqual(
            (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes()), before)

    @unittest.skipIf(os.name == "nt", "real symlink fixture requires POSIX")
    def test_cyclic_source_or_target_rejects_before_reading_or_creating_report(self):
        root = Path(tempfile.mkdtemp(prefix=".export-loop-", dir=Path.cwd()))
        loop = root / "loop"
        loop.symlink_to("loop", target_is_directory=True)
        target = root / "report.html"
        before = (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes())
        for source, output in ((loop / "blackboard.jsonl", target),
                               (self.board, loop / "report.html")):
            with self.subTest(source=source, output=output), patch(
                    "metrics.read_events") as reader, patch("metrics.os.open") as writer:
                with self.assertRaisesRegex(ValueError, "report paths"):
                    export_report(source, output, format="html", now=self.NOW)
                reader.assert_not_called()
                writer.assert_not_called()
                self.assertFalse(target.exists())
                self.assertEqual(os.readlink(loop), "loop")
                self.assertEqual(
                    (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes()),
                    before)
        result = export_report(self.board, target, format="html", now=self.NOW)
        self.assertEqual(result["bytes_written"], len(target.read_bytes()))

    @unittest.skipIf(os.name == "nt", "real symlink fixture requires POSIX")
    def test_dangling_output_link_rejects_without_creating_its_referent(self):
        root = Path(tempfile.mkdtemp(prefix=".export-dangling-", dir=Path.cwd()))
        link = root / "report.html"
        referent = root / "missing.html"
        link.symlink_to(referent.name)
        before = (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes())
        with self.assertRaises(FileExistsError):
            export_report(self.board, link, format="html", now=self.NOW)
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), referent.name)
        self.assertFalse(referent.exists())
        self.assertEqual(list(root.glob("*.pending")), [])
        self.assertEqual(
            (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes()),
            before)
        # An explicitly named absent file still permits a new publication.
        result = export_report(self.board, referent, format="html", now=self.NOW)
        self.assertEqual(result["bytes_written"], len(referent.read_bytes()))
        self.assertEqual(link.read_bytes(), referent.read_bytes())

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

    def test_fdopen_failure_closes_descriptor_and_allows_fresh_retry(self):
        target = self.root / "fdopen-failed.html"
        descriptors = []

        def fail_fdopen(descriptor, mode):
            descriptors.append(descriptor)
            raise OSError("stream creation failed")

        with patch("metrics.os.fdopen", side_effect=fail_fdopen):
            with self.assertRaisesRegex(OSError, "stream creation failed"):
                export_report(self.board, target, format="html", now=self.NOW)
        self.assertEqual(len(descriptors), 1)
        try:
            with self.assertRaises(OSError) as raised:
                os.fstat(descriptors[0])
            self.assertEqual(raised.exception.errno, errno.EBADF)
        finally:
            try:
                os.close(descriptors[0])
            except OSError:
                pass
        self.assertFalse(target.exists())
        pending = list(self.root.glob(".fdopen-failed.html.*.pending"))
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].stat().st_size, 0)
        result = export_report(self.board, target, format="html", now=self.NOW)
        self.assertEqual(result["bytes_written"], len(target.read_bytes()))
        self.assertEqual(pending[0].stat().st_size, 0)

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

    def test_short_write_or_flush_failure_never_links_report_and_allows_retry(self):
        real_fdopen = os.fdopen
        before = (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes())
        for failure in ("short-write", "flush"):
            with self.subTest(failure=failure):
                target = self.root / f"{failure}.html"

                class FailingWriter:
                    def __init__(self, descriptor, mode):
                        self.stream = real_fdopen(descriptor, mode)

                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        self.stream.close()

                    def write(self, content):
                        if failure == "short-write":
                            return self.stream.write(content[:10])
                        return self.stream.write(content)

                    def flush(self):
                        raise OSError("flush failed")

                message = "report write was incomplete" if failure == "short-write" else "flush failed"
                with patch("metrics.os.fdopen", side_effect=FailingWriter), patch(
                        "metrics.os.link") as link, patch("metrics.os.fsync") as sync:
                    with self.assertRaisesRegex(OSError, message):
                        export_report(self.board, target, format="html", now=self.NOW)
                    link.assert_not_called()
                    sync.assert_not_called()
                self.assertFalse(target.exists())
                pending = list(self.root.glob(f".{target.name}.*.pending"))
                self.assertEqual(len(pending), 1)
                retained = pending[0].read_bytes()
                self.assertTrue(retained)
                if failure == "short-write":
                    self.assertEqual(len(retained), 10)
                result = export_report(self.board, target, format="html", now=self.NOW)
                self.assertEqual(result["bytes_written"], len(target.read_bytes()))
                self.assertEqual(pending[0].read_bytes(), retained)
                self.assertEqual(
                    (self.board.read_bytes(), self.board.with_suffix(".head").read_bytes()), before)

    def test_export_forwards_lock_timeout_before_render_or_create(self):
        target = self.root / "timeout.html"
        with patch("metrics.read_events", side_effect=TimeoutError("busy")) as reader:
            with self.assertRaisesRegex(TimeoutError, "busy"):
                export_report(self.board, target, format="html", now=self.NOW,
                              lock_timeout=0)
            reader.assert_called_once_with(self.board.resolve(), lock_timeout=0)
        self.assertFalse(target.exists())

    def test_sync_failure_never_exposes_final_report(self):
        target = self.root / "sync-failed.md"
        with patch("metrics.os.fsync", side_effect=OSError("sync failed")):
            with self.assertRaisesRegex(OSError, "sync failed"):
                export_report(self.board, target, format="markdown", now=self.NOW)
        self.assertFalse(target.exists())
        self.assertEqual(len(list(self.root.glob(".sync-failed.md.*.pending"))), 1)

    @unittest.skipUnless(os.name == "posix", "directory fsync is POSIX-only")
    def test_directory_sync_happens_after_link_and_failure_keeps_published_report(self):
        target = self.root / "directory-synced.html"
        real_fsync = os.fsync
        calls = []

        def observe_fsync(descriptor):
            calls.append(stat.S_ISDIR(os.fstat(descriptor).st_mode))
            if len(calls) == 2:
                self.assertTrue(target.exists())
            return real_fsync(descriptor)

        with patch("metrics.os.fsync", side_effect=observe_fsync):
            result = export_report(self.board, target, format="html", now=self.NOW,
                                   sync_directory=True)
        self.assertEqual(result["path"], target.relative_to(Path.cwd()).as_posix())
        self.assertEqual(len(calls), 2)
        self.assertFalse(calls[0])
        self.assertTrue(calls[1])
        self.assertTrue(target.read_bytes().endswith(b"</html>"))

        failed = self.root / "directory-sync-failed.html"
        real_fsync_calls = 0

        def fail_directory_sync(descriptor):
            nonlocal real_fsync_calls
            real_fsync_calls += 1
            if real_fsync_calls == 2:
                self.assertTrue(failed.exists())
                raise OSError("directory sync failed")
            return real_fsync(descriptor)

        with patch("metrics.os.fsync", side_effect=fail_directory_sync):
            with self.assertRaisesRegex(OSError, "directory sync failed"):
                export_report(self.board, failed, format="html", now=self.NOW,
                              sync_directory=True)
        self.assertTrue(failed.exists())
        self.assertEqual(len(list(self.root.glob(".directory-sync-failed.html.*.pending"))), 1)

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

    def test_link_failures_preserve_errno_and_allow_fresh_retry(self):
        before = self.board.read_bytes()
        for error in (errno.EXDEV, errno.EPERM, errno.ENOTSUP):
            with self.subTest(errno=error):
                target = self.root / f"unsupported-{error}.html"
                failure = OSError(error, "hard link unavailable")
                with patch("metrics.os.link", side_effect=failure) as link:
                    with self.assertRaises(OSError) as raised:
                        export_report(self.board, target, format="html", now=self.NOW)
                    self.assertIs(raised.exception, failure)
                    self.assertEqual(raised.exception.errno, error)
                    link.assert_called_once()
                self.assertFalse(target.exists())
                pending = list(self.root.glob(f".{target.name}.*.pending"))
                self.assertEqual(len(pending), 1)
                staged = pending[0].read_bytes()
                self.assertTrue(staged.decode("utf-8").endswith("</html>"))

                result = export_report(self.board, target, format="html", now=self.NOW)
                retained = list(self.root.glob(f".{target.name}.*.pending"))
                self.assertEqual(len(retained), 2)
                self.assertEqual(pending[0].read_bytes(), staged)
                self.assertFalse(os.path.samefile(pending[0], target))
                self.assertEqual(target.read_bytes(), staged)
                self.assertEqual(result["bytes_written"], len(staged))
                self.assertEqual(self.board.read_bytes(), before)
