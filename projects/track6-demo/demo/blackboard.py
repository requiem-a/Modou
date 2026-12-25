"""Canonical hash chaining for demo blackboard records."""
import hashlib
import json
import re
from datetime import datetime

GENESIS = "0" * 64
EVENT_TYPES = {"register", "claim", "progress", "test", "review",
               "done", "blocked", "handoff", "note", "trigger",
               "assess", "decision", "deliver", "followup"}
SESSION = re.compile(r"^(主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2})$")
TASK = re.compile(r"^(T|G)-\d{4}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def validate_events(events):
    if not isinstance(events, (list, tuple)):
        return False
    previous = None
    for event in events:
        if not isinstance(event, dict) or not {"ts", "session", "type", "task", "msg"} <= event.keys():
            return False
        if not isinstance(event["ts"], str) or not isinstance(event["msg"], str):
            return False
        if (not isinstance(event["type"], str) or event["type"] not in EVENT_TYPES
                or not isinstance(event["session"], str)
                or not SESSION.fullmatch(event["session"])):
            return False
        if event["task"] is not None and (not isinstance(event["task"], str) or not TASK.fullmatch(event["task"])):
            return False
        try:
            timestamp = datetime.fromisoformat(event["ts"].replace("Z", "+00:00"))
        except (TypeError, ValueError, OverflowError):
            return False
        if timestamp.tzinfo is None or (previous is not None and timestamp < previous):
            return False
        previous = timestamp
    return True


def chain_events(events):
    if not isinstance(events, (list, tuple)):
        return None
    chained = []
    previous = GENESIS
    for event in events:
        if not isinstance(event, dict):
            return None
        try:
            record = {key: value for key, value in event.items()
                      if key not in {"hash", "prev_hash"}}
            record["prev_hash"] = previous
            canonical = json.dumps(record, sort_keys=True, separators=(",", ":"),
                                   ensure_ascii=False)
            record["hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        except (TypeError, ValueError, UnicodeEncodeError, OverflowError):
            return None
        chained.append(record)
        previous = record["hash"]
    return chained


def verify_chain(records):
    if not validate_events(records):
        return False
    previous = GENESIS
    for record in records:
        if (not isinstance(record.get("prev_hash"), str)
                or not HEX64.fullmatch(record["prev_hash"])
                or record["prev_hash"] != previous
                or not isinstance(record.get("hash"), str)
                or not HEX64.fullmatch(record["hash"])):
            return False
        try:
            body = {key: value for key, value in record.items() if key != "hash"}
            canonical = json.dumps(body, sort_keys=True, separators=(",", ":"),
                                   ensure_ascii=False)
            digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        except (TypeError, ValueError, UnicodeEncodeError):
            return False
        if record["hash"] != digest:
            return False
        previous = digest
    return True
