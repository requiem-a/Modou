import copy
from itertools import product
import unittest

from agentspec_core import assess_authorization_with_matrix


class MatrixAssessmentTests(unittest.TestCase):
    def setUp(self):
        self.matrix = {mode: dict(reversible=False, irreversible=False)
                       for mode in ("off", "observe", "auto")}

    def test_all_mode_flag_category_and_policy_combinations(self):
        for policy in product((False, True), repeat=4):
            matrix = copy.deepcopy(self.matrix)
            matrix["off"] = dict(zip(("reversible", "irreversible"), policy[:2]))
            matrix["auto"] = dict(zip(("reversible", "irreversible"), policy[2:]))
            for mode, reversible, explicit, rule in product(
                    ("off", "observe", "auto"), (False, True), (False, True), (False, True)):
                with self.subTest(policy=policy, mode=mode, reversible=reversible,
                                  explicit=explicit, rule=rule):
                    category = "reversible" if reversible else "irreversible"
                    if mode == "observe":
                        expected = "would-accept" if explicit or rule else "reject"
                    else:
                        authorized = explicit if mode == "off" else rule
                        expected = "execute" if authorized and matrix[mode][category] else "reject"
                    self.assertEqual(assess_authorization_with_matrix(
                        matrix, reversible=reversible, mode=mode,
                        explicit_instruction=explicit, rule_accepted=rule), expected)

    def test_default_observe_only_records_candidate(self):
        self.assertEqual(assess_authorization_with_matrix(
            self.matrix, reversible=False, rule_accepted=True), "would-accept")

    def test_classification_requires_exact_boolean(self):
        for value in (None, 0, 1, "reversible", [], {}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    assess_authorization_with_matrix(self.matrix, reversible=value)

    def test_bad_matrix_rejected_even_when_base_would_reject(self):
        with self.assertRaises(ValueError):
            assess_authorization_with_matrix({}, reversible=True, mode="off")

    def test_bad_mode_and_flags_still_rejected(self):
        for arguments in ({"mode": "AUTO"}, {"explicit_instruction": 1},
                          {"rule_accepted": "true"}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(ValueError):
                    assess_authorization_with_matrix(self.matrix, reversible=True, **arguments)

    def test_matrix_unchanged_after_acceptance_rejection_and_error(self):
        self.matrix["auto"]["reversible"] = True
        before = copy.deepcopy(self.matrix)
        for reversible, expected in ((True, "execute"), (False, "reject")):
            self.assertEqual(assess_authorization_with_matrix(
                self.matrix, reversible=reversible, mode="auto", rule_accepted=True), expected)
        with self.assertRaises(ValueError):
            assess_authorization_with_matrix(self.matrix, reversible=None)
        self.assertEqual(self.matrix, before)
