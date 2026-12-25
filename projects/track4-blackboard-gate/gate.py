"""Acceptance checks with explicitly enabled test-command verification."""

import math
from pathlib import Path
import shlex
import subprocess

from blackboard import SESSION, TASK, validate_event


# Stay below signed 32-bit millisecond limits in subprocess wait backends.
_MAX_RERUN_TIMEOUT_SECONDS = 2_147_483


def check_evidence(acceptance, evidence):
    """Check a current evidence snapshot; this result covers evidence only.

    Acceptance rows contain cmd, optional expect_exit (default 0), and
    optional expect_contains. Evidence rows contain cmd, exit, and output_tail.
    Each evidence command is checked against every acceptance row for it.
    Commands are recorded, not executed. No task or record is modified.
    """
    reasons = []

    def reject(code, message, **context):
        reasons.append(dict(code=code, message=message, **context))

    if not isinstance(acceptance, list) or not acceptance:
        reject("invalid_acceptance", "acceptance must be a nonempty list of predicates")
        return {"passed": False, "reasons": reasons}
    predicates = []
    for index, item in enumerate(acceptance):
        if not isinstance(item, dict) or not {"cmd"} <= item.keys() or item.keys() - {
                "cmd", "expect_exit", "expect_contains"}:
            reject("invalid_acceptance", "predicate must contain cmd and supported fields",
                   acceptance_index=index)
            continue
        command, expected, contains = (item.get("cmd"), item.get("expect_exit", 0),
                                       item.get("expect_contains"))
        if not isinstance(command, str) or not command.strip():
            reject("invalid_acceptance_command", "predicate cmd must be nonblank",
                   acceptance_index=index)
            continue
        if type(expected) is not int:
            reject("invalid_expect_exit", "expect_exit must be an integer",
                   acceptance_index=index, cmd=command)
            continue
        if "expect_contains" in item and not isinstance(contains, str):
            reject("invalid_expect_contains", "expect_contains must be a string",
                   acceptance_index=index, cmd=command)
            continue
        predicates.append((index, command, expected, contains))
    if evidence is None:
        evidence = []
    if not isinstance(evidence, list):
        reject("invalid_evidence", "evidence must be a list")
        return {"passed": False, "reasons": reasons}

    covered = set()
    commands = {}
    for _, command, _, _ in predicates:
        commands.setdefault(command, []).append(_)
    for row_index, row in enumerate(evidence):
        context = {"evidence_index": row_index}
        if not isinstance(row, dict):
            reject("invalid_evidence", "evidence row must be an object", **context)
            continue
        if row.keys() != {"cmd", "exit", "output_tail"}:
            reject("invalid_evidence", "evidence requires exactly cmd, exit, and output_tail",
                   **context)
            continue
        command = row.get("cmd")
        if not isinstance(command, str) or not command.strip():
            reject("invalid_command", "evidence cmd must be nonblank", **context)
            continue
        code = row.get("exit")
        if type(code) is not int:
            reject("invalid_exit", "evidence exit must be an integer", **context)
            continue
        output = row.get("output_tail")
        if not isinstance(output, str):
            reject("invalid_output_tail", "output_tail must be a string", **context)
            continue
        if command not in commands:
            reject("unexpected_evidence", "evidence cmd has no acceptance predicate",
                   cmd=command, **context)
            continue
        if command in covered:
            reject("duplicate_evidence", "evidence contains a duplicate cmd",
                   cmd=command, **context)
            continue
        covered.add(command)
        for criterion, expected_command, expected, contains in predicates:
            if expected_command != command:
                continue
            criterion_context = {**context, "acceptance_index": criterion, "cmd": command}
            if code != expected:
                reject("test_failed", "test exit did not match expect_exit",
                       expected_exit=expected, exit=code, **criterion_context)
            if contains is not None and contains not in output:
                reject("expected_output_missing", "output_tail did not contain expect_contains",
                       expect_contains=contains, **criterion_context)
    for criterion, command, _, _ in predicates:
        if command not in covered:
            reject("missing_evidence", "acceptance command has no evidence",
                   acceptance_index=criterion, cmd=command)
    return {"passed": not reasons, "reasons": reasons}


