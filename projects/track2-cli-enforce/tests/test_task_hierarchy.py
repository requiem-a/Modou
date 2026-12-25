import json
import os
import selectors
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agentspec import check_task_hierarchy, init_project, read_task_card


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class TaskHierarchyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)

    def write_card(self, task_id, level, parent):
        card = {"id": task_id, "title": task_id, "level": level, "domain": "开发",
                "owner": ("主会话", "一级-开发", "二级-开发-01")[level],
                "parent": parent, "deps": [], "status": "pending",
                "acceptance": [{"cmd": "python3 -m unittest"}],
                "created_at": "2026-12-16T10:00:00Z",
                "auth": {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}}
        path = self.root / ".agent/tasks" / (task_id + ".json")
        path.write_text(json.dumps(card), encoding="utf-8")
        return path

    def check(self, expected, message):
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        result = subprocess.run([sys.executable, "-B", str(CLI), "task", "check"],
                                cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertIn(message, result.stdout if expected == 0 else result.stderr)
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, before)

    def test_complete_hierarchy_checks_all_cards_without_writing(self):
        self.write_card("T-0001", 2, "T-0002")
        self.write_card("T-0002", 1, "G-0001")
        self.write_card("G-0001", 0, None)
        self.check(0, "Task check passed (3 cards)")

    def test_missing_project_lock_is_not_created_by_read_only_check(self):
        lock = self.root / ".agent/.agentspec.lock"
        backup = lock.with_name(".agentspec.lock.backup")
        lock.rename(backup)
        result = subprocess.run([sys.executable, "-B", str(CLI), "task", "check"],
                                cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot open project lock", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(lock.exists())
        self.assertTrue(backup.exists())

    def test_missing_goal_and_task_parents_are_rejected(self):
        path = self.write_card("T-0001", 1, "G-0001")
        self.check(1, "missing parent for task: T-0001")
        self.write_card("T-0001", 2, "T-0002")
        self.check(1, "missing parent for task: T-0001")

    def test_wrong_level_and_self_parent_are_rejected(self):
        self.write_card("T-0001", 2, "T-0002")
        self.write_card("T-0002", 2, "T-0001")
        self.check(1, "parent level mismatch for task: T-0001")
        self.write_card("T-0001", 2, "T-0001")
        self.check(1, "parent level mismatch for task: T-0001")

    def test_invalid_parent_card_is_rejected(self):
        self.write_card("T-0001", 2, "T-0002")
        path = self.write_card("T-0002", 1, "G-0001")
        path.write_text('{"id": "T-0002"}', encoding="utf-8")
        self.check(1, "missing task field")

    @unittest.skipIf(os.name == "nt", "pipe readiness uses POSIX selectors")
    def test_check_blocks_writer_until_all_cards_are_read(self):
        self.write_card("G-0001", 0, None)
        self.write_card("T-0001", 1, "G-0001")
        code = ("from pathlib import Path; from agentspec import project_lock; "
                "print('attempting', flush=True)\n"
                "with project_lock(Path('.agent')):\n"
                " print('acquired', flush=True)\n")
        processes = []
        observed = []

        def read_while_locked(path):
            if not processes:
                process = subprocess.Popen([sys.executable, "-B", "-c", code],
                                           cwd=self.root, env={**os.environ,
                                           "PYTHONPATH": str(CLI.parent)},
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                           text=True)
                processes.append(process)
                self.assertEqual(process.stdout.readline().strip(), "attempting")
            with selectors.DefaultSelector() as selector:
                selector.register(processes[0].stdout, selectors.EVENT_READ)
                self.assertEqual(selector.select(timeout=0.15), [])
            observed.append(path.stem)
            return read_task_card(path)

        try:
            with patch("agentspec.read_task_card", side_effect=read_while_locked):
                self.assertEqual(check_task_hierarchy(self.root), 2)
            output, errors = processes[0].communicate(timeout=10)
            self.assertEqual(processes[0].returncode, 0, errors)
            self.assertEqual(output.strip(), "acquired")
            self.assertEqual(observed, ["G-0001", "T-0001"])
        finally:
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.communicate(timeout=10)

    def test_failed_check_releases_lock_and_stopped_project_can_be_checked(self):
        self.write_card("T-0001", 1, "G-0001")
        self.check(1, "missing parent")
        self.write_card("G-0001", 0, None)
        (self.root / ".agent/control.json").write_text(
            '{"stopped":true,"reason":"incident"}', encoding="utf-8")
        self.check(0, "Task check passed (2 cards)")

    def test_task_check_rejects_event_for_missing_task(self):
        self.write_card("G-0001", 0, None)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        event = {"ts": "2026-12-17T00:00:00Z", "session": "主会话",
                 "type": "claim", "task": "T-9999", "msg": "claim",
                 "prev_hash": "0" * 64}
        from agentspec import blackboard_event_hash
        event["hash"] = blackboard_event_hash(event)
        board.write_text(json.dumps(event) + "\n")
        head.write_text(event["hash"] + "\n")
        self.check(1, "event references missing task")

    def test_missing_file_and_symlink_task_directories_are_rejected(self):
        self.write_card("G-0001", 0, None)
        directory = self.root / ".agent/tasks"
        backup = self.root / ".agent/tasks-backup"
        directory.rename(backup)
        self.check(1, ".agent/tasks must be a real directory")
        directory.write_text("not a directory", encoding="utf-8")
        self.check(1, ".agent/tasks must be a real directory")
        directory.rename(self.root / ".agent/tasks-file")
        directory.symlink_to(backup, target_is_directory=True)
        self.check(1, ".agent/tasks must be a real directory")

    def test_lock_failure_prevents_card_reads_and_preserves_files(self):
        self.write_card("G-0001", 0, None)
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        with patch("agentspec.project_lock", side_effect=ValueError("cannot open project lock")), \
                patch("agentspec.read_task_card") as reader:
            with self.assertRaisesRegex(ValueError, "cannot open project lock"):
                check_task_hierarchy(self.root)
            reader.assert_not_called()
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, before)

    @unittest.skipIf(os.name == "nt", "O_NOFOLLOW lock protection is POSIX-specific")
    def test_cli_rejects_symlink_lock_without_writes(self):
        self.write_card("G-0001", 0, None)
        lock = self.root / ".agent/.agentspec.lock"
        backup = self.root / ".agent/lock-backup"
        lock.rename(backup)
        lock.symlink_to(backup)
        self.check(1, "cannot open project lock")
