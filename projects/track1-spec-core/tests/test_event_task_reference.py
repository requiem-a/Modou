import copy
import unittest

from agentspec_core import (
    BLACKBOARD_GENESIS_HASH,
    canonical_blackboard_event_hash,
    validate_blackboard_hash_chain,
    validate_event_task_reference,
)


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

    def test_automation_events_preserve_task_reference_checks(self):
        for kind in ("trigger", "assess", "decision", "deliver", "followup"):
            with self.subTest(kind=kind):
                event = dict(self.event, type=kind)
                index = {"T-0001": self.task}
                before = copy.deepcopy((event, index))
                self.assertIsNone(validate_event_task_reference(event, index))
                with self.assertRaises(ValueError):
                    validate_event_task_reference(event, {})
                self.assertIsNone(validate_event_task_reference(
                    dict(event, task=None), {}))
                self.assertEqual((event, index), before)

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

    def test_retry_uses_current_task_index_snapshot_without_caching(self):
        index = {"T-0001": self.task}
        for replacement in (self.task, None, dict(self.task, id="T-0002"),
                            dict(self.task, acceptance=[]), self.task):
            if replacement is None:
                index.pop("T-0001", None)
            else:
                index["T-0001"] = replacement
            before = copy.deepcopy((self.event, index))
            with self.subTest(replacement=replacement):
                if replacement is self.task:
                    self.assertIsNone(validate_event_task_reference(self.event, index))
                else:
                    with self.assertRaises(ValueError):
                        validate_event_task_reference(self.event, index)
                self.assertEqual((self.event, index), before)

    def test_valid_delivery_chain_does_not_prove_current_task_reference(self):
        events = []
        head = BLACKBOARD_GENESIS_HASH
        for kind in ("deliver", "followup"):
            event = dict(self.event, type=kind, prev_hash=head)
            head = canonical_blackboard_event_hash(event)
            event["hash"] = head
            events.append(event)
        valid_index = {self.task["id"]: self.task}
        for event in events:
            self.assertIsNone(validate_event_task_reference(event, valid_index))
        # 任务卡独立持久化；黑板链未变并不能证明当前任务卡仍存在且有效。
        for index in ({}, {self.task["id"]: dict(self.task, id="T-0002")},
                      {self.task["id"]: dict(self.task, acceptance=[{"cmd": ""}])}):
            before = copy.deepcopy((events, index))
            with self.subTest(index=index):
                self.assertIsNone(validate_blackboard_hash_chain(events, head))
                for event in events:
                    with self.assertRaises(ValueError):
                        validate_event_task_reference(event, index)
                self.assertEqual((events, index), before)
