import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class AssessCliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "existing.txt").write_bytes(b"preserve me")
        (self.root / ".agent").mkdir()
        self.config_path = self.root / ".agent/authorization.json"
        self.config_path.write_text('{"mode":"observe","rules":[]}\n')

    def run_cli(self, *args):
        return self.run_cli_at(self.root, *args)

    def run_cli_at(self, project, *args):
        before = {p.relative_to(project): p.read_bytes()
                  for p in project.rglob("*") if p.is_file()}
        result = subprocess.run(
            [sys.executable, "-B", str(CLI), "assess", *args],
            cwd=project, text=True, capture_output=True, check=False, timeout=5)
        after = {p.relative_to(project): p.read_bytes()
                 for p in project.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        return result

    def test_default_observe_cannot_open_execution_gate(self):
        for args, expected in (((), "reject"), (("--trigger-kind", "issue"), "reject")):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 3)
                self.assertEqual(result.stdout.strip(), expected)
                self.assertEqual(result.stderr, "")

    def test_accept_and_reject_decisions_have_distinct_exit_codes(self):
        self.config_path.write_text(json.dumps({
            "mode": "off", "rules": [{"trigger_kind": "issue"}]}))
        result = self.run_cli("--trigger-kind", "issue")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(result.stdout.strip(), "reject")

    def test_json_has_typed_decision_and_execution_gate(self):
        cases = (("observe", [], "issue", "reject", False),
                 ("observe", ["issue"], "issue", "would-accept", False),
                 ("auto", ["issue"], "issue", "accept", True),
                 ("off", ["issue"], "issue", "reject", False))
        for mode, rules, trigger, decision, allowed in cases:
            with self.subTest(mode=mode, rules=rules):
                self.config_path.write_text(json.dumps({
                    "mode": mode, "rules": [{"trigger_kind": x} for x in rules]}))
                result = self.run_cli("--trigger-kind", trigger, "--json")
                self.assertEqual(json.loads(result.stdout), {
                    "mode": mode, "decision": decision, "execution_allowed": allowed})
                self.assertEqual(result.returncode, 0 if allowed else 3)

    def test_invalid_arguments_cannot_open_gate(self):
        for args in (("--mode", "AUTO"), ("--trigger-kind",), ("--unknown",),
                     ("--explicit-instruction=true",)):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn("error:", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_invalid_policy_fails_closed(self):
        for raw in ("{broken", '{"mode":"auto","rules":["issue"]}',
                    '{"mode":"auto","rules":[{"trigger_kind":"issue","accept":true}]}'):
            with self.subTest(raw=raw):
                self.config_path.write_text(raw)
                result = self.run_cli("--trigger-kind", "issue", "--json")
                self.assertEqual(result.returncode, 1)
                self.assertIn("error:", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_rule_flag_removed(self):
        result = self.run_cli("--rule-matched")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unrecognized arguments", result.stderr)

    def test_cli_cannot_self_assert_an_explicit_instruction(self):
        for args in (("--explicit-instruction",), ("--explicit-instruction=true",)):
            with self.subTest(args=args):
                result = self.run_cli("--json", *args)
                self.assertEqual(result.returncode, 2)
                self.assertIn("unrecognized arguments", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_duplicate_policy_fields_cannot_enable_execution(self):
        policies = (
            '{"mode":"observe","mode":"auto","rules":[{"trigger_kind":"issue"}]}',
            '{"mode":"auto","rules":[],"rules":[{"trigger_kind":"issue"}]}',
            '{"mode":"auto","rules":[{"trigger_kind":"ci","trigger_kind":"issue"}]}',
            r'{"mode":"observe","m\u006fde":"auto","rules":[{"trigger_kind":"issue"}]}',
            '{"mode":"auto","mode":"auto","rules":[{"trigger_kind":"issue"}]}',
        )
        for raw in policies:
            with self.subTest(raw=raw):
                self.config_path.write_text(raw, encoding="utf-8")
                result = self.run_cli("--trigger-kind", "issue", "--json")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("duplicate authorization field:", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_repeated_values_in_separate_rules_are_valid(self):
        self.config_path.write_text(json.dumps({
            "mode": "auto", "rules": [{"trigger_kind": "issue"},
                                       {"trigger_kind": "issue"},
                                       {"trigger_kind": "定时"}]}), encoding="utf-8")
        result = self.run_cli("--trigger-kind", "定时", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "mode": "auto", "decision": "accept", "execution_allowed": True})

    def test_symlinked_policy_is_rejected(self):
        alias = self.root / ".agent/saved.json"
        self.config_path.rename(alias)
        self.config_path.symlink_to(alias.name)
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("regular file", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)

    def test_fifo_policy_is_rejected_without_blocking(self):
        self.config_path.rename(self.root / ".agent/saved.json")
        os.mkfifo(self.config_path)
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("regular file", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)

    def test_symlinked_agent_directory_is_rejected(self):
        project = self.root / "alternate-project"
        project.mkdir()
        (project / ".agent").symlink_to(self.root / ".agent", target_is_directory=True)
        result = self.run_cli_at(project, "--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertIn("real directory", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
