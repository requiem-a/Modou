"""Derived observability metrics; counts describe decisions, not notifications."""

import math
from datetime import datetime
from html import escape
import os
from pathlib import Path
from uuid import uuid4

from blackboard import read_events, validate_event


def _counts():
    return {"unique_decisions": 0, "no_progress_decisions": 0,
            "escalation_decisions": 0}


def summarize_attention(decisions):
    """Count distinct Watchdog observations globally and per session.

    Stalls deduplicate by session/task/last_activity_at. Failure escalations
    deduplicate by session/task/last_failure_at/failure_count. Equivalent
    timezone offsets identify the same instant; changing stall idle_seconds
    does not create a new observation. This is not a count of sent messages,
    human interventions, or failure episodes. Input order is not significant.
    """
    totals, by_session, seen = _counts(), {}, set()
    for decision in decisions:
        if not isinstance(decision, dict):
            raise ValueError("decision must be an object")
        reason = decision.get("reason")
        if reason == "no_progress":
            field, count, metric = "last_activity_at", None, "no_progress_decisions"
            idle = decision.get("idle_seconds")
            try:
                valid_idle = (type(idle) in (int, float) and
                              idle > 0 and math.isfinite(idle))
            except OverflowError:
                valid_idle = False
            if not valid_idle:
                raise ValueError("idle_seconds must be finite and positive")
        elif reason == "repeated_failures":
            field, metric = "last_failure_at", "escalation_decisions"
            count = decision.get("failure_count")
            if type(count) is not int or count <= 0 or decision.get("action") != "escalate":
                raise ValueError("failure decision requires a count and escalation action")
        else:
            raise ValueError("unsupported decision reason")
        session, task = decision.get("session"), decision.get("task")
        if "task" not in decision:
            raise ValueError("decision must contain task")
        timestamp = validate_event({"ts": decision.get(field), "session": session,
                                    "task": task, "type": "note", "msg": ""})
        key = (session, task, reason, timestamp, count)
        if key in seen:
            continue
        seen.add(key)
        counts = by_session.setdefault(session, _counts())
        for target in (totals, counts):
            target["unique_decisions"] += 1
            target[metric] += 1
    return dict(totals, by_session=dict(sorted(by_session.items())))


