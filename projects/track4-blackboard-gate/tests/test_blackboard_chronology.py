from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from blackboard import BlackboardError, append_event, query_events, read_events
from metrics import export_report
from watchdog import observe_blackboard


class LogChronologyTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 14, tzinfo=timezone.utc)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "blackboard.jsonl"
        append_event(self.path, self.event("2026-12-16T12:00:00Z"))
        self.first = self.path.read_bytes()

    def event(self, ts):
        return {"ts": ts, "session": "二级-开发-01", "type": "test",
                "task": "T-0001", "msg": "result"}

    def write_second(self, ts):
        second = dict(self.event(ts), prev_hash=hashlib.sha256(self.first).hexdigest())
        raw = (json.dumps(second, ensure_ascii=False) + "\n").encode("utf-8")
        self.path.write_bytes(self.first + raw)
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
