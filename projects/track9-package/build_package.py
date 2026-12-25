"""Copy an explicit inventory of locally staged upstream files into a package."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
REQUIRED = {"spec.md", "agentspec_core.py", "agentspec.py",
            "blackboard.py", "gate.py", "install.py"}


def local_path(value):
    path = (ROOT / value).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("path must stay inside this project")
    return path


def build(sources="sources", output="package", inventory="PACKAGE-FILES.json"):
    source_root = local_path(sources)
    destination = local_path(output)
    document = json.loads(local_path(inventory).read_text(encoding="utf-8"))
    files = document.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("inventory.files must be a nonempty destination/source map")
    if REQUIRED - files.keys():
        raise ValueError("inventory missing required modules: " +
                         ", ".join(sorted(REQUIRED - files.keys())))
    if destination.exists():
        raise ValueError("output already exists; choose a new project-local output")
    prepared = []
    missing = []
    for target, source in files.items():
        if not isinstance(source, str) or not source:
            raise ValueError("inventory sources must be nonempty strings")
        relative = Path(target)
        source_relative = Path(source)
        if (not target or relative.is_absolute() or ".." in relative.parts or
                source_relative.is_absolute() or ".." in source_relative.parts):
            raise ValueError("inventory paths must be relative without '..'")
        if relative == Path("PACKAGE-MANIFEST.json"):
            raise ValueError("PACKAGE-MANIFEST.json is reserved for build evidence")
        source_path = local_path(source_root / source_relative)
        if not source_path.is_relative_to(source_root):
            raise ValueError("source escapes the staged source directory")
        if not source_path.is_file():
            missing.append(source)
        else:
            prepared.append((relative, source_path))
    if missing:
        raise ValueError("missing real source files: " + ", ".join(missing))
    # Read every explicit input before creating output: missing inputs publish nothing.
    contents = [(target, source, source.read_bytes()) for target, source in prepared]
    destination.mkdir(parents=True)
    records = []
    for relative, source, content in contents:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
        records.append({"path": relative.as_posix(),
                        "source": source.relative_to(ROOT).as_posix(),
                        "size": len(content),
                        "sha256": hashlib.sha256(content).hexdigest()})
    result = {"files": records, "runtime_verified": False}
    with (destination / "PACKAGE-MANIFEST.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return {"package": destination.relative_to(ROOT).as_posix(),
            "files": len(records), "runtime_verified": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", default="sources")
    parser.add_argument("--output", default="package")
    parser.add_argument("--inventory", default="PACKAGE-FILES.json")
    args = parser.parse_args(argv)
    try:
        result = build(args.sources, args.output, args.inventory)
    except (OSError, ValueError, TypeError) as error:
        print("build refused: " + str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
