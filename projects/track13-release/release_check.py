"""Local, offline release gate; never installs or publishes artifacts."""

import json
from pathlib import Path
import re
import subprocess
import sys

from release_version import bump_version


def validate_documents(version, release, changelog):
    bump_version(version, "patch")
    for label, content, pattern in (
        ("RELEASE.md", release, r"^Release-Version: (\S+)$"),
        ("CHANGELOG.md", changelog, r"^## (\S+)$"),
    ):
        match = re.search(pattern, content, re.MULTILINE)
        if match is None or match.group(1) != version:
            raise ValueError(f"{label}: version must match VERSION ({version})")


def check_release(root, tests_command=None):
    root = Path(root)
    report = {"status": "failed", "version": None, "checks": []}
    try:
        version = (root / "VERSION").read_text(encoding="utf-8").strip()
        validate_documents(version, (root / "RELEASE.md").read_text(encoding="utf-8"),
                           (root / "CHANGELOG.md").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        report["checks"].append({"name": "documents", "passed": False, "reason": str(exc)})
        return report
    report["version"] = version
    report["checks"].append({"name": "documents", "passed": True})
    tests_command = tests_command if tests_command is not None else [
        sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"]
    for name, command, expected in (
        ("tests", tests_command, None),
        ("example", [sys.executable, "-B", "release_version.py", version, "patch"],
         bump_version(version, "patch")),
    ):
        check = {"name": name, "command": list(command), "passed": False}
        try:
            result = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=60)
            output = result.stdout + result.stderr
            check.update(exit_code=result.returncode, output_tail=output[-4000:])
            check["passed"] = result.returncode == 0
            if name == "tests":
                count = re.search(r"Ran ([0-9]+) tests? in", output)
                check["passed"] = check["passed"] and count is not None and int(count.group(1)) > 0
            else:
                check["expected_stdout"] = expected
                check["passed"] = check["passed"] and result.stdout.strip() == expected
        except (OSError, subprocess.TimeoutExpired) as exc:
            check["reason"] = str(exc)
        report["checks"].append(check)
        if not check["passed"]:
            return report
    report["status"] = "passed"
    return report


def main():
    report = check_release(Path(__file__).resolve().parent)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
