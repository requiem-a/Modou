import copy
from decimal import Context, Inexact, Overflow, localcontext
import hashlib
import json
import math
import unittest
from unittest.mock import patch

from agentspec_core import (
    BLACKBOARD_GENESIS_HASH,
    canonical_blackboard_event_hash,
    validate_blackboard_event,
    validate_blackboard_events,
    validate_blackboard_hash_chain,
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
                           "blocked", "handoff", "note", "trigger", "assess",
                           "decision", "deliver", "followup"):
            with self.subTest(event_type=event_type):
                validate_blackboard_event(dict(self.event, type=event_type, task=None))

    def test_automation_event_sequence_does_not_mutate_inputs(self):
        events = [dict(self.event, type=kind, task=task)
                  for kind, task in (("trigger", None), ("assess", None),
                                     ("decision", None), ("deliver", "T-0001"),
                                     ("followup", "T-0001"))]
        before = copy.deepcopy(events)
        self.assertIsNone(validate_blackboard_events(events))
        self.assertEqual(events, before)

    def test_automation_event_types_require_exact_spelling(self):
        for kind in ("trigger", "assess", "decision", "deliver", "followup"):
            for invalid in (kind.upper(), " " + kind, kind + " "):
                event = dict(self.event, type=invalid)
                for validator, value in ((validate_blackboard_event, event),
                                         (validate_blackboard_events, [event])):
                    with self.subTest(kind=invalid, validator=validator.__name__):
                        with self.assertRaisesRegex(ValueError, "type"):
                            validator(value)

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

    def test_sequence_and_hash_chain_compare_instants_across_timezones(self):
        cases = (
            # 不同日期和时区表示同一时刻，允许相等。
            ("2026-12-16T00:00:00Z", "2026-12-15T19:00:00-05:00", True),
            ("2026-12-16T01:00:00+01:00", "2026-12-16T00:00:00Z", True),
            # 本地钟表时间倒退，但实际时刻前进，仍合法。
            ("2026-12-16T01:00:00+02:00", "2026-12-16T00:00:00Z", True),
            # 本地钟表时间前进，但实际时刻倒退，必须拒绝。
            ("2026-12-16T00:00:00Z", "2026-12-16T01:00:00+02:00", False),
            ("2026-12-16T00:00:00.000001Z", "2026-12-16T01:00:00+01:00", False),
            ("2026-12-16T00:00:00Z", "2026-12-15T19:00:00.000001-05:00", True),
        )
        for first_time, second_time, allowed in cases:
            first = dict(self.event, ts=first_time, prev_hash=BLACKBOARD_GENESIS_HASH)
            first["hash"] = canonical_blackboard_event_hash(first)
            second = dict(self.event, ts=second_time, prev_hash=first["hash"])
            second["hash"] = canonical_blackboard_event_hash(second)
            events = [first, second]
            before = copy.deepcopy(events)
            for validator in (validate_blackboard_events, validate_blackboard_hash_chain):
                with self.subTest(first=first_time, second=second_time,
                                  validator=validator.__name__):
                    if allowed:
                        self.assertIsNone(validator(events))
                    else:
                        with self.assertRaisesRegex(ValueError, "单调不减"):
                            validator(events)
                    self.assertEqual(events, before)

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

    def test_canonical_hash_uses_s1_json_and_ignores_only_hash(self):
        event = dict(self.event, note="路径/已确认", hash="untrusted")
        payload = {key: value for key, value in event.items() if key != "hash"}
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode("utf-8")
        expected = hashlib.sha256(encoded).hexdigest()
        self.assertEqual(canonical_blackboard_event_hash(event), expected)
        self.assertEqual(canonical_blackboard_event_hash(dict(event, hash="changed")), expected)
        self.assertNotEqual(canonical_blackboard_event_hash(event),
                            canonical_blackboard_event_hash(dict(event, note="改动")))

    def test_canonical_hash_rejects_non_json_values_without_mutation(self):
        for event in (None, dict(self.event, extra=set())):
            before = copy.deepcopy(event)
            with self.subTest(event=event):
                with self.assertRaises(ValueError):
                    canonical_blackboard_event_hash(event)
                self.assertEqual(event, before)

    def test_nested_json_hash_and_chain_leave_inputs_unchanged(self):
        nested = {"entries": [{"value": ["叶", 1, None]}]}
        event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH, extra=nested)
        before = copy.deepcopy(event)
        head = canonical_blackboard_event_hash(event)
        self.assertIsNone(validate_blackboard_hash_chain([event], head))
        self.assertEqual(event, before)

    def test_utf8_scalar_text_and_surrogate_encoding_boundaries(self):
        event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH,
                     msg="交付完成 \U0001f680", extra={"产物": ["\U00020000"]})
        before = copy.deepcopy(event)
        head = canonical_blackboard_event_hash(event)
        self.assertIsNone(validate_blackboard_hash_chain([event], head))
        self.assertEqual(event, before)
        # JSON 解码可留下孤立代理码点；UTF-8 摘要编码必须拒绝而非替换。
        for surrogate in ("\ud800", "\udfff"):
            for location in ("msg", "nested-key", "nested-value"):
                bad = copy.deepcopy(event)
                if location == "msg":
                    bad["msg"] = surrogate
                elif location == "nested-key":
                    bad["extra"] = {surrogate: "artifact"}
                else:
                    bad["extra"] = {"artifact": [surrogate]}
                original = copy.deepcopy(bad)
                for validator, argument in ((canonical_blackboard_event_hash, bad),
                                            (validate_blackboard_hash_chain, [bad])):
                    with self.subTest(codepoint=ord(surrogate), location=location,
                                      validator=validator.__name__):
                        with self.assertRaisesRegex(ValueError, "canonical JSON"):
                            validator(argument)
                        self.assertEqual(bad, original)

    def test_shared_json_objects_are_allowed_but_cycles_are_rejected(self):
        shared = {"artifact": ["已验证"]}
        event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH,
                     extra=[shared, shared])
        before = copy.deepcopy(event)
        head = canonical_blackboard_event_hash(event)
        self.assertIsNone(validate_blackboard_hash_chain([event], head))
        self.assertEqual(event, before)
        self.assertIs(event["extra"][0], shared)
        self.assertIs(event["extra"][1], shared)
        circular_list = []
        circular_list.append(circular_list)
        circular_dict = {}
        circular_dict["self"] = circular_dict
        for extra in (circular_list, circular_dict):
            bad = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH, extra=extra)
            keys_before = tuple(bad)
            for validator, argument in ((canonical_blackboard_event_hash, bad),
                                        (validate_blackboard_hash_chain, [bad])):
                with self.subTest(kind=type(extra).__name__, validator=validator.__name__):
                    with self.assertRaisesRegex(ValueError, "canonical JSON"):
                        validator(argument)
                    self.assertEqual(tuple(bad), keys_before)
                    self.assertIs(bad["extra"], extra)
                    self.assertEqual(len(extra), 1)
                    self.assertIs(extra[0] if isinstance(extra, list) else extra["self"], extra)

    def test_finite_numbers_hash_but_nonfinite_numbers_fail_at_both_entries(self):
        for number in (0.0, -0.0, 1.5, 1e308, float("nan"), float("inf"), -float("inf")):
            for nested in (False, True):
                extra = {"values": [number]} if nested else number
                event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH, extra=extra)
                keys_before = tuple(event)
                with self.subTest(number=number, nested=nested):
                    if math.isfinite(number):
                        head = canonical_blackboard_event_hash(event)
                        self.assertIsNone(validate_blackboard_hash_chain([event], head))
                    else:
                        for validator, value in ((canonical_blackboard_event_hash, event),
                                                 (validate_blackboard_hash_chain, [event])):
                            with self.assertRaisesRegex(ValueError, "canonical JSON"):
                                validator(value)
                    # NaN 不等于自身，逐项检查保留对象及结构避免错误的相等断言。
                    self.assertEqual(tuple(event), keys_before)
                    self.assertIs(event["extra"], extra)
                    if nested:
                        self.assertEqual(list(extra), ["values"])
                        self.assertEqual(len(extra["values"]), 1)
                        self.assertIs(extra["values"][0], number)
                    self.assertEqual(event["prev_hash"], BLACKBOARD_GENESIS_HASH)

    def test_canonical_key_order_and_nested_hash_integrity(self):
        event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH,
                     extra={"z": [{"hash": "artifact-digest", "a": 1}], "a": "来源"})
        reordered = dict(reversed(list(event.items())))
        reordered["extra"] = {"a": "来源", "z": [{"a": 1, "hash": "artifact-digest"}]}
        before = copy.deepcopy((event, reordered))
        head = canonical_blackboard_event_hash(event)
        self.assertEqual(canonical_blackboard_event_hash(reordered), head)
        self.assertIsNone(validate_blackboard_hash_chain([reordered], head))
        # 仅事件自身的 hash 被排除，嵌套产物摘要仍须受链头保护。
        for action in ("change", "remove"):
            changed = copy.deepcopy(event)
            if action == "change":
                changed["extra"]["z"][0]["hash"] = "replacement"
            else:
                del changed["extra"]["z"][0]["hash"]
            with self.subTest(action=action):
                self.assertNotEqual(canonical_blackboard_event_hash(changed), head)
                with self.assertRaisesRegex(ValueError, "head"):
                    validate_blackboard_hash_chain([changed], head)
        self.assertEqual((event, reordered), before)

    def test_encoder_recursion_error_is_normalized_at_both_entries(self):
        event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH)
        before = copy.deepcopy(event)
        # 编码器的嵌套上限随 Python 实现变化，固定模拟其异常以验证公共错误契约。
        for validator, argument in ((canonical_blackboard_event_hash, event),
                                    (validate_blackboard_hash_chain, [event])):
            with self.subTest(validator=validator.__name__):
                with patch("agentspec_core.json.dumps", side_effect=RecursionError("depth")):
                    with self.assertRaisesRegex(ValueError, "canonical JSON"):
                        validator(argument)
                self.assertEqual(event, before)

    def test_hash_chain_genesis_and_head(self):
        first = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH)
        second = dict(first, ts="2026-12-16T00:00:01Z", type="done",
                      prev_hash=canonical_blackboard_event_hash(first), task=None)
        head = canonical_blackboard_event_hash(second)
        self.assertIsNone(validate_blackboard_hash_chain([first, second], head))
        for bad in ([dict(first, prev_hash="wrong")],
                    [dict(first, hash="f" * 64)],
                    [first, dict(second, prev_hash="wrong")]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_blackboard_hash_chain(bad)
        with self.assertRaises(ValueError):
            validate_blackboard_hash_chain([first], "a" * 64)

    def test_empty_chain_head_and_digest_format_boundaries(self):
        self.assertIsNone(validate_blackboard_hash_chain([]))
        self.assertIsNone(validate_blackboard_hash_chain([], BLACKBOARD_GENESIS_HASH))
        for head in ("1" * 64, "", "f" * 63, "F" * 64, 0, [], {}):
            with self.subTest(head=head):
                with self.assertRaises(ValueError):
                    validate_blackboard_hash_chain([], head)

    def test_append_requires_head_to_advance_without_rewriting_prefix(self):
        events = []
        head = BLACKBOARD_GENESIS_HASH
        self.assertIsNone(validate_blackboard_hash_chain(events, head))
        for kind in ("trigger", "deliver", "followup"):
            prefix = copy.deepcopy(events)
            old_head = head
            event = dict(self.event, type=kind, prev_hash=old_head)
            head = canonical_blackboard_event_hash(event)
            event["hash"] = head
            events.append(event)
            before = copy.deepcopy(events)
            with self.subTest(kind=kind):
                # 模拟事件已追加但持久化 head 仍落后，校验不得自动修补。
                with self.assertRaisesRegex(ValueError, "head"):
                    validate_blackboard_hash_chain(events, old_head)
                self.assertIsNone(validate_blackboard_hash_chain(events, head))
                self.assertEqual(events, before)
                self.assertEqual(events[:-1], prefix)

    def test_correct_digests_cannot_bypass_event_schema(self):
        first = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH)
        first["hash"] = canonical_blackboard_event_hash(first)
        valid = dict(self.event, type="deliver", prev_hash=first["hash"])
        variants = [valid]
        for field, value in (("session", "三级-开发-01"), ("type", "unknown"),
                             ("task", "T-001"), ("ts", "2026-12-16T00:00:00"),
                             ("msg", " ")):
            variants.append(dict(valid, **{field: value}))
        missing = dict(valid)
        del missing["task"]
        variants.append(missing)
        for index, event in enumerate(variants):
            # 直接编码构造正确的链摘要，避免生成器先校验 schema 掩盖此边界。
            encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=False).encode("utf-8")
            event["hash"] = hashlib.sha256(encoded).hexdigest()
            events = [first, event]
            before = copy.deepcopy(events)
            with self.subTest(variant=index):
                if index == 0:
                    self.assertIsNone(validate_blackboard_hash_chain(events, event["hash"]))
                else:
                    with self.assertRaises(ValueError):
                        validate_blackboard_hash_chain(events, event["hash"])
                self.assertEqual(events, before)

    def test_hash_chain_stored_hash_and_inputs_unchanged(self):
        event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH)
        head = canonical_blackboard_event_hash(event)
        events = [dict(event, hash=head)]
        before = copy.deepcopy(events)
        self.assertIsNone(validate_blackboard_hash_chain(events, head))
        with self.assertRaises(ValueError):
            validate_blackboard_hash_chain(events, "a" * 64)
        self.assertEqual(events, before)
        for digest in (None, [], {}, "", head.upper(), head + "0"):
            bad = [dict(event, hash=digest)]
            before = copy.deepcopy(bad)
            with self.subTest(digest=digest):
                with self.assertRaises(ValueError):
                    validate_blackboard_hash_chain(bad)
                self.assertEqual(bad, before)

    def test_trusted_head_rejects_deletion_and_equal_time_reordering(self):
        events = []
        previous = BLACKBOARD_GENESIS_HASH
        for kind in ("trigger", "deliver", "followup"):
            event = dict(self.event, type=kind, prev_hash=previous)
            event["hash"] = canonical_blackboard_event_hash(event)
            previous = event["hash"]
            events.append(event)
        self.assertIsNone(validate_blackboard_hash_chain(events, previous))
        # 同时间戳无法由时间单调性识别乱序；链接和可信 head 必须兜底。
        variants = [events[:index] + events[index + 1:] for index in range(len(events))]
        variants += [[], [events[1], events[0], events[2]],
                     [events[0], events[2], events[1]]]
        for index, variant in enumerate(variants):
            with self.subTest(variant=index):
                before = copy.deepcopy(variant)
                with self.assertRaises(ValueError):
                    validate_blackboard_hash_chain(variant, previous)
                self.assertEqual(variant, before)

    def test_trusted_head_rejects_recomputed_modified_history(self):
        first = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH)
        first["hash"] = canonical_blackboard_event_hash(first)
        last = dict(first, type="followup", prev_hash=first["hash"])
        last["hash"] = canonical_blackboard_event_hash(last)
        trusted_head = last["hash"]
        self.assertIsNone(validate_blackboard_hash_chain([first, last], trusted_head))
        changed = dict(first, msg="修改历史后重算全部摘要")
        changed["hash"] = canonical_blackboard_event_hash(changed)
        rewritten_last = dict(last, prev_hash=changed["hash"])
        rewritten_last["hash"] = canonical_blackboard_event_hash(rewritten_last)
        rewritten = [changed, rewritten_last]
        before = copy.deepcopy(rewritten)
        # 重算后的链在内部自洽，但不能通过原来独立保存的可信 head。
        self.assertIsNone(validate_blackboard_hash_chain(rewritten))
        with self.assertRaisesRegex(ValueError, "head"):
            validate_blackboard_hash_chain(rewritten, trusted_head)
        self.assertEqual(rewritten, before)

    def test_canonical_hash_rejects_non_string_nested_object_keys(self):
        for key in (1, -2, 0.5, True, None):
            for shape in ("object", "list", "tuple"):
                extra = {key: "已交付"}
                if shape != "object":
                    extra = [extra] if shape == "list" else (extra,)
                event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH, extra=extra)
                before = copy.deepcopy(event)
                with self.subTest(key=repr(key), shape=shape):
                    with self.assertRaisesRegex(ValueError, "canonical JSON"):
                        canonical_blackboard_event_hash(event)
                    self.assertEqual(event, before)

    def test_saved_head_cannot_authenticate_coerced_nested_object_keys(self):
        for key, label in ((1, "1"), (-2, "-2"), (0.5, "0.5"),
                           (True, "true"), (None, "null")):
            for shape in ("object", "list", "tuple"):
                valid_extra, invalid_extra = {label: "已交付"}, {key: "已交付"}
                if shape != "object":
                    valid_extra = [valid_extra] if shape == "list" else (valid_extra,)
                    invalid_extra = [invalid_extra] if shape == "list" else (invalid_extra,)
                event = dict(self.event, prev_hash=BLACKBOARD_GENESIS_HASH, extra=valid_extra)
                altered = dict(event, extra=invalid_extra)
                before = copy.deepcopy(altered)
                with self.subTest(key=repr(key), shape=shape):
                    encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False).encode("utf-8")
                    head = hashlib.sha256(encoded).hexdigest()
                    self.assertEqual(canonical_blackboard_event_hash(event), head)
                    self.assertIsNone(validate_blackboard_hash_chain([event], head))
                    with self.assertRaisesRegex(ValueError, "canonical JSON"):
                        validate_blackboard_hash_chain([altered], head)
                    self.assertEqual(altered, before)

    def test_iso_datetime_separator_is_not_arbitrary_unicode(self):
        for separator in ("T", " "):
            with self.subTest(separator=repr(separator)):
                self.assertIsNone(validate_blackboard_event(dict(
                    self.event, ts=f"2026-12-16{separator}00:00:00Z")))
        for separator in ("X", "_", "\t", "\n", "🐍", "\u2028"):
            with self.subTest(separator=repr(separator)):
                with self.assertRaisesRegex(ValueError, "ISO 时间"):
                    validate_blackboard_event(dict(
                        self.event, ts=f"2026-12-16{separator}00:00:00Z"))

    def test_basic_iso_datetime_separator_is_not_arbitrary_unicode(self):
        for separator in ("T", " "):
            with self.subTest(separator=repr(separator)):
                self.assertIsNone(validate_blackboard_event(dict(
                    self.event, ts=f"20261216{separator}000000Z")))
        for separator in ("X", "_", "🐍", "١", "²", "３"):
            with self.subTest(separator=repr(separator)):
                with self.assertRaisesRegex(ValueError, "ISO 时间"):
                    validate_blackboard_event(dict(
                        self.event, ts=f"20261216{separator}000000Z"))

    def test_basic_iso_ascii_digit_separator_rejected_at_all_event_entries(self):
        for separator in "T 0123456789":
            for time in ("000000Z", "00:00:00+00:00"):
                event = dict(self.event, ts=f"20261216{separator}{time}",
                             prev_hash=BLACKBOARD_GENESIS_HASH)
                # 直接计算摘要，保证链入口不能用正确摘要绕过时间格式校验。
                encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")
                event["hash"] = hashlib.sha256(encoded).hexdigest()
                before = copy.deepcopy(event)
                for validator, value in ((validate_blackboard_event, event),
                                         (validate_blackboard_events, [event]),
                                         (validate_blackboard_hash_chain, [event])):
                    with self.subTest(separator=separator, time=time,
                                      validator=validator.__name__):
                        if separator in ("T", " "):
                            self.assertIsNone(validator(value))
                        else:
                            with self.assertRaisesRegex(ValueError, "ISO 时间"):
                                validator(value)
                        self.assertEqual(event, before)

    def test_iso_week_datetime_rejects_nonstandard_separator_at_all_entries(self):
        for date in ("2026-W51-3", "2026W513"):
            for separator in ("T", " ", "X", "0", "🐍"):
                event = dict(self.event, ts=f"{date}{separator}00:00:00Z",
                             prev_hash=BLACKBOARD_GENESIS_HASH)
                encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")
                event["hash"] = hashlib.sha256(encoded).hexdigest()
                before = copy.deepcopy(event)
                for validator, value in ((validate_blackboard_event, event),
                                         (validate_blackboard_events, [event]),
                                         (validate_blackboard_hash_chain, [event])):
                    with self.subTest(date=date, separator=separator,
                                      validator=validator.__name__):
                        if separator in ("T", " "):
                            self.assertIsNone(validator(value))
                        else:
                            with self.assertRaisesRegex(ValueError, "ISO 时间"):
                                validator(value)
                        self.assertEqual(event, before)

    def test_iso_week_datetime_without_day_rejects_nonstandard_separator(self):
        for date in ("2026-W51", "2026W51"):
            for time in ("00:00:00Z", "000000+00:00"):
                for separator in ("T", " ", "X", "0", "🐍"):
                    event = dict(self.event, ts=f"{date}{separator}{time}",
                                 prev_hash=BLACKBOARD_GENESIS_HASH)
                    encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False).encode("utf-8")
                    event["hash"] = hashlib.sha256(encoded).hexdigest()
                    before = copy.deepcopy(event)
                    for validator, value in ((validate_blackboard_event, event),
                                             (validate_blackboard_events, [event]),
                                             (validate_blackboard_hash_chain, [event])):
                        with self.subTest(date=date, time=time, separator=separator,
                                          validator=validator.__name__):
                            if separator in ("T", " "):
                                self.assertIsNone(validator(value))
                            else:
                                with self.assertRaisesRegex(ValueError, "ISO 时间"):
                                    validator(value)
                            self.assertEqual(event, before)

    def test_timestamp_outer_whitespace_is_rejected_at_all_entries(self):
        for ts in ("2026-12-16T00:00:00Z", " 2026-12-16T00:00:00Z",
                   "2026-12-16T00:00:00Z ", "\t2026-12-16T00:00:00Z\n"):
            event = dict(self.event, ts=ts, prev_hash=BLACKBOARD_GENESIS_HASH)
            encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=False).encode("utf-8")
            event["hash"] = hashlib.sha256(encoded).hexdigest()
            before = copy.deepcopy(event)
            for validator, value in ((validate_blackboard_event, event),
                                     (validate_blackboard_events, [event]),
                                     (validate_blackboard_hash_chain, [event])):
                with self.subTest(ts=repr(ts), validator=validator.__name__):
                    if ts == "2026-12-16T00:00:00Z":
                        self.assertIsNone(validator(value))
                    else:
                        with self.assertRaisesRegex(ValueError, "ISO 时间"):
                            validator(value)
                    self.assertEqual(event, before)

    def test_timestamp_nul_is_rejected_at_all_entries(self):
        for offset in ("Z", "+00:00", "+05:30", "-05:30"):
            for tail in ("", "\x00", "\x00junk", "\x00+01:00"):
                event = dict(self.event, ts=f"2026-12-16T00:00:00{offset}{tail}",
                             prev_hash=BLACKBOARD_GENESIS_HASH)
                encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")
                event["hash"] = hashlib.sha256(encoded).hexdigest()
                before = copy.deepcopy(event)
                for validator, value in ((validate_blackboard_event, event),
                                         (validate_blackboard_events, [event]),
                                         (validate_blackboard_hash_chain, [event])):
                    with self.subTest(offset=offset, tail=repr(tail),
                                      validator=validator.__name__):
                        if tail:
                            with self.assertRaisesRegex(ValueError, "ISO 时间"):
                                validator(value)
                        else:
                            self.assertIsNone(validator(value))
                        self.assertEqual(event, before)

    def test_timezone_offset_minute_and_second_ranges_are_checked_at_all_entries(self):
        valid = ("+00:00", "-05:30", "+0530", "+05:30:59", "+053059")
        invalid = ("+00:60", "-00:60", "+00:00:60", "+0060", "-000060",
                   "+00:61", "+00:00:61")
        for offset in valid + invalid:
            event = dict(self.event, ts="2026-12-16T00:00:00" + offset,
                         prev_hash=BLACKBOARD_GENESIS_HASH)
            encoded = json.dumps(event, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=False).encode("utf-8")
            event["hash"] = hashlib.sha256(encoded).hexdigest()
            before = copy.deepcopy(event)
            for validator, argument in ((validate_blackboard_event, event),
                                        (validate_blackboard_events, [event]),
                                        (validate_blackboard_hash_chain, [event])):
                with self.subTest(offset=offset, validator=validator.__name__):
                    if offset in valid:
                        self.assertIsNone(validator(argument))
                    else:
                        with self.assertRaisesRegex(ValueError, "时区偏移"):
                            validator(argument)
                    self.assertEqual(event, before)

    def test_fractional_timezone_seconds_obey_the_same_range(self):
        valid = ("+00:00:00.5", "+00:00:59.9999999", "+000059,5")
        invalid = ("+00:00:60.1", "+000060,1")
        for offset in valid + invalid:
            event = dict(self.event, ts="2026-12-16T00:00:00" + offset,
                         prev_hash=BLACKBOARD_GENESIS_HASH)
            event["hash"] = hashlib.sha256(json.dumps(
                event, sort_keys=True, separators=(",", ":"),
                ensure_ascii=False).encode("utf-8")).hexdigest()
            before = copy.deepcopy(event)
            for validator, argument in ((validate_blackboard_event, event),
                                        (validate_blackboard_events, [event]),
                                        (validate_blackboard_hash_chain, [event])):
                with self.subTest(offset=offset, validator=validator.__name__):
                    if offset in valid:
                        self.assertIsNone(validator(argument))
                    else:
                        with self.assertRaises(ValueError):
                            validator(argument)
                    self.assertEqual(event, before)

    def test_fractional_offset_requires_seconds_component(self):
        for offset in ("+00:59.0000009", "+0059,0000009", "-0530.5",
                       "+05.5", "-05,0000009", "+00.0000009"):
            event = dict(self.event, ts="2026-12-16T00:00:00" + offset,
                         prev_hash=BLACKBOARD_GENESIS_HASH)
            event["hash"] = hashlib.sha256(json.dumps(
                event, sort_keys=True, separators=(",", ":"),
                ensure_ascii=False).encode("utf-8")).hexdigest()
            before = copy.deepcopy(event)
            for validator, argument in ((validate_blackboard_event, event),
                                        (validate_blackboard_events, [event]),
                                        (validate_blackboard_hash_chain, [event])):
                with self.subTest(offset=offset, validator=validator.__name__):
                    with self.assertRaisesRegex(ValueError, "时区偏移小数" ):
                        validator(argument)
                    self.assertEqual(event, before)

    def test_event_order_preserves_submicrosecond_timestamp_precision(self):
        cases = (
            ("2026-12-16T00:00:00.0000001Z", "2026-12-16T00:00:00.0000009Z", True),
            ("2026-12-16T00:00:00.0000009Z", "2026-12-16T00:00:00.0000001Z", False),
            ("2026-12-16T00:00:00.0000009Z", "2026-12-16T01:00:00.0000009+01:00", True),
            ("2026-12-16T00:00:00.0000009Z",
             "2026-12-16T00:00:00.0000001-00:00:00.0000009", True),
            ("2026-12-16T00:00:00.0000009Z",
             "2026-12-16T00:00:00.0000001+00:00:00.0000009", False),
            # 本地年份合法；UTC 越出 datetime 年界时仍须保留精度和等时语义。
            ("0001-01-01T00:00:00.0000001+01:00",
             "0001-01-01T00:00:00.0000009+01:00", True),
            ("0001-01-01T00:00:00.0000009+01:00",
             "0001-01-01T00:00:00.0000001+01:00", False),
            ("0001-01-01T00:00:00.0000009+01:00",
             "0001-01-01T01:00:00.0000009+02:00", True),
            ("9999-12-31T23:59:59.9999991-01:00",
             "9999-12-31T23:59:59.9999999-01:00", True),
            ("9999-12-31T23:59:59.9999999-01:00",
             "9999-12-31T23:59:59.9999991-01:00", False),
            ("9999-12-31T23:59:59.9999999-01:00",
             "9999-12-31T22:59:59.9999999-02:00", True),
        )
        # 既有省略秒路径也须保留完整小数；81 位小数的末位差异不能被舍入。
        cases += tuple(
            (f"2026-12-16T{clock}{mark}{padding}{first}Z",
             f"2026-12-16T{clock}{mark}{padding}{second}Z", allowed)
            for clock in ("12", "1230", "12:30") for mark in (".", ",")
            for padding in ("000000", "1234567890" * 8)
            for first, second, allowed in (("1", "9", True), ("9", "1", False)))
        for first_time, second_time, allowed in cases:
            first = dict(self.event, ts=first_time, prev_hash=BLACKBOARD_GENESIS_HASH)
            first["hash"] = canonical_blackboard_event_hash(first)
            second = dict(self.event, ts=second_time, prev_hash=first["hash"])
            second["hash"] = canonical_blackboard_event_hash(second)
            events = [first, second]
            before = copy.deepcopy(events)
            for validator in (validate_blackboard_events, validate_blackboard_hash_chain):
                with self.subTest(first=first_time, second=second_time,
                                  validator=validator.__name__):
                    if allowed:
                        self.assertIsNone(validator(events))
                    else:
                        with self.assertRaisesRegex(ValueError, "单调不减"):
                            validator(events)
                    self.assertEqual(events, before)

    def test_shortened_long_fraction_order_with_restricted_decimal_context(self):
        padding = "1234567890" * 8
        with localcontext(Context(prec=2, Emax=2, Emin=-2)) as caller:
            caller.traps[Inexact] = True
            caller.traps[Overflow] = True
            for digits, allowed in (("19", True), ("91", False)):
                events = []
                previous = BLACKBOARD_GENESIS_HASH
                for digit in digits:
                    event = dict(self.event, prev_hash=previous,
                                 ts=f"2026-12-16T12:30,{padding}{digit}-00:00:00.0000009")
                    event["hash"] = canonical_blackboard_event_hash(event)
                    previous = event["hash"]
                    events.append(event)
                before = copy.deepcopy(events)
                for validator in (validate_blackboard_events, validate_blackboard_hash_chain):
                    with self.subTest(digits=digits, validator=validator.__name__):
                        if allowed:
                            self.assertIsNone(validator(events))
                        else:
                            with self.assertRaisesRegex(ValueError, "单调不减"):
                                validator(events)
                        self.assertEqual(events, before)

    def test_timestamp_validation_is_independent_of_caller_decimal_context(self):
        timestamps = ("2026-12-16T00:00:00.123456789Z",
                     "2026-12-16T00:00:00.123456790Z")
        events = []
        previous = BLACKBOARD_GENESIS_HASH
        for ts in timestamps:
            event = dict(self.event, ts=ts, prev_hash=previous)
            event["hash"] = canonical_blackboard_event_hash(event)
            previous = event["hash"]
            events.append(event)
        before = copy.deepcopy(events)
        contexts = (Context(prec=2, Emax=2, Emin=-2),
                    Context(prec=6, Emax=6, Emin=-6))
        contexts[0].flags[Inexact] = True
        contexts[1].traps[Inexact] = True
        contexts[1].traps[Overflow] = True

        def snapshot(context):
            settings = ("prec", "rounding", "Emin", "Emax", "capitals", "clamp")
            return (tuple(getattr(context, name) for name in settings),
                    context.flags.copy(), context.traps.copy())

        for context in contexts:
            with self.subTest(prec=context.prec, Emax=context.Emax):
                with localcontext(context) as caller:
                    original = snapshot(caller)
                    for validator, argument in ((validate_blackboard_event, events[0]),
                                                 (validate_blackboard_events, events),
                                                 (validate_blackboard_hash_chain, events)):
                        with self.subTest(validator=validator.__name__):
                            self.assertIsNone(validator(argument))
                            self.assertEqual(snapshot(caller), original)
                    for validator in (validate_blackboard_events, validate_blackboard_hash_chain):
                        with self.subTest(validator=validator.__name__, reversed=True):
                            with self.assertRaisesRegex(ValueError, "单调不减"):
                                validator(events[::-1])
                            self.assertEqual(snapshot(caller), original)
                self.assertEqual(events, before)
