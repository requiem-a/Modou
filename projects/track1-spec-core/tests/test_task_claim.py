import copy
import unittest

from agentspec_core import validate_task_claim


class TaskClaimTests(unittest.TestCase):
    def setUp(self):
        self.task = dict(id="T-0003", title="实现自动化任务", level=2, domain="开发",
                         owner="二级-开发-01", parent="T-0000", deps=["T-0001"],
                         status="pending", acceptance=["测试通过"],
                         created_at="2026-12-16T00:00:00Z")
        self.tasks = {"T-0000": {"id": "T-0000", "level": 1},
                      "T-0001": {"id": "T-0001", "status": "done"},
                      "T-0002": {"id": "T-0002", "status": "doing"}}

    def test_pending_with_completed_or_no_dependencies(self):
        self.assertIsNone(validate_task_claim(self.task, self.tasks))
        self.assertIsNone(validate_task_claim(
            dict(self.task, deps=[]), {"T-0000": self.tasks["T-0000"]}))
        tasks = copy.deepcopy(self.tasks)
        tasks["T-0002"]["status"] = "done"
        self.assertIsNone(validate_task_claim(
            dict(self.task, deps=["T-0001", "T-0002"]), tasks))

    def test_schema_failure_blocks_claim(self):
        incomplete = self.task.copy()
        del incomplete["title"]
        for task in (None, [], incomplete, dict(self.task, acceptance=[])):
            with self.subTest(task=task):
                with self.assertRaises(ValueError):
                    validate_task_claim(task, self.tasks)

    def test_missing_parent_blocks_claim_even_without_dependencies(self):
        for task, tasks in ((dict(self.task, parent=None), self.tasks),
                            (dict(self.task, deps=[]), {})):
            with self.subTest(task=task):
                before = copy.deepcopy((task, tasks))
                with self.assertRaisesRegex(ValueError, "parent"):
                    validate_task_claim(task, tasks)
                self.assertEqual((task, tasks), before)

    def test_wrong_parent_record_blocks_claim(self):
        for parent in ({"id": "T-0000", "level": 2},
                       {"id": "T-9999", "level": 1}, None):
            with self.subTest(parent=parent):
                tasks = dict(self.tasks, **{"T-0000": parent})
                before = copy.deepcopy((self.task, tasks))
                with self.assertRaisesRegex(ValueError, "parent"):
                    validate_task_claim(self.task, tasks)
                self.assertEqual((self.task, tasks), before)

    def test_self_parent_blocks_claim_with_stale_level1_record(self):
        task = dict(self.task, parent=self.task["id"])
        tasks = dict(self.tasks, **{task["id"]: {"id": task["id"], "level": 1}})
        with self.assertRaisesRegex(ValueError, "自身"):
            validate_task_claim(task, tasks)

    def test_non_pending_states_block_claim(self):
        for status in ("claimed", "doing", "review", "blocked", "done"):
            with self.subTest(status=status):
                with self.assertRaises(ValueError):
                    validate_task_claim(dict(self.task, status=status), self.tasks)

    def test_dependency_failure_blocks_claim(self):
        for deps in (["T-0002"], ["T-9999"], ["T-0001", "T-0002"]):
            with self.subTest(deps=deps):
                with self.assertRaises(ValueError):
                    validate_task_claim(dict(self.task, deps=deps), self.tasks)
        with self.assertRaises(ValueError):
            validate_task_claim(self.task, None)

    def test_self_dependency_rejected_even_with_stale_done_snapshot(self):
        task = dict(self.task, deps=[self.task["id"]])
        tasks = {task["id"]: {"id": task["id"], "status": "done"}}
        with self.assertRaisesRegex(ValueError, "自身"):
            validate_task_claim(task, tasks)

    def test_wrong_dependency_identity_blocks_claim_without_mutation(self):
        for record in ({"id": "T-0002", "status": "done"}, {"status": "done"}):
            with self.subTest(record=record):
                tasks = {"T-0001": record}
                before = copy.deepcopy((self.task, tasks))
                with self.assertRaisesRegex(ValueError, "id 不匹配"):
                    validate_task_claim(self.task, tasks)
                self.assertEqual((self.task, tasks), before)

    def test_inputs_unchanged_after_success_and_failure(self):
        for deps in (["T-0001"], ["T-0001", "T-0002"]):
            with self.subTest(deps=deps):
                task = dict(self.task, deps=deps)
                before = copy.deepcopy((task, self.tasks))
                if "T-0002" in deps:
                    with self.assertRaises(ValueError):
                        validate_task_claim(task, self.tasks)
                else:
                    validate_task_claim(task, self.tasks)
                self.assertEqual((task, self.tasks), before)
