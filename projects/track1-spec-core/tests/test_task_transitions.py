import copy
import unittest

from agentspec_core import validate_task_transition


class TaskTransitionTests(unittest.TestCase):
    def test_complete_state_matrix_with_valid_reason_and_evidence(self):
        states = ("pending", "claimed", "doing", "review", "blocked", "done")
        # 独立列出契约边，不从实现的转移表生成期望结果。
        allowed = {("pending", "claimed"), ("claimed", "doing"),
                   ("doing", "review"), ("doing", "blocked"),
                   ("review", "doing"), ("review", "done"), ("blocked", "doing")}
        arguments = dict(reason="修复后重试", acceptance=[{"cmd": "check"}],
                         evidence=[{"cmd": "check", "exit": 0, "output_tail": "OK"}])
        before = copy.deepcopy(arguments)
        for current in states:
            for target in states:
                with self.subTest(current=current, target=target):
                    if (current, target) in allowed:
                        self.assertIsNone(validate_task_transition(current, target, **arguments))
                    else:
                        with self.assertRaisesRegex(ValueError, "非法任务状态转移"):
                            validate_task_transition(current, target, **arguments)
                    self.assertEqual(arguments, before)

    def test_all_contract_transitions(self):
        for current, target in (("pending", "claimed"), ("claimed", "doing"),
                                ("doing", "review"), ("doing", "blocked"),
                                ("blocked", "doing")):
            with self.subTest(current=current, target=target):
                self.assertIsNone(validate_task_transition(current, target))
        self.assertIsNone(validate_task_transition("review", "doing", reason="验收未通过"))

    def test_done_requires_each_predicate_to_pass(self):
        acceptance = [{"cmd": "unit"}, {"cmd": "report", "expect_contains": "已生成"}]
        evidence = [{"cmd": "unit", "exit": 0, "output_tail": ""},
                    {"cmd": "report", "exit": 0, "output_tail": "报告已生成"}]
        before = copy.deepcopy((acceptance, evidence))
        self.assertIsNone(validate_task_transition(
            "review", "done", acceptance=acceptance, evidence=evidence))
        for records in ([], evidence[:1],
                        [dict(evidence[0], exit=1), evidence[1]],
                        [evidence[0], dict(evidence[1], output_tail="失败")]):
            with self.subTest(records=records):
                with self.assertRaises(ValueError):
                    validate_task_transition("review", "done", acceptance=acceptance,
                                             evidence=records)
        self.assertEqual((acceptance, evidence), before)

    def test_done_without_evidence_or_predicates_is_rejected(self):
        for arguments in ({}, {"acceptance": [{"cmd": "unit"}]},
                          {"acceptance": [], "evidence": []},
                          {"acceptance": ["旧文本验收"], "evidence": []}):
            with self.subTest(arguments=arguments):
                with self.assertRaises(ValueError):
                    validate_task_transition("review", "done", **arguments)

    def test_evidence_cannot_allow_illegal_jump_to_done(self):
        for current in ("pending", "claimed", "doing", "blocked", "done"):
            with self.subTest(current=current):
                with self.assertRaisesRegex(ValueError, "非法任务状态转移"):
                    validate_task_transition(current, "done", acceptance=[{"cmd": "unit"}],
                        evidence=[{"cmd": "unit", "exit": 0, "output_tail": ""}])

    def test_expected_nonzero_exit_is_valid_negative_test_evidence(self):
        self.assertIsNone(validate_task_transition(
            "review", "done", acceptance=[{"cmd": "invalid", "expect_exit": 2}],
            evidence=[{"cmd": "invalid", "exit": 2, "output_tail": "rejected"}]))

    def test_illegal_transitions_rejected(self):
        for current, target in (("pending", "doing"), ("claimed", "done"),
                                ("doing", "done"), ("review", "blocked"),
                                ("blocked", "review"), ("done", "doing"),
                                ("pending", "pending")):
            with self.subTest(current=current, target=target):
                with self.assertRaises(ValueError):
                    validate_task_transition(current, target)

    def test_invalid_states_rejected(self):
        for current, target in ((None, "claimed"), ("unknown", "doing"),
                                ("pending", None), ("pending", "unknown"),
                                (1, "claimed"), ("pending", 1)):
            with self.subTest(current=current, target=target):
                with self.assertRaises(ValueError):
                    validate_task_transition(current, target, reason="reason")

    def test_review_return_requires_nonempty_reason(self):
        for reason in (None, "", " \t\n", 1, True, [], {}):
            with self.subTest(reason=reason):
                with self.assertRaises(ValueError):
                    validate_task_transition("review", "doing", reason=reason)

    def test_reason_is_only_needed_for_review_return(self):
        self.assertIsNone(validate_task_transition("doing", "blocked"))
        self.assertIsNone(validate_task_transition("blocked", "doing"))
