from pathlib import Path
import unittest

from agentspec_core import CORE_RULE_EXECUTORS, validate_rule_executor_documentation


class RuleExecutorDocumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = (Path(__file__).resolve().parents[1] / "spec.md").read_text(encoding="utf-8")
        cls.rule_table = "| 规则 | 代码执行者 |\n| --- | --- |\n" + "\n".join(
            f"| {rule} | {executor.__name__} |"
            for rule, executor in CORE_RULE_EXECUTORS.items())

    def test_project_spec_matches_actual_executors(self):
        self.assertIsNone(validate_rule_executor_documentation(self.spec))

    def test_missing_or_wrong_executor_rejected(self):
        row = "| session_name | validate_session_name |"
        for replacement in ("", "| session_name | validate_task_schema |"):
            with self.subTest(replacement=replacement):
                with self.assertRaises(ValueError):
                    validate_rule_executor_documentation(self.spec.replace(row, replacement))

    def test_every_documented_rule_rejects_omission_and_executor_swap(self):
        self.assertIsNone(validate_rule_executor_documentation(self.spec))
        for rule, executor in CORE_RULE_EXECUTORS.items():
            row = f"| {rule} | {executor.__name__} |"
            self.assertEqual(self.spec.count(row), 1)
            other = next(function for function in CORE_RULE_EXECUTORS.values()
                         if function is not executor)
            for replacement in ("", f"| {rule} | {other.__name__} |"):
                changed = self.spec.replace(row, replacement)
                with self.subTest(rule=rule, replacement=replacement):
                    with self.assertRaisesRegex(ValueError, "映射不一致"):
                        validate_rule_executor_documentation(changed)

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

    def test_rule_section_requires_exact_level_two_heading(self):
        heading = "## 规则与执行者完整性"
        for replacement in (heading + "附录", "#" + heading, "说明：" + heading):
            with self.subTest(replacement=replacement):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(self.spec.replace(heading, replacement))
        for text in (self.spec.replace(heading, heading + " \t"),
                     self.spec.replace("\n", "\r\n")):
            self.assertIsNone(validate_rule_executor_documentation(text))

    def test_fenced_examples_do_not_count_as_rule_headings_or_tables(self):
        heading = "## 规则与执行者完整性"
        section = self.spec.split(heading, 1)[1].split("\n## ", 1)[0]
        table = "\n".join(line for line in section.splitlines() if line.startswith("|"))
        self.assertIn(table, self.spec)
        for fence in ("````````", "~~~~"):
            with self.subTest(fence=fence):
                hidden_table = self.spec.replace(table, f"{fence}\n{table}\n{fence}")
                with self.assertRaises(ValueError):
                    validate_rule_executor_documentation(hidden_table)
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(f"{fence}\n{self.spec}\n{fence}")
                example = f"{fence}\n{heading}\n{table}\n{fence}\n"
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_fence_closing_requires_same_marker_and_not_shorter(self):
        heading = "## 规则与执行者完整性"
        section = self.spec.split(heading, 1)[1].split("\n## ", 1)[0]
        table = "\n".join(line for line in section.splitlines() if line.startswith("|"))
        for opening, closing in (("````", "```"), ("~~~~", "~~~"),
                                 ("````", "~~~~"), ("~~~", "```") ):
            text = f"{opening}\n{heading}\n{table}\n{closing}\n" + self.spec
            with self.subTest(opening=opening, closing=closing):
                # 不匹配/较短闭合会继续隐藏后续内容，正式表格不存在时应拒绝。
                with self.assertRaises(ValueError):
                    validate_rule_executor_documentation(text)
        for opening, closing in (("`````", "`````"), ("~~~~", "~~~~~~")):
            text = f"{opening}\n{heading}\n{table}\n{closing}\n" + self.spec
            with self.subTest(opening=opening, closing=closing):
                self.assertIsNone(validate_rule_executor_documentation(text))

    def test_unclosed_fence_cannot_hide_missing_rule_table(self):
        heading = "## 规则与执行者完整性"
        for marker in ("```", "~~~~"):
            text = self.spec.replace(heading, marker + "\n" + heading, 1)
            with self.subTest(marker=marker):
                with self.assertRaises(ValueError):
                    validate_rule_executor_documentation(text)
        # 正式映射已完整出现时，仍须检查文件末尾示例是否真正闭合。
        for marker in ("`", "~"):
            other = "~" if marker == "`" else "`"
            for closing, allowed in (("", False), (marker * 3, False),
                                     (other * 4, False), (marker * 4 + " text", False),
                                     (marker * 4, True), (marker * 5 + "\t", True)):
                text = self.spec + f"\n{marker * 4}python\n示例\n{closing}\n"
                with self.subTest(marker=marker, closing=closing):
                    if allowed:
                        self.assertIsNone(validate_rule_executor_documentation(text))
                    else:
                        with self.assertRaisesRegex(ValueError, "围栏"):
                            validate_rule_executor_documentation(text)
        # 闭合围栏仍只隐藏其中示例；后续正式表格继续参与映射校验。
        prefix = "```python\n" + heading + "\n| 假规则 | missing_executor |\n```\n"
        self.assertIsNone(validate_rule_executor_documentation(prefix + self.spec))

    def test_trailing_fence_closer_at_eof_with_different_line_endings(self):
        for marker in ("`", "~"):
            for line_end in ("\n", "\r", "\r\n"):
                prefix = (self.spec.replace("\n", line_end) + line_end
                          + marker * 4 + "text" + line_end + "示例" + line_end)
                for final_newline in ("", line_end):
                    with self.subTest(marker=marker, line_end=repr(line_end),
                                      final_newline=bool(final_newline)):
                        self.assertIsNone(validate_rule_executor_documentation(
                            prefix + marker * 4 + final_newline))
                        with self.assertRaisesRegex(ValueError, "围栏"):
                            validate_rule_executor_documentation(
                                prefix + marker * 3 + final_newline)

    def test_wrong_header_and_unrelated_sections(self):
        with self.assertRaises(ValueError):
            validate_rule_executor_documentation(self.spec.replace("| 规则 | 代码执行者 |", "| 改名 |"))
        self.assertIsNone(validate_rule_executor_documentation(
            self.spec + "\n## 示例\n| 与规则表无关 |\n"))

    def test_following_sections_cannot_supply_rule_table(self):
        for heading in ("# 示例", "##\t示例", "   ## 示例", "##"):
            with self.subTest(heading=heading):
                text = f"## 规则与执行者完整性\n\n{heading}\n{self.rule_table}\n"
                with self.assertRaisesRegex(ValueError, "表头"):
                    validate_rule_executor_documentation(text)

    def test_following_sections_do_not_pollute_valid_rule_table(self):
        for heading in ("# 示例", "##\t示例", "   ## 示例", "##"):
            with self.subTest(heading=heading):
                self.assertIsNone(validate_rule_executor_documentation(
                    f"## 规则与执行者完整性\n{self.rule_table}\n\n{heading}\n| 与规则表无关 |\n"))
        self.assertIsNone(validate_rule_executor_documentation(
            f"## 规则与执行者完整性\n### 执行者\n{self.rule_table}\n"))

    def test_indented_code_cannot_supply_rule_table(self):
        for indent in ("    ", "        ", "\t", " \t"):
            with self.subTest(indent=repr(indent)):
                table = "\n".join(indent + line for line in self.rule_table.splitlines())
                with self.assertRaisesRegex(ValueError, "表头"):
                    validate_rule_executor_documentation(
                        f"## 规则与执行者完整性\n\n{table}\n")

    def test_visible_table_indentation_and_indented_examples(self):
        for spaces in range(4):
            table = "\n".join(" " * spaces + line for line in self.rule_table.splitlines())
            for indent in ("    ", "\t", " \t"):
                with self.subTest(spaces=spaces, indent=repr(indent)):
                    self.assertIsNone(validate_rule_executor_documentation(
                        f"## 规则与执行者完整性\n\n{table}\n\n{indent}| 示例 |\n"))

    def test_rule_table_rows_cannot_be_stitched_across_blocks(self):
        lines = self.rule_table.splitlines()
        for split in (1, 2, len(lines) - 1):
            for gap in ("", "说明文字", "### 说明", "```\n示例\n```", "~~~\n示例\n~~~"):
                with self.subTest(split=split, gap=gap):
                    table = "\n".join(lines[:split] + [gap] + lines[split:])
                    with self.assertRaisesRegex(ValueError, "跨块拼接"):
                        validate_rule_executor_documentation(
                            f"## 规则与执行者完整性\n{table}\n")

    def test_intact_rule_table_allows_surrounding_prose_and_examples(self):
        for surrounding in ("说明文字", "```\n| 示例 |\n```", "~~~\n| 示例 |\n~~~"):
            with self.subTest(surrounding=surrounding):
                self.assertIsNone(validate_rule_executor_documentation(
                    f"## 规则与执行者完整性\n{surrounding}\n\n{self.rule_table}\n\n{surrounding}\n"))

    def test_preformatted_html_cannot_supply_rule_table(self):
        source = f"## 规则与执行者完整性\n<pre>\n{self.rule_table}\n</pre>\n"
        with self.assertRaisesRegex(ValueError, "表头"):
            validate_rule_executor_documentation(source)
        valid = f"## 规则与执行者完整性\n{self.rule_table}\n<pre>\n| 示例 |\n</pre>\n"
        self.assertIsNone(validate_rule_executor_documentation(valid))

    def test_html_comments_cannot_supply_or_pollute_rule_table(self):
        for comment in (f"<!--\n{self.rule_table}\n-->",
                        f"<!-- {self.rule_table} -->"):
            with self.subTest(comment=comment[:12]):
                with self.assertRaisesRegex(ValueError, "表头"):
                    validate_rule_executor_documentation(
                        f"## 规则与执行者完整性\n{comment}\n")
        self.assertIsNone(validate_rule_executor_documentation(
            f"## 规则与执行者完整性\n{self.rule_table}\n<!--\n{self.rule_table}\n-->\n"))
        for index in range(len(self.rule_table.splitlines())):
            for comment in (" <!-- row comment -->", " <!-- first --><!-- second -->"):
                with self.subTest(index=index, comment=comment):
                    lines = self.rule_table.splitlines()
                    lines[index] += comment
                    self.assertIsNone(validate_rule_executor_documentation(
                        "## 规则与执行者完整性\n" + "\n".join(lines) + "\n"))
        hidden = self.rule_table.replace(
            "| session_name | validate_session_name |",
            "<!-- | session_name | validate_session_name | -->")
        with self.assertRaises(ValueError):
            validate_rule_executor_documentation("## 规则与执行者完整性\n" + hidden)

    def test_fence_info_comment_markers_do_not_hide_visible_mapping(self):
        for marker in ("```", "~~~"):
            for indent in ("", "   "):
                with self.subTest(marker=marker, indent=indent):
                    example = f"{indent}{marker}html <!--\n示例\n{indent}{marker}\n"
                    self.assertIsNone(validate_rule_executor_documentation(example + self.spec))
                    hidden = (f"{indent}{marker}html <!--\n## 规则与执行者完整性\n"
                              f"{self.rule_table}\n{indent}{marker}\n")
                    with self.assertRaisesRegex(ValueError, "章节"):
                        validate_rule_executor_documentation(hidden)

    def test_commented_fence_openers_do_not_hide_visible_mapping(self):
        for marker in ("```", "~~~"):
            with self.subTest(marker=marker):
                example = f"<!--\n{marker}html\n-->\n"
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_pre_attributes_comment_markers_do_not_hide_visible_mapping(self):
        for tag in ("pre", "PRE"):
            for indent in ("", "   "):
                with self.subTest(tag=tag, indent=indent):
                    opening = f'{indent}<{tag} title="<!--">'
                    closing = f"{indent}</{tag}>"
                    example = f"{opening}\n示例\n{closing}\n"
                    self.assertIsNone(validate_rule_executor_documentation(example + self.spec))
                    hidden = (f"{opening}\n## 规则与执行者完整性\n"
                              f"{self.rule_table}\n{closing}\n")
                    with self.assertRaisesRegex(ValueError, "章节"):
                        validate_rule_executor_documentation(hidden)

    def test_commented_pre_openers_do_not_hide_visible_mapping(self):
        for tag in ("pre", "PRE"):
            with self.subTest(tag=tag):
                example = f'<!--\n<{tag} title="<!--">\n-->\n'
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_multiline_pre_openers_hide_only_example_mapping(self):
        for tag in ("pre", "PRE"):
            for indent in ("", "   "):
                example = (f'{indent}<{tag}\nclass="example">\n'
                           f"## 规则与执行者完整性\n{self.rule_table}\n</{tag}>\n")
                with self.subTest(tag=tag, indent=indent, visible=False):
                    with self.assertRaisesRegex(ValueError, "章节"):
                        validate_rule_executor_documentation(example)
                with self.subTest(tag=tag, indent=indent, visible=True):
                    self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_pre_name_prefixes_do_not_hide_visible_mapping(self):
        for tag in ("prefix", "prelude", "pre-example", "pre:example"):
            with self.subTest(tag=tag):
                self.assertIsNone(validate_rule_executor_documentation(
                    f'<{tag}\nclass="example">\n' + self.spec))

    def test_multiline_pre_closers_restore_visible_mapping(self):
        for tag in ("pre", "PRE"):
            for gap in ("\n", "\n \t\n"):
                for same_line in (False, True):
                    with self.subTest(tag=tag, gap=gap, same_line=same_line):
                        body = ("示例" if same_line else
                                f"\n## 规则与执行者完整性\n{self.rule_table}\n")
                        example = f"<{tag}>{body}</{tag}{gap}>\n"
                        self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_incomplete_pre_closers_cannot_expose_hidden_mapping(self):
        hidden = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for closing in ("</pre\n", "</pre\nx>\n", "</prefix\n>\n"):
            with self.subTest(closing=closing):
                example = f"<pre>\n{closing}{hidden}"
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(example)
                self.assertIsNone(validate_rule_executor_documentation(
                    example + "</pre>\n" + self.spec))

    def test_indented_comment_markers_do_not_hide_visible_mapping(self):
        for indent in ("    ", "        ", "\t", " \t", "   \t"):
            with self.subTest(indent=repr(indent)):
                example = f"\n{indent}<!--\n{indent}示例\n\n"
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))
                hidden = "\n".join(indent + line for line in
                                   f"## 规则与执行者完整性\n{self.rule_table}".splitlines())
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(example + hidden)

    def test_indented_comment_closers_still_end_existing_comments(self):
        for indent in ("    ", "        ", "\t", " \t", "   \t"):
            with self.subTest(indent=repr(indent)):
                example = (f"<!--\n## 规则与执行者完整性\n{self.rule_table}\n"
                           f"{indent}-->\n")
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_rule_heading_recognizes_markdown_indentation(self):
        for spaces in range(4):
            with self.subTest(spaces=spaces):
                source = f"{' ' * spaces}## 规则与执行者完整性\n{self.rule_table}\n"
                self.assertIsNone(validate_rule_executor_documentation(source))
        for indent in ("    ", "\t"):
            with self.subTest(code_indent=repr(indent)):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(
                        f"{indent}## 规则与执行者完整性\n{self.rule_table}\n")

    def test_indented_rule_headings_still_enforce_uniqueness(self):
        for spaces in range(4):
            with self.subTest(spaces=spaces):
                duplicate = f"\n{' ' * spaces}## 规则与执行者完整性\n"
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(self.spec + duplicate)
        for indent in ("    ", "\t"):
            with self.subTest(code_indent=repr(indent)):
                self.assertIsNone(validate_rule_executor_documentation(
                    self.spec + f"\n{indent}## 规则与执行者完整性\n"))

    def test_single_line_code_spans_do_not_open_html_comments(self):
        for literal in ("`<!--`", "``<!--``", "`` `<!--` ``", "```<!--```",
                        r"\\`<!--`", r"\``<!--`", r"`<!--\`"):
            with self.subTest(literal=literal):
                example = f"说明：{literal}\n"
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))
                hidden = (f"说明：{literal}<!--\n## 规则与执行者完整性\n"
                          f"{self.rule_table}\n-->\n")
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(hidden)

    def test_unpaired_or_escaped_backticks_do_not_hide_real_comments(self):
        for literal in ("`<!--", "``<!--", "`<!--``", r"\`<!--`"):
            with self.subTest(literal=literal):
                example = (f"说明：{literal}\n## 规则与执行者完整性\n"
                           f"{self.rule_table}\n-->\n")
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(example)
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_comment_removal_cannot_create_inline_code_delimiters(self):
        for before, after in (("`", "``"), ("``", "`"), ("`", "```"), ("```", "`")):
            with self.subTest(before=before, after=after):
                hidden = (f"说明：{before}<!-- first -->{after}<!--{before}{after}\n"
                          f"## 规则与执行者完整性\n{self.rule_table}\n-->\n")
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(hidden)

    def test_comment_removal_preserves_following_visible_mapping(self):
        for before, after in (("`", "``"), ("``", "`"), ("`", "```"), ("```", "`")):
            with self.subTest(before=before, after=after):
                example = (f"说明：{before}<!-- first -->{after}<!--{before}{after}\n"
                           f"## 规则与执行者完整性\n{self.rule_table}\n-->\n")
                self.assertIsNone(validate_rule_executor_documentation(example + self.spec))

    def test_escaped_comment_openers_do_not_hide_visible_mapping(self):
        for count in (1, 3, 5):
            with self.subTest(backslashes=count):
                literal = "\\" * count + "<!--"
                self.assertIsNone(validate_rule_executor_documentation(
                    f"说明：{literal}\n" + self.spec))
                hidden = (f"说明：{literal} <!--\n## 规则与执行者完整性\n"
                          f"{self.rule_table}\n-->\n")
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(hidden)

    def test_even_backslashes_preserve_real_comment_openers(self):
        for count in (0, 2, 4):
            with self.subTest(backslashes=count):
                prefix = "\\" * count
                hidden = (f"说明：{prefix}<!--\n## 规则与执行者完整性\n"
                          f"{self.rule_table}\n-->\n")
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(hidden)
                self.assertIsNone(validate_rule_executor_documentation(hidden + self.spec))

    def test_backticks_in_fence_info_do_not_hide_visible_mapping(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for opening in ("```python`", "````text``", "```inline```", "   ```lang`"):
            with self.subTest(opening=opening):
                self.assertIsNone(validate_rule_executor_documentation(opening + "\n" + section))

    def test_fence_info_validation_preserves_comments_and_valid_fences(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        example = f"```lang` <!--\n{section}-->\n"
        with self.assertRaisesRegex(ValueError, "章节"):
            validate_rule_executor_documentation(example)
        self.assertIsNone(validate_rule_executor_documentation(example + section))
        for opening, closing in (("```python", "```"), ("~~~python`", "~~~"),
                                 ("````text", "````"), ("   ~~~`", "   ~~~")):
            with self.subTest(opening=opening):
                example = f"{opening}\n{section}{closing}\n"
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(example)
                self.assertIsNone(validate_rule_executor_documentation(example + section))

    def test_comment_removal_cannot_make_invalid_fence_valid(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for opening in ("```lang<!-- ` -->", "````lang<!-- `` -->",
                        "   ```lang<!-- ` -->", "```lang<!-- first --><!-- ` -->"):
            with self.subTest(opening=opening):
                self.assertIsNone(validate_rule_executor_documentation(opening + "\n" + section))

    def test_invalid_fence_comments_still_hide_only_commented_mapping(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for opening in ("```lang<!-- `", "````lang<!-- ``", "   ```lang<!-- `"):
            example = f"{opening}\n{section}-->\n"
            with self.subTest(opening=opening, visible=False):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(example)
            with self.subTest(opening=opening, visible=True):
                self.assertIsNone(validate_rule_executor_documentation(example + section))

    def test_comments_after_pre_closers_cannot_supply_rule_mapping(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for prefix in ("<pre>示例</pre>", "<pre>\n示例\n</pre>",
                       "<pre>\n示例\n</pre\n>"):
            for tag in ("pre", "PRE"):
                example = prefix.replace("pre", tag) + "<!--\n" + section + "-->\n"
                with self.subTest(prefix=prefix, tag=tag, visible=False):
                    with self.assertRaisesRegex(ValueError, "章节"):
                        validate_rule_executor_documentation(example)
                with self.subTest(prefix=prefix, tag=tag, visible=True):
                    self.assertIsNone(validate_rule_executor_documentation(example + section))

    def test_pre_closer_tails_preserve_literal_code_and_closed_comments(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for tail in ("<!-- 注释 -->", "`<!--`", "``<!--`` <!-- 注释 -->"):
            with self.subTest(tail=tail):
                example = f"<pre>\n示例\n</pre>{tail}\n"
                self.assertIsNone(validate_rule_executor_documentation(example + section))

    def test_rule_heading_marker_allows_space_and_tab_separators(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for indent in ("", "   "):
            for separator in (" ", "  ", "\t", " \t"):
                heading = f"{indent}##{separator}规则与执行者完整性"
                with self.subTest(indent=indent, separator=repr(separator), duplicate=False):
                    self.assertIsNone(validate_rule_executor_documentation(
                        f"{heading}\n{self.rule_table}\n"))
                with self.subTest(indent=indent, separator=repr(separator), duplicate=True):
                    with self.assertRaisesRegex(ValueError, "章节"):
                        validate_rule_executor_documentation(section + f"\n{heading}\n")

    def test_rule_heading_marker_requires_ascii_space_or_tab(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for separator in ("", "\u00a0", "\u2003"):
            heading = f"##{separator}规则与执行者完整性"
            with self.subTest(separator=repr(separator)):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(f"{heading}\n{self.rule_table}\n")
                self.assertIsNone(validate_rule_executor_documentation(section + f"\n{heading}\n"))

    def test_rule_heading_closing_hashes_preserve_identity_and_uniqueness(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for indent in ("", "   "):
            for suffix in (" #", " ###", "\t## \t", " #######"):
                heading = f"{indent}## 规则与执行者完整性{suffix}"
                with self.subTest(heading=heading, duplicate=False):
                    self.assertIsNone(validate_rule_executor_documentation(
                        f"{heading}\n{self.rule_table}\n"))
                with self.subTest(heading=heading, duplicate=True):
                    with self.assertRaisesRegex(ValueError, "章节"):
                        validate_rule_executor_documentation(section + f"\n{heading}\n")

    def test_rule_heading_hashes_in_title_do_not_count_as_closing_hashes(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for suffix in ("###", " #tail", " # #", " \\#", "\u00a0#"):
            heading = f"## 规则与执行者完整性{suffix}"
            with self.subTest(suffix=repr(suffix)):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(f"{heading}\n{self.rule_table}\n")
                self.assertIsNone(validate_rule_executor_documentation(section + f"\n{heading}\n"))

    def test_comment_removal_cannot_create_rule_heading_markers(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for prefix in ("#<!-- 注释 --># ", "##<!-- 注释 --> ",
                       "<!-- 注释 -->## ", "   #<!-- 注释 --># "):
            heading = prefix + "规则与执行者完整性"
            with self.subTest(prefix=prefix, standalone=True):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(f"{heading}\n{self.rule_table}\n")
            with self.subTest(prefix=prefix, standalone=False):
                self.assertIsNone(validate_rule_executor_documentation(section + f"\n{heading}\n"))

    def test_comments_inside_real_heading_content_preserve_identity(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for heading in ("## 规则<!-- 注释 -->与执行者完整性",
                        "## <!-- 注释 -->规则与执行者完整性",
                        "   ##\t规则与执行者完整性 <!-- 注释 --> ###"):
            with self.subTest(heading=heading):
                self.assertIsNone(validate_rule_executor_documentation(
                    f"{heading}\n{self.rule_table}\n"))
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(section + f"\n{heading}\n")

    def test_comment_removal_cannot_create_fence_openers(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for prefix in ("``<!-- 注释 -->`", "~~<!-- 注释 -->~",
                       "<!-- 注释 -->```", "<!-- 注释 -->~~~",
                       "   ``<!-- 注释 -->`", "   ~~<!-- 注释 -->~"):
            with self.subTest(prefix=prefix):
                self.assertIsNone(validate_rule_executor_documentation(prefix + "\n" + section))

    def test_synthetic_fences_cannot_hide_duplicate_rule_headings(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for prefix in ("``<!-- 注释 -->`", "~~<!-- 注释 -->~",
                       "<!-- 注释 -->```", "<!-- 注释 -->~~~",
                       "   ``<!-- 注释 -->`", "   ~~<!-- 注释 -->~"):
            with self.subTest(prefix=prefix):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(section + "\n" + prefix + "\n" + section)

    def test_comment_removal_cannot_create_pre_openers(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for prefix in ("<p<!-- 注释 -->re>", "<pr<!-- 注释 -->e>",
                       "<pr<!-- first --><!-- second -->e>", "   <PR<!-- 注释 -->E>"):
            with self.subTest(prefix=prefix):
                self.assertIsNone(validate_rule_executor_documentation(prefix + "\n" + section))

    def test_synthetic_pre_tags_cannot_hide_duplicate_rule_headings(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for prefix in ("<p<!-- 注释 -->re>", "<pr<!-- 注释 -->e>",
                       "<pr<!-- first --><!-- second -->e>", "   <PR<!-- 注释 -->E>"):
            with self.subTest(prefix=prefix):
                with self.assertRaisesRegex(ValueError, "章节"):
                    validate_rule_executor_documentation(section + "\n" + prefix + "\n" + section)

    def test_comment_removal_cannot_create_table_row_starts(self):
        for prefix in ("<!-- 注释 -->", "   <!-- 注释 -->",
                       "<!-- first --><!-- second -->", "<!-- 注释\n-->"):
            for index in (0, 1, 2, -1):
                with self.subTest(prefix=prefix, index=index):
                    rows = self.rule_table.splitlines()
                    rows[index] = prefix + rows[index]
                    with self.assertRaises(ValueError):
                        validate_rule_executor_documentation(
                            "## 规则与执行者完整性\n" + "\n".join(rows) + "\n")

    def test_commented_pseudo_rows_do_not_pollute_real_mapping(self):
        for comment in ("<!-- 注释 -->", "   <!-- 注释 -->",
                        "<!-- first --><!-- second -->", "<!-- 注释\n-->"):
            with self.subTest(comment=comment):
                self.assertIsNone(validate_rule_executor_documentation(
                    f"## 规则与执行者完整性\n{comment}| 示例 |\n\n{self.rule_table}\n"))
        for indent in ("", "   "):
            rows = "\n".join(indent + row.replace("|", "|<!-- 注释 -->", 1)
                             for row in self.rule_table.splitlines())
            with self.subTest(indent=indent):
                self.assertIsNone(validate_rule_executor_documentation(
                    f"## 规则与执行者完整性\n{rows}\n"))

    def test_non_newline_separators_cannot_supply_rule_mapping(self):
        for separator in ("\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
            table = self.rule_table.replace("\n", separator)
            for heading_end in ("\n", separator):
                with self.subTest(separator=repr(separator), heading_end=repr(heading_end)):
                    with self.assertRaises(ValueError):
                        validate_rule_executor_documentation(
                            f"## 规则与执行者完整性{heading_end}{table}\n")

    def test_non_newline_separators_preserve_literal_surrounding_text(self):
        for separator in ("\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
            source = (f"说明{separator}## 规则与执行者完整性{separator}\n"
                      f"## 规则与执行者完整性\n说明{separator}| 示例 |{separator}\n\n"
                      f"{self.rule_table}\n")
            for line_end in ("\n", "\r", "\r\n"):
                with self.subTest(separator=repr(separator), line_end=repr(line_end)):
                    self.assertIsNone(validate_rule_executor_documentation(
                        source.replace("\n", line_end)))

    def test_non_html_whitespace_cannot_close_pre_blocks(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for space in ("\v", "\x1c", "\x1e", "\x85", "\u00a0", "\u2003", "\u2028", "\u2029"):
            for gap in (space, space + "\n", "\n" + space):
                with self.subTest(gap=repr(gap)):
                    with self.assertRaisesRegex(ValueError, "章节"):
                        validate_rule_executor_documentation(
                            f"<pre>\n</pre{gap}>\n{section}")

    def test_invalid_pre_closers_preserve_hidden_and_visible_mapping(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for space in ("\v", "\x1c", "\x1e", "\x85", "\u00a0", "\u2003", "\u2028", "\u2029"):
            for gap in (space, space + "\n", "\n" + space):
                with self.subTest(invalid_gap=repr(gap)):
                    self.assertIsNone(validate_rule_executor_documentation(
                        f"<pre>\n</pre{gap}>\n{section}</pre>\n{section}"))
        for gap in (" ", "\t", "\f", " \t\f", "\n\f \t\n", "\r\n\t"):
            for tag in ("pre", "PRE"):
                with self.subTest(valid_gap=repr(gap), tag=tag):
                    self.assertIsNone(validate_rule_executor_documentation(
                        f"<pre>\n</{tag}{gap}>\n{section}"))

    def test_form_feed_pre_openers_cannot_supply_rule_mapping(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for tag in ("pre", "PRE"):
            for indent in ("", "   "):
                for tail in ('>', 'class="example">', 'title="<!--">', '\nclass="example">'):
                    with self.subTest(tag=tag, indent=indent, tail=tail):
                        with self.assertRaisesRegex(ValueError, "章节"):
                            validate_rule_executor_documentation(
                                f"{indent}<{tag}\f{tail}\n{section}</{tag}>\n")

    def test_form_feed_pre_openers_preserve_following_mapping(self):
        section = f"## 规则与执行者完整性\n{self.rule_table}\n"
        for tag in ("pre", "PRE"):
            for indent in ("", "   "):
                for tail in ('>', 'class="example">', 'title="<!--">', '\nclass="example">'):
                    with self.subTest(tag=tag, indent=indent, tail=tail):
                        example = f"{indent}<{tag}\f{tail}\n{section}</{tag}>\n"
                        self.assertIsNone(validate_rule_executor_documentation(example + section))
