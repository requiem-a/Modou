from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]


class BootstrapAcceptanceTests(unittest.TestCase):
    def run_artifact(self, source):
        runs = PROJECT / "demo/.s3-bootstrap-verifier"
        runs.mkdir(exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="run-", dir=runs))
        shutil.copyfile(PROJECT / "demo/verify_bootstrap.py", root / "verify_bootstrap.py")
        (root / "sum_numbers.py").write_text(source, encoding="utf-8")
        return subprocess.run([sys.executable, "-B", "verify_bootstrap.py"],
                              cwd=root, capture_output=True, text=True,
                              encoding="utf-8", timeout=15, check=False)

    def test_real_sum_artifact_passes_the_task_acceptance_command(self):
        result = self.run_artifact("import sys\nprint(sum(map(int, sys.argv[1:])))\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "bootstrap-ok\n")

    def test_constant_output_artifact_cannot_pass_as_a_sum_implementation(self):
        result = self.run_artifact("print(5)\n")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertNotIn("bootstrap-ok", result.stdout)
        self.assertIn("7 + -4: expected 3", result.stderr)
