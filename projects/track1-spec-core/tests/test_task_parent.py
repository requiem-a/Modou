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

    def test_level1_requires_matching_main_goal(self):
        task = {"id": "T-0001", "level": 1, "parent": "G-0001"}
        index = {"G-0001": {"id": "G-0001", "level": 0, "owner": "主会话"}}
        before = copy.deepcopy((task, index))
        self.assertIsNone(validate_task_parent_relation(task, index))
        self.assertEqual((task, index), before)

    def test_level1_rejects_missing_or_malformed_goal_reference(self):
        for parent in (None, "T-0001", "G-001", "G-0001\n", [], "G-9999"):
            with self.subTest(parent=parent):
                with self.assertRaises(ValueError):
                    validate_task_parent_relation(
                        {"id": "T-0001", "level": 1, "parent": parent}, {})

    def test_level1_rejects_wrong_goal_identity_level_or_owner(self):
        task = {"id": "T-0001", "level": 1, "parent": "G-0001"}
        goal = {"id": "G-0001", "level": 0, "owner": "主会话"}
        for record in (None, {}, dict(goal, id="G-0002"), dict(goal, level=1),
                       dict(goal, level=False), dict(goal, owner="一级-开发")):
            with self.subTest(record=record):
                index = {"G-0001": record}
                before = copy.deepcopy((task, index))
                with self.assertRaises(ValueError):
                    validate_task_parent_relation(task, index)
                self.assertEqual((task, index), before)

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
