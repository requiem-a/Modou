import unittest

from agentspec_core import validate_session_domain, validate_session_name


class SessionNameTests(unittest.TestCase):
    def test_valid_names(self):
        for name in ("主会话", "一级-开发", "二级-测试-01", "二级-审查-00", "二级-文档-99"):
            with self.subTest(name=name):
                self.assertIsNone(validate_session_name(name))

    def test_all_builtin_domains(self):
        for domain in ("架构", "开发", "测试", "审查", "文档", "运维"):
            with self.subTest(domain=domain):
                validate_session_name(f"一级-{domain}")
                validate_session_name(f"二级-{domain}-01")

    def test_custom_domain_format(self):
        # 领域登记由独立校验负责，命名格式不硬编码领域白名单。
        validate_session_name("一级-数据")
        validate_session_name("二级-数据-01")

    def test_invalid_structure(self):
        for name in ("", "主会话-01", "一级", "一级-", "一级-开发-01",
                     "二级-开发", "二级--01", "二级-开发-1", "二级-开发-001",
                     "二级-开发-aa", "三级-开发-01", "一级-开-发"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    validate_session_name(name)

    def test_whitespace_and_trailing_newline(self):
        for name in (" 主会话", "主会话\n", "一级-开发\n", "二级-开发-01\n",
                     "一级-开 发", "一级-开\t发", "一级-开\u3000发", "二级-开\n发-01"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    validate_session_name(name)

    def test_non_string_rejected(self):
        for name in (None, 1, True, b"main", [], {}):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    validate_session_name(name)

    def test_duplicate_names_at_each_level(self):
        for name in ("主会话", "一级-开发", "二级-开发-01"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "已登记"):
                    validate_session_name(name, {name})

    def test_new_name_does_not_mutate_registry(self):
        existing = {"主会话", "一级-开发", "二级-开发-01"}
        before = existing.copy()
        validate_session_name("二级-开发-02", existing)
        self.assertEqual(existing, before)

    def test_duplicate_failure_does_not_mutate_registry(self):
        existing = ["主会话"]
        with self.assertRaises(ValueError):
            validate_session_name("主会话", existing)
        self.assertEqual(existing, ["主会话"])

    def test_digit_semantics_match_contract(self):
        # 契约使用 Python 正则的 \d，保留其 Unicode 十进制数字语义。
        validate_session_name("二级-开发-０１")
        with self.assertRaises(ValueError):
            validate_session_name("二级-开发-①②")

    def test_invalid_name_collection_has_validation_error_at_both_entries(self):
        for existing in (None, 1, True, "", "一级-测试", b"", bytearray()):
            for validator in (validate_session_name, validate_session_domain):
                with self.subTest(existing=existing, validator=validator.__name__):
                    with self.assertRaisesRegex(ValueError, "名称集合"):
                        validator("一级-开发", existing)

    def test_collections_preserve_exact_duplicate_membership(self):
        mapping = {"一级-开发扩展": {"goal": "existing"}}
        for existing in (["一级-开发扩展"], ("一级-开发扩展",),
                         {"一级-开发扩展"}, frozenset(("一级-开发扩展",)),
                         mapping, mapping.keys()):
            for validator in (validate_session_name, validate_session_domain):
                with self.subTest(existing=type(existing).__name__,
                                  validator=validator.__name__):
                    before = list(existing)
                    self.assertIsNone(validator("一级-开发", existing))
                    with self.assertRaisesRegex(ValueError, "已登记"):
                        validator("一级-开发扩展", existing)
                    self.assertEqual(list(existing), before)
