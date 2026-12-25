"""The real build entry must refuse an unavailable upstream source snapshot."""

from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PackageBuildTests(unittest.TestCase):
    def test_missing_dependency_refuses_package(self):
        output = ROOT / "tests" / "refused-package"
        result = subprocess.run(
            [sys.executable, "-B", "build_package.py", "--sources",
             "tests/unavailable-upstream", "--output", str(output)],
            cwd=ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("missing real source files:", result.stderr)
        self.assertIn("blackboard/blackboard.py", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertFalse(output.exists(), "a refused build must not publish a package")
