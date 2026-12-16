import copy
from itertools import product
import unittest

from agentspec_core import validate_authorization_matrix


class AuthorizationMatrixTests(unittest.TestCase):
    def setUp(self):
        self.matrix = {mode: {"reversible": False, "irreversible": False}
                       for mode in ("off", "observe", "auto")}

    def test_caller_selects_off_and_auto_policy_values(self):
        for values in product((False, True), repeat=4):
            with self.subTest(values=values):
                matrix = copy.deepcopy(self.matrix)
                matrix["off"].update(zip(("reversible", "irreversible"), values[:2]))
                matrix["auto"].update(zip(("reversible", "irreversible"), values[2:]))
                self.assertIsNone(validate_authorization_matrix(matrix))

    def test_invalid_container_missing_or_unknown_modes(self):
        for matrix in (None, [], {}, {"auto": self.matrix["auto"]},
                       dict(self.matrix, Auto=self.matrix["auto"])):
            with self.subTest(matrix=matrix):
                with self.assertRaises(ValueError):
                    validate_authorization_matrix(matrix)

    def test_missing_unknown_or_invalid_columns(self):
        for mode in self.matrix:
            for row in (None, [], {}, {"reversible": False},
                        dict(self.matrix[mode], unknown=False)):
                with self.subTest(mode=mode, row=row):
                    with self.assertRaises(ValueError):
                        validate_authorization_matrix(dict(self.matrix, **{mode: row}))

    def test_each_cell_requires_exact_boolean(self):
        for mode in self.matrix:
            for category in self.matrix[mode]:
                for value in (0, 1, None, "false", [], {}):
                    with self.subTest(mode=mode, category=category, value=value):
                        matrix = copy.deepcopy(self.matrix)
                        matrix[mode][category] = value
                        with self.assertRaises(ValueError):
                            validate_authorization_matrix(matrix)

    def test_observe_cannot_enable_either_category(self):
        for reversible, irreversible in ((True, False), (False, True), (True, True)):
            with self.subTest(reversible=reversible, irreversible=irreversible):
                matrix = copy.deepcopy(self.matrix)
                matrix["observe"] = dict(reversible=reversible, irreversible=irreversible)
                with self.assertRaisesRegex(ValueError, "observe"):
                    validate_authorization_matrix(matrix)

    def test_inputs_unchanged_on_success_and_failure(self):
        for matrix in (self.matrix, dict(self.matrix, auto=None)):
            before = copy.deepcopy(matrix)
            if matrix["auto"] is None:
                with self.assertRaises(ValueError):
                    validate_authorization_matrix(matrix)
            else:
                validate_authorization_matrix(matrix)
            self.assertEqual(matrix, before)
