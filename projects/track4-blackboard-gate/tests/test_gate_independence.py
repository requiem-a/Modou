from unittest.mock import Mock, patch
import unittest

from gate import check_verification


class IndependentReviewTests(unittest.TestCase):
    OWNER = "二级-开发-01"

    def review(self, session):
        return {"ts": "2026-12-16T12:00:00Z", "session": session,
                "type": "review", "task": "T-0001", "msg": "review"}

    def check(self, events, **options):
        return check_verification("T-0001", [{"cmd": "python3 -m unittest"}], [
            {"cmd": "python3 -m unittest", "exit": 0, "output_tail": ""}],
            events, **options)

    def test_missing_or_invalid_owner_rejects_before_approval_or_execution(self):
        adapter = Mock(return_value=True)
        for owner in (None, "", "bad", True, [], "二级-开发-01\n"):
            with self.subTest(owner=owner), patch("gate.subprocess.run") as run:
                result = self.check([self.review("一级-审查")], owner=owner,
                                    review_approved=adapter, rerun=True)
                self.assertEqual(result["reasons"][0]["code"], "invalid_owner")
                run.assert_not_called()
        self.assertFalse(self.check([self.review("一级-审查")])["passed"])
        adapter.assert_not_called()

    def test_self_review_cannot_replace_independent_review(self):
        adapter = Mock(return_value=True)
        events = [self.review("一级-审查"), self.review(self.OWNER)]
        with patch("gate.subprocess.run") as run:
            result = self.check(events, owner=self.OWNER, review_approved=adapter, rerun=True)
            self.assertEqual(result, {"passed": False, "reasons": [{
                "code": "self_review", "message": "task owner cannot approve their own work"}]})
            adapter.assert_not_called()
            run.assert_not_called()
        result = self.check(events + [self.review("一级-审查")], owner=self.OWNER,
                            review_approved=lambda event: True)
        self.assertEqual(result, {"passed": True, "reasons": []})

    def test_owner_identity_is_not_limited_to_worker_level(self):
        for owner in ("主会话", "一级-审查", self.OWNER):
            with self.subTest(owner=owner):
                result = self.check([self.review(owner)], owner=owner,
                                    review_approved=lambda event: True)
                self.assertEqual(result["reasons"][0]["code"], "self_review")
