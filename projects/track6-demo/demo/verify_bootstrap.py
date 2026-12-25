"""Acceptance command for the real bootstrap project's sum_numbers.py."""

from pathlib import Path
import subprocess
import sys


def main():
    artifact = Path(__file__).resolve().with_name("sum_numbers.py")
    for left, right, expected in ((2, 3, 5), (7, -4, 3)):
        command = [sys.executable, "-B", str(artifact), str(left), str(right)]
        try:
            result = subprocess.run(command, cwd=artifact.parent,
                                    capture_output=True, text=True,
                                    encoding="utf-8", timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f"bootstrap check failed: {error}", file=sys.stderr)
            return 1
        if result.returncode or result.stdout.strip() != str(expected):
            print(f"bootstrap check {left} + {right}: expected {expected}; "
                  f"exit={result.returncode}, stdout={result.stdout!r}, "
                  f"stderr={result.stderr!r}", file=sys.stderr)
            return 1
    print("bootstrap-ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
