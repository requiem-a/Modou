import unittest

from agentspec_core import assess_authorization


class AuthorizationAssessmentTests(unittest.TestCase):
    def test_off_requires_explicit_instruction(self):
        self.assertEqual(assess_authorization("off"), "reject")
        self.assertEqual(assess_authorization("off", rule_accepted=True), "reject")
        self.assertEqual(assess_authorization("off", explicit_instruction=True), "execute")
        self.assertEqual(assess_authorization("off", explicit_instruction=True,
                                              rule_accepted=True), "execute")

    def test_observe_records_candidate_without_execution(self):
        self.assertEqual(assess_authorization(), "reject")
        self.assertEqual(assess_authorization(rule_accepted=True), "would-accept")
        self.assertEqual(assess_authorization(explicit_instruction=True), "would-accept")
        self.assertEqual(assess_authorization(explicit_instruction=True,
                                              rule_accepted=True), "would-accept")

    def test_auto_requires_accepted_rule(self):
        self.assertEqual(assess_authorization("auto"), "reject")
        self.assertEqual(assess_authorization("auto", explicit_instruction=True), "reject")
        self.assertEqual(assess_authorization("auto", rule_accepted=True), "execute")
        self.assertEqual(assess_authorization("auto", explicit_instruction=True,
                                              rule_accepted=True), "execute")

    def test_invalid_mode_or_flags_rejected(self):
        with self.assertRaises(ValueError):
            assess_authorization("unknown")
        for value in (None, 0, 1, "yes", []):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    assess_authorization(explicit_instruction=value)
                with self.assertRaises(ValueError):
                    assess_authorization(rule_accepted=value)
