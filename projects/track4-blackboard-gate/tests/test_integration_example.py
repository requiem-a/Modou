import json
from pathlib import Path
import tempfile
import unittest

from blackboard import read_events
from examples.verification_flow import run_example


class IntegrationExampleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_real_test_review_observation_and_report_flow(self):
        result = run_example(self.root / "accepted")
        self.assertTrue(result["verification"]["passed"])
        self.assertEqual(result["observation"]["event_count"], 3)
        self.assertEqual(result["observation"]["decisions"], [])
        artifact = Path.cwd() / result["artifact"]["path"]
        self.assertIn("100.0%", artifact.read_text(encoding="utf-8"))
        events = read_events(self.root / "accepted" / "blackboard.jsonl")
        self.assertEqual(json.loads(events[1]["msg"])["exit_code"], 0)
        self.assertEqual(events[-1]["type"], "note")
        self.assertEqual(json.loads(events[-1]["msg"])["source"], "track4-example")
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_rejected_review_preserves_audit_without_export(self):
        directory = self.root / "rejected"
        result = run_example(directory, approved=False)
        self.assertFalse(result["verification"]["passed"])
        self.assertEqual(result["verification"]["reasons"][0]["code"], "review_rejected")
        self.assertIsNone(result["artifact"])
        self.assertFalse((directory / "report.html").exists())
        self.assertEqual(len(read_events(directory / "blackboard.jsonl")), 3)

    def test_repeated_run_and_invalid_approval_do_not_overwrite(self):
        directory = self.root / "existing"
        run_example(directory)
        before = (directory / "blackboard.jsonl").read_bytes()
        with self.assertRaises(FileExistsError):
            run_example(directory)
        self.assertEqual((directory / "blackboard.jsonl").read_bytes(), before)
        with self.assertRaises(ValueError):
            run_example(self.root / "invalid", approved="yes")
        self.assertFalse((self.root / "invalid").exists())
