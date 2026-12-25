import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from install import TEMPLATES, install_entries, main

RUNS = Path(__file__).resolve().parents[1] / ".test-runs"
TARGETS = (".agent/verify/VERIFY.md", ".agent/ROLE-MAP.md")


class StandaloneInstallTests(unittest.TestCase):
    def project(self):
        return Path(tempfile.mkdtemp(dir=RUNS, prefix="standalone-"))

    def test_custom_templates_are_never_opened_for_write(self):
        root = self.project()
        install_entries(root)
        for relative in TARGETS:
            (root / relative).write_bytes("# 项目本地策略\r\n".encode("utf-8"))
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in root.rglob("*") if p.is_file()}
        original_open = Path.open

        def read_only_open(path, mode="r", *args, **kwargs):
            if any(flag in mode for flag in "wax+"):
                self.fail(f"existing project opened for write: {path}")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", read_only_open):
            for mode in ([], ["--dry-run"], ["--check-updates"]):
                with self.subTest(mode=mode), \
                        contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main([str(root)] + mode),
                                     1 if mode == ["--check-updates"] else 0)
                    for relative in TARGETS:
                        self.assertIn(f"different: {relative}", out.getvalue())
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in root.rglob("*") if p.is_file()})

    def test_invalid_utf8_in_standalone_file_blocks_all_modes_before_write(self):
        for relative in TARGETS:
            for mode in ({}, {"dry_run": True}, {"check_updates": True}):
                for payload in (b"\xff", b"# Policy\n\xe4\xb8", b"# Policy\n\xe4A"):
                    with self.subTest(relative=relative, mode=mode, payload=payload):
                        root = self.project()
                        entry = root / relative
                        entry.parent.mkdir(parents=True)
                        entry.write_bytes(payload)
                        before = entry.stat().st_mtime_ns
                        with self.assertRaises(UnicodeDecodeError) as native:
                            payload.decode("utf-8")
                        with self.assertRaises(UnicodeDecodeError) as actual:
                            install_entries(root, **mode)
                        for attribute in ("encoding", "object", "start", "end"):
                            self.assertEqual(getattr(actual.exception, attribute),
                                             getattr(native.exception, attribute))
                        self.assertIn(relative, actual.exception.reason)
                        self.assertIn(native.exception.reason, actual.exception.reason)
                        self.assertIsInstance(actual.exception.__cause__, UnicodeDecodeError)
                        self.assertEqual(entry.read_bytes(), payload)
                        self.assertEqual(entry.stat().st_mtime_ns, before)
                        self.assertFalse((root / "AGENTS.md").exists())

    def test_standalone_directory_conflict_rejects_entire_install(self):
        for relative in TARGETS:
            with self.subTest(relative=relative):
                root = self.project()
                (root / relative).mkdir(parents=True)
                with contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as raised:
                        main([str(root)])
                self.assertEqual(raised.exception.code, 1)
                self.assertIn(relative, err.getvalue())
                self.assertEqual(out.getvalue(), "")
                self.assertTrue((root / relative).is_dir())
                self.assertFalse((root / "AGENTS.md").exists())

    def test_update_states_use_decided_paths_without_creating_missing_files(self):
        for relative in TARGETS:
            for state in ("missing", "current", "different"):
                with self.subTest(relative=relative, state=state):
                    root = self.project()
                    entry = root / relative
                    if state != "missing":
                        entry.parent.mkdir(parents=True)
                        content = ((TEMPLATES / entry.name).read_bytes()
                                   if state == "current" else b"# Project-specific policy\n")
                        entry.write_bytes(content)
                    before = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                              for p in root.rglob("*") if p.is_file()}
                    changes = install_entries(root, check_updates=True)
                    self.assertEqual(dict((p, a) for a, p in changes)[relative], state)
                    self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                              for p in root.rglob("*") if p.is_file()})
                    self.assertFalse((root / "AGENTS.md").exists())

    def test_standalone_symlink_paths_are_rejected_before_any_write(self):
        for relative in TARGETS:
            for parent_link in (False, True):
                with self.subTest(relative=relative, parent_link=parent_link):
                    root = self.project()
                    victim = root / "local-victim"
                    victim.mkdir()
                    (victim / "keep.md").write_bytes(b"keep unchanged")
                    entry = root / relative
                    if parent_link:
                        (root / ".agent").symlink_to(victim, target_is_directory=True)
                    else:
                        entry.parent.mkdir(parents=True)
                        entry.symlink_to(victim / "keep.md")
                    for mode in ({}, {"dry_run": True}, {"check_updates": True}):
                        with self.subTest(mode=mode):
                            with self.assertRaisesRegex(ValueError, "符号链接"):
                                install_entries(root, **mode)
                    self.assertEqual((victim / "keep.md").read_bytes(), b"keep unchanged")
                    self.assertEqual({p.name for p in victim.iterdir()}, {"keep.md"})
                    self.assertFalse((root / "AGENTS.md").exists())
