from copy import deepcopy
import hashlib
import json
import unittest

from agentspec import (BLACKBOARD_TYPES, BUILTIN_DOMAINS, GENESIS_HASH,
                       blackboard_event_hash, validate_blackboard_chain)


class BlackboardChainTests(unittest.TestCase):
    def event(self, previous=GENESIS_HASH, **changes):
        event = {"ts": "2026-12-16T10:00:00Z", "session": "主会话", "type": "trigger",
                 "task": None, "msg": "自动触发", "prev_hash": previous}
        event.update(changes)
        # Independent implementation of the frozen canonical encoding.
        event["hash"] = hashlib.sha256(json.dumps(
            {k: v for k, v in event.items() if k != "hash"}, ensure_ascii=False,
            separators=(",", ":"), sort_keys=True).encode("utf-8")).hexdigest()
        return event

    def check(self, events, head):
        before = deepcopy(events)
        self.assertIsNone(validate_blackboard_chain(events, head, set(BUILTIN_DOMAINS)))
        self.assertEqual(events, before)

    def test_empty_and_all_event_types_canonical_unicode_and_key_order(self):
        self.check([], GENESIS_HASH)
        events, head = [], GENESIS_HASH
        for kind in BLACKBOARD_TYPES:
            message = json.dumps({"exit_code": 0}) if kind == "test" else "自动触发"
            event = self.event(head, type=kind, task="G-0001", msg=message)
            self.assertEqual(blackboard_event_hash(dict(reversed(list(event.items())))), event["hash"])
            events.append(event)
            head = event["hash"]
        self.check(events, head)

    def test_timezone_order_compares_instants_and_allows_equal_time(self):
        first = self.event(ts="2026-12-16T12:00:00+02:00")
        second = self.event(first["hash"], ts="2026-12-16T10:00:00Z", task="T-0001")
        third = self.event(second["hash"], ts="2026-12-16T09:30:00-01:00")
        self.check([first, second, third], third["hash"])
        earlier = self.event(first["hash"], ts="2026-12-16T10:30:00+01:00")
        with self.assertRaisesRegex(ValueError, "time"):
            validate_blackboard_chain([first, earlier], earlier["hash"], set(BUILTIN_DOMAINS))

    def test_tampering_reordering_truncation_and_wrong_head_rejected_without_mutation(self):
        first = self.event()
        second = self.event(first["hash"], type="deliver")
        modified = {**first, "msg": "改写"}
        cases = (([modified, second], second["hash"]), ([second, first], first["hash"]),
                 ([first], second["hash"]), ([first, second], GENESIS_HASH),
                 ([self.event(previous="a" * 64)], "a" * 64))
        for events, head in cases:
            with self.subTest(events=events):
                before = deepcopy(events)
                with self.assertRaises(ValueError):
                    validate_blackboard_chain(events, head, set(BUILTIN_DOMAINS))
                self.assertEqual(events, before)

    def test_invalid_event_fields_and_types_rejected_even_with_recomputed_hash(self):
        cases = {"session": ("bad", "一级-未知", None), "type": ("unknown", [], None),
                 "task": ("../escape", "T-１２３４", False), "msg": (None, {}, 1),
                 "ts": (None, "2026-12-16", "2025-02-29T10:00:00Z",
                        "2026-12-16T10:00:00", "2026-12-16T24:00:00Z")}
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    event = self.event(**{field: value})
                    with self.assertRaises(ValueError):
                        validate_blackboard_chain([event], event["hash"], set(BUILTIN_DOMAINS))
        for event in (None, {}, {**self.event(), "extra": True}):
            with self.assertRaises(ValueError):
                validate_blackboard_chain([event], GENESIS_HASH, set(BUILTIN_DOMAINS))

    def test_invalid_chain_container_and_head_rejected(self):
        for events, head in ((None, GENESIS_HASH), ({}, GENESIS_HASH), ([], None),
                             ([], "A" * 64), ([], "0" * 63), ([], GENESIS_HASH + "\n")):
            with self.subTest(events=events, head=head), self.assertRaises(ValueError):
                validate_blackboard_chain(events, head, set(BUILTIN_DOMAINS))
