"""Install a real copied distribution in a fresh project and retain CLI evidence."""

import argparse
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time

from build_package import local_path


def verify(package, project):
    package, project = local_path(package), local_path(project)
    if project.exists():
        raise ValueError("verification project already exists; choose a fresh directory")
    manifest = json.loads((package / "PACKAGE-MANIFEST.json").read_text(encoding="utf-8"))
    for row in manifest["files"]:
        path = (package / row["path"]).resolve()
        if not path.is_relative_to(package):
            raise ValueError("manifest file escapes package")
        content = path.read_bytes()
        if len(content) != row["size"] or hashlib.sha256(content).hexdigest() != row["sha256"]:
            raise ValueError("package content differs from manifest: " + row["path"])
    origins = json.loads((package / "SOURCE-MANIFEST.json").read_text(encoding="utf-8"))
    for origin in origins["files"]:
        if not any(row["source"].endswith("/" + origin["snapshot"]) and
                   row["sha256"] == origin["sha256"] and row["size"] == origin["size"]
                   for row in manifest["files"]):
            raise ValueError("package differs from real source snapshot: " + origin["source"])
    runtime = project / ".agent/tools/modou"
    shutil.copytree(package, runtime)
    (project / ".agent/spec.md").write_bytes((runtime / "spec.md").read_bytes())
    result = {"passed": False, "project": str(project), "runtime": str(runtime),
              "source_files": len(origins["files"]), "steps": []}
    python = [sys.executable, "-E", "-s", "-B"]
    cli = python + [str(runtime / "agentspec.py")]

    def run(name, argv):
        start = time.monotonic()
        completed = subprocess.run(argv, cwd=project, capture_output=True,
                                   text=True, encoding="utf-8", timeout=30, check=False)
        record = {"name": name, "argv": argv, "exit_code": completed.returncode,
                  "stdout": completed.stdout, "stderr": completed.stderr,
                  "seconds": round(time.monotonic() - start, 6)}
        result["steps"].append(record)
        if completed.returncode != 0:
            raise ValueError(name + " failed: " + completed.stderr)
        return record

    try:
        run("install", python + [str(runtime / "install.py"), str(project)])
        run("init", cli + ["init"])
        run("register", cli + ["session", "register", "主会话", "--goal", "G-0001", "--dir", "."])
        checked = run("check-before-components", cli + ["check", "--json"])
        evidence = {"cmd": shlex.join(checked["argv"]), "exit": checked["exit_code"],
                    "output_tail": checked["stdout"][-4096:]}
        check_path = project / "S2-CHECK.json"
        check_path.write_text(json.dumps(evidence, ensure_ascii=False) + "\n", encoding="utf-8")
        components = run("real-components", python + [str(runtime / "component_probe.py"), str(check_path)])
        result["components"] = json.loads(components["stdout"])
        final_check = run("check", cli + ["check", "--json"])
        result["counts"] = json.loads(final_check["stdout"])
        report = run("report", cli + ["report"])
        document = json.loads(report["stdout"])
        reports = list((project / ".agent/reports").glob("*.json"))
        matches = [p for p in reports if json.loads(p.read_text(encoding="utf-8")) == document]
        if len(matches) != 1:
            raise ValueError("report stdout does not match exactly one persisted report")
        result["report_path"] = str(matches[0])
        result["report_matches_stdout"] = True
        result["spec_matches_upstream"] = ((project / ".agent/spec.md").read_bytes() ==
                                              (runtime / "spec.md").read_bytes())
        if not result["spec_matches_upstream"]:
            raise ValueError("installed spec differs from real core spec")
        result["passed"] = True
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        result["error"] = str(error)
    evidence_path = project / "S2-EVIDENCE.json"
    evidence_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", default="package")
    parser.add_argument("--project", required=True)
    args = parser.parse_args(argv)
    try:
        result = verify(args.package, args.project)
    except (OSError, ValueError, KeyError) as error:
        print("verification refused: " + str(error), file=sys.stderr)
        return 2
    print(json.dumps({"passed": result["passed"], "project": result["project"],
                      "evidence": str(Path(result["project"]) / "S2-EVIDENCE.json")}, ensure_ascii=False))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
