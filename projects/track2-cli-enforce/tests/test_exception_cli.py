import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from agentspec import check_exceptions, read_exception_store


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class ExceptionCliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        result = self.cli("init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.path = self.root / ".agent/exceptions.json"

    def cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=cwd or self.root,
                              text=True, capture_output=True, check=False, timeout=10)

    def record_args(self, *, reason="controlled fallback", approver="release manager", expiry=None):
        expiry = expiry or datetime.now(timezone.utc).date().isoformat()
        return ("exception", "register", "--reason", reason, "--approved-by", approver,
                "--expires-on", expiry)

    def test_registration_is_atomic_metadata_and_check_accepts_current_date(self):
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()
                  and p.name != "exceptions.json" and p.name != ".agentspec.lock"}
        result = self.cli(*self.record_args())
        self.assertEqual(result.returncode, 0, result.stderr)
        store = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(len(store["exceptions"]), 1)
        self.assertEqual(set(store["exceptions"][0]), {"reason", "approved_by", "expires_on"})
        self.assertEqual(result.stdout.strip(), "Registered exception in .agent/exceptions.json")
        checked = self.cli("exception", "check")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        after = {p.relative_to(self.root): p.read_bytes()
                 for p in self.root.rglob("*") if p.is_file()
                 and p.name != "exceptions.json" and p.name != ".agentspec.lock"}
        self.assertEqual(before, after)

    def test_expired_registration_rejected_and_existing_expiry_fails_check(self):
        expired = "2000-01-01"
        result = self.cli(*self.record_args(expiry=expired))
        self.assertEqual(result.returncode, 1)
        self.assertIn("expired", result.stderr)
        self.assertEqual(json.loads(self.path.read_text()), {"exceptions": []})
        self.path.write_text(json.dumps({"exceptions": [{
            "reason": "old exception", "approved_by": "person", "expires_on": expired}]}))
        checked = self.cli("exception", "check")
        self.assertEqual(checked.returncode, 1)
        self.assertIn("expired exceptions", checked.stderr)
        self.assertIn("old exception", checked.stderr)

    def test_missing_project_lock_is_not_created_by_exception_check(self):
        lock = self.root / ".agent/.agentspec.lock"
        backup = lock.with_name(".agentspec.lock.backup")
        lock.rename(backup)
        result = self.cli("exception", "check")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot open project lock", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(lock.exists())
        self.assertTrue(backup.exists())

    def test_missing_empty_or_invalid_cli_fields_are_rejected(self):
        for args in (("exception", "register"),
                     self.record_args(reason=" "),
                     self.record_args(approver="\n"),
                     self.record_args(expiry="2026-02-30")):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.path.read_text().strip() == "")
        self.assertEqual(json.loads(self.path.read_text()), {"exceptions": []})

    def test_malformed_or_linked_store_fails_closed_for_register_and_check(self):
        for raw in ('{"exceptions":[],"exceptions":[]}', '{broken',
                    '{"exceptions":[{"reason":"x","approved_by":"p","expires_on":"2026-02-30"}]}'):
            self.path.write_text(raw)
            before = self.path.read_bytes()
            for command in (("exception", "check"), self.record_args()):
                result = self.cli(*command)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(self.path.read_bytes(), before)
        self.path.rename(self.root / ".agent/exceptions-backup.json")
        self.path.symlink_to("control.json")
        for command in (("exception", "check"), self.record_args()):
            result = self.cli(*command)
            self.assertEqual(result.returncode, 1)
            self.assertIn("regular file", result.stderr)

    def test_concurrent_registration_preserves_both_records(self):
        command_a = [sys.executable, "-B", str(CLI), *self.record_args(reason="A")]
        command_b = [sys.executable, "-B", str(CLI), *self.record_args(reason="B")]
        procs = [subprocess.Popen(command, cwd=self.root, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for command in (command_a, command_b)]
        outputs = [p.communicate(timeout=10) for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0], outputs)
        store = json.loads(self.path.read_text())
        self.assertEqual({r["reason"] for r in store["exceptions"]}, {"A", "B"})

    def test_check_uses_one_utc_day_snapshot_even_if_read_crosses_midnight(self):
        self.path.write_text(json.dumps({"exceptions": [{
            "reason": "midnight boundary", "approved_by": "reviewer",
            "expires_on": "2026-12-16"}]}))
        with patch("agentspec.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 16, 23, 59, 59,
                                             tzinfo=timezone.utc)
            def read_after_midnight(agent_dir):
                clock.now.return_value = datetime(2026, 12, 17, tzinfo=timezone.utc)
                return read_exception_store(agent_dir)
            with patch("agentspec.read_exception_store", side_effect=read_after_midnight):
                self.assertEqual(check_exceptions(self.root), 1)
            clock.now.assert_called_once_with(timezone.utc)

    def test_expired_check_remains_read_only_and_rejects_invalid_date_argument(self):
        self.path.write_text(json.dumps({"exceptions": [{
            "reason": "expired", "approved_by": "reviewer", "expires_on": "2026-12-16"}]}))
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "expired exceptions"):
            check_exceptions(self.root, today=datetime(2026, 12, 17).date())
        for today in (False, "2026-12-17", datetime(2026, 12, 17)):
            with self.subTest(today=today), self.assertRaisesRegex(ValueError, "today"):
                check_exceptions(self.root, today=today)
        self.assertEqual(self.path.read_bytes(), before)

    def test_stopped_project_rejects_exception_registration_without_writes(self):
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        before = self.path.read_bytes()
        control_before = (self.root / ".agent/control.json").read_bytes()
        result = self.cli(*self.record_args())
        self.assertEqual(result.returncode, 1)
        self.assertIn("project is stopped", result.stderr)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual((self.root / ".agent/control.json").read_bytes(), control_before)

    def test_exception_check_remains_readable_while_stopped(self):
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("exception", "check").returncode, 0)


if __name__ == "__main__":
    unittest.main()
