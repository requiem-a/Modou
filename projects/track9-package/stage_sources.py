"""Snapshot explicitly listed public upstream files without changing siblings."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

from build_package import ROOT, local_path


TRACKS = {"core": "track1-spec-core", "cli": "track2-cli-enforce",
          "adapters": "track3-adapters", "blackboard": "track4-blackboard-gate"}


def stage(upstream, output):
    upstream = Path(upstream).resolve()
    destination = local_path(output)
    if destination.exists():
        raise ValueError("snapshot already exists; choose a fresh local directory")
    inventory = json.loads((ROOT / "PACKAGE-FILES.json").read_text(encoding="utf-8"))
    prepared = []
    for source in inventory["files"].values():
        if source == "SOURCE-MANIFEST.json":
            continue
        group, relative = source.split("/", 1)
        base = ROOT if group == "local" else upstream / TRACKS[group]
        path = (base / relative).resolve()
        if not path.is_relative_to(base.resolve()):
            raise ValueError("source escapes its public source tree")
        content = path.read_bytes()
        origin = ("track9-package/" if group == "local" else TRACKS[group] + "/")
        prepared.append((source, content, origin + relative))
    destination.mkdir(parents=True)
    records = []
    for relative, content, origin in prepared:
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)
        records.append({"source": origin, "snapshot": relative,
                        "sha256": hashlib.sha256(content).hexdigest(), "size": len(content)})
    manifest = {"files": records, "copied_without_changes": True}
    (destination / "SOURCE-MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"snapshot": destination.relative_to(ROOT).as_posix(), "files": len(records)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", default=str(ROOT.parent))
    parser.add_argument("--output", default="sources")
    args = parser.parse_args(argv)
    try:
        result = stage(args.upstream, args.output)
    except (OSError, ValueError, KeyError) as error:
        print("snapshot refused: " + str(error), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
