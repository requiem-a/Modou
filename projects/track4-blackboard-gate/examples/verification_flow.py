"""Runnable track4 composition; upstream session/task setup is assumed."""

from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import subprocess
import sys

from blackboard import append_event, read_events
from gate import check_verification
from metrics import export_report
from watchdog import observe_blackboard


def run_example(directory, *, approved=True):
    """Create new project-local sample artifacts; never overwrite a prior run.

    Runs one actual standard-library Python assertion, records its outcome,
    applies a caller-supplied sample review decision, and exports only on pass.
    Local JSON msg payloads demonstrate adapters, not shared schema changes.
    """
    if type(approved) is not bool:
        raise ValueError("approved must be a boolean")
    directory = Path(directory).resolve()
    directory.relative_to(Path.cwd().resolve())
    directory.mkdir(exist_ok=False)
    board = directory / "blackboard.jsonl"

    def record(kind, payload, session="二级-开发-01"):
        append_event(board, {"ts": datetime.now(timezone.utc).isoformat(),
                            "session": session, "task": "T-0001", "type": kind,
                            "msg": json.dumps(payload, ensure_ascii=False)})

    record("claim", {"source": "track4-example"})
    argv = [sys.executable, "-B", "-c", "assert 2 + 2 == 4"]
    completed = subprocess.run(argv, cwd=directory, shell=False, timeout=5,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, check=False)
    evidence = [{"acceptance_index": 0, "command": shlex.join(argv),
                 "exit_code": completed.returncode}]
    record("test", evidence[0])
    record("review", {"approved": approved}, session="一级-审查")
    verdict = check_verification(
        "T-0001", ["sample Python assertion passes"], evidence, read_events(board),
        review_approved=lambda event: json.loads(event["msg"])["approved"])
    now = datetime.now(timezone.utc)
    observation = observe_blackboard(
        board, now=now, timeout_seconds=300,
        exit_code_of=lambda event: json.loads(event["msg"])["exit_code"])
    artifact = None
    if verdict["passed"]:
        artifact = export_report(
            board, directory / "report.html", format="html", now=now,
            provenance="track4-example",
            test_result_of=lambda event: json.loads(event["msg"])["exit_code"] == 0)
        record("note", {"source": "track4-example", "artifact": artifact})
    return {"verification": verdict, "observation": observation, "artifact": artifact}


if __name__ == "__main__":
    print(json.dumps(run_example(Path.cwd() / "example-artifacts"), ensure_ascii=False))
