import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
OWNER = "二级-开发-01"


class TaskReviewTests(unittest.TestCase):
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

    def test_all_other_states_are_rejected_without_writing(self):
        card = json.loads(self.path.read_text())
        for state in ("pending", "claimed", "review", "blocked", "done"):
            with self.subTest(state=state):
                candidate = {**card, "status": state}
                if state == "done":
                    candidate["evidence"] = [{"acceptance": "test", "command": "test",
                                              "exit_code": 0, "result": "OK"}]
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
