import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import template_sync
from template_sync import synchronize

RUNS = Path(__file__).resolve().parents[1] / ".test-runs"


class TemplateSyncTests(unittest.TestCase):
    def project(self):
        return Path(tempfile.mkdtemp(dir=RUNS, prefix="templates-"))

    def test_repository_templates_are_current(self):
        self.assertEqual(synchronize(template_sync.TEMPLATES), [])

    def test_missing_templates_check_is_read_only_and_sync_is_idempotent(self):
        root = self.project() / "templates"
        missing = synchronize(root)
        self.assertEqual(len(missing), 4)
        self.assertFalse(root.exists())
        self.assertEqual(synchronize(root, write=True), missing)
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in root.iterdir()}
        self.assertEqual(synchronize(root, write=True), [])
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in root.iterdir()})

    def test_drift_check_returns_failure_without_writing_and_sync_repairs(self):
        root = self.project()
        synchronize(root, write=True)
        entry = root / "AGENTS.md"
        canonical = entry.read_bytes()
        drifted = canonical.replace(b"observe", b"auto")
        entry.write_bytes(drifted)
        with patch.object(template_sync, "TEMPLATES", root), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(template_sync.main(["--check"]), 1)
            self.assertIn("drift: AGENTS.md", output.getvalue())
            self.assertEqual(entry.read_bytes(), drifted)
            self.assertEqual(template_sync.main(["--write"]), 0)
            self.assertEqual(template_sync.main(["--check"]), 0)
        self.assertEqual(entry.read_bytes(), canonical)

    def test_late_conflict_is_rejected_before_any_write(self):
        root = self.project()
        (root / "README-片段.md").mkdir()
        with self.assertRaises(ValueError):
            synchronize(root, write=True)
        self.assertEqual({p.name for p in root.iterdir()}, {"README-片段.md"})
