from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from install import FILES, install_bundle
from release_version import bump_version


ROOT = Path(__file__).resolve().parents[1]


class InstallationTests(unittest.TestCase):
    def destination(self):
        artifacts = ROOT / ".release-test-artifacts"
        artifacts.mkdir(exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="install-", dir=artifacts))

    def test_installed_bundle_runs_and_reinstall_preserves_content(self):
        target = self.destination()
        report = install_bundle(target)
        self.assertEqual(report["status"], "installed")
        for name in FILES:
            self.assertEqual((target / name).read_bytes(), (ROOT / name).read_bytes())
        version = (target / "VERSION").read_text(encoding="utf-8").strip()
        result = subprocess.run(
            [sys.executable, "-B", "release_version.py", version, "patch"],
            cwd=target, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), bump_version(version, "patch"))
        self.assertEqual(install_bundle(target)["written"], [])

    def test_conflicting_install_is_rejected_without_overwriting(self):
        target = self.destination()
        (target / "RELEASE.md").write_text("existing project document", encoding="utf-8")
        with self.assertRaises(ValueError):
            install_bundle(target)
        self.assertEqual((target / "RELEASE.md").read_text(encoding="utf-8"),
                         "existing project document")
        self.assertFalse((target / "VERSION").exists())


if __name__ == "__main__":
    unittest.main()
