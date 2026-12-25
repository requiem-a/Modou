from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from gate import check_evidence, check_verification


class EvidenceGateTests(unittest.TestCase):
    def predicate(self, command="python3 -m unittest", **changes):
        return dict({"cmd": command}, **changes)

    def row(self, command="python3 -m unittest", **changes):
        return dict({"cmd": command, "exit": 0, "output_tail": ""}, **changes)

    def test_complete_evidence_passes_without_mutation(self):
        acceptance = [self.predicate("first"), self.predicate("second")]
        evidence = [self.row("first"), self.row("second")]
        before = deepcopy((acceptance, evidence))
        result = check_evidence(acceptance, evidence)
        self.assertEqual(result, {"passed": True, "reasons": []})
        self.assertEqual((acceptance, evidence), before)
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_missing_and_partial_evidence_rejected_per_entry(self):
        acceptance = [self.predicate("first"), self.predicate("second")]
        for evidence, missing in ((None, ["first", "second"]), ([], ["first", "second"]),
                                  ([self.row("first")], ["second"])):
            with self.subTest(evidence=evidence):
                result = check_evidence(acceptance, evidence)
                self.assertFalse(result["passed"])
                self.assertEqual([item["cmd"] for item in result["reasons"]
                                  if item["code"] == "missing_evidence"], missing)

    def test_failed_tests_rejected_even_with_other_passing_evidence(self):
        for code in (1, -9):
            with self.subTest(code=code):
                result = check_evidence([self.predicate()], [self.row(exit=code)])
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], "test_failed")
                self.assertEqual(result["reasons"][0]["evidence_index"], 0)
                self.assertEqual(result["reasons"][0]["exit"], code)

    def test_nonzero_expected_exit_and_required_output_are_supported(self):
        predicate = self.predicate("compile", expect_exit=2, expect_contains="warning")
        self.assertTrue(check_evidence([predicate], [
            self.row("compile", exit=2, output_tail="warning: sample")])["passed"])
        result = check_evidence([predicate], [
            self.row("compile", exit=2, output_tail="clean")])
        self.assertEqual(result["reasons"][0]["code"], "expected_output_missing")
        result = check_evidence([predicate], [
            self.row("compile", exit=0, output_tail="warning")])
        self.assertEqual(result["reasons"][0]["code"], "test_failed")

    def test_bad_evidence_cannot_be_hidden_by_complete_coverage(self):
        invalid = [None, [], {}, self.row(cmd=" "), self.row(cmd=[]),
                   {"cmd": "python3 -m unittest", "exit": 0},
                   self.row(output_tail=1)]
        invalid += [self.row(exit=code) for code in (None, False, True, 0.0, "0")]
        for row in invalid:
            with self.subTest(row=row):
                result = check_evidence([self.predicate()], [row])
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["evidence_index"], 0)
        for evidence in ({}, "test passed", True):
            with self.subTest(evidence=evidence):
                self.assertFalse(check_evidence([self.predicate()], evidence)["passed"])
        for evidence, code in (([self.row("other")], "unexpected_evidence"),
                               ([self.row(), self.row()], "duplicate_evidence")):
            result = check_evidence([self.predicate()], evidence)
            self.assertEqual(result["reasons"][0]["code"], code)

    def test_invalid_acceptance_rejected_instead_of_vacuous_pass(self):
        for acceptance in (None, [], "criterion", [""], [" "], [False], [{}],
                           [{"cmd": " "}], [{"cmd": "x", "expect_exit": True}],
                           [{"cmd": "x", "expect_contains": 2}],
                           [{"cmd": "x", "unknown": "field"}]):
            with self.subTest(acceptance=acceptance):
                result = check_evidence(acceptance, [self.row()])
                self.assertFalse(result["passed"])
                self.assertIn(result["reasons"][0]["code"],
                              {"invalid_acceptance", "invalid_acceptance_command",
                               "invalid_expect_exit", "invalid_expect_contains"})

    def test_optional_output_predicate_distinguishes_omitted_empty_and_null(self):
        for predicate in (self.predicate(), self.predicate(expect_contains="")):
            with self.subTest(predicate=predicate):
                self.assertTrue(check_evidence([predicate], [self.row()])["passed"])
        for value in (None, False, 0, [], {}):
            with self.subTest(value=value):
                result = check_evidence(
                    [self.predicate(expect_contains=value)], [self.row()])
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], "invalid_expect_contains")

    def test_null_output_predicate_cannot_execute_authorized_rerun(self):
        events = [{"ts": "2026-12-16T12:00:00Z", "session": "一级-审查",
                   "type": "review", "task": "T-0001", "msg": "review"}]
        with patch("gate.subprocess.run") as runner:
            result = check_verification(
                "T-0001", [self.predicate(expect_contains=None)], [self.row()],
                events, owner="二级-开发-01", review_approved=lambda event: True,
                rerun=True, cwd=".")
            self.assertFalse(result["passed"])
            self.assertEqual(result["reasons"][0]["code"], "invalid_expect_contains")
            self.assertNotIn("reruns", result)
            runner.assert_not_called()
