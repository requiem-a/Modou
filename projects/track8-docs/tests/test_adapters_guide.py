import unittest
from pathlib import Path

from docs.verify_adapters import validate_guide

ROOT = Path(__file__).resolve().parents[1]


class AdapterGuideTests(unittest.TestCase):
    def test_empty_or_whitespace_guide_is_rejected(self):
        for text in ("", " \n\t\r\n"):
            with self.subTest(text=repr(text)):
                with self.assertRaisesRegex(ValueError, "missing agent entries"):
                    validate_guide(text)

    def test_adapter_table_rows_with_leading_space_are_rejected(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| Codex |"))
        with self.assertRaisesRegex(ValueError, "agent rows must be unique: Codex"):
            validate_guide(text.replace(row, " " + row, 1))

    def test_adapter_table_rows_with_trailing_space_are_rejected(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| Codex |"))
        with self.assertRaisesRegex(ValueError, "agent rows must end with [|]: Codex"):
            validate_guide(text.replace(row, row + " ", 1))

    def test_adapter_table_accepts_extra_cell_padding_spaces(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| Codex |"))
        padded = row.replace(" | `AGENTS.md` |", " |  `AGENTS.md`  |").replace(" | `Read and follow .agent/spec.md.` |", " |  `Read and follow .agent/spec.md.`  |")
        self.assertTrue(validate_guide(text.replace(row, padded, 1)))

    def test_adapter_table_rejects_repeated_internal_spaces_in_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.  md"),
            ("Codex", "AGENTS.md", "AGENTS.  md"),
            ("Pi", "项目指令文件", "项目  指令文件"),
            ("Cursor", "项目指令文件", "项目  指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_repeated_internal_spaces_in_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/  spec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read  and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read  and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read  and follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_tabs_inside_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.\tmd"),
            ("Codex", "AGENTS.md", "AGENTS.\tmd"),
            ("Pi", "项目指令文件", "项目\t指令文件"),
            ("Cursor", "项目指令文件", "项目\t指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_tabs_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\tspec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read\tand follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read\tand follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read\tand follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_nonbreaking_spaces_inside_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.\u00a0md"),
            ("Codex", "AGENTS.md", "AGENTS.\u00a0md"),
            ("Pi", "项目指令文件", "项目\u00a0指令文件"),
            ("Cursor", "项目指令文件", "项目\u00a0指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_nonbreaking_spaces_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\u00a0spec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read\u00a0and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read\u00a0and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read\u00a0and follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_zero_width_spaces_inside_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.\u200bmd"),
            ("Codex", "AGENTS.md", "AGENTS.\u200bmd"),
            ("Pi", "项目指令文件", "项目\u200b指令文件"),
            ("Cursor", "项目指令文件", "项目\u200b指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_zero_width_spaces_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\u200bspec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read\u200band follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read\u200band follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read\u200band follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_bom_inside_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.\ufeffmd"),
            ("Codex", "AGENTS.md", "AGENTS.\ufeffmd"),
            ("Pi", "项目指令文件", "项目\ufeff指令文件"),
            ("Cursor", "项目指令文件", "项目\ufeff指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_bom_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\ufeffspec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read\ufeffand follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read\ufeffand follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read\ufeffand follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_bidi_overrides_inside_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.\u202emd"),
            ("Codex", "AGENTS.md", "AGENTS.\u202emd"),
            ("Pi", "项目指令文件", "项目\u202e指令文件"),
            ("Cursor", "项目指令文件", "项目\u202e指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_bidi_overrides_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\u202espec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read\u202eand follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read\u202eand follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read\u202eand follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_bidi_isolates_inside_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.\u2066md"),
            ("Codex", "AGENTS.md", "AGENTS.\u2066md"),
            ("Pi", "项目指令文件", "项目\u2066指令文件"),
            ("Cursor", "项目指令文件", "项目\u2066指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_bidi_isolates_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\u2066spec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read\u2066and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read\u2066and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read\u2066and follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_combining_marks_inside_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAU\u0301DE.md"),
            ("Codex", "AGENTS.md", "AGE\u0301NTS.md"),
            ("Pi", "项目指令文件", "项目指令\u0301文件"),
            ("Cursor", "项目指令文件", "项目指令\u0301文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_combining_marks_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/spe\u0301c.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Rea\u0301d and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Rea\u0301d and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Rea\u0301d and follow .agent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_mixed_script_homoglyphs_in_file_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (("Claude Code", "CLAUDE.md", "CL\u0410UDE.md"), ("Codex", "AGENTS.md", "AGENTS.\u043emd"))
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_mixed_script_homoglyphs_in_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.аgent/spec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read and follow .аgent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read and follow .аgent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read and follow .аgent/spec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_fullwidth_ascii_in_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "ＣLAUDE.md"),
            ("Codex", "AGENTS.md", "AGENTS．md"),
            ("Pi", "项目指令文件", "项目指令文件Ｘ"),
            ("Cursor", "项目指令文件", "项目指令文件Ｘ"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_fullwidth_ascii_in_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "＠.agent/spec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read and follow ．agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read and follow .agent/spec．md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read and follow .agent/spec．md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_compatibility_characters_in_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CL\U0001d400AUDE.md"),
            ("Codex", "AGENTS.md", "AGENTS.\u212amd"),
            ("Pi", "项目指令文件", "项目指令文件ⓧ"),
            ("Cursor", "项目指令文件", "项目指令文件ⓧ"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_compatibility_characters_in_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@․agent/spec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read and follow .agent/spec․md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read and follow .agent/spec․md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read and follow .agent/spec․md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_soft_hyphens_inside_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE.\u00admd"),
            ("Codex", "AGENTS.md", "AGENTS.\u00admd"),
            ("Pi", "项目指令文件", "项目\u00ad指令文件"),
            ("Cursor", "项目指令文件", "项目\u00ad指令文件"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_soft_hyphens_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\u00adspec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read and follow .agent/\u00adspec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read and follow .agent/\u00adspec.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read and follow .agent/\u00adspec.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_variation_selectors_inside_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (
            ("Claude Code", "CLAUDE.md", "CLAUDE\ufe0f.md"),
            ("Codex", "AGENTS.md", "AGENTS\ufe0f.md"),
            ("Pi", "项目指令文件", "项目指令文件\ufe0f"),
            ("Cursor", "项目指令文件", "项目指令文件\ufe0f"),
        )
        for agent, entry, changed in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_variation_selectors_inside_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md", "@.agent/\ufe0fspec.md"),
            ("Codex", "Read and follow .agent/spec.md.", "Read and follow .agent\ufe0f/spec.md."),
            ("Pi", "Read and follow .agent/spec.md.", "Read and follow .agent/spec\ufe0f.md."),
            ("Cursor", "Read and follow .agent/spec.md.", "Read and follow .agent/spec\ufe0f.md."),
        )
        for agent, reference, changed in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, changed, 1), 1)
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: {agent}"):
                    validate_guide(invalid)

    def test_adapter_table_rejects_unicode_line_separators_in_entries_and_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("Claude Code", "CLAUDE.md", "CLAUDE\u2028.md", "@.agent/spec.md", "@.agent\u2028/spec.md"),
            ("Codex", "AGENTS.md", "AGENTS\u2028.md", "Read and follow .agent/spec.md.", "Read and follow\u2028 .agent/spec.md."),
            ("Pi", "项目指令文件", "项目\u2028指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\u2028/spec.md."),
            ("Cursor", "项目指令文件", "项目\u2028指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\u2028/spec.md."),
        )
        for agent, entry, bad_entry, reference, bad_reference in cases:
            with self.subTest(agent=agent, value="entry"):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                with self.assertRaises(ValueError):
                    validate_guide(text.replace(row, row.replace(entry, bad_entry, 1), 1))
            with self.subTest(agent=agent, value="reference"):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                with self.assertRaises(ValueError):
                    validate_guide(text.replace(row, row.replace(reference, bad_reference, 1), 1))

    def test_adapter_table_rejects_unicode_paragraph_separators_in_entries_and_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("Claude Code", "CLAUDE.md", "CLAUDE\u2029.md", "@.agent/spec.md", "@.agent\u2029/spec.md"),
            ("Codex", "AGENTS.md", "AGENTS\u2029.md", "Read and follow .agent/spec.md.", "Read and follow\u2029 .agent/spec.md."),
            ("Pi", "项目指令文件", "项目\u2029指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\u2029/spec.md."),
            ("Cursor", "项目指令文件", "项目\u2029指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\u2029/spec.md."),
        )
        for agent, entry, bad_entry, reference, bad_reference in cases:
            with self.subTest(agent=agent, value="entry"):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                with self.assertRaises(ValueError):
                    validate_guide(text.replace(row, row.replace(entry, bad_entry, 1), 1))
            with self.subTest(agent=agent, value="reference"):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                with self.assertRaises(ValueError):
                    validate_guide(text.replace(row, row.replace(reference, bad_reference, 1), 1))

    def test_adapter_table_rejects_vertical_controls_in_entries_and_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("Claude Code", "CLAUDE.md", "CLAUDE\v.md", "@.agent/spec.md", "@.agent\vspec.md"),
            ("Codex", "AGENTS.md", "AGENTS\f.md", "Read and follow .agent/spec.md.", "Read and follow\f .agent/spec.md."),
            ("Pi", "项目指令文件", "项目\v指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\fspec.md."),
            ("Cursor", "项目指令文件", "项目\f指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\vspec.md."),
        )
        for agent, entry, bad_entry, reference, bad_reference in cases:
            row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
            for value, changed in (("entry", bad_entry), ("reference", bad_reference)):
                with self.subTest(agent=agent, value=value):
                    original = entry if value == "entry" else reference
                    with self.assertRaises(ValueError):
                        validate_guide(text.replace(row, row.replace(original, changed, 1), 1))

    def test_adapter_table_rejects_next_line_controls_in_entries_and_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("Claude Code", "CLAUDE.md", "CLAUDE\u0085.md", "@.agent/spec.md", "@.agent\u0085/spec.md"),
            ("Codex", "AGENTS.md", "AGENTS\u0085.md", "Read and follow .agent/spec.md.", "Read and follow\u0085 .agent/spec.md."),
            ("Pi", "项目指令文件", "项目\u0085指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\u0085/spec.md."),
            ("Cursor", "项目指令文件", "项目\u0085指令文件", "Read and follow .agent/spec.md.", "Read and follow .agent\u0085/spec.md."),
        )
        for agent, entry, bad_entry, reference, bad_reference in cases:
            row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
            for original, changed in ((entry, bad_entry), (reference, bad_reference)):
                with self.subTest(agent=agent, value=original):
                    with self.assertRaises(ValueError):
                        validate_guide(text.replace(row, row.replace(original, changed, 1), 1))

    def test_adapter_table_rejects_nul_in_project_entries(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        entries = (("Claude Code", "CLAUDE.md"), ("Codex", "AGENTS.md"), ("Pi", "项目指令文件"), ("Cursor", "项目指令文件"))
        for agent, entry in entries:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(entry, entry[:1] + "\x00" + entry[1:], 1), 1)
                with self.assertRaises(ValueError):
                    validate_guide(invalid)

    def test_adapter_table_rejects_nul_in_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md"),
            ("Codex", "Read and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md."),
        )
        for agent, reference in references:
            with self.subTest(agent=agent):
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                invalid = text.replace(row, row.replace(reference, reference[:1] + "\x00" + reference[1:], 1), 1)
                with self.assertRaises(ValueError):
                    validate_guide(invalid)

    def test_adapter_table_rejects_other_c0_controls_in_entries_and_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        controls = ("\x01", "\x07", "\x0e", "\x1f")
        cases = (
            ("Claude Code", "CLAUDE.md", "@.agent/spec.md"),
            ("Codex", "AGENTS.md", "Read and follow .agent/spec.md."),
            ("Pi", "项目指令文件", "Read and follow .agent/spec.md."),
            ("Cursor", "项目指令文件", "Read and follow .agent/spec.md."),
        )
        for control in controls:
            for agent, entry, reference in cases:
                row = next(line for line in text.splitlines() if line.startswith(f"| {agent} |"))
                with self.subTest(control=ord(control), agent=agent, value="entry"):
                    invalid = text.replace(row, row.replace(entry, entry[:1] + control + entry[1:], 1), 1)
                    with self.assertRaisesRegex(ValueError, "adapter guide contains C0 control characters"):
                        validate_guide(invalid)
                with self.subTest(control=ord(control), agent=agent, value="reference"):
                    invalid = text.replace(row, row.replace(reference, reference[:1] + control + reference[1:], 1), 1)
                    with self.assertRaisesRegex(ValueError, "adapter guide contains C0 control characters"):
                        validate_guide(invalid)

    def test_documented_adapters_and_templates_pass(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        self.assertTrue(validate_guide(text))

    def test_guide_without_final_newline_passes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        self.assertTrue(validate_guide(text[:-1] if text.endswith("\n") else text))

    def test_guide_without_final_crlf_or_cr_terminator_passes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        crlf = text.replace("\n", "\r\n")[:-2]
        cr = text.replace("\n", "\r")[:-1]
        for variant in (crlf, cr):
            with self.subTest(ending=repr(variant[-10:])):
                self.assertTrue(validate_guide(variant))

    def test_guide_with_crlf_line_endings_passes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        self.assertTrue(validate_guide(text.replace("\n", "\r\n")))

    def test_guide_with_cr_line_endings_passes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        self.assertTrue(validate_guide(text.replace("\n", "\r")))

    def test_guide_with_mixed_cr_lf_and_crlf_passes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        mixed = text.replace("\n", "\r", 1).replace("\n", "\r\n", 1)
        self.assertTrue(validate_guide(mixed))

    def test_guide_with_mixed_lf_and_crlf_line_endings_passes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        mixed = text.replace("```markdown\n# Project instructions", "```markdown\r\n# Project instructions", 1)
        self.assertTrue(validate_guide(mixed))

    def test_shared_example_with_mixed_lf_and_crlf_passes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        mixed = text.replace("```markdown\nRead and follow .agent/spec.md.", "```markdown\r\nRead and follow .agent/spec.md.", 1)
        self.assertTrue(validate_guide(mixed))

    def test_entry_examples_with_crlf_body_and_closing_fences_pass(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        variants = (
            text.replace("# Project instructions\n\n@.agent/spec.md", "# Project instructions\r\n\n@.agent/spec.md", 1),
            text.replace("@.agent/spec.md\n```", "@.agent/spec.md\r\n```", 1),
            text.replace("Read and follow .agent/spec.md.\n```", "Read and follow .agent/spec.md.\r\n```", 1),
        )
        for variant in variants:
            with self.subTest(variant=variant[-60:]):
                self.assertTrue(validate_guide(variant))

    def test_each_entry_example_accepts_mixed_cr_lf_and_crlf(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        claude = text.replace(fence + "markdown\n# Project instructions", fence + "markdown\r\n# Project instructions", 1)
        claude = claude.replace("# Project instructions\n\n@.agent/spec.md", "# Project instructions\r\n\n@.agent/spec.md", 1)
        claude = claude.replace("@.agent/spec.md\n" + fence, "@.agent/spec.md\r" + fence, 1)
        shared = text.replace(fence + "markdown\nRead and follow .agent/spec.md.", fence + "markdown\r\nRead and follow .agent/spec.md.", 1)
        shared = shared.replace("Read and follow .agent/spec.md.\n" + fence, "Read and follow .agent/spec.md.\r" + fence, 1)
        for variant in (claude, shared):
            with self.subTest(variant=variant[-70:]):
                self.assertTrue(validate_guide(variant))

    def test_each_entry_example_accepts_cr_only_internal_lines(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        claude = text.replace("# Project instructions\n\n@.agent/spec.md", "# Project instructions\r\r@.agent/spec.md", 1)
        claude = claude.replace("@.agent/spec.md\n```", "@.agent/spec.md\r```", 1)
        shared = text.replace("Read and follow .agent/spec.md.\n```", "Read and follow .agent/spec.md.\r```", 1)
        for variant in (claude, shared):
            with self.subTest(variant=variant[-70:]):
                self.assertTrue(validate_guide(variant))

    def test_missing_adapter_is_rejected(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing agent entries"):
            validate_guide(text.replace("| Cursor |", "| Editor |"))

    def test_missing_spec_reference_is_rejected(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing Claude Code spec reference"):
            validate_guide(text.replace("@.agent/spec.md", "spec.md"))

    def test_handoff_keeps_authorization_out_of_adapter_and_requires_unified_check(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        self.assertTrue(validate_guide(text))
        invalid = text.replace("自动执行仍由项目配置的授权规则决定，不由适配器引用开启。", "")
        with self.assertRaisesRegex(ValueError, "missing adapter authorization boundary"):
            validate_guide(invalid)

    def test_missing_spec_path_has_recovery_guidance(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        self.assertTrue(validate_guide(text))
        invalid = text.replace("修正引用路径或恢复 `.agent/spec.md` 后重新运行校验", "忽略后继续")
        with self.assertRaisesRegex(ValueError, "missing recoverable spec path guidance"):
            validate_guide(invalid)

    def test_adapter_reference_has_stable_root_relative_base(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        self.assertTrue(validate_guide(text))
        invalid = text.replace("以仓库根目录为基准", "以启动目录为基准")
        with self.assertRaisesRegex(ValueError, "missing stable adapter path base"):
            validate_guide(invalid)

    def test_each_agent_table_row_must_contain_its_spec_reference(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        for agent in ("Codex", "Pi", "Cursor"):
            with self.subTest(agent=agent):
                invalid = chr(10).join(
                    f"| {agent} | 项目指令文件 | invalid reference |" if line.startswith(f"| {agent} |") else line
                    for line in text.splitlines()
                )
                with self.assertRaisesRegex(ValueError, f"agent rows missing root-relative spec reference: .*{agent}"):
                    validate_guide(invalid)

    def test_agent_reference_cell_must_match_exactly(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        invalid = text.replace(
            "Read and follow .agent/spec.md.",
            "Read and follow .agent/spec.md. extra",
            1,
        )
        with self.assertRaisesRegex(ValueError, "agent rows have incorrect spec reference: Codex"):
            validate_guide(invalid)

    def test_each_agent_reference_mapping_rejects_extra_text(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        references = (
            ("Claude Code", "@.agent/spec.md"),
            ("Codex", "Read and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md."),
        )
        for agent, reference in references:
            with self.subTest(agent=agent):
                lines = text.splitlines()
                index = next(index for index, line in enumerate(lines) if line.startswith(f"| {agent} |"))
                lines[index] = lines[index].replace(reference, reference + " extra", 1)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect spec reference: {agent}"):
                    validate_guide(chr(10).join(lines))

    def test_each_agent_reference_requires_single_inline_code_span(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        tick = chr(96)
        references = (
            ("Claude Code", "@.agent/spec.md"),
            ("Codex", "Read and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md."),
        )
        for agent, reference in references:
            with self.subTest(agent=agent):
                lines = text.splitlines()
                index = next(index for index, line in enumerate(lines) if line.startswith(f"| {agent} |"))
                lines[index] = lines[index].replace(reference, tick * 2 + reference + tick * 2, 1)
                with self.assertRaisesRegex(ValueError, f"agent rows must use single inline code spans: {agent}"):
                    validate_guide(chr(10).join(lines))

    def test_each_agent_reference_rejects_unpaired_backticks(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        tick = chr(96)
        references = (
            ("Claude Code", "@.agent/spec.md"),
            ("Codex", "Read and follow .agent/spec.md."),
            ("Pi", "Read and follow .agent/spec.md."),
            ("Cursor", "Read and follow .agent/spec.md."),
        )
        for agent, reference in references:
            for changed in (reference + tick, tick + reference):
                with self.subTest(agent=agent, changed=changed):
                    lines = text.splitlines()
                    index = next(index for index, line in enumerate(lines) if line.startswith(f"| {agent} |"))
                    lines[index] = lines[index].replace(tick + reference + tick, changed, 1)
                    with self.assertRaisesRegex(ValueError, f"agent rows must use single inline code spans: {agent}"):
                        validate_guide(chr(10).join(lines))

    def test_standalone_examples_must_match_table_references(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        index = lines.index("@.agent/spec.md")
        lines[index] = "@spec.md"
        with self.assertRaisesRegex(ValueError, "Claude Code example does not match its table reference"):
            validate_guide(chr(10).join(lines))

    def test_claude_example_must_be_a_complete_markdown_code_block(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        invalid = text.replace("```markdown\n# Project instructions", "# Project instructions", 1)
        with self.assertRaisesRegex(ValueError, "Claude Code example does not match its table reference"):
            validate_guide(invalid)

    def test_claude_example_requires_a_closing_fence(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        invalid = text.replace("@.agent/spec.md\n```", "@.agent/spec.md", 1)
        with self.assertRaisesRegex(ValueError, "Claude Code example does not match its table reference"):
            validate_guide(invalid)

    def test_shared_example_must_match_table_reference(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        index = lines.index("Read and follow .agent/spec.md.")
        lines[index] = "Read and follow spec.md."
        with self.assertRaisesRegex(ValueError, "shared agent example does not match its table reference"):
            validate_guide(chr(10).join(lines))

    def test_shared_example_must_be_a_complete_markdown_code_block(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        invalid = text.replace("```markdown\nRead and follow .agent/spec.md.", "Read and follow .agent/spec.md.", 1)
        with self.assertRaisesRegex(ValueError, "shared agent example does not match its table reference"):
            validate_guide(invalid)

    def test_shared_example_requires_a_closing_fence(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        invalid = text.replace("Read and follow .agent/spec.md.\n```", "Read and follow .agent/spec.md.", 1)
        with self.assertRaisesRegex(ValueError, "shared agent example does not match its table reference"):
            validate_guide(invalid)

    def test_standalone_entry_examples_must_not_be_duplicated(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        examples = (
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/spec.md.\n" + fence, "shared agent example"),
        )
        for example, diagnostic in examples:
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text + "\n\n" + example)

    def test_drifted_duplicate_entry_examples_are_rejected(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        examples = (
            (fence + "markdown\n# Project instructions\n\n@.agent/other-spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/other-spec.md.\n" + fence, "shared agent example"),
        )
        for example, diagnostic in examples:
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text + "\n\n" + example)

    def test_unclosed_duplicate_examples_do_not_consume_later_fences(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        cases = (
            (fence + "markdown\n# Project instructions\n\n@.agent/wrong.md\n", "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/wrong.md.\n", "shared agent example"),
        )
        for unclosed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                later_fence = unclosed + fence + "markdown\n# unrelated later block\n" + fence
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text + "\n\n" + later_fence)

    def test_entry_examples_reject_fences_with_extra_backticks(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        examples = (
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/spec.md.\n" + fence, "shared agent example"),
        )
        for block, diagnostic in examples:
            with self.subTest(diagnostic=diagnostic):
                malformed_blocks = (
                    block.replace(fence + "markdown", chr(96) + fence + "markdown", 1),
                    block[:-len(fence)] + chr(96) + fence,
                )
                for malformed in malformed_blocks:
                    with self.subTest(malformed=malformed[:20]):
                        invalid = text.replace(block, malformed, 1)
                        with self.assertRaisesRegex(ValueError, diagnostic):
                            validate_guide(invalid)

    def test_entry_examples_reject_fence_whitespace(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        examples = (
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/spec.md.\n" + fence, "shared agent example"),
        )
        for block, diagnostic in examples:
            malformed_blocks = (
                block.replace(fence + "markdown", " " + fence + "markdown", 1),
                block.replace(fence + "markdown", fence + "markdown ", 1),
                block[:-len(fence)] + " " + fence,
                block[:-len(fence)] + fence + " ",
            )
            for malformed in malformed_blocks:
                with self.subTest(diagnostic=diagnostic, malformed=malformed[:24]):
                    invalid = text.replace(block, malformed, 1)
                    with self.assertRaisesRegex(ValueError, diagnostic):
                        validate_guide(invalid)

    def test_entry_examples_reject_indented_fences(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        examples = (
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/spec.md.\n" + fence, "shared agent example"),
        )
        for block, diagnostic in examples:
            for indent in (" ", "   ", "    "):
                malformed_blocks = (
                    block.replace(fence + "markdown", indent + fence + "markdown", 1),
                    block[:-len(fence)] + indent + fence,
                )
                for malformed in malformed_blocks:
                    with self.subTest(diagnostic=diagnostic, indent=len(indent), opener=malformed.startswith(indent)):
                        invalid = text.replace(block, malformed, 1)
                        with self.assertRaisesRegex(ValueError, diagnostic):
                            validate_guide(invalid)

    def test_entry_examples_reject_indented_content_lines(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        cases = (
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, fence + "markdown\n # Project instructions\n\n@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, fence + "markdown\n# Project instructions\n\n @.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, fence + "markdown\n# Project instructions\n \n@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/spec.md.\n" + fence, fence + "markdown\n Read and follow .agent/spec.md.\n" + fence, "shared agent example"),
        )
        for original, changed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic, changed=changed):
                invalid = text.replace(original, changed, 1)
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(invalid)

    def test_entry_examples_reject_tab_indented_content(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        fence = chr(96) * 3
        cases = (
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, fence + "markdown\n\t# Project instructions\n\n@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\n# Project instructions\n\n@.agent/spec.md\n" + fence, fence + "markdown\n# Project instructions\n\n\t@.agent/spec.md\n" + fence, "Claude Code example"),
            (fence + "markdown\nRead and follow .agent/spec.md.\n" + fence, fence + "markdown\n\tRead and follow .agent/spec.md.\n" + fence, "shared agent example"),
        )
        for original, changed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text.replace(original, changed, 1))

    def test_claude_example_rejects_duplicate_spec_reference_line(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        original = "```markdown\n# Project instructions\n\n@.agent/spec.md\n```"
        duplicated = "```markdown\n# Project instructions\n\n@.agent/spec.md\n@.agent/spec.md\n```"
        with self.assertRaisesRegex(ValueError, "Claude Code example does not match its table reference"):
            validate_guide(text.replace(original, duplicated, 1))

    def test_shared_example_rejects_duplicate_instruction_line(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        original = "```markdown\nRead and follow .agent/spec.md.\n```"
        duplicated = "```markdown\nRead and follow .agent/spec.md.\nRead and follow .agent/spec.md.\n```"
        with self.assertRaisesRegex(ValueError, "shared agent example does not match its table reference"):
            validate_guide(text.replace(original, duplicated, 1))

    def test_entry_examples_reject_crossed_template_content(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("```markdown\n# Project instructions\n\n@.agent/spec.md\n```", "```markdown\n# Project instructions\n\nRead and follow .agent/spec.md.\n```", "Claude Code example"),
            ("```markdown\nRead and follow .agent/spec.md.\n```", "```markdown\n# Project instructions\n```", "Claude Code example"),
        )
        for original, changed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text.replace(original, changed, 1))

    def test_entry_examples_reject_extra_blank_or_explanatory_lines(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("```markdown\n# Project instructions\n\n@.agent/spec.md\n```", "```markdown\n# Project instructions\n\n\n@.agent/spec.md\n```", "Claude Code example"),
            ("```markdown\n# Project instructions\n\n@.agent/spec.md\n```", "```markdown\n# Project instructions\n\n@.agent/spec.md\nFollow project rules.\n```", "Claude Code example"),
            ("```markdown\nRead and follow .agent/spec.md.\n```", "```markdown\nRead and follow .agent/spec.md.\n\n```", "shared agent example"),
            ("```markdown\nRead and follow .agent/spec.md.\n```", "```markdown\nRead and follow .agent/spec.md.\nUse the project instructions.\n```", "shared agent example"),
        )
        for original, changed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic, changed=changed):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text.replace(original, changed, 1))

    def test_entry_examples_reject_whitespace_only_content_lines(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("```markdown\n# Project instructions\n\n@.agent/spec.md\n```", "```markdown\n# Project instructions\n\t\n@.agent/spec.md\n```", "Claude Code example"),
            ("```markdown\nRead and follow .agent/spec.md.\n```", "```markdown\n \nRead and follow .agent/spec.md.\n```", "shared agent example"),
            ("```markdown\nRead and follow .agent/spec.md.\n```", "```markdown\n\t\nRead and follow .agent/spec.md.\n```", "shared agent example"),
        )
        for original, changed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic, changed=changed):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text.replace(original, changed, 1))

    def test_entry_examples_reject_trailing_content_whitespace(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("```markdown\n# Project instructions\n\n@.agent/spec.md\n```", "```markdown\n# Project instructions \n\n@.agent/spec.md\n```", "Claude Code example"),
            ("```markdown\n# Project instructions\n\n@.agent/spec.md\n```", "```markdown\n# Project instructions\n\n@.agent/spec.md \n```", "Claude Code example"),
            ("```markdown\nRead and follow .agent/spec.md.\n```", "```markdown\nRead and follow .agent/spec.md. \n```", "shared agent example"),
        )
        for original, changed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic, changed=changed):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text.replace(original, changed, 1))

    def test_entry_examples_require_markdown_fence_labels(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        cases = (
            ("```markdown\n# Project instructions", "```text\n# Project instructions", "Claude Code example"),
            ("```markdown\nRead and follow .agent/spec.md.", "```text\nRead and follow .agent/spec.md.", "shared agent example"),
        )
        for original, changed, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                with self.assertRaisesRegex(ValueError, diagnostic):
                    validate_guide(text.replace(original, changed, 1))

    def test_agent_name_must_match_its_project_entry(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        invalid = chr(10).join(
            line.replace("AGENTS.md", "README.md") if line.startswith("| Codex |") else line
            for line in text.splitlines()
        )
        with self.assertRaisesRegex(ValueError, "agent rows have incorrect project entry: Codex"):
            validate_guide(invalid)

    def test_each_agent_project_entry_mapping_rejects_extra_text(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        for agent in ("Claude Code", "Codex", "Pi", "Cursor"):
            with self.subTest(agent=agent):
                lines = text.splitlines()
                index = next(index for index, line in enumerate(lines) if line.startswith(f"| {agent} |"))
                cells = lines[index].split("|")
                cells[2] += " extra"
                lines[index] = "|".join(cells)
                with self.assertRaisesRegex(ValueError, f"agent rows have incorrect project entry: {agent}"):
                    validate_guide(chr(10).join(lines))

    def test_project_entry_cell_must_match_exactly(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        index = next(index for index, line in enumerate(lines) if line.startswith("| Codex |"))
        cells = lines[index].split("|")
        cells[2] = cells[2].replace("AGENTS.md", "AGENTS.md extra")
        lines[index] = "|".join(cells)
        with self.assertRaisesRegex(ValueError, "agent rows have incorrect project entry: Codex"):
            validate_guide(chr(10).join(lines))

    def test_project_and_reference_cells_require_single_inline_code_spans(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        malformed = (
            text.replace(chr(96) + "AGENTS.md" + chr(96), chr(96) * 2 + "AGENTS.md" + chr(96) * 2, 1),
            text.replace(
                chr(96) + "Read and follow .agent/spec.md." + chr(96),
                chr(96) * 2 + "Read and follow .agent/spec.md." + chr(96) * 2,
                1,
            ),
        )
        for invalid in malformed:
            with self.subTest(invalid=invalid[:40]):
                with self.assertRaisesRegex(ValueError, "agent rows must use single inline code spans: Codex"):
                    validate_guide(invalid)

    def test_project_and_reference_cells_reject_unpaired_backticks(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        tick = chr(96)
        malformed = (
            text.replace(tick + "AGENTS.md" + tick, "AGENTS.md" + tick, 1),
            text.replace(
                tick + "Read and follow .agent/spec.md." + tick,
                tick + "Read and follow .agent/spec.md.",
                1,
            ),
        )
        for invalid in malformed:
            with self.subTest(invalid=invalid[:40]):
                with self.assertRaisesRegex(ValueError, "agent rows must use single inline code spans: Codex"):
                    validate_guide(invalid)

    def test_each_agent_project_entry_requires_its_documented_markup(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        tick = chr(96)
        entries = (("Claude Code", "CLAUDE.md"), ("Codex", "AGENTS.md"),
                   ("Pi", "项目指令文件"), ("Cursor", "项目指令文件"))
        for agent, entry in entries:
            with self.subTest(agent=agent):
                lines = text.splitlines()
                index = next(index for index, line in enumerate(lines) if line.startswith(f"| {agent} |"))
                cells = lines[index].split("|")
                if entry == "项目指令文件":
                    cells[2] = tick + cells[2].strip() + tick
                else:
                    cells[2] = cells[2].replace(tick, "")
                lines[index] = "|".join(cells)
                with self.assertRaisesRegex(ValueError, f"agent rows must use single inline code spans: {agent}"):
                    validate_guide(chr(10).join(lines))

    def test_duplicate_agent_rows_are_rejected(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        row = next(line for line in lines if line.startswith("| Codex |"))
        lines.insert(lines.index(row) + 1, row.replace("AGENTS.md", "OTHER.md"))
        with self.assertRaisesRegex(ValueError, "agent rows must be unique: Codex"):
            validate_guide(chr(10).join(lines))

    def test_agent_rows_require_exactly_three_columns(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| Codex |"))
        malformed = "| Codex | " + chr(96) + "AGENTS.md" + chr(96) + " |"
        with self.assertRaisesRegex(ValueError, "agent rows must have exactly 3 columns: Codex"):
            validate_guide(text.replace(row, malformed, 1))

    def test_agent_rows_reject_extra_columns(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| Codex |"))
        malformed = row[:-1] + " | Extra |"
        with self.assertRaisesRegex(ValueError, "agent rows must have exactly 3 columns: Codex"):
            validate_guide(text.replace(row, malformed, 1))

    def test_adapter_table_header_requires_expected_names_and_order(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        header = "| Agent | 项目入口示例 | 引用内容 |"
        for replacement in ("| Tool | 项目入口示例 | 引用内容 |", "| Agent | 引用内容 | 项目入口示例 |"):
            with self.subTest(replacement=replacement):
                with self.assertRaisesRegex(ValueError, "adapter table header must be"):
                    validate_guide(text.replace(header, replacement, 1))

    def test_agent_rows_require_both_outer_pipes(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| Codex |"))
        missing_left = text.replace(row, row[1:], 1)
        with self.assertRaisesRegex(ValueError, "missing agent entries: Codex"):
            validate_guide(missing_left)
        missing_right = text.replace(row, row[:-1], 1)
        with self.assertRaisesRegex(ValueError, "agent rows must end with \\|: Codex"):
            validate_guide(missing_right)

    def test_adapter_table_separator_requires_three_valid_columns(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        separator = "|---|---|---|"
        for invalid_separator in ("|---|---|", "|---|--x|---|", "---|---|---|"):
            with self.subTest(separator=invalid_separator):
                invalid = text.replace(separator, invalid_separator, 1)
                with self.assertRaisesRegex(ValueError, "adapter table separator must contain three valid columns"):
                    validate_guide(invalid)

    def test_adapter_table_separator_accepts_alignment_and_rejects_bad_colons(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        separator = "|---|---|---|"
        self.assertTrue(validate_guide(text.replace(separator, "|:---|---:|:---:|", 1)))
        invalid = text.replace(separator, "|::---|---:|:---:|", 1)
        with self.assertRaisesRegex(ValueError, "adapter table separator must contain three valid columns"):
            validate_guide(invalid)

    def test_adapter_table_separator_requires_at_least_three_hyphens_per_column(self):
        text = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        separator = "|---|---|---|"
        self.assertTrue(validate_guide(text.replace(separator, "|---|----|-----|", 1)))
        invalid = text.replace(separator, "|---|--|-----|", 1)
        with self.assertRaisesRegex(ValueError, "adapter table separator must contain three valid columns"):
            validate_guide(invalid)


if __name__ == "__main__":
    unittest.main()
