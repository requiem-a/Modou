import contextlib
import errno
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
from install import install_entries, main
from template_sync import TEMPLATES, synchronize

RUNS = Path(__file__).resolve().parents[1] / ".test-runs"


class InstallTests(unittest.TestCase):
    def project(self):
        # 测试项目保留在仓库内，遵守不删文件、不访问项目外目录的约束。
        return Path(tempfile.mkdtemp(dir=RUNS, prefix="install-"))

    def test_new_project_and_repeat(self):
        root = self.project()
        self.assertEqual(len(install_entries(root)), 8)
        before = {str(p.relative_to(root)): p.read_bytes()
                  for p in root.rglob("*") if p.is_file()}
        self.assertEqual(set(before), {"AGENTS.md", "CLAUDE.md", "GEMINI.md", "README.md",
                                       ".github/copilot-instructions.md",
                                       ".cursor/rules/agent.mdc",
                                       ".agent/verify/VERIFY.md", ".agent/ROLE-MAP.md"})
        self.assertTrue(before[".cursor/rules/agent.mdc"].startswith(
            b"---\nalwaysApply: true\n---\n"))
        self.assertTrue(all(a == "unchanged" for a, _ in install_entries(root)))
        self.assertEqual(before, {str(p.relative_to(root)): p.read_bytes()
                                  for p in root.rglob("*") if p.is_file()})

    def test_hardlinked_managed_entries_receive_identical_merge_once(self):
        root = self.project()
        agents = root / "AGENTS.md"
        claude = root / "CLAUDE.md"
        agents.write_bytes(b"# Local rules\n")
        os.link(agents, claude)
        inode = agents.stat().st_ino
        before = (agents.read_bytes(), agents.stat().st_mtime_ns,
                  agents.stat().st_ino, claude.stat().st_ino)

        preview = install_entries(root, dry_run=True)
        actions = {path: action for action, path in preview}
        self.assertEqual(actions["AGENTS.md"], "merge")
        self.assertEqual(actions["CLAUDE.md"], "merge")
        self.assertEqual((agents.read_bytes(), agents.stat().st_mtime_ns,
                          agents.stat().st_ino, claude.stat().st_ino), before)

        install_entries(root)
        content = agents.read_bytes()
        after = (content, agents.stat().st_mtime_ns)
        self.assertEqual(content, claude.read_bytes())
        self.assertEqual(content.count(install.REFERENCE), 1)
        self.assertEqual(agents.stat().st_ino, inode)
        self.assertEqual(claude.stat().st_ino, inode)
        self.assertTrue(all(action == "unchanged" for action, _ in install_entries(root)))
        self.assertEqual((agents.read_bytes(), agents.stat().st_mtime_ns), after)

    def test_hardlinked_entries_with_path_specific_merge_reject_before_writes(self):
        root = self.project()
        agents = root / "AGENTS.md"
        cursor = root / ".cursor/rules/agent.mdc"
        cursor.parent.mkdir(parents=True)
        agents.write_bytes(b"# Local rules\n")
        os.link(agents, cursor)

        def snapshot():
            return {str(path.relative_to(root)): (
                path.lstat().st_mode, path.lstat().st_ino, path.lstat().st_size,
                path.lstat().st_mtime_ns) for path in root.rglob("*")}

        before = snapshot()
        for mode in ([], ["--dry-run"]):
            with self.subTest(mode=mode), \
                    contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as raised:
                    main([str(root)] + mode)
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("目标入口硬链接冲突: AGENTS.md 与 .cursor/rules/agent.mdc",
                          err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            self.assertEqual(snapshot(), before)
        checked = install_entries(root, check_updates=True)
        self.assertTrue(checked)
        self.assertEqual(snapshot(), before)

    def test_merge_rejects_hardlink_to_protected_standalone_entry(self):
        for standalone in ("VERIFY.md", "ROLE-MAP.md"):
            with self.subTest(standalone=standalone):
                root = self.project()
                agents = root / "AGENTS.md"
                protected = root / install.ENTRIES[standalone]
                protected.parent.mkdir(parents=True)
                agents.write_bytes(b"# Local validation notes\n")
                os.link(agents, protected)

                def snapshot():
                    return {str(path.relative_to(root)): (
                        path.lstat().st_mode, path.lstat().st_ino, path.lstat().st_size,
                        path.lstat().st_mtime_ns) for path in root.rglob("*")}

                before = snapshot()
                with self.assertRaises(ValueError) as raised:
                    install_entries(root)
                self.assertIn("硬链接冲突", str(raised.exception))
                self.assertIn("AGENTS.md", str(raised.exception))
                self.assertIn(install.ENTRIES[standalone], str(raised.exception))
                self.assertEqual(snapshot(), before)
                for mode in ([], ["--dry-run"]):
                    with self.subTest(mode=mode), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as exited:
                            main([str(root)] + mode)
                    self.assertEqual(exited.exception.code, 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("硬链接冲突", err.getvalue())
                    self.assertEqual(snapshot(), before)
                with contextlib.redirect_stdout(io.StringIO()) as checked_out, \
                        contextlib.redirect_stderr(io.StringIO()) as checked_err:
                    checked_code = main([str(root), "--check-updates"])
                self.assertEqual(checked_code, 1)
                self.assertEqual(checked_err.getvalue(), "")
                self.assertIn("different: AGENTS.md", checked_out.getvalue())
                self.assertIn(f"different: {install.ENTRIES[standalone]}",
                              checked_out.getvalue())
                self.assertEqual(snapshot(), before)

    def test_shared_spec_hardlink_blocks_merge_without_changing_spec(self):
        root = self.project()
        spec = root / ".agent/spec.md"
        spec.parent.mkdir()
        spec.write_bytes(b"# Shared spec\nVersion: v1\n")
        os.link(spec, root / "AGENTS.md")

        def snapshot():
            return {str(p.relative_to(root)): (
                p.read_bytes() if p.is_file() else None,
                p.stat().st_ino, p.stat().st_mtime_ns, p.stat().st_size)
                for p in root.rglob("*")}

        before = snapshot()
        for flags in ([], ["--dry-run"]):
            with self.subTest(flags=flags), \
                    contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as exited:
                    main([str(root)] + flags)
                self.assertEqual(exited.exception.code, 1)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("硬链接冲突: .agent/spec.md 与 AGENTS.md", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual(snapshot(), before)
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main([str(root), "--check-updates"]), 1)
        self.assertIn("different: AGENTS.md", out.getvalue())
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(snapshot(), before)

    def test_existing_shared_spec_is_preserved_without_opening_its_contents(self):
        root = self.project()
        spec = root / ".agent/spec.md"
        spec.parent.mkdir()
        spec.write_bytes(b"\xff# Existing shared spec\r\n")
        before = (spec.read_bytes(), spec.stat().st_ino, spec.stat().st_mtime_ns)
        tree = set(root.rglob("*"))
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            self.assertNotEqual(path, spec, "installer must not open the shared spec")
            return original_open(path, *args, **kwargs)

        for options, action in (({"dry_run": True}, "create"),
                                ({"check_updates": True}, "missing"),
                                ({}, "create"), ({}, "unchanged")):
            with self.subTest(options=options, action=action):
                with patch.object(Path, "open", guarded_open):
                    changes = install_entries(root, **options)
                self.assertEqual(set(changes),
                                 {(action, p) for p in install.ENTRIES.values()})
                self.assertNotIn(".agent/spec.md", {p for _, p in changes})
                self.assertEqual((spec.read_bytes(), spec.stat().st_ino,
                                  spec.stat().st_mtime_ns), before)
                if options:
                    self.assertEqual(set(root.rglob("*")), tree)

    def test_protected_hardlink_allows_entry_that_needs_no_merge(self):
        for relative in (install.ENTRIES["VERIFY.md"], install.ENTRIES["ROLE-MAP.md"],
                         ".agent/spec.md"):
            with self.subTest(relative=relative):
                root = self.project()
                agents = root / "AGENTS.md"
                protected = root / relative
                protected.parent.mkdir(parents=True)
                agents.write_bytes(b"# Local rules\n" + install.REFERENCE + b"\n")
                os.link(agents, protected)

                def snapshot():
                    return {p: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                            for p in (agents, protected)}

                before = snapshot()
                tree = {str(p.relative_to(root)) for p in root.rglob("*")}
                for dry_run in (True, False):
                    actions = {path: action for action, path in
                               install_entries(root, dry_run=dry_run)}
                    self.assertEqual(actions["AGENTS.md"], "unchanged")
                    if relative != ".agent/spec.md":
                        self.assertEqual(actions[relative], "different")
                    else:
                        self.assertNotIn(relative, actions)
                    self.assertEqual(snapshot(), before)
                    if dry_run:
                        self.assertEqual(tree, {str(p.relative_to(root))
                                                for p in root.rglob("*")})
                repeated = install_entries(root)
                self.assertTrue(all(action in {"unchanged", "different"}
                                    for action, _ in repeated))
                self.assertEqual(snapshot(), before)

    def test_multiple_protected_hardlinks_choose_stable_diagnostic_path(self):
        root = self.project()
        agents = root / "AGENTS.md"
        agents.write_bytes(b"# Local validation notes\n")
        (root / ".agent/verify").mkdir(parents=True)
        os.link(agents, root / install.ENTRIES["VERIFY.md"])
        os.link(agents, root / install.ENTRIES["ROLE-MAP.md"])

        def snapshot():
            return {str(p.relative_to(root)): (
                p.read_bytes() if p.is_file() else None,
                p.lstat().st_ino, p.lstat().st_size, p.lstat().st_mtime_ns)
                for p in root.rglob("*")}

        before = snapshot()
        expected = "目标入口硬链接冲突: .agent/ROLE-MAP.md 与 AGENTS.md"
        with self.assertRaisesRegex(ValueError, re.escape(expected)):
            install_entries(root)
        self.assertEqual(snapshot(), before)
        command = [sys.executable, "-B", str(RUNS.parent / "install.py"), "."]
        for seed in range(4):
            for flags in ([], ["--dry-run"]):
                with self.subTest(seed=seed, flags=flags):
                    result = subprocess.run(
                        command + flags, cwd=root, capture_output=True, text=True,
                        encoding="utf-8", timeout=10,
                        env={"PYTHONHASHSEED": str(seed), "PYTHONIOENCODING": "utf-8"})
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, f"安装失败: {expected}\n")
                    self.assertEqual(snapshot(), before)

    def test_copilot_install_preserves_existing_github_directory_files(self):
        root = self.project()
        github = root / ".github"
        github.mkdir()
        local = github / "workflows-note.md"
        local.write_bytes(b"local configuration\r\n")
        before = (local.read_bytes(), local.stat().st_mtime_ns)

        preview = dict((path, action) for action, path in install_entries(root, dry_run=True))
        self.assertEqual(preview[".github/copilot-instructions.md"], "create")
        self.assertEqual((local.read_bytes(), local.stat().st_mtime_ns), before)
        install_entries(root)
        self.assertTrue((github / "copilot-instructions.md").is_file())
        self.assertEqual((local.read_bytes(), local.stat().st_mtime_ns), before)
        self.assertTrue(all(action == "unchanged" for action, _ in install_entries(root)))

    def test_install_preserves_unmanaged_target_files_directories_and_links(self):
        root = self.project()
        notes = root / "local-notes.md"
        notes.write_bytes(b"local note\r\n\xff")
        backup = root / "AGENTS.md.backup"
        backup.write_bytes(b"saved project policy\n")
        nested = root / "local"
        nested.mkdir()
        nested_entry = nested / "AGENTS.md"
        nested_entry.write_bytes(b"nested policy\n")
        link = root / "local-link.md"
        destination = root / "missing-local-destination"
        link.symlink_to(destination)
        unmanaged_files = (notes, backup, nested_entry)
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in unmanaged_files}
        nested_mtime = nested.stat().st_mtime_ns
        link_state = (link.readlink(), link.lstat().st_mtime_ns)

        preview = install_entries(root, dry_run=True)
        self.assertEqual(len(preview), len(install.ENTRIES))
        self.assertFalse(destination.exists())
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in unmanaged_files})
        install_entries(root)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in unmanaged_files})
        self.assertEqual(nested.stat().st_mtime_ns, nested_mtime)
        self.assertEqual((link.readlink(), link.lstat().st_mtime_ns), link_state)
        self.assertFalse(destination.exists())
        self.assertTrue(all(action == "unchanged" for action, _ in install_entries(root)))

    def test_cursor_spec_link_resolves_from_rule_directory(self):
        for existing in (False, True):
            with self.subTest(existing=existing):
                root = self.project()
                spec = root / ".agent/spec.md"
                spec.parent.mkdir()
                spec.write_text("# Fixture spec\n", encoding="utf-8")
                rule = root / ".cursor/rules/agent.mdc"
                original = b"---\nalwaysApply: true\n---\n\n# Local Cursor rules\n"
                if existing:
                    rule.parent.mkdir(parents=True)
                    rule.write_bytes(original)
                install_entries(root)
                text = rule.read_text(encoding="utf-8")
                link = re.search(r"\[共享规范\]\(([^)]+)\)", text)
                self.assertIsNotNone(link)
                self.assertEqual((rule.parent / link.group(1)).resolve(), spec.resolve())
                self.assertEqual((rule.parent / link.group(1)).read_bytes(), spec.read_bytes())
                self.assertFalse((rule.parent / ".agent/spec.md").exists())
                self.assertIn("以目标项目根目录为基准", text)
                if existing:
                    self.assertTrue(rule.read_bytes().startswith(original))
                before = rule.read_bytes()
                self.assertTrue(all(a == "unchanged" for a, _ in install_entries(root)))
                self.assertEqual(rule.read_bytes(), before)

    def test_source_template_drift_blocks_preview_and_install(self):
        source = self.project()
        synchronize(source, write=True)
        entry = source / "AGENTS.md"
        canonical = entry.read_bytes()
        entry.write_bytes(canonical.replace(b"observe", b"auto"))
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                target = self.project() / "target"
                with patch.object(install, "TEMPLATES", source):
                    with self.assertRaisesRegex(ValueError, "源模板存在漂移"):
                        install_entries(target, dry_run=dry_run)
                self.assertFalse(target.exists())
        self.assertNotEqual(entry.read_bytes(), canonical)

    def test_source_change_after_check_is_not_deployed(self):
        for name, relative in install.ENTRIES.items():
            if name in install.STANDALONE:
                continue
            for mode in ({}, {"dry_run": True}, {"check_updates": True}):
                with self.subTest(source=name, mode=mode):
                    source = self.project()
                    synchronize(source, write=True)
                    entry = source / name
                    canonical = entry.read_bytes()
                    changed = canonical + b"\n# Changed after source check\n"
                    target = self.project() / "target"
                    if mode.get("check_updates"):
                        install_entries(target)

                    def snapshot():
                        return {str(p.relative_to(target)): (p.read_bytes(), p.stat().st_mtime_ns)
                                for p in target.rglob("*") if p.is_file()}

                    before = snapshot()

                    def mutate_after_check(directory):
                        drift = synchronize(directory)
                        self.assertEqual(drift, [])
                        entry.write_bytes(changed)
                        return drift

                    with patch.object(install, "TEMPLATES", source):
                        with patch.object(install, "synchronize", mutate_after_check):
                            actions = install_entries(target, **mode)
                        self.assertEqual(entry.read_bytes(), changed)
                        if mode.get("dry_run"):
                            self.assertFalse(target.exists())
                            self.assertTrue(all(action == "create" for action, _ in actions))
                        elif mode.get("check_updates"):
                            self.assertTrue(all(action == "current" for action, _ in actions))
                            self.assertEqual(snapshot(), before)
                        else:
                            expected = canonical
                            if relative.endswith(".mdc"):
                                expected = b"---\nalwaysApply: true\n---\n\n" + expected
                            self.assertEqual((target / relative).read_bytes(), expected)
                        before_retry = snapshot()
                        with self.assertRaisesRegex(ValueError, "源模板存在漂移"):
                            install_entries(target, **mode)
                        self.assertEqual(snapshot(), before_retry)

    def test_late_open_failure_reports_path_and_retry_preserves_completed_entry(self):
        for merge in (False, True):
            with self.subTest(merge=merge):
                root = self.project()
                completed, failed = root / "AGENTS.md", root / "CLAUDE.md"
                if merge:
                    failed.write_bytes(b"# Local Claude rules\n")
                original_open = Path.open

                def fail_open(path, mode="r", *args, **kwargs):
                    if path == failed and mode in ("xb", "ab"):
                        raise OSError("simulated disk failure")
                    return original_open(path, mode, *args, **kwargs)

                with patch.object(Path, "open", fail_open), \
                        contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as raised:
                        main([str(root)])
                self.assertEqual(raised.exception.code, 1)
                self.assertIn("写入 CLAUDE.md 失败", err.getvalue())
                self.assertIn("可能已有部分产物", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual(out.getvalue(), "")
                before = (completed.read_bytes(), completed.stat().st_mtime_ns)
                self.assertFalse((root / "README.md").exists())
                if merge:
                    self.assertEqual(failed.read_bytes(), b"# Local Claude rules\n")
                else:
                    self.assertFalse(failed.exists())
                result = dict((p, a) for a, p in install_entries(root))
                self.assertEqual(result["AGENTS.md"], "unchanged")
                self.assertEqual(result["CLAUDE.md"], "merge" if merge else "create")
                self.assertEqual(before, (completed.read_bytes(),
                                          completed.stat().st_mtime_ns))
                self.assertTrue(all(a == "unchanged" for a, _ in install_entries(root)))

    def test_late_directory_creation_failure_stops_and_retry_preserves_completed_files(self):
        order = list(install.ENTRIES.values())
        for relative in (".cursor/rules/agent.mdc", ".github/copilot-instructions.md",
                         ".agent/verify/VERIFY.md"):
            for code in (errno.EACCES, errno.ENOSPC):
                with self.subTest(relative=relative, errno=code):
                    root = self.project()
                    blocked = root / relative
                    original_mkdir = Path.mkdir

                    def fail_mkdir(path, *args, **kwargs):
                        if path == blocked.parent:
                            raise OSError(code, "simulated mkdir failure", str(path))
                        return original_mkdir(path, *args, **kwargs)

                    with patch.object(Path, "mkdir", fail_mkdir), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as raised:
                            main([str(root)])
                    self.assertEqual(raised.exception.code, 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn(f"写入 {relative} 失败", err.getvalue())
                    self.assertIn("可能已有部分产物", err.getvalue())
                    self.assertIn("simulated mkdir failure", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    completed = {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns)
                                 for p in root.rglob("*") if p.is_file()}
                    self.assertEqual(set(completed), set(order[:order.index(relative)]))
                    actions = {path: action for action, path in install_entries(root)}
                    self.assertEqual(actions[relative], "create")
                    for path, snapshot in completed.items():
                        entry = root / path
                        self.assertEqual(actions[path], "unchanged")
                        self.assertEqual((entry.read_bytes(), entry.stat().st_mtime_ns), snapshot)
                    self.assertTrue(all(action == "unchanged" for action, _ in install_entries(root)))

    def test_concurrent_file_creation_is_preserved_and_retry_replans_merge(self):
        root = self.project()
        contested = root / "CLAUDE.md"
        concurrent = b"# Concurrent local rules\n"
        original_open = Path.open
        snapshot = None

        def create_before_exclusive_open(path, mode="r", *args, **kwargs):
            nonlocal snapshot
            if path == contested and mode == "xb":
                # 在完整预检后、排他创建前插入另一个写入者的文件。
                with original_open(path, "xb") as stream:
                    stream.write(concurrent)
                snapshot = (concurrent, path.stat().st_mtime_ns)
            return original_open(path, mode, *args, **kwargs)

        with patch.object(Path, "open", create_before_exclusive_open), \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                main([str(root)])
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("写入 CLAUDE.md 失败", err.getvalue())
        self.assertIn("可能已有部分产物", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())
        self.assertEqual((contested.read_bytes(), contested.stat().st_mtime_ns), snapshot)
        self.assertEqual({p.name for p in root.iterdir()}, {"AGENTS.md", "CLAUDE.md"})
        completed = root / "AGENTS.md"
        before = (completed.read_bytes(), completed.stat().st_mtime_ns)
        actions = {relative: action for action, relative in install_entries(root)}
        self.assertEqual(actions["CLAUDE.md"], "merge")
        self.assertTrue(contested.read_bytes().startswith(concurrent))
        self.assertEqual((completed.read_bytes(), completed.stat().st_mtime_ns), before)
        self.assertTrue(all(action == "unchanged" for action, _ in install_entries(root)))

    def test_short_write_without_exception_cannot_report_success(self):
        for merge in (False, True):
            with self.subTest(merge=merge):
                root = self.project()
                failed = root / "CLAUDE.md"
                prefix = b"# Local rules\n" if merge else b""
                if merge:
                    failed.write_bytes(prefix)
                original_open = Path.open

                class ShortWriter:
                    def __init__(self, stream):
                        self.stream = stream

                    def __enter__(self):
                        return self

                    def write(self, payload):
                        return self.stream.write(payload[:1])

                    def __exit__(self, *args):
                        self.stream.close()

                def short_open(path, mode="r", *args, **kwargs):
                    stream = original_open(path, mode, *args, **kwargs)
                    return ShortWriter(stream) if path == failed and mode in ("xb", "ab") else stream

                with patch.object(Path, "open", short_open), \
                        contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as raised:
                        main([str(root)])
                self.assertEqual(raised.exception.code, 1)
                self.assertIn("写入 CLAUDE.md 失败", err.getvalue())
                self.assertIn("写入不完整", err.getvalue())
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(len(failed.read_bytes()), len(prefix) + 1)
                self.assertTrue(failed.read_bytes().startswith(prefix))
                self.assertFalse((root / ".cursor").exists())

    def test_partial_blocking_write_preserves_count_and_local_prefix(self):
        for merge in (False, True):
            for count in (0, 2):
                with self.subTest(merge=merge, count=count):
                    root = self.project()
                    failed = root / "CLAUDE.md"
                    prefix = b"# Local rules\n" if merge else b""
                    if merge:
                        failed.write_bytes(prefix)
                    original_open = Path.open
                    attempted = []

                    class BlockingWriter:
                        def __init__(self, stream):
                            self.stream = stream

                        def __enter__(self):
                            return self

                        def write(self, payload):
                            attempted.append(payload)
                            written = self.stream.write(payload[:count])
                            raise BlockingIOError(errno.EAGAIN, "simulated partial write", written)

                        def __exit__(self, *args):
                            self.stream.close()

                    def blocking_open(path, mode="r", *args, **kwargs):
                        stream = original_open(path, mode, *args, **kwargs)
                        if path == failed and mode in ("xb", "ab"):
                            return BlockingWriter(stream)
                        return stream

                    with patch.object(Path, "open", blocking_open):
                        with self.assertRaises(BlockingIOError) as raised:
                            install_entries(root)
                    self.assertEqual(raised.exception.errno, errno.EAGAIN)
                    self.assertEqual(raised.exception.characters_written, count)
                    self.assertEqual(raised.exception.__cause__.characters_written, count)
                    self.assertIn("可能已有部分产物", str(raised.exception))
                    self.assertEqual(len(attempted), 1)
                    self.assertEqual(failed.read_bytes(), prefix + attempted[0][:count])
                    self.assertEqual({p.name for p in root.iterdir()}, {"AGENTS.md", "CLAUDE.md"})

    def test_partial_write_failure_blocks_retry_on_invalid_utf8_without_later_writes(self):
        root = self.project()
        failed = root / "CLAUDE.md"
        original_open = Path.open

        class PartialWriter:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def write(self, payload):
                partial = next(index + 1 for index, byte in enumerate(payload)
                               if byte >= 0x80)
                self.stream.write(payload[:partial])
                raise OSError("simulated failure after partial UTF-8 write")

            def __exit__(self, *args):
                self.stream.close()
                return False

        def partial_open(path, mode="r", *args, **kwargs):
            stream = original_open(path, mode, *args, **kwargs)
            if path == failed and mode == "xb":
                return PartialWriter(stream)
            return stream

        with patch.object(Path, "open", partial_open), \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                main([str(root)])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("写入 CLAUDE.md 失败", err.getvalue())
        self.assertEqual(out.getvalue(), "")
        self.assertTrue((root / "AGENTS.md").is_file())
        partial = failed.read_bytes()
        with self.assertRaises(UnicodeDecodeError):
            partial.decode("utf-8")
        self.assertFalse((root / ".cursor").exists())

        snapshot = {p.relative_to(root): p.read_bytes()
                    for p in root.rglob("*") if p.is_file()}
        with contextlib.redirect_stdout(io.StringIO()) as retry_out, \
                contextlib.redirect_stderr(io.StringIO()) as retry_err:
            with self.assertRaises(SystemExit) as retry:
                main([str(root)])
        self.assertEqual(retry.exception.code, 1)
        self.assertIn("安装失败:", retry_err.getvalue())
        self.assertNotIn("Traceback", retry_err.getvalue())
        self.assertEqual(retry_out.getvalue(), "")
        self.assertEqual(snapshot, {p.relative_to(root): p.read_bytes()
                                    for p in root.rglob("*") if p.is_file()})
        self.assertFalse((root / ".cursor").exists())

    def test_close_failure_stops_run_and_retry_skips_complete_file(self):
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
                raise OSError("simulated close failure")

        def close_failure_open(path, mode="r", *args, **kwargs):
            stream = original_open(path, mode, *args, **kwargs)
            return CloseFailure(stream) if path == failed and mode == "xb" else stream

        with patch.object(Path, "open", close_failure_open), \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                main([str(root)])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("写入 CLAUDE.md 失败", err.getvalue())
        self.assertEqual(out.getvalue(), "")
        before_retry = {p.relative_to(root): p.read_bytes()
                        for p in root.rglob("*") if p.is_file()}
        self.assertIn(Path("AGENTS.md"), before_retry)
        self.assertIn(Path("CLAUDE.md"), before_retry)
        self.assertFalse((root / ".cursor").exists())

        result = dict((relative, action) for action, relative in install_entries(root))
        self.assertEqual(result["AGENTS.md"], "unchanged")
        self.assertEqual(result["CLAUDE.md"], "unchanged")
        self.assertEqual(result[".cursor/rules/agent.mdc"], "create")

    def test_valid_utf8_truncation_with_reference_is_not_integrity_checked(self):
        root = self.project()
        entry = root / "CLAUDE.md"
        canonical = (TEMPLATES / "CLAUDE.md").read_bytes()
        # 模拟引用之后、自动化指引之前中断：合法编码不代表模板完整。
        prefix, marker, _ = canonical.partition(b".agent/spec.md`")
        self.assertTrue(marker)
        truncated = prefix + marker + b"\n"
        entry.write_bytes(truncated)
        self.assertNotIn("默认 observe".encode(), truncated)
        before = entry.stat().st_mtime_ns
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                result = dict((p, a) for a, p in install_entries(root, dry_run))
                self.assertEqual(result["CLAUDE.md"], "unchanged")
                self.assertEqual(entry.read_bytes(), truncated)
                self.assertEqual(entry.stat().st_mtime_ns, before)

    def test_template_check_dry_run_and_install_form_one_workflow(self):
        self.assertEqual(synchronize(TEMPLATES), [])
        root = self.project() / "target"
        preview = install_entries(root, dry_run=True)
        self.assertEqual(len(preview), 8)
        self.assertFalse(root.exists())
        result = dict((relative, action) for action, relative in install_entries(root))
        self.assertEqual(set(result.values()), {"create"})
        installed = {
            "AGENTS.md": "AGENTS.md",
            "CLAUDE.md": "CLAUDE.md",
            "cursor-rules.md": ".cursor/rules/agent.mdc",
            "README-片段.md": "README.md",
            "VERIFY.md": ".agent/verify/VERIFY.md",
            "ROLE-MAP.md": ".agent/ROLE-MAP.md",
        }
        for source, relative in installed.items():
            with self.subTest(relative=relative):
                actual = (root / relative).read_text(encoding="utf-8")
                expected = (TEMPLATES / source).read_text(encoding="utf-8")
                if relative.endswith(".mdc"):
                    expected = "---\nalwaysApply: true\n---\n\n" + expected
                self.assertEqual(actual, expected)
                if source not in {"VERIFY.md", "ROLE-MAP.md"}:
                    self.assertEqual(actual.count("默认 observe"), 1)
        self.assertTrue(all(action == "unchanged"
                            for action, _ in install_entries(root)))

    def test_standalone_templates_install_to_decided_agent_paths_and_are_idempotent(self):
        root = self.project()
        result = dict((relative, action) for action, relative in install_entries(root))
        self.assertEqual(result[".agent/verify/VERIFY.md"], "create")
        self.assertEqual(result[".agent/ROLE-MAP.md"], "create")
        self.assertEqual(
            (root / ".agent/verify/VERIFY.md").read_text(encoding="utf-8"),
            (TEMPLATES / "VERIFY.md").read_text(encoding="utf-8"))
        self.assertEqual(
            (root / ".agent/ROLE-MAP.md").read_text(encoding="utf-8"),
            (TEMPLATES / "ROLE-MAP.md").read_text(encoding="utf-8"))
        self.assertTrue(all(action in {"unchanged", "different"}
                            for action, _ in install_entries(root)))
        self.assertEqual(install_entries(root)[6:],
                         [("unchanged", ".agent/verify/VERIFY.md"),
                          ("unchanged", ".agent/ROLE-MAP.md")])

    def test_admission_merge_preserves_newline_style_for_all_entry_types(self):
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                root = self.project()
                paths = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "README.md",
                         ".github/copilot-instructions.md",
                         ".cursor/rules/agent.mdc")
                original = b"# Local policy" + newline + b"keep original"
                for relative in paths:
                    entry = root / relative
                    entry.parent.mkdir(parents=True, exist_ok=True)
                    entry.write_bytes(original)
                install_entries(root)
                for relative in paths:
                    merged = (root / relative).read_bytes()
                    self.assertTrue(merged.startswith(original + newline))
                    appended = merged[len(original):]
                    self.assertIn(b"SHA-256", appended)
                    self.assertGreater(appended.count(newline), 3)
                    if newline == b"\r\n":
                        self.assertNotIn(b"\n", appended.replace(b"\r\n", b""))
                    elif newline == b"\r":
                        self.assertNotIn(b"\n", appended)
                    else:
                        self.assertNotIn(b"\r", appended)

    def test_admission_merge_does_not_add_blank_line_after_existing_terminator(self):
        newlines = (b"\n", b"\r\n", b"\r")
        paths = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "README.md",
                 ".github/copilot-instructions.md", ".cursor/rules/agent.mdc")
        for relative in paths:
            for newline in newlines:
                with self.subTest(relative=relative, newline=newline):
                    root = self.project()
                    entry = root / relative
                    entry.parent.mkdir(parents=True, exist_ok=True)
                    original = b"# Local policy" + newline + b"keep original" + newline
                    entry.write_bytes(original)
                    install_entries(root)
                    merged = entry.read_bytes()
                    self.assertTrue(merged.startswith(original + install.REFERENCE + newline))
                    appended = merged[len(original):]
                    self.assertIn(b"SHA-256", appended)
                    if newline == b"\r\n":
                        self.assertNotIn(b"\n", appended.replace(b"\r\n", b""))
                    elif newline == b"\r":
                        self.assertNotIn(b"\n", appended)
                        self.assertNotIn(b"\r\n", appended)
                    else:
                        self.assertNotIn(b"\r", appended)
                    before = (merged, entry.stat().st_mtime_ns)
                    self.assertTrue(all(action == "unchanged"
                                        for action, _ in install_entries(root)))
                    self.assertEqual((entry.read_bytes(), entry.stat().st_mtime_ns), before)

    def test_mixed_newline_merge_preserves_original_bytes_and_append_boundary(self):
        originals = ((b"# Local\r\nLF\nCR\rfinal", b"\r\n"),
                     (b"# Local\nCR\rCRLF\r\n", b"\r\n"),
                     (b"# Local\nCR\r", b"\r"),
                     (b"# Local\rLF\n", b"\r"))
        paths = [relative for source, relative in install.ENTRIES.items()
                 if source not in install.STANDALONE]
        for original, expected_newline in originals:
            with self.subTest(original=original):
                root = self.project()
                for relative in paths:
                    entry = root / relative
                    entry.parent.mkdir(parents=True, exist_ok=True)
                    entry.write_bytes(original)

                def snapshot():
                    return {p: (p.read_bytes(), p.stat().st_mtime_ns)
                            for p in root.rglob("*") if p.is_file()}

                before = snapshot()
                preview = dict((relative, action) for action, relative in
                               install_entries(root, dry_run=True))
                self.assertTrue(all(preview[path] == "merge" for path in paths))
                self.assertEqual(snapshot(), before)
                install_entries(root)
                for relative in paths:
                    merged = (root / relative).read_bytes()
                    self.assertTrue(merged.startswith(original))
                    appended = merged[len(original):]
                    endings = set(re.findall(rb"\r\n|\r|\n", appended))
                    self.assertEqual(endings, {expected_newline})
                    newline = expected_newline
                    gap = b"" if original.endswith((b"\r", b"\n")) else newline
                    self.assertTrue(appended.startswith(gap + install.REFERENCE + newline))
                completed = snapshot()
                self.assertTrue(all(action == "unchanged" for action, _ in install_entries(root)))
                self.assertEqual(snapshot(), completed)

    def test_full_workflow_merges_existing_rules_and_revalidates(self):
        self.assertEqual(synchronize(TEMPLATES), [])
        root = self.project() / "existing-project"
        root.mkdir()
        entry = root / "AGENTS.md"
        original = b"# Locally maintained rules\r\nDo not replace these."
        entry.write_bytes(original)

        preview = dict((relative, action)
                       for action, relative in install_entries(root, dry_run=True))
        self.assertEqual(preview["AGENTS.md"], "merge")
        self.assertEqual(entry.read_bytes(), original)
        self.assertEqual(set(root.iterdir()), {entry})

        installed = dict((relative, action)
                         for action, relative in install_entries(root))
        self.assertEqual(installed["AGENTS.md"], "merge")
        merged = entry.read_bytes()
        self.assertTrue(merged.startswith(original + b"\r\n"))
        self.assertIn("开始工作前阅读 `.agent/spec.md`。".encode(), merged)
        self.assertNotIn("默认 observe".encode(), original)
        self.assertEqual(merged.count(b".agent/spec.md"), 2)
        self.assertTrue(all(action == "unchanged"
                            for action, _ in install_entries(root)))
        self.assertEqual(entry.read_bytes(), merged)

    def test_readme_fragment_install_preserves_existing_project_readme(self):
        root = self.project()
        readme = root / "README.md"
        original = b"# Existing product documentation\r\nKeep its structure and sections."
        readme.write_bytes(original)

        preview = dict((relative, action)
                       for action, relative in install_entries(root, dry_run=True))
        self.assertEqual(preview["README.md"], "merge")
        self.assertEqual(readme.read_bytes(), original)

        first = dict((relative, action)
                     for action, relative in install_entries(root))
        self.assertEqual(first["README.md"], "merge")
        merged = readme.read_bytes()
        self.assertTrue(merged.startswith(original + b"\r\n"))
        self.assertIn("开始工作前阅读 `.agent/spec.md`。".encode(), merged)
        self.assertNotIn("默认 observe".encode(), merged)

        second = dict((relative, action)
                      for action, relative in install_entries(root))
        self.assertEqual(second["README.md"], "unchanged")
        self.assertEqual(readme.read_bytes(), merged)

    def test_existing_file_merge_preserves_bytes(self):
        root = self.project()
        old = b"# Local rules\r\nKeep this."
        (root / "AGENTS.md").write_bytes(old)
        self.assertIn(("merge", "AGENTS.md"), install_entries(root))
        merged = (root / "AGENTS.md").read_bytes()
        self.assertTrue(merged.startswith(old + b"\r\n"))
        self.assertTrue(merged.endswith(b"\r\n"))
        self.assertEqual(merged.count(b".agent/spec.md"), 2)

    def test_utf8_bom_survives_merge_and_existing_reference_is_preserved(self):
        bom = b"\xef\xbb\xbf"
        cases = ((bom, "merge"),
                 (bom + "保留本地规则\r\n".encode("utf-8"), "merge"),
                 (bom + install.REFERENCE + b"\r\n", "unchanged"))
        for source, relative in install.ENTRIES.items():
            if source in install.STANDALONE:
                continue
            for original, expected_action in cases:
                with self.subTest(relative=relative, original=original):
                    root = self.project()
                    entry = root / relative
                    entry.parent.mkdir(parents=True, exist_ok=True)
                    entry.write_bytes(original)
                    before = (original, entry.stat().st_ino, entry.stat().st_mtime_ns)
                    preview = {p: action for action, p in install_entries(root, dry_run=True)}
                    self.assertEqual(preview[relative], expected_action)
                    self.assertEqual((entry.read_bytes(), entry.stat().st_ino,
                                      entry.stat().st_mtime_ns), before)
                    actions = {p: action for action, p in install_entries(root)}
                    self.assertEqual(actions[relative], expected_action)
                    merged = entry.read_bytes()
                    self.assertTrue(merged.startswith(original))
                    self.assertEqual(merged.count(bom), 1)
                    self.assertEqual(merged.count(install.REFERENCE), 1)
                    self.assertEqual(entry.stat().st_ino, before[1])
                    if expected_action == "unchanged":
                        self.assertEqual((merged, entry.stat().st_ino,
                                          entry.stat().st_mtime_ns), before)
                    completed = (merged, entry.stat().st_ino, entry.stat().st_mtime_ns)
                    self.assertTrue(all(action == "unchanged"
                                        for action, _ in install_entries(root)))
                    self.assertEqual((entry.read_bytes(), entry.stat().st_ino,
                                      entry.stat().st_mtime_ns), completed)

    def test_spec_reference_requires_complete_path_token(self):
        for existing, expected in (
                (b"See `.agent/spec.md`.\n", "unchanged"),
                (b"See (.agent/spec.md)!\n", "unchanged"),
                (b"See [shared](.agent/spec.md).\n", "unchanged"),
                (b"See [shared](.agent/spec.md#first-read).\n", "unchanged"),
                (b"See .agent/spec.md.bak\n", "merge"),
                (b"See .agent/spec.mdx\n", "merge"),
                (b"See x.agent/spec.md\n", "merge"),
                (b"See .agent/spec.md/extra\n", "merge"),
                ("文.agent/spec.md文".encode() + b"\n", "merge")):
            with self.subTest(existing=existing):
                root = self.project()
                (root / "AGENTS.md").write_bytes(existing)
                plan = install_entries(root, dry_run=True)
                action = dict((path, action) for action, path in plan)["AGENTS.md"]
                self.assertEqual(action, expected)
                self.assertEqual((root / "AGENTS.md").read_bytes(), existing)

    def test_extended_path_reference_is_merged_once_without_changing_original(self):
        for path in (r"C:\cache\.agent/spec.md", r".agent/spec.md\backup",
                     "\u0301.agent/spec.md", ".agent/spec.md\u0301",
                     ".agent/spec.md~", ".agent/spec.md~~",
                     "https://example.invalid/.agent/spec.md",
                     "https://example.invalid/docs/.agent/spec.md"):
            with self.subTest(path=path):
                root = self.project()
                entry = root / "AGENTS.md"
                original = f"See `{path}`.\n".encode("utf-8")
                entry.write_bytes(original)
                self.assertIn(("merge", "AGENTS.md"), install_entries(root, dry_run=True))
                self.assertEqual(entry.read_bytes(), original)
                self.assertIn(("merge", "AGENTS.md"), install_entries(root))
                merged = entry.read_bytes()
                self.assertTrue(merged.startswith(original))
                self.assertIn(install.REFERENCE, merged)
                before = (merged, entry.stat().st_mtime_ns)
                self.assertTrue(all(action == "unchanged" for action, _ in install_entries(root)))
                self.assertEqual((entry.read_bytes(), entry.stat().st_mtime_ns), before)

    def test_install_similar_reference_appends_once_then_is_idempotent(self):
        root = self.project()
        entry = root / "AGENTS.md"
        original = b"Keep `.agent/spec.md.backup` as a note.\n"
        entry.write_bytes(original)
        first = dict((path, action) for action, path in install_entries(root))
        merged = entry.read_bytes()
        self.assertEqual(first["AGENTS.md"], "merge")
        self.assertTrue(merged.startswith(original))
        self.assertEqual(merged.count(b".agent/spec.md"), 3)
        second = dict((path, action) for action, path in install_entries(root))
        self.assertEqual(second["AGENTS.md"], "unchanged")
        self.assertEqual(entry.read_bytes(), merged)

    def test_dry_run_does_not_create_target(self):
        root = self.project() / "not-created"
        self.assertEqual(len(install_entries(root, dry_run=True)), 8)
        self.assertFalse(root.exists())

    def test_directory_conflict_prevents_partial_install(self):
        for blocked_name in ("CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md"):
            with self.subTest(blocked_name=blocked_name):
                root = self.project()
                (root / blocked_name).mkdir(parents=True)
                with self.assertRaises(ValueError):
                    install_entries(root)
                self.assertFalse((root / "AGENTS.md").exists())

    def test_symlink_is_rejected_without_touching_destination(self):
        root = self.project()
        victim = root / "original.txt"
        victim.write_bytes(b"unchanged")
        (root / "CLAUDE.md").symlink_to(victim)
        with self.assertRaises(ValueError):
            install_entries(root)
        self.assertEqual(victim.read_bytes(), b"unchanged")
        self.assertFalse((root / "AGENTS.md").exists())

    def test_dangling_entry_link_rejects_all_modes_without_creating_destination(self):
        for relative in install.ENTRIES.values():
            with self.subTest(relative=relative):
                root = self.project()
                entry = root / relative
                entry.parent.mkdir(parents=True, exist_ok=True)
                missing = root / "uncreated-destination"
                entry.symlink_to(missing)
                before = {str(p.relative_to(root)): (p.lstat().st_mode, p.lstat().st_mtime_ns)
                          for p in root.rglob("*")}
                for mode in ([], ["--dry-run"], ["--check-updates"]):
                    with self.subTest(mode=mode), \
                            contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as raised:
                            main([str(root)] + mode)
                    self.assertEqual(raised.exception.code, 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn(f"入口路径包含符号链接: {relative}", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    self.assertTrue(entry.is_symlink())
                    self.assertEqual(entry.readlink(), missing)
                    self.assertFalse(missing.exists())
                    self.assertEqual(before, {str(p.relative_to(root)):
                                             (p.lstat().st_mode, p.lstat().st_mtime_ns)
                                             for p in root.rglob("*")})

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFO")
    def test_fifo_target_entry_rejects_all_modes_before_open_and_partial_install(self):
        root = self.project()
        (root / "AGENTS.md").write_bytes(b"# Local rules needing merge\n")
        blocked = root / ".agent/ROLE-MAP.md"
        blocked.parent.mkdir()
        os.mkfifo(blocked)
        ordinary = root / "local.txt"
        ordinary.write_bytes(b"unmanaged local bytes")
        before = {}
        for path in root.rglob("*"):
            info = path.lstat()
            before[str(path.relative_to(root))] = (
                info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns)
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            if path == blocked:
                self.fail("FIFO target must be rejected before opening; opening may block")
            return original_open(path, *args, **kwargs)

        for options in ({}, {"dry_run": True}, {"check_updates": True}):
            with self.subTest(options=options), patch.object(Path, "open", guarded_open):
                with self.assertRaisesRegex(ValueError, r"入口不是普通文件: \.agent/ROLE-MAP\.md"):
                    install_entries(root, **options)
                current = {}
                for path in root.rglob("*"):
                    info = path.lstat()
                    current[str(path.relative_to(root))] = (
                        info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns)
                self.assertEqual(current, before)
                self.assertFalse((root / "CLAUDE.md").exists())

    def test_copilot_parent_symlink_rejects_all_modes_without_touching_destination(self):
        root = self.project()
        destination = root / "external"
        destination.mkdir()
        keep = destination / "keep.txt"
        keep.write_bytes(b"preserve")
        alias = root / ".github"
        alias.symlink_to(destination, target_is_directory=True)
        for mode in ([], ["--dry-run"], ["--check-updates"]):
            with self.subTest(mode=mode), \
                    contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as raised:
                    main([str(root)] + mode)
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("入口路径包含符号链接: .github/copilot-instructions.md",
                          err.getvalue())
            self.assertEqual(keep.read_bytes(), b"preserve")
            self.assertFalse((root / "AGENTS.md").exists())

    def test_target_directory_symlink_is_rejected_in_all_modes(self):
        for existing in (False, True):
            for mode in ([], ["--dry-run"], ["--check-updates"]):
                with self.subTest(existing=existing, mode=mode):
                    root = self.project()
                    destination = root / "destination"
                    if existing:
                        destination.mkdir()
                        (destination / "local.txt").write_bytes(b"keep local content")
                    target = root / "target"
                    target.symlink_to(destination, target_is_directory=True)
                    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                              for p in destination.glob("*")}
                    with contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as raised:
                            main([str(target)] + mode)
                    self.assertEqual(raised.exception.code, 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("目标目录不能是符号链接", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    self.assertTrue(target.is_symlink())
                    self.assertEqual(destination.exists(), existing)
                    self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                              for p in destination.glob("*")})

    def test_target_with_symlinked_ancestor_is_rejected_without_writes(self):
        for mode in ({}, {"dry_run": True}, {"check_updates": True}):
            with self.subTest(mode=mode):
                root = self.project()
                destination = root / "destination"
                destination.mkdir()
                (destination / "keep.txt").write_bytes(b"keep")
                alias = root / "alias"
                alias.symlink_to(destination, target_is_directory=True)
                target = alias / "new-project"
                with self.assertRaisesRegex(ValueError, "目标路径包含符号链接"):
                    install_entries(target, **mode)
                self.assertTrue(alias.is_symlink())
                self.assertFalse(target.exists())
                self.assertEqual((destination / "keep.txt").read_bytes(), b"keep")
                self.assertEqual({p.name for p in destination.iterdir()}, {"keep.txt"})

    def test_relative_target_with_symlinked_ancestor_is_rejected(self):
        for mode in ({}, {"dry_run": True}, {"check_updates": True}):
            with self.subTest(mode=mode):
                root = self.project()
                destination = root / "destination"
                destination.mkdir()
                alias = root / "alias"
                alias.symlink_to(destination, target_is_directory=True)
                with patch.object(Path, "cwd", return_value=root):
                    with self.assertRaisesRegex(ValueError, "目标路径包含符号链接"):
                        install_entries(Path("alias/new-project"), **mode)
                self.assertFalse((destination / "new-project").exists())
                self.assertEqual(list(destination.iterdir()), [])

    def test_target_with_dangling_symlink_ancestor_is_rejected(self):
        for mode in ({}, {"dry_run": True}, {"check_updates": True}):
            with self.subTest(mode=mode):
                root = self.project()
                missing = root / "missing-destination"
                alias = root / "alias"
                alias.symlink_to(missing, target_is_directory=True)
                target = alias / "new-project"
                with self.assertRaisesRegex(ValueError, "目标路径包含符号链接"):
                    install_entries(target, **mode)
                self.assertTrue(alias.is_symlink())
                self.assertEqual(alias.readlink(), missing)
                self.assertFalse(missing.exists())
                self.assertFalse(target.exists())

    def test_non_symlink_dotdot_target_path_remains_installable(self):
        root = self.project()
        (root / "parent").mkdir()
        target = root / "parent" / ".." / "target"
        actions = install_entries(target)
        self.assertEqual(len(actions), 8)
        self.assertTrue(all(action == "create" for action, _ in actions))
        self.assertTrue((root / "target/AGENTS.md").is_file())

    def test_relative_non_symlink_dotdot_target_path_remains_installable(self):
        root = self.project()
        (root / "parent").mkdir()
        with patch.object(Path, "cwd", return_value=root):
            actions = install_entries(Path("parent/../target"))
        self.assertEqual(len(actions), 8)
        self.assertTrue(all(action == "create" for action, _ in actions))
        self.assertTrue((root / "target/AGENTS.md").is_file())

    def test_relative_dotdot_after_missing_component_normalizes_to_target(self):
        root = self.project()
        with patch.object(Path, "cwd", return_value=root):
            actions = install_entries(Path("missing/../target"))
        self.assertEqual(len(actions), 8)
        self.assertTrue(all(action == "create" for action, _ in actions))
        self.assertFalse((root / "missing").exists())
        self.assertTrue((root / "target/AGENTS.md").is_file())

    def test_dotdot_cannot_hide_regular_file_ancestor_in_all_modes(self):
        for relative in (False, True):
            for mode in ({}, {"dry_run": True}, {"check_updates": True}):
                with self.subTest(relative=relative, mode=mode):
                    root = self.project()
                    blocker = root / "file"
                    blocker.write_bytes(b"keep local file")
                    before = (blocker.read_bytes(), blocker.stat().st_mtime_ns)
                    target = Path("file/../target")
                    if not relative:
                        target = root / target
                    with patch.object(Path, "cwd", return_value=root):
                        with self.assertRaisesRegex(ValueError, "目标父路径不是目录"):
                            install_entries(target, **mode)
                    self.assertFalse((root / "target").exists())
                    self.assertEqual(list(root.iterdir()), [blocker])
                    self.assertEqual((blocker.read_bytes(), blocker.stat().st_mtime_ns), before)

    def test_dotdot_does_not_hide_symlink_in_relative_target_path(self):
        root = self.project()
        destination = root / "destination"
        destination.mkdir()
        (root / "parent").mkdir()
        alias = root / "alias"
        alias.symlink_to(destination, target_is_directory=True)
        targets = ("alias/../target", "parent/../alias/new-project")
        for relative in targets:
            for mode in ({}, {"dry_run": True}, {"check_updates": True}):
                with self.subTest(relative=relative, mode=mode), \
                        patch.object(Path, "cwd", return_value=root):
                    with self.assertRaisesRegex(ValueError, "目标路径包含符号链接"):
                        install_entries(Path(relative), **mode)
                    self.assertFalse((root / "target").exists())
                    self.assertFalse((destination / "new-project").exists())
                    self.assertEqual(list(destination.iterdir()), [])

    def test_cli_preview_prints_plan(self):
        root = self.project() / "preview"
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(root), "--dry-run"]), 0)
        self.assertIn("create: AGENTS.md", output.getvalue())
        self.assertFalse(root.exists())

    def test_cli_rejects_conflicting_read_only_modes_without_target_write(self):
        root = self.project() / "conflict"
        with contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as raised:
                main([str(root), "--dry-run", "--check-updates"])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("not allowed with argument", errors.getvalue())
        self.assertFalse(root.exists())

    def test_cli_rejects_abbreviated_mode_option_without_target_write(self):
        root = self.project() / "abbreviation"
        with contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as raised:
                main([str(root), "--dry"])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("unrecognized arguments: --dry", errors.getvalue())
        self.assertFalse(root.exists())

    def test_cli_rejects_embedded_null_target_without_target_write(self):
        root = self.project()
        with contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as raised:
                main(["bad\x00path"])
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("安装失败:", errors.getvalue())
        self.assertTrue("null byte" in errors.getvalue() or
                        "embedded null" in errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())
        self.assertEqual(list(root.iterdir()), [])

    def test_cli_requires_target_argument_without_writes(self):
        root = self.project()
        with contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as raised:
                main([])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("the following arguments are required: target", errors.getvalue())
        self.assertFalse(any(root.iterdir()))

    def test_cli_help_exits_before_install_and_writes_nothing(self):
        root = self.project()
        with contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as raised:
                main(["--help"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("usage:", output.getvalue())
        self.assertEqual(errors.getvalue(), "")
        self.assertFalse(any(root.iterdir()))

    def test_cli_dry_run_does_not_merge_existing_entry(self):
        root = self.project()
        original = b"# Project rules\r\nKeep these rules."
        entry = root / "AGENTS.md"
        entry.write_bytes(original)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(root), "--dry-run"]), 0)
        self.assertIn("merge: AGENTS.md", output.getvalue())
        self.assertEqual(entry.read_bytes(), original)
        self.assertEqual(set(root.iterdir()), {entry})

    def test_parent_file_conflict_prevents_partial_install(self):
        root = self.project()
        parent = root / ".cursor"
        parent.write_bytes(b"existing project configuration")
        with self.assertRaisesRegex(ValueError, "父路径不是目录"):
            install_entries(root)
        self.assertEqual(parent.read_bytes(), b"existing project configuration")
        self.assertEqual(set(root.iterdir()), {parent})

    def test_existing_target_file_rejected_in_all_modes(self):
        root = self.project()
        target = root / "target"
        original = b"keep target file"
        target.write_bytes(original)
        before = target.stat().st_mtime_ns
        for relative in (False, True):
            for mode in ({}, {"dry_run": True}, {"check_updates": True}):
                with self.subTest(relative=relative, mode=mode):
                    candidate = Path("target") if relative else target
                    with patch.object(Path, "cwd", return_value=root):
                        with self.assertRaisesRegex(ValueError, "目标必须是目录"):
                            install_entries(candidate, **mode)
                    self.assertEqual(target.read_bytes(), original)
                    self.assertEqual(target.stat().st_mtime_ns, before)
                    self.assertEqual(list(root.iterdir()), [target])

    def test_cli_relative_target_full_install_workflow(self):
        root = self.project()
        (root / "parent").mkdir()
        target = root / "项目 target"
        command = [sys.executable, "-B", str(RUNS.parent / "install.py"),
                   "parent/../项目 target"]

        def run(*flags):
            result = subprocess.run(command + list(flags), cwd=root,
                                    capture_output=True, text=True,
                                    encoding="utf-8", timeout=10)
            self.assertEqual(result.stderr, "")
            return result

        for flags, status, action in ((["--dry-run"], 0, "create"),
                                      (["--check-updates"], 1, "missing"),
                                      ([], 0, "create")):
            with self.subTest(flags=flags):
                result = run(*flags)
                self.assertEqual(result.returncode, status)
                self.assertEqual(set(result.stdout.splitlines()),
                                 {f"{action}: {p}" for p in install.ENTRIES.values()})
                self.assertEqual(target.exists(), not flags)
        before = {p.relative_to(target): (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in target.rglob("*") if p.is_file()}
        self.assertEqual(set(before), {Path(p) for p in install.ENTRIES.values()})
        for flags, action in ((["--check-updates"], "current"), ([], "unchanged")):
            with self.subTest(flags=flags):
                result = run(*flags)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(set(result.stdout.splitlines()),
                                 {f"{action}: {p}" for p in install.ENTRIES.values()})
                self.assertEqual(before,
                                 {p.relative_to(target): (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in target.rglob("*") if p.is_file()})
        self.assertEqual(set(root.iterdir()), {root / "parent", target})
        self.assertEqual(list((root / "parent").iterdir()), [])
        changed = Path(".agent/verify/VERIFY.md")
        entry = target / changed
        entry.write_bytes(entry.read_bytes() + b"\n# Local verification note\n")
        before[changed] = (entry.read_bytes(), entry.stat().st_mtime_ns)
        for flags, status, other_action in ((["--check-updates"], 1, "current"),
                                             ([], 0, "unchanged")):
            with self.subTest(drift=True, flags=flags):
                result = run(*flags)
                self.assertEqual(result.returncode, status)
                self.assertEqual(set(result.stdout.splitlines()),
                                 {f"different: {changed.as_posix()}"} |
                                 {f"{other_action}: {p}" for p in install.ENTRIES.values()
                                  if Path(p) != changed})
                self.assertEqual(before,
                                 {p.relative_to(target): (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in target.rglob("*") if p.is_file()})

    def test_cli_relative_dot_target_uses_working_directory_root(self):
        root = self.project()
        command = [sys.executable, "-B", str(RUNS.parent / "install.py"), "."]
        preview = subprocess.run(command + ["--dry-run"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(preview.stderr, "")
        self.assertEqual(set(preview.stdout.splitlines()),
                         {f"create: {p}" for p in install.ENTRIES.values()})
        self.assertEqual(list(root.iterdir()), [])
        missing = subprocess.run(command + ["--check-updates"], cwd=root,
                                 capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertEqual(missing.stderr, "")
        self.assertEqual(set(missing.stdout.splitlines()),
                         {f"missing: {p}" for p in install.ENTRIES.values()})
        installed = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                   encoding="utf-8", timeout=10)
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertEqual(installed.stderr, "")
        self.assertEqual(set(installed.stdout.splitlines()),
                         {f"create: {p}" for p in install.ENTRIES.values()})

    def test_cli_relative_file_conflicts_use_actual_working_directory(self):
        root = self.project()
        blocker = root / "file"
        blocker.write_bytes(b"keep existing file")
        before = (blocker.read_bytes(), blocker.stat().st_mtime_ns)
        script = RUNS.parent / "install.py"
        for target, message in (("file", "目标必须是目录"),
                                ("file/../target", "目标父路径不是目录")):
            for mode in ([], ["--dry-run"], ["--check-updates"]):
                with self.subTest(target=target, mode=mode):
                    result = subprocess.run(
                        [sys.executable, "-B", str(script), target, *mode],
                        cwd=root, capture_output=True, text=True,
                        encoding="utf-8", timeout=10)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("安装失败:", result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(list(root.iterdir()), [blocker])
                    self.assertEqual((blocker.read_bytes(),
                                      blocker.stat().st_mtime_ns), before)

    def test_cli_relative_target_symlink_rejected_without_writes(self):
        root = self.project()
        destination = root / "destination"
        destination.mkdir()
        alias = root / "alias"
        alias.symlink_to(destination, target_is_directory=True)
        command = [sys.executable, "-B", str(RUNS.parent / "install.py"), "alias"]
        for flags in ([], ["--dry-run"], ["--check-updates"]):
            with self.subTest(flags=flags):
                result = subprocess.run(command + flags, cwd=root,
                                        capture_output=True, text=True,
                                        encoding="utf-8", timeout=10)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn("目标目录不能是符号链接", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(list(destination.iterdir()), [])

    def test_cli_encoding_error_exits_without_partial_merge(self):
        for preview in (False, True):
            with self.subTest(dry_run=preview):
                root = self.project()
                entry, invalid = root / "AGENTS.md", root / "CLAUDE.md"
                entry.write_bytes(b"# Custom rules\n")
                invalid.write_bytes(b"\xff")
                args = [str(root)] + (["--dry-run"] if preview else [])
                with contextlib.redirect_stdout(io.StringIO()) as output, \
                        contextlib.redirect_stderr(io.StringIO()) as errors:
                    with self.assertRaises(SystemExit) as raised:
                        main(args)
                self.assertEqual(raised.exception.code, 1)
                self.assertTrue(errors.getvalue().startswith("安装失败:"))
                self.assertIn("入口 CLAUDE.md", errors.getvalue())
                self.assertNotIn("Traceback", errors.getvalue())
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(entry.read_bytes(), b"# Custom rules\n")
                self.assertEqual(invalid.read_bytes(), b"\xff")
                self.assertEqual(set(root.iterdir()), {entry, invalid})

    def test_target_read_error_identifies_entry_in_all_modes_without_writes(self):
        root = self.project()
        first, blocked = root / "AGENTS.md", root / ".agent/ROLE-MAP.md"
        first.write_bytes(b"# Local rules\n")
        blocked.parent.mkdir()
        blocked.write_bytes(b"# Local mapping\n")
        original_read = Path.read_bytes
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in (first, blocked)}

        def fail_read(path):
            if path == blocked:
                raise PermissionError("simulated target denial")
            return original_read(path)

        for mode in ([], ["--dry-run"], ["--check-updates"]):
            with self.subTest(mode=mode), \
                    patch.object(Path, "read_bytes", fail_read), \
                    contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as raised:
                    main([str(root)] + mode)
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("读取入口 .agent/ROLE-MAP.md 失败", err.getvalue())
            self.assertIn("simulated target denial", err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
            self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                      for p in (first, blocked)})
            self.assertEqual({p for p in root.rglob("*") if p.is_file()}, set(before))

    def test_target_stat_success_distinguishes_files_from_special_entries(self):
        kinds = ("current", "local", "directory")
        if hasattr(os, "mkfifo"):
            kinds += ("fifo",)
        for source in ("CLAUDE.md", "ROLE-MAP.md"):
            for kind in kinds:
                with self.subTest(source=source, kind=kind):
                    root = self.project()
                    (root / "AGENTS.md").write_bytes(b"# Local rules awaiting merge\n")
                    relative = install.ENTRIES[source]
                    entry = root / relative
                    entry.parent.mkdir(parents=True, exist_ok=True)
                    special = kind in ("directory", "fifo")
                    if kind == "directory":
                        entry.mkdir()
                    elif kind == "fifo":
                        os.mkfifo(entry)
                    else:
                        content = ((install.TEMPLATES / source).read_bytes()
                                   if kind == "current" else b"# Preserve local rules\n")
                        entry.write_bytes(content)

                    def snapshot():
                        return {str(p.relative_to(root)): (
                            p.read_bytes() if p.is_file() else None,
                            p.stat().st_mode, p.stat().st_ino, p.stat().st_mtime_ns)
                            for p in root.rglob("*")}

                    before = snapshot()
                    original_exists, original_open = Path.exists, Path.open

                    def exists(path):
                        return False if path == entry else original_exists(path)

                    def guarded_open(path, *args, **kwargs):
                        if path == entry and special:
                            self.fail("special target must be rejected before opening")
                        return original_open(path, *args, **kwargs)

                    for options in ({"dry_run": True}, {"check_updates": True}, {}):
                        with self.subTest(options=options), \
                                patch.object(Path, "exists", exists), \
                                patch.object(Path, "open", guarded_open):
                            if special:
                                with self.assertRaisesRegex(ValueError, re.escape(
                                        f"入口不是普通文件: {relative}")):
                                    install_entries(root, **options)
                            else:
                                actions = {p: a for a, p in install_entries(root, **options)}
                                expected = ("current" if options.get("check_updates") else "unchanged")
                                if kind == "local":
                                    expected = ("different" if source in install.STANDALONE or
                                                options.get("check_updates") else "merge")
                                self.assertEqual(actions[relative], expected)
                        if special or options:
                            self.assertEqual(snapshot(), before)
                        elif kind == "current" or source in install.STANDALONE:
                            self.assertEqual(snapshot()[relative], before[relative])
                        else:
                            self.assertTrue(entry.read_bytes().startswith(content))
                            self.assertEqual(entry.read_bytes().count(install.REFERENCE), 1)
                            self.assertEqual(entry.stat().st_ino, before[relative][2])

    def test_target_stat_failure_rejects_before_writes_when_exists_reports_false(self):
        root = self.project()
        (root / "AGENTS.md").write_bytes(b"# Local rules awaiting merge\n")
        original_exists, original_stat = Path.exists, Path.stat
        for relative, code in (("CLAUDE.md", errno.EACCES), (".agent/ROLE-MAP.md", errno.EIO)):
            blocked = root / relative
            blocked.parent.mkdir(parents=True, exist_ok=True)
            blocked.write_bytes(b"# Keep local content\n")

            def snapshot():
                return {str(p.relative_to(root)): (
                    p.read_bytes() if p.is_file() else None,
                    p.stat().st_ino, p.stat().st_mtime_ns) for p in root.rglob("*")}

            before = snapshot()
            error = OSError(code, "simulated target stat failure", str(blocked))

            def exists(path):
                return False if path == blocked else original_exists(path)

            def stat(path, *args, **kwargs):
                if path == blocked and kwargs.get("follow_symlinks", True):
                    raise error
                return original_stat(path, *args, **kwargs)

            for options, flags in (({}, []), ({"dry_run": True}, ["--dry-run"]),
                                   ({"check_updates": True}, ["--check-updates"])):
                with self.subTest(relative=relative, options=options):
                    with patch.object(Path, "exists", exists), patch.object(Path, "stat", stat):
                        with self.assertRaises(type(error)) as raised:
                            install_entries(root, **options)
                        self.assertEqual(raised.exception.errno, code)
                        self.assertEqual(raised.exception.filename, str(blocked))
                        self.assertIs(raised.exception.__cause__, error)
                        self.assertIn(f"读取入口元数据 {relative} 失败", str(raised.exception))
                        with contextlib.redirect_stdout(io.StringIO()) as out, \
                                contextlib.redirect_stderr(io.StringIO()) as err:
                            with self.assertRaises(SystemExit) as exited:
                                main([str(root)] + flags)
                        self.assertEqual(exited.exception.code, 1)
                        self.assertEqual(out.getvalue(), "")
                        self.assertIn(f"读取入口元数据 {relative} 失败", err.getvalue())
                        self.assertNotIn("Traceback", err.getvalue())
                    self.assertEqual(snapshot(), before)

        before = snapshot()
        expected = {relative: ("merge" if relative in ("AGENTS.md", "CLAUDE.md") else
                               "different" if relative == ".agent/ROLE-MAP.md" else "create")
                    for relative in install.ENTRIES.values()}
        preview = {p: action for action, p in install_entries(root, dry_run=True)}
        self.assertEqual(preview, expected)
        self.assertEqual(snapshot(), before)
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main([str(root)]), 0)
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(set(out.getvalue().splitlines()),
                         {f"{action}: {p}" for p, action in expected.items()})
        self.assertEqual(snapshot()[".agent/ROLE-MAP.md"], before[".agent/ROLE-MAP.md"])
        for relative in ("AGENTS.md", "CLAUDE.md"):
            entry = root / relative
            self.assertTrue(entry.read_bytes().startswith(before[relative][0]))
            self.assertEqual(entry.read_bytes().count(install.REFERENCE), 1)
            self.assertEqual(entry.stat().st_ino, before[relative][1])
        completed = snapshot()
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main([str(root)]), 0)
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(set(out.getvalue().splitlines()),
                         {f"{'different' if p == '.agent/ROLE-MAP.md' else 'unchanged'}: {p}"
                          for p in install.ENTRIES.values()})
        self.assertEqual(snapshot(), completed)

    def test_target_read_diagnostic_preserves_os_error_metadata(self):
        root = self.project()
        entry = root / "CLAUDE.md"
        entry.write_bytes(b"# Local rules\n")
        before = (entry.read_bytes(), entry.stat().st_mtime_ns)
        original_read = Path.read_bytes
        for error in (PermissionError("denied without errno"),
                      PermissionError(errno.EACCES, "denied", str(entry)),
                      FileNotFoundError(errno.ENOENT, "disappeared", str(entry))):
            for mode in ({}, {"dry_run": True}, {"check_updates": True}):
                with self.subTest(error=repr(error), mode=mode):
                    def fail_read(path):
                        if path == entry:
                            raise error
                        return original_read(path)

                    with patch.object(Path, "read_bytes", fail_read):
                        with self.assertRaises(type(error)) as raised:
                            install_entries(root, **mode)
                    self.assertEqual(raised.exception.errno, error.errno)
                    self.assertEqual(raised.exception.filename, error.filename)
                    self.assertIs(raised.exception.__cause__, error)
                    self.assertIn("读取入口 CLAUDE.md 失败", str(raised.exception))
                    self.assertEqual((entry.read_bytes(), entry.stat().st_mtime_ns), before)
                    self.assertEqual(set(root.iterdir()), {entry})

    def test_suppressed_exists_error_cannot_bypass_shared_spec_protection(self):
        original_exists, original_stat = Path.exists, Path.stat
        for options, flags in (({}, []), ({"dry_run": True}, ["--dry-run"]),
                               ({"check_updates": True}, ["--check-updates"])):
            with self.subTest(options=options):
                root = self.project()
                spec = root / ".agent/spec.md"
                spec.parent.mkdir()
                spec.write_bytes(b"# Shared spec\n")
                os.link(spec, root / "AGENTS.md")

                def snapshot():
                    return {str(p.relative_to(root)): (
                        p.read_bytes() if p.is_file() else None,
                        p.stat().st_ino, p.stat().st_mtime_ns)
                        for p in root.rglob("*")}

                before = snapshot()
                error = PermissionError(errno.EACCES, "simulated stat denial", str(spec))

                def exists(path):
                    return False if path == spec else original_exists(path)

                def stat(path, *args, **kwargs):
                    if path == spec:
                        raise error
                    return original_stat(path, *args, **kwargs)

                with patch.object(Path, "exists", exists), patch.object(Path, "stat", stat):
                    with self.assertRaises(PermissionError) as raised:
                        install_entries(root, **options)
                    self.assertEqual(raised.exception.errno, errno.EACCES)
                    self.assertEqual(raised.exception.filename, str(spec))
                    self.assertIs(raised.exception.__cause__, error)
                    self.assertIn("读取入口元数据 .agent/spec.md 失败", str(raised.exception))
                    with contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as exited:
                            main([str(root)] + flags)
                    self.assertEqual(exited.exception.code, 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("读取入口元数据 .agent/spec.md 失败", err.getvalue())
                self.assertEqual(snapshot(), before)

    def test_protected_entry_metadata_failure_has_context_before_any_writes(self):
        root = self.project()
        (root / "AGENTS.md").write_bytes(b"# Local rules awaiting merge\n")
        blocked = root / ".agent/ROLE-MAP.md"
        blocked.parent.mkdir()
        blocked.write_bytes(b"# Local mapping\n")
        before = {p: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                  for p in root.rglob("*") if p.is_file()}
        original_read, original_stat = Path.read_bytes, Path.stat
        error = OSError(errno.EIO, "simulated metadata failure", str(blocked))

        for mode, flags in (({}, []), ({"dry_run": True}, ["--dry-run"]),
                            ({"check_updates": True}, ["--check-updates"])):
            with self.subTest(mode=mode):
                armed = False

                def read(path):
                    nonlocal armed
                    data = original_read(path)
                    if path == blocked:
                        armed = True
                    return data

                def stat(path, *args, **kwargs):
                    if path == blocked and armed:
                        raise error
                    return original_stat(path, *args, **kwargs)

                with patch.object(Path, "read_bytes", read), patch.object(Path, "stat", stat):
                    with self.assertRaises(OSError) as raised:
                        install_entries(root, **mode)
                    self.assertEqual(raised.exception.errno, errno.EIO)
                    self.assertEqual(raised.exception.filename, str(blocked))
                    self.assertIs(raised.exception.__cause__, error)
                    self.assertIn("读取入口元数据 .agent/ROLE-MAP.md 失败", str(raised.exception))
                    armed = False
                    with contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as exited:
                            main([str(root)] + flags)
                    self.assertEqual(exited.exception.code, 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("读取入口元数据 .agent/ROLE-MAP.md 失败", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                self.assertEqual(before, {
                    p: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                    for p in root.rglob("*") if p.is_file()})

    def test_write_diagnostic_preserves_os_error_metadata_and_partial_warning(self):
        for merge in (False, True):
            for code in (errno.EACCES, errno.ENOSPC):
                with self.subTest(merge=merge, errno=code):
                    root = self.project()
                    blocked = root / "CLAUDE.md"
                    if merge:
                        blocked.write_bytes(b"# Local rules\n")
                    error = OSError(code, "simulated write failure", str(blocked))
                    original_open = Path.open

                    def fail_open(path, mode="r", *args, **kwargs):
                        if path == blocked and mode in ("xb", "ab"):
                            raise error
                        return original_open(path, mode, *args, **kwargs)

                    with patch.object(Path, "open", fail_open):
                        with self.assertRaises(type(error)) as raised:
                            install_entries(root)
                    self.assertEqual(raised.exception.errno, code)
                    self.assertEqual(raised.exception.filename, str(blocked))
                    self.assertIs(raised.exception.__cause__, error)
                    self.assertIn("可能已有部分产物", str(raised.exception))
                    self.assertTrue((root / "AGENTS.md").is_file())
                    self.assertFalse((root / ".cursor").exists())
                    self.assertEqual(blocked.exists(), merge)
                    if merge:
                        self.assertEqual(blocked.read_bytes(), b"# Local rules\n")