def summarize_blackboard(events, *, now, test_result_of=None):
    """Derive session activity, test pass rate, and blocked duration.

    Supply events from blackboard.read_events, in log order. The contract does
    not define a test result field, so test_result_of(event) may return True,
    False, or None (unknown). A blocked interval ends on claim/progress/done/
    handoff; open intervals accrue through ``now``. Duplicate blocked events
    do not reset the start. This report intentionally does not guess tool-call
    counts from free-form messages.
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    if test_result_of is not None and not callable(test_result_of):
        raise ValueError("test_result_of must be callable")
    sessions, blocked, previous = {}, {}, None
    task_activity = {}
    lifecycle = {"register": "pending", "claim": "claimed", "progress": "doing",
                 "review": "review", "blocked": "blocked", "done": "done",
                 "handoff": "handed_off"}
    for event in events:
        timestamp = validate_event(event)
        if previous is not None and timestamp < previous:
            raise ValueError("events must be in chronological order")
        if timestamp > now:
            raise ValueError("event timestamp is later than now")
        previous = timestamp
        session, task, kind = event["session"], event["task"], event["type"]
        stats = sessions.setdefault(session, {"events": 0, "event_types": {},
                                                "test_events": 0, "test_results": 0,
                                                "tests_passed": 0, "blocked_seconds": 0.0})
        stats["events"] += 1
        stats["event_types"][kind] = stats["event_types"].get(kind, 0) + 1
        key = (session, task)
        if task is not None:
            activity = task_activity.setdefault(key, {"events": 0, "status": None,
                                                       "last_event_at": None,
                                                       "last_event_type": None})
            activity["events"] += 1
            activity["last_event_at"] = timestamp.isoformat()
            activity["last_event_type"] = kind
            if kind in lifecycle:
                activity["status"] = lifecycle[kind]
        if kind == "test":
            stats["test_events"] += 1
            if test_result_of is not None:
                result = test_result_of(event)
                if result is not None:
                    if type(result) is not bool:
                        raise ValueError("test result adapter must return bool or None")
                    stats["test_results"] += 1
                    stats["tests_passed"] += int(result)
        if kind == "blocked":
            blocked.setdefault(key, timestamp)
        elif kind in {"claim", "progress", "done", "handoff"} and key in blocked:
            stats["blocked_seconds"] += (timestamp - blocked.pop(key)).total_seconds()

    for (session, _task), start in blocked.items():
        sessions[session]["blocked_seconds"] += (now - start).total_seconds()
    totals = {"events": 0, "test_events": 0, "test_results": 0,
              "tests_passed": 0, "blocked_seconds": 0.0}
    for stats in sessions.values():
        for field in totals:
            totals[field] += stats[field]
        stats["test_pass_rate"] = (stats["tests_passed"] / stats["test_results"]
                                   if stats["test_results"] else None)
        stats["event_types"] = dict(sorted(stats["event_types"].items()))
    totals["test_pass_rate"] = (totals["tests_passed"] / totals["test_results"]
                                if totals["test_results"] else None)
    tasks = [{"session": session, "task": task, **stats}
             for (session, task), stats in sorted(task_activity.items())]
    return dict(totals, sessions=dict(sorted(sessions.items())), tasks=tasks)


def render_markdown(report, *, provenance="unspecified"):
    """Render derived blackboard metrics; the report carries all numbers."""
    def rate(value):
        return "n/a" if value is None else f"{value:.1%}"

    def literal_text(value):
        value = escape(value, quote=False)
        return "".join(f"&#{ord(char)};" if char in "\\|`*_[]!~\r\n" else char
                       for char in value)

    lines = ["# Agent run report", "", f"Source: {literal_text(provenance)}", "",
             f"Events: {report['events']}  |  Test pass rate: {rate(report['test_pass_rate'])}  |  "
             f"Blocked: {report['blocked_seconds']:.1f}s", "",
             "| Session | Events | Test pass rate | Blocked |",
             "| --- | ---: | ---: | ---: |"]
    for session, stats in report["sessions"].items():
        lines.append(f"| {literal_text(session)} | {stats['events']} | {rate(stats['test_pass_rate'])} | "
                     f"{stats['blocked_seconds']:.1f}s |")
    lines.extend(["", "## Task progress", "",
                  "| Session | Task | Observed status | Last event | Events |",
                  "| --- | --- | --- | --- | ---: |"])
    for task in report["tasks"]:
        lines.append(f"| {literal_text(task['session'])} | {task['task']} | "
                     f"{task['status'] or 'unknown'} | {task['last_event_type']} | {task['events']} |")
    return "\n".join(lines)


def render_html(report, *, provenance="unspecified"):
    """Return a standalone static HTML document from summarize_blackboard.

    Every dynamic cell is escaped as text, including session names, whose
    allowed domain characters may contain HTML syntax. No scripts or external
    resources are included. Rendering neither writes files nor changes data.
    """
    def cells(stats):
        rate = stats["test_pass_rate"]
        return (stats["events"], "n/a" if rate is None else f"{rate:.1%}",
                f"{stats['blocked_seconds']:.1f}s")

    def row(values):
        return "<tr>" + "".join(f"<td>{escape(str(value), quote=True)}</td>"
                                  for value in values) + "</tr>"

    lines = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             "<title>Agent run report</title></head><body>",
             "<h1>Agent run report</h1>",
             f"<p>Source: {escape(str(provenance), quote=True)}</p>",
             "<table><caption>Blackboard event metrics</caption>",
             '<thead><tr><th scope="col">Session</th><th scope="col">Events</th>',
             '<th scope="col">Test pass rate</th><th scope="col">Blocked</th></tr></thead>',
             "<tbody>", row(("All sessions", *cells(report)))]
    for session, stats in sorted(report["sessions"].items()):
        lines.append(row((session, *cells(stats))))
    lines.extend(["</tbody></table>", "<table><caption>Observed task progress</caption>",
                  '<thead><tr><th scope="col">Session</th><th scope="col">Task</th>',
                  '<th scope="col">Observed status</th><th scope="col">Last event</th>',
                  '<th scope="col">Events</th></tr></thead>', "<tbody>"])
    for task in report["tasks"]:
        lines.append(row((task["session"], task["task"], task["status"] or "unknown",
                          task["last_event_type"], task["events"])))
    lines.extend(["</tbody></table>", "</body></html>"])
    return "\n".join(lines)


def export_report(blackboard_path, output_path, *, format, now, provenance="unspecified",
                  test_result_of=None, lock_timeout=None, sync_directory=False):
    """Validate, render, then exclusively create a report inside the project.

    Both paths must resolve under the current project directory. Existing
    outputs are never overwritten. The entire blackboard is validated and
    rendered before the output is opened, so invalid input leaves no report.
    ``format`` is exactly ``markdown`` or ``html``.

    A sibling .pending file is written and fsynced before os.link atomically
    creates the final name without overwriting. Pending files are retained
    for diagnosis (no deletion); after success both names share an inode and
    must be treated as immutable. Filesystems without hard links raise OSError.
    sync_directory=True additionally fsyncs the parent after linking (POSIX).
    If that sync fails the final name already exists, but no success is
    returned. The default does not sync directory entries.
    """
    if not isinstance(format, str) or format not in {"markdown", "html"}:
        raise ValueError("format must be markdown or html")
    if type(sync_directory) is not bool:
        raise ValueError("sync_directory must be a boolean")
    if sync_directory and os.name != "posix":
        raise NotImplementedError("directory fsync requires POSIX support")
    root = Path.cwd().resolve()
    try:
        source_path = Path(blackboard_path).resolve()
        raw_target = os.fspath(output_path)
        separators = tuple(separator for separator in (os.sep, os.altsep) if separator)
        if isinstance(raw_target, str) and raw_target.endswith(separators):
            raise ValueError("report output path must name a file")
        target_entry = Path(output_path)
        target = target_entry.resolve()
        source_path.relative_to(root)
        target.relative_to(root)
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        raise ValueError("report paths must stay inside the project directory") from exc
    if not isinstance(provenance, str) or not provenance.strip():
        raise ValueError("provenance must be a nonblank string")
    if not source_path.is_file():
        raise FileNotFoundError("cannot export a report without an existing blackboard")
    report = summarize_blackboard(read_events(source_path, lock_timeout=lock_timeout), now=now,
                                  test_result_of=test_result_of)
    content = (render_markdown(report, provenance=provenance) if format == "markdown"
               else render_html(report, provenance=provenance))
    encoded = content.encode("utf-8")
    if os.path.lexists(target_entry) or os.path.lexists(target):
        raise FileExistsError(f"report already exists: {target}")
    pending = target.with_name(f".{target.name}.{uuid4().hex}.pending")
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        stream = os.fdopen(descriptor, "wb")
    except BaseException:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise
    with stream:
        if stream.write(encoded) != len(encoded):
            raise OSError("report write was incomplete")
        stream.flush()
        os.fsync(stream.fileno())
    os.link(pending, target)
    if sync_directory:
        directory_fd = os.open(target.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    return {"path": str(target.relative_to(root)), "format": format,
            "bytes_written": len(encoded)}
