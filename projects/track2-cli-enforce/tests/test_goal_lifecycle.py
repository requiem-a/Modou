import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
EVIDENCE = {"cmd": "test", "exit": 0, "output_tail": "OK"}


class GoalLifecycleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "G-0001", "目标", "--level", "0",
                          "--domain", "开发", "--owner", "主会话",
                          "--auth", json.dumps(AUTH), "--acceptance-predicate",
                          json.dumps({"cmd": "test", "expect_contains": "OK"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.path = self.root / ".agent/tasks/G-0001.json"

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def action(self, command, *options, owner="主会话", task_id="G-0001"):
        return self.cli("task", command, task_id, "--session", owner, *options)

    def move(self, command, state, *options):
        before = json.loads(self.path.read_text())
        result = self.action(command, *options)
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads(self.path.read_text())
        self.assertEqual(card["status"], state)
        for field in ("id", "level", "owner", "parent", "acceptance", "created_at"):
            self.assertEqual(card[field], before[field])

    def test_goal_full_lifecycle_with_pause_reject_and_completion(self):
        self.move("claim", "claimed")
        self.move("start", "doing")
        self.move("pause", "blocked", "--reason", "等待")
        self.move("resume", "doing", "--note", "继续")
        self.move("review", "review")
        self.move("reject", "doing", "--reason", "补测试")
        self.move("review", "review")
        self.move("done", "done", "--evidence", json.dumps(EVIDENCE))
        self.assertEqual(json.loads(self.path.read_text())["evidence"], [EVIDENCE])
        self.assertEqual(self.cli("task", "check").returncode, 0)

    def test_goal_owner_status_and_evidence_failures_preserve_card(self):
        for command, state in (("claim", "claimed"), ("start", "doing"),
                               ("review", "review"), ("done", "done")):
            options = ("--evidence", json.dumps(EVIDENCE)) if command == "done" else ()
            before = self.path.read_bytes()
            result = self.action(command, *options, owner="一级-开发")
            self.assertEqual(result.returncode, 1)
            self.assertIn("owner", result.stderr)
            self.assertEqual(self.path.read_bytes(), before)
            if command == "done":
                result = self.action(command, "--evidence",
                                     json.dumps({**EVIDENCE, "exit": 1}))
                self.assertEqual(result.returncode, 1)
                self.assertIn("evidence", result.stderr)
                self.assertEqual(self.path.read_bytes(), before)
            self.move(command, state, *options)
            before = self.path.read_bytes()
            repeated = self.action(command, *options)
            self.assertEqual(repeated.returncode, 1)
            self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_goal_ids_rejected_before_writing(self):
        before = self.path.read_bytes()
        for task_id in ("G-001", "G-１２３４", "G-0001\n", "../G-0001", "G-9999"):
            for command in ("claim", "start"):
                with self.subTest(task_id=task_id, command=command):
                    result = self.action(command, task_id=task_id)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("not found" if task_id == "G-9999" else "task id",
                                  result.stderr)
                    self.assertEqual(self.path.read_bytes(), before)
