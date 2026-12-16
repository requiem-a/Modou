from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from blackboard import BlackboardError, append_event
from watchdog import observe_blackboard


class ObservationTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 10, tzinfo=timezone.utc)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "blackboard.jsonl"

    def append(self, kind, minute=0, msg="1"):
        append_event(self.path, {"ts": f"2026-12-16T12:{minute:02d}:00Z",
                                "session": "二级-开发-01", "task": "T-0001",
                                "type": kind, "msg": msg})

    def observe(self, **changes):
        options = dict(now=self.NOW, timeout_seconds=300, exit_code_of=lambda e: int(e["msg"]))
        options.update(changes)
        return observe_blackboard(self.path, **options)

    def test_snapshot_combines_detectors_and_attention_without_mutation(self):
        self.append("claim")
        for minute in (1, 2, 3):
            self.append("test", minute)
        before = self.path.read_bytes()
        result = self.observe()
        self.assertEqual(result["event_count"], 4)
        self.assertEqual(result["observed_at"], self.NOW.isoformat())
        self.assertEqual([item["reason"] for item in result["decisions"]],
                         ["no_progress", "repeated_failures"])
        self.assertEqual(result["attention"]["unique_decisions"], 2)
        self.assertEqual(result["attention"]["escalation_decisions"], 1)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(self.observe(), result)
        self.assertEqual(self.path.read_bytes(), before)

    def test_healthy_and_existing_empty_log_have_no_decisions(self):
        self.path.write_bytes(b"")
        self.assertEqual(self.observe()["event_count"], 0)
        self.append("progress", 9)
        result = self.observe()
        self.assertEqual(result["decisions"], [])
        self.assertEqual(result["attention"]["unique_decisions"], 0)

    def test_missing_corrupt_or_future_log_is_not_healthy(self):
        with self.assertRaises(FileNotFoundError):
            self.observe()
        self.assertFalse(self.path.exists())
        self.append("claim")
        self.append("test", 1)
        raw = self.path.read_bytes().replace(b'"msg": "1"', b'"msg": "2"', 1)
        self.path.write_bytes(raw)
        adapter = Mock(return_value=1)
        with self.assertRaises(BlackboardError):
            self.observe(exit_code_of=adapter)
        adapter.assert_not_called()
        self.assertEqual(self.path.read_bytes(), raw)
        future = Path(self.path.parent) / "future.jsonl"
        append_event(future, {"ts": "2026-12-16T12:11:00Z", "session": "主会话",
                              "task": None, "type": "note", "msg": "future"})
        with self.assertRaisesRegex(ValueError, "later than now"):
            observe_blackboard(future, now=self.NOW, timeout_seconds=300, exit_code_of=adapter)

    def test_bad_adapter_and_threshold_are_not_silent(self):
        self.append("test")
        for options in ({"exit_code_of": None}, {"failure_limit": True},
                        {"timeout_seconds": 0}, {"exit_code_of": lambda event: False}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.observe(**options)
