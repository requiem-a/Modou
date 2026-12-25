from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class ProjectSnapshotCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        agentspec.init_project(self.root)

    def snapshot(self, root=None):
        root = self.root if root is None else root
        return {p.relative_to(root): p.read_bytes()
                for p in root.rglob("*") if p.is_file()}

    def cli_check(self, code, message, root=None, *, json_output=False):
        root = self.root if root is None else root
        before = self.snapshot(root)
        command = [sys.executable, "-B", str(CLI), "check"]
        if json_output:
            command.append("--json")
        result = subprocess.run(command, cwd=root,
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn(message, result.stderr if code else result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout if code else result.stderr, "")
        self.assertEqual(self.snapshot(root), before)
        return result

    def start_goal(self):
        agentspec.create_task_card(self.root, {
            "id": "G-0001", "title": "自动化检查目标", "level": 0, "domain": "开发",
            "owner": "主会话", "parent": None, "deps": [], "status": "pending",
            "acceptance": [{"cmd": "test"}], "created_at": "2026-12-20T10:00:00Z",
            "auth": {"mode": "off", "rule_id": "explicit", "approved_by": "主会话"}})
        agentspec.claim_task(self.root, "G-0001", "主会话")
        agentspec.start_task(self.root, "G-0001", "主会话")

    def create_pending_task(self, task_id, deps=()):
        agentspec.create_task_card(self.root, {
            "id": task_id, "title": "依赖检查任务", "level": 1, "domain": "开发",
            "owner": "一级-开发", "parent": "G-0001", "deps": list(deps), "status": "pending",
            "acceptance": [{"cmd": "test"}], "created_at": "2026-12-20T10:00:00Z",
            "auth": {"mode": "off", "rule_id": "explicit", "approved_by": "主会话"}})

    def test_empty_snapshot_is_read_only(self):
        before = self.snapshot()
        self.assertEqual(agentspec.check_project_snapshot(self.root), {
            "session_count": 0, "task_count": 0, "blackboard_event_count": 0})
        self.assertEqual(self.snapshot(), before)

    def test_stopped_snapshot_uses_one_lock_and_one_blackboard_read(self):
        agentspec.register_session(self.root, "主会话", None, "目标", ".")
        self.start_goal()
        agentspec.set_project_stopped(self.root, True, "排查")
        before = self.snapshot()
        real_lock = agentspec.project_lock
        real_sessions, real_board = agentspec.load_sessions_store, agentspec.load_blackboard_locked
        held = []

        @contextmanager
        def guarded_lock(directory, *, create=True):
            self.assertFalse(held, "nested project lock")
            self.assertFalse(create)
            with real_lock(directory, create=create):
                held.append(True)
                try:
                    yield
                finally:
                    held.pop()

        def read_sessions(root):
            self.assertTrue(held, "sessions read outside project lock")
            return real_sessions(root)

        def read_board(root):
            self.assertTrue(held, "blackboard read outside project lock")
            return real_board(root)

        with patch.object(agentspec, "project_lock", side_effect=guarded_lock) as lock:
            with patch.object(agentspec, "load_sessions_store", side_effect=read_sessions):
                with patch.object(agentspec, "load_blackboard_locked", side_effect=read_board) as board:
                    result = agentspec.check_project_snapshot(self.root)
                    board.assert_called_once_with(self.root)
            lock.assert_called_once_with(self.root / ".agent", create=False)
        self.assertEqual(result, {
            "session_count": 1, "task_count": 1, "blackboard_event_count": 3})
        self.assertEqual(held, [])
        self.assertEqual(self.snapshot(), before)

    def test_task_events_do_not_require_registered_sessions(self):
        self.start_goal()
        before = self.snapshot()
        self.assertEqual(agentspec.check_project_snapshot(self.root), {
            "session_count": 0, "task_count": 1, "blackboard_event_count": 2})
        self.assertEqual(self.snapshot(), before)

    def test_pending_task_can_reference_unfinished_dependency_but_cannot_claim(self):
        self.start_goal()
        self.create_pending_task("T-0001")
        self.create_pending_task("T-0002", ("T-0001",))
        stages = (("pending", None, 2), ("claimed", agentspec.claim_task, 3),
                  ("doing", agentspec.start_task, 4))
        for state, transition, event_count in stages:
            with self.subTest(dependency_state=state):
                if transition:
                    transition(self.root, "T-0001", "一级-开发")
                before = self.snapshot()
                self.assertEqual(agentspec.check_project_snapshot(self.root), {
                    "session_count": 0, "task_count": 3, "blackboard_event_count": event_count})
                with self.assertRaisesRegex(ValueError, "dependency is not done"):
                    agentspec.claim_task(self.root, "T-0002", "一级-开发")
                self.assertEqual(self.snapshot(), before)

    def test_claimed_task_rejects_unfinished_dependency_then_accepts_completed_dependency(self):
        self.start_goal()
        self.create_pending_task("T-0001")
        self.create_pending_task("T-0002")
        agentspec.claim_task(self.root, "T-0002", "一级-开发")
        path = self.root / ".agent/tasks/T-0002.json"
        card = json.loads(path.read_text(encoding="utf-8"))
        card["deps"] = ["T-0001"]
        agentspec.validate_task_card(card)
        agentspec.atomic_write(path, json.dumps(card, ensure_ascii=False) + "\n")
        self.assertEqual(agentspec.check_task_hierarchy(self.root), 3)
        before = self.snapshot()
        message = "unfinished dependency for task: T-0002 -> T-0001"
        with self.assertRaisesRegex(ValueError, message):
            agentspec.check_project_snapshot(self.root)
        self.cli_check(1, message)
        self.cli_check(1, message, json_output=True)
        self.assertEqual(self.snapshot(), before)

        for transition in (agentspec.claim_task, agentspec.start_task, agentspec.review_task):
            transition(self.root, "T-0001", "一级-开发")
        agentspec.done_task(self.root, "T-0001", "一级-开发",
                            [{"cmd": "test", "exit": 0, "output_tail": "OK"}])
        before = self.snapshot()
        result = self.cli_check(0, '"task_count"', json_output=True)
        self.assertEqual(json.loads(result.stdout), {
            "session_count": 0, "task_count": 3, "blackboard_event_count": 7})
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["status"], "claimed")
        self.assertEqual(self.snapshot(), before)

    def test_nonpending_dependency_status_matrix_preserves_input(self):
        self.start_goal()
        self.create_pending_task("T-0001")
        self.create_pending_task("T-0002", ("T-0001",))
        task_dir = self.root / ".agent/tasks"
        originals = {name: json.loads((task_dir / (name + ".json")).read_text(encoding="utf-8"))
                     for name in ("T-0001", "T-0002")}
        evidence = [{"cmd": "test", "exit": 0, "output_tail": "OK"}]
        before_files = self.snapshot()
        for status in ("claimed", "doing", "review", "blocked", "done"):
            for dependency_status in ("pending", "claimed", "doing", "review", "blocked", "done"):
                with self.subTest(status=status, dependency_status=dependency_status):
                    cards = {"T-0001": {**originals["T-0001"], "status": dependency_status,
                                        "evidence": evidence},
                             "T-0002": {**originals["T-0002"], "status": status,
                                        "evidence": evidence}}
                    for card in cards.values():
                        agentspec.validate_task_card(card)
                    before = json.dumps(cards, sort_keys=True)
                    if dependency_status == "done":
                        self.assertIsNone(agentspec.validate_task_dependencies(cards))
                    else:
                        with self.assertRaisesRegex(ValueError, "unfinished dependency for task: T-0002 -> T-0001"):
                            agentspec.validate_task_dependencies(cards)
                    self.assertEqual(json.dumps(cards, sort_keys=True), before)
        self.assertEqual(self.snapshot(), before_files)

    def test_missing_dependency_is_rejected_without_creating_or_repairing_cards(self):
        self.start_goal()
        self.create_pending_task("T-0001", ("T-9999",))
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "missing dependency for task: T-0001 -> T-9999"):
            agentspec.check_project_snapshot(self.root)
        self.assertEqual(self.snapshot(), before)

        self.create_pending_task("T-9999")
        before = self.snapshot()
        self.assertEqual(agentspec.check_project_snapshot(self.root), {
            "session_count": 0, "task_count": 3, "blackboard_event_count": 2})
        self.assertEqual(self.snapshot(), before)

    def test_acyclic_shared_dependencies_pass_without_requiring_completion(self):
        self.start_goal()
        for task_id, deps in (("T-0001", ("T-0002", "T-0003")),
                              ("T-0002", ("T-0004",)),
                              ("T-0003", ("T-0004",)), ("T-0004", ())):
            self.create_pending_task(task_id, deps)
        before = self.snapshot()
        self.assertEqual(agentspec.check_project_snapshot(self.root), {
            "session_count": 0, "task_count": 5, "blackboard_event_count": 2})
        self.cli_check(0, "5 cards")
        result = self.cli_check(0, '"task_count"', json_output=True)
        self.assertEqual(json.loads(result.stdout)["task_count"], 5)
        self.assertEqual(self.snapshot(), before)

    def test_dependency_cycles_reject_text_and_json_check_without_repair(self):
        self.start_goal()
        cards = {}
        for task_id in ("T-0001", "T-0002", "T-0003"):
            self.create_pending_task(task_id)
            path = self.root / ".agent/tasks" / (task_id + ".json")
            cards[task_id] = (path, json.loads(path.read_text(encoding="utf-8")))
        cases = (
            ({"T-0001": ["T-0001"]}, "T-0001 -> T-0001"),
            ({"T-0001": ["T-0002"], "T-0002": ["T-0001"]},
             "T-0001 -> T-0002 -> T-0001"),
            ({"T-0001": ["T-0002"], "T-0002": ["T-0003"], "T-0003": ["T-0001"]},
             "T-0001 -> T-0002 -> T-0003 -> T-0001"),
            ({"T-0002": ["T-0003"], "T-0003": ["T-0002"]},
             "T-0002 -> T-0003 -> T-0002"),
        )
        for dependencies, cycle in cases:
            with self.subTest(cycle=cycle):
                for task_id, (path, original) in cards.items():
                    card = {**original, "deps": dependencies.get(task_id, [])}
                    agentspec.validate_task_card(card)
                    path.write_text(json.dumps(card, ensure_ascii=False) + "\n", encoding="utf-8")
                before = self.snapshot()
                message = "task dependency cycle: " + cycle
                with self.assertRaisesRegex(ValueError, message):
                    agentspec.check_project_snapshot(self.root)
                self.cli_check(1, message)
                self.cli_check(1, message, json_output=True)
                self.assertEqual(self.snapshot(), before)

    def test_dependency_chain_beyond_recursion_limit_and_tail_cycle_are_read_only(self):
        length = max(1500, sys.getrecursionlimit() + 100)
        if length > 9999:
            self.skipTest("four-digit task IDs cannot exceed this interpreter's recursion limit")
        self.start_goal()
        self.create_pending_task("T-0001")
        task_dir = self.root / ".agent/tasks"
        template = json.loads((task_dir / "T-0001.json").read_text(encoding="utf-8"))
        cards = {"G-0001": json.loads((task_dir / "G-0001.json").read_text(encoding="utf-8"))}
        for index in range(1, length + 1):
            task_id = f"T-{index:04d}"
            cards[task_id] = {**template, "id": task_id,
                              "deps": [f"T-{index + 1:04d}"] if index < length else []}
            agentspec.validate_task_card(cards[task_id])
        self.assertGreater(length, sys.getrecursionlimit())
        before_files = self.snapshot()
        tail, previous = f"T-{length:04d}", f"T-{length - 1:04d}"
        for cyclic in (False, True):
            with self.subTest(cyclic=cyclic, chain_length=length):
                if cyclic:
                    cards[tail]["deps"] = [previous]
                    agentspec.validate_task_card(cards[tail])
                before_input = json.dumps(cards, sort_keys=True)
                with patch.object(Path, "open") as file_open, \
                        patch.object(agentspec.os, "open") as fd_open, \
                        patch.object(agentspec, "project_lock") as lock:
                    if cyclic:
                        with self.assertRaises(ValueError) as caught:
                            agentspec.validate_task_dependencies(cards)
                        self.assertEqual(str(caught.exception),
                                         f"task dependency cycle: {previous} -> {tail} -> {previous}")
                    else:
                        self.assertIsNone(agentspec.validate_task_dependencies(cards))
                    file_open.assert_not_called()
                    fd_open.assert_not_called()
                    lock.assert_not_called()
                self.assertEqual(json.dumps(cards, sort_keys=True), before_input)
                self.assertEqual(self.snapshot(), before_files)

    def test_custom_entry_references_are_checked_without_rewriting_text(self):
        for filename in ("AGENTS.md", "CLAUDE.md"):
            (self.root / filename).write_text(
                "# 项目说明\n请遵循 [.agent/spec.md](.agent/spec.md)。\n保留自定义内容。\n",
                encoding="utf-8")
        before = self.snapshot()
        self.assertEqual(agentspec.check_project_snapshot(self.root), {
            "session_count": 0, "task_count": 0, "blackboard_event_count": 0})
        self.assertEqual(self.snapshot(), before)

    def test_invalid_entry_text_is_rejected_without_repair(self):
        cases = ((b"project notes only\n", "must reference .agent/spec.md"),
                 (b"", "must reference .agent/spec.md"), (b"\xff", "invalid entry file"))
        for filename in ("AGENTS.md", "CLAUDE.md"):
            path = self.root / filename
            original = path.read_bytes()
            for content, message in cases:
                with self.subTest(entry=filename, content=content):
                    path.write_bytes(content)
                    before = self.snapshot()
                    with self.assertRaisesRegex(ValueError, message) as caught:
                        agentspec.check_project_snapshot(self.root)
                    self.assertIn(filename, str(caught.exception))
                    self.assertEqual(self.snapshot(), before)
                    path.write_bytes(original)

    def test_project_spec_requires_readable_utf8_without_rewriting_content(self):
        spec = self.root / ".agent/spec.md"
        spec.write_text("# 项目规范\n主会话负责分派，二级会话处理原子任务。\n", encoding="utf-8")
        before = self.snapshot()
        self.assertEqual(agentspec.check_project_snapshot(self.root), {
            "session_count": 0, "task_count": 0, "blackboard_event_count": 0})
        self.assertEqual(self.snapshot(), before)

        spec.write_bytes(b"\xff")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "invalid project spec .agent/spec.md"):
            agentspec.check_project_snapshot(self.root)
        self.assertEqual(self.snapshot(), before)

    def test_missing_or_special_project_documents_are_rejected_without_replacement(self):
        kinds = ("missing", "directory", "symlink")
        if hasattr(os, "mkfifo"):
            kinds += ("fifo",)
        documents = (("AGENTS.md", "invalid entry file AGENTS.md"),
                     ("CLAUDE.md", "invalid entry file CLAUDE.md"),
                     (".agent/spec.md", "invalid project spec .agent/spec.md"))
        for filename, message in documents:
            for kind in kinds:
                with self.subTest(entry=filename, kind=kind):
                    with tempfile.TemporaryDirectory(dir=self.root) as directory:
                        root = Path(directory)
                        agentspec.init_project(root)
                        path = root / filename
                        saved = path.with_name(path.name + ".saved")
                        path.rename(saved)
                        if kind == "directory":
                            path.mkdir()
                        elif kind == "symlink":
                            path.symlink_to(saved.name)
                        elif kind == "fifo":
                            os.mkfifo(path)
                        before = self.snapshot(root)
                        with self.assertRaisesRegex(ValueError, message):
                            agentspec.check_project_snapshot(root)
                        self.assertEqual(self.snapshot(root), before)
                        if kind == "missing":
                            self.assertFalse(path.exists())
                        elif kind == "directory":
                            self.assertTrue(path.is_dir())
                        elif kind == "symlink":
                            self.assertTrue(path.is_symlink())
                        else:
                            self.assertTrue(stat.S_ISFIFO(path.lstat().st_mode))

    def test_cli_check_empty_and_stopped_project_without_writes(self):
        self.cli_check(0, "Project check passed (0 sessions, 0 cards, 0 events)")
        agentspec.register_session(self.root, "主会话", None, "目标", ".")
        self.start_goal()
        agentspec.set_project_stopped(self.root, True, "排查")
        self.cli_check(0, "Project check passed (1 sessions, 1 cards, 3 events)")

    def test_cli_check_json_reports_empty_and_stopped_snapshot_counts(self):
        result = self.cli_check(0, '"session_count"', json_output=True)
        self.assertEqual(json.loads(result.stdout), {
            "session_count": 0, "task_count": 0, "blackboard_event_count": 0})
        agentspec.register_session(self.root, "主会话", None, "目标", ".")
        self.start_goal()
        agentspec.set_project_stopped(self.root, True, "排查")
        result = self.cli_check(0, '"session_count"', json_output=True)
        counts = json.loads(result.stdout)
        self.assertEqual(counts, {
            "session_count": 1, "task_count": 1, "blackboard_event_count": 3})
        self.assertTrue(all(type(value) is int for value in counts.values()))

    def test_cli_check_rejects_missing_entry_or_dependency_without_success_output(self):
        self.start_goal()
        entry = self.root / "AGENTS.md"
        entry.rename(self.root / "AGENTS.saved")
        self.cli_check(1, "invalid entry file AGENTS.md")
        self.cli_check(1, "invalid entry file AGENTS.md", json_output=True)
        (self.root / "AGENTS.saved").rename(entry)
        self.create_pending_task("T-0001", ("T-9999",))
        self.cli_check(1, "missing dependency for task: T-0001 -> T-9999")
        self.cli_check(1, "missing dependency for task: T-0001 -> T-9999", json_output=True)

    def test_cli_check_uninitialized_project_does_not_create_layout(self):
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            root = Path(directory)
            self.cli_check(1, "cannot open project lock directory", root)
            self.cli_check(1, "cannot open project lock directory", root, json_output=True)
            self.assertEqual(list(root.iterdir()), [])

    def test_invalid_session_task_or_blackboard_fails_without_repair(self):
        agentspec.register_session(self.root, "主会话", None, "目标", ".")
        self.start_goal()
        agent = self.root / ".agent"
        sessions = agent / "sessions.json"
        card = agent / "tasks/G-0001.json"
        head = agent / "blackboard.head"
        store = json.loads(sessions.read_text(encoding="utf-8"))
        store["sessions"]["主会话"]["goal"] = "不同目标"
        task = json.loads(card.read_text(encoding="utf-8"))
        task["status"] = "review"
        cases = ((sessions, json.dumps(store), "register event differs from session"),
                 (card, json.dumps(task), "task status does not match events"),
                 (head, "f" * 64 + "\n", "blackboard head does not match chain"))
        for path, content, message in cases:
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_text(content, encoding="utf-8")
                before = self.snapshot()
                with self.assertRaisesRegex(ValueError, message):
                    agentspec.check_project_snapshot(self.root)
                self.assertEqual(self.snapshot(), before)
                self.cli_check(1, message)
                self.cli_check(1, message, json_output=True)
                path.write_bytes(original)


if __name__ == "__main__":
    unittest.main()
