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
PREDICATE = {"cmd": "python3 -m unittest", "expect_contains": "OK"}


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
                              "--domain", "开发", "--owner", "二级-开发-01", "--parent", "T-0000",
                              "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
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
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual([event["type"] for event in events], ["claim", "progress"])
        self.assertEqual(events[-1]["msg"], "started")

    def test_start_card_write_failure_replays_progress_event(self):
        self.create()
        self.assertEqual(self.transition("claim").returncode, 0)
        with patch("agentspec.atomic_write", side_effect=OSError("task write failed")):
            with self.assertRaisesRegex(OSError, "task write failed"):
                agentspec.start_task(self.root, "T-0001", "二级-开发-01")
        path = self.root / ".agent/tasks/T-0001.json"
        self.assertEqual(json.loads(path.read_text())["status"], "claimed")
        agentspec.start_task(self.root, "T-0001", "二级-开发-01")
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual([event["msg"] for event in events], ["claim", "started"])
        self.assertEqual(json.loads(path.read_text())["status"], "doing")

    def test_start_head_failure_recovers_progress_event_on_retry(self):
        self.create()
        self.assertEqual(self.transition("claim").returncode, 0)
        write = agentspec.atomic_write_at

        def fail_head(directory_fd, filename, content):
            if filename == "blackboard.head":
                raise OSError("head write failed")
            return write(directory_fd, filename, content)

        with patch("agentspec.atomic_write_at", side_effect=fail_head):
            with self.assertRaisesRegex(OSError, "head write failed"):
                agentspec.start_task(self.root, "T-0001", "二级-开发-01")
        agentspec.start_task(self.root, "T-0001", "二级-开发-01")
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual([event["type"] for event in events], ["claim", "progress"])
        self.assertEqual(agentspec.check_blackboard(self.root), 2)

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

    def test_invalid_blackboard_blocks_start_without_changing_task(self):
        path = self.create()
        self.assertEqual(self.transition("claim").returncode, 0)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board.write_text("{broken}\n")
        head.write_text("0" * 64 + "\n")
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        result = self.transition()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, before)
        self.assertEqual(json.loads(path.read_text())["status"], "claimed")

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
