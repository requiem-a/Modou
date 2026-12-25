from copy import deepcopy
import json
import unittest

from demo.blackboard import chain_events
from demo.delivery import build_report
from demo.followup import route_followup


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.task = {"id": "T-0002", "dispatchId": 1, "status": "done",
                     "title": "Greeting", "owner": "二级-开发-01",
                     "auth": {"rule_id": "demo-rule"},
                     "acceptance": [{"cmd": "check"}],
                     "evidence": [{"cmd": "check", "exit": 0, "output_tail": "OK"}]}
        self.report = build_report(self.task)
        self.event = {"ts": self.report["delivered_at"], "session": self.task["owner"],
                      "type": "deliver", "task": self.task["id"],
                      "msg": json.dumps(self.report)}
        self.board = chain_events([self.event])

    def test_routes_verified_delivery_without_mutating_context(self):
        before = deepcopy((self.report, self.task, self.board))
        event = route_followup(self.report, " continue ", task=self.task, blackboard=self.board)
        self.assertEqual(event["session"], self.task["owner"])
        self.assertEqual(json.loads(event["msg"])["message"], "continue")
        self.assertEqual((self.report, self.task, self.board), before)

    def test_rejects_replaced_worker_or_attempt_despite_valid_format(self):
        for patch in ({"worker": "二级-开发-02"}, {"dispatchId": 2}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                route_followup({**self.report, **patch}, "retry",
                               task=self.task, blackboard=self.board)
        for patch in ({"owner": "二级-开发-02"}, {"dispatchId": 2}, {"status": "doing"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                route_followup(self.report, "retry", task={**self.task, **patch},
                               blackboard=self.board)

    def test_requires_context_and_matching_recorded_delivery(self):
        with self.assertRaises(ValueError):
            route_followup(self.report, "retry")
        for board in ([], chain_events([{**self.event, "type": "note"}]),
                      chain_events([{**self.event, "session": "主会话"}]),
                      chain_events([{**self.event, "msg": "broken JSON"}])):
            with self.subTest(board=board), self.assertRaises(ValueError):
                route_followup(self.report, "retry", task=self.task, blackboard=board)
        altered = deepcopy(self.board)
        altered[0]["msg"] = "tampered"
        with self.assertRaises(ValueError):
            route_followup(self.report, "retry", task=self.task, blackboard=altered)

    def test_latest_delivery_supersedes_older_matching_report(self):
        replacement = {**self.report, "worker": "二级-开发-02"}
        board = chain_events([self.event, {**self.event, "msg": json.dumps(replacement)}])
        with self.assertRaises(ValueError):
            route_followup(self.report, "retry", task=self.task, blackboard=board)
