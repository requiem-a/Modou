"""Keep one reproducible success proof from the real copied upstream modules."""

import json
from pathlib import Path
import subprocess
import sys
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]


class RealDistributionTests(unittest.TestCase):
    def test_installed_real_cli_components_and_report(self):
        run = ROOT / "acceptance" / ("test-" + uuid.uuid4().hex[:12])
        project = run / "project"
        package = run / "package"
        commands = [
            ["stage_sources.py", "--upstream", "..", "--output", str(run / "sources")],
            ["build_package.py", "--sources", str(run / "sources"), "--output", str(package)],
            ["verify_distribution.py", "--package", str(package), "--project", str(project)],
        ]
        for command in commands:
            result = subprocess.run(
                [sys.executable, "-B"] + command, cwd=ROOT,
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        evidence_path = project / "S2-EVIDENCE.json"
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertTrue(evidence["passed"], evidence.get("error"))
        self.assertEqual([step["name"] for step in evidence["steps"]],
                         ["install", "init", "register", "check-before-components",
                          "real-components", "check", "report"])
        self.assertTrue(all(step["exit_code"] == 0 for step in evidence["steps"]))
        self.assertTrue(evidence["components"]["gate"]["passed"])
        self.assertTrue(evidence["components"]["gate_uses_installed_blackboard"])
        self.assertTrue(evidence["report_matches_stdout"])
        self.assertTrue(evidence["spec_matches_upstream"])
        runtime = Path(evidence["runtime"])
        for module_path in evidence["components"]["modules"].values():
            self.assertEqual(Path(module_path).parent, runtime)
        report = json.loads(Path(evidence["report_path"]).read_text(encoding="utf-8"))
        self.assertEqual(report["blackboard_event_count"], 2)
