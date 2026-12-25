import unittest
from unittest.mock import Mock

from agentspec_core import (
    CORE_REQUIRED_RULES,
    CORE_RULE_EXECUTORS,
    validate_rule_executor_map,
    validate_blackboard_hash_chain,
)


class RuleExecutorMapTests(unittest.TestCase):
    def test_core_rules_all_have_callable_executors(self):
        self.assertIsNone(validate_rule_executor_map(
            list(CORE_REQUIRED_RULES), CORE_RULE_EXECUTORS))
        self.assertEqual(set(CORE_REQUIRED_RULES), set(CORE_RULE_EXECUTORS))

    def test_missing_required_rule_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing_rule"):
            validate_rule_executor_map(
                ["session_name", "missing_rule"], {"session_name": lambda: None})

    def test_hash_chain_executor_is_required(self):
        self.assertIn("blackboard_hash_chain", CORE_REQUIRED_RULES)
        self.assertIs(CORE_RULE_EXECUTORS["blackboard_hash_chain"],
                      validate_blackboard_hash_chain)
        mapping = {rule: executor for rule, executor in CORE_RULE_EXECUTORS.items()
                   if rule != "blackboard_hash_chain"}
        with self.assertRaisesRegex(ValueError, "blackboard_hash_chain"):
            validate_rule_executor_map(list(CORE_REQUIRED_RULES), mapping)

    def test_invalid_required_rules_rejected(self):
        for rules in (None, [], "session_name", [" "], [None]):
            with self.subTest(rules=rules):
                with self.assertRaises(ValueError):
                    validate_rule_executor_map(rules, {"session_name": lambda: None})

    def test_invalid_mappings_rejected(self):
        for mapping in (None, [], {"rule": None}, {"rule": "function"},
                        {"": lambda: None}, {1: lambda: None}):
            with self.subTest(mapping=mapping):
                with self.assertRaises(ValueError):
                    validate_rule_executor_map(["rule"], mapping)

    def test_extra_valid_executor_is_allowed(self):
        mapping = dict(CORE_RULE_EXECUTORS, extension=lambda: None)
        self.assertIsNone(validate_rule_executor_map(list(CORE_RULE_EXECUTORS), mapping))

    def test_preflight_does_not_call_executors_or_mutate_inputs(self):
        executor = Mock(side_effect=AssertionError("预检不得调用执行者"))
        required = ["required"]
        for extension, allowed in ((executor, True), (None, False)):
            mapping = {"required": executor, "extension": extension}
            before = (required[:], mapping.copy())
            with self.subTest(valid_extension=allowed):
                if allowed:
                    self.assertIsNone(validate_rule_executor_map(required, mapping))
                else:
                    with self.assertRaisesRegex(ValueError, "可调用"):
                        validate_rule_executor_map(required, mapping)
                executor.assert_not_called()
                self.assertEqual((required, mapping), before)
