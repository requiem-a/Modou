from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from blackboard import (BlackboardError, GENESIS, append_event,
                        canonical_event_hash, query_events, read_events)
from metrics import export_report
from watchdog import observe_blackboard


class HeadPublicationTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 10, tzinfo=timezone.utc)

    def directory(self):
        # Keep injected-failure artifacts for diagnosis; do not delete files.
        return Path(tempfile.mkdtemp(prefix=".head-publication-",
                                    dir=Path(__file__).resolve().parents[1]))

    def event(self, message):
        return {"ts": "2026-12-16T12:00:00Z", "session": "二级-开发-01",
                "task": "T-0001", "type": "test", "msg": message}

    def test_head_replace_failure_blocks_read_retry_observation_and_delivery(self):
        for existing in (False, True):
            with self.subTest(existing=existing):
                root = self.directory()
                board, head = root / "blackboard.jsonl", root / "blackboard.head"
                if existing:
                    append_event(board, self.event("previous"))
                old_head = head.read_bytes() if existing else None
                error = OSError(errno.EIO, "injected head replacement failure")
                with patch("blackboard.os.replace", side_effect=error) as replace:
                    with self.assertRaises(OSError) as caught:
                        append_event(board, self.event("appended before failure"))
                    self.assertIs(caught.exception, error)
                    replace.assert_called_once()
                rows = [json.loads(line) for line in board.read_bytes().splitlines()]
                self.assertEqual(len(rows), 2 if existing else 1)
                self.assertEqual(rows[-1]["hash"], canonical_event_hash(rows[-1]))
                self.assertEqual(rows[-1]["prev_hash"],
                                 rows[0]["hash"] if existing else GENESIS)
                pending = list(root.glob(".blackboard.head.*.pending"))
                self.assertEqual(len(pending), 1)
                self.assertEqual(pending[0].read_bytes(),
                                 (rows[-1]["hash"] + "\n").encode("ascii"))
                self.assertEqual(head.read_bytes() if head.exists() else None, old_head)
                before = {p.name: p.read_bytes() for p in root.iterdir()}
                adapter = Mock(return_value=1)
                output = root / "report.html"
                operations = (
                    lambda: read_events(board, lock_timeout=0),
                    lambda: query_events(board, session="主会话", lock_timeout=0),
                    lambda: append_event(board, self.event("retry"), lock_timeout=0),
                    lambda: observe_blackboard(
                        board, now=self.NOW, timeout_seconds=60,
                        exit_code_of=adapter, lock_timeout=0),
                    lambda: export_report(
                        board, output, format="html", now=self.NOW, lock_timeout=0),
                )
                for operation in operations:
                    with self.assertRaisesRegex(BlackboardError, "head"):
                        operation()
                adapter.assert_not_called()
                self.assertFalse(output.exists())
                self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, before)

    def test_success_replaces_head_only_after_complete_event_and_pending_write(self):
        root = self.directory()
        board, head = root / "blackboard.jsonl", root / "blackboard.head"
        replace = os.replace
        calls = []

        def publish(source, destination):
            rows = [json.loads(line) for line in board.read_bytes().splitlines()]
            expected = (rows[-1]["hash"] + "\n").encode("ascii")
            self.assertEqual(rows[-1]["hash"], canonical_event_hash(rows[-1]))
            self.assertEqual(Path(source).read_bytes(), expected)
            self.assertEqual(Path(destination), head)
            self.assertEqual(head.read_bytes() if head.exists() else None,
                             (rows[-2]["hash"] + "\n").encode("ascii")
                             if len(rows) > 1 else None)
            replace(source, destination)
            calls.append(expected)

        with patch("blackboard.os.replace", side_effect=publish):
            first = append_event(board, self.event("first"))
            second = append_event(board, self.event("second"))
        self.assertEqual(len(calls), 2)
        self.assertEqual(read_events(board), [first, second])
        self.assertEqual(head.read_bytes(), calls[-1])
