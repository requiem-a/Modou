"""Assemble a standalone Modou runtime from the sibling tracks' public files."""

import json
import hashlib
from pathlib import Path
import shutil
import sys


TRACKS = Path(__file__).resolve().parents[2]
SOURCES = {
    "agentspec_core.py": TRACKS / "track1-spec-core/agentspec_core.py",
    "spec.md": TRACKS / "track1-spec-core/spec.md",
    "agentspec.py": TRACKS / "track2-cli-enforce/agentspec.py",
    "blackboard.py": TRACKS / "track4-blackboard-gate/blackboard.py",
    "gate.py": TRACKS / "track4-blackboard-gate/gate.py",
    "distribution/spec.md": TRACKS / "track3-adapters/distribution/spec.md",
    "distribution/agentspec.py": TRACKS / "track3-adapters/distribution/agentspec.py",
    "automation_guidance.py": TRACKS / "track3-adapters/automation_guidance.py",
    "role_mapping_template.py": TRACKS / "track3-adapters/role_mapping_template.py",
    "template_sync.py": TRACKS / "track3-adapters/template_sync.py",
    "verification_template.py": TRACKS / "track3-adapters/verification_template.py",
    "install.py": TRACKS / "track3-adapters/install.py",
}
GENERATED = {
    "__init__.py": '''"""Real Modou modules with the gate's local blackboard dependency bound."""
import sys
from . import agentspec_core, blackboard

_missing = object()
_previous = sys.modules.get("blackboard", _missing)
sys.modules["blackboard"] = blackboard
try:
    from . import gate
finally:
    if _previous is _missing:
        sys.modules.pop("blackboard", None)
    else:
        sys.modules["blackboard"] = _previous
''',
}


def build(destination):
    """Assemble public implementations with recorded local compatibility edits."""
    destination = Path(destination).resolve()
    if not destination.is_dir():
        raise ValueError("destination must be an existing project directory")
    package = destination / "modou"
    if package.exists():
        raise ValueError("destination already contains modou")
    package.mkdir()
    copied = []
    adaptations = []
    for name, source in SOURCES.items():
        if not source.is_file():
            raise FileNotFoundError(source)
        target = package / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if name == "blackboard.py":
            # Track 4's frozen module historically accepted only T-#### while
            # the shared CLI and task schema also emit G-#### main-goal events.
            # Keep the upstream source hash and apply this package-local
            # compatibility adaptation without changing the sibling checkout.
            source_text = source.read_text(encoding="utf-8")
            old = 'TASK = re.compile(r"T-\\d{4}")'
            new = 'TASK = re.compile(r"[TG]-\\d{4}")'
            if source_text.count(old) != 1:
                raise ValueError("track4 blackboard TASK declaration changed")
            adapted = source_text.replace(old, new)
            target.write_text(adapted, encoding="utf-8")
            adaptations.append({
                "path": name,
                "source": "track4-blackboard-gate/blackboard.py",
                "source_sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
                "adapted_sha256": hashlib.sha256(adapted.encode("utf-8")).hexdigest(),
                "change": "TASK accepts T-#### and G-#### for main-goal event interoperability",
            })
        else:
            shutil.copyfile(source, target)
        copied.append(name)
    template_dir = package / "templates"
    template_dir.mkdir()
    template_source = TRACKS / "track3-adapters/templates"
    for source in sorted(template_source.iterdir()):
        if source.is_file():
            shutil.copyfile(source, template_dir / source.name)
            copied.append("templates/" + source.name)
    for name, content in GENERATED.items():
        (package / name).write_text(content, encoding="utf-8")
        copied.append(name)
    (package / "__main__.py").write_text(
        "from .agentspec import main\nraise SystemExit(main())\n", encoding="utf-8")
    copied.append("__main__.py")
    (package / "BUILD-MANIFEST.json").write_text(
        json.dumps({"sources": copied, "adaptations": adaptations},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return package


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if len(argv) != 1:
        raise SystemExit("usage: python3 package/build_real.py NEW_PROJECT_DIR")
    package = build(argv[0])
    print(f"assembled {package}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
