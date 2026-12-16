import copy
from itertools import product
import unittest

from agentspec_core import assess_authorization_with_basis, validate_authorization_basis


class AuthorizationGateTests(unittest.TestCase):
    def setUp(self):
        self.auth = dict(mode="auto", rule_id="local-rule", approved_by="human:alice")
        self.matrix = {mode: dict(reversible=mode != "observe",
                                  irreversible=mode != "observe")
                       for mode in ("off", "observe", "auto")}

    def test_modes_flags_categories_and_matrix_permissions(self):
        for mode, reversible, explicit, rule, permitted in product(
                ("off", "observe", "auto"), (False, True), (False, True),
                (False, True), (False, True)):
            matrix = copy.deepcopy(self.matrix)
            category = "reversible" if reversible else "irreversible"
            matrix[mode][category] = permitted if mode != "observe" else False
            if mode == "observe":
                expected = "would-accept" if explicit or rule else "reject"
            else:
                allowed = explicit if mode == "off" else rule
                expected = "execute" if allowed and permitted else "reject"
            with self.subTest(mode=mode, reversible=reversible, explicit=explicit,
                              rule=rule, permitted=permitted):
                self.assertEqual(assess_authorization_with_basis(
                    dict(self.auth, mode=mode), matrix, reversible=reversible,
                    human_approvers=["human:alice"], explicit_instruction=explicit,
                    rule_accepted=rule), expected)

    def test_rule_permission_cannot_bypass_human_approval(self):
        for mode in ("off", "observe", "auto"):
            for approver in ("", "human:unknown", "二级-开发-01"):
                with self.subTest(mode=mode, approver=approver):
                    with self.assertRaisesRegex(ValueError, "approved_by"):
                        assess_authorization_with_basis(
                            dict(self.auth, mode=mode, approved_by=approver), self.matrix,
                            reversible=False, human_approvers=["human:alice"],
                            explicit_instruction=True, rule_accepted=True)
        with self.assertRaises(ValueError):
            assess_authorization_with_basis(self.auth, self.matrix,
                                            reversible=False, rule_accepted=True)

    def test_reversible_execution_needs_no_human(self):
        self.assertEqual(assess_authorization_with_basis(
            dict(self.auth, approved_by=""), self.matrix,
            reversible=True, rule_accepted=True), "execute")

    def test_auth_extensions_cannot_self_authorize_or_supply_trusted_inputs(self):
        for mode in ("off", "observe", "auto"):
            auth = dict(self.auth, mode=mode, explicit_instruction=True,
                        rule_accepted=True, reversible=True,
                        human_approvers=["human:alice"], decision="execute")
            before = copy.deepcopy((auth, self.matrix))
            with self.subTest(mode=mode):
                # auth 中的留痕/扩展数据不能替代调用方独立提供的评估结果。
                self.assertEqual(assess_authorization_with_basis(
                    auth, self.matrix, reversible=True), "reject")
                expected = "would-accept" if mode == "observe" else "execute"
                self.assertEqual(assess_authorization_with_basis(
                    auth, self.matrix, reversible=True,
                    explicit_instruction=True, rule_accepted=True), expected)
                # 扩展字段既不能把不可逆分类改成可逆，也不能自荐可信真人集合。
                with self.assertRaisesRegex(ValueError, "approved_by"):
                    assess_authorization_with_basis(
                        auth, self.matrix, reversible=False,
                        explicit_instruction=True, rule_accepted=True)
                self.assertEqual(assess_authorization_with_basis(
                    auth, self.matrix, reversible=False, human_approvers=["human:alice"],
                    explicit_instruction=True, rule_accepted=True), expected)
                self.assertEqual((auth, self.matrix), before)

    def test_irreversible_approver_identity_is_exact_at_both_entries(self):
        trusted = "human:Jos\u00e9"
        for mode in ("off", "observe", "auto"):
            for approver in (trusted, trusted.upper(), " " + trusted, trusted + " ",
                             "human:Jose\u0301", trusted + "-other"):
                auth = dict(self.auth, mode=mode, approved_by=approver)
                humans = [trusted]
                before = copy.deepcopy((auth, self.matrix, humans))
                with self.subTest(mode=mode, approver=approver):
                    if approver == trusted:
                        self.assertIsNone(validate_authorization_basis(
                            auth, reversible=False, human_approvers=humans))
                        expected = "would-accept" if mode == "observe" else "execute"
                        self.assertEqual(assess_authorization_with_basis(
                            auth, self.matrix, reversible=False, human_approvers=humans,
                            explicit_instruction=True, rule_accepted=True), expected)
                    else:
                        with self.assertRaisesRegex(ValueError, "approved_by"):
                            validate_authorization_basis(auth, reversible=False,
                                                         human_approvers=humans)
                        with self.assertRaisesRegex(ValueError, "approved_by"):
                            assess_authorization_with_basis(
                                auth, self.matrix, reversible=False, human_approvers=humans,
                                explicit_instruction=True, rule_accepted=True)
                    self.assertEqual((auth, self.matrix, humans), before)

    def test_malformed_inputs_rejected_even_without_execution(self):
        for changes in ({"auth": {}}, {"matrix": {}}, {"reversible": 1},
                        {"explicit_instruction": 1}, {"rule_accepted": "true"},
                        {"human_approvers": "human:alice"}):
            args = dict(auth=self.auth, matrix=self.matrix, reversible=True)
            args.update(changes)
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    assess_authorization_with_basis(**args)

    def test_unused_matrix_branches_are_still_validated(self):
        matrix = copy.deepcopy(self.matrix)
        matrix["off"] = dict(reversible=False, irreversible=False)
        matrix["auto"]["irreversible"] = False
        # 合法的其他分支禁止执行，不影响当前 auto/reversible 分支。
        self.assertEqual(assess_authorization_with_basis(
            self.auth, matrix, reversible=True, rule_accepted=True), "execute")
        for mode, category, value in (("off", "reversible", 1),
                                       ("auto", "irreversible", "false"),
                                       ("observe", "irreversible", True)):
            invalid = copy.deepcopy(matrix)
            invalid[mode][category] = value
            before = copy.deepcopy((self.auth, invalid))
            for accepted in (False, True):
                with self.subTest(mode=mode, category=category, rule=accepted):
                    with self.assertRaises(ValueError):
                        assess_authorization_with_basis(
                            self.auth, invalid, reversible=True, rule_accepted=accepted)
                    self.assertEqual((self.auth, invalid), before)

    def test_success_rejection_and_failure_do_not_mutate_inputs(self):
        humans = ["human:alice"]
        before = copy.deepcopy((self.auth, self.matrix, humans))
        for accepted, expected in ((True, "execute"), (False, "reject")):
            self.assertEqual(assess_authorization_with_basis(
                self.auth, self.matrix, reversible=False,
                human_approvers=humans, rule_accepted=accepted), expected)
        with self.assertRaises(ValueError):
            assess_authorization_with_basis(self.auth, self.matrix, reversible=False)
        self.assertEqual((self.auth, self.matrix, humans), before)

    def test_reassessment_honors_revoked_approval_and_policy(self):
        humans = []
        cases = ((["human:alice"], True, True, "execute"),
                 ([], True, True, "invalid-approval"),
                 (["human:bob"], True, True, "invalid-approval"),
                 (["human:alice"], False, True, "reject"),
                 (["human:alice"], True, False, "reject"),
                 (["human:alice"], True, True, "execute"))
        for approved, permitted, rule, expected in cases:
            # 原对象就地更新，验证重试不会沿用先前的许可结果。
            humans[:] = approved
            self.matrix["auto"]["irreversible"] = permitted
            before = copy.deepcopy((self.auth, self.matrix, humans))
            with self.subTest(humans=approved, permitted=permitted, rule=rule):
                if expected == "invalid-approval":
                    with self.assertRaisesRegex(ValueError, "approved_by"):
                        assess_authorization_with_basis(
                            self.auth, self.matrix, reversible=False,
                            human_approvers=humans, rule_accepted=rule)
                else:
                    self.assertEqual(assess_authorization_with_basis(
                        self.auth, self.matrix, reversible=False,
                        human_approvers=humans, rule_accepted=rule), expected)
                self.assertEqual((self.auth, self.matrix, humans), before)
