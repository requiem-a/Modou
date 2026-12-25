#!/usr/bin/env python3
"""Portable, standard-library CLI for the shared agent specification."""

import argparse
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import secrets
import sys
import tempfile


SPEC_TEXT = """# 多级 Agent 协作规范

- 主会话负责拆解、分派和验收；一级会话负责领域质量；二级只做原子任务。
- 会话名称：主会话、一级-<领域>、二级-<领域>-<两位数序号>。
- 会话开始时登记名称、父会话、目标和目录，禁止重名。
- 任务按 pending→claimed→doing→review→done 推进；依赖完成后才能认领。
- 二级任务必须关联一级父任务；一级任务必须关联主目标。
- 每个小步调用工具、运行测试并记录；完成前逐条提供验收证据。
- 验收证据须包含测试命令和退出码，未通过不得完成。
- 黑板只追加，事件须校验 schema、时间顺序和 prev_hash 哈希链。
- 进度数字由工具从任务卡和黑板生成。

此文件描述协作规则；各项代码校验的支持情况以 CLI 命令为准。
"""
ENTRY_REFERENCE = "请遵循 [.agent/spec.md](.agent/spec.md) 中的协作规范。\n"
DEFAULT_AUTHORIZATION = '{"mode": "observe", "rules": []}\n'
BUILTIN_DOMAINS = ("架构", "开发", "测试", "审查", "文档", "运维")
DEFAULT_CONTROL = '{"stopped": false, "reason": null}\n'
TASK_FIELDS = ("id", "title", "level", "domain", "owner", "parent", "deps",
               "status", "acceptance", "created_at", "auth")
TASK_STATUSES = ("pending", "claimed", "doing", "review", "done", "blocked")


BLACKBOARD_TYPES = ("register", "claim", "progress", "test", "review", "done", "blocked",
                    "handoff", "note", "trigger", "assess", "decision", "deliver", "followup")
GENESIS_HASH = "0" * 64


def structured_event_message(event):
    """Decode structured messages while preserving ordinary note text."""
    try:
        message = json.loads(event["msg"], object_pairs_hook=unique_authorization_fields)
    except ValueError as error:
        if event["type"] == "test" or event["msg"].lstrip().startswith("{"):
            raise ValueError("invalid structured blackboard message") from error
        return None
    return message if isinstance(message, dict) else None


