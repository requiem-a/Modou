import copy
import unittest

from agentspec_core import validate_event_task_reference


class EventTaskReferenceTests(unittest.TestCase):
    def setUp(self):
        self.event = dict(ts="2026-12-16T00:00:00Z", session="二级-开发-01",
                          type="claim", task="T-0001", msg="领取", prev_hash="prior")
        self.task = dict(id="T-0001", title="自动化任务", level=2, domain="开发",
                         owner="二级-开发-01", parent="T-0000", deps=[], status="done",
                         acceptance=["测试通过"], created_at="2026-12-16T00:00:00Z")

    def test_valid_history_does_not_require_current_claimed_state(self):
        self.assertIsNone(validate_event_task_reference(
            self.event, {"T-0001": self.task}))

    def test_null_task_is_allowed(self):
        self.assertIsNone(validate_event_task_reference(dict(self.event, task=None), {}))

    def test_missing_wrong_identity_or_invalid_task_rejected(self):
        for index in ({}, {"T-0001": []},
                      {"T-0001": dict(self.task, id="T-0002")},
                      {"T-0001": dict(self.task, status="unknown")},
                      {"T-0001": {"id": "T-0001"}}):
            with self.subTest(index=index):
                before = copy.deepcopy((self.event, index))
                with self.assertRaises(ValueError):
                    validate_event_task_reference(self.event, index)
                self.assertEqual((self.event, index), before)

    def test_invalid_event_or_index_rejected(self):
        for event, index in ((None, {}), (dict(self.event, task=[]), {}),
                             (self.event, None), (dict(self.event, task=None), [])):
            with self.subTest(event=event, index=index):
                with self.assertRaises(ValueError):
                    validate_event_task_reference(event, index)

    def test_success_does_not_mutate_inputs(self):
        index = {"T-0001": self.task}
        before = copy.deepcopy((self.event, index))
        validate_event_task_reference(self.event, index)
        self.assertEqual((self.event, index), before)
