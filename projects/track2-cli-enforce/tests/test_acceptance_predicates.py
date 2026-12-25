from copy import deepcopy
import unittest

from agentspec import validate_acceptance_predicates, validate_predicate_evidence


class AcceptancePredicateTests(unittest.TestCase):
    def test_default_exit_and_cmd_matching_allow_reordered_evidence(self):
        predicates = [{"cmd": "test", "expect_contains": "通过"},
                      {"cmd": "negative", "expect_exit": 2}]
        evidence = [{"cmd": "negative", "exit": 2, "output_tail": ""},
                    {"cmd": "test", "exit": 0, "output_tail": "全部通过"}]
        before = deepcopy((predicates, evidence))
        self.assertIsNone(validate_predicate_evidence(predicates, evidence))
        self.assertEqual((predicates, evidence), before)

    def test_invalid_predicates_rejected(self):
        for value in (None, [], ["test"], [{}], [{"cmd": " "}],
                      [{"cmd": "x", "expect_exit": True}],
                      [{"cmd": "x", "expect_contains": None}],
                      [{"cmd": "x", "unknown": 1}], [{"cmd": "x"}, {"cmd": "x"}]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_acceptance_predicates(value)

    def test_missing_failed_wrong_command_or_output_evidence_rejected(self):
        predicates = [{"cmd": "test", "expect_contains": "OK"}]
        good = {"cmd": "test", "exit": 0, "output_tail": "OK"}
        for value in (None, [], [None], [{**good, "exit": 1}],
                      [{**good, "exit": False}], [{**good, "cmd": "other"}],
                      [{**good, "output_tail": "failed"}], [{**good, "output_tail": None}],
                      [{**good, "extra": 1}]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_predicate_evidence(predicates, value)

    def test_duplicate_evidence_cannot_cover_two_commands(self):
        item = {"cmd": "one", "exit": 0, "output_tail": ""}
        with self.assertRaisesRegex(ValueError, "duplicate evidence"):
            validate_predicate_evidence([{"cmd": "one"}, {"cmd": "two"}], [item, item])
