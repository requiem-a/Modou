import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
OWNER = "二级-开发-01"


class TaskBlockResumeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "T-0001", "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--acceptance", "test")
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

    def test_empty_or_missing_reason_is_rejected_without_mutation(self):
        self.doing()
        before = self.path.read_bytes()
        for args in (("--reason", ""), ("--reason", "  \n")):
            result = self.call("block", *args)
            self.assertEqual(result.returncode, 1)
            self.assertIn("reason", result.stderr)
            self.assertEqual(self.path.read_bytes(), before)
        missing = self.cli("task", "block", "T-0001", "--session", OWNER, "--note", "recovered")
        self.assertEqual(missing.returncode, 2)
        self.assertEqual(self.path.read_bytes(), before)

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