def check_verification(task_id, acceptance, evidence, events, *, review_approved=None,
                       rerun=False, cwd=None, timeout_seconds=30, owner=None,
                       review_failure_evidence=None, rerun_review_failures=False):
    """Combine evidence with the latest applicable approved review.

    Supply events from blackboard.read_events for hash verification. Claim,
    progress, or test events on the task invalidate preceding reviews, even
    at equal timestamps (log order wins). The caller supplies a pure adapter
    review_approved(event) returning an actual bool; no msg text is guessed.
    rerun=True executes recorded commands only after all static checks pass.
    Caller must authorize the commands and supply cwd; no shell is invoked.
    timeout_seconds must be in (0, 2147483] and bounds each direct child,
    not its descendants. Output is
    captured and its tail returned. No task status or blackboard is changed.
    owner must come from the authoritative task card. Missing/invalid owner
    and latest review authored by owner are rejected before adapters or reruns.
    A rejected review requires review_failure_evidence(event), a nonempty list
    of {cmd, exit, output_tail} rows recording failed acceptance predicates.
    rerun_review_failures=True explicitly executes those authorized commands.
    A predicate mismatch reproduces failure; exit-code equality is separate.
    Reproduction never approves a rejected review. The adapter is local.
    """
    reasons = check_evidence(acceptance, evidence)["reasons"]

    def reject(code, message):
        reasons.append({"code": code, "message": message})

    def result():
        return {"passed": not reasons, "reasons": reasons}

    if type(rerun) is not bool:
        reject("invalid_rerun", "rerun must be a boolean")
        return result()
    if type(rerun_review_failures) is not bool:
        reject("invalid_rerun_review_failures", "rerun_review_failures must be a boolean")
        return result()
    if not isinstance(task_id, str) or not TASK.fullmatch(task_id):
        reject("invalid_task", "task_id must be a valid task identifier")
        return result()
    if not isinstance(owner, str) or not SESSION.fullmatch(owner):
        reject("invalid_owner", "a valid task owner session is required")
        return result()
    review, previous = None, None
    try:
        for event in events:
            timestamp = validate_event(event)
            if previous is not None and timestamp < previous:
                raise ValueError("events must be in chronological order")
            previous = timestamp
            if event["task"] != task_id:
                continue
            if event["type"] == "review":
                review = event
            elif event["type"] in {"claim", "progress", "test"}:
                review = None
    except (ValueError, TypeError):
        reject("invalid_events", "review event stream is invalid or out of order")
        return result()
    recorded_failures = None
    if review is None:
        reject("missing_review", "task has no review after its latest execution event")
    elif review["session"] == owner:
        reject("self_review", "task owner cannot approve their own work")
    elif not callable(review_approved):
        reject("invalid_review_adapter", "a review approval adapter is required")
    else:
        try:
            approved = review_approved(review)
        except Exception:
            reject("invalid_review_result", "review adapter could not determine approval")
        else:
            if type(approved) is not bool:
                reject("invalid_review_result", "review approval must be a boolean")
            elif not approved:
                if not callable(review_failure_evidence):
                    reject("missing_review_failure_evidence",
                           "a rejected review requires recorded failure evidence")
                else:
                    try:
                        failures = review_failure_evidence(review)
                    except Exception:
                        failures = None
                    failure_errors = _check_review_failures(failures, acceptance)
                    if failure_errors:
                        reject("invalid_review_failure_evidence",
                               "rejected review failure evidence is invalid: " +
                               "; ".join(failure_errors))
                    else:
                        recorded_failures = failures
                        reject("review_rejected", "the latest review is rejected; failure evidence is recorded")
    if (rerun_review_failures and recorded_failures is not None and
            len(reasons) == 1):
        replay = _rerun_evidence(recorded_failures, cwd, timeout_seconds,
                                 acceptance=acceptance, expect_failure=True)
        reasons.extend(replay["reasons"])
        return dict(result(), review_failure_reruns=replay["reruns"])
    if rerun and not reasons:
        replay = _rerun_evidence(evidence, cwd, timeout_seconds, acceptance=acceptance)
        reasons.extend(replay["reasons"])
        return dict(result(), reruns=replay["reruns"])
    return result()


