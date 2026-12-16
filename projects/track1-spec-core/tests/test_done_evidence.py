import unittest

from agentspec_core import validate_passing_test_evidence


class PassingTestEvidenceTests(unittest.TestCase):
    def test_command_with_embedded_nul_is_not_valid_evidence(self):
        for command in ("\x00check", "python3\x00 check.py", "check\x00"):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ValueError, "NUL"):
                    validate_passing_test_evidence(command, 0)

    def test_successful_test_commands(self):
        for command in ("python3 -m unittest discover -s tests", "python3 check.py"):
            with self.subTest(command=command):
                self.assertIsNone(validate_passing_test_evidence(command, 0))

    def test_missing_or_invalid_command(self):
        for command in (None, "", " \t\n", "\u3000", True, 1, [], {}, b"test"):
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    validate_passing_test_evidence(command, 0)

    def test_exit_code_requires_integer(self):
        for exit_code in (None, False, True, 0.0, "0", [], {}):
            with self.subTest(exit_code=exit_code):
                with self.assertRaises(ValueError):
                    validate_passing_test_evidence("python3 check.py", exit_code)

    def test_failed_or_interrupted_tests_do_not_pass(self):
        for exit_code in (1, 2, 127, 255, -9, -15):
            with self.subTest(exit_code=exit_code):
                with self.assertRaises(ValueError):
                    validate_passing_test_evidence("python3 check.py", exit_code)
