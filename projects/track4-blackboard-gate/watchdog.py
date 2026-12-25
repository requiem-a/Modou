"""Watchdog decisions over validated blackboard events."""

from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path

from blackboard import read_events, validate_event
from metrics import summarize_attention


_TERMINAL = frozenset({"done", "blocked", "handoff"})


def observe_blackboard(path, *, now, timeout_seconds, exit_code_of, failure_limit=3,
                      lock_timeout=None):
    """Inspect one validated log snapshot without sending messages or actions.

    Missing/damaged logs raise instead of being reported as healthy. The two
    detectors share the same snapshot. Counts refer to current decisions, not
    historical notification totals; callers persist any polling dedup state.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError("observation requires an existing blackboard file")
    events = read_events(path, lock_timeout=lock_timeout)
    stalled = find_stalled(events, now=now, timeout_seconds=timeout_seconds)
    failures = find_repeated_failures(events, exit_code_of=exit_code_of,
                                      failure_limit=failure_limit)
    decisions = stalled + failures
    return {"observed_at": now.isoformat(), "event_count": len(events),
            "decisions": decisions, "attention": summarize_attention(decisions)}


def find_stalled(events, *, now, timeout_seconds):
    """Return active session/task pairs with no progress past the timeout.

    Supply events from blackboard.read_events for hash-chain verification.
    A claim starts the timer; progress refreshes it. Test/note events do not
    refresh it. Terminal states persist until a new claim or progress.
    The timeout is strict: idle time equal to the threshold is not stalled.
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        raise ValueError("timeout_seconds must be a positive number")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be a positive number")
    try:
        timedelta(seconds=timeout_seconds)  # Validate the supported duration range.
    except (ValueError, OverflowError) as exc:
        raise ValueError("timeout_seconds must be finite and representable") from exc
    timeout_microseconds = Fraction(str(timeout_seconds)) * 1_000_000
    active, previous = {}, None
    for event in events:
        timestamp = validate_event(event)
        if previous is not None and timestamp < previous:
            raise ValueError("events must be in chronological order")
        if timestamp > now:
            raise ValueError("event timestamp is later than now")
        previous = timestamp
        key = (event["session"], event["task"])
        if event["type"] in {"claim", "progress"}:
            active[key] = timestamp
        elif event["type"] in _TERMINAL:
            active.pop(key, None)

    stalled = []
    for (session, task), last_activity in active.items():
        idle = now - last_activity
        idle_microseconds = ((idle.days * 86400 + idle.seconds) * 1_000_000 +
                             idle.microseconds)
        if idle_microseconds > timeout_microseconds:
            stalled.append({"session": session, "task": task,
                            "reason": "no_progress",
                            "last_activity_at": last_activity.isoformat(),
                            "idle_seconds": idle.total_seconds()})
    return stalled


def find_repeated_failures(events, *, exit_code_of, failure_limit=3):
    """Report current consecutive test failures per session/task pair.

    Supply events from blackboard.read_events. The caller adapts its test
    result format via exit_code_of(event), which must return an integer.
    A successful test, done, or handoff clears the streak. Progress, claim,
    and blocked do not clear it. Reaching failure_limit requests escalation.
    This function only returns decisions; callers handle actions and dedup.
    """
    if type(failure_limit) is not int or failure_limit <= 0:
        raise ValueError("failure_limit must be a positive integer")
    if not callable(exit_code_of):
        raise ValueError("exit_code_of must be callable")
    streaks, previous = {}, None
    for event in events:
        timestamp = validate_event(event)
        if previous is not None and timestamp < previous:
            raise ValueError("events must be in chronological order")
        previous = timestamp
        key = (event["session"], event["task"])
        if event["type"] in {"done", "handoff"}:
            streaks.pop(key, None)
        elif event["type"] == "test":
            code = exit_code_of(event)
            if type(code) is not int:
                raise ValueError("test exit code must be an integer")
            if code == 0:
                streaks.pop(key, None)
            else:
                count = streaks.get(key, (0, None))[0] + 1
                streaks[key] = (count, timestamp)
    return [{"session": session, "task": task,
             "reason": "repeated_failures", "action": "escalate",
             "failure_count": count, "last_failure_at": timestamp.isoformat()}
            for (session, task), (count, timestamp) in streaks.items()
            if count >= failure_limit]
