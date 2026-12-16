import copy
import unittest

from agentspec_core import validate_task_parent_relation


class TaskParentTests(unittest.TestCase):
    def setUp(self):
        self.child = {"id": "T-0002", "level": 2, "parent": "T-0001"}
        self.index = {"T-0001": {"id": "T-0001", "level": 1, "parent": "T-0000"}}

    def test_level2_parent_is_existing_level1_task(self):
        self.assertIsNone(validate_task_parent_relation(self.child, self.index))

    def test_missing_or_malformed_parent_rejected(self):
        for parent in (None, "", "T-9999", "T-001", 1, []):
            with self.subTest(parent=parent):
                with self.assertRaises(ValueError):
                    validate_task_parent_relation(dict(self.child, parent=parent), self.index)

    def test_parent_level_and_identity_must_match(self):
        records = ({"id": "T-0001", "level": 2}, {"id": "T-0009", "level": 1},
                   {"id": "T-0001", "level": True}, None, [])
        for record in records:
            with self.subTest(record=record):
                with self.assertRaises(ValueError):
                    validate_task_parent_relation(self.child, {"T-0001": record})

    def test_self_parent_rejected_even_if_index_claims_level1(self):
        task = {"id": "T-0002", "level": 2, "parent": "T-0002"}
        index = {"T-0002": {"id": "T-0002", "level": 1}}
        with self.assertRaisesRegex(ValueError, "自身"):
            validate_task_parent_relation(task, index)

    def test_task_id_must_be_valid(self):
        for task_id in (None, "T-002", "T-0001\n", 1):
            with self.subTest(task_id=task_id):
                with self.assertRaises(ValueError):
                    validate_task_parent_relation(dict(self.child, id=task_id), self.index)

    def test_level1_parent_representation_is_not_assumed(self):
        self.assertIsNone(validate_task_parent_relation(
            {"id": "T-0001", "level": 1, "parent": None}, {}))

    def test_invalid_task_or_index_rejected(self):
        for task, index in ((None, self.index), ({"level": "2"}, self.index),
                            ({"level": 3}, self.index), (self.child, None)):
            with self.subTest(task=task, index=index):
                with self.assertRaises(ValueError):
                    validate_task_parent_relation(task, index)

    def test_inputs_are_not_mutated(self):
        before = copy.deepcopy((self.child, self.index))
        validate_task_parent_relation(self.child, self.index)
        self.assertEqual((self.child, self.index), before)
