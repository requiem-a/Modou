"""Runnable track4 composition; upstream session/task setup is assumed."""

from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path, PureWindowsPath
import shlex
import subprocess
import sys

from blackboard import append_event, read_events
from gate import check_verification
from metrics import export_report
from watchdog import observe_blackboard


def verify_delivery_audit(events, artifact, *, provenance):
    """Check delivery notes, local artifact size, and exported format markers.

    Consume events once from its current position, without caching or rewinding.
    A caller retry must reload the complete validated history: resuming an
    interrupted iterator audits only its remaining suffix.
    """
    def reject_constant(value):
        raise ValueError("nonstandard JSON constant: " + value)

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("note number exceeds finite float range")
        return parsed

    def unique_fields(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("duplicate note field")
            value[key] = item
        return value

    def artifact_state(value, *, fingerprint=False):
        if not isinstance(value, dict):
            return None
        try:
            path = value.get("path")
            if not (isinstance(path, str) and bool(path.strip()) and
                    "\0" not in path and os.path.basename(path) not in ("", ".") and
                    not Path(path).is_absolute() and not PureWindowsPath(path).drive and
                    "\\" not in path and ".." not in Path(path).parts and
                    value.get("format") in ("markdown", "html") and
                    type(value.get("bytes_written")) is int and value["bytes_written"] >= 0):
                return None
            root = Path.cwd().resolve()
            artifact_path = (root / path).resolve(strict=True)
            artifact_path.relative_to(root)
            path_stat = artifact_path.stat()
            if not artifact_path.is_file() or path_stat.st_size != value["bytes_written"]:
                return None
            with artifact_path.open("rb") as stream:
                opened_stat = os.fstat(stream.fileno())
                if ((opened_stat.st_dev, opened_stat.st_ino) !=
                        (path_stat.st_dev, path_stat.st_ino) or
                        opened_stat.st_size != value["bytes_written"] or
                        opened_stat.st_mtime_ns != path_stat.st_mtime_ns):
                    return None
                prefix = stream.read(32)
                stream.seek(-14 if value["format"] == "html" else 0, os.SEEK_END)
                suffix = stream.read(14) if value["format"] == "html" else b""
                final_stat = os.fstat(stream.fileno())
                if ((final_stat.st_dev, final_stat.st_ino, final_stat.st_size,
                     final_stat.st_mtime_ns) !=
                        (opened_stat.st_dev, opened_stat.st_ino, opened_stat.st_size,
                         opened_stat.st_mtime_ns)):
                    return None
                if value["format"] == "html":
                    valid = prefix.startswith(b"<!doctype html>") and suffix == b"</body></html>"
                else:
                    valid = prefix.startswith(b"# Agent run report\n\n")
                if not valid:
                    return None
                content_digest = None
                if fingerprint:
                    digest = hashlib.sha256()
                    stream.seek(0)
                    remaining = value["bytes_written"]
                    while remaining:
                        requested = min(65536, remaining)
                        chunk = stream.read(requested)
                        if type(chunk) is not bytes or not chunk or len(chunk) > requested:
                            return None
                        digest.update(chunk)
                        remaining -= len(chunk)
                    eof_probe = stream.read(1)
                    if type(eof_probe) is not bytes or eof_probe != b"":
                        return None
                    digest_stat = os.fstat(stream.fileno())
                    if ((digest_stat.st_dev, digest_stat.st_ino, digest_stat.st_size,
                         digest_stat.st_mtime_ns) !=
                            (opened_stat.st_dev, opened_stat.st_ino, opened_stat.st_size,
                             opened_stat.st_mtime_ns)):
                        return None
                    content_digest = digest.digest()
            return (opened_stat.st_dev, opened_stat.st_ino, opened_stat.st_size,
                    opened_stat.st_mtime_ns, content_digest)
        except Exception:
            return None

    def valid_artifact(value):
        return artifact_state(value) is not None

    reasons = []
    try:
        stripped_provenance = (provenance.strip()
                               if isinstance(provenance, str) else None)
        valid_provenance = (isinstance(stripped_provenance, str) and
                            bool(stripped_provenance))
    except Exception:
        valid_provenance = False
    if not valid_provenance:
        reasons.append("invalid provenance")
    artifact_snapshot = artifact_state(artifact, fingerprint=True)
    if artifact_snapshot is None:
        reasons.append("invalid artifact")
    try:
        events = iter(events)
    except Exception:
        return {"passed": False, "reasons": reasons + ["invalid events"]}
    notes = []
    try:
        for event in events:
            if not isinstance(event, dict):
                reasons.append("invalid event")
                continue
            if event.get("type") != "note":
                continue
            try:
                payload = json.loads(event["msg"], object_pairs_hook=unique_fields,
                                     parse_constant=reject_constant, parse_float=finite_float)
            except (KeyError, TypeError, ValueError, RecursionError):
                reasons.append("note is not JSON")
                continue
            if not isinstance(payload, dict):
                reasons.append("note payload must be an object")
                continue
            if "source" in payload or "artifact" in payload:
                source = payload.get("source")
                if not isinstance(source, str):
                    reasons.append("invalid note source")
                else:
                    stripped_source = source.strip()
                    if not isinstance(stripped_source, str) or not stripped_source:
                        reasons.append("invalid note source")
                if not valid_artifact(payload.get("artifact")):
                    reasons.append("invalid note artifact")
                notes.append(payload)
    except Exception:
        reasons.append("invalid events")
    if not notes:
        reasons.append("missing delivery note")
    else:
        note = notes[-1]
        try:
            if note.get("source") != provenance:
                reasons.append("source mismatch")
            if note.get("artifact") != artifact:
                reasons.append("artifact mismatch")
        except Exception:
            reasons.append("invalid events")
    if not reasons and artifact_state(artifact, fingerprint=True) != artifact_snapshot:
        reasons.append("invalid artifact")
    return {"passed": not reasons, "reasons": reasons}


def run_example(directory, *, approved=True):
    """Create new project-local sample artifacts; never overwrite a prior run.

    Runs one actual standard-library Python assertion, records its outcome,
    applies a caller-supplied sample review decision, and exports only on pass.
    The watchdog observation snapshots execution/review events before delivery;
    the returned audit covers the final history including its note.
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
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, check=False)
    evidence = [{"cmd": shlex.join(argv), "exit": completed.returncode,
                 "output_tail": completed.stdout[-8192:].decode("utf-8", errors="replace")}]
    record("test", evidence[0])
    record("review", {"approved": approved}, session="一级-审查")
    verdict = check_verification(
        "T-0001", [{"cmd": shlex.join(argv), "expect_exit": 0,
                    "expect_contains": ""}], evidence, read_events(board), owner="二级-开发-01",
        review_approved=lambda event: json.loads(event["msg"])["approved"])
    now = datetime.now(timezone.utc)
    observation = observe_blackboard(
        board, now=now, timeout_seconds=300,
        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
    artifact = None
    if verdict["passed"]:
        artifact = export_report(
            board, directory / "report.html", format="html", now=now,
            provenance="track4-example",
            test_result_of=lambda event: json.loads(event["msg"])["exit"] == 0)
        record("note", {"source": "track4-example", "artifact": artifact})
        audit = verify_delivery_audit(read_events(board), artifact,
                                      provenance="track4-example")
        record("note", {"source": "track4-example", "artifact": artifact,
                         "delivery_audit": audit}, session="二级-开发-01")
    else:
        audit = None
    return {"verification": verdict, "observation": observation,
            "artifact": artifact, "audit": audit}


if __name__ == "__main__":
    print(json.dumps(run_example(Path.cwd() / "example-artifacts"), ensure_ascii=False))
