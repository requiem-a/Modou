import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
OWNER = "二级-开发-01"


class AutomationStopTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        self.create_card("T-0001")
        self.control_path = self.root / ".agent/control.json"

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def create_card(self, task_id):
        result = self.cli("task", "create", task_id, "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--acceptance", "test")
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.root / ".agent/tasks" / (task_id + ".json")

    def project_snapshot(self):
        return {p.relative_to(self.root): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def test_stop_changes_only_control_marker_and_release_reopens_gate(self):
        before = self.project_snapshot()
        result = self.cli("automation", "stop", "--reason", "incident")
        self.assertEqual(result.returncode, 0, result.stderr)
        stopped = self.project_snapshot()
        marker_rel = Path(".agent/control.json")
        self.assertEqual({k: v for k, v in stopped.items() if k != marker_rel}, before)
        self.assertEqual(json.loads(stopped[marker_rel]), {"stopped": True, "reason": "incident"})
        stopped_marker = stopped[marker_rel]
        self.assertEqual(self.cli("automation", "stop", "--reason", "replacement").returncode, 0)
        self.assertEqual(self.control_path.read_bytes(), stopped_marker)

        result = self.cli("automation", "release")
        self.assertEqual(result.returncode, 0, result.stderr)
        released = self.project_snapshot()
        self.assertEqual({k: v for k, v in released.items() if k != marker_rel}, before)
        self.assertEqual(json.loads(released[marker_rel]), {"stopped": False, "reason": None})
        self.create_card("T-0002")

    def test_stop_blocks_every_task_mutation_without_touching_task_or_blackboard(self):
        path = self.root / ".agent/tasks/T-0001.json"
        before_card = path.read_bytes()
        before_board = (self.root / ".agent/blackboard.jsonl").read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "halt").returncode, 0)
        commands = (
            ("task", "create", "T-0002", "task", "--level", "2", "--domain", "开发",
             "--owner", OWNER, "--acceptance", "test"),
            ("task", "claim", "T-0001", "--session", OWNER),
            ("task", "start", "T-0001", "--session", OWNER),
            ("task", "review", "T-0001", "--session", OWNER),
            ("task", "block", "T-0001", "--session", OWNER, "--reason", "pause"),
            ("task", "pause", "T-0001", "--session", OWNER, "--reason", "pause"),
            ("task", "resume", "T-0001", "--session", OWNER, "--note", "resume"),
            ("task", "reject", "T-0001", "--session", OWNER, "--reason", "reject"),
            ("task", "done", "T-0001", "--session", OWNER, "--evidence",
             json.dumps({"acceptance": "test", "command": "test", "exit_code": 0,
                         "result": "OK"})),
        )
        for command in commands:
            with self.subTest(command=command):
                result = self.cli(*command)
                self.assertEqual(result.returncode, 1)
                self.assertIn("project is stopped", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(path.read_bytes(), before_card)
                self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), before_board)
                self.assertFalse((self.root / ".agent/tasks/T-0002.json").exists())

    def test_stop_requires_reason_and_release_is_idempotent(self):
        before = self.control_path.read_bytes()
        for args in (("automation", "stop"),
                     ("automation", "stop", "--reason", " ")):
            result = self.cli(*args)
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.control_path.read_bytes(), before)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        self.assertEqual(self.control_path.read_bytes(), before)

    def test_corrupt_or_linked_marker_fails_closed(self):
        path = self.root / ".agent/tasks/T-0001.json"
        before = path.read_bytes()
        for raw in ('{"stopped":"false","reason":null}',
                    '{"stopped":false,"reason":null,"stopped":true}'):
            self.control_path.write_text(raw)
            result = self.cli("task", "claim", "T-0001", "--session", OWNER)
            self.assertEqual(result.returncode, 1)
            self.assertIn("control marker", result.stderr)
            self.assertEqual(path.read_bytes(), before)
        self.control_path.rename(self.root / ".agent/control-backup.json")
        self.control_path.symlink_to("authorization.json")
        result = self.cli("task", "claim", "T-0001", "--session", OWNER)
        self.assertEqual(result.returncode, 1)
        self.assertIn("regular file", result.stderr)
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
