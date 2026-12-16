import copy
import unittest

from agentspec_core import validate_task_claim, validate_task_schema, validate_task_transition


class TaskSchemaTests(unittest.TestCase):
    def test_s1_predicate_card_can_be_claimed_and_completed(self):
        task = dict(self.task, acceptance=[{"cmd": "check", "expect_contains": "通过"}])
        before = copy.deepcopy(task)
        self.assertIsNone(validate_task_schema(task))
        self.assertIsNone(validate_task_claim(
            task, {"T-0000": {"id": "T-0000", "level": 1}}))
        self.assertIsNone(validate_task_transition(
            "review", "done", acceptance=task["acceptance"],
            evidence=[{"cmd": "check", "exit": 0, "output_tail": "测试通过"}]))
        self.assertEqual(task, before)

    def test_bad_s1_predicates_fail_before_claim(self):
        for predicate in ({}, {"cmd": ""}, {"cmd": "check", "expect_exit": True},
                          {"cmd": "check", "expect_contains": None}):
            with self.subTest(predicate=predicate):
                task = dict(self.task, acceptance=[predicate])
                with self.assertRaises(ValueError):
                    validate_task_schema(task)
                with self.assertRaises(ValueError):
                    validate_task_claim(task, {"T-0000": {"id": "T-0000", "level": 1}})

    def test_mixed_legacy_and_s1_acceptance_rejected_without_mutation(self):
        for acceptance in (["通过", {"cmd": "check"}], [{"cmd": "check"}, "通过"]):
            with self.subTest(acceptance=acceptance):
                task = dict(self.task, acceptance=acceptance)
                before = copy.deepcopy(task)
                with self.assertRaises(ValueError):
                    validate_task_schema(task)
                self.assertEqual(task, before)

    def test_legacy_acceptance_remains_readable_but_cannot_bypass_done_gate(self):
        self.assertIsNone(validate_task_schema(self.task))
        with self.assertRaises(ValueError):
            validate_task_transition("review", "done", acceptance=self.task["acceptance"],
                                     evidence=[{"cmd": "check", "exit": 0, "output_tail": "ok"}])

    def test_level1_parent_uses_goal_id(self):
        self.assertIsNone(validate_task_schema(dict(self.task, level=1, parent="G-0001")))
        with self.assertRaises(ValueError):
            validate_task_schema(dict(self.task, level=1, parent="T-0000"))

    def setUp(self):
        self.task = dict(id="T-0001", title="建自动化任务", level=2, domain="开发",
                         owner="二级-开发-01", parent="T-0000", deps=[],
                         status="pending", acceptance=["验证测试通过"],
                         created_at="2026-12-16T00:00:00Z")

    def test_valid_card_and_extensions(self):
        self.task.update(authorization_reason="explicit", extension={"x": 1})
        self.assertIsNone(validate_task_schema(self.task))

    def test_each_required_field_is_required(self):
        for field in self.task:
            with self.subTest(field=field):
                task = self.task.copy()
                del task[field]
                with self.assertRaisesRegex(ValueError, field):
                    validate_task_schema(task)

    def test_non_object_rejected(self):
        for value in (None, [], "task", 1, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_task_schema(value)

    def test_invalid_field_shapes(self):
        cases = {
            "id": (None, 1, "T-001", "T-00001", "X-0001", "T-0001\n"),
            "title": ("", " \t\n", None, 1, []),
            "level": (True, False, 0, 3, 1.0, "1", None),
            "domain": ("", " \t", None, 1, []),
            "owner": ("", None, [], "二级-开发-1", "主会话\n"),
            "parent": ("", "T-001", 1, [], False),
            "deps": (None, "T-0002", (), {}, [None], ["T-001"], [1]),
            "status": ("", "complete", "pending\n", None, [], 1),
            "acceptance": ([], None, "测试通过", (), [""], [" "], [1], [None]),
            "created_at": ("", " \t", None, 1, [], {}),
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    task = copy.deepcopy(self.task)
                    task[field] = value
                    with self.assertRaises(ValueError):
                        validate_task_schema(task)

    def test_parent_null_and_valid_dependencies(self):
        self.task.update(parent=None, deps=["T-0002", "T-9999"])
        self.assertIsNone(validate_task_schema(self.task))

    def test_input_not_mutated_on_success_or_failure(self):
        before = copy.deepcopy(self.task)
        validate_task_schema(self.task)
        self.assertEqual(self.task, before)
        self.task["deps"] = ["invalid"]
        before = copy.deepcopy(self.task)
        with self.assertRaises(ValueError):
            validate_task_schema(self.task)
        self.assertEqual(self.task, before)
