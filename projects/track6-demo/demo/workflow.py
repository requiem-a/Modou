"""Assemble the demo hierarchy after the router authorizes its trigger."""
from datetime import datetime, timezone
import json
import math
import re

from demo.blackboard import chain_events
from demo.delivery import build_report
from demo.followup import route_followup
from demo.router import (assign_subtask, claim_task, complete_task, execute_acceptance,
                         make_ticket, route_trigger, verify_task)


def _require_chain(events):
    chained = chain_events(events)
    if chained is None:
        raise ValueError("blackboard chain failed")
    return chained


def _audit_string(value):
    try:
        rendered = str(value)
    except Exception:
        rendered = f"<unserializable {type(value).__name__}>"
    return str.encode(rendered, "utf-8", "backslashreplace").decode("utf-8")


def _stable_repr(value):
    default_address = r" object at 0x[0-9a-fA-F]+>$"
    if type(value) is tuple:
        parts = [_stable_repr(item) for item in value]
        if len(parts) == 1:
            return f"({parts[0]},)"
        return f"({', '.join(parts)})"
    if type(value) is frozenset:
        if not value:
            return "frozenset()"
        return "frozenset({" + ", ".join(_stable_repr(item) for item in value) + "})"
    rendered = repr(value)
    rendered = str.encode(rendered, "utf-8", "backslashreplace").decode("utf-8")
    if type(value).__repr__ is object.__repr__:
        return re.sub(default_address, " object at <address>>", rendered)
    return rendered


def _audit_stable_string(value):
    if type(value) is tuple:
        try:
            return _stable_repr(value)
        except Exception:
            return "<unserializable tuple>"
    rendered = _audit_string(value)
    default_address = r" object at 0x[0-9a-fA-F]+>$"
    if (type(value).__str__ is object.__str__
            and type(value).__repr__ is object.__repr__):
        return re.sub(default_address, " object at <address>>", rendered)
    return rendered


def _audit_value(value, active=None):
    active = set() if active is None else active
    if isinstance(value, dict):
        marker = id(value)
        if marker in active:
            return "<unserializable CircularReference>"
        active.add(marker)
        try:
            safe_string_keys = [_audit_string(key) for key in value
                                if isinstance(key, str)]
            if (any(not isinstance(key, str) for key in value)
                    or len(set(safe_string_keys)) < len(safe_string_keys)):
                def key_record(key):
                    if isinstance(key, tuple):
                        return {"type": type(key).__name__,
                                "value": _audit_stable_string(key),
                                "items": [key_record(item) for item in key]}
                    if isinstance(key, frozenset):
                        items = [key_record(item) for item in key]
                        items.sort(key=lambda item: (
                            item["type"], item.get("value", ""),
                            tuple(item.get("surrogate_codes", ())),
                            tuple(item.get("surrogate_positions", ())),
                            json.dumps(item, sort_keys=True, separators=(",", ":"),
                                       ensure_ascii=True)))
                        record = {"type": type(key).__name__, "items": items}
                        if type(key) is not frozenset:
                            record["value"] = _audit_stable_string(key)
                        return record
                    key_value = (_audit_value(key)
                                 if isinstance(key, float) and not math.isfinite(key)
                                 else (_audit_string(key) if isinstance(key, str)
                                       else _audit_stable_string(key)))
                    result = {"type": type(key).__name__, "value": key_value}
                    if isinstance(key, str):
                        surrogate_codes = [ord(char) for char in key
                                           if 0xD800 <= ord(char) <= 0xDFFF]
                        if surrogate_codes:
                            result["surrogate_codes"] = surrogate_codes
                            result["surrogate_positions"] = [
                                index for index, char in enumerate(key)
                                if 0xD800 <= ord(char) <= 0xDFFF]
                    return result

                return {"<audit-mapping>": [
                    {"key": key_record(key),
                     "value": _audit_value(item, active)}
                    for key, item in value.items()]
                }
            return {_audit_string(key):
                    _audit_value(item, active) for key, item in value.items()}
        finally:
            active.remove(marker)
    if isinstance(value, (list, tuple)):
        marker = id(value)
        if marker in active:
            return "<unserializable CircularReference>"
        active.add(marker)
        try:
            return [_audit_value(item, active) for item in value]
        finally:
            active.remove(marker)
    if isinstance(value, float) and not math.isfinite(value):
        return f"<nonfinite float {value!r}>"
    if isinstance(value, str):
        return _audit_string(value)
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return _audit_stable_string(value)


