from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from blackboard import (BlackboardError, append_event, canonical_event_hash,
                        query_events, read_events)
from metrics import export_report
from watchdog import observe_blackboard


class LogChronologyTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 14, tzinfo=timezone.utc)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "blackboard.jsonl"
        self.first_event = append_event(self.path, self.event("2026-12-16T12:00:00Z"))
        self.first = self.path.read_bytes()

    def event(self, ts):
        return {"ts": ts, "session": "二级-开发-01", "type": "test",
                "task": "T-0001", "msg": "result"}

    def write_second(self, ts):
        second = dict(self.event(ts), prev_hash=self.first_event["hash"])
        second["hash"] = canonical_event_hash(second)
        raw = (json.dumps(second, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        self.path.write_bytes(self.first + raw)
        (self.path.parent / "blackboard.head").write_text(second["hash"] + "\n")
        return self.first + raw

    def test_valid_hash_chain_with_reverse_time_blocks_all_consumers(self):
        adapter = Mock(return_value=0)
        output = self.path.parent / "report.html"
        # The second spelling sorts later as text but represents 11:00 UTC.
        for ts in ("2026-12-16T11:59:59Z", "2026-12-16T13:00:00+02:00"):
            before = self.write_second(ts)
            operations = (
                lambda: read_events(self.path),
                lambda: query_events(self.path, session="主会话"),
                lambda: append_event(self.path, self.event("2026-12-16T14:00:00Z")),
                lambda: observe_blackboard(self.path, now=self.NOW, timeout_seconds=60,
                                           exit_code_of=adapter),
                lambda: export_report(self.path, output, format="html", now=self.NOW),
            )
            for operation in operations:
                with self.subTest(ts=ts, operation=operation), self.assertRaisesRegex(
                        BlackboardError, "line 2: timestamp moved backwards"):
                    operation()
                self.assertEqual(self.path.read_bytes(), before)
                self.assertFalse(output.exists())
        adapter.assert_not_called()

    def test_equal_or_later_instants_accept_different_offset_spellings(self):
        for ts in ("2026-12-16T07:00:00-05:00", "2026-12-16T07:00:01-05:00"):
            with self.subTest(ts=ts):
                before = self.write_second(ts)
                self.assertEqual(len(read_events(self.path)), 2)
                self.assertEqual(len(query_events(self.path, task="T-0001")), 2)
                self.assertEqual(self.path.read_bytes(), before)
                append_event(self.path, self.event("2026-12-16T13:00:00Z"))
                self.assertEqual(len(read_events(self.path)), 3)

    def test_rejected_history_read_releases_lock_for_valid_retry(self):
        self.write_second("2026-12-16T11:59:59Z")
        with self.assertRaisesRegex(BlackboardError, "timestamp moved backwards"):
            append_event(self.path, self.event("2026-12-16T13:00:00Z"))
        # Repair a test fixture only, then verify the rejected call released its lock.
        self.write_second("2026-12-16T12:01:00Z")
        append_event(self.path, self.event("2026-12-16T13:00:00Z"))
        self.assertEqual(len(read_events(self.path)), 3)

    def test_retained_head_rejects_truncation_and_rehashed_terminal_event(self):
        terminal = append_event(self.path, self.event("2026-12-16T12:01:00Z"))
        original = self.path.read_bytes()
        head = self.path.parent / "blackboard.head"
        head_before = head.read_bytes()
        changed = dict(terminal, msg="rewritten result")
        changed["hash"] = canonical_event_hash(changed)
        forged = self.first + (json.dumps(changed, ensure_ascii=False) + "\n").encode()
        variants = (("tail removed", self.first), ("all lines removed", b""),
                    ("terminal rehashed", forged))
        adapter = Mock(return_value=0)
        target = self.path.parent / "untrusted-report.html"
        for label, raw in variants:
            with self.subTest(case=label):
                self.path.write_bytes(raw)
                for operation in (
                        lambda: read_events(self.path, lock_timeout=0),
                        lambda: query_events(self.path, task="T-9999", lock_timeout=0),
                        lambda: append_event(
                            self.path, self.event("2026-12-16T13:00:00Z"), lock_timeout=0),
                        lambda: observe_blackboard(
                            self.path, now=self.NOW, timeout_seconds=60,
                            exit_code_of=adapter, lock_timeout=0),
                        lambda: export_report(
                            self.path, target, format="html", now=self.NOW, lock_timeout=0)):
                    with self.assertRaisesRegex(BlackboardError, "head"):
                        operation()
                    self.assertEqual(self.path.read_bytes(), raw)
                    self.assertEqual(head.read_bytes(), head_before)
                    self.assertFalse(target.exists())
        adapter.assert_not_called()
        # Restore only this deliberately corrupted fixture; no automatic recovery.
        self.path.write_bytes(original)
        self.assertEqual(read_events(self.path), [self.first_event, terminal])
        report = export_report(self.path, target, format="html", now=self.NOW)
        self.assertEqual(report["bytes_written"], len(target.read_bytes()))
