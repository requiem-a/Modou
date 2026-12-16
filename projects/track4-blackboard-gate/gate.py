"""Acceptance checks with explicitly enabled test-command verification."""

import math
from pathlib import Path
import shlex
import subprocess

from blackboard import TASK, validate_event


def check_evidence(acceptance, evidence):
    """Check a current evidence snapshot; this result covers evidence only.

    Local adapter format: each evidence row has a zero-based acceptance_index,
    a nonblank command string, and an integer exit_code. Every acceptance
    entry needs evidence, and every supplied command must have succeeded.
    Commands are recorded, not executed. No task or record is modified.
    """
    reasons = []

    def reject(code, message, **context):
        reasons.append(dict(code=code, message=message, **context))

    if (not isinstance(acceptance, list) or not acceptance or
            any(not isinstance(item, str) or not item.strip() for item in acceptance)):
        reject("invalid_acceptance", "acceptance must be a nonempty list of nonblank strings")
        return {"passed": False, "reasons": reasons}
    if evidence is None:
        evidence = []
    if not isinstance(evidence, list):
        reject("invalid_evidence", "evidence must be a list")
        return {"passed": False, "reasons": reasons}

    covered = set()
    for row_index, row in enumerate(evidence):
        context = {"evidence_index": row_index}
        if not isinstance(row, dict):
            reject("invalid_evidence", "evidence row must be an object", **context)
            continue
        criterion = row.get("acceptance_index")
        if type(criterion) is not int or not 0 <= criterion < len(acceptance):
            reject("invalid_acceptance_index", "acceptance_index is out of range or not an integer",
                   **context)
            continue
        context["acceptance_index"] = criterion
        command = row.get("command")
        if not isinstance(command, str) or not command.strip():
            reject("invalid_command", "evidence requires a nonblank command string", **context)
            continue
        code = row.get("exit_code")
        if type(code) is not int:
            reject("invalid_exit_code", "evidence requires an integer exit_code", **context)
            continue
        covered.add(criterion)
        if code != 0:
            reject("test_failed", "test command returned a nonzero exit code",
                   exit_code=code, **context)
    for criterion in range(len(acceptance)):
        if criterion not in covered:
            reject("missing_evidence", "acceptance entry has no valid test evidence",
                   acceptance_index=criterion)
    return {"passed": not reasons, "reasons": reasons}


def check_verification(task_id, acceptance, evidence, events, *, review_approved=None,
                       rerun=False, cwd=None, timeout_seconds=30):
    """Combine evidence with the latest applicable approved review.

    Supply events from blackboard.read_events for hash verification. Claim,
    progress, or test events on the task invalidate preceding reviews, even
    at equal timestamps (log order wins). The caller supplies a pure adapter
    review_approved(event) returning an actual bool; no msg text is guessed.
    rerun=True executes recorded commands only after all static checks pass.
    Caller must authorize the commands and supply cwd; no shell is invoked.
    timeout_seconds bounds each direct child, not its descendants. Output is
    discarded. This does not change task status or append blackboard events.
    """
    reasons = check_evidence(acceptance, evidence)["reasons"]

    def reject(code, message):
        reasons.append({"code": code, "message": message})

    def result():
        return {"passed": not reasons, "reasons": reasons}

    if type(rerun) is not bool:
        reject("invalid_rerun", "rerun must be a boolean")
        return result()
    if not isinstance(task_id, str) or not TASK.fullmatch(task_id):
        reject("invalid_task", "task_id must be a valid task identifier")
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
    if review is None:
        reject("missing_review", "task has no review after its latest execution event")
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
                reject("review_rejected", "the latest applicable review did not approve")
    if rerun and not reasons:
        replay = _rerun_evidence(evidence, cwd, timeout_seconds)
        reasons.extend(replay["reasons"])
        return dict(result(), reruns=replay["reruns"])
    return result()


def _rerun_evidence(evidence, cwd, timeout_seconds):
    reasons, runs, commands = [], [], []

    def reject(code, message, **context):
        reasons.append(dict(code=code, message=message, **context))

    if (type(timeout_seconds) not in (int, float) or timeout_seconds <= 0 or
            not math.isfinite(timeout_seconds)):
        reject("invalid_timeout", "timeout_seconds must be finite and positive")
    try:
        directory = Path(cwd).resolve() if cwd is not None else None
        if directory is None or not directory.is_dir():
            raise ValueError("cwd is required")
    except (OSError, TypeError, ValueError):
        reject("invalid_cwd", "cwd must identify an existing directory")
    for index, row in enumerate(evidence):
        try:
            argv = shlex.split(row["command"])
            if not argv or not argv[0] or any("\0" in arg for arg in argv):
                raise ValueError("invalid command")
            commands.append((index, row["acceptance_index"], argv))
        except ValueError:
            reject("invalid_rerun_command", "command cannot be parsed as argv",
                   evidence_index=index)
    if not reasons:
        for index, criterion, argv in commands:
            run = {"evidence_index": index, "acceptance_index": criterion,
                   "argv": argv, "exit_code": None}
            try:
                completed = subprocess.run(
                    argv, cwd=directory, shell=False, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=timeout_seconds, check=False)
                run["exit_code"] = completed.returncode
                if completed.returncode != 0:
                    reject("rerun_failed", "test rerun returned a nonzero exit code",
                           evidence_index=index, exit_code=completed.returncode)
            except subprocess.TimeoutExpired:
                reject("rerun_timeout", "test rerun exceeded its timeout", evidence_index=index)
            except (OSError, ValueError):
                reject("rerun_start_failed", "test rerun could not start", evidence_index=index)
            runs.append(run)
            if reasons:
                break
    return {"reasons": reasons, "reruns": runs}
