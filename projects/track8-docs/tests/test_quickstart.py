import json
import unittest
from pathlib import Path
from unittest import mock

from docs.verify_all import validate_verifier_invocation_context, validate_example_acceptance

ROOT = Path(__file__).resolve().parents[1]


def has_delivery_handoff(text):
    required = (
        "产物路径、已满足的验收条件和对应 evidence",
        "标记交付状态",
        "交付表示提交验收，不代表任务最终完成",
        "主会话验收通过后任务才算完成",
        "验收未通过时，将未满足条件和审查说明关联原任务 `taskId` 并交回负责 worker",
        "保留本次交付与验证 evidence，修复后追加新 evidence，不覆盖旧记录",
        "验收后的跟进消息按原任务 `taskId` 路由给负责 worker",
        "完成报告另须同时匹配 `taskId` 和当前 `dispatchId`",
        "过期尝试不接收 `done`",
    )
    return all(phrase in text for phrase in required)


class QuickstartExampleTests(unittest.TestCase):
    def test_example_matches_ticket_contract(self):
        card = json.loads((ROOT / "docs/examples/observe-task.json").read_text())
        self.assertTrue({"id", "title", "level", "domain", "owner", "parent",
                         "deps", "status", "acceptance", "created_at"} <= card.keys())
        self.assertRegex(card["id"], r"^T-\d{4}$")
        self.assertEqual(card["level"], 1)
        self.assertEqual(card["auth"]["mode"], "observe")
        self.assertEqual(card["auth"]["rule_id"], "manual-review")
        self.assertEqual(card["auth"]["approved_by"], "")
        self.assertEqual(len(card["acceptance"]), 1)
        self.assertEqual(card["acceptance"][0], {
            "cmd": "python3 docs/verify_all.py", "expect_exit": 0,
            "expect_contains": "PASS: unit tests"})
        self.assertTrue(validate_example_acceptance(card))

    def test_acceptance_predicate_types_and_optional_defaults(self):
        command = "python3 docs/verify_all.py"
        self.assertTrue(validate_example_acceptance({"acceptance": [{"cmd": command}]}))
        for criteria in ([], ["文档完成"], [{}], [{"cmd": " "}],
                         [{"cmd": command, "expect_exit": True}],
                         [{"cmd": command, "expect_contains": None}]):
            with self.subTest(criteria=criteria):
                with self.assertRaisesRegex(ValueError, "acceptance"):
                    validate_example_acceptance({"acceptance": criteria})

    def test_observe_predicate_validation_never_launches_card_commands(self):
        card = json.loads((ROOT / "docs/examples/observe-task.json").read_text(encoding="utf-8"))
        self.assertEqual(card["auth"]["mode"], "observe")
        predicate = {
            "cmd": "python3 -c 'raise SystemExit(71)'",
            "expect_exit": 0,
            "expect_contains": "command must not execute",
        }
        card["acceptance"] = [predicate]
        with mock.patch("subprocess.Popen", side_effect=AssertionError("unexpected process launch")) as process:
            with mock.patch("os.system", side_effect=AssertionError("unexpected shell launch")) as shell:
                self.assertTrue(validate_example_acceptance(card))
                predicate["cmd"] = " "
                with self.assertRaisesRegex(ValueError, "acceptance\\[0\\].cmd must be a nonempty string"):
                    validate_example_acceptance(card)
        process.assert_not_called()
        shell.assert_not_called()

    def test_quickstart_explains_predicates_without_authorizing_execution(self):
        text = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
        self.assertTrue(validate_verifier_invocation_context(text))
        mutations = (
            ("`acceptance` 中每项为谓词对象", "`acceptance` 中每项为自由文本"),
            ("`cmd` 指定验收命令", "`cmd` 指定任务标题"),
            ("`expect_exit` 指定预期退出码（默认 `0`）", "`expect_exit` 指定预期退出码（默认 `1`）"),
            ("可选 `expect_contains` 指定输出必须包含的子串", "必填 `expect_contains` 指定完整输出"),
            ("`observe` 不执行谓词中的 `cmd`", "`observe` 自动执行谓词中的 `cmd`"),
            ("统一验证入口对任务卡谓词只做结构校验，不执行卡内 `cmd`", "统一验证入口执行卡内 `cmd`"),
        )
        for original, replacement in mutations:
            with self.subTest(rule=original):
                invalid = text.replace(original, replacement, 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, "missing verifier invocation context"):
                    validate_verifier_invocation_context(invalid)

    def test_quickstart_documents_runnable_checks(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        self.assertIn("python3 docs/verify_all.py", text)
        self.assertIn("成功返回 `0`", text)
        self.assertIn("首个失败检查的退出码", text)
        self.assertIn("返回 `127`", text)
        self.assertIn("标准错误", text)

    def test_quickstart_documents_root_and_docs_invocations(self):
        text = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
        self.assertTrue(validate_verifier_invocation_context(text))

    def test_quickstart_rejects_incorrect_invocation_context(self):
        text = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
        mutations = (
            ("以下命令在项目根目录执行", "以下命令可在任意目录执行"),
            ("`python3 verify_all.py`", "`python3 docs/verify_all.py`"),
            ("入口按脚本位置定位项目根目录", "入口按当前目录定位项目根目录"),
        )
        for original, replacement in mutations:
            with self.subTest(original=original):
                invalid = text.replace(original, replacement, 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, "missing verifier invocation context"):
                    validate_verifier_invocation_context(invalid)

    def test_quickstart_static_mode_scope_and_evidence_are_enforced(self):
        text = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
        self.assertTrue(validate_verifier_invocation_context(text))
        required = (
            "`--validate-only` 仅检查文档资源、示例命令、链接和导航",
            "不运行任务卡 JSON 校验、指南校验器或单元测试",
            "静态通过不能替代完整验收",
            "本例的交付 evidence 需记录默认完整验证的结果",
        )
        for phrase in required:
            with self.subTest(rule=phrase):
                invalid = text.replace(phrase, "静态通过即可完成本例验收", 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, "missing verifier invocation context"):
                    validate_verifier_invocation_context(invalid)

    def test_quickstart_clarifies_unapproved_observe_example(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        self.assertIn("`auth.approved_by` 为空，表示没有真人批准记录", text)
        self.assertIn("`rule_id: manual-review` 只是授权规则标识", text)
        card = json.loads((ROOT / "docs/examples/observe-task.json").read_text())
        self.assertEqual(card["auth"]["mode"], "observe")
        self.assertEqual(card["auth"]["approved_by"], "")

    def test_quickstart_explains_delivery_evidence_and_followup_routing(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        self.assertTrue(has_delivery_handoff(text))
        self.assertIn("产物路径、已满足的验收条件和对应 evidence", text)
        self.assertIn("验收后的跟进消息按原任务 `taskId` 路由给负责 worker", text)
        self.assertIn("完成报告另须同时匹配 `taskId` 和当前 `dispatchId`", text)
        self.assertIn("过期尝试不接收 `done`", text)

    def test_quickstart_enforces_automation_origin_and_deliver_trace(self):
        text = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
        self.assertTrue(validate_verifier_invocation_context(text))
        cases = (
            ("交付物标明自动化来源", "", "交付物标明自动化来源"),
            ("黑板记录 `deliver` 事件", "", "黑板记录 `deliver` 事件"),
            ("`deliver`", "`done`", "黑板记录 `deliver` 事件"),
        )
        for phrase, replacement, missing in cases:
            with self.subTest(rule=phrase, replacement=replacement):
                invalid = text.replace(phrase, replacement, 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaises(ValueError) as raised:
                    validate_verifier_invocation_context(invalid)
                self.assertIn("docs/quickstart.md: missing verifier invocation context:", str(raised.exception))
                self.assertIn(missing, str(raised.exception))

    def test_delivery_handoff_without_explicit_status_is_incomplete(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        incomplete = text.replace("标记交付状态", "标记状态")
        self.assertFalse(has_delivery_handoff(incomplete))

    def test_dispatch_attempt_guard_applies_to_completion_not_followup_routing(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        self.assertTrue(has_delivery_handoff(text))
        misrouted = text.replace("验收后的跟进消息按原任务 `taskId` 路由给负责 worker", "跟进消息按 `dispatchId` 路由")
        self.assertFalse(has_delivery_handoff(misrouted))

    def test_delivery_is_not_final_completion_before_acceptance(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        self.assertTrue(has_delivery_handoff(text))
        premature = text.replace("交付表示提交验收，不代表任务最终完成", "交付即任务完成")
        self.assertFalse(has_delivery_handoff(premature))

    def test_rejected_delivery_returns_to_worker_without_erasing_evidence(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        self.assertTrue(has_delivery_handoff(text))
        lost_evidence = text.replace("不覆盖旧记录", "覆盖旧记录")
        self.assertFalse(has_delivery_handoff(lost_evidence))

    def test_quickstart_retry_guidance_matches_stateful_recovery(self):
        text = (ROOT / "docs/quickstart.md").read_text()
        self.assertIn("验证或审查失败时按状态机退回执行", text)
        self.assertIn("每次重试都保留新的验证记录", text)
        self.assertIn("超出重试上限则升级处理", text)
        self.assertIn("只适用于已获授权并进入执行阶段的任务", text)
        self.assertIn("`observe` 只评估，不创建可重试的执行任务", text)

    def test_invalid_authorization_mode_is_rejected(self):
        card = json.loads((ROOT / "docs/examples/observe-task.json").read_text())
        card["auth"]["mode"] = "automatic"
        self.assertNotIn(card["auth"]["mode"], {"off", "observe", "auto"})

    def test_legacy_prose_acceptance_is_rejected(self):
        card = json.loads((ROOT / "docs/examples/observe-task.json").read_text())
        card["acceptance"] = ["快速开始文档完成"]
        with self.assertRaisesRegex(ValueError, "must be a predicate object"):
            validate_example_acceptance(card)


if __name__ == "__main__":
    unittest.main()
