import contextlib
import errno
import io
import os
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

    def test_sync_preserves_unmanaged_files_directories_and_dangling_links(self):
        root = self.project()
        synchronize(root, write=True)
        notes = root / "local-notes.md"
        notes.write_bytes(b"local notes\r\n\xff")
        backup = root / "AGENTS.md.backup"
        backup.write_bytes(b"original project backup\n")
        nested = root / "local"
        nested.mkdir()
        nested_entry = nested / "AGENTS.md"
        nested_entry.write_bytes(b"nested project rules\n")
        link = root / "local-link.md"
        destination = root / "missing-local-file"
        link.symlink_to(destination)
        unmanaged = (notes, backup, nested_entry)
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in unmanaged}
        directory_before = nested.stat().st_mtime_ns
        link_before = (link.readlink(), link.lstat().st_mtime_ns)
        entry = root / "AGENTS.md"
        canonical = entry.read_bytes()
        entry.write_bytes(b"drift requiring repair\n")
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            if path in (*unmanaged, link, destination):
                self.fail(f"synchronizer accessed unmanaged path: {path}")
            return original_open(path, *args, **kwargs)

        with patch.object(Path, "open", guarded_open):
            self.assertEqual(synchronize(root), ["AGENTS.md"])
            self.assertEqual(synchronize(root, write=True), ["AGENTS.md"])
            self.assertEqual(synchronize(root), [])
        self.assertEqual(entry.read_bytes(), canonical)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in unmanaged})
        self.assertEqual(nested.stat().st_mtime_ns, directory_before)
        self.assertEqual((link.readlink(), link.lstat().st_mtime_ns), link_before)
        self.assertFalse(destination.exists())

    def test_symlink_ancestor_rejects_check_and_write_without_touching_destination(self):
        for existing in (False, True):
            for write in (False, True):
                with self.subTest(existing=existing, write=write):
                    root = self.project()
                    destination = root / "destination"
                    if existing:
                        destination.mkdir()
                        (destination / "local.txt").write_bytes(b"keep")
                    alias = root / "alias"
                    alias.symlink_to(destination, target_is_directory=True)
                    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                              for p in destination.glob("*")}
                    with self.assertRaisesRegex(ValueError, "模板路径包含符号链接"):
                        synchronize(alias / "templates", write=write)
                    self.assertTrue(alias.is_symlink())
                    self.assertEqual(destination.exists(), existing)
                    self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                              for p in destination.glob("*")})

    def test_plain_dotdot_template_directory_remains_synchronizable(self):
        root = self.project()
        (root / "parent").mkdir()
        target = root / "parent" / ".." / "templates"
        self.assertEqual(len(synchronize(target, write=True)), 8)
        self.assertEqual(synchronize(target), [])
        self.assertEqual(len(list((root / "templates").iterdir())), 8)

    def test_missing_dotdot_component_does_not_create_drift_or_extra_directory(self):
        for populated in (False, True):
            with self.subTest(populated=populated):
                root = self.project()
                source = root / "templates"
                if populated:
                    synchronize(source, write=True)
                missing = root / "unused"
                indirect = missing / ".." / "templates"

                def snapshot():
                    return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                            for p in source.glob("*")}

                before = snapshot()
                for write in (False, True):
                    self.assertEqual(len(synchronize(indirect, write=write)),
                                     0 if populated else 8)
                    self.assertFalse(missing.exists())
                    if populated or not write:
                        self.assertEqual(snapshot(), before)
                self.assertEqual(synchronize(source), [])

    def test_normalized_template_directory_file_is_rejected_without_writes(self):
        root = self.project()
        source = root / "templates"
        source.write_bytes(b"preserve local file")
        missing = root / "unused"
        before = (source.read_bytes(), source.stat().st_ino, source.stat().st_mtime_ns)
        for write in (False, True):
            with self.subTest(write=write):
                with self.assertRaisesRegex(ValueError, "模板目录必须是普通目录"):
                    synchronize(missing / ".." / "templates", write=write)
                self.assertEqual((source.read_bytes(), source.stat().st_ino,
                                  source.stat().st_mtime_ns), before)
                self.assertFalse(missing.exists())

    def test_template_directory_with_file_ancestor_is_rejected_without_writes(self):
        root = self.project()
        blocker = root / "not-a-directory"
        blocker.write_bytes(b"keep this file")
        before = (blocker.read_bytes(), blocker.stat().st_mtime_ns, blocker.stat().st_ino)
        for target in (blocker / "templates", blocker / ".." / "templates"):
            for write in (False, True):
                with self.subTest(target=target, write=write), \
                        patch.object(Path, "mkdir") as mkdir, \
                        patch.object(Path, "write_bytes") as write_bytes:
                    with self.assertRaisesRegex(ValueError, "模板父路径不是目录"):
                        synchronize(target, write=write)
                    with patch.object(template_sync, "TEMPLATES", target), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as raised:
                            template_sync.main(["--write" if write else "--check"])
                    self.assertEqual(raised.exception.code, 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn(f"模板父路径不是目录: {blocker}", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    mkdir.assert_not_called()
                    write_bytes.assert_not_called()
                self.assertEqual((blocker.read_bytes(), blocker.stat().st_mtime_ns,
                                  blocker.stat().st_ino), before)
                self.assertFalse((root / "templates").exists())

    def test_dotdot_relative_path_cannot_hide_symlink_ancestor(self):
        root = self.project()
        destination = root / "destination"
        destination.mkdir()
        alias = root / "alias"
        alias.symlink_to(destination, target_is_directory=True)
        link_before = (alias.readlink(), alias.lstat().st_mtime_ns)
        (root / "parent").mkdir()
        for relative in ("alias/../templates", "parent/../alias/templates",
                         "unused/../alias/templates", "unused/../alias/../templates"):
            for write in (False, True):
                with self.subTest(relative=relative, write=write), \
                        patch.object(Path, "cwd", return_value=root), \
                        patch.object(Path, "read_bytes") as reader:
                    with self.assertRaisesRegex(ValueError, "模板路径包含符号链接"):
                        synchronize(Path(relative), write=write)
                    reader.assert_not_called()
                    self.assertTrue(alias.is_symlink())
                    self.assertEqual((alias.readlink(), alias.lstat().st_mtime_ns),
                                     link_before)
                    self.assertFalse((root / "unused").exists())
                    self.assertFalse((root / "templates").exists())
                    self.assertEqual(list(destination.iterdir()), [])

    def test_template_directory_symlink_is_rejected_without_following_target(self):
        root = self.project()
        destination = root / "destination"
        destination.mkdir()
        (destination / "keep.txt").write_bytes(b"keep")
        alias = root / "templates"
        alias.symlink_to(destination, target_is_directory=True)
        before = (destination / "keep.txt").read_bytes()
        for write in (False, True):
            with self.subTest(write=write):
                with self.assertRaisesRegex(ValueError, "模板目录必须是普通目录"):
                    synchronize(alias, write=write)
                self.assertTrue(alias.is_symlink())
                self.assertEqual((destination / "keep.txt").read_bytes(), before)

    def test_dangling_template_directory_symlink_is_rejected(self):
        root = self.project()
        missing = root / "missing"
        alias = root / "templates"
        alias.symlink_to(missing, target_is_directory=True)
        for write in (False, True):
            with self.subTest(write=write):
                with self.assertRaisesRegex(ValueError, "模板目录必须是普通目录"):
                    synchronize(alias, write=write)
                self.assertTrue(alias.is_symlink())
                self.assertEqual(alias.readlink(), missing)
                self.assertFalse(missing.exists())

    def test_template_file_symlink_rejects_before_repairing_prior_drift(self):
        root = self.project()
        synchronize(root, write=True)
        drifted = root / "AGENTS.md"
        drifted.write_bytes(drifted.read_bytes().replace(b"observe", b"auto"))
        role = root / "ROLE-MAP.md"
        backup = root / "ROLE-MAP.saved"
        role.rename(backup)
        role.symlink_to(backup)
        before = {p.name: (p.is_symlink(), p.read_bytes() if not p.is_symlink() else p.readlink())
                  for p in root.iterdir()}
        for write in (False, True):
            with self.subTest(write=write):
                with self.assertRaisesRegex(ValueError, "模板必须是普通文件: ROLE-MAP.md"):
                    synchronize(root, write=write)
                self.assertEqual(before, {p.name: (p.is_symlink(), p.read_bytes() if not p.is_symlink() else p.readlink())
                                          for p in root.iterdir()})

    def test_directory_creation_failure_reports_path_without_template_writes(self):
        for code in (errno.EACCES, errno.ENOSPC):
            with self.subTest(errno=code):
                root = self.project() / "nested/templates"
                error = OSError(code, "simulated directory failure")
                with patch.object(Path, "mkdir", side_effect=error), \
                        patch.object(Path, "write_bytes") as writer:
                    with self.assertRaises(type(error)) as raised:
                        synchronize(root, write=True)
                    writer.assert_not_called()
                self.assertIn(f"创建模板目录 {root} 失败", str(raised.exception))
                self.assertEqual(raised.exception.errno, code)
                self.assertIs(raised.exception.__cause__, error)
                self.assertFalse(root.parent.exists())
                with patch.object(template_sync, "TEMPLATES", root), \
                        patch.object(Path, "mkdir", side_effect=error), \
                        contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as exited:
                        template_sync.main(["--write"])
                self.assertEqual(exited.exception.code, 1)
                self.assertEqual(out.getvalue(), "")
                self.assertIn(str(root), err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual(len(synchronize(root, write=True)), 8)
                self.assertEqual(synchronize(root), [])

    def test_missing_templates_check_is_read_only_and_sync_is_idempotent(self):
        root = self.project() / "templates"
        missing = synchronize(root)
        self.assertEqual(len(missing), 8)
        self.assertFalse(root.exists())
        self.assertEqual(synchronize(root, write=True), missing)
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in root.iterdir()}
        self.assertEqual(synchronize(root, write=True), [])
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in root.iterdir()})

    def test_new_source_appearing_after_preflight_is_preserved(self):
        names = (*template_sync.HEADINGS, "VERIFY.md", "ROLE-MAP.md")
        kinds = ("file", "symlink", "dangling", "directory")
        if hasattr(os, "mkfifo"):
            kinds += ("fifo",)
        cases = ((name, kind) for name in ("AGENTS.md", "ROLE-MAP.md")
                 for kind in kinds)
        for name, kind in cases:
            for cli in (False, True):
                with self.subTest(name=name, kind=kind, cli=cli):
                    source = self.project() / "templates"
                    blocked = source / name
                    destination = source.parent / "local-content.md"
                    if kind == "symlink":
                        destination.write_bytes(b"preserve symlink destination\n")

                    def state(path):
                        if not path.exists() and not path.is_symlink():
                            return None
                        info = path.lstat()
                        if path.is_symlink():
                            content = path.readlink()
                        elif path.is_file():
                            content = path.read_bytes()
                        elif path.is_dir():
                            content = {p.name: state(p) for p in path.iterdir()}
                        else:
                            content = None
                        return (content, info.st_mode, info.st_ino,
                                info.st_size, info.st_mtime_ns)

                    destination_before = state(destination)
                    original_mkdir = Path.mkdir
                    original_open = Path.open
                    fifo_attempts = []
                    before = None

                    def competing_mkdir(path, *args, **kwargs):
                        nonlocal before
                        result = original_mkdir(path, *args, **kwargs)
                        if path == source and before is None:
                            if kind == "file":
                                blocked.write_bytes(b"concurrent local content\n")
                            elif kind == "directory":
                                blocked.mkdir()
                                (blocked / "local-rules.txt").write_bytes(b"keep local\r\n\xff")
                            elif kind == "fifo":
                                os.mkfifo(blocked)
                            else:
                                blocked.symlink_to(destination)
                            before = state(blocked)
                        return result

                    def guarded_open(path, mode="r", *args, **kwargs):
                        if path == blocked and kind == "fifo":
                            self.assertEqual(mode, "xb", "opening the FIFO could block")
                            fifo_attempts.append(mode)
                        return original_open(path, mode, *args, **kwargs)

                    with patch.object(Path, "mkdir", competing_mkdir), \
                            patch.object(Path, "open", guarded_open), \
                            patch.object(template_sync, "TEMPLATES", source), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        if cli:
                            with self.assertRaises(SystemExit) as raised:
                                template_sync.main(["--write"])
                            self.assertEqual(raised.exception.code, 1)
                            self.assertIn(f"写入模板 {name} 失败", err.getvalue())
                            self.assertNotIn("Traceback", err.getvalue())
                        else:
                            with self.assertRaises(FileExistsError) as raised:
                                synchronize(source, write=True)
                            self.assertEqual(raised.exception.errno, errno.EEXIST)
                            self.assertEqual(raised.exception.filename, str(blocked))
                            self.assertIsInstance(raised.exception.__cause__, FileExistsError)
                        self.assertEqual(out.getvalue(), "")
                    self.assertIsNotNone(before)
                    if kind == "fifo":
                        self.assertEqual(fifo_attempts, ["xb"])
                    self.assertEqual(state(blocked), before)
                    self.assertEqual(state(destination), destination_before)
                    self.assertEqual({p.name for p in source.iterdir()},
                                     set(names[:names.index(name) + 1]))
                    if kind == "file":
                        continue

                    def retry_open(path, *args, **kwargs):
                        self.assertNotEqual(path, blocked,
                                            "retry must reject the conflict before opening it")
                        return original_open(path, *args, **kwargs)

                    source_before = state(source)
                    for mode in ("--check", "--write"):
                        with self.subTest(retry=mode), \
                                patch.object(Path, "open", retry_open), \
                                patch.object(template_sync, "TEMPLATES", source), \
                                contextlib.redirect_stdout(io.StringIO()) as out, \
                                contextlib.redirect_stderr(io.StringIO()) as err:
                            with self.assertRaises(SystemExit) as raised:
                                template_sync.main([mode])
                            self.assertEqual(raised.exception.code, 1)
                            self.assertEqual(out.getvalue(), "")
                            self.assertIn(f"模板必须是普通文件: {name}", err.getvalue())
                            self.assertNotIn("Traceback", err.getvalue())
                        self.assertEqual(state(source), source_before)
                        self.assertEqual(state(destination), destination_before)

    def test_retry_after_concurrent_creation_rechecks_content_before_repair(self):
        names = (*template_sync.HEADINGS, "VERIFY.md", "ROLE-MAP.md")
        canonical = {name: (template_sync.TEMPLATES / name).read_bytes() for name in names}
        cases = ((name, current) for name in ("AGENTS.md", "ROLE-MAP.md")
                 for current in (False, True))
        for name, current in cases:
            with self.subTest(name=name, current=current):
                source = self.project() / "templates"
                original_mkdir = Path.mkdir

                def snapshot():
                    return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                            for p in source.iterdir()}

                def competing_mkdir(path, *args, **kwargs):
                    result = original_mkdir(path, *args, **kwargs)
                    if path == source:
                        content = canonical[name] if current else b"local conflict\r\n\xff"
                        (source / name).write_bytes(content)
                    return result

                with patch.object(Path, "mkdir", competing_mkdir), \
                        patch.object(template_sync, "TEMPLATES", source), \
                        contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as raised:
                        template_sync.main(["--write"])
                self.assertEqual(raised.exception.code, 1)
                self.assertEqual(out.getvalue(), "")
                self.assertIn(f"写入模板 {name} 失败", err.getvalue())
                self.assertEqual(set(snapshot()), set(names[:names.index(name) + 1]))
                pending = names[names.index(name) + int(current):]
                for mode, code, expected in (
                        ("--check", int(bool(pending)), "".join(f"drift: {n}\n" for n in pending)),
                        ("--write", 0, "".join(f"updated: {n}\n" for n in pending)),
                        ("--check", 0, ""), ("--write", 0, "")):
                    before = snapshot()
                    with patch.object(template_sync, "TEMPLATES", source), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(template_sync.main([mode]), code)
                    self.assertEqual(out.getvalue(), expected)
                    self.assertEqual(err.getvalue(), "")
                    after = snapshot()
                    changed = {name} if mode == "--write" and expected and not current else set()
                    preserved = {n: state for n, state in before.items() if n not in changed}
                    self.assertEqual({n: after[n] for n in preserved}, preserved)
                    self.assertEqual(after[name][1], before[name][1])
                    if mode == "--check" or not expected:
                        self.assertEqual(after, before)
                self.assertEqual({n: state[0] for n, state in snapshot().items()}, canonical)

    def test_drift_check_returns_failure_without_writing_and_sync_repairs(self):
        for indirect in (False, True):
            with self.subTest(indirect=indirect):
                root = self.project()
                synchronize(root, write=True)
                entry = root / "AGENTS.md"
                canonical = entry.read_bytes()
                entry.write_bytes(canonical.replace(b"observe", b"auto"))
                source = root / "unused" / ".." if indirect else root

                def snapshot():
                    return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                            for p in root.iterdir() if p.is_file()}

                initial = snapshot()
                for mode, code, expected in (
                        ("--check", 1, "drift: AGENTS.md\n"),
                        ("--write", 0, "updated: AGENTS.md\n"),
                        ("--check", 0, ""), ("--write", 0, "")):
                    before = snapshot()
                    with patch.object(template_sync, "TEMPLATES", source), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(template_sync.main([mode]), code)
                    self.assertEqual(out.getvalue(), expected)
                    self.assertEqual(err.getvalue(), "")
                    self.assertFalse((root / "unused").exists())
                    if expected != "updated: AGENTS.md\n":
                        self.assertEqual(snapshot(), before)
                    else:
                        self.assertEqual(entry.read_bytes(), canonical)
                        self.assertEqual(entry.stat().st_ino, initial["AGENTS.md"][1])
                        self.assertEqual({k: v for k, v in snapshot().items() if k != "AGENTS.md"},
                                         {k: v for k, v in initial.items() if k != "AGENTS.md"})

    def test_write_repairs_hardlinked_source_and_updates_alias_together(self):
        root = self.project()
        self.assertEqual(len(synchronize(root, write=True)), 8)
        entry = root / "AGENTS.md"
        alias = root / "local-backup.md"
        canonical = entry.read_bytes()
        os.link(entry, alias)
        entry.write_bytes(b"drift\n")
        self.assertEqual(alias.read_bytes(), b"drift\n")
        inode = entry.stat().st_ino
        before = (entry.read_bytes(), alias.read_bytes(), entry.stat().st_mtime_ns)
        self.assertEqual(synchronize(root), ["AGENTS.md"])
        self.assertEqual((entry.read_bytes(), alias.read_bytes(), entry.stat().st_mtime_ns), before)
        self.assertEqual(synchronize(root, write=True), ["AGENTS.md"])
        self.assertEqual(entry.read_bytes(), canonical)
        self.assertEqual(alias.read_bytes(), canonical)
        self.assertEqual(entry.stat().st_ino, inode)
        self.assertEqual(alias.stat().st_ino, inode)
        after = (entry.read_bytes(), alias.read_bytes(), entry.stat().st_mtime_ns)
        self.assertEqual(synchronize(root, write=True), [])
        self.assertEqual((entry.read_bytes(), alias.read_bytes(), entry.stat().st_mtime_ns), after)

    def test_managed_hardlink_collision_rejects_check_and_write_before_changes(self):
        for first, second in (("AGENTS.md", "CLAUDE.md"),
                              ("AGENTS.md", "ROLE-MAP.md"),
                              ("VERIFY.md", "ROLE-MAP.md")):
            for canonical in (False, True):
                root = self.project()
                content = ((template_sync.TEMPLATES / first).read_bytes() if canonical
                           else b"shared drift bytes")
                (root / first).write_bytes(content)
                os.link(root / first, root / second)

                def snapshot():
                    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
                            for p in root.iterdir()}

                before = snapshot()
                diagnostic = f"{first} 与 {second}"
                for write in (False, True):
                    with self.subTest(pair=(first, second), canonical=canonical, write=write), \
                            patch.object(template_sync, "TEMPLATES", root):
                        with self.assertRaisesRegex(ValueError, diagnostic):
                            synchronize(root, write=write)
                        self.assertEqual(snapshot(), before)
                        with contextlib.redirect_stdout(io.StringIO()) as out, \
                                contextlib.redirect_stderr(io.StringIO()) as err:
                            with self.assertRaises(SystemExit) as raised:
                                template_sync.main(["--write" if write else "--check"])
                        self.assertEqual(raised.exception.code, 1)
                        self.assertEqual(out.getvalue(), "")
                        self.assertIn(diagnostic, err.getvalue())
                        self.assertNotIn("Traceback", err.getvalue())
                        self.assertEqual(snapshot(), before)

    def test_bom_and_newline_drift_repairs_only_changed_source(self):
        for name in (*template_sync.HEADINGS, "VERIFY.md", "ROLE-MAP.md"):
            for style in ("bom", "crlf", "bom-crlf"):
                with self.subTest(name=name, style=style):
                    root = self.project()
                    synchronize(root, write=True)
                    entry = root / name
                    canonical = entry.read_bytes()
                    changed = canonical.replace(b"\n", b"\r\n") if "crlf" in style else canonical
                    if "bom" in style:
                        changed = b"\xef\xbb\xbf" + changed
                    self.assertNotEqual(changed, canonical)
                    entry.write_bytes(changed)
                    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                              for p in root.iterdir()}
                    with patch.object(Path, "write_bytes") as writer:
                        self.assertEqual(synchronize(root), [name])
                        writer.assert_not_called()
                    self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                              for p in root.iterdir()})
                    self.assertEqual(synchronize(root, write=True), [name])
                    self.assertEqual(entry.read_bytes(), canonical)
                    for other, snapshot in before.items():
                        if other != name:
                            path = root / other
                            self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), snapshot)
                    repaired = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                for p in root.iterdir()}
                    self.assertEqual(synchronize(root, write=True), [])
                    self.assertEqual(repaired, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                                for p in root.iterdir()})

    def test_late_conflict_is_rejected_before_any_write(self):
        root = self.project()
        (root / "README-片段.md").mkdir()
        with self.assertRaises(ValueError):
            synchronize(root, write=True)
        self.assertEqual({p.name for p in root.iterdir()}, {"README-片段.md"})

    def test_short_write_reports_failure_stops_and_can_be_repaired(self):
        original_open = Path.open
        names = (*template_sync.HEADINGS, "VERIFY.md", "ROLE-MAP.md")
        cases = ((name, kind, written) for name in ("AGENTS.md", "ROLE-MAP.md")
                 for kind in ("missing", "existing", "hardlinked") for written in (0, 1))
        for name, kind, written in cases:
            with self.subTest(name=name, kind=kind, written=written):
                root = self.project()
                entry = root / name
                alias = root / "local-backup.md"
                existing = kind != "missing"
                if existing:
                    entry.write_bytes(b"existing drift requiring repair\n")
                if kind == "hardlinked":
                    os.link(entry, alias)
                original_inode = entry.stat().st_ino if existing else None

                @contextlib.contextmanager
                def short_open(path, mode="r", *args, **kwargs):
                    with original_open(path, mode, *args, **kwargs) as stream:
                        class ShortWriter:
                            def write(self, payload):
                                return stream.write(payload[:written])
                        yield ShortWriter() if path == entry and mode in ("wb", "xb") else stream

                with patch.object(template_sync, "TEMPLATES", root), \
                        patch.object(Path, "open", short_open), \
                        contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as raised:
                        template_sync.main(["--write"])
                self.assertEqual(raised.exception.code, 1)
                self.assertEqual(out.getvalue(), "")
                self.assertIn(name, err.getvalue())
                self.assertIn(f"写入不完整: {written}/", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                expected_names = set(names[:names.index(name) + 1])
                if kind == "hardlinked":
                    expected_names.add(alias.name)
                self.assertEqual({p.name for p in root.iterdir()}, expected_names)
                self.assertEqual(entry.read_bytes(), b"#"[:written])
                partial = (entry.read_bytes(), entry.stat().st_ino, entry.stat().st_mtime_ns)
                if existing:
                    self.assertEqual(partial[1], original_inode)
                if kind == "hardlinked":
                    self.assertEqual((alias.read_bytes(), alias.stat().st_ino,
                                      alias.stat().st_mtime_ns), partial)
                completed = {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                             for p in root.iterdir() if p not in (entry, alias)}
                pending = list(names[names.index(name):])
                self.assertEqual(synchronize(root), pending)
                self.assertEqual((entry.read_bytes(), entry.stat().st_ino,
                                  entry.stat().st_mtime_ns), partial)
                self.assertEqual(synchronize(root, write=True), pending)
                self.assertEqual(entry.read_bytes(), (template_sync.TEMPLATES / entry.name).read_bytes())
                self.assertEqual(entry.stat().st_ino, partial[1])
                if kind == "hardlinked":
                    self.assertEqual(alias.read_bytes(), entry.read_bytes())
                    self.assertEqual(alias.stat().st_ino, original_inode)
                self.assertEqual({p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                                  for p in root.iterdir() if p.name in completed}, completed)
                self.assertEqual(synchronize(root), [])

    def test_late_write_error_preserves_completed_template_and_retry_repairs_rest(self):
        root = self.project()
        original_open = Path.open

        def fail_second(path, mode="r", *args, **kwargs):
            if path == root / "CLAUDE.md" and mode in ("wb", "xb"):
                raise OSError("simulated disk failure")
            return original_open(path, mode, *args, **kwargs)

        with patch.object(template_sync, "TEMPLATES", root), \
                patch.object(Path, "open", fail_second), \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                template_sync.main(["--write"])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("CLAUDE.md", err.getvalue())
        self.assertEqual(out.getvalue(), "")
        self.assertEqual({p.name for p in root.iterdir()}, {"AGENTS.md"})
        completed = root / "AGENTS.md"
        before = (completed.read_bytes(), completed.stat().st_mtime_ns)
        self.assertEqual(len(synchronize(root, write=True)), 7)
        self.assertEqual(before, (completed.read_bytes(), completed.stat().st_mtime_ns))
        self.assertEqual(synchronize(root), [])

    def test_close_failure_after_full_write_reports_failure_and_retry_skips_verified_bytes(self):
        root = self.project()
        failed = root / "CLAUDE.md"
        original_open = Path.open

        class CloseFailure:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def write(self, payload):
                return self.stream.write(payload)

            def __exit__(self, *args):
                self.stream.close()
                raise OSError(errno.ENOSPC, "simulated close failure", str(failed))

        def failing_open(path, mode="r", *args, **kwargs):
            stream = original_open(path, mode, *args, **kwargs)
            return CloseFailure(stream) if path == failed and mode in ("wb", "xb") else stream

        with patch.object(template_sync, "TEMPLATES", root), \
                patch.object(Path, "open", failing_open), \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                template_sync.main(["--write"])
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("写入模板 CLAUDE.md 失败", err.getvalue())
        self.assertIn("simulated close failure", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())
        self.assertEqual({p.name for p in root.iterdir()}, {"AGENTS.md", "CLAUDE.md"})
        self.assertEqual(failed.read_bytes(), (template_sync.TEMPLATES / failed.name).read_bytes())

        def snapshot():
            return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                    for p in root.iterdir()}

        def check_cli(missing):
            before_check = snapshot()
            with patch.object(template_sync, "TEMPLATES", root), \
                    contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(template_sync.main(["--check"]), int(bool(missing)))
            self.assertEqual(out.getvalue(), "".join(f"drift: {n}\n" for n in missing))
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(snapshot(), before_check)

        pending = ["GEMINI.md", "copilot-instructions.md", "cursor-rules.md",
                   "README-片段.md", "VERIFY.md", "ROLE-MAP.md"]
        before = snapshot()
        check_cli(pending)
        self.assertEqual(synchronize(root, write=True), pending)
        for name, original in before.items():
            entry = root / name
            self.assertEqual((entry.read_bytes(), entry.stat().st_ino,
                              entry.stat().st_mtime_ns), original)
        check_cli([])

    def test_late_read_error_prevents_writes_and_retry_repairs_drift(self):
        root = self.project()
        synchronize(root, write=True)
        entry = root / "AGENTS.md"
        canonical = entry.read_bytes()
        entry.write_bytes(b"drift\n")
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in root.iterdir()}
        original_read = Path.read_bytes

        def fail_last(path):
            if path == root / "ROLE-MAP.md":
                raise PermissionError("simulated read denial")
            return original_read(path)

        for mode in ("--check", "--write"):
            with self.subTest(mode=mode), \
                    patch.object(template_sync, "TEMPLATES", root), \
                    patch.object(Path, "read_bytes", fail_last), \
                    patch.object(Path, "write_bytes") as writer, \
                    contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as raised:
                    template_sync.main([mode])
                writer.assert_not_called()
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("simulated read denial", err.getvalue())
            self.assertIn("读取模板 ROLE-MAP.md 失败", err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                      for p in root.iterdir()})
        self.assertEqual(synchronize(root, write=True), ["AGENTS.md"])
        self.assertEqual(entry.read_bytes(), canonical)
        self.assertEqual(synchronize(root), [])
        for name, snapshot in before.items():
            if name != "AGENTS.md":
                path = root / name
                self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), snapshot)

    def test_source_stat_success_is_used_when_exists_reports_false(self):
        kinds = ("current", "drift", "directory")
        if hasattr(os, "mkfifo"):
            kinds += ("fifo",)
        for name in ("AGENTS.md", "ROLE-MAP.md"):
            for kind in kinds:
                with self.subTest(name=name, kind=kind):
                    root = self.project()
                    blocked = root / name
                    canonical = (template_sync.TEMPLATES / name).read_bytes()
                    for other in (*template_sync.HEADINGS, "VERIFY.md", "ROLE-MAP.md"):
                        if other != name:
                            (root / other).write_bytes((template_sync.TEMPLATES / other).read_bytes())
                    if kind == "directory":
                        blocked.mkdir()
                    elif kind == "fifo":
                        os.mkfifo(blocked)
                    else:
                        blocked.write_bytes(canonical if kind == "current" else b"local drift\n")

                    def snapshot():
                        return {p.name: (p.read_bytes() if p.is_file() else None,
                                        p.stat().st_mode, p.stat().st_ino, p.stat().st_mtime_ns)
                                for p in root.iterdir()}

                    before = snapshot()
                    original_exists, original_open = Path.exists, Path.open

                    def exists(path):
                        return False if path == blocked else original_exists(path)

                    def guarded_open(path, *args, **kwargs):
                        if path == blocked and kind in ("directory", "fifo"):
                            self.fail("special source must be rejected before opening")
                        return original_open(path, *args, **kwargs)

                    for write in (False, True):
                        with patch.object(Path, "exists", exists), \
                                patch.object(Path, "open", guarded_open):
                            if kind in ("directory", "fifo"):
                                with self.assertRaisesRegex(ValueError, f"模板必须是普通文件: {name}"):
                                    synchronize(root, write=write)
                            else:
                                self.assertEqual(synchronize(root, write=write),
                                                 [name] if kind == "drift" else [])
                        after = snapshot()
                        if kind == "drift" and write:
                            self.assertEqual(blocked.read_bytes(), canonical)
                            self.assertEqual(after[name][2], before[name][2])
                            self.assertEqual({n: v for n, v in after.items() if n != name},
                                             {n: v for n, v in before.items() if n != name})
                        else:
                            self.assertEqual(after, before)

    def test_suppressed_exists_error_cannot_hide_source_stat_failure(self):
        root = self.project()
        synchronize(root, write=True)
        (root / "AGENTS.md").write_bytes(b"pending repair\n")

        def snapshot():
            return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                    for p in root.iterdir()}

        before = snapshot()
        original_exists, original_stat = Path.exists, Path.stat
        for name in ("AGENTS.md", "ROLE-MAP.md"):
            for write in (False, True):
                with self.subTest(name=name, write=write):
                    blocked = root / name
                    error = PermissionError(errno.EACCES, "simulated stat denial", str(blocked))

                    def exists(path):
                        return False if path == blocked else original_exists(path)

                    def stat(path, *args, **kwargs):
                        if path == blocked and kwargs.get("follow_symlinks", True):
                            raise error
                        return original_stat(path, *args, **kwargs)

                    with patch.object(Path, "exists", exists), \
                            patch.object(Path, "stat", stat), \
                            patch.object(template_sync, "TEMPLATES", root), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(PermissionError) as raised:
                            synchronize(root, write=write)
                        self.assertEqual(raised.exception.errno, errno.EACCES)
                        self.assertEqual(raised.exception.filename, str(blocked))
                        self.assertIs(raised.exception.__cause__, error)
                        self.assertIn(f"读取模板元数据 {name} 失败", str(raised.exception))
                        with self.assertRaises(SystemExit) as exited:
                            template_sync.main(["--write" if write else "--check"])
                        self.assertEqual(exited.exception.code, 1)
                        self.assertEqual(out.getvalue(), "")
                        self.assertIn(f"读取模板元数据 {name} 失败", err.getvalue())
                        self.assertNotIn("Traceback", err.getvalue())
                    self.assertEqual(snapshot(), before)
        self.assertEqual(synchronize(root, write=True), ["AGENTS.md"])
        self.assertEqual(synchronize(root), [])

    def test_source_read_diagnostic_preserves_os_error_metadata(self):
        root = self.project()
        synchronize(root, write=True)
        (root / "AGENTS.md").write_bytes(b"pending repair\n")
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in root.iterdir()}
        original_read = Path.read_bytes
        for name in ("CLAUDE.md", "ROLE-MAP.md"):
            for code in (None, errno.EACCES, errno.ENOENT):
                for write in (False, True):
                    with self.subTest(name=name, errno=code, write=write):
                        blocked = root / name
                        error = (PermissionError("denied without errno") if code is None else
                                 OSError(code, "simulated read failure", str(blocked)))

                        def fail_read(path):
                            if path == blocked:
                                raise error
                            return original_read(path)

                        with patch.object(Path, "read_bytes", fail_read):
                            with self.assertRaises(type(error)) as raised:
                                synchronize(root, write=write)
                        self.assertEqual(raised.exception.errno, error.errno)
                        self.assertEqual(raised.exception.filename, error.filename)
                        self.assertIs(raised.exception.__cause__, error)
                        self.assertIn(f"读取模板 {name} 失败", str(raised.exception))
                        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                                  for p in root.iterdir()})
        self.assertEqual(synchronize(root, write=True), ["AGENTS.md"])
        self.assertEqual(synchronize(root), [])

    def test_write_diagnostic_preserves_os_error_metadata_and_partial_warning(self):
        for code in (errno.EACCES, errno.ENOSPC):
            with self.subTest(errno=code):
                root = self.project()
                blocked = root / "CLAUDE.md"
                error = OSError(code, "simulated write failure", str(blocked))
                original_open = Path.open

                def fail_open(path, mode="r", *args, **kwargs):
                    if path == blocked and mode in ("wb", "xb"):
                        raise error
                    return original_open(path, mode, *args, **kwargs)

                with patch.object(Path, "open", fail_open):
                    with self.assertRaises(type(error)) as raised:
                        synchronize(root, write=True)
                self.assertEqual(raised.exception.errno, code)
                self.assertEqual(raised.exception.filename, str(blocked))
                self.assertIs(raised.exception.__cause__, error)
                self.assertIn("请检查部分产物", str(raised.exception))
                self.assertEqual({p.name for p in root.iterdir()}, {"AGENTS.md"})

    def test_partial_blocking_write_preserves_reported_byte_count(self):
        for reported in (None, 0, 2):
            with self.subTest(reported=reported):
                root = self.project()
                blocked = root / "CLAUDE.md"
                original_open = Path.open

                @contextlib.contextmanager
                def partial_open(path, mode="r", *args, **kwargs):
                    with original_open(path, mode, *args, **kwargs) as stream:
                        class PartialWriter:
                            def write(self, content):
                                written = stream.write(content[:reported or 0])
                                arguments = (() if reported is None else (written,))
                                raise BlockingIOError(
                                    errno.EAGAIN, "simulated partial write", *arguments)
                        yield PartialWriter() if path == blocked and mode in ("wb", "xb") else stream

                with patch.object(Path, "open", partial_open):
                    with self.assertRaises(BlockingIOError) as raised:
                        synchronize(root, write=True)
                if reported is None:
                    self.assertFalse(hasattr(raised.exception, "characters_written"))
                else:
                    self.assertEqual(raised.exception.characters_written, reported)
                    self.assertEqual(raised.exception.__cause__.characters_written, reported)
                self.assertEqual(raised.exception.errno, errno.EAGAIN)
                self.assertIn("请检查部分产物", str(raised.exception))
                self.assertEqual(blocked.read_bytes(), b"# "[:reported or 0])
                self.assertEqual({p.name for p in root.iterdir()}, {"AGENTS.md", "CLAUDE.md"})
