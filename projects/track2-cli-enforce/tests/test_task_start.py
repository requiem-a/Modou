import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class TaskStartTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.run_cli("init")

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, check=False, timeout=10)

    def create(self):
        result = self.run_cli("task", "create", "T-0001", "task", "--level", "2",
                              "--domain", "开发", "--owner", "二级-开发-01",
                              "--acceptance", "test")
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.root / ".agent/tasks/T-0001.json"

    def transition(self, command="start", task_id="T-0001", session="二级-开发-01"):
        return self.run_cli("task", command, task_id, "--session", session)

    def test_claimed_owner_can_start_task(self):
        path = self.create()
        self.assertEqual(self.transition("claim").returncode, 0)
        result = self.transition()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Started .agent/tasks/T-0001.json")
        self.assertEqual(json.loads(path.read_text())["status"], "doing")

    def test_pending_or_missing_task_cannot_start(self):
        path = self.create()
        result = self.transition()
        self.assertEqual(result.returncode, 1)
        self.assertIn("claimed", result.stderr)
        self.assertEqual(json.loads(path.read_text())["status"], "pending")
        missing = self.transition(task_id="T-9999")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("not found", missing.stderr)

    def test_wrong_owner_and_invalid_session_are_rejected(self):
        path = self.create()
        self.assertEqual(self.transition("claim").returncode, 0)
        for session, message in (("一级-开发", "owner"),
                                 ("二级-测试-01", "owner"),
                                 ("invalid", "session")):
            with self.subTest(session=session):
                result = self.transition(session=session)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertEqual(json.loads(path.read_text())["status"], "claimed")

    def test_start_cannot_be_repeated(self):
        path = self.create()
        self.assertEqual(self.transition("claim").returncode, 0)
        self.assertEqual(self.transition().returncode, 0)
        result = self.transition()
        self.assertEqual(result.returncode, 1)
        self.assertIn("claimed", result.stderr)
        self.assertEqual(json.loads(path.read_text())["status"], "doing")

    def test_concurrent_start_has_single_winner(self):
        self.create()
        self.assertEqual(self.transition("claim").returncode, 0)
        command = [sys.executable, "-B", str(CLI), "task", "start", "T-0001",
                   "--session", "二级-开发-01"]
        processes = [subprocess.Popen(command, cwd=self.root, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                     for _ in range(2)]
        outputs = [process.communicate(timeout=10) for process in processes]
        self.assertEqual(sorted(process.returncode for process in processes), [0, 1], outputs)
        self.assertEqual(json.loads((self.root / ".agent/tasks/T-0001.json").read_text())["status"],
                         "doing")


if __name__ == "__main__":
    unittest.main()
