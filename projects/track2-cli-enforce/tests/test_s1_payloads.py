import json
import unittest

import agentspec


class FrozenPayloadTests(unittest.TestCase):
    def validate(self, kind, payload):
        event = {"ts": "2026-12-20T00:00:00Z", "session": "主会话", "task": None,
                 "type": kind, "msg": json.dumps(payload),
                 "prev_hash": agentspec.GENESIS_HASH}
        event["hash"] = agentspec.blackboard_event_hash(event)
        agentspec.validate_blackboard_chain([event], event["hash"], agentspec.BUILTIN_DOMAINS)

    def test_error_note_accepts_frozen_fields_and_enum_codes(self):
        for code in ("auth", "rate_limit", "gateway", "quota"):
            with self.subTest(code=code):
                self.validate("note", {"kind": "error", "code": code,
                                       "message": "服务暂不可用", "retryable": False})

    def test_error_note_rejects_invalid_fields(self):
        valid = {"kind": "error", "code": "gateway", "message": "故障", "retryable": True}
        invalid = [dict(valid, code="request failed at gateway"), dict(valid, code=1),
                   dict(valid, message=""), dict(valid, message=1),
                   dict(valid, retryable=1), dict(valid, retryable="true"),
                   {key: value for key, value in valid.items() if key != "retryable"}]
        for payload in invalid:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.validate("note", payload)

    def test_test_event_accepts_integer_exit_code(self):
        for code in (0, 1, -1):
            self.validate("test", {"cmd": "python3 -m unittest", "exit_code": code})

    def test_test_event_rejects_missing_or_noninteger_exit_code(self):
        for payload in ({}, {"exit": 0}, {"exit_code": True}, {"exit_code": "0"},
                        {"exit_code": 0.0}, "OK"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.validate("test", payload)
