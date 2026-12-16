import copy
import unittest

from agentspec_core import validate_authorization_basis


class AuthorizationBasisTests(unittest.TestCase):
    def setUp(self):
        self.auth = dict(mode="auto", rule_id="local-tests", approved_by="human:alice")

    def test_reversible_basis_all_modes_without_human_approval(self):
        for mode in ("off", "observe", "auto"):
            with self.subTest(mode=mode):
                self.assertIsNone(validate_authorization_basis(
                    dict(self.auth, mode=mode, approved_by="", rule_id=""), reversible=True))

    def test_irreversible_requires_known_human_in_every_mode(self):
        for mode in ("off", "observe", "auto"):
            auth = dict(self.auth, mode=mode)
            for humans in (["human:alice"], ("human:alice",),
                           {"human:alice"}, frozenset(("human:alice",))):
                self.assertIsNone(validate_authorization_basis(
                    auth, reversible=False, human_approvers=humans))
            for approver in ("", " \t", "human:unknown", "二级-开发-01"):
                with self.subTest(mode=mode, approver=approver):
                    with self.assertRaisesRegex(ValueError, "approved_by"):
                        validate_authorization_basis(dict(auth, approved_by=approver),
                                                     reversible=False,
                                                     human_approvers=["human:alice"])
            with self.assertRaises(ValueError):
                validate_authorization_basis(auth, reversible=False)

    def test_required_fields_and_types(self):
        for field in self.auth:
            auth = self.auth.copy()
            del auth[field]
            with self.subTest(missing=field):
                with self.assertRaises(ValueError):
                    validate_authorization_basis(auth, reversible=True)
        for auth in (None, [], "auto"):
            with self.assertRaises(ValueError):
                validate_authorization_basis(auth, reversible=True)
        for field, values in (("mode", (None, [], "AUTO", "auto ")),
                              ("rule_id", (None, [], 1, True)),
                              ("approved_by", (None, {}, 1, False))):
            for value in values:
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        validate_authorization_basis(dict(self.auth, **{field: value}),
                                                     reversible=True)

    def test_invalid_classification_and_human_collections(self):
        for reversible in (None, 0, 1, "true"):
            with self.assertRaises(ValueError):
                validate_authorization_basis(self.auth, reversible=reversible)
        for humans in (None, "human:alice", {}, [""], [" "], [None], [1]):
            with self.subTest(humans=humans):
                with self.assertRaises(ValueError):
                    validate_authorization_basis(self.auth, reversible=False,
                                                 human_approvers=humans)

    def test_success_and_failure_leave_inputs_unchanged(self):
        auth = dict(self.auth, extra={"source": "manual"})
        humans = ["human:alice"]
        before = copy.deepcopy((auth, humans))
        validate_authorization_basis(auth, reversible=False, human_approvers=humans)
        with self.assertRaises(ValueError):
            validate_authorization_basis(auth, reversible=False, human_approvers=[])
        self.assertEqual((auth, humans), before)
