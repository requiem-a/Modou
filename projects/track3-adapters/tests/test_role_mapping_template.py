import unittest
from pathlib import Path

from role_mapping_template import ROLE_MAPPING_TEMPLATE, validate_role_mapping


class RoleMappingTemplateTests(unittest.TestCase):
    def test_checked_in_template_matches_canonical_content(self):
        path = Path(__file__).resolve().parents[1] / "templates" / "ROLE-MAP.md"
        self.assertEqual(path.read_text(encoding="utf-8"), ROLE_MAPPING_TEMPLATE)
        validate_role_mapping(ROLE_MAPPING_TEMPLATE)

    def test_reject_missing_mapping_fields_escalation_or_secret_rule(self):
        for marker in ("Site / provider", "Fallback", "连续失败 2 次",
                       "停止自动重试并升级", "不得在此记录密钥或凭据"):
            with self.subTest(marker=marker):
                with self.assertRaises(ValueError):
                    validate_role_mapping(ROLE_MAPPING_TEMPLATE.replace(marker, "removed"))

    def test_only_markdown_line_endings_can_separate_mapping_rows(self):
        for ending in ("\n", "\r\n", "\r"):
            with self.subTest(valid=repr(ending)):
                validate_role_mapping(ROLE_MAPPING_TEMPLATE.replace("\n", ending))
        for separator in ("\x85", "\u2028", "\u2029"):
            with self.subTest(invalid=repr(separator)):
                with self.assertRaisesRegex(ValueError, "唯一的完整表头"):
                    validate_role_mapping(ROLE_MAPPING_TEMPLATE.replace("\n", separator))
            validate_role_mapping(ROLE_MAPPING_TEMPLATE + f"\n普通{separator}说明\n")

    def test_reject_single_role_policy_drift(self):
        for line in ROLE_MAPPING_TEMPLATE.splitlines():
            if line.startswith(("| 主会话", "| 一级", "| 二级")):
                with self.subTest(role=line.split("|")[1]):
                    changed = ROLE_MAPPING_TEMPLATE.replace(
                        line, line.replace("连续失败 2 次", "连续失败 3 次"))
                    with self.assertRaisesRegex(ValueError, "策略发生漂移"):
                        validate_role_mapping(changed)

    def test_reject_incomplete_duplicate_or_empty_role_row(self):
        row = next(line for line in ROLE_MAPPING_TEMPLATE.splitlines()
                   if line.startswith("| 二级"))
        for replacement in ("", row + "\n" + row,
                            row.replace("`<configured-model>`", "")):
            with self.subTest(replacement=replacement[:30]):
                with self.assertRaises(ValueError):
                    validate_role_mapping(ROLE_MAPPING_TEMPLATE.replace(row, replacement))

    def test_accept_filled_site_and_model_in_template(self):
        text = ROLE_MAPPING_TEMPLATE.replace("<configured-site>", "local-site")
        text = text.replace("<configured-model>", "project-approved-model")
        validate_role_mapping(text)

    def test_separator_uses_six_markdown_cells_instead_of_exact_spacing(self):
        separator = "| --- | --- | --- | --- | --- | --- |"
        for valid in ("|---|---|---|---|---|---|",
                      "| :--- | ---: | :---: | ---- | - | --- |"):
            with self.subTest(valid=valid):
                validate_role_mapping(ROLE_MAPPING_TEMPLATE.replace(separator, valid))
        for invalid in ("", "| --- | --- | --- | --- | --- |",
                        "|| --- | --- | --- | --- | --- | --- |",
                        "| -:- | --- | --- | --- | --- | --- |",
                        "| -- -- | --- | --- | --- | --- | --- |",
                        r"| \--- | --- | --- | --- | --- | --- |",
                        r"| --- \| --- | --- | --- | --- | --- |",
                        "| \u00a0--- | --- | --- | --- | --- | --- |",
                        "| \u2003--- | --- | --- | --- | --- | --- |",
                        "| \u3000--- | --- | --- | --- | --- | --- |"):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "分隔行无效"):
                    validate_role_mapping(ROLE_MAPPING_TEMPLATE.replace(separator, invalid))

    def test_code_indented_table_cannot_supply_role_mapping(self):
        start = ROLE_MAPPING_TEMPLATE.index("| Role / domain")
        end = ROLE_MAPPING_TEMPLATE.index("\n\n## 使用约束", start)
        table = ROLE_MAPPING_TEMPLATE[start:end]
        for indent in ("", " ", "  ", "   ", "    ", "\t"):
            with self.subTest(indent=repr(indent)):
                indented = "\n".join(indent + line for line in table.splitlines())
                text = ROLE_MAPPING_TEMPLATE.replace(table, indented)
                if indent in ("    ", "\t"):
                    with self.assertRaisesRegex(ValueError, "缺少路由/升级约束"):
                        validate_role_mapping(text)
                else:
                    validate_role_mapping(text)
        example = "\n".join("    " + line for line in table.splitlines())
        validate_role_mapping(ROLE_MAPPING_TEMPLATE + "\n" + example + "\n")

    def test_code_indented_role_row_cannot_supply_required_role(self):
        row = next(line for line in ROLE_MAPPING_TEMPLATE.splitlines()
                   if line.startswith("| 二级-"))
        text = ROLE_MAPPING_TEMPLATE.replace(row, "    " + row)
        with self.assertRaisesRegex(ValueError, "必须包含主会话、一级和二级"):
            validate_role_mapping(text)

    def test_blank_line_ends_role_table_before_indented_pipe_paragraph(self):
        row = next(line for line in ROLE_MAPPING_TEMPLATE.splitlines()
                   if line.startswith("| 二级-"))
        for indent in (" ", "   "):
            with self.subTest(indent=repr(indent)):
                paragraph = f"{indent}| ordinary paragraph text\n"
                ended = ROLE_MAPPING_TEMPLATE.replace(
                    row + "\n", row + "\n\n" + paragraph, 1)
                validate_role_mapping(ended)
                adjacent = ROLE_MAPPING_TEMPLATE.replace(
                    row + "\n", row + "\n" + paragraph, 1)
                with self.assertRaisesRegex(ValueError, "六个非空字段"):
                    validate_role_mapping(adjacent)

    def test_escaped_pipe_is_content_and_cannot_supply_missing_column(self):
        for count in range(5):
            slashes = "\\" * count
            with self.subTest(backslashes=count):
                # 转义的列分隔符不能把五列表伪装成六列。
                joined = ROLE_MAPPING_TEMPLATE.replace(
                    "`<configured-site>` | `<configured-model>`",
                    f"`<configured-site>` {slashes}| `<configured-model>`")
                # 字段内转义竖线可正常展示，未转义则变成多余列。
                content = ROLE_MAPPING_TEMPLATE.replace(
                    "`<configured-site>`", f"`local{slashes}|approved`")
                valid, invalid = (content, joined) if count % 2 else (joined, content)
                validate_role_mapping(valid)
                with self.assertRaisesRegex(ValueError, "六个非空字段"):
                    validate_role_mapping(invalid)

    def test_role_fields_reject_unicode_whitespace_that_split_table_cells(self):
        row = next(line for line in ROLE_MAPPING_TEMPLATE.splitlines()
                   if line.startswith("| 二级-"))
        for whitespace in ("\u00a0", "\u2003", "\u3000"):
            with self.subTest(whitespace=repr(whitespace)):
                role = "二级-<领域>-<序号>"
                changed = ROLE_MAPPING_TEMPLATE.replace(
                    row, row.replace(role, whitespace + role, 1))
                with self.assertRaisesRegex(ValueError, "策略发生漂移|未知或重复角色"):
                    validate_role_mapping(changed)

    def test_fenced_example_cannot_supply_role_table(self):
        for fence in ("```", "~~~", "````"):
            with self.subTest(fence=fence):
                example = fence + "markdown\n" + ROLE_MAPPING_TEMPLATE + "\n" + fence
                with self.assertRaises(ValueError):
                    validate_role_mapping(example)

    def test_fenced_table_example_does_not_duplicate_live_table(self):
        for opening, closing in (("```markdown", "````"), ("~~~", "~~~~")):
            with self.subTest(opening=opening):
                example = opening + "\n" + ROLE_MAPPING_TEMPLATE + "\n" + closing
                validate_role_mapping(example + "\n" + ROLE_MAPPING_TEMPLATE)

    def test_short_or_wrong_fence_does_not_reactivate_example_table(self):
        for closing in ("```", "~~~~"):
            with self.subTest(closing=closing):
                text = "````markdown\n" + closing + "\n" + ROLE_MAPPING_TEMPLATE
                with self.assertRaises(ValueError):
                    validate_role_mapping(text)

    def test_required_policy_inside_fence_cannot_replace_visible_rule(self):
        for marker in ("不得在此记录密钥或凭据", "停止自动重试并升级"):
            for fence in ("```", "~~~"):
                with self.subTest(marker=marker, fence=fence):
                    hidden = ROLE_MAPPING_TEMPLATE.replace(marker, "此处缺失规则")
                    hidden += f"\n{fence}\n{marker}\n{fence}\n"
                    with self.assertRaisesRegex(ValueError, "缺少路由/升级约束"):
                        validate_role_mapping(hidden)
        validate_role_mapping(ROLE_MAPPING_TEMPLATE + "\n```\n普通示例\n```\n")

    def test_code_indented_policy_cannot_replace_visible_rule(self):
        for marker in ("不得在此记录密钥或凭据", "停止自动重试并升级"):
            missing = ROLE_MAPPING_TEMPLATE.replace(marker, "此处缺失规则")
            for indent in ("", " ", "  ", "   ", "    ", "\t", " \t"):
                with self.subTest(marker=marker, indent=repr(indent)):
                    text = missing + f"\n{indent}{marker}\n"
                    if indent in ("    ", "\t", " \t"):
                        with self.assertRaisesRegex(ValueError, "缺少路由/升级约束"):
                            validate_role_mapping(text)
                    else:
                        validate_role_mapping(text)
        validate_role_mapping(ROLE_MAPPING_TEMPLATE + "\n    普通代码示例\n")

    def test_code_fence_cannot_join_separated_mapping_rows(self):
        header = "| " + " | ".join(("Role / domain", "Site / provider", "Model",
                                     "Allowed task scope", "Fallback", "Failure policy")) + " |"
        first_row = next(line for line in ROLE_MAPPING_TEMPLATE.splitlines()
                         if line.startswith("| 主会话"))
        for fence in ("```", "~~~"):
            for boundary in (header, first_row):
                with self.subTest(fence=fence, boundary=boundary):
                    separated = ROLE_MAPPING_TEMPLATE.replace(
                        boundary + "\n", boundary + f"\n{fence}\nexample\n{fence}\n")
                    with self.assertRaises(ValueError):
                        validate_role_mapping(separated)
            # 正常表外示例不得影响完整表格。
            validate_role_mapping(f"{fence}\nexample\n{fence}\n" + ROLE_MAPPING_TEMPLATE)


if __name__ == "__main__":
    unittest.main()
