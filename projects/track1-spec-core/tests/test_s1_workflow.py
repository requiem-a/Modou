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
    def test_legacy_task_needs_explicit_predicate_migration_before_done(self):
        acceptance = ["测试通过", "报告已生成"]
        task = dict(id="T-0002", title="迁移旧验收项", level=2, domain="开发",
                    owner="二级-开发-01", parent="T-0001", deps=[], status="pending",
                    acceptance=acceptance, created_at="2026-12-16T00:00:00Z")
        tasks = {"T-0001": dict(id="T-0001", level=1), task["id"]: task}
        self.assertIsNone(validate_task_claim(task, tasks))
        for target in ("claimed", "doing", "review"):
            validate_task_transition(task["status"], target)
            task["status"] = target
        evidence = [dict(cmd="local-check", exit=0, output_tail="测试通过"),
                    dict(cmd="report-check", exit=0, output_tail="报告已生成")]
        before = copy.deepcopy((tasks, evidence))
        with self.assertRaises(ValueError):
            validate_task_transition(task["status"], "done",
                                     acceptance=task["acceptance"], evidence=evidence)
        self.assertEqual((tasks, evidence), before)
        # 命令由调用方显式指定；复用原列表，确认失败后重试读取新的谓词。
        acceptance[0] = dict(cmd="local-check", expect_contains="测试通过")
        before_partial = copy.deepcopy((tasks, evidence))
        with self.assertRaises(ValueError):
            validate_ticket_intent(task["title"], task["acceptance"])
        with self.assertRaises(ValueError):
            validate_task_transition(task["status"], "done",
                                     acceptance=task["acceptance"], evidence=evidence)
        self.assertEqual((tasks, evidence), before_partial)
        acceptance[1] = dict(cmd="report-check", expect_contains="报告已生成")
        self.assertIs(task["acceptance"], acceptance)
        before = copy.deepcopy((tasks, evidence))
        self.assertIsNone(validate_ticket_intent(task["title"], task["acceptance"]))
        mismatched = [dict(evidence[0], cmd="other-check"), evidence[1]]
        # 迁移已完整，但测试或报告任一命令的结果缺失时仍不可完成。
        for records in (evidence[:1], evidence[1:], mismatched):
            before_missing = copy.deepcopy((tasks, evidence, records))
            with self.subTest(commands=[record["cmd"] for record in records]):
                with self.assertRaisesRegex(ValueError, "缺少对应 cmd"):
                    validate_task_transition(task["status"], "done",
                                             acceptance=task["acceptance"], evidence=records)
                self.assertEqual((tasks, evidence, records), before_missing)
        # 记录齐全仍须检查报告命令结果；复用同一快照验证修复后重试。
        for exit_code, output, error in ((1, "报告已生成", "退出码不符合"),
                                         (0, "报告失败", "输出不包含"),
                                         (0, "报告已生成", None)):
            evidence[1].update(exit=exit_code, output_tail=output)
            before_report = copy.deepcopy((tasks, evidence))
            with self.subTest(report_exit=exit_code, report_output=output):
                if error is None:
                    self.assertIsNone(validate_task_transition(
                        task["status"], "done", acceptance=task["acceptance"],
                        evidence=evidence))
                else:
                    with self.assertRaisesRegex(ValueError, error):
                        validate_task_transition(task["status"], "done",
                                                 acceptance=task["acceptance"], evidence=evidence)
                self.assertEqual((tasks, evidence), before_report)
        self.assertEqual((tasks, evidence), before)

    def test_irreversible_workflow_requires_trusted_human_before_execute(self):
        auth = dict(mode="auto", rule_id="irreversible-rule", approved_by="")
        matrix = {"off": dict(reversible=False, irreversible=False),
                  "observe": dict(reversible=False, irreversible=False),
                  "auto": dict(reversible=True, irreversible=True)}
        acceptance = [dict(cmd="local-check")]
        evidence = [dict(cmd="local-check", exit=0, output_tail="OK")]
        task = dict(id="T-0002", title="执行不可逆步骤", level=2, domain="开发",
                    owner="二级-开发-01", parent="T-0001", deps=[], status="pending",
                    acceptance=acceptance, created_at="2026-12-16T00:00:00Z")
        # 票据、领取和成功证据均有效，仍不能绕过不可逆动作的真人授权。
        self.assertIsNone(validate_ticket_intent(task["title"], acceptance))
        self.assertIsNone(validate_task_claim(task, {"T-0001": {"id": "T-0001", "level": 1}}))
        self.assertIsNone(validate_task_transition(
            "review", "done", acceptance=acceptance, evidence=evidence))
        with self.assertRaisesRegex(ValueError, "approved_by"):
            assess_authorization_with_basis(
                auth, matrix, reversible=False, rule_accepted=True)
        auth["approved_by"] = "human:alice"
        humans = ["human:alice"]
        for current_humans, allowed in ((["human:alice"], True), ([], False),
                                        (["human:bob"], False), (["human:alice"], True)):
            humans[:] = current_humans
            before = copy.deepcopy((auth, matrix, humans))
            with self.subTest(human_approvers=current_humans):
                if allowed:
                    self.assertEqual(assess_authorization_with_basis(
                        auth, matrix, reversible=False, human_approvers=humans,
                        rule_accepted=True), "execute")
                else:
                    with self.assertRaisesRegex(ValueError, "approved_by"):
                        assess_authorization_with_basis(
                            auth, matrix, reversible=False, human_approvers=humans,
                            rule_accepted=True)
                self.assertEqual((auth, matrix, humans), before)
        # 真人批准仍在，但策略被撤销时重新评估必须拒绝；恢复策略后才放行。
        matrix["auto"]["irreversible"] = False
        before = copy.deepcopy((auth, matrix, humans))
        self.assertEqual(assess_authorization_with_basis(
            auth, matrix, reversible=False, human_approvers=humans,
            rule_accepted=True), "reject")
        self.assertEqual((auth, matrix, humans), before)
        matrix["auto"]["irreversible"] = True
        before = copy.deepcopy((auth, matrix, humans))
        self.assertEqual(assess_authorization_with_basis(
            auth, matrix, reversible=False, human_approvers=humans,
            rule_accepted=True), "execute")
        self.assertEqual((auth, matrix, humans), before)

    def test_valid_task_and_evidence_do_not_imply_execution_authorization(self):
        acceptance = [dict(cmd="local-check", expect_contains="通过")]
        evidence = [dict(cmd="local-check", exit=0, output_tail="检查通过")]
        auth = dict(mode="observe", rule_id="local-check", approved_by="")
        task = dict(id="T-0002", title="验证授权边界", level=2, domain="开发",
                    owner="二级-开发-01", parent="T-0001", deps=[], status="pending",
                    acceptance=acceptance, created_at="2026-12-16T00:00:00Z", auth=auth)
        index = {"T-0001": dict(id="T-0001", level=1)}
        matrix = {mode: dict(reversible=mode != "observe", irreversible=False)
                  for mode in ("off", "observe", "auto")}
        for mode, explicit, rule, expected in (
                ("observe", False, True, "would-accept"),
                ("off", False, True, "reject"),
                ("off", True, False, "execute"),
                ("auto", False, False, "reject"),
                ("auto", False, True, "execute")):
            auth["mode"] = mode
            before = copy.deepcopy((task, index, matrix, evidence))
            with self.subTest(mode=mode, rule=rule):
                # 结构、领取和证据门通过，不能替代执行方独立调用授权门。
                self.assertIsNone(validate_ticket_intent(task["title"], acceptance))
                self.assertIsNone(validate_task_claim(task, index))
                self.assertIsNone(validate_task_transition(
                    "review", "done", acceptance=acceptance, evidence=evidence))
                self.assertEqual(assess_authorization_with_basis(
                    auth, matrix, reversible=True, explicit_instruction=explicit,
                    rule_accepted=rule), expected)
                self.assertEqual((task, index, matrix, evidence), before)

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

    def test_parent_completion_requires_declared_domain_command_evidence(self):
        goal = dict(id="G-0001", level=0, owner="主会话")
        parent = dict(id="T-0001", title="领域验收", level=1, domain="开发",
                      owner="一级-开发", parent=goal["id"], deps=[], status="pending",
                      acceptance=[dict(cmd="domain-check", expect_contains="领域通过")],
                      created_at="2026-12-16T00:00:00Z")
        worker = dict(parent, id="T-0002", level=2, owner="二级-开发-01",
                      parent=parent["id"], acceptance=[dict(cmd="unit-check")])
        tasks = {task["id"]: task for task in (goal, parent, worker)}
        for task in (parent, worker):
            validate_task_claim(task, tasks)
            for target in ("claimed", "doing", "review"):
                validate_task_transition(task["status"], target)
                task["status"] = target
        child_evidence = [dict(cmd="unit-check", exit=0, output_tail="单测通过")]
        validate_task_transition(worker["status"], "done",
                                 acceptance=worker["acceptance"], evidence=child_evidence)
        worker["status"] = "done"
        domain_result = dict(cmd="domain-check", exit=0, output_tail="领域通过")
        cases = (
            (child_evidence, "缺少对应 cmd"),
            (child_evidence + [dict(domain_result, exit=1)], "退出码不符合"),
            (child_evidence + [dict(domain_result, output_tail="领域失败")], "输出不包含"),
            # 失败和成功历史不能按排列顺序隐式选取执行结果。
            (child_evidence + [dict(domain_result, exit=1), domain_result], "重复 cmd"),
            (child_evidence + [domain_result, dict(domain_result, exit=1)], "重复 cmd"),
            (child_evidence + [domain_result], None),
        )
        for records, expected_error in cases:
            before = copy.deepcopy((tasks, records))
            with self.subTest(expected_error=expected_error,
                              exits=[record["exit"] for record in records]):
                if expected_error is None:
                    self.assertIsNone(validate_task_transition(
                        parent["status"], "done", acceptance=parent["acceptance"],
                        evidence=records))
                else:
                    # 子任务成功不能掩盖父任务谓词失败或证据快照有歧义。
                    with self.assertRaisesRegex(ValueError, expected_error):
                        validate_task_transition(parent["status"], "done",
                                                 acceptance=parent["acceptance"],
                                                 evidence=records)
                self.assertEqual((tasks, records), before)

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
        tasks = {parent["id"]: parent, worker["id"]: worker}
        validate_task_claim(worker, tasks)
        for target in ("claimed", "doing", "review"):
            validate_task_transition(worker["status"], target)
            # 流程层记录已验证的状态，再用同一任务和索引处理重复领取。
            worker["status"] = target
            before_retry = copy.deepcopy(tasks)
            with self.subTest(retry_status=target):
                with self.assertRaisesRegex(ValueError, "非法任务状态转移"):
                    validate_task_claim(worker, tasks)
                self.assertEqual(tasks, before_retry)
        successor = dict(worker, id="T-0003", title="后续验证", status="pending",
                         deps=[worker["id"]])
        tasks[successor["id"]] = successor
        before_completion = copy.deepcopy(tasks)
        with self.assertRaises(ValueError):
            validate_task_transition(worker["status"], "done", acceptance=acceptance,
                                     evidence=[dict(evidence[0], exit=1)])
        self.assertEqual(tasks, before_completion)
        validate_task_transition(worker["status"], "done", acceptance=acceptance, evidence=evidence)
        # 验收通过尚未更新当前记录时，后续任务依赖门仍须阻断领取。
        with self.assertRaisesRegex(ValueError, "尚未 done"):
            validate_task_claim(successor, tasks)
        self.assertEqual(tasks, before_completion)
        worker["status"] = "done"
        before_done_retry = copy.deepcopy(tasks)
        self.assertIsNone(validate_task_claim(successor, tasks))
        self.assertEqual(tasks, before_done_retry)
        # 完成已记入当前索引后，成功证据也不能允许重复提交完成。
        with self.assertRaisesRegex(ValueError, "非法任务状态转移"):
            validate_task_transition(worker["status"], "done", acceptance=acceptance,
                                     evidence=evidence)
        self.assertEqual(tasks, before_done_retry)
        events = []
        previous = BLACKBOARD_GENESIS_HASH
        for kind in ("trigger", "assess", "decision", "claim", "progress", "test",
                     "review", "done", "deliver", "followup"):
            event = dict(ts="2026-12-16T00:00:00Z", session=worker["owner"],
                         type=kind, task=worker["id"], msg="自动化来源 local-check",
                         prev_hash=previous)
            validate_event_task_reference(event, tasks)
            event["hash"] = canonical_blackboard_event_hash(event)
            previous = event["hash"]
            events.append(event)
        validate_blackboard_hash_chain(events, previous)
        tampered = copy.deepcopy(events)
        tampered[-1]["msg"] = "修改跟进记录"
        with self.assertRaises(ValueError):
            validate_blackboard_hash_chain(tampered, previous)
        self.assertEqual(tasks, before_done_retry)
        self.assertEqual((auth, matrix, acceptance, evidence), before)
