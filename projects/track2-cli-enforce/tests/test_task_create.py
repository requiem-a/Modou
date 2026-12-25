import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
PREDICATE = {"cmd": "python3 -m unittest discover -s tests", "expect_contains": "OK"}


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
                "--dep", "T-0002", "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))

    def test_valid_task_is_complete_json_and_pending(self):
        result = self.run_cli(*self.create_args())
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.root / ".agent/tasks/T-0001.json"
        card = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(card, {
            "id": "T-0001", "title": "自动建票任务", "level": 2, "domain": "开发",
            "owner": "二级-开发-01", "parent": "T-0000", "deps": ["T-0002"],
            "status": "pending", "acceptance": [PREDICATE], "auth": AUTH,
            "created_at": card["created_at"]})
        self.assertTrue(card["created_at"].endswith("Z"))
        self.assertEqual(result.stdout.strip(), "Created .agent/tasks/T-0001.json")

    def test_create_goal_and_reject_invalid_goal_without_writes(self):
        args = ["task", "create", "G-0001", "主目标", "--level", "0",
                "--domain", "开发", "--owner", "主会话",
                "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE)]
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads((self.root / ".agent/tasks/G-0001.json").read_text())
        self.assertEqual((card["id"], card["level"], card["owner"], card["parent"]),
                         ("G-0001", 0, "主会话", None))
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        for index, value in ((2, "T-0002"), (5, "1"), (9, "一级-开发")):
            invalid = args.copy()
            invalid[2] = "G-0002"
            invalid[index] = value
            with self.subTest(index=index):
                result = self.run_cli(*invalid)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

    def test_level_one_creation_requires_goal_parent_without_writes_on_failure(self):
        args = ("task", "create", "T-0001", "一级任务", "--level", "1",
                "--domain", "开发", "--owner", "一级-开发",
                "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        for options in ((), ("--parent", "T-0000"), ("--parent", "G-001")):
            with self.subTest(options=options):
                result = self.run_cli(*args, *options)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("level 1 task parent", result.stderr)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)
        result = self.run_cli(*args, "--parent", "G-0000")
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads((self.root / ".agent/tasks/T-0001.json").read_text())
        self.assertEqual((card["level"], card["parent"]), (1, "G-0000"))

    def test_level_two_creation_rejects_missing_or_goal_parent_without_writes(self):
        args = list(self.create_args())
        index = args.index("--parent")
        del args[index:index + 2]
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        for options in ((), ("--parent", "G-0000"), ("--parent", "T-001")):
            with self.subTest(options=options):
                result = self.run_cli(*args, *options)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("level 2 task parent", result.stderr)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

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

    def test_legacy_acceptance_option_is_rejected_without_writes(self):
        base = self.create_args()[:-2]
        predicate = self.create_args()[-2:]
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        for legacy in (("--acceptance", "测试通过"),
                       ("--acceptance", json.dumps(PREDICATE))):
            for options in (legacy, (*legacy, *predicate), (*predicate, *legacy)):
                with self.subTest(options=options):
                    result = self.run_cli(*base, *options)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("--acceptance", result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                      for p in self.root.rglob("*") if p.is_file()}, before)

    def test_auth_missing_or_invalid_is_rejected_without_writes(self):
        args = list(self.create_args())
        index = args.index("--auth")
        del args[index:index + 2]
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        cases = [((), 2), (("--auth", "null"), 1), (("--auth", "{}"), 1),
                 (("--auth", '{"mode":"off","mode":"auto","rule_id":"r","approved_by":"人"}'), 1),
                 (("--auth", json.dumps({**AUTH, "mode": "AUTO"})), 1),
                 (("--auth", json.dumps({**AUTH, "approved_by": False})), 1)]
        for options, code in cases:
            with self.subTest(options=options):
                result = self.run_cli(*args, *options)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertIn("auth", result.stderr)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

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
