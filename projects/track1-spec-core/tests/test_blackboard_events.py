import copy
import unittest

from agentspec_core import (
    validate_blackboard_event,
    validate_blackboard_events,
    validate_prev_hash_link,
)


class BlackboardEventTests(unittest.TestCase):
    def setUp(self):
        self.event = {"ts": "2026-12-16T00:00:00Z", "session": "二级-开发-01",
                      "type": "progress", "task": "T-0001", "msg": "已完成一步",
                      "prev_hash": "prior-digest"}

    def test_valid_event_and_sequence(self):
        self.assertIsNone(validate_blackboard_event(self.event))
        events = [self.event, dict(self.event, ts="2026-12-16T00:00:01+00:00", task=None,
                                   type="note", msg="记录")]
        self.assertIsNone(validate_blackboard_events(events))

    def test_required_fields_and_types(self):
        for field in ("ts", "session", "type", "task", "msg", "prev_hash"):
            event = self.event.copy()
            del event[field]
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    validate_blackboard_event(event)
        for value in (None, [], "", 1, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_blackboard_event(value)

    def test_invalid_values_rejected(self):
        cases = {
            "ts": ("", "2026-12-16T00:00:00", "bad", None, 1),
            "session": ("", "二级-开发-1", "陌生会话", None),
            "type": ("", "unknown", None, 1),
            "task": ("T-001", "X-0001", 1, [], ""),
            "msg": ("", " \t", None, 1, [], {}),
            "prev_hash": ("", None, 1, [], {}),
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        validate_blackboard_event(dict(self.event, **{field: value}))

    def test_all_contract_event_types_and_null_task(self):
        for event_type in ("register", "claim", "progress", "test", "review", "done",
                           "blocked", "handoff", "note"):
            with self.subTest(event_type=event_type):
                validate_blackboard_event(dict(self.event, type=event_type, task=None))

    def test_container_event_types_raise_validation_error(self):
        for event_type in ([], {}, ["progress"], {"type": "progress"}):
            for validator in (validate_blackboard_event, validate_blackboard_events):
                with self.subTest(event_type=event_type, validator=validator.__name__):
                    event = dict(self.event, type=event_type)
                    argument = [event] if validator is validate_blackboard_events else event
                    before = copy.deepcopy(argument)
                    with self.assertRaisesRegex(ValueError, "type"):
                        validator(argument)
                    self.assertEqual(argument, before)

    def test_timestamps_must_be_monotonic(self):
        events = [self.event, dict(self.event, ts="2026-12-15T23:59:59Z")]
        with self.assertRaises(ValueError):
            validate_blackboard_events(events)
        validate_blackboard_events([self.event, dict(self.event, ts=self.event["ts"])])

    def test_input_not_mutated(self):
        events = [self.event]
        before = copy.deepcopy(events)
        validate_blackboard_events(events)
        self.assertEqual(events, before)

    def test_prev_hash_must_link_to_supplied_previous_digest(self):
        self.assertIsNone(validate_prev_hash_link(self.event, "prior-digest"))
        for event, previous in ((self.event, "other-digest"),
                                ({}, "digest"), (dict(self.event, prev_hash=""), ""),
                                (self.event, None), (None, "digest")):
            with self.subTest(event=event, previous=previous):
                with self.assertRaises(ValueError):
                    validate_prev_hash_link(event, previous)
