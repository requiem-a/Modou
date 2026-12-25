import unittest

from demo.greeting import greet


class GreetingTests(unittest.TestCase):
    def test_greeting_trims_name(self):
        self.assertEqual(greet(" Modou "), "Hello, Modou!")

    def test_invalid_names_rejected(self):
        for name in (None, "", "   ", 7):
            with self.subTest(name=name), self.assertRaises(ValueError):
                greet(name)
