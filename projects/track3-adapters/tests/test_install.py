import contextlib
import io
import re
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
        self.assertEqual(len(install_entries(root)), 4)
        before = {str(p.relative_to(root)): p.read_bytes()
                  for p in root.rglob("*") if p.is_file()}
        self.assertEqual(set(before), {"AGENTS.md", "CLAUDE.md", "README.md",
                                       ".cursor/rules/agent.mdc"})
        self.assertTrue(before[".cursor/rules/agent.mdc"].startswith(
            b"---\nalwaysApply: true\n---\n"))
        self.assertTrue(all(a == "unchanged" for a, _ in install_entries(root)))
        self.assertEqual(before, {str(p.relative_to(root)): p.read_bytes()
                                  for p in root.rglob("*") if p.is_file()})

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
        self.assertEqual(len(preview), 4)
        self.assertFalse(root.exists())
        result = dict((relative, action) for action, relative in install_entries(root))
        self.assertEqual(set(result.values()), {"create"})
        installed = {
            "AGENTS.md": "AGENTS.md",
            "CLAUDE.md": "CLAUDE.md",
            "cursor-rules.md": ".cursor/rules/agent.mdc",
            "README-片段.md": "README.md",
        }
        for source, relative in installed.items():
            with self.subTest(relative=relative):
                actual = (root / relative).read_text(encoding="utf-8")
                expected = (TEMPLATES / source).read_text(encoding="utf-8")
                if relative.endswith(".mdc"):
                    expected = "---\nalwaysApply: true\n---\n\n" + expected
                self.assertEqual(actual, expected)
                self.assertEqual(actual.count("默认 observe"), 1)
        self.assertTrue(all(action == "unchanged"
                            for action, _ in install_entries(root)))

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

    def test_spec_reference_requires_complete_path_token(self):
        for existing, expected in (
                (b"See `.agent/spec.md`.\n", "unchanged"),
                (b"See (.agent/spec.md)!\n", "unchanged"),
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
        self.assertEqual(len(install_entries(root, dry_run=True)), 4)
        self.assertFalse(root.exists())

    def test_directory_conflict_prevents_partial_install(self):
        root = self.project()
        (root / "CLAUDE.md").mkdir()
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

    def test_cli_preview_prints_plan(self):
        root = self.project() / "preview"
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main([str(root), "--dry-run"]), 0)
        self.assertIn("create: AGENTS.md", output.getvalue())
        self.assertFalse(root.exists())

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
                self.assertNotIn("Traceback", errors.getvalue())
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(entry.read_bytes(), b"# Custom rules\n")
                self.assertEqual(invalid.read_bytes(), b"\xff")
                self.assertEqual(set(root.iterdir()), {entry, invalid})
