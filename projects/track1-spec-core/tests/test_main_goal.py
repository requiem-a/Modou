import copy
import unittest

from agentspec_core import validate_main_goal


class MainGoalTests(unittest.TestCase):
    def setUp(self):
        self.goal = {"id": "G-0001", "level": 0, "owner": "主会话"}

    def test_decision_contract_goal_identity(self):
        self.assertIsNone(validate_main_goal(self.goal))
        self.assertIsNone(validate_main_goal(dict(self.goal, title="项目目标", extension=True)))

    def test_invalid_ids_rejected(self):
        for goal_id in (None, "G-001", "G-00001", "T-0001", "G-0001\n", 1):
            with self.subTest(goal_id=goal_id):
                with self.assertRaises(ValueError):
                    validate_main_goal(dict(self.goal, id=goal_id))

    def test_level_must_be_exact_integer_zero(self):
        for level in (None, False, True, 0.0, "0", 1, -1):
            with self.subTest(level=level):
                with self.assertRaises(ValueError):
                    validate_main_goal(dict(self.goal, level=level))

    def test_owner_must_be_main_session(self):
        for owner in (None, "一级-开发", "主会话 ", 1):
            with self.subTest(owner=owner):
                with self.assertRaisesRegex(ValueError, "owner"):
                    validate_main_goal(dict(self.goal, owner=owner))

    def test_bad_card_and_input_immutability(self):
        for value in (None, [], "goal", {"id": "G-0001", "owner": "主会话"}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_main_goal(value)
        before = copy.deepcopy(self.goal)
        validate_main_goal(self.goal)
        self.assertEqual(self.goal, before)
