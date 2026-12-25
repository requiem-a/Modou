import unittest

from release_version import bump_version


class VersionBumpTests(unittest.TestCase):
    def test_bumps_stable_version_components(self):
        self.assertEqual(bump_version("1.2.3", "major"), "2.0.0")
        self.assertEqual(bump_version("1.2.3", "minor"), "1.3.0")
        self.assertEqual(bump_version("1.2.3", "patch"), "1.2.4")

    def test_rejects_non_stable_version(self):
        with self.assertRaises(ValueError):
            bump_version("1.2.3-rc.1", "patch")


if __name__ == "__main__":
    unittest.main()
