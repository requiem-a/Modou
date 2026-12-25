from copy import deepcopy
import unittest

from agentspec import validate_task_auth


class TaskAuthTests(unittest.TestCase):
    def test_frozen_auth_shape_accepts_all_modes_without_mutation(self):
        for mode in ("off", "observe", "auto"):
            for rule_id, approved_by in (("rule-1", "青木"), ("", "")):
                with self.subTest(mode=mode, rule_id=rule_id, approved_by=approved_by):
                    auth = {"mode": mode, "rule_id": rule_id, "approved_by": approved_by}
                    before = deepcopy(auth)
                    self.assertIsNone(validate_task_auth(auth))
                    self.assertEqual(auth, before)

    def test_missing_unknown_and_non_object_auth_rejected_without_mutation(self):
        valid = {"mode": "auto", "rule_id": "rule-1", "approved_by": "青木"}
        invalid = [None, [], "auto", True, 1, {}, {**valid, "allow": True}]
        for field in valid:
            candidate = valid.copy()
            candidate.pop(field)
            invalid.append(candidate)
        for auth in invalid:
            with self.subTest(auth=auth):
                before = deepcopy(auth)
                with self.assertRaisesRegex(ValueError, "task auth"):
                    validate_task_auth(auth)
                self.assertEqual(auth, before)

    def test_invalid_modes_and_metadata_types_rejected_without_mutation(self):
        invalid = {"mode": (None, False, 1, [], {}, "", "AUTO", " auto", "auto\n"),
                   "rule_id": (None, False, 1, [], {}),
                   "approved_by": (None, False, 1, [], {})}
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    auth = {"mode": "auto", "rule_id": "rule-1", "approved_by": "青木"}
                    auth[field] = value
                    before = deepcopy(auth)
                    with self.assertRaisesRegex(ValueError, "task auth " + field):
                        validate_task_auth(auth)
                    self.assertEqual(auth, before)
