import unittest
from pathlib import Path

from docs.verify_faq import validate_faq

ROOT = Path(__file__).resolve().parents[1]


class AutomationFAQTests(unittest.TestCase):
    def test_faq_covers_required_automation_cases(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))

    def test_faq_without_retry_escalation_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("达到重试上限仍失败时升级处理", "失败后继续")
        with self.assertRaisesRegex(ValueError, "verification retry and escalation"):
            validate_faq(text)

    def test_faq_static_mode_scope_output_and_acceptance_are_enforced(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        cases = (
            ("`--validate-only` 仅检查文档资源、示例命令、链接和导航", "static mode document scope"),
            ("仅输出一行 `PASS: documented command coverage`", "static mode single pass"),
            ("不会运行任务卡 JSON 校验、指南校验器或单元测试", "static mode skips subprocess checks"),
            ("静态通过不能替代完整验收", "static pass is not acceptance"),
            ("本例交付 evidence 使用默认完整验证结果", "delivery evidence requires full checks"),
            ("以下成功和失败示例均对应默认完整验证", "transcripts describe default mode"),
        )
        for phrase, diagnostic in cases:
            with self.subTest(rule=diagnostic):
                invalid = text.replace(phrase, "", 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_faq(invalid)

    def test_faq_requires_captured_output_trim_rules(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        cases = (
            ("先裁剪每个捕获流的末尾空白，再按字符数执行尾部截断", "captured output trims before truncation"),
            ("纯空白流按空流省略，不输出流标题或截断提示", "whitespace-only streams omitted"),
            ("裁剪只移除末尾空白，流内空白保留", "captured trailing whitespace scope"),
        )
        for phrase, diagnostic in cases:
            with self.subTest(rule=diagnostic):
                invalid = text.replace(phrase, "")
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_faq(invalid)

    def test_faq_locks_success_and_failure_stream_ownership(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        cases = (
            ("成功的检查会在标准输出逐项打印 `PASS`", "pass results go to stdout"),
            ("失败信息写到标准错误", "failure summary goes to stderr"),
        )
        for phrase, diagnostic in cases:
            with self.subTest(rule=diagnostic):
                invalid = text.replace(phrase, "移除流归属说明")
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_faq(invalid)

    def test_faq_success_transcript_order_matches_unified_verification(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        first = lines.index("> `PASS: adapter guide`")
        second = lines.index("> `PASS: automation FAQ`")
        lines[first], lines[second] = lines[second], lines[first]
        with self.assertRaisesRegex(ValueError, "success transcript order"):
            validate_faq("\n".join(lines))

    def test_faq_transcripts_reject_extra_or_unknown_pass_rows(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        cases = (
            (text.replace("> `PASS: unit tests`", "> `PASS: undocumented check`\n> `PASS: unit tests`"),
             "success transcript order"),
            (text.replace(
                "> `stderr:` 外部错误输出（捕获内容按原文）\n\n其中命令字段",
                "> `stderr:` 外部错误输出（捕获内容按原文）\n> `PASS: unit tests`\n\n其中命令字段",
            ), "failure transcript order"),
        )
        for invalid, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_faq(invalid)

    def test_faq_locks_failure_transcript_stream_sources(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        cases = (
            ("`stdout:` 校验器诊断（捕获内容按原文）", "failure output streams shown"),
            ("`stderr:` 外部错误输出（捕获内容按原文）", "failure stderr stream shown"),
        )
        for phrase, diagnostic in cases:
            with self.subTest(rule=diagnostic):
                invalid = text.replace(phrase, "输出流内容")
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_faq(invalid)

    def test_faq_failure_transcript_preserves_output_stream_order(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        stdout_line = "> `stdout:` 校验器诊断（捕获内容按原文）"
        stderr_line = "> `stderr:` 外部错误输出（捕获内容按原文）"
        stdout_index, stderr_index = lines.index(stdout_line), lines.index(stderr_line)
        lines[stdout_index], lines[stderr_index] = lines[stderr_index], lines[stdout_index]
        with self.assertRaisesRegex(ValueError, "failure transcript order"):
            validate_faq("\n".join(lines))

    def test_faq_failure_transcript_rejects_duplicate_stream_section(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        invalid = text.replace(
            "> `stderr:` 外部错误输出（捕获内容按原文）\n\n其中命令字段",
            "> `stderr:` 外部错误输出（捕获内容按原文）\n> `stdout:` 重复的捕获输出段\n\n其中命令字段",
        )
        with self.assertRaisesRegex(ValueError, "failure transcript order"):
            validate_faq(invalid)

    def test_faq_transcript_checks_ignore_unrelated_quoted_notes_outside_blocks(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        cases = (
            text.replace("成功时，统一入口会打印完整通过清单：",
                         "> 旁注不属于通过清单\n\n成功时，统一入口会打印完整通过清单："),
            text.replace("> `PASS: unit tests`\n\n某项检查失败时",
                         "> `PASS: unit tests`\n\n> 旁注不属于失败清单\n\n某项检查失败时"),
            text + "\n> 页面末尾的引用说明\n",
        )
        for index, document in enumerate(cases):
            with self.subTest(position=index):
                self.assertTrue(validate_faq(document))

    def test_faq_transcript_introductions_must_appear_exactly_once(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        introductions = (
            "成功时，统一入口会打印完整通过清单：",
            "某项检查失败时，后续检查停止；例如 FAQ 校验失败会显示检查名、命令、退出码和输出流：",
        )
        for introduction in introductions:
            with self.subTest(introduction=introduction[:8], count="missing"):
                with self.assertRaisesRegex(ValueError, "introduction must appear exactly once"):
                    validate_faq(text.replace(introduction, "成功或失败示例"))
            with self.subTest(introduction=introduction[:8], count="duplicate"):
                duplicate = text.replace(introduction, introduction + "\n" + introduction)
                with self.assertRaisesRegex(ValueError, "introduction must appear exactly once"):
                    validate_faq(duplicate)

    def test_faq_transcript_blocks_reject_missing_or_interrupted_quotes(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        success = "成功时，统一入口会打印完整通过清单："
        failure = "某项检查失败时，后续检查停止；例如 FAQ 校验失败会显示检查名、命令、退出码和输出流："
        cases = (
            text.replace(success + "\n\n> `PASS: documented command coverage`", success + "\n\n说明缺少引用"),
            text.replace(failure + "\n\n> `FAIL: automation FAQ`", failure + "\n\n说明缺少引用"),
            text.replace("> `PASS: task card JSON`", "> `PASS: task card JSON`\n中断引用块"),
        )
        for document in cases:
            with self.assertRaisesRegex(ValueError, "transcript"):
                validate_faq(document)

    def test_faq_transcript_blank_lines_are_allowed_only_outside_blocks(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        blocks = (
            ("成功时，统一入口会打印完整通过清单：", "> `PASS: unit tests`",
             "> `PASS: task card JSON`", "success transcript order"),
            ("某项检查失败时，后续检查停止；例如 FAQ 校验失败会显示检查名、命令、退出码和输出流：",
             "> `stderr:` 外部错误输出（捕获内容按原文）",
             "> `stdout:` 校验器诊断（捕获内容按原文）", "failure transcript order"),
        )
        for introduction, end, middle, diagnostic in blocks:
            for gap in ("\n\n", "\n \t \n", "\n\n \t \n\n"):
                with self.subTest(block=diagnostic, gap=repr(gap)):
                    separated = text.replace(introduction + "\n\n", introduction + gap, 1)
                    separated = separated.replace(end + "\n\n", end + gap, 1)
                    self.assertTrue(validate_faq(separated))
                    interrupted = text.replace(middle + "\n", middle + gap, 1)
                    self.assertNotEqual(interrupted, text)
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        validate_faq(interrupted)

    def test_faq_transcript_quotes_accept_markdown_indentation_and_trailing_space(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        for index, line in enumerate(lines):
            if line.startswith("> "):
                lines[index] = "   " + line + "  "
        self.assertTrue(validate_faq("\n".join(lines)))

    def test_faq_transcript_quotes_accept_crlf_and_mixed_line_endings(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text.replace("\n", "\r\n")))
        lines = text.splitlines()
        mixed = "".join(line + ("\r\n", "\n", "\r")[index % 3]
                         for index, line in enumerate(lines))
        self.assertTrue(validate_faq(mixed))

    def test_faq_transcript_quotes_accept_unicode_line_endings(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        for separator in ("\x85", "\u2028", "\u2029"):
            with self.subTest(separator=f"U+{ord(separator):04X}"):
                self.assertTrue(validate_faq(text.replace("\n", separator)))
        lines = text.splitlines()
        separators = ("\r\n", "\x85", "\u2028", "\u2029", "\n")
        mixed = "".join(line + separators[index % len(separators)]
                         for index, line in enumerate(lines))
        self.assertTrue(validate_faq(mixed))

    def test_faq_transcript_quotes_reject_invalid_markdown_indentation(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        mutations = (
            ("> `PASS: documented command coverage`", "    > `PASS: documented command coverage`"),
            ("> `PASS: documented command coverage`", "\t> `PASS: documented command coverage`"),
            ("> `PASS: documented command coverage`", ">`PASS: documented command coverage`"),
        )
        for original, replacement in mutations:
            with self.subTest(replacement=repr(replacement)):
                invalid = text.replace(original, replacement, 1)
                with self.assertRaisesRegex(ValueError, "transcript"):
                    validate_faq(invalid)

    def test_faq_resume_requires_handoff_note_and_skips_completed_stages(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        invalid = text.replace("提供非空 `note` 说明接管信息", "提供 note 说明接管信息")
        with self.assertRaisesRegex(ValueError, "resume includes a nonempty handoff note"):
            validate_faq(invalid)

        invalid = text.replace("先前完成的阶段应跳过", "从头重新运行全部阶段")
        with self.assertRaisesRegex(ValueError, "completed stages are skipped on resume"):
            validate_faq(invalid)

        invalid = text.replace("已完成阶段的外部副作用也应跳过", "已完成阶段的外部副作用可重放")
        with self.assertRaisesRegex(ValueError, "resume avoids replaying completed side effects"):
            validate_faq(invalid)

    def test_faq_resume_pauses_when_persisted_state_is_missing_or_conflicting(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        invalid = text.replace("先暂停恢复并核对事件记录", "继续恢复")
        with self.assertRaisesRegex(ValueError, "resume pauses on inconsistent persisted state"):
            validate_faq(invalid)

    def test_faq_resume_note_carries_checkpoint_and_blockers(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        invalid = text.replace("待续阶段和未解决阻塞", "待办事项")
        with self.assertRaisesRegex(ValueError, "resume note identifies checkpoint and blockers"):
            validate_faq(invalid)

    def test_faq_distinguishes_observe_evaluation_from_execution_retry(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        invalid = text.replace("没有执行失败可重试", "可重试")
        with self.assertRaisesRegex(ValueError, "observe has no executable failure to retry"):
            validate_faq(invalid)

    def test_faq_enforces_delivery_origin_and_blackboard_trace(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        cases = (
            ("交付物标明自动化来源", "", "delivery identifies automation origin"),
            ("黑板记录 `deliver` 事件", "", "delivery recorded on blackboard"),
            ("`deliver`", "`done`", "delivery recorded on blackboard"),
        )
        for phrase, replacement, diagnostic in cases:
            with self.subTest(rule=diagnostic, replacement=replacement):
                invalid = text.replace(phrase, replacement, 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_faq(invalid)

    def test_faq_rejected_delivery_returns_to_worker_and_preserves_evidence(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertTrue(validate_faq(text))
        invalid = text.replace("交回负责 worker", "不再分派")
        with self.assertRaisesRegex(ValueError, "rejected delivery returns to worker"):
            validate_faq(invalid)

    def test_faq_without_direct_followup_routing_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("按原任务 `taskId` 路由给负责该任务的 worker 会话", "路由跟进消息")
        with self.assertRaisesRegex(ValueError, "followup routes to original worker"):
            validate_faq(text)

    def test_faq_without_dispatch_attempt_guard_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("`dispatchId`", "`attempt`")
        with self.assertRaisesRegex(ValueError, "completion binds task and dispatch attempt"):
            validate_faq(text)

    def test_faq_without_startup_failure_exit_code_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("启动失败使用退出码 `127`", "启动失败会报错")
        with self.assertRaisesRegex(ValueError, "verifier startup failure code shown"):
            validate_faq(text)

    def test_faq_without_startup_failure_cause_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("`startup error` 和底层错误信息", "错误原因")
        with self.assertRaisesRegex(ValueError, "verifier startup cause shown"):
            validate_faq(text)

    def test_faq_without_multiline_startup_escaping_guidance_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("回车和换行会显示为 `\\r`、`\\n` 转义序列", "换行会显示")
        with self.assertRaisesRegex(ValueError, "multiline startup cause escaped"):
            validate_faq(text)

    def test_faq_without_control_character_guidance_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        cases = (
            ("经过上述裁剪和截断的捕获内容按原样展示，不转义其中的终端控制字符", "captured controls are preserved"),
            ("自身生成的启动和校验错误原因则会转义终端控制字符", "startup control characters escaped"),
        )
        for phrase, diagnostic in cases:
            with self.subTest(rule=diagnostic):
                invalid = text.replace(phrase, "控制字符规则已删除")
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_faq(invalid)

    def test_faq_without_unicode_line_separator_guidance_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("错误原因中的 Unicode 行分隔符 U+2028 和 U+2029 会转义", "Unicode 字符会处理")
        with self.assertRaisesRegex(ValueError, "unicode line separators escaped"):
            validate_faq(text)

    def test_faq_without_surrogate_escaping_guidance_is_rejected(self):
        text = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        text = text.replace("错误原因中的孤立代理码点也以可见码点序列转义", "代理字符原样保留")
        with self.assertRaisesRegex(ValueError, "surrogate code points escaped"):
            validate_faq(text)


if __name__ == "__main__":
    unittest.main()
