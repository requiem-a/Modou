from pathlib import Path
import sys
import unittest

from release_check import check_release, validate_documents


ROOT = Path(__file__).resolve().parents[1]


class ReleaseGateTests(unittest.TestCase):
    def test_passing_tests_documents_and_example_allow_delivery(self):
        command = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests",
                   "-p", "test_release_version.py"]
        report = check_release(ROOT, tests_command=command)
        self.assertEqual(report["status"], "passed", report)
        self.assertEqual([item["name"] for item in report["checks"]],
                         ["documents", "tests", "example"])

    def test_failing_suite_blocks_delivery(self):
        source = ("import unittest; "
                  "suite=unittest.TestSuite([unittest.FunctionTestCase(lambda: 1/0)]); "
                  "raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())")
        report = check_release(ROOT, tests_command=[sys.executable, "-B", "-c", source])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["checks"][-1]["exit_code"], 1)

    def test_outdated_release_documents_block_delivery(self):
        for release, changelog in (("Release-Version: 0.0.9", "## 0.1.0"),
                                   ("Release-Version: 0.1.0", "## 0.0.9")):
            with self.subTest(release=release, changelog=changelog):
                with self.assertRaises(ValueError):
                    validate_documents("0.1.0", release, changelog)


if __name__ == "__main__":
    unittest.main()
