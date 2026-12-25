import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agentspec import GENESIS_HASH, blackboard_event_hash, init_project, load_sessions_store


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class SessionRegisterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)
        (self.root / "dev/worker").mkdir(parents=True)

    def args(self, name="主会话", directory=".", parent=None):
        args = ["session", "register", name, "--goal", "实现闭环", "--dir", directory]
        if parent is not None:
            args.extend(("--parent", parent))
        return args

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def test_register_complete_hierarchy_preserves_existing_records(self):
        previous = {}
        for name, directory, parent in (("主会话", ".", None),
                                         ("一级-开发", "dev", "主会话"),
                                         ("二级-开发-01", "dev/worker", "一级-开发")):
            result = self.cli(*self.args(name, directory, parent))
            self.assertEqual(result.returncode, 0, result.stderr)
            sessions = load_sessions_store(self.root)["sessions"]
            for registered, record in previous.items():
                self.assertEqual(sessions[registered], record)
            record = sessions[name]
            self.assertEqual((record["parent"], record["dir"]), (parent, directory))
            self.assertTrue(record["registered_at"].endswith("Z"))
            self.assertEqual(record["spec_hash"], hashlib.sha256(
                (self.root / ".agent/spec.md").read_bytes()).hexdigest())
            previous = sessions

    def test_invalid_registration_preserves_all_project_files(self):
        self.assertEqual(self.cli(*self.args()).returncode, 0)
        (self.root / "alias").symlink_to(self.root / "dev", target_is_directory=True)
        cases = (self.args(), self.args("bad"), self.args("一级-未知", parent="主会话"),
                 self.args("一级-开发"), self.args("二级-开发-01", "dev/worker", "一级-开发"),
                 self.args("一级-开发", "../escape", "主会话"),
                 self.args("一级-开发", "absent", "主会话"),
                 self.args("一级-开发", "alias", "主会话"))
        for args in cases:
            with self.subTest(args=args):
                before = self.snapshot()
                result = self.cli(*args)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.snapshot(), before)

    def test_concurrent_duplicate_registration_has_one_winner(self):
        command = [sys.executable, "-B", str(CLI), *self.args()]
        processes = [subprocess.Popen(command, cwd=self.root, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                     for _ in range(2)]
        outputs = [process.communicate(timeout=10) for process in processes]
        self.assertEqual(sorted(process.returncode for process in processes), [0, 1], outputs)
        self.assertEqual(set(load_sessions_store(self.root)["sessions"]), {"主会话"})

    def test_worker_directory_reuse_and_stopped_registration_are_rejected(self):
        self.assertEqual(self.cli(*self.args()).returncode, 0)
        self.assertEqual(self.cli(*self.args("一级-开发", "dev", "主会话")).returncode, 0)
        for directory in (".", "dev"):
            before = self.snapshot()
            result = self.cli(*self.args("二级-开发-01", directory, "一级-开发"))
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("isolated", result.stderr)
            self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.cli(*self.args("二级-开发-01", "dev/worker", "一级-开发")).returncode, 0)
        before = self.snapshot()
        result = self.cli(*self.args("二级-开发-02", "dev/worker", "一级-开发"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("isolated", result.stderr)
        self.assertEqual(self.snapshot(), before)
        (self.root / ".agent/control.json").write_text('{"stopped":true,"reason":"incident"}')
        before = self.snapshot()
        result = self.cli(*self.args("一级-测试", "dev", "主会话"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("project is stopped", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_worker_nested_paths_rejected_but_prefix_siblings_allowed(self):
        self.assertEqual(self.cli(*self.args()).returncode, 0)
        self.assertEqual(self.cli(*self.args("一级-开发", "dev", "主会话")).returncode, 0)
        (self.root / "dev/worker/sub").mkdir()
        (self.root / "dev/worker-other").mkdir()
        # Register the deepest path first to exercise ancestor rejection.
        result = self.cli(*self.args("二级-开发-01", "dev/worker/sub", "一级-开发"))
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.root / "dev/worker/sub/deeper").mkdir()
        for directory in ("dev/worker", "dev/worker/sub/deeper", "dev/./worker/sub/"):
            with self.subTest(directory=directory):
                before = self.snapshot()
                result = self.cli(*self.args("二级-开发-02", directory, "一级-开发"))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("isolated", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.snapshot(), before)
        result = self.cli(*self.args("二级-开发-02", "dev/worker-other", "一级-开发"))
        self.assertEqual(result.returncode, 0, result.stderr)
        sessions = load_sessions_store(self.root)["sessions"]
        self.assertEqual(sessions["二级-开发-01"]["dir"], "dev/worker/sub")
        self.assertEqual(sessions["二级-开发-02"]["dir"], "dev/worker-other")

    def test_concurrent_nested_worker_registrations_have_one_winner(self):
        self.assertEqual(self.cli(*self.args()).returncode, 0)
        self.assertEqual(self.cli(*self.args("一级-开发", "dev", "主会话")).returncode, 0)
        (self.root / "dev/worker/sub").mkdir()
        registrations = (("二级-开发-01", "dev/worker"),
                         ("二级-开发-02", "dev/worker/sub"))
        processes = [subprocess.Popen(
            [sys.executable, "-B", str(CLI), *self.args(name, directory, "一级-开发")],
            cwd=self.root, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for name, directory in registrations]
        outputs = [process.communicate(timeout=10) for process in processes]
        self.assertEqual(sorted(process.returncode for process in processes), [0, 1], outputs)
        sessions = load_sessions_store(self.root)["sessions"]
        for (name, directory), process, (_, errors) in zip(registrations, processes, outputs):
            if process.returncode == 0:
                self.assertEqual(sessions[name]["dir"], directory)
            else:
                self.assertNotIn(name, sessions)
                self.assertIn("isolated", errors)

    def test_invalid_blackboard_prevents_registration_without_writes(self):
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        for raw, digest in (("{broken\n", GENESIS_HASH),
                            ('{"ts":1,"ts":2}\n', GENESIS_HASH),
                            ("\n", GENESIS_HASH), ("{}", GENESIS_HASH),
                            ("", "a" * 64), ("", "invalid")):
            with self.subTest(raw=raw, digest=digest):
                board.write_text(raw)
                head.write_text(digest + "\n")
                before = self.snapshot()
                result = self.cli(*self.args())
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("blackboard", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.snapshot(), before)
        head.rename(self.root / ".agent/head-backup")
        board.write_text("")
        before = self.snapshot()
        result = self.cli(*self.args())
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("blackboard", result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_registration_accepts_valid_existing_chain_and_preserves_history(self):
        event = {"ts": "2026-12-16T10:00:00Z", "session": "主会话", "type": "note",
                 "task": None, "msg": "已有记录", "prev_hash": GENESIS_HASH}
        event["hash"] = blackboard_event_hash(event)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board.write_text(json.dumps(event, ensure_ascii=False) + "\n")
        head.write_text(event["hash"] + "\n")
        before = (board.read_bytes(), head.read_bytes())
        result = self.cli(*self.args())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("主会话", load_sessions_store(self.root)["sessions"])
        self.assertTrue(board.read_bytes().startswith(before[0]))
        events = [json.loads(line) for line in board.read_text().splitlines()]
        self.assertEqual(len(events), 2)
        self.assertEqual(events[-1]["type"], "register")
        self.assertEqual(events[-1]["prev_hash"], event["hash"])
        self.assertEqual(head.read_text().strip(), events[-1]["hash"])
        self.assertEqual(self.cli("blackboard", "check").returncode, 0)
