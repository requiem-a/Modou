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

    def test_assess_does_not_create_missing_project_lock(self):
        lock = self.root / ".agent/.agentspec.lock"
        self.assertFalse(lock.exists())
        result = self.run_cli("--json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout), {
            "mode": "observe", "decision": "reject",
            "execution_allowed": False})
        self.assertEqual(result.stderr, "")
        self.assertFalse(lock.exists())

    def test_assess_uninitialized_project_fails_closed_without_creating_state(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            result = self.run_cli_at(root, "--json")
            self.assertEqual(result.returncode, 3)
            self.assertEqual(json.loads(result.stdout), {
                "mode": "observe", "decision": "reject",
                "execution_allowed": False})
            self.assertEqual(result.stderr, "")
            self.assertFalse((root / ".agent").exists())

    def test_assess_agent_fifo_is_rejected_without_blocking(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            os.mkfifo(root / ".agent")
            result = self.run_cli_at(root, "--json")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("real directory", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_assess_agent_regular_file_is_rejected_without_replacement(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            marker = root / ".agent"
            marker.write_bytes(b"preserve sentinel")
            result = self.run_cli_at(root, "--json")
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn(".agent must be a real directory", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(marker.read_bytes(), b"preserve sentinel")

    def test_assess_control_fifo_is_rejected_without_blocking(self):
        marker = self.root / ".agent/control.json"
        os.mkfifo(marker)
        self.config_path.write_text(json.dumps({
            "mode": "auto", "rules": [{"trigger_kind": "issue"}]
        }))
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("project control marker must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_assess_control_symlink_is_rejected_without_following_target(self):
        marker = self.root / ".agent/control.json"
        marker.symlink_to("authorization.json")
        self.config_path.write_text(json.dumps({
            "mode": "auto", "rules": [{"trigger_kind": "issue"}]
        }))
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("project control marker must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_assess_control_directory_is_rejected_without_replacement(self):
        marker = self.root / ".agent/control.json"
        marker.mkdir()
        result = self.run_cli("--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("project control marker must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(marker.is_dir())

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

    def test_policy_invalid_utf8_fails_closed_without_rewriting_bytes(self):
        invalid = b"{\xff}\n"
        self.config_path.write_bytes(invalid)
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("cannot read authorization config", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.config_path.read_bytes(), invalid)

    def test_policy_directory_is_rejected_without_blocking(self):
        self.config_path.unlink()
        self.config_path.mkdir()
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("authorization config must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(self.config_path.is_dir())

    def test_missing_policy_fails_closed_without_creating_configuration(self):
        self.config_path.unlink()
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 3)
        self.assertEqual(json.loads(result.stdout), {
            "mode": "observe", "decision": "reject",
            "execution_allowed": False})
        self.assertEqual(result.stderr, "")
        self.assertFalse(self.config_path.exists())

    def test_policy_fifo_is_rejected_without_blocking(self):
        self.config_path.unlink()
        os.mkfifo(self.config_path)
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("authorization config must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_policy_symlink_is_rejected_without_following_target(self):
        target = self.config_path.with_name("authorization.backup.json")
        self.config_path.rename(target)
        original = target.read_bytes()
        self.config_path.symlink_to(target.name)
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("authorization config must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(target.read_bytes(), original)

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

    def test_stopped_project_cannot_authorize_matched_triggers(self):
        marker = self.root / ".agent/control.json"
        marker.write_text(json.dumps({"stopped": True, "reason": "incident"}))
        for mode in ("off", "observe", "auto"):
            self.config_path.write_text(json.dumps({
                "mode": mode, "rules": [{"trigger_kind": "issue"}]}))
            for options in ((), ("--json",)):
                with self.subTest(mode=mode, options=options):
                    result = self.run_cli("--trigger-kind", "issue", *options)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("project is stopped: incident", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_invalid_control_marker_cannot_authorize_auto_execution(self):
        self.config_path.write_text(json.dumps({
            "mode": "auto", "rules": [{"trigger_kind": "issue"}]}))
        marker = self.root / ".agent/control.json"
        for raw in ("{broken", '{"stopped":true,"reason":null}',
                    '{"stopped":false,"reason":null,"stopped":true}'):
            marker.write_text(raw)
            with self.subTest(raw=raw):
                result = self.run_cli("--trigger-kind", "issue", "--json")
                self.assertEqual(result.returncode, 1)
                self.assertIn("control marker", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_invalid_utf8_control_marker_cannot_authorize_auto_execution(self):
        self.config_path.write_text(json.dumps({
            "mode": "auto", "rules": [{"trigger_kind": "issue"}]}))
        marker = self.root / ".agent/control.json"
        invalid = b"{\xff}\n"
        marker.write_bytes(invalid)
        result = self.run_cli("--trigger-kind", "issue", "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("invalid project control marker", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(marker.read_bytes(), invalid)

    def test_release_restores_policy_assessment_without_resetting_rules(self):
        self.config_path.write_text(json.dumps({
            "mode": "auto", "rules": [{"trigger_kind": "issue"}]}))
        original_policy = self.config_path.read_bytes()
        for command in (("stop", "--reason", "incident"), ("release",)):
            result = subprocess.run(
                [sys.executable, "-B", str(CLI), "automation", *command],
                cwd=self.root, text=True, capture_output=True, timeout=5, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = self.run_cli("--trigger-kind", "issue", "--json")
            if command[0] == "stop":
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {
                    "mode": "auto", "decision": "accept", "execution_allowed": True})
            self.assertEqual(self.config_path.read_bytes(), original_policy)

    def test_explicit_rule_ids_are_unique_nonempty_strings(self):
        rule = {"trigger_kind": "issue", "rule_id": "rule-1"}
        for rules in ([rule], [rule, {"trigger_kind": "ci", "rule_id": "rule-2"}]):
            self.config_path.write_text(json.dumps({"mode": "auto", "rules": rules}))
            result = self.run_cli("--trigger-kind", "issue")
            self.assertEqual(result.returncode, 0, result.stderr)
        for rules in ([rule, rule], *[[{**rule, "rule_id": value}]
                                     for value in (None, False, 1, [], {}, "", " ")]):
            with self.subTest(rules=rules):
                self.config_path.write_text(json.dumps({"mode": "auto", "rules": rules}))
                result = self.run_cli("--trigger-kind", "issue")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("rule_id", result.stderr)


if __name__ == "__main__":
    unittest.main()
