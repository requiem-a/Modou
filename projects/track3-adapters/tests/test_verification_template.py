import unittest
from pathlib import Path
from verification_template import VERIFY_TEMPLATE, validate_verify_template


class VerificationTemplateTests(unittest.TestCase):
    def test_canonical_template_covers_all_gates_and_feature_map(self):
        validate_verify_template(VERIFY_TEMPLATE)
        path = Path(__file__).resolve().parents[1] / "templates" / "VERIFY.md"
        self.assertEqual(path.read_text(encoding="utf-8"), VERIFY_TEMPLATE)
        self.assertTrue(VERIFY_TEMPLATE.startswith("# Modou "))

    def test_missing_gate_or_safety_rule_is_rejected(self):
        for marker in ("## Doctor", "| Feature / acceptance |", "无证据不得报告完成",
                       "observe 只记录 would-accept", "不可逆动作先取得明确授权"):
            with self.subTest(marker=marker):
                with self.assertRaises(ValueError):
                    validate_verify_template(VERIFY_TEMPLATE.replace(marker, "removed", 1))

    def test_only_markdown_line_endings_can_separate_gates(self):
        for ending in ("\n", "\r\n", "\r"):
            with self.subTest(valid=repr(ending)):
                validate_verify_template(VERIFY_TEMPLATE.replace("\n", ending))
        for separator in ("\x85", "\u2028", "\u2029"):
            with self.subTest(invalid=repr(separator)):
                with self.assertRaisesRegex(ValueError, "按顺序且各一次"):
                    validate_verify_template(VERIFY_TEMPLATE.replace("\n", separator))
            # 分隔字符在普通段落中仍是内容，不能无条件禁止。
            validate_verify_template(VERIFY_TEMPLATE + f"\n普通{separator}说明\n")

    def test_similar_or_inline_heading_cannot_replace_gate(self):
        for replacement in ("## DoctorExtra", "### Doctor", "正文提到 ## Doctor"):
            with self.subTest(replacement=replacement):
                with self.assertRaisesRegex(ValueError, "按顺序且各一次"):
                    validate_verify_template(VERIFY_TEMPLATE.replace("## Doctor", replacement))

    def test_code_indented_safety_rule_cannot_replace_visible_rule(self):
        for marker in ("无证据不得报告完成", "observe 只记录 would-accept",
                       "不可逆动作先取得明确授权"):
            missing = VERIFY_TEMPLATE.replace(marker, "此处缺失规则")
            for indent in ("", " ", "  ", "   ", "    ", "\t", " \t"):
                with self.subTest(marker=marker, indent=repr(indent)):
                    text = missing + f"\n{indent}{marker}\n"
                    if indent in ("    ", "\t", " \t"):
                        with self.assertRaisesRegex(ValueError, "缺少必需流程"):
                            validate_verify_template(text)
                    else:
                        validate_verify_template(text)
        validate_verify_template(VERIFY_TEMPLATE + "\n    普通代码示例\n")

    def test_atx_heading_spacing_and_closing_hashes_preserve_gate_names(self):
        for heading in ("## Doctor #", "## Doctor ###  ", "##\tDoctor\t##", "##  Doctor"):
            with self.subTest(valid=heading):
                validate_verify_template(VERIFY_TEMPLATE.replace("## Doctor", heading))
        closed = "\n".join(line + " ###" if line.startswith("## ") else line
                           for line in VERIFY_TEMPLATE.splitlines())
        validate_verify_template(closed)
        for heading in ("## Doctor###", "## Doctor ## extra", "##Doctor ##"):
            with self.subTest(invalid=heading):
                with self.assertRaisesRegex(ValueError, "按顺序且各一次"):
                    validate_verify_template(VERIFY_TEMPLATE.replace("## Doctor", heading))
        with self.assertRaisesRegex(ValueError, "按顺序且各一次"):
            validate_verify_template(VERIFY_TEMPLATE + "\n## Doctor ###\n")

    def test_heading_names_preserve_unicode_trailing_characters(self):
        for gate in ("Launch", "Doctor", "Drive", "Evidence", "Cleanup"):
            for suffix in ("\u00a0", "\u2003", "\u3000"):
                for closing in ("", " ###"):
                    with self.subTest(gate=gate, suffix=repr(suffix), closing=closing):
                        changed = VERIFY_TEMPLATE.replace(
                            f"## {gate}\n", f"## {gate}{suffix}{closing}\n")
                        with self.assertRaisesRegex(ValueError, "按顺序且各一次"):
                            validate_verify_template(changed)
            for suffix in (" \t", " \t### \t"):
                with self.subTest(gate=gate, valid=repr(suffix)):
                    validate_verify_template(VERIFY_TEMPLATE.replace(
                        f"## {gate}\n", f"## {gate}{suffix}\n"))

    def test_code_indented_heading_cannot_supply_required_gate(self):
        for indent in ("", " ", "  ", "   ", "    ", "\t"):
            with self.subTest(indent=repr(indent)):
                text = VERIFY_TEMPLATE.replace("## Doctor", indent + "## Doctor")
                if indent in ("    ", "\t"):
                    with self.assertRaisesRegex(ValueError, "按顺序且各一次"):
                        validate_verify_template(text)
                else:
                    validate_verify_template(text)
        # 独立缩进代码示例不应被当作重复的真实验证门。
        validate_verify_template(VERIFY_TEMPLATE + "\n    ## Doctor\n")
        # Evidence 的边界也必须使用真实标题的位置。
        validate_verify_template("    ## Cleanup\n\n" + VERIFY_TEMPLATE)

    def test_duplicate_or_reordered_gates_are_rejected(self):
        reordered = VERIFY_TEMPLATE.replace("## Doctor", "## Swap")
        reordered = reordered.replace("## Drive", "## Doctor").replace("## Swap", "## Drive")
        for text in (VERIFY_TEMPLATE + "\n## Doctor\n", reordered):
            with self.subTest(text=text[-35:]):
                with self.assertRaisesRegex(ValueError, "按顺序且各一次"):
                    validate_verify_template(text)

    def test_gate_content_may_be_customized_without_changing_structure(self):
        customized = VERIFY_TEMPLATE.replace(
            "## Doctor\n", "## Doctor\n\n- 本项目检查本地测试工具与隔离目录。\n")
        validate_verify_template(customized)

    def test_feature_map_must_be_a_real_table_with_data(self):
        header = "| Feature / acceptance | Implementation | Test command | Exit code / result | Evidence |"
        separator = "| --- | --- | --- | --- | --- |"
        row = "| story | module | command | 0 / pass | report |"
        valid = VERIFY_TEMPLATE.replace(
            "| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 |",
            row)
        validate_verify_template(valid)
        bad_variants = (
            valid.replace(header, "feature map: " + header),
            valid.replace(separator, "| --- | --- | --- | --- |"),
            valid.replace(row, ""),
            valid.replace(row, "| story | module | | 0 / pass | report |"),
        )
        for text in bad_variants:
            with self.subTest(text=text[text.find(header):text.find(header) + 90]):
                with self.assertRaises(ValueError):
                    validate_verify_template(text)

    def test_every_feature_map_row_must_have_five_nonempty_cells(self):
        row = "| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 |"
        valid_second = "| second | module | command | 0 / pass | evidence |"
        cases = (
            VERIFY_TEMPLATE.replace(row, row + "\n" + valid_second),
            VERIFY_TEMPLATE.replace(row, row + "\n| second | module | | 0 / pass | evidence |"),
            VERIFY_TEMPLATE.replace(row, row + "\n| second | module | command | 0 / pass |"),
            VERIFY_TEMPLATE.replace(row, "|| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 |"),
            VERIFY_TEMPLATE.replace(row, "| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 ||"),
        )
        validate_verify_template(cases[0])
        for text in cases[1:]:
            with self.subTest(text=text[-80:]):
                with self.assertRaisesRegex(ValueError, "每行必须有五列"):
                    validate_verify_template(text)

    def test_indented_code_row_cannot_substitute_for_feature_evidence(self):
        row = next(line for line in VERIFY_TEMPLATE.splitlines()
                   if line.startswith("| 示例：入口引用规范"))
        for indent in ("    ", "\t", " \t"):
            with self.subTest(indent=repr(indent)):
                code_row = indent + "| code example | module | command | 0 / pass | report |"
                changed = VERIFY_TEMPLATE.replace(row, code_row)
                with self.assertRaisesRegex(ValueError, "至少需要一行五列非空数据"):
                    validate_verify_template(changed)

    def test_code_indented_pipe_after_feature_table_is_not_a_table_row(self):
        row = next(line for line in VERIFY_TEMPLATE.splitlines()
                   if line.startswith("| 示例：入口引用规范"))
        for prefix in ("", " ", "  ", "   ", "    ", "\t", " \t"):
            with self.subTest(prefix=repr(prefix)):
                text = VERIFY_TEMPLATE.replace(
                    row + "\n", row + "\n" + prefix + "| code sample | ignored |\n", 1)
                if prefix in ("    ", "\t", " \t"):
                    validate_verify_template(text)
                else:
                    with self.assertRaisesRegex(ValueError, "每行必须有五列"):
                        validate_verify_template(text)

    def test_blank_line_ends_feature_map_before_pipe_paragraph(self):
        row = next(line for line in VERIFY_TEMPLATE.splitlines()
                   if line.startswith("| 示例：入口引用规范"))
        for indent in (" ", "   "):
            with self.subTest(indent=repr(indent)):
                paragraph = f"{indent}| ordinary paragraph text\n"
                text = VERIFY_TEMPLATE.replace(row + "\n", row + "\n\n" + paragraph, 1)
                validate_verify_template(text)
                adjacent = VERIFY_TEMPLATE.replace(row + "\n", row + "\n" + paragraph, 1)
                with self.assertRaisesRegex(ValueError, "每行必须有五列"):
                    validate_verify_template(adjacent)

    def test_feature_cells_can_contain_escaped_pipe(self):
        original = "| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 |"
        escaped = "| story | module | `check \\| verify` | 0 / pass | report \\| trace |"
        validate_verify_template(VERIFY_TEMPLATE.replace(original, escaped))

    def test_feature_cells_can_contain_escaped_backslash_before_pipe(self):
        original = "| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 |"
        escaped = r"| story | module | `path \\\| check` | 0 / pass | report |"
        validate_verify_template(VERIFY_TEMPLATE.replace(original, escaped))
        # 偶数个反斜线会互相转义，后面的竖线仍是列分隔符。
        unescaped_separator = r"| story | module | `path \\| check` | 0 / pass | report |"
        with self.assertRaisesRegex(ValueError, "每行必须有五列"):
            validate_verify_template(VERIFY_TEMPLATE.replace(original, unescaped_separator))

    def test_backslash_parity_controls_pipe_escaping(self):
        from verification_template import _split_table_row

        for count, expected in ((0, 6), (1, 5), (2, 6), (3, 5), (4, 6)):
            with self.subTest(backslashes=count):
                row = "|a|b|c " + "\\" * count + "| d|e|f|"
                self.assertEqual(len(_split_table_row(row)), expected)

    def test_escaped_final_pipe_cannot_close_a_feature_row(self):
        from verification_template import _split_table_row

        original = next(line for line in VERIFY_TEMPLATE.splitlines()
                        if line.startswith("| 示例：入口引用规范"))
        for count in range(5):
            with self.subTest(backslashes=count):
                row = "| story | module | command | 0 / pass | report" + "\\" * count + "|"
                changed = VERIFY_TEMPLATE.replace(original, row)
                if count % 2:
                    self.assertEqual(_split_table_row(row), [])
                    with self.assertRaisesRegex(ValueError, "每行必须有五列"):
                        validate_verify_template(changed)
                else:
                    self.assertEqual(len(_split_table_row(row)), 5)
                    validate_verify_template(changed)

    def test_separator_accepts_alignment_but_rejects_extra_columns_and_bad_colons(self):
        separator = "| --- | --- | --- | --- | --- |"
        for valid in ("| :- | -: | :-: | ---- | - |",
                      " :--- | ---: | :---: | --- | --- "):
            with self.subTest(valid=valid):
                validate_verify_template(VERIFY_TEMPLATE.replace(separator, valid))
        for invalid in ("|| --- | --- | --- | --- | --- |",
                        "| --- | --- | --- | --- | --- ||",
                        "| -:- | --- | --- | --- | --- |",
                        "| -- -- | --- | --- | --- | --- |",
                        "| ::--- | --- | --- | --- | --- |",
                        "    | --- | --- | --- | --- | --- |",
                        "|\u00a0--- | --- | --- | --- | --- |",
                        "|\u2003--- | --- | --- | --- | --- |",
                        "|\u3000--- | --- | --- | --- | --- |"):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "分隔行无效"):
                    validate_verify_template(VERIFY_TEMPLATE.replace(separator, invalid))

    def test_repeated_separator_cannot_count_as_feature_data(self):
        separator = "| --- | --- | --- | --- | --- |"
        row = "| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 |"
        text = VERIFY_TEMPLATE.replace(row, separator)
        with self.assertRaisesRegex(ValueError, "不能重复分隔行"):
            validate_verify_template(text)

    def test_equivalent_separator_rows_cannot_supply_feature_evidence(self):
        row = next(line for line in VERIFY_TEMPLATE.splitlines()
                   if line.startswith("| 示例：入口引用规范"))
        for delimiter in ("| :--- | ---: | :---: | ---- | - |",
                          "|---|---|---|---|---|",
                          "| - | - | - | - | - |"):
            for replacement in (delimiter, row + "\n" + delimiter):
                with self.subTest(replacement=replacement):
                    with self.assertRaisesRegex(ValueError, "不能重复分隔行"):
                        validate_verify_template(VERIFY_TEMPLATE.replace(row, replacement))
        # 某列允许短横线内容；仅整行均为分隔语法时拒绝。
        validate_verify_template(VERIFY_TEMPLATE.replace(
            row, "| feature | module | command | --- | report |"))

    def test_feature_map_must_belong_to_evidence_gate(self):
        header = "| Feature / acceptance | Implementation | Test command | Exit code / result | Evidence |"
        start = VERIFY_TEMPLATE.index(header)
        end = VERIFY_TEMPLATE.index("\n\n## Cleanup", start)
        table = VERIFY_TEMPLATE[start:end]
        without_table = VERIFY_TEMPLATE[:start] + VERIFY_TEMPLATE[end:]
        for section in ("Launch", "Doctor", "Drive", "Cleanup"):
            with self.subTest(section=section):
                moved = without_table.replace(
                    f"## {section}\n", f"## {section}\n\n{table}\n")
                with self.assertRaisesRegex(ValueError, "必须位于 Evidence"):
                    validate_verify_template(moved)
        restored = without_table.replace("## Evidence\n", f"## Evidence\n\n{table}\n")
        validate_verify_template(restored)

    def test_code_indented_table_cannot_supply_feature_map(self):
        header = "| Feature / acceptance | Implementation | Test command | Exit code / result | Evidence |"
        start = VERIFY_TEMPLATE.index(header)
        end = VERIFY_TEMPLATE.index("\n\n## Cleanup", start)
        table = VERIFY_TEMPLATE[start:end]
        for indent in ("", " ", "  ", "   ", "    ", "\t"):
            with self.subTest(indent=repr(indent)):
                indented = "\n".join(indent + line for line in table.splitlines())
                text = VERIFY_TEMPLATE.replace(table, indented)
                if indent in ("    ", "\t"):
                    with self.assertRaisesRegex(ValueError, "唯一的 Markdown 表头"):
                        validate_verify_template(text)
                else:
                    validate_verify_template(text)
        # 缩进代码中的同名表格也不能把真实表头误判为重复。
        example = "\n".join("    " + line for line in table.splitlines())
        validate_verify_template(VERIFY_TEMPLATE + "\n" + example + "\n")

    def test_fenced_example_cannot_supply_required_gates_or_feature_map(self):
        for fence in ("```", "~~~", "````"):
            with self.subTest(fence=fence):
                wrapped = fence + "markdown\n" + VERIFY_TEMPLATE + "\n" + fence
                with self.assertRaisesRegex(ValueError, "必须按顺序"):
                    validate_verify_template(wrapped)

    def test_feature_table_cannot_bridge_fenced_code_block(self):
        header = "| Feature / acceptance | Implementation | Test command | Exit code / result | Evidence |"
        separator = "| --- | --- | --- | --- | --- |"
        for fence in ("```", "~~~"):
            for boundary in (header, separator):
                with self.subTest(fence=fence, boundary=boundary):
                    interrupted = VERIFY_TEMPLATE.replace(
                        boundary + "\n", boundary + f"\n{fence}\nexample\n{fence}\n")
                    with self.assertRaises(ValueError):
                        validate_verify_template(interrupted)
            validate_verify_template(VERIFY_TEMPLATE.replace(
                "## Evidence\n", f"## Evidence\n\n{fence}\nexample\n{fence}\n"))

    def test_fenced_duplicate_is_ignored_but_unclosed_fence_hides_required_content(self):
        duplicate = VERIFY_TEMPLATE + "\n~~~markdown\n## Doctor\n" + \
            "| Feature / acceptance | Implementation | Test command | Exit code / result | Evidence |\n~~~\n"
        validate_verify_template(duplicate)
        hidden = VERIFY_TEMPLATE.split("## Cleanup", 1)[0] + \
            "~~~markdown\n## Cleanup\n" + VERIFY_TEMPLATE.split("## Cleanup", 1)[1]
        with self.assertRaises(ValueError):
            validate_verify_template(hidden)


if __name__ == "__main__":
    unittest.main()
