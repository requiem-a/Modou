import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
from install import install_entries, main
from template_sync import synchronize

RUNS = Path(__file__).resolve().parents[1] / ".test-runs"


class UpdateTests(unittest.TestCase):
    def project(self):
        return Path(tempfile.mkdtemp(dir=RUNS, prefix="updates-"))

    def assert_check_error(self, root, diagnostic):
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                main([str(root), "--check-updates"])
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn(diagnostic, err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_source_drift_rejects_check_without_creating_target(self):
        source = self.project()
        synchronize(source, write=True)
        entry = source / "README-片段.md"
        entry.write_bytes(entry.read_bytes().replace(b"observe", b"auto"))
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in source.iterdir()}
        target = self.project() / "missing"
        with patch.object(install, "TEMPLATES", source):
            self.assert_check_error(target, "源模板存在漂移")
        self.assertFalse(target.exists())
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in source.iterdir()})

    def test_invalid_target_entry_rejects_check_without_mutation(self):
        for kind, diagnostic in (("encoding", "安装失败:"),
                                 ("directory", "入口不是普通文件"),
                                 ("parent-file", "入口父路径不是目录"),
                                 ("symlink", "符号链接")):
            with self.subTest(kind=kind):
                root = self.project()
                (root / "AGENTS.md").write_bytes(b"# Keep local rules\n")
                if kind == "encoding":
                    (root / "CLAUDE.md").write_bytes(b"\xff")
                elif kind == "directory":
                    (root / "CLAUDE.md").mkdir()
                elif kind == "parent-file":
                    (root / ".cursor").write_bytes(b"keep configuration")
                else:
                    (root / "CLAUDE.md").symlink_to(root / "AGENTS.md")

                def snapshot():
                    return {str(p.relative_to(root)):
                            ("link", p.readlink()) if p.is_symlink() else
                            ("file", p.read_bytes(), p.stat().st_mtime_ns)
                            if p.is_file() else ("directory",)
                            for p in root.rglob("*")}

                before = snapshot()
                self.assert_check_error(root, diagnostic)
                self.assertEqual(snapshot(), before)

    def test_current_templates_return_zero(self):
        root = self.project()
        install_entries(root)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([str(root), "--check-updates"]), 0)
        self.assertEqual(out.getvalue().count("current:"), 4)

    def test_custom_readme_is_reported_without_overwrite(self):
        root = self.project()
        readme = root / "README.md"
        readme.write_bytes(b"# Custom documentation\n")
        install_entries(root)
        snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                    for p in root.rglob("*") if p.is_file()}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([str(root), "--check-updates"]), 1)
        self.assertIn("different: README.md", out.getvalue())
        self.assertEqual(snapshot, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                    for p in root.rglob("*") if p.is_file()})

    def test_missing_target_and_conflicting_modes_do_not_write(self):
        root = self.project() / "missing"
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([str(root), "--check-updates"]), 1)
        self.assertEqual(out.getvalue().count("missing:"), 4)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                main([str(root), "--check-updates", "--dry-run"])
        self.assertEqual(raised.exception.code, 2)
        self.assertFalse(root.exists())
