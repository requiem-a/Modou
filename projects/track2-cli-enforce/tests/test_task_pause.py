import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agentspec import resume_task


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
OWNER = "二级-开发-01"


class TaskPauseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "T-0001", "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--acceptance", "test")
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
                    evidence=[{"acceptance": "test", "command": "test",
                               "exit_code": 0, "result": "OK"}])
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

    def test_resume_note_missing_empty_or_wrong_type_rejected(self):
        self.assertEqual(self.action("pause", "--reason", "pause").returncode, 0)
        before = self.path.read_bytes()
        self.assertEqual(self.action("resume").returncode, 2)
        for note in ("", " \n"):
            result = self.action("resume", "--note", note)
            self.assertEqual(result.returncode, 1)
            self.assertIn("resume note", result.stderr)
        for note in (None, False, 0, [], {}):
            with self.subTest(note=note), self.assertRaisesRegex(ValueError, "resume note"):
                resume_task(self.root, "T-0001", OWNER, note)
        self.assertEqual(self.path.read_bytes(), before)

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
