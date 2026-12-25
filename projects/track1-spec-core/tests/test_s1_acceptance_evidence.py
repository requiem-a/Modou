import copy
import json
import unittest

from agentspec_core import validate_acceptance_evidence, validate_task_transition


class AcceptanceEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.predicates = [{"cmd": "unit"}, {"cmd": "negative", "expect_exit": 2,
                                              "expect_contains": "拒绝 [输入]"}]
        self.evidence = [{"cmd": "unit", "exit": 0, "output_tail": ""},
                         {"cmd": "negative", "exit": 2, "output_tail": "已拒绝 [输入]"}]

    def test_each_predicate_matches_exact_command_and_literal_output(self):
        self.assertIsNone(validate_acceptance_evidence(self.predicates, self.evidence[::-1]))
        self.assertIsNone(validate_acceptance_evidence(
            [{"cmd": "unit", "expect_contains": ""}], self.evidence))

    def test_duplicate_predicates_are_conjunctive_and_share_one_evidence(self):
        predicates = [{"cmd": "check", "expect_contains": "通过"},
                      {"cmd": "check", "expect_exit": 0,
                       "expect_contains": "通过"}]
        records = [{"cmd": "check", "exit": 0, "output_tail": "检查通过"}]
        before = copy.deepcopy((predicates, records))
        self.assertIsNone(validate_acceptance_evidence(predicates, records))
        self.assertEqual((predicates, records), before)
        conflicts = (
            ([dict(predicates[0]), dict(predicates[1], expect_contains="失败")],
             "输出不包含"),
            ([dict(predicates[0]), dict(predicates[1], expect_exit=1)],
             "退出码不符合"),
        )
        for conflicting, message in conflicts:
            with self.subTest(conflicting=conflicting):
                with self.assertRaisesRegex(ValueError, message):
                    validate_acceptance_evidence(conflicting, records)
        self.assertEqual((predicates, records), before)

    def test_revalidation_reads_updated_evidence_snapshot(self):
        predicates = [{"cmd": "check", "expect_contains": "passed"}]
        records = [{"cmd": "check", "exit": 1, "output_tail": "failed"}]
        for exit_code, output, allowed in ((1, "failed", False), (0, "passed", True),
                                           (0, "failed", False), (1, "passed", False),
                                           (0, "passed", True)):
            # 调用方显式选择本轮结果并就地更新快照，校验不能缓存旧结论。
            records[0].update(exit=exit_code, output_tail=output)
            before = copy.deepcopy((predicates, records))
            with self.subTest(exit=exit_code, output=output):
                if allowed:
                    self.assertIsNone(validate_acceptance_evidence(predicates, records))
                    self.assertIsNone(validate_task_transition(
                        "review", "done", acceptance=predicates, evidence=records))
                else:
                    with self.assertRaises(ValueError):
                        validate_acceptance_evidence(predicates, records)
                    with self.assertRaises(ValueError):
                        validate_task_transition("review", "done", acceptance=predicates,
                                                 evidence=records)
                self.assertEqual((predicates, records), before)

    def test_revalidation_uses_current_acceptance_after_review_changes(self):
        predicates = [{"cmd": "check"}]
        records = [{"cmd": "check", "exit": 0, "output_tail": "unit passed"}]
        cases = (
            ({"cmd": "check"}, True),
            ({"cmd": "check", "expect_contains": "report saved"}, False),
            ({"cmd": "check", "expect_contains": "unit passed"}, True),
            ({"cmd": "check", "expect_exit": 2}, False),
            ({"cmd": "report"}, False),
            ({"cmd": "check"}, True),
        )
        for changed, allowed in cases:
            # 审查就地修改验收条件，原成功结果只在仍满足当前条件时有效。
            predicates[0].clear()
            predicates[0].update(changed)
            before = copy.deepcopy((predicates, records))
            with self.subTest(acceptance=changed):
                if allowed:
                    self.assertIsNone(validate_acceptance_evidence(predicates, records))
                    self.assertIsNone(validate_task_transition(
                        "review", "done", acceptance=predicates, evidence=records))
                else:
                    with self.assertRaises(ValueError):
                        validate_acceptance_evidence(predicates, records)
                    with self.assertRaises(ValueError):
                        validate_task_transition("review", "done", acceptance=predicates,
                                                 evidence=records)
                self.assertEqual((predicates, records), before)

    def test_json_numeric_equality_cannot_weaken_exit_types_at_done(self):
        # Python 中 false == 0、true == 1、0.0 == 0；JSON 类型仍须严格区分。
        for expected, actual, allowed in ((0, 0, True), (1, 1, True),
                                          (0, False, False), (False, 0, False),
                                          (1, True, False), (True, 1, False),
                                          (0, 0.0, False), (0.0, 0, False)):
            predicates, records = json.loads(json.dumps([
                [{"cmd": "check", "expect_exit": expected}],
                [{"cmd": "check", "exit": actual, "output_tail": ""}]]))
            before = copy.deepcopy((predicates, records))
            with self.subTest(expected=repr(expected), actual=repr(actual)):
                if allowed:
                    self.assertIsNone(validate_acceptance_evidence(predicates, records))
                    self.assertIsNone(validate_task_transition(
                        "review", "done", acceptance=predicates, evidence=records))
                else:
                    with self.assertRaisesRegex(ValueError, "须为整数"):
                        validate_acceptance_evidence(predicates, records)
                    with self.assertRaisesRegex(ValueError, "须为整数"):
                        validate_task_transition("review", "done", acceptance=predicates,
                                                 evidence=records)
                self.assertEqual((predicates, records), before)

    def test_json_roundtrip_preserves_literal_control_characters_in_output(self):
        expected = "通过\n摘要\x00结束"
        predicates = [{"cmd": "check", "expect_contains": expected}]
        for output, allowed in (("开始 " + expected, True),
                                 (expected.replace("\n", r"\n"), False),
                                 (expected.replace("\x00", r"\u0000"), False)):
            records = [{"cmd": "check", "exit": 0, "output_tail": output}]
            decoded = json.loads(json.dumps([predicates, records], ensure_ascii=False))
            before = copy.deepcopy(decoded)
            with self.subTest(output=output):
                # JSON 只解码一次，不能再把输出中的反斜杠序列当转义字符解释。
                if allowed:
                    self.assertIsNone(validate_acceptance_evidence(*decoded))
                    self.assertIsNone(validate_task_transition(
                        "review", "done", acceptance=decoded[0], evidence=decoded[1]))
                else:
                    with self.assertRaises(ValueError):
                        validate_acceptance_evidence(*decoded)
                    with self.assertRaises(ValueError):
                        validate_task_transition("review", "done", acceptance=decoded[0],
                                                 evidence=decoded[1])
                self.assertEqual(decoded, before)

    def test_missing_evidence_and_command_whitespace_mismatch(self):
        for evidence in ([], self.evidence[:1],
                         [dict(self.evidence[0], cmd="unit "), self.evidence[1]]):
            with self.subTest(evidence=evidence):
                with self.assertRaises(ValueError):
                    validate_acceptance_evidence(self.predicates, evidence)

    def test_exit_or_literal_output_mismatch_rejected(self):
        for record in (dict(self.evidence[1], exit=0),
                       dict(self.evidence[1], output_tail="已拒绝 输入")):
            with self.subTest(record=record):
                with self.assertRaises(ValueError):
                    validate_acceptance_evidence(self.predicates, [self.evidence[0], record])

    def test_duplicate_command_results_are_ambiguous(self):
        for extra in (self.evidence[0], dict(self.evidence[0], exit=1)):
            with self.assertRaisesRegex(ValueError, "重复 cmd"):
                validate_acceptance_evidence(self.predicates, self.evidence + [extra])

    def test_every_predicate_for_same_command_must_hold(self):
        predicates = [{"cmd": "negative", "expect_exit": 2}, self.predicates[1]]
        validate_acceptance_evidence(predicates, self.evidence)
        with self.assertRaises(ValueError):
            validate_acceptance_evidence(predicates + [{"cmd": "negative"}], self.evidence)

    def test_same_command_output_predicates_are_conjunctive_in_any_order(self):
        predicates = [{"cmd": "check", "expect_contains": "unit passed"},
                      {"cmd": "check", "expect_contains": "report saved"}]
        for ordered in (predicates, predicates[::-1]):
            for output, allowed in (("unit passed; report saved", True),
                                     ("unit passed", False), ("report saved", False)):
                records = [{"cmd": "check", "exit": 0, "output_tail": output}]
                before = copy.deepcopy((ordered, records))
                with self.subTest(order=ordered, output=output):
                    if allowed:
                        self.assertIsNone(validate_acceptance_evidence(ordered, records))
                        self.assertIsNone(validate_task_transition(
                            "review", "done", acceptance=ordered, evidence=records))
                    else:
                        with self.assertRaises(ValueError):
                            validate_acceptance_evidence(ordered, records)
                        with self.assertRaises(ValueError):
                            validate_task_transition("review", "done", acceptance=ordered,
                                                     evidence=records)
                    self.assertEqual((ordered, records), before)

    def test_invalid_containers_and_records_rejected(self):
        for acceptance, evidence in ((None, []), ([], []), ("unit", []),
                                     (["unit"], []), (self.predicates, None),
                                     (self.predicates, self.evidence + [{}])):
            with self.subTest(acceptance=acceptance, evidence=evidence):
                with self.assertRaises(ValueError):
                    validate_acceptance_evidence(acceptance, evidence)

    def test_unrelated_records_do_not_override_predicates_but_must_be_valid(self):
        predicates = [{"cmd": "unit"}]
        required = {"cmd": "unit", "exit": 0, "output_tail": "passed"}
        extra = {"cmd": "diagnostic", "exit": 7, "output_tail": "diagnostic failed"}
        for records, allowed in (([required, extra], True), ([extra, required], True),
                                 ([extra], False),
                                 ([required, dict(extra, exit=True)], False),
                                 ([required, dict(extra, output_tail=None)], False),
                                 ([required, extra, dict(extra)], False)):
            before = copy.deepcopy((predicates, records))
            with self.subTest(records=records):
                # 不关联的失败记录可保留，但不能替代验收命令或绕过快照 schema。
                if allowed:
                    self.assertIsNone(validate_acceptance_evidence(predicates, records))
                    self.assertIsNone(validate_task_transition(
                        "review", "done", acceptance=predicates, evidence=records))
                else:
                    with self.assertRaises(ValueError):
                        validate_acceptance_evidence(predicates, records)
                    with self.assertRaises(ValueError):
                        validate_task_transition("review", "done", acceptance=predicates,
                                                 evidence=records)
                self.assertEqual((predicates, records), before)

    def test_inputs_unchanged_on_success_and_failure(self):
        before = copy.deepcopy((self.predicates, self.evidence))
        validate_acceptance_evidence(self.predicates, self.evidence)
        with self.assertRaises(ValueError):
            validate_acceptance_evidence(self.predicates, self.evidence[:1])
        self.assertEqual((self.predicates, self.evidence), before)

    def test_evidence_extensions_cannot_override_acceptance(self):
        predicates = [{"cmd": "check", "expect_contains": "passed"}]
        for exit_code, output, allowed in ((0, "passed", True), (1, "passed", False),
                                           (0, "failed", False)):
            records = [dict(cmd="check", exit=exit_code, output_tail=output,
                            expect_exit=exit_code, expect_contains=output,
                            passed=True, status="done")]
            before = copy.deepcopy((predicates, records))
            with self.subTest(exit=exit_code, output=output):
                # 证据中的期望值及成功声明不能覆盖任务卡谓词，默认退出码仍为 0。
                if allowed:
                    self.assertIsNone(validate_acceptance_evidence(predicates, records))
                    self.assertIsNone(validate_task_transition(
                        "review", "done", acceptance=predicates, evidence=records))
                else:
                    with self.assertRaises(ValueError):
                        validate_acceptance_evidence(predicates, records)
                    with self.assertRaises(ValueError):
                        validate_task_transition("review", "done", acceptance=predicates,
                                                 evidence=records)
                self.assertEqual((predicates, records), before)

    def test_outputs_from_different_commands_cannot_be_pooled_for_done(self):
        predicates = [{"cmd": "unit", "expect_contains": "unit passed"},
                      {"cmd": "report", "expect_contains": "report saved"}]
        records = [{"cmd": "unit", "exit": 0, "output_tail": "unit passed"},
                   {"cmd": "report", "exit": 0, "output_tail": "report saved"}]
        before = copy.deepcopy((predicates, records))
        self.assertIsNone(validate_acceptance_evidence(predicates, records))
        self.assertIsNone(validate_task_transition(
            "review", "done", acceptance=predicates, evidence=records))
        swapped = [dict(records[0], output_tail=records[1]["output_tail"]),
                   dict(records[1], output_tail=records[0]["output_tail"])]
        # 所需文本虽都存在于快照，仍必须分别属于各自 cmd 的结果。
        with self.assertRaises(ValueError):
            validate_acceptance_evidence(predicates, swapped)
        with self.assertRaises(ValueError):
            validate_task_transition("review", "done", acceptance=predicates, evidence=swapped)
        self.assertEqual((predicates, records), before)

    def test_command_identity_keeps_case_and_unicode_normalization_distinct(self):
        command = "check-caf\u00e9"
        predicates = [{"cmd": command}]
        for variant in (command, "CHECK-caf\u00e9", "check-cafe\u0301"):
            records = [{"cmd": variant, "exit": 0, "output_tail": "passed"}]
            before = copy.deepcopy((predicates, records))
            with self.subTest(command=variant):
                # 每种命令原文自身都是合法的，匹配时不能自动折叠身份。
                self.assertIsNone(validate_acceptance_evidence([{"cmd": variant}], records))
                if variant == command:
                    validate_task_transition("review", "done", acceptance=predicates,
                                             evidence=records)
                else:
                    with self.assertRaises(ValueError):
                        validate_acceptance_evidence(predicates, records)
                    with self.assertRaises(ValueError):
                        validate_task_transition("review", "done", acceptance=predicates,
                                                 evidence=records)
                self.assertEqual((predicates, records), before)
