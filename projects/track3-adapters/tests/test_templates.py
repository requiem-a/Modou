import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"


class TemplateTests(unittest.TestCase):
    def test_all_entry_templates_reference_spec_and_registration(self):
        paths = (
            "AGENTS.md",
            "CLAUDE.md",
            "GEMINI.md",
            "copilot-instructions.md",
            "cursor-rules.md",
            "README-片段.md",
        )
        for name in paths:
            with self.subTest(name=name):
                text = (TEMPLATES / name).read_text(encoding="utf-8")
                self.assertIn(".agent/spec.md", text)
                self.assertIn("会话", text)
                self.assertIn("黑板登记", text)
                self.assertIn("SHA-256", text)
                self.assertIn("不可逆操作", text)


if __name__ == "__main__":
    unittest.main()
