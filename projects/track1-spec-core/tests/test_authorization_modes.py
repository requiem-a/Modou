import unittest

from agentspec_core import validate_authorization_mode


class AuthorizationModeTests(unittest.TestCase):
    def test_default_is_observe(self):
        self.assertEqual(validate_authorization_mode(), "observe")

    def test_valid_modes_are_preserved(self):
        for mode in ("off", "observe", "auto"):
            with self.subTest(mode=mode):
                self.assertEqual(validate_authorization_mode(mode), mode)

    def test_invalid_strings_are_rejected(self):
        for mode in ("", "AUTO", "Observe", " auto", "auto ", "auto\n",
                     "auto\x00", "ａｕｔｏ", "on"):
            with self.subTest(mode=mode):
                with self.assertRaises(ValueError):
                    validate_authorization_mode(mode)

    def test_wrong_types_are_rejected(self):
        for mode in (None, True, False, 0, 1.0, [], {}, b"auto"):
            with self.subTest(mode=mode):
                with self.assertRaises(ValueError):
                    validate_authorization_mode(mode)
