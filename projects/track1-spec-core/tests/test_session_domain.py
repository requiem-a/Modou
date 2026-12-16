import copy
import unittest

from agentspec_core import validate_session_domain, validate_session_name


class SessionDomainTests(unittest.TestCase):
    def test_builtin_domains_at_both_levels(self):
        for domain in ("架构", "开发", "测试", "审查", "文档", "运维"):
            for name in (f"一级-{domain}", f"二级-{domain}-01"):
                with self.subTest(name=name):
                    self.assertIsNone(validate_session_domain(name))

    def test_custom_domain_rejected_until_explicitly_registered(self):
        for name in ("一级-数据", "二级-数据-01"):
            with self.subTest(name=name):
                validate_session_name(name)
                with self.assertRaisesRegex(ValueError, "尚未登记"):
                    validate_session_domain(name)
                self.assertIsNone(validate_session_domain(name, registered_domains=["数据"]))

    def test_main_session_has_no_domain(self):
        self.assertIsNone(validate_session_domain("主会话", registered_domains=[]))

    def test_invalid_names_rejected_before_domain_lookup(self):
        for name in (None, [], "一级-", "二级-数据-1", "一级-开 发"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    validate_session_domain(name, registered_domains=["数据"])

    def test_duplicates_rejected_at_each_level(self):
        for name in ("主会话", "一级-开发", "二级-开发-01"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "已登记"):
                    validate_session_domain(name, [name])

    def test_invalid_registry_rejected_for_domain_sessions(self):
        for registry in (None, "开发", {}, ["开发", "非法-领域"]):
            with self.subTest(registry=registry):
                with self.assertRaises(ValueError):
                    validate_session_domain("一级-开发", registered_domains=registry)

    def test_inputs_unchanged_after_success_and_failure(self):
        names, domains = ["主会话"], ["开发", "数据"]
        before = copy.deepcopy((names, domains))
        validate_session_domain("二级-数据-01", names, registered_domains=domains)
        with self.assertRaises(ValueError):
            validate_session_domain("一级-未知", names, registered_domains=domains)
        self.assertEqual((names, domains), before)
