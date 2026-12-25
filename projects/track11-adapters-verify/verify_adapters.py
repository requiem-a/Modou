"""Verify local adapter snapshots without assuming track3 CLI arguments.

Run: python3 -B verify_adapters.py manifest.json
The manifest maps claude-code/codex/pi/cursor to cases with required_files and
install/dry_run/check command lists: [local_python_script, argument, ...].
Arguments may contain {target}, the isolated installation directory.
Run directories and evidence are retained under .adapter-runs/.
"""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile


PROJECT = Path(__file__).resolve().parent
ADAPTERS = ("claude-code", "codex", "pi", "cursor")


def snapshot(root):
    """Compare content, permissions, directories and links without following links."""
    entries = {}
    for base, directories, files in os.walk(root, followlinks=False):
        for name in directories + files:
            path = Path(base) / name
            relative = path.relative_to(root).as_posix()
            mode = stat.S_IMODE(path.lstat().st_mode)
            if path.is_symlink():
                entries[relative] = ("link", os.readlink(path), mode)
            elif path.is_dir():
                entries[relative] = ("directory", mode)
            else:
                entries[relative] = ("file", path.read_bytes(), mode)
    return entries


def verify_case(adapter, case):
    artifacts = PROJECT / ".adapter-runs"
    artifacts.mkdir(exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=adapter + "-", dir=artifacts))
    target = run / "project"
    target.mkdir()
    report = {"adapter": adapter, "target": str(target), "steps": [], "errors": []}
    try:
        required = case["required_files"]
        if not required or not all(isinstance(path, str) for path in required):
            raise ValueError("required_files must name the expected installed files")
        for stage, command in (("dry_run", "dry_run"), ("install", "install"),
                               ("reinstall", "install"), ("dry_run_installed", "dry_run"),
                               ("check", "check")):
            arguments = case[command]
            if not arguments or not all(isinstance(arg, str) for arg in arguments):
                raise ValueError(command + " must be a Python script argument list")
            arguments = [arg.replace("{target}", str(target)) for arg in arguments]
            script = (PROJECT / arguments[0]).resolve()
            script.relative_to(PROJECT)
            before = snapshot(target)
            result = subprocess.run([sys.executable, "-B", str(script), *arguments[1:]],
                                    cwd=target, capture_output=True, text=True,
                                    errors="replace", timeout=30)
            report["steps"].append({"stage": stage, "exit_code": result.returncode,
                                    "stdout_tail": result.stdout[-4000:],
                                    "stderr_tail": result.stderr[-4000:]})
            after = snapshot(target)
            if result.returncode:
                report["errors"].append(stage + " returned nonzero")
            if stage in ("dry_run", "reinstall", "dry_run_installed") and before != after:
                report["errors"].append(stage + " changed files")
            if stage == "install":
                for path in required:
                    entry = after.get(path)
                    if not entry or entry[0] != "file" or not entry[1]:
                        report["errors"].append("missing or empty installed file: " + path)
            if report["errors"]:
                break
    except (KeyError, TypeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
        report["errors"].append(str(error))
    report["ok"] = not report["errors"]
    report["evidence"] = str(run / "result.json")
    (run / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    return report


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    try:
        if len(arguments) != 1:
            raise ValueError("usage: python3 -B verify_adapters.py manifest.json")
        manifest = (PROJECT / arguments[0]).resolve()
        manifest.relative_to(PROJECT)
        cases = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(cases, dict) or set(cases) != set(ADAPTERS):
            raise ValueError("manifest must contain claude-code, codex, pi and cursor")
        reports = [verify_case(adapter, cases[adapter]) for adapter in ADAPTERS]
        result = {"ok": all(report["ok"] for report in reports), "adapters": reports}
    except (ValueError, OSError) as error:
        result = {"ok": False, "errors": [str(error)]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
