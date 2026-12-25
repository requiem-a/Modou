import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from gate import check_verification


class FailureEvidenceTests(unittest.TestCase):
    def row(self, **changes):
        return dict({"cmd": "python3 -m unittest",
                     "exit": 1, "output_tail": ""}, **changes)

    def check(self, *, acceptance=None, **options):
        defaults = {"review_approved": lambda event: False, "owner": "二级-开发-01"}
        defaults.update(options)
        acceptance = acceptance or [{"cmd": "python3 -m unittest"}]
        evidence = [{"cmd": item["cmd"], "exit": item.get("expect_exit", 0),
                     "output_tail": item.get("expect_contains", "")} for item in acceptance]
        return check_verification("T-0001", acceptance, evidence, [{
            "ts": "2026-12-16T12:00:00Z", "session": "一级-审查", "task": "T-0001",
            "type": "review", "msg": "review"}], **defaults)

    def test_real_failure_record_yields_reproducible_rejection(self):
        argv = [sys.executable, "-B", "-c", "raise SystemExit(7)"]
        code = subprocess.run(argv, timeout=5, check=False).returncode
        evidence = [self.row(cmd=shlex.join(argv), exit=code)]
        result = self.check(acceptance=[{"cmd": evidence[0]["cmd"]}],
                            review_failure_evidence=lambda event: evidence)
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "review_rejected")
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_missing_or_bad_adapter_cannot_authorize_return(self):
        self.assertEqual(self.check()["reasons"][0]["code"], "missing_review_failure_evidence")
        for payload in (None, [], {}, [None], [self.row(cmd=" ")],
                        [self.row(exit=0)], [self.row(exit=True)],
                        [self.row(exit="1")], [self.row(acceptance_index=True)],
                        [self.row(acceptance_index=1)], [self.row(), self.row(exit=0)]):
            with self.subTest(payload=payload), patch("gate.subprocess.run") as runner:
                result = self.check(review_failure_evidence=lambda event: payload, rerun=True)
                self.assertEqual(result["reasons"][0]["code"], "invalid_review_failure_evidence")
                runner.assert_not_called()
        result = self.check(review_failure_evidence=Mock(side_effect=ValueError("broken")))
        self.assertEqual(result["reasons"][0]["code"], "invalid_review_failure_evidence")

    def test_approval_does_not_require_failure_and_self_review_skips_adapter(self):
        adapter = Mock(side_effect=AssertionError("must not call"))
        self.assertTrue(self.check(review_approved=lambda event: True,
                                   review_failure_evidence=adapter)["passed"])
        result = self.check(owner="一级-审查", review_failure_evidence=adapter)
        self.assertEqual(result["reasons"][0]["code"], "self_review")
        adapter.assert_not_called()

    def test_recorded_failure_is_opt_in_and_rejection_stays_failed(self):
        argv = [sys.executable, "-B", "-c", "raise SystemExit(8)"]
        row = self.row(cmd=shlex.join(argv), exit=7)
        evidence = lambda event: [row]
        with patch("gate.subprocess.run") as runner:
            default = self.check(acceptance=[{"cmd": row["cmd"]}], review_failure_evidence=evidence)
            runner.assert_not_called()
        self.assertEqual(default["reasons"][0]["code"], "review_rejected")
        self.assertIn("recorded", default["reasons"][0]["message"])
        self.assertNotIn("review_failure_reruns", default)

        replayed = self.check(acceptance=[{"cmd": row["cmd"]}], review_failure_evidence=evidence,
                              rerun_review_failures=True,
                              cwd=Path(__file__).resolve().parents[1])
        self.assertFalse(replayed["passed"])
        self.assertEqual([item["code"] for item in replayed["reasons"]],
                         ["review_rejected"])
        run = replayed["review_failure_reruns"][0]
        self.assertEqual(run["exit_code"], 8)
        self.assertTrue(run["reproduced"])
        self.assertFalse(run["matches_recorded_exit_code"])

    def test_successful_reproduction_is_distinguished_and_never_approves(self):
        argv = [sys.executable, "-B", "-c", "pass"]
        replayed = self.check(
            acceptance=[{"cmd": shlex.join(argv)}], review_failure_evidence=lambda event: [
                self.row(cmd=shlex.join(argv), exit=3)],
            rerun_review_failures=True, cwd=Path(__file__).resolve().parents[1])
        self.assertFalse(replayed["passed"])
        self.assertEqual([item["code"] for item in replayed["reasons"]],
                         ["review_rejected", "review_failure_not_reproduced"])
        self.assertFalse(replayed["review_failure_reruns"][0]["reproduced"])
        self.assertEqual(replayed["review_failure_reruns"][0]["exit_code"], 0)

    def test_failure_replay_preflights_commands_and_validates_opt_in(self):
        with patch("gate.subprocess.run") as runner:
            result = self.check(acceptance=[{"cmd": "unterminated '"}],
                review_failure_evidence=lambda event: [
                self.row(cmd="unterminated '")],
                rerun_review_failures=True, cwd=Path(__file__).resolve().parents[1])
            runner.assert_not_called()
        self.assertEqual(result["reasons"][-1]["code"], "invalid_rerun_command")

        result = self.check(
            review_failure_evidence=lambda event: [self.row()],
            rerun_review_failures=True)
        self.assertEqual(result["reasons"][-1]["code"], "invalid_cwd")
        for value in (1, None, "yes"):
            result = self.check(rerun_review_failures=value)
            self.assertEqual(result["reasons"][0]["code"],
                             "invalid_rerun_review_failures")

    def test_interrupted_replay_is_inconclusive_and_stops_batch(self):
        root = Path(__file__).resolve().parents[1]
        cases = [
            ([sys.executable, "-B", "-c", "import time; time.sleep(5)"],
             "review_failure_rerun_timeout"),
            ([str(root / "__missing_review_executable__")],
             "review_failure_rerun_start_failed"),
        ]
        for argv, code in cases:
            with self.subTest(code=code), patch(
                    "gate.subprocess.run", wraps=subprocess.run) as runner:
                rows = [self.row(cmd=shlex.join(argv), exit=7), self.row()]
                result = self.check(
                    acceptance=[{"cmd": row["cmd"]} for row in rows],
                    review_failure_evidence=lambda event: rows,
                    rerun_review_failures=True, cwd=root, timeout_seconds=0.1)
                runner.assert_called_once()
                self.assertFalse(runner.call_args.kwargs["shell"])
                self.assertEqual(runner.call_args.kwargs["cwd"], root)
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][-1]["code"], code)
                self.assertEqual(len(result["review_failure_reruns"]), 1)
                run = result["review_failure_reruns"][0]
                self.assertEqual(run["recorded_exit_code"], 7)
                self.assertIsNone(run["exit_code"])
                self.assertIsNone(run["reproduced"])
                self.assertIsNone(run["matches_recorded_exit_code"])
                self.assertEqual(json.loads(json.dumps(result)), result)

    def test_late_invalid_command_prevents_entire_failure_batch(self):
        root = Path(__file__).resolve().parents[1]
        for command in ("unterminated '", "''", "bad\0argv"):
            with self.subTest(command=command), patch("gate.subprocess.run") as runner:
                result = self.check(
                    acceptance=[{"cmd": "python3 -m unittest"}, {"cmd": command}],
                    review_failure_evidence=lambda event: [
                        self.row(), self.row(cmd=command)],
                    rerun_review_failures=True, cwd=root)
                runner.assert_not_called()
                self.assertEqual(result["review_failure_reruns"], [])
                self.assertEqual(result["reasons"][-1]["code"], "invalid_rerun_command")
                self.assertEqual(result["reasons"][-1]["evidence_index"], 1)

    def test_failure_opt_in_never_bypasses_review_guards(self):
        for options in ({"owner": "一级-审查"},
                        {"review_approved": lambda event: True},
                        {"owner": None}):
            with self.subTest(options=options), patch("gate.subprocess.run") as runner:
                adapter = Mock(return_value=[self.row()])
                result = self.check(
                    review_failure_evidence=adapter, rerun_review_failures=True,
                    cwd=Path(__file__).resolve().parents[1], **options)
                adapter.assert_not_called()
                runner.assert_not_called()
                self.assertNotIn("review_failure_reruns", result)

    def test_zero_exit_output_failure_is_reproduced_against_predicate(self):
        command = shlex.join([sys.executable, "-B", "-c", "print('ACTUAL')"])
        predicate = {"cmd": command, "expect_contains": "REQUIRED"}
        result = self.check(
            acceptance=[predicate], review_failure_evidence=lambda event: [
                self.row(cmd=command, exit=0, output_tail="ACTUAL\n")],
            rerun_review_failures=True, cwd=Path(__file__).resolve().parents[1])
        self.assertFalse(result["passed"])
        self.assertEqual([item["code"] for item in result["reasons"]], ["review_rejected"])
        run = result["review_failure_reruns"][0]
        self.assertTrue(run["reproduced"])
        self.assertEqual(run["exit_code"], 0)
        self.assertIn("ACTUAL", run["output_tail"])
        self.assertTrue(run["matches_recorded_exit_code"])

    def test_expected_nonzero_exit_is_not_failure_and_unrelated_commands_reject(self):
        predicate = {"cmd": "check", "expect_exit": 7}
        invalid = [
            [self.row(cmd="check", exit=7)],
            [self.row(cmd="unrelated", exit=8)],
            [self.row(cmd="check", exit=8), self.row(cmd="check", exit=9)],
            [{"acceptance_index": 0, "command": "check", "exit_code": 8}],
            [self.row(cmd="check", exit=8, output_tail=None)],
        ]
        for rows in invalid:
            with self.subTest(rows=rows), patch("gate.subprocess.run") as runner:
                result = self.check(
                    acceptance=[predicate], review_failure_evidence=lambda event: rows,
                    rerun_review_failures=True, cwd=Path(__file__).resolve().parents[1])
                self.assertEqual(result["reasons"][-1]["code"],
                                 "invalid_review_failure_evidence")
                runner.assert_not_called()
        result = self.check(
            acceptance=[predicate], review_failure_evidence=lambda event: [
                self.row(cmd="check", exit=0)])
        self.assertEqual(result["reasons"][-1]["code"], "review_rejected")
