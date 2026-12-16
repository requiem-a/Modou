from pathlib import Path
import unittest

from agentspec_core import validate_rule_executor_documentation


class RuleExecutorDocumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = (Path(__file__).resolve().parents[1] / "spec.md").read_text(encoding="utf-8")

    def test_project_spec_matches_actual_executors(self):
        self.assertIsNone(validate_rule_executor_documentation(self.spec))

    def test_missing_or_wrong_executor_rejected(self):
        row = "| session_name | validate_session_name |"
        for replacement in ("", "| session_name | validate_task_schema |"):
            with self.subTest(replacement=replacement):
                with self.assertRaises(ValueError):
                    validate_rule_executor_documentation(self.spec.replace(row, replacement))

    def test_duplicate_unknown_and_malformed_rows_rejected(self):
        row = "| session_name | validate_session_name |"
        for extra in (row, "| unknown_rule | validate_session_name |", "| broken |"):
            with self.subTest(extra=extra):
                with self.assertRaises(ValueError):
                    validate_rule_executor_documentation(self.spec.replace(row, row + "\n" + extra))

    def test_missing_duplicate_heading_or_wrong_input_rejected(self):
        for text in (None, [], "", self.spec + "\n## 规则与执行者完整性\n"):
            with self.subTest(text_type=type(text).__name__):
                with self.assertRaises(ValueError):
                    validate_rule_executor_documentation(text)

    def test_wrong_header_and_unrelated_sections(self):
        with self.assertRaises(ValueError):
            validate_rule_executor_documentation(self.spec.replace("| 规则 | 代码执行者 |", "| 改名 |"))
        self.assertIsNone(validate_rule_executor_documentation(
            self.spec + "\n## 示例\n| 与规则表无关 |\n"))
