"""Real installer acceptance and rejection of an uninitialized project."""

from pathlib import Path
import tempfile
import unittest

from verify_adapters import PROJECT
from verify_real_adapters import ADAPTERS, run_verification, runtime_command


class RealAdapterAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_verification()

    def test_four_installers_and_installed_runtime_without_extra_init(self):
        self.assertTrue(self.result["installer_ok"], self.result["adapters"])
        self.assertTrue(self.result["standalone_ready"], self.result["adapters"])
        self.assertTrue(self.result["report_ok"], self.result["adapters"])
        self.assertEqual([item["adapter"] for item in self.result["adapters"]], list(ADAPTERS))

    def test_installed_cli_rejects_uninitialized_project(self):
        empty = Path(tempfile.mkdtemp(prefix="uninitialized-", dir=PROJECT / ".adapter-runs"))
        for item in self.result["adapters"]:
            with self.subTest(adapter=item["adapter"]):
                result = runtime_command(item["installer"]["target"], "check", cwd=empty)
                self.assertEqual(result["exit_code"], 1, result)
