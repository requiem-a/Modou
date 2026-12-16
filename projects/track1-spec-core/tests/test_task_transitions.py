import unittest

from agentspec_core import validate_task_transition


class TaskTransitionTests(unittest.TestCase):
    def test_all_contract_transitions(self):
        for current, target in (("pending", "claimed"), ("claimed", "doing"),
                                ("doing", "review"), ("doing", "blocked"),
                                ("blocked", "doing"), ("review", "done")):
            with self.subTest(current=current, target=target):
                self.assertIsNone(validate_task_transition(current, target))
        self.assertIsNone(validate_task_transition("review", "doing", reason="验收未通过"))

    def test_illegal_transitions_rejected(self):
        for current, target in (("pending", "doing"), ("claimed", "done"),
                                ("doing", "done"), ("review", "blocked"),
                                ("blocked", "review"), ("done", "doing"),
                                ("pending", "pending")):
            with self.subTest(current=current, target=target):
                with self.assertRaises(ValueError):
                    validate_task_transition(current, target)

    def test_invalid_states_rejected(self):
        for current, target in ((None, "claimed"), ("unknown", "doing"),
                                ("pending", None), ("pending", "unknown"),
                                (1, "claimed"), ("pending", 1)):
            with self.subTest(current=current, target=target):
                with self.assertRaises(ValueError):
                    validate_task_transition(current, target, reason="reason")

    def test_review_return_requires_nonempty_reason(self):
        for reason in (None, "", " \t\n", 1, True, [], {}):
            with self.subTest(reason=reason):
                with self.assertRaises(ValueError):
                    validate_task_transition("review", "doing", reason=reason)

    def test_reason_is_only_needed_for_review_return(self):
        self.assertIsNone(validate_task_transition("doing", "blocked"))
        self.assertIsNone(validate_task_transition("blocked", "doing"))
