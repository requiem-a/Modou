"""Version policy helpers for Modou releases.

Stable versions use MAJOR.MINOR.PATCH. A major bump marks an incompatible
change, a minor bump adds compatible behavior, and a patch bump fixes a
compatible issue. Pre-release labels are intentionally not accepted here.
"""

import argparse
import re
import sys


_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")


def bump_version(current: str, part: str) -> str:
    """Return the next stable semantic version or raise ValueError."""
    match = _VERSION.fullmatch(current)
    if match is None:
        raise ValueError(f"invalid stable version: {current!r}")
    if part not in {"major", "minor", "patch"}:
        raise ValueError(f"invalid bump part: {part!r}")

    major, minor, patch = map(int, match.groups())
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Calculate a Modou stable version bump")
    parser.add_argument("current", help="current MAJOR.MINOR.PATCH version")
    parser.add_argument("part", choices=("major", "minor", "patch"))
    args = parser.parse_args(argv)
    try:
        print(bump_version(args.current, args.part))
    except ValueError as exc:
        print(f"release_version: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
