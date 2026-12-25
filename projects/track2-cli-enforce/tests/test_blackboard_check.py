import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agentspec import blackboard_event_hash, check_blackboard, init_project, GENESIS_HASH


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class BlackboardCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)
        self.board = self.root / ".agent/blackboard.jsonl"
        self.head = self.root / ".agent/blackboard.head"

    def test_uninitialized_project_fails_closed_without_creating_state(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            before = list(root.iterdir())
            result = subprocess.run(
                [sys.executable, "-B", str(CLI), "blackboard", "check"],
                cwd=root, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("cannot open project lock directory", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(list(root.iterdir()), before)

    def test_agent_symlink_is_rejected_without_following_target(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            target = root / "agent-target"
            target.mkdir()
            (root / ".agent").symlink_to(target, target_is_directory=True)
            before = {path.relative_to(root): path.read_bytes()
                      for path in root.rglob("*") if path.is_file()}
            result = subprocess.run(
                [sys.executable, "-B", str(CLI), "blackboard", "check"],
                cwd=root, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("cannot open project lock directory", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual({path.relative_to(root): path.read_bytes()
                              for path in root.rglob("*") if path.is_file()}, before)

    def test_agent_regular_file_is_rejected_without_replacement(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            agent = root / ".agent"
            agent.write_bytes(b"sentinel")
            before = {path.relative_to(root): path.read_bytes()
                      for path in root.rglob("*") if path.is_file()}
            result = subprocess.run(
                [sys.executable, "-B", str(CLI), "blackboard", "check"],
                cwd=root, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("cannot open project lock directory", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual({path.relative_to(root): path.read_bytes()
                              for path in root.rglob("*") if path.is_file()}, before)

    def test_agent_fifo_is_rejected_without_blocking(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            os.mkfifo(root / ".agent")
            result = subprocess.run(
                [sys.executable, "-B", str(CLI), "blackboard", "check"],
                cwd=root, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("cannot open project lock directory", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_project_lock_symlink_is_rejected_without_following_target(self):
        target = self.root / "lock-target"
        target.write_bytes(b"sentinel")
        lock = self.root / ".agent/.agentspec.lock"
        lock.rename(lock.with_name(".agentspec.lock.backup"))
        lock.symlink_to(target)
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "blackboard", "check"],
            cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot open project lock", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(target.read_bytes(), b"sentinel")

    def test_project_lock_fifo_is_rejected_without_blocking(self):
        lock = self.root / ".agent/.agentspec.lock"
        lock.rename(lock.with_name(".agentspec.lock.backup"))
        os.mkfifo(lock)
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "blackboard", "check"],
            cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("project lock must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_project_lock_directory_is_rejected_without_replacement(self):
        lock = self.root / ".agent/.agentspec.lock"
        lock.rename(lock.with_name(".agentspec.lock.backup"))
        lock.mkdir()
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "blackboard", "check"],
            cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot open project lock", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(lock.is_dir())

    def test_existing_project_lock_content_is_preserved_on_success(self):
        lock = self.root / ".agent/.agentspec.lock"
        lock.write_bytes(b"lock-metadata")
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "blackboard", "check"],
            cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 events", result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertEqual(lock.read_bytes(), b"lock-metadata")

    def test_missing_project_lock_is_not_created_by_read_only_check(self):
        lock = self.root / ".agent/.agentspec.lock"
        backup = lock.with_name(".agentspec.lock.backup")
        lock.rename(backup)
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "blackboard", "check"],
            cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot open project lock", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(lock.exists())
        self.assertTrue(backup.exists())

    def test_blackboard_head_fifo_is_rejected_without_blocking(self):
        backup = self.head.with_name("blackboard.head.backup")
        self.head.rename(backup)
        os.mkfifo(self.head)
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "blackboard", "check"],
            cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_blackboard_event_fifo_is_rejected_without_blocking(self):
        backup = self.board.with_name("blackboard.jsonl.backup")
        self.board.rename(backup)
        os.mkfifo(self.board)
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "blackboard", "check"],
            cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def check(self, code, message):
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        result = subprocess.run([sys.executable, "-B", str(CLI), "blackboard", "check"],
                                cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn(message, result.stderr if code else result.stdout)
        if code:
            self.assertTrue(result.stderr.startswith("error: "), result.stderr)
        else:
            self.assertEqual(result.stderr, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, before)

    def event(self):
        event = {"ts": "2026-12-16T10:00:00Z", "session": "主会话", "type": "register",
                 "task": None, "msg": "登记", "prev_hash": GENESIS_HASH}
        event["hash"] = blackboard_event_hash(event)
        return event

    def test_empty_and_valid_chain_can_be_checked_while_stopped(self):
        self.check(0, "0 events")
        event = self.event()
        self.board.write_text(json.dumps(event, ensure_ascii=False) + "\n")
        self.head.write_text(event["hash"] + "\n")
        (self.root / ".agent/control.json").write_text('{"stopped":true,"reason":"incident"}')
        self.check(0, "1 events")

    def test_malformed_duplicate_blank_and_partial_lines_rejected(self):
        event = json.dumps(self.event())
        for raw in ('{broken\n', '{"ts":1,"ts":2}\n', '\n', event):
            with self.subTest(raw=raw):
                self.board.write_text(raw)
                self.check(1, "blackboard")

    def test_chain_head_mismatch_and_invalid_head_rejected(self):
        self.board.write_text(json.dumps(self.event()) + "\n")
        self.check(1, "head does not match")
        for raw in ("", "A" * 64, GENESIS_HASH + "\n\n"):
            self.head.write_text(raw)
            self.check(1, "invalid blackboard head")

    def test_missing_and_nonregular_files_rejected_without_repair(self):
        for path in (self.board, self.head):
            with self.subTest(path=path.name):
                backup = path.with_suffix(path.suffix + ".backup")
                path.rename(backup)
                self.check(1, "cannot read blackboard")
                path.mkdir()
                self.check(1, "regular file")
                path.rename(path.with_suffix(path.suffix + ".directory"))
                path.symlink_to(backup)
                self.check(1, "regular file")

    @unittest.skipUnless(os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"),
                         "requires directory-relative non-following opens")
    def test_in_place_history_changes_before_open_with_restored_mtime_are_rejected(self):
        real_open, real_fdopen = os.open, os.fdopen
        event = self.event()
        history = json.dumps(event, ensure_ascii=False) + "\n"
        for target, original, changed in (
                (self.board, history, history.replace("登记", "改写")),
                (self.head, event["hash"] + "\n", "f" * 64 + "\n")):
            with self.subTest(filename=target.name):
                self.board.write_text(history, encoding="utf-8")
                self.head.write_text(event["hash"] + "\n", encoding="utf-8")
                before = target.stat()
                self.assertNotEqual(original, changed)
                self.assertEqual(len(original.encode("utf-8")), len(changed.encode("utf-8")))
                opened_for_read = []

                def intercepted(name, flags, *args, **kwargs):
                    if name == target.name:
                        target.write_text(changed, encoding="utf-8")
                        os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
                        current = target.stat()
                        self.assertEqual(current.st_ino, before.st_ino)
                        self.assertEqual(current.st_mtime_ns, before.st_mtime_ns)
                    return real_open(name, flags, *args, **kwargs)

                def reader(descriptor, *args, **kwargs):
                    info = os.fstat(descriptor)
                    opened_for_read.append((info.st_dev, info.st_ino))
                    return real_fdopen(descriptor, *args, **kwargs)

                with patch("agentspec.os.open", side_effect=intercepted) as mocked:
                    with patch("agentspec.os.supports_dir_fd", {mocked}), \
                            patch("agentspec.os.fdopen", side_effect=reader):
                        with self.assertRaisesRegex(ValueError, "config changed during loading"):
                            check_blackboard(self.root)
                self.assertNotIn((before.st_dev, before.st_ino), opened_for_read)
                self.assertEqual(target.read_text(encoding="utf-8"), changed)
                other = self.head if target == self.board else self.board
                expected = event["hash"] + "\n" if target == self.board else history
                self.assertEqual(other.read_text(encoding="utf-8"), expected)
