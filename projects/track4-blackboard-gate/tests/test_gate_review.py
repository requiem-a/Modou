from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

from blackboard import append_event, read_events
from gate import check_verification


class ReviewGateTests(unittest.TestCase):
    def event(self, *, kind="review", approved=True, task="T-0001", minute=0):
        return {"ts": f"2026-12-16T12:{minute:02d}:00Z", "session": "一级-审查",
                "type": kind, "task": task, "msg": json.dumps({"approved": approved})}

    def evidence(self):
        return [{"acceptance_index": 0, "command": "python3 -m unittest", "exit_code": 0}]

    def check(self, events, **kwargs):
        return check_verification("T-0001", ["criterion"], self.evidence(), events,
                                  review_approved=lambda event: json.loads(event["msg"])["approved"],
                                  **kwargs)

    def test_blackboard_roundtrip_passes_without_mutation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            path = Path(directory) / "blackboard.jsonl"
            for event in (self.event(kind="test"), self.event()):
                append_event(path, event)
            events, before = read_events(path), path.read_bytes()
            original = deepcopy(events)
            result = self.check(iter(events))
            self.assertEqual(result, {"passed": True, "reasons": []})
            self.assertEqual(json.loads(json.dumps(result)), result)
            self.assertEqual(events, original)
            self.assertEqual(path.read_bytes(), before)

    def test_missing_or_unrelated_review_and_missing_evidence(self):
        for events in ([], [self.event(task="T-0002")], [self.event(kind="note")]):
            with self.subTest(events=events):
                self.assertEqual(self.check(events)["reasons"][0]["code"], "missing_review")
        result = check_verification("T-0001", ["criterion"], [], [])
        self.assertEqual({item["code"] for item in result["reasons"]},
                         {"missing_evidence", "missing_review"})

    def test_latest_review_and_execution_order_control_result(self):
        result = self.check([self.event(), self.event(approved=False)])
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "review_rejected")
        self.assertTrue(self.check([self.event(approved=False), self.event()])["passed"])
        self.assertTrue(self.check([self.event(), self.event(kind="note")])["passed"])
        for kind in ("claim", "progress", "test"):
            with self.subTest(kind=kind):
                events = [self.event(), self.event(kind=kind)]
                self.assertEqual(self.check(events)["reasons"][0]["code"], "missing_review")
                self.assertTrue(self.check(events + [self.event()])["passed"])
        self.assertTrue(self.check([self.event(), self.event(kind="progress", task="T-0002")])["passed"])

    def test_bad_identifiers_and_event_streams_are_structured_rejections(self):
        for task in (None, True, "T-1"):
            with self.subTest(task=task):
                result = check_verification(task, ["criterion"], self.evidence(), [])
                self.assertEqual(result["reasons"][0]["code"], "invalid_task")
        for events in (None, [{}], [self.event(kind="unknown")],
                       [self.event(minute=1), self.event()]):
            with self.subTest(events=events):
                self.assertEqual(self.check(events)["reasons"][0]["code"], "invalid_events")

    def test_approval_adapter_must_explicitly_return_a_boolean(self):
        adapters = [None, "approved", lambda event: 1, lambda event: "false",
                    lambda event: None, lambda event: event["missing"]]
        for adapter in adapters:
            with self.subTest(adapter=adapter):
                result = check_verification("T-0001", ["criterion"], self.evidence(),
                                            [self.event()], review_approved=adapter)
                self.assertFalse(result["passed"])
                self.assertIn(result["reasons"][0]["code"],
                              {"invalid_review_adapter", "invalid_review_result"})

    def test_optional_rerun_executes_argv_without_shell_and_reports_exit(self):
        events = [self.event()]
        row = dict(self.evidence()[0], command=f'{sys.executable} -c "pass"')
        result = check_verification("T-0001", ["criterion"], [row], events,
                                    review_approved=lambda event: True, rerun=True,
                                    cwd=Path(__file__).resolve().parents[1])
        self.assertTrue(result["passed"])
        self.assertEqual(result["reruns"][0]["argv"], [sys.executable, "-c", "pass"])
        self.assertEqual(result["reruns"][0]["exit_code"], 0)

        row["command"] = f'{sys.executable} -c "raise SystemExit(7)"'
        result = check_verification("T-0001", ["criterion"], [row], events,
                                    review_approved=lambda event: True, rerun=True,
                                    cwd=Path(__file__).resolve().parents[1])
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "rerun_failed")
        self.assertEqual(result["reruns"][0]["exit_code"], 7)

    def test_rerun_timeout_and_invalid_setup_are_structured(self):
        events = [self.event()]
        row = dict(self.evidence()[0], command=f'{sys.executable} -c "import time; time.sleep(1)"')
        result = check_verification("T-0001", ["criterion"], [row], events,
                                    review_approved=lambda event: True, rerun=True,
                                    cwd=Path(__file__).resolve().parents[1], timeout_seconds=0.01)
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "rerun_timeout")
        self.assertIsNone(result["reruns"][0]["exit_code"])

        for kwargs, code in (({"cwd": None}, "invalid_cwd"),
                             ({"cwd": "/definitely/missing"}, "invalid_cwd"),
                             ({"cwd": Path(__file__).parent, "timeout_seconds": True},
                              "invalid_timeout")):
            with self.subTest(kwargs=kwargs):
                result = check_verification("T-0001", ["criterion"], self.evidence(), events,
                                            review_approved=lambda event: True,
                                            rerun=True, **kwargs)
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], code)

    def test_rerun_is_opt_in_and_skipped_when_static_gate_fails(self):
        events = [self.event()]
        self.assertTrue(self.check(events)["passed"])
        result = check_verification("T-0001", ["criterion"], self.evidence(), [],
                                    rerun=True, cwd=Path(__file__).parent)
        self.assertEqual(result["reasons"][0]["code"], "missing_review")
        self.assertNotIn("reruns", result)
