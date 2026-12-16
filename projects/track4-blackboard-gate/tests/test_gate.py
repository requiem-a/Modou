from copy import deepcopy
import json
import unittest

from gate import check_evidence


class EvidenceGateTests(unittest.TestCase):
    def row(self, index=0, **changes):
        return dict({"acceptance_index": index,
                     "command": "python3 -m unittest discover -s tests", "exit_code": 0},
                    **changes)

    def test_complete_evidence_passes_without_mutation(self):
        acceptance = ["first criterion", "second criterion"]
        evidence = [self.row(), self.row(1)]
        before = deepcopy((acceptance, evidence))
        result = check_evidence(acceptance, evidence)
        self.assertEqual(result, {"passed": True, "reasons": []})
        self.assertEqual((acceptance, evidence), before)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertTrue(check_evidence(acceptance, evidence + [self.row()])["passed"])

    def test_missing_and_partial_evidence_rejected_per_entry(self):
        acceptance = ["same text", "same text"]
        for evidence, missing in ((None, [0, 1]), ([], [0, 1]), ([self.row()], [1])):
            with self.subTest(evidence=evidence):
                result = check_evidence(acceptance, evidence)
                self.assertFalse(result["passed"])
                self.assertEqual([item["acceptance_index"] for item in result["reasons"]
                                  if item["code"] == "missing_evidence"], missing)

    def test_failed_tests_rejected_even_with_other_passing_evidence(self):
        for code in (1, -9):
            with self.subTest(code=code):
                result = check_evidence(["criterion"], [self.row(), self.row(exit_code=code)])
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], "test_failed")
                self.assertEqual(result["reasons"][0]["evidence_index"], 1)
                self.assertEqual(result["reasons"][0]["exit_code"], code)

    def test_bad_evidence_cannot_be_hidden_by_complete_coverage(self):
        invalid = [None, [], {}, self.row(command=" "), self.row(command=[])]
        invalid += [self.row(exit_code=code) for code in (None, False, True, 0.0, "0")]
        invalid += [self.row(index) for index in (-1, 1, True, "0", None)]
        for row in invalid:
            with self.subTest(row=row):
                result = check_evidence(["criterion"], [self.row(), row])
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["evidence_index"], 1)
        for evidence in ({}, "test passed", True):
            with self.subTest(evidence=evidence):
                self.assertFalse(check_evidence(["criterion"], evidence)["passed"])

    def test_invalid_acceptance_rejected_instead_of_vacuous_pass(self):
        for acceptance in (None, [], "criterion", [""], [" "], [False]):
            with self.subTest(acceptance=acceptance):
                result = check_evidence(acceptance, [self.row()])
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], "invalid_acceptance")
