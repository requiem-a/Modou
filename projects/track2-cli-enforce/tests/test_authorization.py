import unittest

from agentspec import assess_authorization


class AuthorizationTests(unittest.TestCase):
    def test_default_observe_never_accepts_work(self):
        self.assertEqual(assess_authorization(), "reject")
        self.assertEqual(assess_authorization(rule_matched=True), "would-accept")
        self.assertEqual(assess_authorization(explicit_instruction=True), "reject")

    def test_all_mode_and_authorization_combinations(self):
        cases = [
            ("off", False, False, "reject"),
            ("off", False, True, "reject"),
            ("off", True, False, "accept"),
            ("off", True, True, "accept"),
            ("observe", False, False, "reject"),
            ("observe", True, False, "reject"),
            ("observe", False, True, "would-accept"),
            ("observe", True, True, "would-accept"),
            ("auto", False, False, "reject"),
            ("auto", True, False, "reject"),
            ("auto", False, True, "accept"),
            ("auto", True, True, "accept"),
        ]
        for mode, explicit, matched, expected in cases:
            with self.subTest(mode=mode, explicit=explicit, matched=matched):
                self.assertEqual(assess_authorization(
                    mode, explicit_instruction=explicit, rule_matched=matched), expected)

    def test_invalid_modes_are_rejected(self):
        for mode in (None, False, 1, "", "AUTO", " auto", "auto\n", [], {}):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "mode"):
                assess_authorization(mode)

    def test_non_boolean_facts_cannot_authorize_work(self):
        for mode in ("off", "observe", "auto"):
            for field in ("explicit_instruction", "rule_matched"):
                for value in (None, 0, 1, "false", "true", [], {}):
                    with self.subTest(mode=mode, field=field, value=value):
                        with self.assertRaisesRegex(ValueError, "booleans"):
                            assess_authorization(mode, **{field: value})


if __name__ == "__main__":
    unittest.main()
