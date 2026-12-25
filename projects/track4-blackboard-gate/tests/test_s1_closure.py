import json
from pathlib import Path
import tempfile
import unittest

from blackboard import (BlackboardError, GENESIS, append_event, canonical_event_hash,
                        query_events, read_events, validate_event)


class S1ClosureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.board = Path(temporary.name) / "blackboard.jsonl"

    def event(self, identifier="D-0001", target=None, *, task="T-0001", **changes):
        payload = dict(decision_id=identifier, question="是否继续", ruling="继续",
                       supersedes=target, **changes)
        return {"ts": "2026-12-20T12:00:00Z", "session": "主会话", "task": task,
                "type": "decision", "msg": json.dumps(payload, ensure_ascii=False)}

    def test_decision_supersedes_preserves_history_and_last_ruling_order(self):
        first = append_event(self.board, self.event())
        prefix = self.board.read_bytes()
        second = append_event(self.board, self.event("D-0002", "D-0001", evidence_ref="SPEC.md"))
        latest = append_event(self.board, self.event("D-0003", "D-0001"))
        chained = append_event(self.board, self.event("D-0004", "D-0003"))
        self.assertEqual(read_events(self.board), [first, second, latest, chained])
        self.assertTrue(self.board.read_bytes().startswith(prefix))
        replacements = [event for event in query_events(self.board, task="T-0001")
                        if json.loads(event["msg"])["supersedes"] == "D-0001"]
        self.assertEqual(replacements[-1], latest)

    def test_decision_payload_rejects_missing_or_wrong_fields(self):
        good = json.loads(self.event()["msg"])
        invalid = [None, [], {}, dict(good, decision_id="D-1"),
                   dict(good, question=False), dict(good, ruling=1),
                   dict(good, supersedes=True), dict(good, evidence_ref=None),
                   dict(good, extra="not in ruling")]
        invalid += [{key: value for key, value in good.items() if key != field}
                    for field in good]
        for payload in invalid:
            with self.subTest(payload=payload):
                event = dict(self.event(), msg=json.dumps(payload))
                with self.assertRaises(BlackboardError):
                    validate_event(event)
                with self.assertRaises(BlackboardError):
                    append_event(self.board, event)
                self.assertFalse(self.board.exists())

    def test_decision_reference_rejects_missing_cross_task_self_and_cycle(self):
        append_event(self.board, self.event())
        append_event(self.board, self.event("D-0002", "D-0001"))
        head = self.board.with_name("blackboard.head")
        before = self.board.read_bytes(), head.read_bytes()
        for event, message in (
                (self.event("D-0003", "D-9999"), "existing decision"),
                (self.event("D-0003", "D-0001", task="T-0002"), "same task"),
                (self.event("D-0003", "D-0003"), "itself"),
                (self.event("D-0001", "D-0002"), "cycle")):
            with self.subTest(message=message):
                with self.assertRaisesRegex(BlackboardError, message):
                    append_event(self.board, event)
                self.assertEqual((self.board.read_bytes(), head.read_bytes()), before)

    def test_read_rechecks_decision_references(self):
        event = dict(self.event("D-0002", "D-0001"), prev_hash=GENESIS)
        event["hash"] = canonical_event_hash(event)
        self.board.write_text(json.dumps(event) + "\n", encoding="utf-8")
        self.board.with_name("blackboard.head").write_text(event["hash"] + "\n", encoding="ascii")
        with self.assertRaisesRegex(BlackboardError, "same task"):
            read_events(self.board)
