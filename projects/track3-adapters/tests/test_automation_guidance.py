import unittest
from pathlib import Path
from automation_guidance import (GUIDANCE, SPEC_ADMISSION, has_spec_reference,
                                 validate_entry)


class AutomationGuidanceTests(unittest.TestCase):
    def test_all_entries_share_canonical_guidance(self):
        root = Path(__file__).resolve().parents[1] / "templates"
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md",
                     "copilot-instructions.md",
                     "cursor-rules.md", "README-片段.md"):
            with self.subTest(name=name):
                validate_entry((root / name).read_text(encoding="utf-8"))

    def test_reject_missing_reference_or_blackboard_registration(self):
        for text in ("黑板登记\n" + GUIDANCE, ".agent/spec.md\n" + GUIDANCE):
            with self.subTest(text=text[:20]):
                with self.assertRaises(ValueError):
                    validate_entry(text)

    def test_reject_missing_duplicate_or_drifted_guidance(self):
        valid_prefix = ".agent/spec.md 黑板登记\n"
        for guidance in ("", GUIDANCE * 2, GUIDANCE.replace("默认 observe", "默认 auto")):
            with self.subTest(guidance=guidance[:20]):
                with self.assertRaises(ValueError):
                    validate_entry(valid_prefix + guidance)

    def test_spec_reference_requires_a_complete_path_token(self):
        for text, expected in (
                ("See `.agent/spec.md`.", True),
                ("See (.agent/spec.md)!", True),
                ("See [shared](.agent/spec.md).", True),
                ("See [shared](.agent/spec.md#first-read).", True),
                ("See [shared](https://example.invalid/.agent/spec.md).", False),
                ("See https://example.invalid/docs/.agent/spec.md", False),
                ("See .agent/spec.md.bak", False),
                ("See `.agent/spec.md~`.", False),
                ("See `.agent/spec.md~~`.", False),
                ("See `.agent/spec.md~` then `.agent/spec.md`.", True),
                ("See .agent/spec.mdx", False),
                ("See x.agent/spec.md", False),
                (r"See C:\cache\.agent/spec.md", False),
                (r"See .agent/spec.md\backup", False),
                ("See 文.agent/spec.md文", False)):
            with self.subTest(text=text):
                self.assertEqual(has_spec_reference(text), expected)

    def test_entry_validator_rejects_similar_but_incomplete_reference(self):
        invalid_admission = SPEC_ADMISSION.replace(".agent/spec.md", "x.agent/spec.md")
        text = "x.agent/spec.md 黑板登记\\n" + invalid_admission + "\\n" + GUIDANCE
        with self.assertRaises(ValueError):
            validate_entry(text)

    def test_combining_marks_are_path_characters_not_reference_boundaries(self):
        # Unicode Mn、Mc、Me 都可能出现在文件名中，但不属于正则的 \w。
        for mark in ("\u0301", "\u093e", "\u20dd"):
            for path in (mark + ".agent/spec.md", ".agent/spec.md" + mark):
                with self.subTest(path=repr(path)):
                    text = f"See `{path}`."
                    self.assertFalse(has_spec_reference(text))
                    self.assertTrue(has_spec_reference(text + " Also read `.agent/spec.md`."))

    def test_validator_requires_hash_registration_and_authorization_boundary(self):
        prefix = ".agent/spec.md 黑板登记\\n"
        for gate in ("", SPEC_ADMISSION.replace("SHA-256", "checksum")):
            with self.subTest(gate=gate[:20]):
                text = prefix + gate + "\\n" + GUIDANCE
                with self.assertRaises(ValueError):
                    validate_entry(text)
