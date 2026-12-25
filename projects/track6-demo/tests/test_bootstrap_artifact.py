from pathlib import Path
import subprocess
import sys
import unittest


PROJECT = Path(__file__).resolve().parents[1]


class BootstrapArtifactTests(unittest.TestCase):
    def run_script(self, name, *args):
        return subprocess.run([sys.executable, "-B", str(PROJECT / "demo" / name), *args],
                              cwd=PROJECT, capture_output=True, text=True,
                              encoding="utf-8", timeout=15, check=False)

    def test_sum_artifact_passes_bootstrap_acceptance(self):
        result = self.run_script("verify_bootstrap.py")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "bootstrap-ok\n")

    def test_non_integer_request_is_rejected_without_result(self):
        result = self.run_script("sum_numbers.py", "invalid", "3")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
