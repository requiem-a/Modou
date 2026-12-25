"""Acceptance tests for the verifier; the fixture is not a track3 adapter."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from verify_adapters import ADAPTERS, PROJECT, main, verify_case


class VerificationAcceptanceTests(unittest.TestCase):
    def setUp(self):
        artifacts = PROJECT / ".adapter-runs"
        artifacts.mkdir(exist_ok=True)
        fixture = Path(tempfile.mkdtemp(prefix="fixture-", dir=artifacts)) / "installer.py"
        fixture.write_text('''from pathlib import Path
import sys
target = Path(sys.argv[1])
mode = sys.argv[2]
spec = target / ".agent" / "spec.md"
entry = target / "AGENTS.md"
if mode == "check":
    sys.exit(0 if spec.is_file() and entry.is_file() else 1)
if mode in ("install", "bad-dry-run"):
    spec.parent.mkdir(exist_ok=True)
    spec.write_text("fixture specification\\n", encoding="utf-8")
    entry.write_text(".agent/spec.md\\n", encoding="utf-8")
''', encoding="utf-8")
        script = str(fixture.relative_to(PROJECT))
        self.case = {"required_files": [".agent/spec.md", "AGENTS.md"],
                     "install": [script, "{target}", "install"],
                     "dry_run": [script, "{target}", "dry-run"],
                     "check": [script, "{target}", "check"]}

    def test_accepts_install_idempotence_dry_runs_and_check(self):
        report = verify_case("codex", self.case)
        self.assertTrue(report["ok"], report)
        self.assertEqual([step["stage"] for step in report["steps"]],
                         ["dry_run", "install", "reinstall", "dry_run_installed", "check"])

    def test_rejects_dry_run_writes_before_installation(self):
        self.case["dry_run"][-1] = "bad-dry-run"
        report = verify_case("codex", self.case)
        self.assertFalse(report["ok"])
        self.assertIn("dry_run changed files", report["errors"])
        self.assertEqual(len(report["steps"]), 1)

    def test_cli_runs_four_adapter_cases_and_emits_success_report(self):
        manifest = Path(self.case["install"][0]).resolve().parent / "manifest.json"
        manifest.write_text(json.dumps({name: self.case for name in ADAPTERS}), encoding="utf-8")
        output = io.StringIO()
        with redirect_stdout(output):
            code = main([str(manifest)])
        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertTrue(report["ok"], report)
        self.assertEqual([item["adapter"] for item in report["adapters"]], list(ADAPTERS))
