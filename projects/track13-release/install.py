"""Install the local release toolkit after its release gate passes."""

import argparse
import json
from pathlib import Path

from release_check import check_release


SOURCE = Path(__file__).resolve().parent
FILES = (
    "VERSION", "CHANGELOG.md", "RELEASE.md", "release_version.py",
    "release_check.py", "install.py", "tests/test_release_version.py",
    "tests/test_release_check.py", "tests/test_install.py",
)


def install_bundle(target):
    target = Path(target).resolve()
    payload = {name: (SOURCE / name).read_bytes() for name in FILES}
    missing = []
    for name, content in payload.items():
        destination = target / name
        if destination.exists() or destination.is_symlink():
            if not destination.is_file() or destination.read_bytes() != content:
                raise ValueError(f"installation conflict: {destination}")
        else:
            missing.append(name)
    for name in missing:
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(payload[name])
    return {"status": "installed", "target": str(target), "files": list(FILES),
            "written": missing}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Install Modou release tools offline")
    parser.add_argument("target", help="destination directory")
    args = parser.parse_args(argv)
    validation = check_release(SOURCE)
    if validation["status"] != "passed":
        print(json.dumps({"status": "failed", "phase": "validation",
                          "validation": validation}, ensure_ascii=False))
        return 1
    try:
        report = install_bundle(args.target)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "failed", "phase": "installation",
                          "reason": str(exc)}, ensure_ascii=False))
        return 1
    report["validation"] = validation
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
