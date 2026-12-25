"""Append-only JSONL events with canonical event hashes and a sibling head.

prev_hash references the preceding event hash; the first uses 64 zeroes.
Head publication failures propagate and inconsistent snapshots are rejected.
Cooperating readers/writers share a persistent sibling .lock file.
"""

import hashlib
import errno
import json
import math
import os
from datetime import datetime
from pathlib import Path
import re
import tempfile
import threading
import time
from contextlib import contextmanager


GENESIS = "0" * 64
SESSION = re.compile(r"(?:主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2})")
TASK = re.compile(r"T-\d{4}")
TYPES = frozenset({"register", "claim", "progress", "test", "review",
                   "done", "blocked", "handoff", "note", "trigger",
                   "assess", "decision", "deliver", "followup"})
REQUIRED = frozenset({"ts", "session", "type", "task", "msg"})


class BlackboardError(ValueError):
    """Invalid event or damaged event log."""


_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _thread_lock(path):
    key = str(Path(path).resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _validate_timeout(value):
    if value is not None and (type(value) not in (int, float) or
                              value < 0 or value > threading.TIMEOUT_MAX or
                              not math.isfinite(value)):
        raise ValueError("lock_timeout must be None or a finite nonnegative duration")


def _acquire_file_lock(acquire, deadline):
    while True:
        try:
            acquire()
            return
        except OSError as exc:
            if deadline is None or exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("blackboard lock wait timed out") from exc
            time.sleep(min(0.01, remaining))


@contextmanager
def _exclusive_log_lock(path, lock_timeout=None):
    """Serialize cooperating readers/writers across threads and processes."""
    path = Path(path).resolve()
    _validate_timeout(lock_timeout)
    deadline = None if lock_timeout is None else time.monotonic() + lock_timeout
    thread_lock = _thread_lock(path)
    acquired = (thread_lock.acquire() if deadline is None else
                thread_lock.acquire(timeout=max(0, deadline - time.monotonic())))
    if not acquired:
        raise TimeoutError("blackboard thread lock wait timed out")
    try:
        lock_path = path.with_name(path.name + ".lock")
        with lock_path.open("a+b") as lock_file:
            if os.name == "nt":
                import msvcrt
                lock_file.seek(0, os.SEEK_END)
                if lock_file.tell() == 0:
                    lock_file.write(b"\0")
                    lock_file.flush()
                lock_file.seek(0)
                mode = msvcrt.LK_LOCK if deadline is None else msvcrt.LK_NBLCK
                _acquire_file_lock(lambda: msvcrt.locking(lock_file.fileno(), mode, 1), deadline)
                try:
                    yield
                finally:
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                mode = fcntl.LOCK_EX if deadline is None else fcntl.LOCK_EX | fcntl.LOCK_NB
                _acquire_file_lock(lambda: fcntl.flock(lock_file.fileno(), mode), deadline)
                try:
                    yield
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    finally:
        thread_lock.release()


def validate_event(event):
    """Validate shared event fields and return an aware timestamp."""
    if not isinstance(event, dict) or not REQUIRED <= event.keys():
        raise BlackboardError("event must contain ts, session, type, task, msg")
    if not isinstance(event["session"], str) or not SESSION.fullmatch(event["session"]):
        raise BlackboardError("invalid session name")
    if not isinstance(event["type"], str) or event["type"] not in TYPES:
        raise BlackboardError("invalid event type")
    task = event["task"]
    if task is not None and (not isinstance(task, str) or not TASK.fullmatch(task)):
        raise BlackboardError("invalid task id")
    if not isinstance(event["msg"], str):
        raise BlackboardError("msg must be a string")
    if event["type"] == "decision":
        _decision_payload(event)
    try:
        timestamp = datetime.fromisoformat(event["ts"].replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise BlackboardError("ts must be an ISO timestamp") from exc
    if timestamp.tzinfo is None:
        raise BlackboardError("ts must include a timezone")
    return timestamp


def canonical_event_hash(event):
    """Hash a canonical event payload, excluding its derived hash field."""
    if not isinstance(event, dict):
        raise BlackboardError("event must be an object")
    payload = dict(event)
    payload.pop("hash", None)
    pending, visited = [payload], set()
    while pending:
        value = pending.pop()
        if not isinstance(value, (dict, list, tuple)) or id(value) in visited:
            continue
        visited.add(id(value))
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                raise BlackboardError("JSON object keys must be strings")
            pending.extend(value.values())
        else:
            pending.extend(value)
    try:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise BlackboardError("event is not serializable canonical JSON") from exc
    return hashlib.sha256(canonical).hexdigest()


def _head_path(path):
    path = Path(path)
    head = (path.with_name("blackboard.head") if path.name == "blackboard.jsonl"
            else path.with_suffix(".head"))
    if head == path:
        raise BlackboardError("blackboard log path collides with its head file")
    return head


def _write_head(path, digest):
    """Atomically replace the sibling head after an event line is appended."""
    head = _head_path(path)
    fd, pending = tempfile.mkstemp(prefix=f".{head.name}.", suffix=".pending",
                                   dir=head.parent)
    with os.fdopen(fd, "wb") as stream:
        stream.write((digest + "\n").encode("ascii"))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(pending, head)


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BlackboardError("duplicate JSON key")
        result[key] = value
    return result


def _decision_payload(event):
    try:
        payload = json.loads(event["msg"], object_pairs_hook=_unique_json_object)
    except (ValueError, RecursionError) as exc:
        raise BlackboardError("decision msg must be a JSON object") from exc
    required = {"decision_id", "question", "ruling", "supersedes"}
    if (not isinstance(payload, dict) or not required <= payload.keys() or
            payload.keys() - required - {"evidence_ref"}):
        raise BlackboardError("invalid decision payload fields")
    identifier, target = payload["decision_id"], payload["supersedes"]
    if not isinstance(identifier, str) or not re.fullmatch(r"D-[0-9]{4}", identifier):
        raise BlackboardError("invalid decision_id")
    if target is not None and (not isinstance(target, str) or
                               not re.fullmatch(r"D-[0-9]{4}", target)):
        raise BlackboardError("invalid supersedes")
    if (not isinstance(payload["question"], str) or not isinstance(payload["ruling"], str) or
            ("evidence_ref" in payload and not isinstance(payload["evidence_ref"], str))):
        raise BlackboardError("decision text fields must be strings")
    return payload


def _check_decision_link(event, decisions):
    if event["type"] != "decision":
        return
    payload = _decision_payload(event)
    identifier, target = payload["decision_id"], payload["supersedes"]
    known = decisions.setdefault(event["task"], {})
    if target == identifier:
        raise BlackboardError("decision cannot supersede itself")
    if target is not None and target not in known:
        raise BlackboardError("supersedes requires an existing decision in the same task")
    seen, cursor = {identifier}, target
    while cursor is not None:
        if cursor in seen:
            raise BlackboardError("decision supersede cycle")
        seen.add(cursor)
        cursor = known.get(cursor)
    known[identifier] = target


def _read(path):
    events, previous, last_ts = [], GENESIS, None
    decisions = {}
    path = Path(path)
    head_path = _head_path(path)
    if not path.exists():
        if head_path.exists():
            raise BlackboardError("blackboard head exists without event log")
        return events, previous, last_ts
    with path.open("rb") as stream:
        for number, raw in enumerate(stream, 1):
            try:
                if not raw.endswith(b"\n"):
                    raise BlackboardError("incomplete line")
                event = json.loads(raw.decode("utf-8"),
                                   object_pairs_hook=_unique_json_object)
                timestamp = validate_event(event)
                if event.get("prev_hash") != previous:
                    raise BlackboardError("prev_hash mismatch")
                digest = event.get("hash")
                if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise BlackboardError("invalid event hash")
                if digest != canonical_event_hash(event):
                    raise BlackboardError("event hash mismatch")
                if last_ts is not None and timestamp < last_ts:
                    raise BlackboardError("timestamp moved backwards")
                _check_decision_link(event, decisions)
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise BlackboardError(f"line {number}: {exc}") from exc
            events.append(event)
            previous = digest
            last_ts = timestamp
    if not events:
        if head_path.exists():
            raise BlackboardError("blackboard head exists without events")
    else:
        try:
            recorded_head = head_path.read_bytes()
        except OSError as exc:
            raise BlackboardError("blackboard head is missing or unreadable") from exc
        if recorded_head != (previous + "\n").encode("ascii"):
            raise BlackboardError("blackboard head mismatch")
    return events, previous, last_ts


def read_events(path, *, lock_timeout=None):
    """Read all events, refusing schema, timestamp, and hash-chain errors."""
    _validate_timeout(lock_timeout)
    path = Path(path)
    head_path = _head_path(path)
    if not path.exists():
        if head_path.exists():
            raise BlackboardError("blackboard head exists without event log")
        return []
    with _exclusive_log_lock(path, lock_timeout):
        return _read(path)[0]


_ANY_TASK = object()


def query_events(path, *, session=None, task=_ANY_TASK, lock_timeout=None):
    """Validate the entire log, then filter events in their original order.

    Omitting task selects all tasks; explicitly passing None selects events
    without a task. Session and task filters combine with AND.
    """
    if session is not None and (
            not isinstance(session, str) or not SESSION.fullmatch(session)):
        raise BlackboardError("invalid session filter")
    if task is not _ANY_TASK and task is not None and (
            not isinstance(task, str) or not TASK.fullmatch(task)):
        raise BlackboardError("invalid task filter")
    return [event for event in read_events(path, lock_timeout=lock_timeout)
            if (session is None or event["session"] == session)
            and (task is _ANY_TASK or event["task"] == task)]


def append_event(path, event, *, lock_timeout=None):
    """Validate the entire log and candidate before appending one event."""
    timestamp = validate_event(event)
    _head_path(path)
    with _exclusive_log_lock(path, lock_timeout):
        history, previous, last_ts = _read(path)
        decisions = {}
        for prior in history:
            _check_decision_link(prior, decisions)
        _check_decision_link(event, decisions)
        if last_ts is not None and timestamp < last_ts:
            raise BlackboardError("timestamp moved backwards")
        if "prev_hash" in event and event["prev_hash"] != previous:
            raise BlackboardError("prev_hash mismatch")
        stored = dict(event, prev_hash=previous)
        supplied_hash = stored.pop("hash", None)
        digest = canonical_event_hash(stored)
        if "hash" in event and supplied_hash != digest:
            raise BlackboardError("supplied event hash mismatch")
        stored["hash"] = digest
        try:
            raw = (json.dumps(stored, ensure_ascii=False, sort_keys=True,
                              allow_nan=False) + "\n").encode("utf-8")
        except (TypeError, ValueError, UnicodeError) as exc:
            raise BlackboardError("event is not serializable JSON") from exc
        with Path(path).open("ab") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        _write_head(path, digest)
    return stored
