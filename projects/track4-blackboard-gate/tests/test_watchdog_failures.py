import json
from pathlib import Path
import tempfile
import unittest

from blackboard import append_event, read_events
from watchdog import find_repeated_failures


class RepeatedFailuresTests(unittest.TestCase):
    def event(self, code=1, *, kind="test", session="二级-开发-01", task="T-0001"):
        return {"ts": "2026-12-16T12:00:00Z", "session": session,
                "task": task, "type": kind, "msg": json.dumps({"result": code})}

    def check(self, events, **kwargs):
        return find_repeated_failures(
            events, exit_code_of=lambda event: json.loads(event["msg"])["result"],
            **kwargs)

    def test_threshold_and_progress_does_not_clear_streak(self):
        events = [self.event(), self.event(-9)]
        self.assertEqual(self.check(events), [])
        events.extend(self.event(kind=kind) for kind in ("progress", "claim", "blocked"))
        events.append(self.event())
        self.assertEqual(self.check(events), [{
            "session": "二级-开发-01", "task": "T-0001",
            "reason": "repeated_failures", "action": "escalate",
            "failure_count": 3, "last_failure_at": "2026-12-16T12:00:00+00:00"}])
        events.append(self.event())
        self.assertEqual(self.check(events)[0]["failure_count"], 4)

    def test_success_done_and_handoff_reset_only_their_pair(self):
        for reset in (self.event(0), self.event(kind="done"), self.event(kind="handoff")):
            with self.subTest(reset=reset["type"]):
                events = [self.event(), self.event(),
                          self.event(session="二级-测试-01"),
                          self.event(session="二级-测试-01"),
                          self.event(task="T-0002"), self.event(task="T-0002"), reset]
                self.assertEqual([(item["session"], item["task"]) for item in
                                  self.check(events, failure_limit=2)],
                                 [("二级-测试-01", "T-0001"),
                                  ("二级-开发-01", "T-0002")])
                events.append(self.event())
                self.assertEqual(len(self.check(events, failure_limit=2)), 2)

    def test_invalid_configuration_results_and_order(self):
        self.assertEqual(self.check([]), [])
        for limit in (0, -1, True, 2.5, "3"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.check([], failure_limit=limit)
        with self.assertRaises(ValueError):
            find_repeated_failures([], exit_code_of=None)
        for code in (None, True, False, 1.0, "1"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.check([self.event(code)])
        later = dict(self.event(), ts="2026-12-16T12:01:00Z")
        with self.assertRaisesRegex(ValueError, "chronological"):
            self.check([later, self.event()])

    def test_blackboard_roundtrip_and_decision_is_json_serializable(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            path = Path(directory) / "blackboard.jsonl"
            for _ in range(3):
                append_event(path, self.event())
            before = path.read_bytes()
            decision = self.check(read_events(path))
            self.assertEqual(json.loads(json.dumps(decision)), decision)
            self.assertEqual(decision[0]["failure_count"], 3)
            self.assertEqual(path.read_bytes(), before)
