import copy
import unittest

from agentspec_core import validate_acceptance_predicate, validate_evidence_schema


class S1AcceptanceSchemaTests(unittest.TestCase):
    def test_predicate_default_and_optional_contains(self):
        for record in ({"cmd": "check"}, {"cmd": "check", "expect_exit": 2},
                       {"cmd": "check", "expect_contains": ""},
                       {"cmd": "检查", "expect_contains": "通过"}):
            with self.subTest(record=record):
                self.assertIsNone(validate_acceptance_predicate(record))

    def test_commands_required_in_both_schemas(self):
        for validator in (validate_acceptance_predicate, validate_evidence_schema):
            for value in (None, [], {}, {"cmd": ""}, {"cmd": " \t"},
                          {"cmd": "check\x00"}, {"cmd": 1}):
                with self.subTest(validator=validator.__name__, value=value):
                    with self.assertRaises(ValueError):
                        validator(value)

    def test_exit_fields_require_exact_integers(self):
        for value in (None, True, False, 0.0, "0", [], {}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_acceptance_predicate({"cmd": "check", "expect_exit": value})
                with self.assertRaises(ValueError):
                    validate_evidence_schema({"cmd": "check", "exit": value, "output_tail": ""})

    def test_contains_requires_string_when_present(self):
        for value in (None, 1, True, [], b"pass"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_acceptance_predicate({"cmd": "check", "expect_contains": value})

    def test_evidence_records_failed_attempts_and_empty_output(self):
        for code in (0, 1, -9):
            self.assertIsNone(validate_evidence_schema(
                {"cmd": "check", "exit": code, "output_tail": ""}))

    def test_evidence_requires_exit_and_output_tail(self):
        for record in ({"cmd": "check"}, {"cmd": "check", "exit": 0},
                       {"cmd": "check", "output_tail": "ok"},
                       {"cmd": "check", "exit": 0, "output_tail": b"ok"}):
            with self.subTest(record=record):
                with self.assertRaises(ValueError):
                    validate_evidence_schema(record)

    def test_no_mutation_and_extensions_preserved(self):
        for validator, record in (
                (validate_acceptance_predicate, {"cmd": "check", "extension": []}),
                (validate_evidence_schema, {"cmd": "check", "exit": 0, "output_tail": "ok"})):
            before = copy.deepcopy(record)
            validator(record)
            self.assertEqual(record, before)
