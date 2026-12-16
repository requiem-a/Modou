import copy
import unittest

from agentspec_core import (
    BLACKBOARD_GENESIS_HASH,
    assess_authorization_with_basis,
    canonical_blackboard_event_hash,
    validate_blackboard_hash_chain,
    validate_event_task_reference,
    validate_task_claim,
    validate_task_transition,
    validate_ticket_intent,
)


class S1WorkflowTests(unittest.TestCase):
    def test_failed_review_returns_through_recovery_before_done(self):
        acceptance = [dict(cmd="local-check", expect_contains="通过")]
        failed = [dict(cmd="local-check", exit=1, output_tail="失败")]
        passed = [dict(cmd="local-check", exit=0, output_tail="通过")]
        before = copy.deepcopy((acceptance, failed, passed))
        state = "review"
        with self.assertRaises(ValueError):
            validate_task_transition(state, "done", acceptance=acceptance, evidence=failed)
        with self.assertRaisesRegex(ValueError, "reason"):
            validate_task_transition(state, "doing")
        validate_task_transition(state, "doing", reason="验收失败，修复后重试")
        state = "doing"
        validate_task_transition(state, "blocked")
        state = "blocked"
        # 成功证据也不能绕过阻塞恢复与 review。
        with self.assertRaisesRegex(ValueError, "非法任务状态转移"):
            validate_task_transition(state, "done", acceptance=acceptance, evidence=passed)
        validate_task_transition(state, "doing")
        state = "doing"
        validate_task_transition(state, "review")
        state = "review"
        # 重试历史不可直接作为结果快照，调用方需显式选择本轮记录。
        with self.assertRaisesRegex(ValueError, "重复 cmd"):
            validate_task_transition(state, "done", acceptance=acceptance,
                                     evidence=failed + passed)
        self.assertIsNone(validate_task_transition(
            state, "done", acceptance=acceptance, evidence=passed))
        self.assertEqual((acceptance, failed, passed), before)

    def test_authorized_hierarchy_acceptance_and_delivery_audit(self):
        auth = dict(mode="auto", rule_id="local-check", approved_by="")
        matrix = {mode: dict(reversible=mode == "auto", irreversible=False)
                  for mode in ("off", "observe", "auto")}
        acceptance = [dict(cmd="local-check", expect_contains="通过")]
        evidence = [dict(cmd="local-check", exit=0, output_tail="检查通过")]
        before = copy.deepcopy((auth, matrix, acceptance, evidence))
        self.assertEqual(assess_authorization_with_basis(
            auth, matrix, reversible=True, rule_accepted=True), "execute")
        validate_ticket_intent("验证自动化闭环", acceptance)
        goal = dict(id="G-0001", level=0, owner="主会话")
        parent = dict(id="T-0001", title="领域验证", level=1, domain="开发",
                      owner="一级-开发", parent="G-0001", deps=[], status="pending",
                      acceptance=acceptance, created_at="2026-12-16T00:00:00Z", auth=auth)
        worker = dict(parent, id="T-0002", level=2, owner="二级-开发-01", parent="T-0001")
        validate_task_claim(parent, {goal["id"]: goal})
        validate_task_claim(worker, {parent["id"]: parent})
        for current, target in (("claimed", "doing"), ("doing", "review")):
            validate_task_transition(current, target)
        with self.assertRaises(ValueError):
            validate_task_transition("review", "done", acceptance=acceptance,
                                     evidence=[dict(evidence[0], exit=1)])
        validate_task_transition("review", "done", acceptance=acceptance, evidence=evidence)
        completed = dict(worker, status="done")
        events = []
        previous = BLACKBOARD_GENESIS_HASH
        for kind in ("trigger", "assess", "decision", "claim", "progress", "test",
                     "review", "done", "deliver", "followup"):
            event = dict(ts="2026-12-16T00:00:00Z", session=worker["owner"],
                         type=kind, task=worker["id"], msg="自动化来源 local-check",
                         prev_hash=previous)
            validate_event_task_reference(event, {completed["id"]: completed})
            event["hash"] = canonical_blackboard_event_hash(event)
            previous = event["hash"]
            events.append(event)
        validate_blackboard_hash_chain(events, previous)
        tampered = copy.deepcopy(events)
        tampered[-1]["msg"] = "修改跟进记录"
        with self.assertRaises(ValueError):
            validate_blackboard_hash_chain(tampered, previous)
        self.assertEqual((auth, matrix, acceptance, evidence), before)
