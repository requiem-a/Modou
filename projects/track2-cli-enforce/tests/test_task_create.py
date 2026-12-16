import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class TaskCreateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        result = self.run_cli("init")
        self.assertEqual(result.returncode, 0, result.stderr)

    def run_cli(self, *args, cwd=None, timeout=10):
        return subprocess.run([sys.executable, "-B", str(CLI), *args],
                              cwd=cwd or self.root, text=True, capture_output=True,
                              check=False, timeout=timeout)

    def create_args(self, task_id="T-0001", title="自动建票任务"):
        return ("task", "create", task_id, title, "--level", "2", "--domain", "开发",
                "--owner", "二级-开发-01", "--parent", "T-0000",
                "--dep", "T-0002", "--acceptance", "测试全部通过")

    def test_valid_task_is_complete_json_and_pending(self):
        result = self.run_cli(*self.create_args())
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.root / ".agent/tasks/T-0001.json"
        card = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(card, {
            "id": "T-0001", "title": "自动建票任务", "level": 2, "domain": "开发",
            "owner": "二级-开发-01", "parent": "T-0000", "deps": ["T-0002"],
            "status": "pending", "acceptance": ["测试全部通过"],
            "created_at": card["created_at"]})
        self.assertTrue(card["created_at"].endswith("Z"))
        self.assertEqual(result.stdout.strip(), "Created .agent/tasks/T-0001.json")

    def test_invalid_card_is_rejected_without_creating_file(self):
        args = list(self.create_args())
        args[2] = "../../escape"
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 1)
        self.assertIn("task id must match", result.stderr)
        self.assertFalse((self.root / ".agent/tasks/T-0001.json").exists())
        self.assertFalse((self.root.parent / "escape.json").exists())

    def test_required_cli_fields_are_enforced_before_writing(self):
        result = self.run_cli("task", "create", "T-0001", "title")
        self.assertEqual(result.returncode, 2)
        self.assertIn("required", result.stderr)
        self.assertFalse((self.root / ".agent/tasks/T-0001.json").exists())

    def test_duplicate_id_preserves_original_card(self):
        first = self.run_cli(*self.create_args())
        self.assertEqual(first.returncode, 0, first.stderr)
        path = self.root / ".agent/tasks/T-0001.json"
        before = path.read_bytes()
        second = self.run_cli(*self.create_args(title="改写尝试"))
        self.assertEqual(second.returncode, 1)
        self.assertIn("task already exists", second.stderr)
        self.assertEqual(path.read_bytes(), before)

    def test_concurrent_duplicate_creation_publishes_exactly_one_card(self):
        command = [sys.executable, "-B", str(CLI), *self.create_args()]
        first = subprocess.Popen(command, cwd=self.root, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        second = subprocess.Popen(command, cwd=self.root, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        outputs = [first.communicate(timeout=10), second.communicate(timeout=10)]
        codes = [first.returncode, second.returncode]
        self.assertEqual(sorted(codes), [0, 1], outputs)
        card = json.loads((self.root / ".agent/tasks/T-0001.json").read_text())
        self.assertEqual(card["id"], "T-0001")
        self.assertEqual(len(list((self.root / ".agent/tasks").glob("T-0001.json"))), 1)

    def test_symlinked_agent_directory_is_rejected(self):
        alternate = self.root / "alternate"
        alternate.mkdir()
        (alternate / ".agent").symlink_to(self.root / ".agent", target_is_directory=True)
        result = self.run_cli(*self.create_args(), cwd=alternate)
        self.assertEqual(result.returncode, 1)
        self.assertIn(".agent must be a real directory", result.stderr)
        self.assertFalse((self.root / ".agent/tasks/T-0001.json").exists())


if __name__ == "__main__":
    unittest.main()