def prepare_demo(mode="observe", *, matched=True, explicit=False, approved_by=""):
    """Return pending demo cards; observe/rejected triggers return no cards."""
    tasks = []

    def create_hierarchy(authorization):
        parent = make_ticket({
            "id": "T-0001", "title": "实现示例文本问候功能",
            "level": 1, "domain": "开发", "owner": "一级-开发",
            "parent": "G-0001", "deps": [], "status": "pending",
            "acceptance": [{"cmd": "python3 -m unittest discover -s demo/sample_tests",
                            "expect_exit": 0}],
            "created_at": datetime.now(timezone.utc).isoformat(),
        }, authorization)
        goal = {**parent, "id": "G-0001", "title": "Modou 自举演示",
                "level": 0, "owner": "主会话", "parent": None}
        child = assign_subtask(parent, {
            **parent, "id": "T-0002", "level": 2,
            "owner": "二级-开发-01", "parent": parent["id"],
        }, authorization)
        tasks.extend([goal, parent, child])
        return parent

    result = route_trigger(mode, matched=matched, create_ticket=create_hierarchy,
                           explicit=explicit, rule_id="demo-local-greeting",
                           approved_by=approved_by)
    timestamp = datetime.now(timezone.utc).isoformat()
    events = [
        {"ts": timestamp, "session": "主会话", "type": "trigger",
         "task": None, "msg": "demo-local-greeting"},
        {"ts": timestamp, "session": "主会话", "type": "assess",
         "task": None, "msg": result["event"]["decision"]},
    ]
    events.extend({"ts": timestamp, "session": task["owner"],
                   "type": "progress", "task": task["id"],
                   "msg": "ticket-created"} for task in tasks)
    blackboard = _require_chain(events)
    return {"assessment": result["event"], "tasks": tasks,
            "blackboard": blackboard,
            "blackboard_jsonl": "\n".join(json.dumps(e, ensure_ascii=True)
                                    for e in blackboard)}


def run_demo(mode="observe", *, followup_message=None, **options):
    """Run the authorized demo worker through review and completion gates."""
    result = prepare_demo(mode, **options)
    if not result["tasks"]:
        return result
    tasks = result["tasks"]
    events = [{k: v for k, v in event.items() if k not in {"hash", "prev_hash"}}
              for event in result["blackboard"]]

    def record(task, kind, message):
        events.append({"ts": datetime.now(timezone.utc).isoformat(),
                       "session": task["owner"], "type": kind,
                       "task": task["id"], "msg": message})

    for index in (1, 2):
        tasks[index] = claim_task(tasks[index], tasks)
        tasks[index] = {**tasks[index], "dispatchId": 1}
        record(tasks[index], "claim", json.dumps(
            {"taskId": tasks[index]["id"], "dispatchId": tasks[index]["dispatchId"]}))
        tasks[index] = {**tasks[index], "status": "doing"}
        record(tasks[index], "progress", "doing")
    completion = {"taskId": tasks[2]["id"], "dispatchId": tasks[2]["dispatchId"]}
    evidence = execute_acceptance(tasks[2])
    tasks[2] = {**tasks[2], "evidence": evidence}
    record(tasks[2], "test", json.dumps(_audit_value(evidence),
                                           ensure_ascii=False))
    try:
        tasks[2] = verify_task(tasks[2], evidence)
    except ValueError as error:
        record(tasks[2], "review", f"rejected: {error}")
    else:
        record(tasks[2], "review", "evidence accepted")
        try:
            tasks[2] = complete_task(tasks[2], **completion)
        except ValueError as error:
            record(tasks[2], "note", f"completion rejected: {error}")
        else:
            record(tasks[2], "done", json.dumps(completion))
    report = None
    if tasks[2]["status"] == "done":
        try:
            report = build_report(tasks[2])
        except Exception as error:
            record(tasks[2], "note",
                   f"delivery rejected: {_audit_string(error)}")
        else:
            record(tasks[2], "deliver", json.dumps(report, ensure_ascii=False))
    followup = None
    if report is not None and followup_message is not None:
        followup = route_followup(report, followup_message, task=tasks[2],
                                  blackboard=_require_chain(events))
        events.append({"ts": datetime.now(timezone.utc).isoformat(), **followup})
    result["delivery"] = report
    result["followup"] = followup
    result["blackboard"] = _require_chain(events)
    result["blackboard_jsonl"] = "\n".join(
        json.dumps(event, ensure_ascii=True) for event in result["blackboard"])
    return result
