import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
import template_sync

RUNS = Path(__file__).resolve().parents[1] / ".test-runs"


class CliErrorTests(unittest.TestCase):
    def project(self):
        return Path(tempfile.mkdtemp(dir=RUNS, prefix="cli-errors-"))

    def assert_failure(self, main, args, code):
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                main(args)
        self.assertEqual(raised.exception.code, code)
        self.assertEqual(out.getvalue(), "")
        self.assertTrue(err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_invalid_arguments_reject_before_execution(self):
        target = self.project() / "target"
        for args in ([], [str(target), "--unknown"], [str(target), "--dry"]):
            with self.subTest(tool="install", args=args), \
                    patch.object(install, "install_entries") as execute:
                self.assert_failure(install.main, args, 2)
                execute.assert_not_called()
        for args in ([], ["--check", "--write"], ["--che"], ["--unknown"]):
            with self.subTest(tool="sync", args=args), \
                    patch.object(template_sync, "synchronize") as execute:
                self.assert_failure(template_sync.main, args, 2)
                execute.assert_not_called()
        self.assertFalse(target.exists())

    def test_source_file_types_reject_without_writes(self):
        for kind in ("directory", "symlink"):
            with self.subTest(kind=kind):
                root = self.project()
                source, target = root / "templates", root / "target"
                source.mkdir()
                for name in template_sync.HEADINGS:
                    if name != "README-片段.md":
                        (source / name).write_bytes(
                            (template_sync.TEMPLATES / name).read_bytes())
                conflict = source / "README-片段.md"
                if kind == "directory":
                    conflict.mkdir()
                else:
                    conflict.symlink_to(source / "AGENTS.md")
                before = {p.name: p.read_bytes() for p in source.iterdir()
                          if p.is_file() and not p.is_symlink()}
                for dry_run in (False, True):
                    with patch.object(install, "TEMPLATES", source):
                        self.assert_failure(install.main, [str(target)] +
                                            (["--dry-run"] if dry_run else []), 1)
                    self.assertFalse(target.exists())
                for mode in ("--check", "--write"):
                    with patch.object(template_sync, "TEMPLATES", source):
                        self.assert_failure(template_sync.main, [mode], 1)
                self.assertEqual(before, {p.name: p.read_bytes()
                                         for p in source.iterdir()
                                         if p.is_file() and not p.is_symlink()})
                self.assertTrue(conflict.is_symlink() if kind == "symlink"
                                else conflict.is_dir())
