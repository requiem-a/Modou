import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import install


RUNS = Path(__file__).resolve().parents[1] / ".test-runs"


class DistributionInstallTests(unittest.TestCase):
    def project(self):
        return Path(tempfile.mkdtemp(dir=RUNS, prefix="distribution-"))

    def test_real_shared_distribution_installs_and_passes_its_project_check(self):
        root = self.project()
        with contextlib.redirect_stdout(io.StringIO()) as preview:
            self.assertEqual(install.main([str(root), "--install-runtime", "--dry-run"]), 0)
        self.assertIn("create: .agent/spec.md", preview.getvalue())
        self.assertFalse((root / ".agent/spec.md").exists())
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(install.main([str(root), "--install-runtime"]), 0)

        spec = root / install.RUNTIME_FILES["spec.md"]
        cli = root / install.RUNTIME_FILES["agentspec.py"]
        self.assertEqual(spec.read_bytes(), (install.DISTRIBUTION / "spec.md").read_bytes())
        self.assertEqual(cli.read_bytes(), (install.DISTRIBUTION / "agentspec.py").read_bytes())
        self.assertIn("create: .agent/spec.md", output.getvalue())
        self.assertIn("create: .agent/tools/modou/agentspec.py", output.getvalue())
        checked = subprocess.run([sys.executable, "-B", str(cli), "check", "--json"],
                                 cwd=root, capture_output=True, text=True, encoding="utf-8",
                                 check=False)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(json.loads(checked.stdout)["session_count"], 0)
        with contextlib.redirect_stdout(io.StringIO()) as repeated:
            self.assertEqual(install.main([str(root), "--install-runtime"]), 0)
        self.assertIn("unchanged: .agent/spec.md", repeated.getvalue())
        self.assertIn("unchanged: .agent/tools/modou/agentspec.py", repeated.getvalue())

    def test_different_existing_runtime_is_preserved_and_blocks_all_writes(self):
        root = self.project()
        cli = root / install.RUNTIME_FILES["agentspec.py"]
        cli.parent.mkdir(parents=True)
        original = b"# locally managed runtime\n"
        cli.write_bytes(original)
        with contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as raised:
                install.main([str(root), "--install-runtime"])
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("已有分发文件不同", errors.getvalue())
        self.assertEqual(cli.read_bytes(), original)
        self.assertFalse((root / "AGENTS.md").exists())


if __name__ == "__main__":
    unittest.main()
