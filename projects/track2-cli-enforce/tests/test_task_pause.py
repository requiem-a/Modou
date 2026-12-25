import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec

from agentspec import resume_task


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
OWNER = "二级-开发-01"
PREDICATE = {"cmd": "python3 -m unittest", "expect_contains": "OK"}


class TaskPauseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "T-0001", "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--parent", "T-0000",
                          "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.path = self.root / ".agent/tasks/T-0001.json"
        for action in ("claim", "start"):
            self.assertEqual(self.action(action).returncode, 0)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def action(self, action, *args):
        return self.cli("task", action, "T-0001", "--session", OWNER, *args)

    def test_pause_resume_preserves_checkpoint_evidence_and_artifacts(self):
        artifact = self.root / "completed.txt"
        artifact.write_bytes(b"completed work")
        card = json.loads(self.path.read_text())
        card.update(checkpoint={"completed": ["step-1"], "next": "step-2"},
                    acceptance=[PREDICATE],
                    evidence=[{"cmd": PREDICATE["cmd"], "exit": 0, "output_tail": "OK"}])
        self.path.write_text(json.dumps(card))
        result = self.action("pause", "--reason", "等待依赖")
        self.assertEqual(result.returncode, 0, result.stderr)
        paused = json.loads(self.path.read_text())
        self.assertEqual(paused, {**card, "status": "blocked", "block_reason": "等待依赖"})
        result = self.action("resume", "--note", "  继续 step-2  ")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.path.read_text()),
                         {**paused, "status": "doing", "resume_note": "继续 step-2"})
        self.assertEqual(artifact.read_bytes(), b"completed work")
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual(events[-1]["type"], "progress")
        message = json.loads(events[-1]["msg"])
        self.assertEqual((message["action"], message["note"]), ("resumed", "继续 step-2"))

    def test_resume_card_failure_replays_event_and_rejects_changed_note(self):
        self.assertEqual(self.action("pause", "--reason", "pause").returncode, 0)
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                resume_task(self.root, "T-0001", OWNER, "continue")
        self.assertEqual(self.path.read_bytes(), before)
        board = self.root / ".agent/blackboard.jsonl"
        history = board.read_bytes()
        with self.assertRaisesRegex(ValueError, "conflicts"):
            resume_task(self.root, "T-0001", OWNER, "different")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(board.read_bytes(), history)
        resume_task(self.root, "T-0001", OWNER, "continue")
        self.assertEqual(board.read_bytes(), history)
        self.assertEqual(json.loads(self.path.read_text())["resume_note"], "continue")

    def test_resume_head_failure_recovers_only_same_note(self):
        self.assertEqual(self.action("pause", "--reason", "pause").returncode, 0)
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                resume_task(self.root, "T-0001", OWNER, "continue")
        self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "head does not match"):
            resume_task(self.root, "T-0001", OWNER, "different")
        resume_task(self.root, "T-0001", OWNER, "continue")
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        self.assertEqual(json.loads(self.path.read_text())["status"], "doing")

    def test_resume_note_missing_empty_or_wrong_type_rejected(self):
        self.assertEqual(self.action("pause", "--reason", "pause").returncode, 0)
        before = self.path.read_bytes()
        board = self.root / ".agent/blackboard.jsonl"
        history = board.read_bytes()
        self.assertEqual(self.action("resume").returncode, 2)
        for note in ("", " \n"):
            result = self.action("resume", "--note", note)
            self.assertEqual(result.returncode, 1)
            self.assertIn("resume note", result.stderr)
        for note in (None, False, 0, [], {}):
            with self.subTest(note=note), self.assertRaisesRegex(ValueError, "resume note"):
                resume_task(self.root, "T-0001", OWNER, note)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(board.read_bytes(), history)

    def test_pause_wrong_owner_and_empty_reason_do_not_mutate_card(self):
        before = self.path.read_bytes()
        result = self.cli("task", "pause", "T-0001", "--session", "二级-测试-01",
                          "--reason", "pause")
        self.assertEqual(result.returncode, 1)
        self.assertIn("owner", result.stderr)
        self.assertEqual(self.action("pause", "--reason", " ").returncode, 1)
        self.assertEqual(self.path.read_bytes(), before)

    def test_repeated_resume_preserves_original_note_and_state(self):
        self.assertEqual(self.action("pause", "--reason", "pause").returncode, 0)
        self.assertEqual(self.action("resume", "--note", "step-2").returncode, 0)
        before = self.path.read_bytes()
        result = self.action("resume", "--note", "restart everything")
        self.assertEqual(result.returncode, 1)
        self.assertIn("blocked", result.stderr)
        self.assertEqual(self.path.read_bytes(), before)