def _rerun_evidence(evidence, cwd, timeout_seconds, *, acceptance=None,
                    expect_failure=False):
    reasons, runs, commands = [], [], []

    def reject(code, message, **context):
        reasons.append(dict(code=code, message=message, **context))

    try:
        valid_timeout = (type(timeout_seconds) in (int, float) and
                         0 < timeout_seconds <= _MAX_RERUN_TIMEOUT_SECONDS and
                         math.isfinite(timeout_seconds))
    except OverflowError:
        valid_timeout = False
    if not valid_timeout:
        reject("invalid_timeout", "timeout_seconds must be finite and in (0, 2147483]")
    try:
        directory = Path(cwd).resolve() if cwd is not None else None
        if directory is None or not directory.is_dir():
            raise ValueError("cwd is required")
    except (OSError, TypeError, ValueError, RuntimeError):
        reject("invalid_cwd", "cwd must identify an existing directory")
    for index, row in enumerate(evidence):
        try:
            command = row["cmd"]
            argv = shlex.split(command)
            if not argv or not argv[0] or any("\0" in arg for arg in argv):
                raise ValueError("invalid command")
            commands.append((index, command, argv))
        except ValueError:
            reject("invalid_rerun_command", "command cannot be parsed as argv",
                   evidence_index=index)
    if not reasons:
        for index, command, argv in commands:
            matches = [item for item in acceptance or [] if item.get("cmd") == command]
            run = {"evidence_index": index, "cmd": command,
                   "argv": argv, "exit_code": None}
            if expect_failure:
                run.update(recorded_exit_code=evidence[index]["exit"],
                           reproduced=None, matches_recorded_exit_code=None)
            try:
                completed = subprocess.run(
                    argv, cwd=directory, shell=False, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    timeout=timeout_seconds, check=False)
                run["exit_code"] = completed.returncode
                output_tail = completed.stdout[-8192:].decode("utf-8", errors="replace")
                run["output_tail"] = output_tail
                if expect_failure:
                    run["reproduced"] = any(
                        completed.returncode != item.get("expect_exit", 0) or
                        (item.get("expect_contains") is not None and
                         item["expect_contains"] not in output_tail) for item in matches)
                    run["matches_recorded_exit_code"] = (
                        completed.returncode == evidence[index]["exit"])
                    if not run["reproduced"]:
                        reject("review_failure_not_reproduced",
                               "review command now satisfies its acceptance predicates",
                               evidence_index=index)
                else:
                    failures = [item for item in matches
                                if completed.returncode != item.get("expect_exit", 0) or
                                (item.get("expect_contains") is not None and
                                 item["expect_contains"] not in output_tail)]
                    if failures:
                        reject("rerun_failed", "rerun did not satisfy acceptance predicates",
                               evidence_index=index, exit_code=completed.returncode)
            except subprocess.TimeoutExpired:
                code = ("review_failure_rerun_timeout" if expect_failure else "rerun_timeout")
                reject(code, "test rerun exceeded its timeout", evidence_index=index)
            except (OSError, ValueError):
                code = ("review_failure_rerun_start_failed"
                        if expect_failure else "rerun_start_failed")
                reject(code, "test rerun could not start", evidence_index=index)
            runs.append(run)
            if reasons:
                break
    return {"reasons": reasons, "reruns": runs}


def _check_review_failures(failures, acceptance):
    """Require each review row to demonstrate a failed acceptance predicate."""
    acceptance_errors = check_evidence(acceptance, [])["reasons"]
    if any(item["code"] != "missing_evidence" for item in acceptance_errors):
        return ["acceptance is invalid"]
    if not isinstance(failures, list) or not failures:
        return ["failure evidence must be a nonempty list"]
    errors, seen = [], set()
    for index, item in enumerate(failures):
        reasons = check_evidence(acceptance, [item])["reasons"]
        allowed = {"missing_evidence", "test_failed", "expected_output_missing"}
        if any(reason["code"] not in allowed for reason in reasons):
            errors.append(f"row {index} has invalid failure evidence")
            continue
        if not any(reason["code"] in {"test_failed", "expected_output_missing"}
                   for reason in reasons):
            errors.append(f"row {index} does not fail an acceptance predicate")
            continue
        command = item["cmd"]
        if command in seen:
            errors.append(f"row {index} duplicates a failure command")
        seen.add(command)
    return errors
