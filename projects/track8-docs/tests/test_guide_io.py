import unittest
from pathlib import Path
from unittest import mock

from docs.guide_io import read_nonempty_text
from docs.verify_adapters import main as verify_adapters
from docs.verify_faq import main as verify_faq

ROOT = Path(__file__).resolve().parents[1]


class GuideIOTests(unittest.TestCase):
    def test_missing_document_has_consistent_read_error(self):
        path = ROOT / "docs" / "missing-guide-test.md"
        with self.assertRaisesRegex(ValueError, "guide could not be read"):
            read_nonempty_text(path, "guide")

    def test_empty_and_whitespace_documents_are_rejected(self):
        for content in ("", " \n\t"):
            with self.subTest(content=content):
                with mock.patch.object(Path, "read_text", return_value=content):
                    with self.assertRaisesRegex(ValueError, "guide is empty"):
                        read_nonempty_text(ROOT / "docs/adapters.md", "guide")

    def test_invalid_utf8_is_reported_as_read_error(self):
        error = UnicodeDecodeError("utf-8", b"\\xff", 0, 1, "invalid start byte")
        with mock.patch.object(Path, "read_text", side_effect=error):
            with self.assertRaisesRegex(ValueError, "guide could not be read"):
                read_nonempty_text(ROOT / "docs/adapters.md", "guide")

    def test_adapter_and_faq_cli_diagnostics_are_consistent(self):
        for validator, label in ((verify_adapters, "adapter guide"),
                                 (verify_faq, "automation FAQ")):
            with self.subTest(label=label):
                with mock.patch("sys.stderr.write") as write:
                    self.assertEqual(validator(ROOT / "docs/missing-guide-test.md"), 1)
                    self.assertTrue(any("could not be read" in call.args[0]
                                        for call in write.call_args_list))


if __name__ == "__main__":
    unittest.main()
