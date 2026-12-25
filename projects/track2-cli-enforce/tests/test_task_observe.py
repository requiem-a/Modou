import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agentspec import init_project


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class TaskObserveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)

    def card(self, task_id, level, status, mode="observe"):
        card = {"id": task_id, "title": "任务", "level": level, "domain": "开发",
                "owner": "主会话" if level == 0 else "二级-开发-01",
                "parent": None if level == 0 else "T-0000", "deps": [],
                "status": status, "created_at": "2026-12-16T10:00:00Z",
                "auth": {"mode": mode, "rule_id": "rule-1", "approved_by": "青木"},
                "acceptance": [{"cmd": "test"}]}
        (self.root / ".agent/tasks" / (task_id + ".json")).write_text(json.dumps(card))
        return card

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def action(self, card, action, *options):
        return subprocess.run([sys.executable, "-B", str(CLI), "task", action,
                               card["id"], "--session", card["owner"], *options],
                              cwd=self.root, text=True, capture_output=True, timeout=10)

    def test_observe_blocks_claim_and_work_transitions_without_writes(self):
        cases = (("pending", "claim", ()), ("claimed", "start", ()),
                 ("blocked", "resume", ("--note", "继续")),
                 ("review", "reject", ("--reason", "重试")),
                 ("doing", "review", ()),
                 ("review", "done", ("--evidence", json.dumps(
                     {"cmd": "test", "exit": 0, "output_tail": "OK"}))))
        for task_id, level in (("T-0001", 2), ("G-0001", 0)):
            for state, action, options in cases:
                with self.subTest(task_id=task_id, action=action):
                    card = self.card(task_id, level, state)
                    before = self.snapshot()
                    result = self.action(card, action, *options)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn("observe task", result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(self.snapshot(), before)

    def test_observe_does_not_prevent_pausing_existing_work(self):
        for action in ("block", "pause"):
            card = self.card("T-0001", 2, "doing")
            result = self.action(card, action, "--reason", "暂停观察任务")
            self.assertEqual(result.returncode, 0, result.stderr)
            stored = json.loads((self.root / ".agent/tasks/T-0001.json").read_text())
            self.assertEqual(stored, {**card, "status": "blocked", "block_reason": "暂停观察任务"})

    def test_off_and_auto_still_allow_owned_claim_and_start(self):
        (self.root / ".agent/authorization.json").write_text(json.dumps({
            "mode": "auto", "rules": [{"trigger_kind": "issue", "rule_id": "rule-1"}]}))
        for mode in ("off", "auto"):
            card = self.card("T-0001", 2, "pending", mode)
            for action in ("claim", "start"):
                result = self.action(card, action)
                self.assertEqual(result.returncode, 0, result.stderr)
            stored = json.loads((self.root / ".agent/tasks/T-0001.json").read_text())
            self.assertEqual(stored, {**card, "status": "doing"})

    def test_auto_requires_current_policy_and_explicit_matching_rule_id(self):
        for config in ({"mode": "auto", "rules": []},
                       {"mode": "observe", "rules": [{"trigger_kind": "issue", "rule_id": "rule-1"}]},
                       {"mode": "off", "rules": [{"trigger_kind": "issue", "rule_id": "rule-1"}]},
                       {"mode": "auto", "rules": [{"trigger_kind": "rule-1"}]},
                       {"mode": "auto", "rules": [{"trigger_kind": "issue", "rule_id": "other"}]}):
            (self.root / ".agent/authorization.json").write_text(json.dumps(config))
            for state, action, options in (("pending", "claim", ()), ("claimed", "start", ()),
                                           ("blocked", "resume", ("--note", "继续"))):
                with self.subTest(config=config, action=action):
                    card = self.card("T-0001", 2, state, "auto")
                    before = self.snapshot()
                    result = self.action(card, action, *options)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn("authorization rule_id", result.stderr)
                    self.assertEqual(self.snapshot(), before)

    def test_revocation_blocks_resume_review_done_and_restoration_preserves_work(self):
        policy = self.root / ".agent/authorization.json"
        allowed = json.dumps({"mode": "auto", "rules": [
            {"trigger_kind": "issue", "rule_id": "rule-1"}]})
        revoked = '{"mode":"auto","rules":[]}'
        policy.write_text(allowed)
        card = self.card("T-0001", 2, "pending", "auto")
        evidence = ("--evidence", json.dumps({"cmd": "test", "exit": 0, "output_tail": "OK"}))

        def succeeds(action, *options):
            result = self.action(card, action, *options)
            self.assertEqual(result.returncode, 0, result.stderr)

        def denied(action, *options):
            before = self.snapshot()
            result = self.action(card, action, *options)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("authorization rule_id", result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertEqual(self.snapshot(), before)

        succeeds("claim")
        succeeds("start")
        policy.write_text(revoked)
        denied("review")
        succeeds("pause", "--reason", "规则已撤销")
        denied("resume", "--note", "继续")
        policy.write_text(allowed)
        succeeds("resume", "--note", "规则恢复，继续原工作")
        succeeds("review")
        policy.write_text(revoked)
        denied("done", *evidence)
        policy.write_text(allowed)
        succeeds("done", *evidence)
        stored = json.loads((self.root / ".agent/tasks/T-0001.json").read_text())
        self.assertEqual(stored["status"], "done")
        self.assertEqual(stored["auth"], card["auth"])
        self.assertEqual(stored["block_reason"], "规则已撤销")
        self.assertEqual(stored["resume_note"], "规则恢复，继续原工作")

    def test_missing_or_corrupt_policy_denies_auto_claim_without_writes(self):
        card = self.card("T-0001", 2, "pending", "auto")
        policy = self.root / ".agent/authorization.json"
        policy.rename(self.root / ".agent/authorization-backup.json")
        cases = (None, "{broken", '{"mode":"auto","rules":null}',
                 '{"mode":"auto","rules":[],"mode":"off"}')
        for raw in cases:
            with self.subTest(raw=raw):
                if raw is not None:
                    policy.write_text(raw)
                before = self.snapshot()
                result = self.action(card, "claim")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.snapshot(), before)
