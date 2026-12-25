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


class TaskBlockResumeTests(unittest.TestCase):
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

    def doing(self):
        for command in ("claim", "start"):
            result = self.cli("task", command, "T-0001", "--session", OWNER)
            self.assertEqual(result.returncode, 0, result.stderr)

    def call(self, command, *args):
        return self.cli("task", command, "T-0001", "--session", OWNER, *args)

    def test_block_requires_reason_and_preserves_it(self):
        self.doing()
        result = self.call("block", "--reason", "等待外部 API 修复")
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(card["status"], "blocked")
        self.assertEqual(card["block_reason"], "等待外部 API 修复")
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual(events[-1]["type"], "blocked")
        self.assertEqual(json.loads(events[-1]["msg"])["reason"], "等待外部 API 修复")

    def test_block_card_write_failure_replays_reason_event_once(self):
        self.doing()
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write", side_effect=OSError("card write failed")):
            with self.assertRaisesRegex(OSError, "card write failed"):
                agentspec.block_task(self.root, "T-0001", OWNER, "等待依赖")
        self.assertEqual(self.path.read_bytes(), before)
        history = (self.root / ".agent/blackboard.jsonl").read_bytes()
        with self.assertRaisesRegex(ValueError, "conflicts"):
            agentspec.block_task(self.root, "T-0001", OWNER, "其他原因")
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), history)
        agentspec.block_task(self.root, "T-0001", OWNER, "等待依赖")
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual([event["type"] for event in events],
                         ["claim", "progress", "blocked"])
        self.assertEqual(json.loads(events[-1]["msg"])["reason"], "等待依赖")
        self.assertEqual(json.loads(self.path.read_text())["block_reason"], "等待依赖")

    def test_block_head_failure_recovers_only_matching_reason(self):
        self.doing()
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.block_task(self.root, "T-0001", OWNER, "依赖故障")
        self.assertEqual(self.path.read_bytes(), before)
        head = self.root / ".agent/blackboard.head"
        head_before = head.read_bytes()
        with self.assertRaisesRegex(ValueError, "head does not match"):
            agentspec.block_task(self.root, "T-0001", OWNER, "不同原因")
        self.assertEqual(head.read_bytes(), head_before)
        agentspec.block_task(self.root, "T-0001", OWNER, "依赖故障")
        self.assertEqual(agentspec.check_blackboard(self.root), 3)
        self.assertEqual(json.loads(self.path.read_text())["status"], "blocked")

    def test_block_after_resume_appends_new_reason_event(self):
        self.doing()
        agentspec.block_task(self.root, "T-0001", OWNER, "等待")
        agentspec.resume_task(self.root, "T-0001", OWNER, "已恢复")
        agentspec.block_task(self.root, "T-0001", OWNER, "再次等待")
        events, _ = agentspec.load_blackboard_locked(self.root)
        reasons = [json.loads(event["msg"])["reason"]
                   for event in events if event["type"] == "blocked"]
        self.assertEqual(reasons, ["等待", "再次等待"])

    def test_task_check_accepts_block_resume_history_with_preserved_reason(self):
        self.doing()
        self.assertEqual(self.call("block", "--reason", "等待").returncode, 0)
        self.assertEqual(self.call("resume", "--note", "已恢复").returncode, 0)
        parent = {"id": "T-0000", "title": "parent", "level": 1,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0000",
                  "deps": [], "status": "pending", "acceptance": [PREDICATE],
                  "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        goal = {"id": "G-0000", "title": "goal", "level": 0,
                "domain": "开发", "owner": "主会话", "parent": None,
                "deps": [], "status": "pending", "acceptance": [PREDICATE],
                "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        (self.root / ".agent/tasks/T-0000.json").write_text(json.dumps(parent))
        (self.root / ".agent/tasks/G-0000.json").write_text(json.dumps(goal))
        result = self.cli("task", "check")
        self.assertEqual(result.returncode, 0, result.stderr)
        for reason, note in (("再次等待", "再次恢复"), ("再次等待", "再次恢复")):
            self.assertEqual(self.call("block", "--reason", reason).returncode, 0)
            result = self.cli("task", "check")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.call("resume", "--note", note).returncode, 0)
            before = {p.relative_to(self.root): p.read_bytes()
                      for p in self.root.rglob("*") if p.is_file()}
            result = self.cli("task", "check")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({p.relative_to(self.root): p.read_bytes()
                              for p in self.root.rglob("*") if p.is_file()}, before)
        events, _ = agentspec.load_blackboard_locked(self.root)
        message = json.loads(events[2]["msg"])
        message["reason"] = "篡改历史理由"
        events[2]["msg"] = json.dumps(message)
        previous = agentspec.GENESIS_HASH
        for event in events:
            event["prev_hash"] = previous
            event["hash"] = agentspec.blackboard_event_hash(event)
            previous = event["hash"]
        (self.root / ".agent/blackboard.jsonl").write_text(
            "".join(json.dumps(event) + "\n" for event in events))
        (self.root / ".agent/blackboard.head").write_text(previous + "\n")
        self.assertEqual(agentspec.check_blackboard(self.root), len(events))
        result = self.cli("task", "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("source hash does not match", result.stderr)

    def test_repeated_review_rejections_restore_previous_reason_for_digest(self):
        self.doing()
        for reason in ("补充验证", "再次补测", "再次补测"):
            agentspec.review_task(self.root, "T-0001", OWNER)
            agentspec.reject_task(self.root, "T-0001", OWNER, reason)
            events, _ = agentspec.load_blackboard_locked(self.root)
            card = agentspec.read_task_card(self.path)
            self.assertEqual(card["reason"], reason)
            agentspec.validate_task_event_consistency({"T-0001": card}, events)

    def test_empty_or_missing_reason_is_rejected_without_mutation(self):
        self.doing()
        before = self.path.read_bytes()
        board = self.root / ".agent/blackboard.jsonl"
        history = board.read_bytes()
        for args in (("--reason", ""), ("--reason", "  \n")):
            result = self.call("block", *args)
            self.assertEqual(result.returncode, 1)
            self.assertIn("reason", result.stderr)
            self.assertEqual(self.path.read_bytes(), before)
        missing = self.cli("task", "block", "T-0001", "--session", OWNER, "--note", "recovered")
        self.assertEqual(missing.returncode, 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(board.read_bytes(), history)

    def test_wrong_owner_and_wrong_status_are_rejected(self):
        self.doing()
        before = self.path.read_bytes()
        wrong_owner = self.cli("task", "block", "T-0001", "--session", "二级-测试-01",
                               "--reason", "reason")
        self.assertEqual(wrong_owner.returncode, 1)
        self.assertIn("owner", wrong_owner.stderr)
        self.assertEqual(self.path.read_bytes(), before)
        wrong_status = self.call("block", "--reason", "reason")
        self.assertEqual(wrong_status.returncode, 0)
        blocked_snapshot = self.path.read_bytes()
        again = self.call("block", "--reason", "again")
        self.assertEqual(again.returncode, 1)
        self.assertIn("doing", again.stderr)
        self.assertEqual(self.path.read_bytes(), blocked_snapshot)

    def test_blocked_owner_can_resume_and_reason_remains(self):
        self.doing()
        self.assertEqual(self.call("block", "--reason", "dependency paused").returncode, 0)
        result = self.call("resume", "--note", "dependency recovered")
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(card["status"], "doing")
        self.assertEqual(card["block_reason"], "dependency paused")

    def test_resume_rejects_nonblocked_wrong_owner_and_missing_task(self):
        self.doing()
        before = self.path.read_bytes()
        result = self.call("resume", "--note", "dependency recovered")
        self.assertEqual(result.returncode, 1)
        self.assertIn("blocked", result.stderr)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.call("block", "--reason", "pause").returncode, 0)
        blocked = self.path.read_bytes()
        wrong = self.cli("task", "resume", "T-0001", "--session", "二级-测试-01", "--note", "recovered")
        self.assertEqual(wrong.returncode, 1)
        self.assertIn("owner", wrong.stderr)
        self.assertEqual(self.path.read_bytes(), blocked)
        missing = self.cli("task", "resume", "T-9999", "--session", OWNER, "--note", "recovered")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("not found", missing.stderr)

    def test_concurrent_resume_has_one_winner(self):
        self.doing()
        self.assertEqual(self.call("block", "--reason", "pause").returncode, 0)
        command = [sys.executable, "-B", str(CLI), "task", "resume", "T-0001",
                   "--session", OWNER, "--note", "recovered"]
        procs = [subprocess.Popen(command, cwd=self.root, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for _ in range(2)]
        outputs = [p.communicate(timeout=10) for p in procs]
        self.assertEqual(sorted(p.returncode for p in procs), [0, 1], outputs)
        card = json.loads(self.path.read_text())
        self.assertEqual(card["status"], "doing")
        self.assertEqual(card["block_reason"], "pause")


if __name__ == "__main__":
    unittest.main()
