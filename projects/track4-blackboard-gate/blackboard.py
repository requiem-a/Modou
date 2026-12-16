"""Append-only JSONL events. prev_hash is SHA-256 of the preceding raw line.

The first event uses 64 zeroes. Every line includes its terminating newline.
Cooperating readers/writers share a persistent sibling .lock file.
"""

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import re
import threading
from contextlib import contextmanager


GENESIS = "0" * 64
SESSION = re.compile(r"(?:主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2})")
TASK = re.compile(r"T-\d{4}")
TYPES = frozenset({"register", "claim", "progress", "test", "review",
                   "done", "blocked", "handoff", "note"})
REQUIRED = frozenset({"ts", "session", "type", "task", "msg"})


class BlackboardError(ValueError):
    """Invalid event or damaged event log."""


_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _thread_lock(path):
    key = str(Path(path).resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


@contextmanager
def _exclusive_log_lock(path):
    """Serialize cooperating readers/writers across threads and processes."""
    path = Path(path).resolve()
    thread_lock = _thread_lock(path)
    with thread_lock:
        lock_path = path.with_name(path.name + ".lock")
        with lock_path.open("a+b") as lock_file:
            if os.name == "nt":
                import msvcrt
                lock_file.seek(0, os.SEEK_END)
                if lock_file.tell() == 0:
                    lock_file.write(b"\0")
                    lock_file.flush()
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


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
    try:
        timestamp = datetime.fromisoformat(event["ts"].replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise BlackboardError("ts must be an ISO timestamp") from exc
    if timestamp.tzinfo is None:
        raise BlackboardError("ts must include a timezone")
    return timestamp


def _read(path):
    events, previous, last_ts = [], GENESIS, None
    path = Path(path)
    if not path.exists():
        return events, previous, last_ts
    with path.open("rb") as stream:
        for number, raw in enumerate(stream, 1):
            try:
                if not raw.endswith(b"\n"):
                    raise BlackboardError("incomplete line")
                event = json.loads(raw)
                timestamp = validate_event(event)
                if event.get("prev_hash") != previous:
                    raise BlackboardError("prev_hash mismatch")
                if last_ts is not None and timestamp < last_ts:
                    raise BlackboardError("timestamp moved backwards")
            except (ValueError, UnicodeError) as exc:
                raise BlackboardError(f"line {number}: {exc}") from exc
            events.append(event)
            previous = hashlib.sha256(raw).hexdigest()
            last_ts = timestamp
    return events, previous, last_ts


def read_events(path):
    """Read all events, refusing schema, timestamp, and hash-chain errors."""
    if not Path(path).exists():
        return []
    with _exclusive_log_lock(path):
        return _read(path)[0]


_ANY_TASK = object()


def query_events(path, *, session=None, task=_ANY_TASK):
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
    return [event for event in read_events(path)
            if (session is None or event["session"] == session)
            and (task is _ANY_TASK or event["task"] == task)]


def append_event(path, event):
    """Validate the entire log and candidate before appending one event."""
    timestamp = validate_event(event)
    with _exclusive_log_lock(path):
        _, previous, last_ts = _read(path)
        if last_ts is not None and timestamp < last_ts:
            raise BlackboardError("timestamp moved backwards")
        if "prev_hash" in event and event["prev_hash"] != previous:
            raise BlackboardError("prev_hash mismatch")
        stored = dict(event, prev_hash=previous)
        try:
            raw = (json.dumps(stored, ensure_ascii=False, sort_keys=True,
                              allow_nan=False) + "\n").encode("utf-8")
        except (TypeError, ValueError, UnicodeError) as exc:
            raise BlackboardError("event is not serializable JSON") from exc
        with Path(path).open("ab") as stream:
            stream.write(raw)
    return stored
