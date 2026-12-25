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
        for kind, diagnostic in (("encoding", "读取入口 CLAUDE.md 失败"),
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
        self.assertEqual(out.getvalue().count("current:"), 8)

    def test_bom_and_newline_differences_are_reported_without_normalization(self):
        for relative in install.ENTRIES.values():
            for style in ("bom", "crlf", "bom-crlf"):
                with self.subTest(relative=relative, style=style):
                    root = self.project()
                    install_entries(root)
                    self.assertTrue(all(action == "current" for action, _ in
                                        install_entries(root, check_updates=True)))
                    entry = root / relative
                    canonical = entry.read_bytes()
                    changed = canonical.replace(b"\n", b"\r\n") if "crlf" in style else canonical
                    if "bom" in style:
                        changed = b"\xef\xbb\xbf" + changed
                    self.assertNotEqual(changed, canonical)
                    entry.write_bytes(changed)
                    before = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                              for p in root.rglob("*") if p.is_file()}
                    original_open = Path.open

                    def read_only_open(path, mode="r", *args, **kwargs):
                        if any(flag in mode for flag in "wax+"):
                            self.fail(f"update check opened for write: {path}")
                        return original_open(path, mode, *args, **kwargs)

                    with patch.object(Path, "open", read_only_open), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(main([str(root), "--check-updates"]), 1)
                    expected = {f"different: {relative}"}
                    expected.update(f"current: {path}" for path in install.ENTRIES.values()
                                    if path != relative)
                    self.assertEqual(set(out.getvalue().splitlines()), expected)
                    self.assertEqual(err.getvalue(), "")
                    self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                              for p in root.rglob("*") if p.is_file()})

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

    def test_update_check_flags_missing_first_read_gate_without_rewriting(self):
        for relative in ("AGENTS.md", "GEMINI.md"):
            with self.subTest(relative=relative):
                root = self.project()
                install_entries(root)
                entry = root / relative
                current = entry.read_bytes()
                stale = current.replace("读取的原始文件字节计算 SHA-256".encode(),
                                        "登记哈希".encode())
                self.assertNotEqual(stale, current)
                entry.write_bytes(stale)
                snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                            for p in root.rglob("*") if p.is_file()}

                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main([str(root), "--check-updates"]), 1)
                self.assertIn(f"different: {relative}", out.getvalue())
                self.assertEqual(snapshot, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                            for p in root.rglob("*") if p.is_file()})

    def test_missing_target_and_conflicting_modes_do_not_write(self):
        root = self.project() / "missing"
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([str(root), "--check-updates"]), 1)
        self.assertEqual(out.getvalue().count("missing:"), 8)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                main([str(root), "--check-updates", "--dry-run"])
        self.assertEqual(raised.exception.code, 2)
        self.assertFalse(root.exists())
