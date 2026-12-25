import copy
import unittest

from agentspec_core import validate_claim_dependencies, validate_session_domain, validate_task_claim


class TaskClaimTests(unittest.TestCase):
    def test_level1_claim_requires_main_goal(self):
        task = dict(self.task, level=1, owner="一级-开发", parent="G-0001", deps=[])
        index = {"G-0001": {"id": "G-0001", "level": 0, "owner": "主会话"}}
        self.assertIsNone(validate_task_claim(task, index))
        with self.assertRaises(ValueError):
            validate_task_claim(task, {})

    def test_level1_claim_requires_both_valid_goal_and_completed_dependencies(self):
        task = dict(self.task, level=1, owner="一级-开发", parent="G-0001")
        goal = {"id": "G-0001", "level": 0, "owner": "主会话"}
        dependency = {"id": "T-0001", "status": "done"}
        cases = (
            ({"G-0001": goal, "T-0001": dependency}, True),
            ({"G-0001": goal, "T-0001": dict(dependency, status="review")}, False),
            ({"G-0001": goal}, False),
            ({"T-0001": dependency}, False),
            ({"G-0001": dict(goal, owner="一级-开发"), "T-0001": dependency}, False),
        )
        for index, (tasks, allowed) in enumerate(cases):
            before = copy.deepcopy((task, tasks))
            with self.subTest(case=index):
                if allowed:
                    self.assertIsNone(validate_task_claim(task, tasks))
                else:
                    with self.assertRaises(ValueError):
                        validate_task_claim(task, tasks)
                self.assertEqual((task, tasks), before)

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

    def test_parent_relationship_does_not_imply_dependency_completion(self):
        child = dict(self.task, deps=[])
        dependent_child = dict(child, deps=[child["parent"]])
        for status in ("doing", "review", "done"):
            parent = dict(self.tasks[child["parent"]], status=status)
            index = {parent["id"]: parent}
            before = copy.deepcopy((child, dependent_child, index))
            with self.subTest(parent_status=status):
                # 一级任务执行中可分派二级原子任务，父子关系本身不要求父任务完成。
                self.assertIsNone(validate_task_claim(child, index))
                if status == "done":
                    self.assertIsNone(validate_task_claim(dependent_child, index))
                else:
                    # 显式列入 deps 后，同一父记录仍须满足依赖完成门。
                    with self.assertRaisesRegex(ValueError, "尚未 done"):
                        validate_task_claim(dependent_child, index)
                self.assertEqual((child, dependent_child, index), before)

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

    def test_retry_uses_current_dependency_snapshot_without_caching(self):
        task = dict(self.task, deps=["T-0001", "T-0002"])
        tasks = copy.deepcopy(self.tasks)
        # 同一索引对象依次更新，模拟等待依赖完成后自动重试及后续快照变化。
        for status in ("doing", "review", "done", "blocked", "done"):
            tasks["T-0002"]["status"] = status
            before = copy.deepcopy((task, tasks))
            with self.subTest(status=status):
                if status == "done":
                    self.assertIsNone(validate_claim_dependencies(task["deps"], tasks))
                    self.assertIsNone(validate_task_claim(task, tasks))
                else:
                    with self.assertRaisesRegex(ValueError, "尚未 done"):
                        validate_claim_dependencies(task["deps"], tasks)
                    with self.assertRaisesRegex(ValueError, "尚未 done"):
                        validate_task_claim(task, tasks)
                self.assertEqual((task, tasks), before)

    def test_retry_uses_current_parent_snapshot_at_both_levels(self):
        tasks = (dict(self.task),
                 dict(self.task, level=1, owner="一级-开发", parent="G-0001"))
        for task in tasks:
            parent_id = task["parent"]
            valid_parent = dict(id=parent_id, level=task["level"] - 1)
            if task["level"] == 1:
                valid_parent["owner"] = "主会话"
            parent = {}
            index = {"T-0001": {"id": "T-0001", "status": "done"}}
            for changes in ({}, None, {}, {"id": "T-9999"}, {}, {"level": 3}, {}):
                # 重试复用同一索引和父记录，恢复后也须重新校验。
                parent.clear()
                parent.update(valid_parent)
                if changes is None:
                    index.pop(parent_id)
                else:
                    parent.update(changes)
                    index[parent_id] = parent
                before = copy.deepcopy((task, index))
                with self.subTest(level=task["level"], changes=changes):
                    if changes == {}:
                        self.assertIsNone(validate_task_claim(task, index))
                    else:
                        with self.assertRaises(ValueError):
                            validate_task_claim(task, index)
                    self.assertEqual((task, index), before)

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

    def test_claim_rejects_unregistered_domain_and_accepts_explicit_extension(self):
        task = dict(self.task, domain="数据", owner="二级-数据-01")
        with self.assertRaisesRegex(ValueError, "尚未登记"):
            validate_task_claim(task, self.tasks)
        self.assertIsNone(validate_task_claim(
            task, self.tasks, registered_domains=["数据"]))

    def test_claim_extension_registry_includes_builtins(self):
        self.assertIsNone(validate_task_claim(
            self.task, self.tasks, registered_domains=["数据"]))

    def test_custom_domain_registration_supports_both_assignment_levels(self):
        domains = ["数据"]
        goal = dict(id="G-0001", level=0, owner="主会话")
        parent = dict(self.task, id="T-0004", level=1, domain="数据",
                      owner="一级-数据", parent="G-0001", deps=[])
        worker = dict(parent, id="T-0005", level=2, owner="二级-数据-01", parent="T-0004")
        index = {goal["id"]: goal, parent["id"]: parent}
        before = copy.deepcopy((domains, parent, worker, index))
        for task in (parent, worker):
            with self.subTest(level=task["level"]):
                self.assertIsNone(validate_session_domain(
                    task["owner"], registered_domains=domains))
                self.assertIsNone(validate_task_claim(task, index, registered_domains=domains))
                with self.assertRaisesRegex(ValueError, "尚未登记"):
                    validate_task_claim(task, index, registered_domains=[])
                # 默认领域始终登记，但不能接管其他已登记领域的任务。
                other_owner = "一级-测试" if task["level"] == 1 else "二级-测试-01"
                with self.assertRaisesRegex(ValueError, "不一致"):
                    validate_task_claim(dict(task, owner=other_owner), index,
                                        registered_domains=domains)
        self.assertEqual((domains, parent, worker, index), before)

    def test_retry_uses_current_custom_domain_registry(self):
        domains = set()
        task = dict(self.task, domain="数据", owner="二级-数据-01")
        for registered in (False, True, False, True):
            # 同一登记表就地更新，重试须跟随登记、撤销和恢复。
            domains.clear()
            if registered:
                domains.add("数据")
            before = copy.deepcopy((task, self.task, self.tasks, domains))
            with self.subTest(registered=registered):
                if registered:
                    self.assertIsNone(validate_task_claim(
                        task, self.tasks, registered_domains=domains))
                else:
                    with self.assertRaisesRegex(ValueError, "尚未登记"):
                        validate_task_claim(task, self.tasks, registered_domains=domains)
                # 自定义领域撤销后，内置领域仍然可以领取任务。
                self.assertIsNone(validate_task_claim(
                    self.task, self.tasks, registered_domains=domains))
                self.assertEqual((task, self.task, self.tasks, domains), before)
