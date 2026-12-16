import copy
import unittest

from agentspec_core import BUILTIN_DOMAINS, validate_domain_registration


class DomainRegistrationTests(unittest.TestCase):
    def test_builtin_domains_registered_by_default(self):
        for domain in BUILTIN_DOMAINS:
            with self.subTest(domain=domain):
                self.assertIsNone(validate_domain_registration(domain))

    def test_custom_domain_requires_explicit_registration(self):
        with self.assertRaisesRegex(ValueError, "尚未登记"):
            validate_domain_registration("数据")
        self.assertIsNone(validate_domain_registration("数据", ["开发", "数据"]))
        self.assertIsNone(validate_domain_registration("数据", ("数据",)))
        self.assertIsNone(validate_domain_registration("数据", {"数据"}))

    def test_extension_registry_is_merged_with_builtin_domains(self):
        self.assertIsNone(validate_domain_registration("开发", ["数据"]))
        self.assertIsNone(validate_domain_registration("数据", ["数据"]))

    def test_invalid_domain_names_rejected(self):
        for domain in ("", " ", "开发 测试", "开发-测试", "开发\n", None, 1, [], {}):
            with self.subTest(domain=domain):
                with self.assertRaises(ValueError):
                    validate_domain_registration(domain)

    def test_invalid_registration_collections_and_entries_rejected(self):
        for registry in (None, "开发", b"dev", {}, ["开发", "有-连字符"], [None], [""]):
            with self.subTest(registry=registry):
                with self.assertRaises(ValueError):
                    validate_domain_registration("开发", registry)

    def test_registration_check_does_not_mutate_inputs(self):
        registry = ["开发", "数据"]
        before = copy.deepcopy(registry)
        validate_domain_registration("数据", registry)
        self.assertEqual(registry, before)

    def test_name_format_and_registration_are_separate_from_session_syntax(self):
        # syntactically valid session does not itself prove that its domain is registered
        from agentspec_core import validate_session_name

        validate_session_name("一级-数据")
        with self.assertRaisesRegex(ValueError, "尚未登记"):
            validate_domain_registration("数据")
