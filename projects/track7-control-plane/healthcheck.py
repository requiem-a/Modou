#!/usr/bin/env python3
"""Control-plane health checks for restart and sandbox verification.

The module intentionally uses only the Python standard library and returns
structured results so callers can route failures without parsing prose.

CLI examples:
    python3 healthcheck.py ./workspace --require ready --require state/ready
    python3 healthcheck.py ./workspace --require=-ready
    python3 healthcheck.py --require ready -- -workspace

The root defaults to the current directory; relative roots use the caller's
working directory. Each repeated --require path is relative to that root.
Use --require=NAME for names starting with '-' and '--' before such a root.

Completed health checks print one JSON object followed by a newline to stdout,
with ok, root, writable, missing, and error fields. Exit 0 means healthy;
exit 1 means a failed health check.
Missing required paths can leave error null: route using ok and missing as well.
Embedded newlines and quotes in paths use JSON escapes, keeping each completed
check on one physical output line. Decode that line with json.loads before
using root or missing paths to recover their original values. Unicode escapes
also keep JSON writable under ASCII or legacy stdout encodings.
See test_cli_script_entrypoint_reports_json_and_process_exit_status in
tests/test_healthcheck.py for real subprocess success and missing-path cases.

--help exits 0 with help on stdout. Invalid arguments exit 2 with usage and an
error on stderr, leaving stdout empty. Both terminate before checking the
workspace or probing writability. Unexpected runtime exceptions propagate.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Iterable


def check_workspace(root: str | os.PathLike[str], required_paths: Iterable[str] = ()) -> dict:
    """Check that *root* is a directory, writable, and contains required paths.

    Write probes classify OSError as root_not_writable; other exceptions propagate.
    For directory roots, the probe runs before obtaining the required-path iterator.
    Normal probe context exit removes its temporary file before path iteration;
    existing workspace files, including those sharing its prefix, are preserved.

    required_paths supports one-shot iterables. A TypeError from obtaining the
    iterator returns error=invalid_required_paths. Exceptions raised by the
    iterator while fetching items propagate unchanged, including after valid
    entries; no partial result is returned for that call.

    Calls share no diagnostic state: a retry rechecks the workspace and creates
    a fresh result and missing list. Supply a fresh iterable when retrying after
    an input iterator has failed or been consumed.
    """
    try:
        base = Path(root)
    except TypeError:
        return {"ok": False, "root": str(root), "writable": False, "missing": [], "error": "invalid_root"}
    result = {"ok": False, "root": str(base), "writable": False, "missing": [], "error": None}
    try:
        root_is_dir = base.is_dir()
    except (OSError, ValueError):
        root_is_dir = False
    if not root_is_dir:
        result["error"] = "root_not_directory"
        return result
    try:
        with tempfile.NamedTemporaryFile(prefix=".modou-health-", dir=base, delete=True):
            pass
        result["writable"] = True
    except OSError:
        result["error"] = "root_not_writable"
    try:
        required_iter = iter(required_paths)
    except TypeError:
        result["error"] = "invalid_required_paths"
        return result
    try:
        resolved_base = base.resolve()
    except (OSError, RuntimeError, ValueError):
        result["error"] = result["error"] or "root_not_directory"
        return result
    for rel in required_iter:
        try:
            relative = Path(rel)
            candidate = base / relative
        except TypeError:
            result["missing"].append(str(rel))
            result["error"] = result["error"] or "invalid_required_path"
            continue
        try:
            resolved_candidate = candidate.resolve()
            resolved_candidate.relative_to(resolved_base)
        except (OSError, RuntimeError, ValueError):
            result["missing"].append(str(rel))
            result["error"] = result["error"] or "invalid_required_path"
            continue
        if relative.is_absolute():
            result["missing"].append(str(rel))
            result["error"] = result["error"] or "invalid_required_path"
            continue
        try:
            exists = candidate.exists()
        except (OSError, ValueError):
            result["missing"].append(str(candidate))
            result["error"] = result["error"] or "invalid_required_path"
            continue
        if not exists:
            result["missing"].append(str(candidate))
    result["ok"] = result["writable"] and not result["missing"] and result["error"] is None
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Modou control-plane workspace health")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--require", action="append", default=[])
    args = parser.parse_args(argv)
    result = check_workspace(args.root, args.require)
    # Keep JSON diagnostics writable under ASCII and legacy stdout encodings.
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
