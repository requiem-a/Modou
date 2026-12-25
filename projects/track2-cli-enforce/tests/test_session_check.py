import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec
from agentspec import init_project, register_session


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class SessionCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)

    def check(self, code, message, root=None):
        root = self.root if root is None else root
        before = {p.relative_to(root): p.read_bytes()
                  for p in root.rglob("*") if p.is_file()}
        result = subprocess.run([sys.executable, "-B", str(CLI), "session", "check"],
                                cwd=root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn(message, result.stderr if code else result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        if code:
            self.assertEqual(result.stdout, "")
        self.assertEqual({p.relative_to(root): p.read_bytes()
                          for p in root.rglob("*") if p.is_file()}, before)

    def test_snapshot_consistency_validator_uses_only_unchanged_inputs(self):
        register_session(self.root, "主会话", None, "目标", ".")
        with agentspec.project_lock(self.root / ".agent", create=False):
            sessions = agentspec.load_sessions_store(self.root)["sessions"]
            events, _ = agentspec.load_blackboard_locked(self.root)
            mismatch = {**sessions, "主会话": {**sessions["主会话"], "goal": "不同目标"}}
            before = json.dumps([sessions, mismatch, events], sort_keys=True)
            with patch.object(agentspec, "project_lock") as lock:
                with patch.object(Path, "open") as file_open, patch.object(agentspec.os, "open") as fd_open:
                    self.assertIsNone(agentspec.validate_session_event_consistency(sessions, events))
                    with self.assertRaisesRegex(ValueError, "register event differs from session"):
                        agentspec.validate_session_event_consistency(mismatch, events)
                    file_open.assert_not_called()
                    fd_open.assert_not_called()
                lock.assert_not_called()
            self.assertEqual(json.dumps([sessions, mismatch, events], sort_keys=True), before)

    def test_empty_and_complete_sessions_check_read_only_while_stopped(self):
        self.check(0, "Session check passed (0 sessions)")
        (self.root / "dev/worker").mkdir(parents=True)
        register_session(self.root, "主会话", None, "目标", ".")
        register_session(self.root, "一级-开发", "主会话", "领域目标", "dev")
        register_session(self.root, "二级-开发-01", "一级-开发", "原子任务", "dev/worker")
        (self.root / ".agent/control.json").write_text(
            '{"stopped":true,"reason":"incident"}', encoding="utf-8")
        self.check(0, "Session check passed (3 sessions)")

    def test_empty_sessions_allow_note_and_task_events_but_reject_partial_history(self):
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        sessions = self.root / ".agent/sessions.json"
        original_sessions = sessions.read_bytes()
        timestamp = "2026-12-16T10:00:00Z"
        event = {"ts": timestamp, "session": "主会话", "type": "note", "task": None,
                 "msg": "准备执行流水线", "prev_hash": agentspec.GENESIS_HASH}
        event["hash"] = agentspec.blackboard_event_hash(event)
        board.write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")
        head.write_text(event["hash"] + "\n", encoding="utf-8")
        self.check(0, "Session check passed (0 sessions)")

        agentspec.create_task_card(self.root, {
            "id": "G-0001", "title": "自动化目标", "level": 0, "domain": "开发",
            "owner": "主会话", "parent": None, "deps": [], "status": "pending",
            "acceptance": [{"cmd": "test"}], "created_at": timestamp,
            "auth": {"mode": "off", "rule_id": "explicit", "approved_by": "青木"}})
        agentspec.claim_task(self.root, "G-0001", "主会话")
        agentspec.start_task(self.root, "G-0001", "主会话")
        self.assertEqual(agentspec.check_task_hierarchy(self.root), 1)
        self.check(0, "Session check passed (0 sessions)")
        self.assertEqual(sessions.read_bytes(), original_sessions)

        history = board.read_bytes()
        self.assertTrue(history.endswith(b"\n"))
        board.write_bytes(history[:-1])
        self.check(1, "newline-terminated events")
        self.assertEqual(sessions.read_bytes(), original_sessions)

    def test_corrupt_store_and_missing_parent_fail_without_repair(self):
        register_session(self.root, "主会话", None, "目标", ".")
        path = self.root / ".agent/sessions.json"
        record = json.loads(path.read_text())["sessions"]["主会话"]
        orphan = {"sessions": {"一级-开发": {**record, "parent": "主会话"}}}
        cases = (("{broken", "invalid session store"),
                 ('{"sessions":{},"sessions":{}}', "duplicate authorization field"),
                 (json.dumps(orphan), "missing parent session"))
        for raw, message in cases:
            with self.subTest(raw=raw):
                path.write_text(raw, encoding="utf-8")
                self.check(1, message)


    def test_sessions_and_register_events_must_match_without_repair(self):
        register_session(self.root, "主会话", None, "目标", ".")
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        events = [json.loads(line) for line in board.read_text().splitlines()]
        original_board, original_head = board.read_bytes(), head.read_bytes()
        for event in (events[0],):
            saved = json.loads(event["msg"])["registration"]
            event["msg"] = json.dumps({"registration": {**saved, "goal": "篡改",
                "spec_hash": "0" * 64}}, ensure_ascii=False)
            event["hash"] = agentspec.blackboard_event_hash(event)
            board.write_text(json.dumps(event, ensure_ascii=False) + "\n")
            head.write_text(event["hash"] + "\n")
            self.check(1, "register event differs from session")
        board.write_bytes(original_board)
        head.write_bytes(original_head)
        event = json.loads(board.read_text())
        event["type"] = "note"
        event["hash"] = agentspec.blackboard_event_hash(event)
        board.write_text(json.dumps(event, ensure_ascii=False) + "\n")
        head.write_text(event["hash"] + "\n")
        self.check(1, "missing register event")


    def test_duplicate_and_orphan_register_events_are_rejected_without_repair(self):
        register_session(self.root, "主会话", None, "目标", ".")
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        original = json.loads(board.read_text().splitlines()[0])
        duplicate = {**original, "prev_hash": original["hash"]}
        duplicate["hash"] = agentspec.blackboard_event_hash(duplicate)
        orphan_timestamp = original["ts"]
        orphan = {**duplicate, "ts": orphan_timestamp, "session": "一级-开发",
                  "msg": json.dumps({"registration": {"parent": "主会话", "goal": "孤儿",
                  "dir": ".", "registered_at": orphan_timestamp,
                  "spec_hash": "0" * 64}}, ensure_ascii=False)}
        orphan["hash"] = agentspec.blackboard_event_hash(orphan)
        for event, message in ((duplicate, "duplicate register event"),
                               (orphan, "register event has no session")):
            with self.subTest(message=message):
                board.write_text(json.dumps(original, ensure_ascii=False) + "\n" +
                                 json.dumps(event, ensure_ascii=False) + "\n")
                head.write_text(event["hash"] + "\n")
                self.assertEqual(agentspec.check_blackboard(self.root), 2)
                self.check(1, message)

    def test_register_message_shape_and_timestamp_are_exact(self):
        register_session(self.root, "主会话", None, "目标", ".")
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        original = json.loads(board.read_text().splitlines()[0])
        cases = (
            (lambda event, message: {**message, "extra": True},
             "invalid register event fields"),
            (lambda event, message: {"registration": {**message["registration"], "extra": True}},
             "invalid register event fields"),
            (lambda event, message: {"registration": {key: value for key, value in
                                                    message["registration"].items()
                                                    if key != "registered_at"}},
             "invalid register event fields"),
            (lambda event, message: message, "register event timestamp differs"),
        )
        for mutate, expected in cases:
            with self.subTest(expected=expected):
                event = dict(original)
                message = json.loads(event["msg"])
                event["msg"] = json.dumps(mutate(event, message), ensure_ascii=False)
                if expected == "register event timestamp differs":
                    event["ts"] = "2026-12-20T00:00:01Z"
                event["hash"] = agentspec.blackboard_event_hash(event)
                board.write_text(json.dumps(event, ensure_ascii=False) + "\n")
                head.write_text(event["hash"] + "\n")
                self.check(1, expected)

    def test_uninitialized_or_missing_lock_is_not_created_by_check(self):
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            root = Path(directory)
            self.check(1, "cannot open project lock directory", root)
            self.assertEqual(list(root.iterdir()), [])
        lock = self.root / ".agent/.agentspec.lock"
        lock.rename(self.root / ".agent/saved-lock")
        self.check(1, "cannot open project lock")
        self.assertFalse(lock.exists())
