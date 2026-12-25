"""Verify the real track3 installer and its installed CLI without extra init."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys

from verify_adapters import ADAPTERS, PROJECT, verify_case


ENTRY_FILES = {"claude-code": "CLAUDE.md", "codex": "AGENTS.md",
               "pi": "AGENTS.md", "cursor": ".cursor/rules/agent.mdc"}
INSTALLER = "track3_snapshot/install.py"
RUNTIME_CLI = ".agent/tools/modou/agentspec.py"


def runtime_command(target, command, *, cwd=None):
    argv = [sys.executable, "-B", str(Path(target) / RUNTIME_CLI), command]
    cwd = target if cwd is None else cwd
    result = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                            errors="replace", timeout=30)
    return {"cmd": argv, "cwd": str(cwd), "exit_code": result.returncode,
            "stdout": result.stdout, "stderr": result.stderr}


def run_verification():
    cases = {}
    for name in ADAPTERS:
        cases[name] = {"required_files": [ENTRY_FILES[name], ".agent/verify/VERIFY.md",
                                           ".agent/ROLE-MAP.md", ".agent/spec.md",
                                           RUNTIME_CLI],
                       "install": [INSTALLER, "{target}", "--install-runtime"],
                       "dry_run": [INSTALLER, "{target}", "--install-runtime", "--dry-run"],
                       "check": [INSTALLER, "{target}", "--install-runtime", "--check-updates"]}
    evidence = PROJECT / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "real-manifest.json").write_text(
        json.dumps(cases, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    reports = []
    for name in ADAPTERS:
        installed = verify_case(name, cases[name])
        target = Path(installed["target"])
        report = {"adapter": name, "entry": ENTRY_FILES[name], "installer": installed}
        report["standalone_has_spec"] = (target / ".agent/spec.md").is_file()
        report["standalone_check"] = runtime_command(target, "check")
        if installed["ok"]:
            report["standalone_report"] = runtime_command(target, "report")
        reports.append(report)
    sources = sorted(path for path in (PROJECT / "track3_snapshot").rglob("*")
                     if path.suffix in (".py", ".md"))
    hashes = {str(path.relative_to(PROJECT)): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sources}
    result = {"source_sha256": hashes, "adapters": reports,
              "installer_ok": all(item["installer"]["ok"] for item in reports),
              "standalone_ready": all(item["standalone_has_spec"] and
                                       item["standalone_check"]["exit_code"] == 0
                                       for item in reports),
              "report_ok": all(item.get("standalone_report", {}).get("exit_code") == 0
                               for item in reports)}
    (evidence / "real-adapters.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    result = run_verification()
    print(json.dumps({key: value for key, value in result.items()
                      if key not in ("source_sha256", "adapters")}, indent=2))
    sys.exit(0 if result["installer_ok"] and result["report_ok"]
             and result["standalone_ready"] else 1)
