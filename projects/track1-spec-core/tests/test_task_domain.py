import copy
import unittest

from agentspec_core import validate_task_claim, validate_task_domain, validate_task_schema


class TaskDomainTests(unittest.TestCase):
    def setUp(self):
        self.task = dict(id="T-0001", title="校验分派领域", level=2, domain="开发",
                         owner="二级-开发-01", parent="T-0000", deps=[], status="pending",
                         acceptance=["测试通过"], created_at="2026-12-16T00:00:00Z")

    def test_builtin_domains_and_owner_levels(self):
        for domain in ("架构", "开发", "测试", "审查", "文档", "运维"):
            for level, owner in ((1, f"一级-{domain}"), (2, f"二级-{domain}-01")):
                with self.subTest(domain=domain, level=level):
                    validate_task_domain(dict(self.task, domain=domain, owner=owner, level=level,
                                              parent="G-0001" if level == 1 else "T-0000"))

    def test_custom_domain_needs_explicit_registration(self):
        task = dict(self.task, domain="数据", owner="二级-数据-01")
        validate_task_schema(task)
        with self.assertRaisesRegex(ValueError, "尚未登记"):
            validate_task_domain(task)
        validate_task_domain(task, registered_domains=["数据"])

    def test_extension_registry_keeps_builtin_domains(self):
        self.assertIsNone(validate_task_domain(self.task, registered_domains=["数据"]))

    def test_owner_must_match_domain(self):
        for owner in ("一级-测试", "二级-测试-01"):
            with self.assertRaisesRegex(ValueError, "不一致"):
                validate_task_domain(dict(self.task, owner=owner))

    def test_main_session_cannot_own_task(self):
        with self.assertRaisesRegex(ValueError, "owner"):
            validate_task_domain(dict(self.task, owner="主会话"))

    def test_owner_level_mismatch_cannot_pass_assignment_or_claim(self):
        index = {"G-0001": {"id": "G-0001", "level": 0, "owner": "主会话"},
                 "T-0000": {"id": "T-0000", "level": 1}}
        for level, owner, parent in ((1, "二级-开发-01", "G-0001"),
                                     (2, "一级-开发", "T-0000")):
            task = dict(self.task, level=level, owner=owner, parent=parent)
            with self.subTest(level=level, owner=owner):
                before = copy.deepcopy((task, index))
                self.assertIsNone(validate_task_schema(task))
                correct_owner = "一级-开发" if level == 1 else "二级-开发-01"
                valid_task = dict(task, owner=correct_owner)
                self.assertIsNone(validate_task_domain(valid_task))
                self.assertIsNone(validate_task_claim(valid_task, index))
                with self.assertRaisesRegex(ValueError, "层级"):
                    validate_task_domain(task)
                with self.assertRaisesRegex(ValueError, "层级"):
                    validate_task_claim(task, index)
                self.assertEqual((task, index), before)

    def test_bad_arguments_rejected(self):
        for task, registry in ((None, ["开发"]), ({"domain": "开发"}, ["开发"]),
                               (dict(self.task, domain="开 发"), ["开发"]),
                               (self.task, None), (self.task, ["开发", "坏-名称"])):
            with self.assertRaises(ValueError):
                validate_task_domain(task, registered_domains=registry)

    def test_inputs_unchanged(self):
        task, registry = self.task.copy(), ["开发"]
        before = copy.deepcopy((task, registry))
        validate_task_domain(task, registered_domains=registry)
        self.assertEqual((task, registry), before)
