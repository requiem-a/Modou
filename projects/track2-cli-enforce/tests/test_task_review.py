import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
OWNER = "二级-开发-01"
PREDICATE = {"cmd": "python3 -m unittest", "expect_contains": "OK"}


class TaskReviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "T-0001", "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--parent", "T-0000",
                          "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.path = self.root / ".agent/tasks/T-0001.json"

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, check=False, timeout=10)

    def transition(self, command, session=OWNER, task_id="T-0001"):
        return self.cli("task", command, task_id, "--session", session)

    def doing(self):
        for command in ("claim", "start"):
            result = self.transition(command)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_create_claim_start_review_preserves_other_fields(self):
        self.doing()
        before = json.loads(self.path.read_text())
        result = self.transition("review")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Submitted for review .agent/tasks/T-0001.json")
        self.assertEqual(json.loads(self.path.read_text()), {**before, "status": "review"})
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual([event["type"] for event in events], ["claim", "progress", "review"])
        self.assertEqual(json.loads(events[-1]["msg"])["action"], "reviewed")

    def test_review_card_failure_replays_event_without_duplicate(self):
        self.doing()
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                agentspec.review_task(self.root, "T-0001", OWNER)
        self.assertEqual(self.path.read_bytes(), before)
        history = (self.root / ".agent/blackboard.jsonl").read_bytes()
        agentspec.review_task(self.root, "T-0001", OWNER)
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), history)
        self.assertEqual(json.loads(self.path.read_text())["status"], "review")

    def test_review_head_failure_recovers_only_on_same_request(self):
        self.doing()
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.review_task(self.root, "T-0001", OWNER)
        self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "head does not match"):
            agentspec.check_blackboard(self.root)
        history = (self.root / ".agent/blackboard.jsonl").read_bytes()
        changed = json.loads(before)
        changed["title"] = "changed request"
        self.path.write_text(json.dumps(changed))
        head = self.root / ".agent/blackboard.head"
        head_before = head.read_bytes()
        with self.assertRaisesRegex(ValueError, "head does not match"):
            agentspec.review_task(self.root, "T-0001", OWNER)
        self.assertEqual(head.read_bytes(), head_before)
        self.path.write_bytes(before)
        agentspec.review_task(self.root, "T-0001", OWNER)
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), history)
        self.assertEqual(agentspec.check_blackboard(self.root), 3)

    def test_review_after_rejection_appends_new_event(self):
        self.doing()
        agentspec.review_task(self.root, "T-0001", OWNER)
        agentspec.reject_task(self.root, "T-0001", OWNER, "补充验证")
        agentspec.review_task(self.root, "T-0001", OWNER)
        events, _ = agentspec.load_blackboard_locked(self.root)
        reviews = [event for event in events
                   if event["type"] == "review" and json.loads(event["msg"])["action"] == "reviewed"]
        self.assertEqual(len(reviews), 2)
        self.assertNotEqual(reviews[0]["msg"], reviews[1]["msg"])

    def test_reject_records_reason_and_replays_card_failure(self):
        self.doing()
        agentspec.review_task(self.root, "T-0001", OWNER)
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                agentspec.reject_task(self.root, "T-0001", OWNER, "补充验证")
        history = (self.root / ".agent/blackboard.jsonl").read_bytes()
        with self.assertRaisesRegex(ValueError, "conflicts"):
            agentspec.reject_task(self.root, "T-0001", OWNER, "改做回归")
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), history)
        agentspec.reject_task(self.root, "T-0001", OWNER, "补充验证")
        self.assertEqual(json.loads(self.path.read_text())["status"], "doing")
        events, _ = agentspec.load_blackboard_locked(self.root)
        message = json.loads(events[-1]["msg"])
        self.assertEqual((events[-1]["type"], message["action"], message["reason"]),
                         ("review", "rejected", "补充验证"))

    def test_reject_head_failure_recovers_only_matching_reason(self):
        self.doing()
        agentspec.review_task(self.root, "T-0001", OWNER)
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.reject_task(self.root, "T-0001", OWNER, "需要补测")
        with self.assertRaisesRegex(ValueError, "head does not match"):
            agentspec.reject_task(self.root, "T-0001", OWNER, "其他原因")
        agentspec.reject_task(self.root, "T-0001", OWNER, "需要补测")
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        self.assertEqual(json.loads(self.path.read_text())["status"], "doing")

    def test_all_other_states_are_rejected_without_writing(self):
        card = json.loads(self.path.read_text())
        for state in ("pending", "claimed", "review", "blocked", "done"):
            with self.subTest(state=state):
                candidate = {**card, "status": state}
                if state == "done":
                    candidate["acceptance"] = [PREDICATE]
                    candidate["evidence"] = [{"cmd": PREDICATE["cmd"], "exit": 0,
                                              "output_tail": "OK"}]
                self.path.write_text(json.dumps(candidate))
                before = self.path.read_bytes()
                result = self.transition("review")
                self.assertEqual(result.returncode, 1)
                self.assertIn("only doing", result.stderr)
                self.assertEqual(self.path.read_bytes(), before)

    def test_wrong_owner_and_invalid_session_cannot_submit(self):
        self.doing()
        before = self.path.read_bytes()
        for session, message in (("二级-测试-01", "owner"), ("invalid", "session")):
            with self.subTest(session=session):
                result = self.transition("review", session=session)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.path.read_bytes(), before)

    def test_missing_and_invalid_ids_are_rejected(self):
        before = self.path.read_bytes()
        for task_id, message in (("T-9999", "not found"), ("../escape", "task id")):
            result = self.transition("review", task_id=task_id)
            self.assertEqual(result.returncode, 1)
            self.assertIn(message, result.stderr)
            self.assertEqual(self.path.read_bytes(), before)

    def test_concurrent_review_has_one_winner(self):
        self.doing()
        command = [sys.executable, "-B", str(CLI), "task", "review", "T-0001",
                   "--session", OWNER]
        processes = [subprocess.Popen(command, cwd=self.root, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                     for _ in range(2)]
        outputs = [process.communicate(timeout=10) for process in processes]
        self.assertEqual(sorted(p.returncode for p in processes), [0, 1], outputs)
        self.assertEqual(json.loads(self.path.read_text())["status"], "review")