def validate_event_payload(event):
    """Enforce decision 10 without adding fields to the shared event envelope."""
    if event["type"] not in ("note", "test"):
        return
    message = structured_event_message(event)
    if event["type"] == "test":
        if message is None or type(message.get("exit_code")) is not int:
            raise ValueError("test message requires integer exit_code")
    elif message is not None and message.get("kind") == "error":
        if set(message) != {"kind", "code", "message", "retryable"}:
            raise ValueError("invalid error note fields")
        if (not isinstance(message["code"], str) or
                re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", message["code"]) is None):
            raise ValueError("error code must be a stable enum-style string")
        if not isinstance(message["message"], str) or not message["message"].strip():
            raise ValueError("error message must be nonempty text")
        if type(message["retryable"]) is not bool:
            raise ValueError("error retryable must be bool")
    elif message is not None and message.get("kind") == "watchdog":
        if (set(message) != {"kind", "decision", "session", "task", "reason", "ts"}
                or message["decision"] not in ("stalled", "repeated_failure")
                or any(message[key] != event[key] for key in ("session", "task", "ts"))
                or not isinstance(message["reason"], str) or not message["reason"].strip()):
            raise ValueError("invalid watchdog note")


def blackboard_event_hash(event):
    """Hash the frozen canonical representation, excluding only the hash field."""
    payload = {key: value for key, value in event.items() if key != "hash"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_blackboard_chain(events, head, domains):
    """Validate event schemas, chronological order, hash links and persisted head."""
    if not isinstance(events, list):
        raise ValueError("blackboard events must be a list")
    if not isinstance(head, str) or re.fullmatch(r"[0-9a-f]{64}", head) is None:
        raise ValueError("invalid blackboard head")
    previous_hash, previous_time = GENESIS_HASH, None
    for event in events:
        if not isinstance(event, dict) or set(event) != {
                "ts", "session", "type", "task", "msg", "prev_hash", "hash"}:
            raise ValueError("invalid blackboard event fields")
        validate_session_domain(event["session"], domains)
        if not isinstance(event["type"], str) or event["type"] not in BLACKBOARD_TYPES:
            raise ValueError("invalid blackboard event type")
        if event["task"] is not None and (not isinstance(event["task"], str)
                or re.fullmatch(r"[TG]-[0-9]{4}", event["task"]) is None):
            raise ValueError("invalid blackboard task id")
        if not isinstance(event["msg"], str):
            raise ValueError("blackboard msg must be a string")
        validate_event_payload(event)
        timestamp = event["ts"]
        if not isinstance(timestamp, str) or re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", timestamp) is None:
            raise ValueError("invalid blackboard timestamp")
        try:
            instant = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(timezone.utc)
        except (ValueError, OverflowError) as error:
            raise ValueError("invalid blackboard timestamp") from error
        if previous_time is not None and instant < previous_time:
            raise ValueError("blackboard time must not decrease")
        if event["prev_hash"] != previous_hash:
            raise ValueError("broken blackboard prev_hash")
        if (not isinstance(event["hash"], str)
                or re.fullmatch(r"[0-9a-f]{64}", event["hash"]) is None
                or event["hash"] != blackboard_event_hash(event)):
            raise ValueError("invalid blackboard event hash")
        previous_hash, previous_time = event["hash"], instant
    if head != previous_hash:
        raise ValueError("blackboard head does not match chain")


def load_blackboard_locked(root, *, pending_session=None, pending_claim=None, pending_transition=None):
    """Read and validate the event/head pair; caller must hold the project lock."""
    domains = load_domains(root)
    agent_dir = root / ".agent"
    agent_info = agent_dir.lstat()
    contents = {}
    for filename in ("blackboard.jsonl", "blackboard.head"):
        try:
            info = (agent_dir / filename).lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(filename + " must be a regular file")
            contents[filename] = read_authorization_file(
                agent_dir, agent_info, info, filename=filename, label=filename)
        except (OSError, UnicodeError, ValueError) as error:
            raise ValueError("cannot read blackboard: " + str(error)) from error
    raw = contents["blackboard.jsonl"]
    if raw and not raw.endswith("\n"):
        raise ValueError("blackboard requires complete newline-terminated events")
    events = []
    for number, line in enumerate(raw.splitlines(), 1):
        try:
            events.append(json.loads(line, object_pairs_hook=unique_authorization_fields))
        except ValueError as error:
            raise ValueError("invalid blackboard line " + str(number) + ": " + str(error)) from error
    head = contents["blackboard.head"]
    if head.endswith("\n"):
        head = head[:-1]
    tail = events[-1] if events and isinstance(events[-1], dict) else {}
    recover_register = (pending_session is not None and tail.get("type") == "register"
                        and tail.get("session") == pending_session)
    recover_claim = (pending_claim is not None and tail.get("type") == "claim"
                     and (tail.get("task"), tail.get("session"), tail.get("msg"))
                     == (*pending_claim, "claim"))
    recover_transition = (pending_transition is not None
                          and (tail.get("type"), tail.get("task"), tail.get("session"), tail.get("msg"))
                          == pending_transition)
    if ((recover_register or recover_claim or recover_transition) and tail.get("prev_hash") == head
            and tail.get("hash") != head):
        # Only one complete tail event may extend the persisted, validated prefix.
        validate_blackboard_chain(events[:-1], head, domains)
        validate_blackboard_chain(events, events[-1].get("hash"), domains)
    else:
        validate_blackboard_chain(events, head, domains)
    return events, head



def verify_blackboard_directory(agent, expected, descriptor):
    """Reject replacement of the directory containing the locked event history."""
    try:
        opened, current = os.fstat(descriptor), agent.lstat()
    except OSError as error:
        raise ValueError("blackboard directory changed") from error
    identity = (expected.st_dev, expected.st_ino)
    if (not stat.S_ISDIR(current.st_mode)
            or (opened.st_dev, opened.st_ino) != identity
            or (current.st_dev, current.st_ino) != identity):
        raise ValueError("blackboard directory changed")


def append_blackboard_locked(root, event, events, head, domains):
    """Append before publishing head; caller holds the lock and has validated history."""
    validate_blackboard_chain(events + [event], event["hash"], domains)
    if event["prev_hash"] != head:
        raise ValueError("blackboard append head mismatch")
    agent = root / ".agent"
    agent_info = agent.lstat()
    info = (agent / "blackboard.jsonl").lstat()
    payload = (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    with ExitStack() as cleanup:
        directory = os.open(agent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        cleanup.callback(os.close, directory)
        verify_blackboard_directory(agent, agent_info, directory)
        descriptor = os.open("blackboard.jsonl", os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
        cleanup.callback(os.close, descriptor)
        opened = os.fstat(descriptor)
        if (not stat.S_ISREG(opened.st_mode) or
                (opened.st_dev, opened.st_ino, opened.st_size) != (info.st_dev, info.st_ino, info.st_size)):
            raise ValueError("blackboard changed before append")
        remaining = memoryview(payload)
        while remaining:
            written = os.write(descriptor, remaining)
            if written <= 0:
                raise OSError("blackboard append made no progress")
            remaining = remaining[written:]
        os.fsync(descriptor)
        verify_blackboard_directory(agent, agent_info, directory)
        atomic_write_at(directory, "blackboard.head", event["hash"] + "\n")


def sync_blackboard_locked(root, events, *, publish_head=False, original_head=None):
    """Re-read the verified history through a pinned fd and sync it before recovery."""
    agent = root / ".agent"
    agent_info = agent.lstat()
    info = (agent / "blackboard.jsonl").lstat()
    with ExitStack() as cleanup:
        directory = os.open(agent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        cleanup.callback(os.close, directory)
        verify_blackboard_directory(agent, agent_info, directory)
        descriptor = os.open("blackboard.jsonl", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                             dir_fd=directory)
        cleanup.callback(os.close, descriptor)
        opened = os.fstat(descriptor)
        if (not stat.S_ISREG(opened.st_mode) or
                (opened.st_dev, opened.st_ino, opened.st_size) != (info.st_dev, info.st_ino, info.st_size)):
            raise ValueError("blackboard changed before recovery sync")
        with os.fdopen(descriptor, "r", encoding="utf-8", closefd=False) as stream:
            raw = stream.read()
        try:
            observed = [json.loads(line, object_pairs_hook=unique_authorization_fields)
                        for line in raw.splitlines()]
        except ValueError as error:
            raise ValueError("blackboard changed before recovery sync") from error
        if not raw.endswith("\n") or observed != events:
            raise ValueError("blackboard changed before recovery sync")
        os.fsync(descriptor)
        verify_blackboard_directory(agent, agent_info, directory)
        current = os.fstat(descriptor)
        if (not stat.S_ISREG(current.st_mode)
                or (current.st_dev, current.st_ino, current.st_size) !=
                (info.st_dev, info.st_ino, info.st_size)):
            raise ValueError("blackboard changed before recovery publish")
        try:
            current_path = (agent / "blackboard.jsonl").lstat()
        except OSError as error:
            raise ValueError("blackboard changed before recovery publish") from error
        if ((current_path.st_dev, current_path.st_ino) != (info.st_dev, info.st_ino)
                or not stat.S_ISREG(current_path.st_mode)):
            raise ValueError("blackboard changed before recovery publish")
        if publish_head:
            atomic_write_at(directory, "blackboard.head", events[-1]["hash"] + "\n")
            try:
                final_path = (agent / "blackboard.jsonl").lstat()
                final_stat = os.fstat(descriptor)
                final_raw = os.pread(descriptor, info.st_size, 0)
                stable = (stat.S_ISREG(final_path.st_mode)
                          and (final_path.st_dev, final_path.st_ino) == (info.st_dev, info.st_ino)
                          and (final_stat.st_dev, final_stat.st_ino, final_stat.st_size)
                          == (info.st_dev, info.st_ino, info.st_size)
                          and final_raw == raw.encode("utf-8"))
            except OSError:
                stable = False
            if not stable:
                rollback_head = original_head if original_head.endswith("\n") else original_head + "\n"
                atomic_write_at(directory, "blackboard.head", rollback_head)
                raise ValueError("blackboard changed after recovery publish")


def check_blackboard(root):
    """Check a stable JSONL/head pair under the same lock used by project writers."""
    with project_lock(root / ".agent", create=False):
        events, _ = load_blackboard_locked(root)
        return len(events)


def validate_domains_store(store):
    """Validate registered domain names usable in shared session names."""
    if not isinstance(store, dict) or set(store) != {"domains"}:
        raise ValueError("domain store must contain only domains")
    if not isinstance(store["domains"], list) or any(
            not isinstance(domain, str) or re.fullmatch(r"[^\s-]+", domain) is None
            for domain in store["domains"]):
        raise ValueError("domains must be a list of nonempty names without whitespace or hyphens")


def load_domains(root):
    """Merge built-in domains with a validated, safely read extension registry."""
    agent_dir = root / ".agent"
    try:
        agent_info = agent_dir.lstat()
    except FileNotFoundError as error:
        raise ValueError("project is not initialized; run init first") from error
    if not stat.S_ISDIR(agent_info.st_mode):
        raise ValueError(".agent must be a real directory")
    try:
        info = (agent_dir / "domains.json").lstat()
    except FileNotFoundError:
        return set(BUILTIN_DOMAINS)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("domain store must be a regular file")
    try:
        store = json.loads(read_authorization_file(
            agent_dir, agent_info, info, filename="domains.json", label="domain store"),
            object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, ValueError) as error:
        raise ValueError("invalid domain store: " + str(error)) from error
    validate_domains_store(store)
    return set(BUILTIN_DOMAINS) | set(store["domains"])


def validate_session_domain(session, domains):
    """Validate session syntax and require registration of its domain segment."""
    if not isinstance(session, str) or re.fullmatch(
            r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}", session) is None:
        raise ValueError("invalid session name")
    if session != "主会话" and session.split("-")[1] not in domains:
        raise ValueError("unregistered session domain: " + session)


def validate_sessions_store(store, domains):
    """Check frozen session records and parent hierarchy without modifying them."""
    if (not isinstance(store, dict) or set(store) != {"sessions"}
            or not isinstance(store["sessions"], dict)):
        raise ValueError("session store must contain only a sessions object")
    sessions = store["sessions"]
    for name, record in sessions.items():
        validate_session_domain(name, domains)
        if not isinstance(record, dict) or set(record) != {
                "parent", "goal", "dir", "registered_at", "spec_hash"}:
            raise ValueError("invalid session record: " + name)
        for field in ("goal", "dir", "registered_at", "spec_hash"):
            if not isinstance(record[field], str) or not record[field].strip():
                raise ValueError("session " + field + " must be a nonempty string")
        timestamp = record["registered_at"]
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                        r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})", timestamp) is None:
            raise ValueError("session registered_at must be an ISO timestamp with timezone")
        try:
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("invalid session registered_at calendar or time") from error
        if re.fullmatch(r"[0-9a-f]{64}", record["spec_hash"]) is None:
            raise ValueError("session spec_hash must be a lowercase SHA256 hex digest")
        parent = record["parent"]
        if name == "主会话":
            if parent is not None:
                raise ValueError("main session requires null parent")
            continue
        validate_session_domain(parent, domains)
        if (name.startswith("一级-") and parent != "主会话"
                or name.startswith("二级-") and not parent.startswith("一级-")):
            raise ValueError("invalid session parent level: " + name)
        if parent not in sessions:
            raise ValueError("missing parent session: " + name)


def load_sessions_store(root):
    """Read and validate session metadata without creating or rewriting it."""
    domains = load_domains(root)
    agent_dir = root / ".agent"
    agent_info = agent_dir.lstat()
    try:
        info = (agent_dir / "sessions.json").lstat()
    except FileNotFoundError as error:
        raise ValueError("session store is missing; run init first") from error
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("session store must be a regular file")
    try:
        store = json.loads(read_authorization_file(
            agent_dir, agent_info, info, filename="sessions.json", label="session store"),
            object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, ValueError) as error:
        raise ValueError("invalid session store: " + str(error)) from error
    validate_sessions_store(store, domains)
    return store


def check_sessions(root):
    """Validate sessions and require each registered session to have a matching register event."""
    with project_lock(root / ".agent", create=False):
        store = load_sessions_store(root)
        events, _ = load_blackboard_locked(root)
        validate_session_event_consistency(store["sessions"], events)
        return len(store["sessions"])


def validate_session_event_consistency(sessions, events):
    """Compare prevalidated session and event snapshots without I/O or locking."""
    registrations = {}
    for event in events:
        if event["type"] != "register":
            continue
        if event["session"] in registrations:
            raise ValueError("duplicate register event for session: " + event["session"])
        try:
            message = json.loads(event["msg"], object_pairs_hook=unique_authorization_fields)
            registration = message["registration"]
        except (TypeError, ValueError, KeyError) as error:
            raise ValueError("invalid register event for session: " + event["session"]) from error
        if (not isinstance(message, dict) or set(message) != {"registration"}
                or not isinstance(registration, dict)
                or set(registration) != {"parent", "goal", "dir", "registered_at", "spec_hash"}):
            raise ValueError("invalid register event fields for session: " + event["session"])
        if event["ts"] != registration["registered_at"]:
            raise ValueError("register event timestamp differs from session: " + event["session"])
        registrations[event["session"]] = registration
    for name, record in sessions.items():
        saved = registrations.get(name)
        if saved is None:
            raise ValueError("missing register event for session: " + name)
        if saved != record:
            raise ValueError("register event differs from session: " + name)
    for name in registrations:
        if name not in sessions:
            raise ValueError("register event has no session: " + name)


@contextmanager
def pinned_session_directory(root, relative):
    """Hold directory handles and expose a pre-commit path identity check."""
    if (not all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_DIRECTORY"))
            or os.open not in os.supports_dir_fd):
        raise ValueError("safe session directory opens are unsupported on this platform")
    with ExitStack() as cleanup:
        handles = []
        try:
            descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            cleanup.callback(os.close, descriptor)
            handles.append((None, root, descriptor))
            for part in relative.parts:
                parent = descriptor
                descriptor = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                     dir_fd=parent)
                cleanup.callback(os.close, descriptor)
                handles.append((parent, part, descriptor))
        except OSError as error:
            raise ValueError("cannot open session dir safely: " + str(error)) from error

        def verify():
            try:
                for parent, name, descriptor in handles:
                    current = (root.lstat() if parent is None else
                               os.stat(name, dir_fd=parent, follow_symlinks=False))
                    opened = os.fstat(descriptor)
                    if (not stat.S_ISDIR(current.st_mode) or
                            (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
                        raise ValueError("session dir changed during registration")
            except OSError as error:
                raise ValueError("session dir changed during registration") from error
        yield verify


def register_session(root, name, parent, goal, directory):
    """Atomically register one named session inside the initialized project."""
    if not isinstance(directory, str) or not directory.strip():
        raise ValueError("session dir must be a nonempty project-relative path")
    relative = Path(directory)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("session dir must stay inside the project")
    agent_dir = root / ".agent"
    with project_lock(agent_dir), ExitStack() as cleanup:
        ensure_project_writable(agent_dir)
        agent_info = agent_dir.lstat()
        metadata_fd = os.open(agent_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        cleanup.callback(os.close, metadata_fd)
        verify_blackboard_directory(agent_dir, agent_info, metadata_fd)
        domains = load_domains(root)
        validate_session_domain(name, domains)
        store = load_sessions_store(root)
        if name in store["sessions"]:
            raise ValueError("session already registered: " + name)
        events, head = load_blackboard_locked(root, pending_session=name)
        verify_directory = cleanup.enter_context(pinned_session_directory(root, relative))
        normalized = relative.as_posix()
        if name.startswith("二级-"):
            for registered, record in store["sessions"].items():
                existing = Path(record["dir"])
                if (relative == existing or registered.startswith("二级-") and (
                        relative in existing.parents or existing in relative.parents)):
                    raise ValueError("worker session dir must be isolated")
        spec_info = (agent_dir / "spec.md").lstat()
        if not stat.S_ISREG(spec_info.st_mode):
            raise ValueError("session spec must be a regular file")
        spec = read_authorization_file(agent_dir, agent_info, spec_info,
                                       filename="spec.md", label="session spec")
        store["sessions"][name] = {
            "parent": parent, "goal": goal, "dir": normalized,
            "registered_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "spec_hash": hashlib.sha256(spec.encode("utf-8")).hexdigest()}
        # A durable register event can replay a failed sessions write without a second event.
        pending = [event for event in events if event["type"] == "register" and event["session"] == name]
        if pending:
            try:
                saved = json.loads(pending[-1]["msg"], object_pairs_hook=unique_authorization_fields)["registration"]
            except (ValueError, KeyError, TypeError) as error:
                raise ValueError("cannot replay registration event") from error
            record = store["sessions"][name]
            if not isinstance(saved, dict) or any(saved.get(field) != record[field]
                    for field in ("parent", "goal", "dir", "spec_hash")):
                raise ValueError("pending registration differs from request")
            store["sessions"][name] = saved
        validate_sessions_store(store, domains)
        verify_directory()
        if not pending:
            timestamp = store["sessions"][name]["registered_at"]
            if events and datetime.fromisoformat(timestamp.replace("Z", "+00:00")) < datetime.fromisoformat(
                    events[-1]["ts"].replace("Z", "+00:00")):
                timestamp = events[-1]["ts"]
                store["sessions"][name]["registered_at"] = timestamp
            event = {"ts": timestamp, "session": name, "type": "register", "task": None,
                     "msg": json.dumps({"registration": store["sessions"][name]}, ensure_ascii=False),
                     "prev_hash": head}
            event["hash"] = blackboard_event_hash(event)
            append_blackboard_locked(root, event, events, head, domains)
        elif head != events[-1]["hash"]:
            sync_blackboard_locked(root, events, publish_head=True, original_head=head)
        verify_blackboard_directory(agent_dir, agent_info, metadata_fd)
        atomic_write_at(metadata_fd, "sessions.json", json.dumps(store, ensure_ascii=False, indent=2) + "\n")
        verify_blackboard_directory(agent_dir, agent_info, metadata_fd)
    return agent_dir / "sessions.json"


def validate_acceptance_predicates(predicates):
    """Validate S1 predicates from DECISIONS.md without modifying defaults in place."""
    if not isinstance(predicates, list) or not predicates:
        raise ValueError("acceptance predicates must be a nonempty list")
    commands = set()
    for predicate in predicates:
        if (not isinstance(predicate, dict) or "cmd" not in predicate
                or set(predicate) - {"cmd", "expect_exit", "expect_contains"}
                or not isinstance(predicate["cmd"], str) or not predicate["cmd"].strip()
                or type(predicate.get("expect_exit", 0)) is not int
                or ("expect_contains" in predicate
                    and not isinstance(predicate["expect_contains"], str))):
            raise ValueError("invalid acceptance predicate")
        if predicate["cmd"] in commands:
            raise ValueError("duplicate acceptance cmd")
        commands.add(predicate["cmd"])


def validate_predicate_evidence(predicates, evidence):
    """Match S1 evidence by cmd and evaluate exit/output predicates; never run commands."""
    validate_acceptance_predicates(predicates)
    if not isinstance(evidence, list) or len(evidence) != len(predicates):
        raise ValueError("evidence required for every acceptance cmd")
    by_command = {}
    for item in evidence:
        if (not isinstance(item, dict) or set(item) != {"cmd", "exit", "output_tail"}
                or not isinstance(item["cmd"], str) or not item["cmd"].strip()
                or type(item["exit"]) is not int or not isinstance(item["output_tail"], str)):
            raise ValueError("invalid predicate evidence")
        if item["cmd"] in by_command:
            raise ValueError("duplicate evidence cmd")
        by_command[item["cmd"]] = item
    for predicate in predicates:
        item = by_command.get(predicate["cmd"])
        if (item is None or item["exit"] != predicate.get("expect_exit", 0)
                or ("expect_contains" in predicate
                    and predicate["expect_contains"] not in item["output_tail"])):
            raise ValueError("evidence does not satisfy acceptance cmd: " + predicate["cmd"])


def validate_exception_record(record, *, today=None):
    """Validate exception metadata; a valid record never waives a rule by itself.

    expires_on is an inclusive UTC calendar date. approved_by is a recorded name,
    not proof of the caller's identity or approval authority.
    """
    if not isinstance(record, dict):
        raise ValueError("exception record must be an object")
    for field in ("reason", "approved_by", "expires_on"):
        if field not in record:
            raise ValueError("missing exception field: " + field)
        if not isinstance(record[field], str) or not record[field].strip():
            raise ValueError("exception " + field + " must be a nonempty string")
    value = record["expires_on"]
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        raise ValueError("exception expires_on must be YYYY-MM-DD")
    try:
        expiry = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError("exception expires_on must be a valid calendar date") from error
    if today is None:
        today = datetime.now(timezone.utc).date()
    if type(today) is not date:
        raise ValueError("exception validation today must be a date")
    if expiry < today:
        raise ValueError("exception has expired: " + value)


def validate_exception_store(store):
    if not isinstance(store, dict) or set(store) != {"exceptions"}:
        raise ValueError("exception store must contain only exceptions")
    if not isinstance(store["exceptions"], list):
        raise ValueError("exceptions must be a list")
    for record in store["exceptions"]:
        validate_exception_record(record, today=date.min)


def read_exception_store(agent_dir):
    path = agent_dir / "exceptions.json"
    try:
        agent_info = agent_dir.lstat()
    except FileNotFoundError as error:
        raise ValueError("project is not initialized; run init first") from error
    if not stat.S_ISDIR(agent_info.st_mode):
        raise ValueError(".agent must be a real directory")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {"exceptions": []}
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("exception store must be a regular file")
    try:
        store = json.loads(read_authorization_file(
            agent_dir, agent_info, info, filename="exceptions.json", label="exception store"),
            object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError("invalid exception store: " + str(error)) from error
    validate_exception_store(store)
    return store


def register_exception(root, record):
    validate_exception_record(record)
    agent_dir = root / ".agent"
    with project_lock(agent_dir):
        ensure_project_writable(agent_dir)
        # Waiting for the lock may cross the record's inclusive UTC expiry day.
        validate_exception_record(record)
        store = read_exception_store(agent_dir)
        store["exceptions"].append(dict(record))
        atomic_write(agent_dir / "exceptions.json",
                     json.dumps(store, ensure_ascii=False, indent=2) + "\n")
    return agent_dir / "exceptions.json"


def check_exceptions(root, *, today=None):
    if today is None:
        today = datetime.now(timezone.utc).date()
    if type(today) is not date:
        raise ValueError("exception validation today must be a date")
    with project_lock(root / ".agent", create=False):
        store = read_exception_store(root / ".agent")
        expired = [record for record in store["exceptions"]
                   if date.fromisoformat(record["expires_on"]) < today]
        if expired:
            details = "; ".join(record["approved_by"] + ": " + record["reason"]
                                 + " (expired " + record["expires_on"] + ")"
                                 for record in expired)
            raise ValueError("expired exceptions: " + details)
        return len(store["exceptions"])


def validate_task_card(card):
    """Check shared task schema only; this does not authorize or complete work."""
    if not isinstance(card, dict):
        raise ValueError("task card must be an object")
    for field in TASK_FIELDS:
        if field not in card:
            raise ValueError("missing task field: " + field)
    for field in ("title", "domain", "created_at"):
        if not isinstance(card[field], str) or not card[field].strip():
            raise ValueError("task " + field + " must be a nonempty string")
    if type(card["level"]) is not int or card["level"] not in (0, 1, 2):
        raise ValueError("task level must be integer 0, 1 or 2")
    prefix = "G" if card["level"] == 0 else "T"
    if (not isinstance(card["id"], str)
            or re.fullmatch(prefix + r"-[0-9]{4}", card["id"]) is None):
        raise ValueError("task id must match " + prefix + "-0000")
    if card["level"] == 0 and (card["owner"] != "主会话" or card["parent"] is not None):
        raise ValueError("goal requires owner 主会话 and null parent")
    if not isinstance(card["owner"], str) or re.fullmatch(
            r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}", card["owner"]) is None:
        raise ValueError("task owner must be a valid session name")
    parent = card["parent"]
    if card["level"] == 1:
        if not isinstance(parent, str) or re.fullmatch(r"G-[0-9]{4}", parent) is None:
            raise ValueError("level 1 task parent must match G-0000")
    elif card["level"] == 2:
        if not isinstance(parent, str) or re.fullmatch(r"T-[0-9]{4}", parent) is None:
            raise ValueError("level 2 task parent must match T-0000")
    if not isinstance(card["deps"], list) or any(
            not isinstance(dep, str) or re.fullmatch(r"T-[0-9]{4}", dep) is None
            for dep in card["deps"]):
        raise ValueError("task deps must be an array of task ids")
    if card["status"] not in TASK_STATUSES:
        raise ValueError("invalid task status")
    validate_task_auth(card["auth"])
    acceptance = card["acceptance"]
    validate_acceptance_predicates(acceptance)
    if card["status"] == "done":
        validate_predicate_evidence(acceptance, card.get("evidence"))


def validate_task_auth(auth):
    """Validate DECISIONS.md auth metadata; this never proves identity or authorizes work."""
    if not isinstance(auth, dict) or set(auth) != {"mode", "rule_id", "approved_by"}:
        raise ValueError("task auth must contain only mode, rule_id and approved_by")
    if not isinstance(auth["mode"], str) or auth["mode"] not in ("off", "observe", "auto"):
        raise ValueError("task auth mode must be off, observe, or auto")
    for field in ("rule_id", "approved_by"):
        if not isinstance(auth[field], str):
            raise ValueError("task auth " + field + " must be a string")


def ensure_task_execution_allowed(card, root):
    """Deny observation-only cards; passing this gate does not establish authorization."""
    validate_task_auth(card["auth"])
    if card["auth"]["mode"] == "observe":
        raise ValueError("observe task cannot execute or advance work")
    if card["auth"]["mode"] == "auto":
        config = load_authorization_config(root)
        rule_id = card["auth"]["rule_id"]
        if (config["mode"] != "auto" or not rule_id.strip()
                or not any(rule.get("rule_id") == rule_id for rule in config["rules"])):
            raise ValueError("auto task requires a matching prewritten authorization rule_id")


def assess_authorization(mode="observe", *, explicit_instruction=False, rule_matched=False):
    """Evaluate trusted internal facts; never execute work or persist state.

    Callers must derive facts from explicit instructions and prewritten rules,
    not from claims in an incoming trigger payload. Only 'accept' permits work;
    'would-accept' is an observation and must not create an executable ticket.
    """
    if not isinstance(mode, str) or mode not in ("off", "observe", "auto"):
        raise ValueError("authorization mode must be off, observe, or auto")
    if type(explicit_instruction) is not bool or type(rule_matched) is not bool:
        raise ValueError("authorization facts must be booleans")
    allowed = explicit_instruction if mode == "off" else rule_matched
    if not allowed:
        return "reject"
    return "would-accept" if mode == "observe" else "accept"


def unique_authorization_fields(pairs):
    """Reject ambiguous JSON objects before any authorization is evaluated."""
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("duplicate authorization field: " + key)
        fields[key] = value
    return fields


def read_authorization_file(agent_dir, agent_info, config_info, *,
                            filename="authorization.json", label="authorization config"):
    """Pin the directory and reject path replacements before reading JSON state."""
    if (not all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK"))
            or os.open not in os.supports_dir_fd):
        raise ValueError("safe authorization reads are unsupported on this platform")
    with ExitStack() as cleanup:
        directory_fd = os.open(agent_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        cleanup.callback(os.close, directory_fd)
        opened_dir = os.fstat(directory_fd)
        if (opened_dir.st_dev, opened_dir.st_ino) != (agent_info.st_dev, agent_info.st_ino):
            raise ValueError("authorization directory changed during loading")
        config_fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                            dir_fd=directory_fd)
        cleanup.callback(os.close, config_fd)
        opened_config = os.fstat(config_fd)
        if not stat.S_ISREG(opened_config.st_mode):
            raise ValueError(label + " must be a regular file")
        stable_fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        if any(getattr(opened_config, field) != getattr(config_info, field)
               for field in stable_fields):
            raise ValueError("authorization config changed during loading")
        with os.fdopen(config_fd, "r", encoding="utf-8", closefd=False) as stream:
            content = stream.read()
        after_read = os.fstat(config_fd)
        if any(getattr(opened_config, field) != getattr(after_read, field)
               for field in stable_fields):
            raise ValueError(label + " changed while reading")
        return content


def load_authorization_config(root):
    """Validate prewritten rules using pinned, non-following file handles."""
    agent_dir = root / ".agent"
    path = agent_dir / "authorization.json"
    try:
        agent_info = agent_dir.lstat()
    except FileNotFoundError:
        return {"mode": "observe", "rules": []}
    if not stat.S_ISDIR(agent_info.st_mode):
        raise ValueError(".agent must be a real directory")
    try:
        config_info = path.lstat()
    except FileNotFoundError:
        return {"mode": "observe", "rules": []}
    if not stat.S_ISREG(config_info.st_mode):
        raise ValueError("authorization config must be a regular file")
    try:
        config = json.loads(read_authorization_file(agent_dir, agent_info, config_info),
                            object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("cannot read authorization config: " + str(error)) from error
    if not isinstance(config, dict) or set(config) != {"mode", "rules"}:
        raise ValueError("authorization config must contain only mode and rules")
    if config["mode"] not in ("off", "observe", "auto"):
        raise ValueError("authorization config has invalid mode")
    if not isinstance(config["rules"], list):
        raise ValueError("authorization rules must be a list")
    rule_ids = set()
    for rule in config["rules"]:
        if (not isinstance(rule, dict) or "trigger_kind" not in rule
                or set(rule) - {"trigger_kind", "rule_id"}
                or not isinstance(rule["trigger_kind"], str)
                or not rule["trigger_kind"].strip()):
            raise ValueError("each authorization rule requires a nonempty trigger_kind")
        if "rule_id" in rule:
            rule_id = rule["rule_id"]
            if not isinstance(rule_id, str) or not rule_id.strip():
                raise ValueError("authorization rule_id must be a nonempty string")
            if rule_id in rule_ids:
                raise ValueError("duplicate authorization rule_id")
            rule_ids.add(rule_id)
    return config


def assess_trigger(root, trigger_kind, *, explicit_instruction=False):
    """Match trigger kind against trusted, prewritten project rules."""
    if trigger_kind is not None and (
            not isinstance(trigger_kind, str) or not trigger_kind.strip()):
        raise ValueError("trigger kind must be a nonempty string")
    config = load_authorization_config(root)
    ensure_project_writable(root / ".agent")
    matched = trigger_kind is not None and any(
        rule["trigger_kind"] == trigger_kind for rule in config["rules"])
    decision = assess_authorization(config["mode"],
                                    explicit_instruction=explicit_instruction,
                                    rule_matched=matched)
    return config["mode"], decision


def atomic_write_at(directory_fd, filename, content):
    """Publish UTF-8 metadata relative to a pinned directory, including its temp file."""
    if (not isinstance(filename, str) or not filename or filename in (".", "..")
            or "/" in filename or "\\" in filename or "\0" in filename):
        raise ValueError("metadata filename must be a single path component")
    temporary = "." + filename + "." + secrets.token_hex(16) + ".tmp"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory_fd)
    try:
        with os.fdopen(descriptor, "wb", closefd=False) as stream:
            stream.write(content.encode("utf-8"))
            stream.flush()
            os.fsync(descriptor)
        os.replace(temporary, filename, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    finally:
        os.close(descriptor)
        try:
            os.unlink(temporary, dir_fd=directory_fd)
        except FileNotFoundError:
            pass


def atomic_write(path, content):
    """Replace a UTF-8 file using a temporary file on the same filesystem."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix="." + path.name + ".", suffix=".tmp", delete=False,
    ) as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
        temporary_path = stream.name
    os.replace(temporary_path, path)


def load_control_state(agent_dir):
    """Read the project stop marker; malformed state fails closed."""
    path = agent_dir / "control.json"
    try:
        agent_info = agent_dir.lstat()
    except FileNotFoundError:
        return {"stopped": False, "reason": None}
    if not stat.S_ISDIR(agent_info.st_mode):
        raise ValueError(".agent must be a real directory")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {"stopped": False, "reason": None}
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("project control marker must be a regular file")
    try:
        state = json.loads(read_authorization_file(agent_dir, agent_info, info,
                                                  filename="control.json",
                                                  label="project control marker"),
                           object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError("invalid project control marker: " + str(error)) from error
    if (not isinstance(state, dict) or set(state) != {"stopped", "reason"}
            or type(state["stopped"]) is not bool
            or (state["reason"] is not None and
                (not isinstance(state["reason"], str) or not state["reason"].strip()))):
        raise ValueError("invalid project control marker schema")
    if not state["stopped"] and state["reason"] is not None:
        raise ValueError("active project control marker cannot have a stop reason")
    if state["stopped"] and state["reason"] is None:
        raise ValueError("stopped project control marker requires a nonempty reason")
    return state


def ensure_project_writable(agent_dir):
    state = load_control_state(agent_dir)
    if state["stopped"]:
        raise ValueError("project is stopped: " + state["reason"])


def set_project_stopped(root, stopped, reason=None):
    """Set the only stop-control marker without touching task cards or blackboard."""
    if type(stopped) is not bool:
        raise ValueError("stopped must be boolean")
    if stopped and (not isinstance(reason, str) or not reason.strip()):
        raise ValueError("stop reason must be nonempty")
    agent_dir = root / ".agent"
    if not stat.S_ISDIR(agent_dir.lstat().st_mode):
        raise ValueError(".agent must be a real directory")
    with project_lock(agent_dir):
        current = load_control_state(agent_dir)
        if current["stopped"] == stopped:
            return agent_dir / "control.json"
        state = {"stopped": stopped, "reason": reason.strip() if stopped else None}
        atomic_write(agent_dir / "control.json", json.dumps(state, indent=2) + "\n")
    return agent_dir / "control.json"


def check_platform_prerequisites():
    """Check required platform interfaces without accessing project state."""
    def integer_constant(module, name):
        value = getattr(module, name, None)
        return isinstance(value, int) and not isinstance(value, bool)

    missing = ["os." + flag for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")
               if not integer_constant(os, flag)]
    opener = getattr(os, "open", None)
    try:
        relative_open_supported = callable(opener) and opener in getattr(os, "supports_dir_fd", ())
    except TypeError:
        relative_open_supported = False
    if not relative_open_supported:
        missing.append("os.open(dir_fd)")
    module_name, function = ("msvcrt", "locking") if os.name == "nt" else ("fcntl", "flock")
    try:
        backend = __import__(module_name)
    except ImportError:
        missing.append(module_name)
    else:
        if not callable(getattr(backend, function, None)):
            missing.append(module_name + "." + function)
        if os.name == "nt":
            missing.extend("msvcrt." + flag for flag in ("LK_LOCK", "LK_UNLCK")
                           if not integer_constant(backend, flag))
        else:
            missing.extend("fcntl." + flag for flag in ("LOCK_EX", "LOCK_UN")
                           if not integer_constant(backend, flag))
    if missing:
        raise ValueError("unavailable platform prerequisites: " + ", ".join(missing))


@contextmanager
def project_lock(directory, *, create=True):
    """Serialize project metadata updates; OS locks release when a process exits."""
    lock_path = directory / ".agentspec.lock"
    if os.name == "nt":
        try:
            lock_stream = lock_path.open("a+b" if create else "r+b")
        except OSError as error:
            raise ValueError("cannot open project lock: " + str(error)) from error
        directory_fd = None
    else:
        if not all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_NONBLOCK")):
            raise ValueError("safe project lock opens are unsupported on this platform")
        if not hasattr(os, "O_DIRECTORY") or os.open not in os.supports_dir_fd:
            raise ValueError("safe project lock directory opens are unsupported on this platform")
        try:
            directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as error:
            raise ValueError("cannot open project lock directory: " + str(error)) from error
        try:
            flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
            if create:
                flags |= os.O_CREAT
            descriptor = os.open(".agentspec.lock", flags,
                                 0o600, dir_fd=directory_fd)
        except OSError as error:
            os.close(directory_fd)
            raise ValueError("cannot open project lock: " + str(error)) from error
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ValueError("project lock must be a regular file")
        except BaseException:
            os.close(descriptor)
            os.close(directory_fd)
            raise
        try:
            lock_stream = os.fdopen(descriptor, "r+b")
        except BaseException as error:
            os.close(descriptor)
            os.close(directory_fd)
            if isinstance(error, OSError):
                raise ValueError("cannot wrap project lock: " + str(error)) from error
            raise
    try:
        with lock_stream as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("project lock must be a regular file")
            if os.name == "nt":
                import msvcrt
                stream.seek(0, os.SEEK_END)
                if create and stream.tell() == 0:
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                try:
                    import fcntl
                except ImportError as error:
                    raise ValueError("unavailable project lock backend: fcntl") from error
                missing = []
                if not callable(getattr(fcntl, "flock", None)):
                    missing.append("fcntl.flock")
                for name in ("LOCK_EX", "LOCK_UN"):
                    value = getattr(fcntl, name, None)
                    if not isinstance(value, int) or isinstance(value, bool):
                        missing.append("fcntl." + name)
                if missing:
                    raise ValueError("unavailable project lock backend: " + ", ".join(missing))
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        if directory_fd is not None:
            os.close(directory_fd)


def atomic_create(path, content):
    """Publish a complete new file without overwriting a concurrent creation."""
    with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix="." + path.name + ".", suffix=".tmp", delete=False) as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
        temporary = Path(stream.name)
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink()


def create_task_card(root, card):
    """Validate and atomically create one task, serializing same-project writers."""
    validate_task_card(card)
    agent_dir = root / ".agent"
    try:
        agent_info = agent_dir.lstat()
    except FileNotFoundError as error:
        raise ValueError("project is not initialized; run init first") from error
    if not stat.S_ISDIR(agent_info.st_mode):
        raise ValueError(".agent must be a real directory")
    task_dir = agent_dir / "tasks"
    try:
        info = task_dir.lstat()
    except FileNotFoundError as error:
        raise ValueError("project is not initialized; run init first") from error
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(".agent/tasks must be a real directory")
    path = task_dir / (card["id"] + ".json")
    with project_lock(task_dir.parent):
        ensure_project_writable(task_dir.parent)
        domains = load_domains(root)
        validate_session_domain(card["owner"], domains)
        if card["domain"] not in domains:
            raise ValueError("unregistered task domain: " + card["domain"])
        try:
            atomic_create(path, json.dumps(card, ensure_ascii=False, indent=2) + "\n")
        except FileExistsError as error:
            raise ValueError("task already exists: " + card["id"]) from error
    return path


def read_task_card(path):
    """Read one non-symlink task card and validate its shared schema."""
    try:
        info = path.lstat()
    except FileNotFoundError as error:
        raise ValueError("task not found: " + path.stem) from error
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("task card must be a regular file: " + path.stem)
    try:
        card = json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError("invalid task card " + path.stem + ": " + str(error)) from error
    validate_task_card(card)
    if card["id"] != path.stem:
        raise ValueError("task card id does not match filename: " + path.stem)
    return card


def load_task_snapshot_locked(root):
    """Load validated task cards and events while the caller holds the project lock."""
    task_dir = root / ".agent" / "tasks"
    if task_dir.is_symlink() or not task_dir.is_dir():
        raise ValueError(".agent/tasks must be a real directory")
    domains = load_domains(root)
    cards = {path.stem: read_task_card(path) for path in sorted(task_dir.glob("*.json"))}
    for card in cards.values():
        validate_session_domain(card["owner"], domains)
        if card["domain"] not in domains:
            raise ValueError("unregistered task domain: " + card["domain"])
        if card["level"] == 0:
            continue
        parent = cards.get(card["parent"])
        if parent is None:
            raise ValueError("missing parent for task: " + card["id"])
        if parent["level"] != card["level"] - 1:
            raise ValueError("parent level mismatch for task: " + card["id"])
    events, _ = load_blackboard_locked(root)
    validate_task_event_consistency(cards, events)
    return cards, events


def validate_project_entry_files_locked(root):
    """Safely check entry references and their spec under the caller's project lock."""
    root_info = root.lstat()
    if not stat.S_ISDIR(root_info.st_mode):
        raise ValueError("project root must be a real directory")
    agent = root / ".agent"
    try:
        agent_info = agent.lstat()
        if not stat.S_ISDIR(agent_info.st_mode):
            raise ValueError(".agent must be a real directory")
        info = (agent / "spec.md").lstat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("project spec must be a regular file")
        read_authorization_file(agent, agent_info, info,
                                filename="spec.md", label="project spec")
    except (OSError, UnicodeError, ValueError) as error:
        raise ValueError("invalid project spec .agent/spec.md: " + str(error)) from error
    for filename in ("AGENTS.md", "CLAUDE.md"):
        try:
            info = (root / filename).lstat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("entry file must be a regular file")
            content = read_authorization_file(root, root_info, info,
                                              filename=filename, label="entry file")
        except (OSError, UnicodeError, ValueError) as error:
            raise ValueError("invalid entry file " + filename + ": " + str(error)) from error
        if ".agent/spec.md" not in content:
            raise ValueError(filename + " must reference .agent/spec.md")


def validate_task_dependencies(cards):
    """Check dependency references, cycles and completion without I/O or recursion."""
    for task_id, card in cards.items():
        for dependency in card["deps"]:
            if dependency not in cards:
                raise ValueError("missing dependency for task: " + task_id + " -> " + dependency)
    complete = set()
    for task_id in cards:
        if task_id in complete:
            continue
        path, active = [task_id], {task_id: 0}
        stack = [iter(cards[task_id]["deps"])]
        while stack:
            dependency = next(stack[-1], None)
            if dependency is None:
                stack.pop()
                finished = path.pop()
                active.pop(finished)
                complete.add(finished)
            elif dependency in active:
                cycle = path[active[dependency]:] + [dependency]
                raise ValueError("task dependency cycle: " + " -> ".join(cycle))
            elif dependency not in complete:
                active[dependency] = len(path)
                path.append(dependency)
                stack.append(iter(cards[dependency]["deps"]))
    for task_id, card in cards.items():
        if card["status"] == "pending":
            continue
        for dependency in card["deps"]:
            if cards[dependency]["status"] != "done":
                raise ValueError("unfinished dependency for task: " + task_id + " -> " + dependency)


def check_project_snapshot(root):
    """Check sessions, tasks and their shared event snapshot under one read-only lock."""
    with project_lock(root / ".agent", create=False):
        store = load_sessions_store(root)
        cards, events = load_task_snapshot_locked(root)
        validate_session_event_consistency(store["sessions"], events)
        validate_task_dependencies(cards)
        validate_project_entry_files_locked(root)
        return {"session_count": len(store["sessions"]), "task_count": len(cards),
                "blackboard_event_count": len(events)}


def check_task_hierarchy(root):
    """Read cards, parents and lifecycle events as one consistent snapshot."""
    with project_lock(root / ".agent", create=False):
        cards, _ = load_task_snapshot_locked(root)
        return len(cards)


def write_progress_report_locked(root, cards, events, now):
    """Persist the existing stdout schema before returning a successful report."""
    counts = {status: 0 for status in TASK_STATUSES}
    for card in cards.values():
        counts[card["status"]] += 1
    report = {
            "task_count": len(cards),
            "task_status_counts": counts,
            "tasks": [{field: cards[task_id][field] for field in
                       ("id", "title", "level", "domain", "owner", "parent", "status")}
                      for task_id in sorted(cards)],
            "blackboard_event_count": len(events),
            "recent_events": [{field: event[field] for field in
                               ("ts", "session", "type", "task", "msg")}
                              for event in events[-20:]],
    }
    content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    goals = sorted(task_id for task_id, card in cards.items() if card["level"] == 0)
    scope = next(iter(goals or sorted(cards)), "project")
    filename = scope + "-" + now.astimezone(timezone.utc).strftime("%Y%m%d-%H%M%S") + ".json"
    directory = root / ".agent/reports"
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("reports must be a real directory")
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError("reports directory changed")
        atomic_write_at(descriptor, filename, content)
    finally:
        os.close(descriptor)
    return content


def generate_progress_report(root):
    """Validate one snapshot and publish identical file and stdout JSON."""
    with project_lock(root / ".agent", create=False):
        cards, events = load_task_snapshot_locked(root)
        return write_progress_report_locked(root, cards, events, datetime.now(timezone.utc))


def run_watchdog(root, *, stalled_after=300, failure_limit=3, now=None):
    """Record S1 diagnoses and a report; dispatch and escalation belong to S2/S4."""
    if (type(stalled_after) is not int or stalled_after <= 0
            or type(failure_limit) is not int or failure_limit <= 0):
        raise ValueError("watchdog thresholds must be positive integers")
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("watchdog now must include a timezone")
    now = now.astimezone(timezone.utc)
    with project_lock(root / ".agent", create=False):
        ensure_project_writable(root / ".agent")
        cards, events = load_task_snapshot_locked(root)
        if events and datetime.fromisoformat(events[-1]["ts"].replace("Z", "+00:00")) > now:
            raise ValueError("watchdog now precedes blackboard history")
        findings = []
        for task_id, card in sorted(cards.items()):
            if card["status"] in ("pending", "done"):
                continue
            last_progress = datetime.fromisoformat(card["created_at"].replace("Z", "+00:00"))
            failures = 0
            for event in events:
                if event["task"] != task_id or event["session"] != card["owner"]:
                    continue
                if event["type"] in ("claim", "progress", "review", "blocked", "done"):
                    last_progress = datetime.fromisoformat(event["ts"].replace("Z", "+00:00"))
                    failures = 0
                elif event["type"] in ("test", "note"):
                    message = structured_event_message(event)
                    if event["type"] == "test":
                        failures = failures + 1 if message["exit_code"] != 0 else 0
                    elif message is not None and message.get("kind") == "error":
                        failures += 1
            diagnoses = []
            if (now - last_progress).total_seconds() >= stalled_after:
                diagnoses.append(("stalled", "no progress for at least " + str(stalled_after) + " seconds"))
            if failures >= failure_limit:
                diagnoses.append(("repeated_failure", str(failures) + " consecutive failures"))
            for decision, reason in diagnoses:
                findings.append({"kind": "watchdog", "decision": decision,
                                 "session": card["owner"], "task": task_id,
                                 "reason": reason, "ts": now.isoformat()})
        domains = load_domains(root)
        head = events[-1]["hash"] if events else GENESIS_HASH
        for finding in findings:
            event = {key: finding[key] for key in ("ts", "session", "task")}
            event.update(type="note", msg=json.dumps(finding, ensure_ascii=False), prev_hash=head)
            event["hash"] = blackboard_event_hash(event)
            append_blackboard_locked(root, event, events, head, domains)
            events.append(event)
            head = event["hash"]
        return write_progress_report_locked(root, cards, events, now)


def validate_task_event_consistency(cards, events):
    """Require task-scoped blackboard events to describe existing owners and actions."""
    actions = {"started": "progress", "resumed": "progress",
               "reviewed": "review", "rejected": "review",
               "blocked": "blocked", "completed": "done"}
    history = {task_id: [] for task_id in cards}
    for event in events:
        task_id = event["task"]
        if task_id is None:
            continue
        card = cards.get(task_id)
        if card is None:
            raise ValueError("event references missing task: " + task_id)
        if event["session"] != card["owner"]:
            raise ValueError("event session does not own task: " + task_id)
        if event["type"] == "claim":
            history[task_id].append(event)
            if event["msg"] != "claim":
                raise ValueError("invalid claim event for task: " + task_id)
            continue
        if event["type"] not in ("progress", "review", "blocked", "done"):
            continue
        if event["type"] == "progress" and event["msg"] == "started":
            history[task_id].append(event)
            if card["status"] not in ("doing", "review", "blocked", "done"):
                raise ValueError("started event conflicts with task: " + task_id)
            continue
        try:
            message = json.loads(event["msg"])
        except (TypeError, ValueError) as error:
            raise ValueError("invalid lifecycle event for task: " + task_id) from error
        action = message.get("action") if isinstance(message, dict) else None
        if action not in actions or actions[action] != event["type"]:
            raise ValueError("invalid lifecycle action for task: " + task_id)
        source_hash = message.get("source_hash")
        if not isinstance(source_hash, str) or re.fullmatch(r"[0-9a-f]{64}", source_hash) is None:
            raise ValueError("invalid source hash for task: " + task_id)
        expected_fields = {"reviewed": {"action", "source_hash"},
                           "rejected": {"action", "reason", "source_hash"},
                           "blocked": {"action", "reason", "source_hash"},
                           "resumed": {"action", "note", "source_hash"},
                           "completed": {"action", "source_hash", "evidence_hash",
                                           "previous_evidence"}}
        if set(message) != expected_fields[action]:
            raise ValueError("invalid lifecycle fields for task: " + task_id)
        history[task_id].append(event)
        if action == "resumed":
            if "note" not in message or not isinstance(message["note"], str) or not message["note"].strip():
                raise ValueError("resumed event missing note for task: " + task_id)
        elif action == "rejected":
            if "reason" not in message or not isinstance(message["reason"], str) or not message["reason"].strip():
                raise ValueError("rejected event missing reason for task: " + task_id)
        elif action == "blocked":
            if "reason" not in message or not isinstance(message["reason"], str) or not message["reason"].strip():
                raise ValueError("blocked event missing reason for task: " + task_id)
        elif action == "completed":
            evidence_hash = message.get("evidence_hash")
            previous_evidence = message.get("previous_evidence")
            expected_evidence = hashlib.sha256(json.dumps(
                card.get("evidence"), sort_keys=True, separators=(",", ":"),
                ensure_ascii=False).encode("utf-8")).hexdigest()
            if (card["status"] != "done"
                    or not isinstance(evidence_hash, str)
                    or re.fullmatch(r"[0-9a-f]{64}", evidence_hash) is None
                    or evidence_hash != expected_evidence
                    or not isinstance(previous_evidence, dict)
                    or set(previous_evidence) != {"present", "value"}
                    or type(previous_evidence["present"]) is not bool
                    or (not previous_evidence["present"] and previous_evidence["value"] is not None)):
                raise ValueError("completed event conflicts with task: " + task_id)
    transitions = {
        ("pending", "claim"): "claimed",
        ("claimed", "started"): "doing",
        ("doing", "reviewed"): "review",
        ("doing", "blocked"): "blocked",
        ("blocked", "resumed"): "doing",
        ("review", "rejected"): "doing",
        ("review", "completed"): "done",
    }
    mutable_fields = {"blocked": ("block_reason", "reason"),
                      "resumed": ("resume_note", "note"),
                      "rejected": ("reason", "reason")}
    for task_id, task_events in history.items():
        state = "pending"
        last_values, previous_updates = {}, []
        for event in task_events:
            if event["type"] == "claim":
                action = "claim"
            elif event["type"] == "progress" and event["msg"] == "started":
                action = "started"
            else:
                try:
                    action = json.loads(event["msg"])["action"]
                except (KeyError, TypeError, ValueError) as error:
                    raise ValueError("invalid lifecycle transition for task: " + task_id) from error
            next_state = transitions.get((state, action))
            if next_state is None:
                raise ValueError("invalid lifecycle transition for task: " + task_id)
            if action in mutable_fields:
                field, message_key = mutable_fields[action]
                previous_updates.append((field, field in last_values, last_values.get(field)))
                last_values[field] = json.loads(event["msg"])[message_key]
            else:
                previous_updates.append(None)
            state = next_state
        if task_events and cards[task_id]["status"] != state:
            raise ValueError("task status does not match events: " + task_id)
        reconstructed = dict(cards[task_id])
        for event, previous_update in zip(reversed(task_events), reversed(previous_updates)):
            if event["type"] == "claim":
                action = "claim"
            elif event["type"] == "progress" and event["msg"] == "started":
                action = "started"
            else:
                action = json.loads(event["msg"])["action"]
            message = None
            if action not in ("claim", "started"):
                message = json.loads(event["msg"])
            if action == "completed":
                reconstructed.pop("evidence", None)
                previous = message["previous_evidence"]
                if previous["present"]:
                    reconstructed["evidence"] = previous["value"]
                reconstructed["status"] = "review"
            elif action == "rejected":
                reconstructed["status"] = "review"
            elif action == "resumed":
                reconstructed["status"] = "blocked"
            elif action == "blocked":
                reconstructed["status"] = "doing"
            elif action == "reviewed":
                reconstructed["status"] = "doing"
            elif action == "started":
                reconstructed["status"] = "claimed"
            elif action == "claim":
                reconstructed["status"] = "pending"
            else:
                raise ValueError("invalid lifecycle transition for task: " + task_id)
            if previous_update is not None:
                field, existed, value = previous_update
                if existed:
                    reconstructed[field] = value
                else:
                    reconstructed.pop(field, None)
            if message is not None:
                expected_source = hashlib.sha256(json.dumps(
                    reconstructed, sort_keys=True, separators=(",", ":"),
                    ensure_ascii=False).encode("utf-8")).hexdigest()
                if message.get("source_hash") != expected_source:
                    raise ValueError("source hash does not match task state: " + task_id)


def claim_task(root, task_id, session):
    """Claim a pending task only for its owner and after all dependencies are done."""
    if not isinstance(task_id, str) or re.fullmatch(r"[TG]-[0-9]{4}", task_id) is None:
        raise ValueError("task id must match T-0000 or G-0000")
    if not isinstance(session, str) or re.fullmatch(
            r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}", session) is None:
        raise ValueError("invalid session name")
    task_dir = root / ".agent" / "tasks"
    with project_lock(root / ".agent"):
        ensure_project_writable(root / ".agent")
        path = task_dir / (task_id + ".json")
        card = read_task_card(path)
        domains = load_domains(root)
        validate_session_domain(card["owner"], domains)
        validate_session_domain(session, domains)
        if card["status"] != "pending":
            raise ValueError("only pending tasks can be claimed")
        if card["owner"] != session:
            raise ValueError("only the task owner can claim it")
        ensure_task_execution_allowed(card, root)
        for dependency_id in card["deps"]:
            try:
                dependency = read_task_card(task_dir / (dependency_id + ".json"))
            except ValueError as error:
                raise ValueError("dependency is invalid or missing: " + dependency_id) from error
            if dependency["status"] != "done":
                raise ValueError("dependency is not done: " + dependency_id)
        events, head = load_blackboard_locked(root, pending_claim=(task_id, session))
        pending = [event for event in events if event["type"] == "claim"
                   and event["task"] == task_id]
        if pending and pending[-1] is events[-1]:
            last = pending[-1]
            if last["session"] != session or last["msg"] != "claim":
                raise ValueError("pending claim event conflicts with task state")
            if head != last["hash"]:
                sync_blackboard_locked(root, events, publish_head=True, original_head=head)
        else:
            timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            if events and datetime.fromisoformat(timestamp.replace("Z", "+00:00")) < datetime.fromisoformat(
                    events[-1]["ts"].replace("Z", "+00:00")):
                timestamp = events[-1]["ts"]
            event = {"ts": timestamp, "session": session, "type": "claim",
                     "task": task_id, "msg": "claim", "prev_hash": head}
            event["hash"] = blackboard_event_hash(event)
            append_blackboard_locked(root, event, events, head, domains)
        card["status"] = "claimed"
        atomic_write(path, json.dumps(card, ensure_ascii=False, indent=2) + "\n")
    return path


def start_task(root, task_id, session):
    """Move an owner's claimed task into doing under the project lock."""
    return transition_owned_task(root, task_id, session, "claimed", "doing", "started")


def review_task(root, task_id, session):
    """Submit an owner's doing task for review, without approving or completing it."""
    return transition_owned_task(root, task_id, session, "doing", "review", "reviewed")


def block_task(root, task_id, session, reason):
    """Block an owner's doing task and preserve the required reason."""
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("block reason must be nonempty")
    return transition_owned_task(root, task_id, session, "doing", "blocked", "blocked",
                                 extra={"block_reason": reason.strip()})


def resume_task(root, task_id, session, note):
    """Resume an owner's blocked task without resetting its persisted work."""
    if not isinstance(note, str) or not note.strip():
        raise ValueError("resume note must be nonempty")
    return transition_owned_task(root, task_id, session, "blocked", "doing", "resumed",
                                 extra={"resume_note": note.strip()})


def reject_task(root, task_id, session, reason):
    """Return an owner's review task to doing with a required rework reason."""
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("review rejection reason must be nonempty")
    return transition_owned_task(root, task_id, session, "review", "doing", "rejected",
                                 extra={"reason": reason.strip()})


def check_task_evidence(root, task_id, evidence):
    """Validate candidate evidence against stored predicates without completing work."""
    if not isinstance(task_id, str) or re.fullmatch(r"[TG]-[0-9]{4}", task_id) is None:
        raise ValueError("task id must match T-0000 or G-0000")
    with project_lock(root / ".agent", create=False):
        cards, _ = load_task_snapshot_locked(root)
        card = cards.get(task_id)
        if card is None:
            raise ValueError("task not found: " + task_id)
        validate_predicate_evidence(card["acceptance"], evidence)
        return len(card["acceptance"])


def done_task(root, task_id, session, evidence):
    """Record completion only when each acceptance criterion has passing evidence."""
    return transition_owned_task(root, task_id, session, "review", "done", "completed",
                                 extra={"evidence": evidence})


def transition_owned_task(root, task_id, session, source, target, action, extra=None):
    """Serialize an owner-checked transition used by task commands."""
    if not isinstance(task_id, str) or re.fullmatch(r"[TG]-[0-9]{4}", task_id) is None:
        raise ValueError("task id must match T-0000 or G-0000")
    if not isinstance(session, str) or re.fullmatch(
            r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}", session) is None:
        raise ValueError("invalid session name")
    task_dir = root / ".agent" / "tasks"
    with project_lock(root / ".agent"):
        ensure_project_writable(root / ".agent")
        path = task_dir / (task_id + ".json")
        card = read_task_card(path)
        domains = load_domains(root)
        validate_session_domain(card["owner"], domains)
        validate_session_domain(session, domains)
        if card["status"] != source:
            raise ValueError("only " + source + " tasks can be " + action)
        if card["owner"] != session:
            raise ValueError("only the task owner can perform this transition")
        event_type, event_message = ("progress", "started") if action == "started" else (None, None)
        if action in ("reviewed", "rejected"):
            source_digest = hashlib.sha256(json.dumps(
                card, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
            event_type = "review"
            detail = ({"reason": extra["reason"]} if action == "rejected" else {})
            event_message = json.dumps({"action": action, **detail, "source_hash": source_digest},
                                       sort_keys=True, separators=(",", ":"))
        if action in ("blocked", "resumed"):
            source_digest = hashlib.sha256(json.dumps(
                card, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
            event_type = "blocked" if action == "blocked" else "progress"
            detail = ({"reason": extra["block_reason"]} if action == "blocked"
                      else {"note": extra["resume_note"]})
            event_message = json.dumps({"action": action, **detail, "source_hash": source_digest},
                                       sort_keys=True, separators=(",", ":"))
        if action == "completed":
            source_digest = hashlib.sha256(json.dumps(
                card, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
            evidence_digest = hashlib.sha256(json.dumps(
                extra["evidence"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
            previous_evidence = {"present": "evidence" in card, "value": card.get("evidence")}
            event_type = "done"
            event_message = json.dumps({"action": action, "evidence_hash": evidence_digest,
                                        "previous_evidence": previous_evidence,
                                        "source_hash": source_digest},
                                       sort_keys=True, separators=(",", ":"))
        pending_transition = ((event_type, task_id, session, event_message)
                              if event_type else None)
        events, head = load_blackboard_locked(root, pending_transition=pending_transition)
        if target != "blocked":
            ensure_task_execution_allowed(card, root)
        candidate = dict(card)
        if extra:
            candidate.update(extra)
        candidate["status"] = target
        validate_task_card(candidate)
        if event_type:
            tail = events[-1] if events else None
            same_request_source = False
            if action in ("reviewed", "rejected", "blocked", "resumed", "completed") and tail is not None and tail["type"] == event_type:
                try:
                    saved = json.loads(tail["msg"])
                    same_request_source = (isinstance(saved, dict) and saved.get("action") == action
                                           and saved.get("source_hash") == source_digest)
                except ValueError:
                    pass
            # A done tail cannot precede another legal completion for this task.
            # Missing source metadata must not turn a failed retry into a new event.
            if (tail is not None and tail["task"] == task_id and tail["type"] == event_type
                    and (action == "completed" or same_request_source or tail["msg"] == event_message)):
                if tail["session"] != session or tail["msg"] != event_message:
                    raise ValueError("pending task transition conflicts with task state")
                if head != tail["hash"]:
                    sync_blackboard_locked(root, events, publish_head=True, original_head=head)
            else:
                timestamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                if events and datetime.fromisoformat(timestamp.replace("Z", "+00:00")) < datetime.fromisoformat(
                        events[-1]["ts"].replace("Z", "+00:00")):
                    timestamp = events[-1]["ts"]
                event = {"ts": timestamp, "session": session, "type": event_type,
                         "task": task_id, "msg": event_message, "prev_hash": head}
                event["hash"] = blackboard_event_hash(event)
                append_blackboard_locked(root, event, events, head, domains)
        card = candidate
        atomic_write(path, json.dumps(card, ensure_ascii=False, indent=2) + "\n")
    return path


def init_project(root):
    """Initialize the layout without replacing existing project data."""
    agent = root / ".agent"
    directories = (agent, agent / "tasks", agent / "reports")
    defaults = {
        agent / "spec.md": SPEC_TEXT,
        agent / "domains.json": '{"domains": []}\n',
        agent / "sessions.json": '{"sessions": {}}\n',
        agent / "blackboard.jsonl": "",
        agent / "blackboard.head": GENESIS_HASH + "\n",
        agent / "authorization.json": DEFAULT_AUTHORIZATION,
        agent / "control.json": DEFAULT_CONTROL,
        agent / "exceptions.json": '{"exceptions": []}\n',
        agent / ".agentspec.lock": "",
        root / "AGENTS.md": ENTRY_REFERENCE,
        root / "CLAUDE.md": ENTRY_REFERENCE,
    }
    # Check all known paths before writing so ordinary conflicts leave no layout.
    for path in directories:
        if path.exists() and not path.is_dir():
            raise ValueError(f"directory required: {path.relative_to(root)}")
    for path in defaults:
        if path.exists() and not path.is_file():
            raise ValueError(f"file required: {path.relative_to(root)}")
    if agent.is_dir() and not agent.is_symlink():
        ensure_project_writable(agent)
    for path in directories:
        path.mkdir(parents=True, exist_ok=True)
    for path, content in defaults.items():
        if not path.exists():
            atomic_write(path, content)
    for filename in ("AGENTS.md", "CLAUDE.md"):
        path = root / filename
        content = path.read_text(encoding="utf-8")
        if ".agent/spec.md" not in content:
            separator = "\n" if content and not content.endswith("\n") else ""
            atomic_write(path, content + separator + ENTRY_REFERENCE)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="initialize .agent and agent entry files")
    doctor = commands.add_parser(
        "doctor", help="check platform prerequisites for project locks and safe metadata reads")
    doctor.add_argument("--json", action="store_true", help="output successful platform capability checks as JSON")
    project_check = commands.add_parser(
        "check", help="validate sessions, tasks, dependencies, events and entry files")
    project_check.add_argument("--json", action="store_true", help="output validated snapshot counts as JSON")
    commands.add_parser("report", help="generate a progress report from tasks and blackboard")
    watchdog = commands.add_parser("watchdog", help="record stalled/repeated-failure diagnoses and report")
    watchdog.add_argument("--stalled-after", type=int, default=300, help="progress timeout in seconds")
    watchdog.add_argument("--failure-limit", type=int, default=3, help="consecutive failure threshold")
    blackboard = commands.add_parser("blackboard", help="validate event history")
    board_commands = blackboard.add_subparsers(dest="blackboard_command", required=True)
    board_commands.add_parser("check", help="check event schemas, hash chain and head")
    session = commands.add_parser("session", help="manage session registrations")
    session_commands = session.add_subparsers(dest="session_command", required=True)
    session_commands.add_parser("check", help="validate session records and parent hierarchy")
    registration = session_commands.add_parser("register", help="register a unique session")
    registration.add_argument("name")
    registration.add_argument("--parent")
    registration.add_argument("--goal", required=True)
    registration.add_argument("--dir", required=True)
    automation = commands.add_parser("automation", help="stop or release project task writes")
    automation_commands = automation.add_subparsers(dest="automation_command", required=True)
    stop = automation_commands.add_parser("stop", help="stop task writes without mutating task cards")
    stop.add_argument("--reason", required=True)
    automation_commands.add_parser("release", help="re-enable project task writes")
    exception = commands.add_parser("exception", help="register and check exception metadata")
    exception_commands = exception.add_subparsers(dest="exception_command", required=True)
    exception_register = exception_commands.add_parser("register", help="record an approved exception")
    exception_register.add_argument("--reason", required=True)
    exception_register.add_argument("--approved-by", required=True)
    exception_register.add_argument("--expires-on", required=True)
    exception_commands.add_parser("check", help="fail when any registered exception has expired")
    task = commands.add_parser("task", help="manage task cards")
    task_commands = task.add_subparsers(dest="task_command", required=True)
    task_commands.add_parser("check", help="validate all task schemas and parent levels")
    create = task_commands.add_parser("create", allow_abbrev=False,
                                      help="validate and create a task card")
    create.add_argument("id")
    create.add_argument("title")
    create.add_argument("--level", required=True, type=int, choices=(0, 1, 2))
    create.add_argument("--domain", required=True)
    create.add_argument("--owner", required=True)
    create.add_argument("--parent")
    create.add_argument("--auth", required=True, help="JSON authorization basis metadata")
    create.add_argument("--dep", dest="deps", action="append", default=[])
    create.add_argument("--acceptance-predicate", action="append", required=True,
                        help="S1 JSON predicate with cmd, expect_exit and expect_contains")
    claim = task_commands.add_parser("claim", help="claim an owned task after dependencies finish")
    claim.add_argument("id")
    claim.add_argument("--session", required=True)
    start = task_commands.add_parser("start", help="start an owned claimed task")
    start.add_argument("id")
    start.add_argument("--session", required=True)
    review = task_commands.add_parser("review", help="submit an owned doing task for review")
    review.add_argument("id")
    review.add_argument("--session", required=True)
    block = task_commands.add_parser("block", aliases=["pause"],
                                     help="block or pause an owned doing task with a reason")
    block.add_argument("id")
    block.add_argument("--session", required=True)
    block.add_argument("--reason", required=True)
    resume = task_commands.add_parser("resume", help="resume an owned blocked task")
    resume.add_argument("id")
    resume.add_argument("--session", required=True)
    resume.add_argument("--note", required=True, help="recovery context; completed work is retained")
    reject = task_commands.add_parser("reject", help="return an owned review task for rework")
    reject.add_argument("id")
    reject.add_argument("--session", required=True)
    reject.add_argument("--reason", required=True)
    done = task_commands.add_parser("done", help="complete an owned review task with passing evidence")
    done.add_argument("id")
    done.add_argument("--session", required=True)
    done.add_argument("--evidence", action="append", required=True,
                      help="S1 JSON evidence with cmd, exit and output_tail; legacy cards use their old format")
    evidence_check = task_commands.add_parser(
        "evidence-check", help="check candidate evidence against stored predicates without executing commands")
    evidence_check.add_argument("id")
    evidence_check.add_argument("--evidence", action="append", required=True,
                                help="S1 JSON evidence with cmd, exit and output_tail")
    evidence_check.add_argument("--json", action="store_true",
                                help="output task ID and validated command count as JSON")
    assess = commands.add_parser(
        "assess", help="evaluate trusted caller-supplied facts without executing work",
        description="Evaluate facts supplied by a trusted caller, not a trigger payload. "
                    "Exit 0: accept; 3: reject or observe. No files are written.")
    assess.add_argument("--trigger-kind", help="trigger kind to match against project rules")
    assess.add_argument("--json", action="store_true", help="output a JSON decision")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            init_project(Path.cwd())
            print("Initialized .agent layout.")
        elif args.command == "doctor":
            check_platform_prerequisites()
            if args.json:
                print(json.dumps({"platform": os.name, "prerequisites_available": True}))
            else:
                print("Doctor check passed (platform prerequisites available)")
        elif args.command == "report":
            print(generate_progress_report(Path.cwd()), end="")
        elif args.command == "watchdog":
            print(run_watchdog(Path.cwd(), stalled_after=args.stalled_after,
                               failure_limit=args.failure_limit), end="")
        elif args.command == "check":
            counts = check_project_snapshot(Path.cwd())
            if args.json:
                print(json.dumps(counts))
            else:
                print("Project check passed (" + str(counts["session_count"]) + " sessions, "
                      + str(counts["task_count"]) + " cards, "
                      + str(counts["blackboard_event_count"]) + " events)")
        elif args.command == "blackboard" and args.blackboard_command == "check":
            count = check_blackboard(Path.cwd())
            print("Blackboard check passed (" + str(count) + " events)")
        elif args.command == "session" and args.session_command == "check":
            count = check_sessions(Path.cwd())
            print("Session check passed (" + str(count) + " sessions)")
        elif args.command == "session" and args.session_command == "register":
            register_session(Path.cwd(), args.name, args.parent, args.goal, args.dir)
            print("Registered session " + args.name)
        elif args.command == "automation" and args.automation_command == "stop":
            path = set_project_stopped(Path.cwd(), True, args.reason)
            print("Project stopped; task cards and blackboard unchanged")
        elif args.command == "automation" and args.automation_command == "release":
            path = set_project_stopped(Path.cwd(), False)
            print("Project released; task cards and blackboard unchanged")
        elif args.command == "exception" and args.exception_command == "register":
            record = {"reason": args.reason, "approved_by": args.approved_by,
                      "expires_on": args.expires_on}
            path = register_exception(Path.cwd(), record)
            print("Registered exception in " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "exception" and args.exception_command == "check":
            count = check_exceptions(Path.cwd())
            print("Exception check passed (" + str(count) + " records)")
        elif args.command == "assess":
            mode, decision = assess_trigger(Path.cwd(), args.trigger_kind)
            allowed = decision == "accept"
            if args.json:
                print(json.dumps({"mode": mode, "decision": decision,
                                  "execution_allowed": allowed}))
            else:
                print(decision)
            return 0 if allowed else 3
        elif args.command == "task" and args.task_command == "check":
            count = check_task_hierarchy(Path.cwd())
            print("Task check passed (" + str(count) + " cards)")
        elif args.command == "task" and args.task_command == "create":
            predicates = [json.loads(item, object_pairs_hook=unique_authorization_fields)
                          for item in args.acceptance_predicate]
            validate_acceptance_predicates(predicates)
            card = {"id": args.id, "title": args.title, "level": args.level,
                    "domain": args.domain, "owner": args.owner,
                    "parent": args.parent, "deps": args.deps, "status": "pending",
                    "acceptance": predicates,
                    "auth": json.loads(args.auth, object_pairs_hook=unique_authorization_fields),
                    "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
            path = create_task_card(Path.cwd(), card)
            print("Created " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "claim":
            path = claim_task(Path.cwd(), args.id, args.session)
            print("Claimed " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "start":
            path = start_task(Path.cwd(), args.id, args.session)
            print("Started " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "review":
            path = review_task(Path.cwd(), args.id, args.session)
            print("Submitted for review " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command in ("block", "pause"):
            path = block_task(Path.cwd(), args.id, args.session, args.reason)
            print("Blocked " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "resume":
            path = resume_task(Path.cwd(), args.id, args.session, args.note)
            print("Resumed " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "reject":
            path = reject_task(Path.cwd(), args.id, args.session, args.reason)
            print("Returned for rework " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "evidence-check":
            evidence = [json.loads(item, object_pairs_hook=unique_authorization_fields)
                        for item in args.evidence]
            count = check_task_evidence(Path.cwd(), args.id, evidence)
            if args.json:
                print(json.dumps({"task_id": args.id, "command_count": count}))
            else:
                print("Evidence check passed (" + str(count) + " commands)")
        elif args.command == "task" and args.task_command == "done":
            evidence = [json.loads(item, object_pairs_hook=unique_authorization_fields)
                        for item in args.evidence]
            path = done_task(Path.cwd(), args.id, args.session, evidence)
            print("Completed " + path.relative_to(Path.cwd()).as_posix())
    except (OSError, ValueError, UnicodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
