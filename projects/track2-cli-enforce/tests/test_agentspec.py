import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class InitTests(unittest.TestCase):
    def setUp(self):
        # Tests stay inside this checkout, including temporary project data.
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(CLI), *args], cwd=self.root,
            text=True, capture_output=True, check=False,
        )

    def test_init_creates_layout_and_entry_references(self):
        result = self.run_cli("init")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("tasks", "reports"):
            self.assertTrue((self.root / ".agent" / name).is_dir())
        self.assertEqual(
            json.loads((self.root / ".agent/sessions.json").read_text()),
            {"sessions": {}},
        )
        self.assertEqual(json.loads((self.root / ".agent/domains.json").read_text()),
                         {"domains": []})
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), b"")
        self.assertEqual((self.root / ".agent/blackboard.head").read_text(), "0" * 64 + "\n")
        self.assertEqual(json.loads((self.root / ".agent/control.json").read_text()),
                         {"stopped": False, "reason": None})
        self.assertTrue((self.root / ".agent/spec.md").read_text(encoding="utf-8"))
        for name in ("AGENTS.md", "CLAUDE.md"):
            self.assertIn(".agent/spec.md", (self.root / name).read_text(encoding="utf-8"))

    def test_repeated_init_preserves_all_files_exactly(self):
        self.assertEqual(self.run_cli("init").returncode, 0)
        (self.root / ".agent/blackboard.jsonl").write_text('{"existing": true}\n')
        (self.root / ".agent/spec.md").write_text("Custom specification\n")
        (self.root / ".agent/domains.json").write_text('{"domains":["数据"]}')
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        result = self.run_cli("init")
        self.assertEqual(result.returncode, 0, result.stderr)
        after = {p.relative_to(self.root): p.read_bytes()
                 for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_existing_entry_content_is_preserved_and_reference_added_once(self):
        entry = self.root / "AGENTS.md"
        entry.write_text("Existing instructions", encoding="utf-8")
        for _ in range(2):
            result = self.run_cli("init")
            self.assertEqual(result.returncode, 0, result.stderr)
        content = entry.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("Existing instructions\n"))
        self.assertEqual(content.count("请遵循"), 1)

    def test_path_conflicts_are_rejected_before_writes(self):
        for name in (".agent", ".agent/tasks", ".agent/reports",
                     ".agent/spec.md", ".agent/sessions.json",
                     ".agent/blackboard.jsonl", ".agent/blackboard.head", ".agent/control.json",
                     ".agent/.agentspec.lock", ".agent/domains.json",
                     "AGENTS.md", "CLAUDE.md"):
            with self.subTest(path=name), tempfile.TemporaryDirectory(dir=self.root) as tmp:
                project = Path(tmp)
                path = project / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if name in (".agent", ".agent/tasks", ".agent/reports"):
                    path.write_text("occupied")
                else:
                    path.mkdir()
                before = set(project.rglob("*"))
                result = subprocess.run(
                    [sys.executable, str(CLI), "init"], cwd=project,
                    text=True, capture_output=True, check=False,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("required:", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(set(project.rglob("*")), before)

    def test_unknown_command_is_rejected(self):
        result = self.run_cli("unknown")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid choice", result.stderr)
        self.assertFalse((self.root / ".agent").exists())


if __name__ == "__main__":
    unittest.main()
