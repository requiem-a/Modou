import sys
import unittest
from unittest.mock import patch

from agentspec_core import validate_acceptance_result, validate_passing_test_evidence


class AcceptanceResultTests(unittest.TestCase):
    def test_nul_command_rejected_before_regex_and_exit_checks(self):
        for command in ("\x00check", "python3\x00 check.py", "check\x00"):
            for exit_code in (0, 1):
                with self.subTest(command=command, exit_code=exit_code):
                    with patch("agentspec_core.re.compile") as compile_pattern:
                        with self.assertRaises(ValueError) as raised:
                            validate_acceptance_result(command, exit_code, "", output_pattern="[")
                        self.assertIn("NUL", str(raised.exception))
                        compile_pattern.assert_not_called()

    def test_nul_in_output_can_be_matched_as_data(self):
        self.assertIsNone(validate_acceptance_result(
            "python3 check.py", 0, "before\x00after", output_pattern=r"before\x00after"))

    def test_default_success_and_explicit_output_match(self):
        self.assertIsNone(validate_acceptance_result("python3 check.py", 0, ""))
        self.assertIsNone(validate_acceptance_result(
            "python3 check.py", 0, "开始\n验证通过: 12\n", output_pattern=r"验证通过: \d+"))

    def test_exit_code_or_output_mismatch_rejected(self):
        for code, output in ((1, "通过"), (0, "失败")):
            with self.subTest(code=code, output=output):
                with self.assertRaises(ValueError):
                    validate_acceptance_result("python3 check.py", code, output,
                                               output_pattern="通过")

    def test_explicit_negative_test_does_not_weaken_success_evidence_gate(self):
        self.assertIsNone(validate_acceptance_result(
            "python3 invalid_input.py", 2, "invalid", expected_exit_code=2,
            output_pattern="invalid"))
        with self.assertRaises(ValueError):
            validate_passing_test_evidence("python3 invalid_input.py", 2)

    def test_command_and_output_types(self):
        for command, output in (("", ""), (" \t", ""), (None, ""),
                                ([], ""), ("check", None), ("check", b"pass")):
            with self.subTest(command=command, output=output):
                with self.assertRaises(ValueError):
                    validate_acceptance_result(command, 0, output)

    def test_exit_codes_are_exact_integers(self):
        for value in (None, True, False, 0.0, "0", [], {}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_acceptance_result("check", value, "")
                with self.assertRaises(ValueError):
                    validate_acceptance_result("check", 0, "", expected_exit_code=value)

    def test_invalid_regex_and_pattern_types_rejected(self):
        for pattern in ("", "[", "(", 1, [], b"pass"):
            with self.subTest(pattern=pattern):
                with self.assertRaises(ValueError):
                    validate_acceptance_result("check", 0, "pass", output_pattern=pattern)

    def test_line_anchors_require_explicit_multiline_flag(self):
        output = "启动\n通过\n结束"
        with self.assertRaisesRegex(ValueError, "不匹配"):
            validate_acceptance_result("check", 0, output, output_pattern="^通过$")
        self.assertIsNone(validate_acceptance_result(
            "check", 0, output, output_pattern="(?m)^通过$"))

    def test_dot_requires_explicit_dotall_flag_to_cross_newline(self):
        with self.assertRaisesRegex(ValueError, "不匹配"):
            validate_acceptance_result("check", 0, "开始\n结束", output_pattern="开始.*结束")
        self.assertIsNone(validate_acceptance_result(
            "check", 0, "开始\n结束", output_pattern="(?s)开始.*结束"))

    def test_absolute_end_anchor_rejects_trailing_newline(self):
        self.assertIsNone(validate_acceptance_result(
            "check", 0, "通过\n", output_pattern="^通过$"))
        self.assertIsNone(validate_acceptance_result(
            "check", 0, "通过", output_pattern=r"\A通过\Z"))
        for output in ("通过\n", "前缀通过", "通过后缀"):
            with self.subTest(output=output):
                with self.assertRaisesRegex(ValueError, "不匹配"):
                    validate_acceptance_result("check", 0, output, output_pattern=r"\A通过\Z")

    def test_zero_width_match_is_valid_when_pattern_condition_holds(self):
        self.assertIsNone(validate_acceptance_result("check", 0, "", output_pattern=r"\A\Z"))
        self.assertIsNone(validate_acceptance_result(
            "check", 0, "通过", output_pattern="(?=通过)"))
        with self.assertRaisesRegex(ValueError, "不匹配"):
            validate_acceptance_result("check", 0, "失败", output_pattern="(?=通过)")

    def test_oversized_regex_repetition_is_a_validation_error(self):
        with self.assertRaisesRegex(ValueError, "模式无效"):
            validate_acceptance_result("check", 0, "a",
                                       output_pattern="a{99999999999999999999999999999}")

    def test_output_limit_is_inclusive_and_counts_unicode_characters(self):
        self.assertIsNone(validate_acceptance_result("check", 0, "通过", max_output_chars=2))
        self.assertIsNone(validate_acceptance_result("check", 0, "", max_output_chars=0))
        with self.assertRaisesRegex(ValueError, "输出超过"):
            validate_acceptance_result("check", 0, "通过", max_output_chars=1)

    def test_command_limit_is_inclusive_and_counts_unicode_characters(self):
        self.assertIsNone(validate_acceptance_result(
            "检查", 0, "", max_command_chars=2))
        with self.assertRaisesRegex(ValueError, "命令超过"):
            validate_acceptance_result("检查", 0, "", max_command_chars=1)
        with self.assertRaisesRegex(ValueError, "命令超过"):
            validate_acceptance_result("check", 0, "", max_command_chars=0)

    def test_pattern_limit_includes_exact_boundary(self):
        self.assertIsNone(validate_acceptance_result(
            "check", 0, "通过", output_pattern="通过", max_pattern_chars=2))
        self.assertIsNone(validate_acceptance_result("check", 0, "", max_pattern_chars=0))
        for limit in (0, 1):
            with self.subTest(limit=limit):
                with self.assertRaisesRegex(ValueError, "模式超过"):
                    validate_acceptance_result(
                        "check", 0, "通过", output_pattern="通过", max_pattern_chars=limit)

    def test_invalid_limits_rejected_even_without_output_pattern(self):
        for name in ("max_command_chars", "max_output_chars", "max_pattern_chars"):
            for value in (True, False, -1, 1.0, "2", [], {}):
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        validate_acceptance_result("check", 0, "", **{name: value})

    def test_limits_reject_before_regex_compilation(self):
        for command, output, limits in (
                ("long command", "", {"max_command_chars": 1}),
                ("check", "aaaa", {"max_output_chars": 1}),
                ("check", "", {"max_pattern_chars": 1})):
            with self.subTest(limits=limits):
                with patch("agentspec_core.re.compile") as compile_pattern:
                    with self.assertRaises(ValueError):
                        validate_acceptance_result(
                            command, 0, output, output_pattern="(a+)+$", **limits)
                    compile_pattern.assert_not_called()

    def test_exit_mismatch_rejects_before_regex_compilation(self):
        with patch("agentspec_core.re.compile") as compile_pattern:
            with self.assertRaises(ValueError) as raised:
                validate_acceptance_result("check", 1, "output", expected_exit_code=0,
                                            output_pattern="[")
            self.assertIn("退出码", str(raised.exception))
            compile_pattern.assert_not_called()

    def test_deeply_nested_regex_is_a_validation_error(self):
        depth = sys.getrecursionlimit()
        pattern = "(" * depth + "a" + ")" * depth
        with self.assertRaisesRegex(ValueError, "模式无效"):
            validate_acceptance_result("check", 0, "a", output_pattern=pattern)

    def test_bad_pattern_shape_precedes_exit_mismatch(self):
        for pattern in ([], "", 1):
            with self.subTest(pattern=pattern):
                with patch("agentspec_core.re.compile") as compile_pattern:
                    with self.assertRaises(ValueError) as raised:
                        validate_acceptance_result("check", 1, "x", output_pattern=pattern)
                    self.assertIn("输出模式须", str(raised.exception))
                    compile_pattern.assert_not_called()

    def test_length_violations_precede_exit_mismatch(self):
        for limits, message in (({"max_command_chars": 1}, "命令超过"),
                                ({"max_output_chars": 0}, "输出超过"),
                                ({"max_pattern_chars": 2}, "模式超过")):
            with self.subTest(limits=limits):
                with patch("agentspec_core.re.compile") as compile_pattern:
                    with self.assertRaises(ValueError) as raised:
                        validate_acceptance_result("check", 1, "x", output_pattern="long",
                                                   **limits)
                    self.assertIn(message, str(raised.exception))
                    compile_pattern.assert_not_called()

    def test_regex_search_recursion_error_is_translated(self):
        with patch("agentspec_core.re.compile") as compile_pattern:
            compile_pattern.return_value.search.side_effect = RecursionError("depth")
            with self.assertRaises(ValueError) as raised:
                validate_acceptance_result("check", 0, "a", output_pattern="a")
            self.assertIn("递归过深", str(raised.exception))
            compile_pattern.return_value.search.assert_called_once_with("a")
