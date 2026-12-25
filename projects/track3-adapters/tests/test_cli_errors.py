import contextlib
import errno
import io
import os
import subprocess
import sys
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
        return err.getvalue()

    def test_install_help_describes_supported_modes(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as raised:
                install.main(["--help"])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("预览与更新检查", out.getvalue())
        self.assertIn("--dry-run", out.getvalue())
        self.assertIn("--check-updates", out.getvalue())
        self.assertEqual(err.getvalue(), "")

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

    def test_real_clis_work_from_another_directory_with_relative_target(self):
        root = self.project() / "调用方 目录"
        root.mkdir()
        scripts = Path(__file__).resolve().parents[1]
        target = root / "目标 项目"

        def invoke(script, *arguments, expected=0):
            result = subprocess.run(
                [sys.executable, "-B", str(scripts / script), *arguments],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10)
            self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
            self.assertEqual(result.stderr, "")
            return result.stdout.splitlines()

        self.assertEqual(invoke("template_sync.py", "--check"), [])
        expected_create = {f"create: {path}" for path in install.ENTRIES.values()}
        self.assertEqual(set(invoke("install.py", target.name, "--dry-run")), expected_create)
        self.assertFalse(target.exists())
        self.assertEqual(set(invoke("install.py", target.name)), expected_create)
        self.assertEqual(set(invoke("install.py", target.name, "--check-updates")),
                         {f"current: {path}" for path in install.ENTRIES.values()})
        entry = target / "AGENTS.md"
        entry.write_bytes(entry.read_bytes() + "\n# 本地规则\n".encode("utf-8"))
        before = {str(p.relative_to(target)): (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in target.rglob("*") if p.is_file()}
        changed = invoke("install.py", target.name, "--check-updates", expected=1)
        self.assertIn("different: AGENTS.md", changed)
        self.assertEqual(len(changed), 8)
        self.assertEqual(before, {str(p.relative_to(target)): (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in target.rglob("*") if p.is_file()})

    def test_real_cli_failures_preserve_files_and_propagate_exit_codes(self):
        root = self.project()
        scripts = Path(__file__).resolve().parents[1]
        target = root / "target"
        target.mkdir()
        (target / "AGENTS.md").write_bytes(b"# Pending local merge\n")
        (target / "CLAUDE.md").write_bytes(b"header\n\xff")
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in target.iterdir()}
        calls = [("install.py", ["missing", "--dry"], 2, "usage:"),
                 ("template_sync.py", ["--che"], 2, "usage:")]
        calls += [("install.py", [target.name] + mode, 1, "读取入口 CLAUDE.md 失败")
                  for mode in ([], ["--dry-run"], ["--check-updates"])]
        for script, arguments, code, diagnostic in calls:
            with self.subTest(script=script, arguments=arguments):
                result = subprocess.run(
                    [sys.executable, "-B", str(scripts / script), *arguments],
                    cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(diagnostic, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse((root / "missing").exists())
                self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                          for p in target.iterdir()})

        # 模拟维护者修复编码，随后由真实进程重新预检、合并及重装。
        repaired = "# 修复后的本地规则\r\n".encode("utf-8")
        (target / "CLAUDE.md").write_bytes(repaired)
        prefixes = {"AGENTS.md": before["AGENTS.md"][0], "CLAUDE.md": repaired}
        for repeat in (False, True):
            if repeat:
                snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                            for p in target.rglob("*") if p.is_file()}
            result = subprocess.run(
                [sys.executable, "-B", str(scripts / "install.py"), target.name],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            expected = {f"{'unchanged' if repeat else 'merge' if path in prefixes else 'create'}: {path}"
                        for path in install.ENTRIES.values()}
            self.assertEqual(set(result.stdout.splitlines()), expected)
            for name, prefix in prefixes.items():
                self.assertTrue((target / name).read_bytes().startswith(prefix))
            if repeat:
                self.assertEqual(snapshot, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                            for p in target.rglob("*") if p.is_file()})

    def test_unavailable_result_stream_reports_failure_and_retry_preserves_state(self):
        canonical = {n: (template_sync.TEMPLATES / n).read_bytes() for n in install.ENTRIES}
        cases = [(install.main, flags, not flags, "安装结果输出失败")
                 for flags in ([], ["--dry-run"], ["--check-updates"])]
        cases += [(template_sync.main, [mode], mode == "--write", "模板同步结果输出失败")
                  for mode in ("--check", "--write")]
        scenarios = [(*case, absent) for case in cases for absent in (False, True)]
        for main, flags, writes, diagnostic, absent in scenarios:
            with self.subTest(tool=main.__module__, flags=flags, absent=absent):
                directory = self.project() / "artifacts"
                args = [str(directory)] + flags if main is install.main else flags
                stream = None if absent else io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
                if stream is not None:
                    stream.close()

                def snapshot():
                    return {str(p.relative_to(directory)): (
                        p.read_bytes() if p.is_file() else None,
                        p.stat().st_ino, p.stat().st_mtime_ns) for p in directory.rglob("*")}

                with patch.object(template_sync, "TEMPLATES", directory):
                    with contextlib.redirect_stdout(stream), \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as raised:
                            main(args)
                        self.assertIs(sys.stdout, stream)
                    self.assertEqual(raised.exception.code, 1)
                    self.assertIn(diagnostic, err.getvalue())
                    if absent:
                        self.assertIn("标准输出不可用", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    if writes:
                        self.assertIn("可能已写入", err.getvalue())
                        if main is install.main:
                            self.assertTrue(all(a == "current" for a, _ in
                                                install.install_entries(directory, check_updates=True)))
                        else:
                            self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir()},
                                             canonical)
                    else:
                        self.assertFalse(directory.exists())
                    before = snapshot()
                    with contextlib.redirect_stdout(io.StringIO()), \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        expected = int(flags in (["--check"], ["--check-updates"]))
                        self.assertEqual(main(args), expected)
                    self.assertEqual(err.getvalue(), "")
                    self.assertEqual(snapshot(), before)
                    self.assertEqual(directory.exists(), writes)
                    if main is template_sync.main and writes:
                        with contextlib.redirect_stdout(None):
                            self.assertEqual(main(["--check"]), 0)
                        self.assertEqual(snapshot(), before)

    def test_closed_stdout_in_script_process_exits_cleanly_in_all_modes(self):
        runner = """import runpy, sys
from pathlib import Path
script = Path(sys.argv[1])
sys.path.insert(0, str(script.parent))
sys.argv = [str(script), *sys.argv[2:]]
sys.stdout.close()
runpy.run_path(str(script), run_name="__main__")
"""
        cases = [("install.py", flags, not flags, "安装结果输出失败")
                 for flags in ([], ["--dry-run"], ["--check-updates"])]
        cases += [("template_sync.py", [mode], mode == "--write", "模板同步结果输出失败")
                  for mode in ("--check", "--write")]
        for script_name, flags, writes, diagnostic in cases:
            with self.subTest(script=script_name, flags=flags):
                root = self.project()
                directory = root / "artifacts"
                script = RUNS.parent / script_name
                args = [str(directory), *flags]
                if script_name == "template_sync.py":
                    for name in (script_name, "automation_guidance.py",
                                 "verification_template.py", "role_mapping_template.py"):
                        (root / name).write_bytes((RUNS.parent / name).read_bytes())
                    script = root / script_name
                    directory = root / "templates"
                    args = flags
                result = subprocess.run(
                    [sys.executable, "-B", "-c", runner, str(script), *args],
                    cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10,
                    env={"PYTHONIOENCODING": "utf-8"})
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn(diagnostic, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("Exception ignored", result.stderr)
                self.assertEqual(directory.exists(), writes)
                if writes:
                    self.assertIn("可能已写入", result.stderr)
                    if script_name == "install.py":
                        self.assertEqual(install.install_entries(directory, check_updates=True),
                                         [("current", p) for p in install.ENTRIES.values()])
                    else:
                        self.assertEqual(template_sync.synchronize(directory), [])

    def test_install_cli_output_failure_reports_state_and_allows_retry(self):
        cases = ((flags, stage, code) for flags in ([], ["--dry-run"], ["--check-updates"])
                 for stage in ("write", "flush") for code in (errno.EPIPE, errno.ENOSPC))
        for flags, stage, code in cases:
            with self.subTest(flags=flags, stage=stage, errno=code):
                target = self.project() / "target"
                action = "missing" if flags == ["--check-updates"] else "create"

                class FailingOutput(io.StringIO):
                    def write(self, text):
                        if stage == "write" and "CLAUDE.md" in text:
                            raise OSError(code, "simulated install output failure")
                        return super().write(text)

                    def flush(self):
                        if stage == "flush":
                            raise OSError(code, "simulated install output failure")
                        return super().flush()

                def snapshot():
                    return {str(p.relative_to(target)): (
                        p.read_bytes() if p.is_file() else None,
                        p.stat().st_ino, p.stat().st_mtime_ns) for p in target.rglob("*")}

                with contextlib.redirect_stdout(FailingOutput()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as raised:
                        install.main([str(target)] + flags)
                self.assertEqual(raised.exception.code, 1)
                accepted = ["AGENTS.md"] if stage == "write" else install.ENTRIES.values()
                self.assertEqual(out.getvalue(), "".join(f"{action}: {p}\n" for p in accepted))
                self.assertIn("安装结果输出失败", err.getvalue())
                self.assertIn("simulated install output failure", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                if flags:
                    self.assertFalse(target.exists())
                else:
                    self.assertIn("入口可能已写入", err.getvalue())
                    checked = install.install_entries(target, check_updates=True)
                    self.assertEqual(set(checked), {("current", p) for p in install.ENTRIES.values()})
                before = snapshot()
                with contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(install.main([str(target)] + flags),
                                     int(flags == ["--check-updates"]))
                self.assertEqual(err.getvalue(), "")
                retry_action = action if flags else "unchanged"
                self.assertEqual(out.getvalue(), "".join(
                    f"{retry_action}: {p}\n" for p in install.ENTRIES.values()))
                self.assertEqual(snapshot(), before)
                if flags:
                    self.assertFalse(target.exists())

    def test_output_failure_after_merge_preserves_local_rules_on_check_and_retry(self):
        for stage, code in (("write", errno.EPIPE), ("flush", errno.ENOSPC)):
            with self.subTest(stage=stage):
                target = self.project()
                entry = target / "AGENTS.md"
                original = b"# Local rules\r\nKeep this instruction.\r\n"
                entry.write_bytes(original)
                inode = entry.stat().st_ino
                relative = install.ENTRIES["ROLE-MAP.md"]
                protected = target / relative
                protected.parent.mkdir()
                protected.write_bytes(b"# Local role assignments\n")
                protected_before = (protected.read_bytes(), protected.stat().st_ino,
                                    protected.stat().st_mtime_ns)

                class FailingOutput(io.StringIO):
                    def write(self, text):
                        if stage == "write" and "CLAUDE.md" in text:
                            raise OSError(code, "simulated output failure after merge")
                        return super().write(text)

                    def flush(self):
                        if stage == "flush":
                            raise OSError(code, "simulated output failure after merge")
                        return super().flush()

                def snapshot():
                    return {str(p.relative_to(target)): (
                        p.read_bytes() if p.is_file() else None,
                        p.stat().st_ino, p.stat().st_mtime_ns) for p in target.rglob("*")}

                with contextlib.redirect_stdout(FailingOutput()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as exited:
                        install.main([str(target)])
                self.assertEqual(exited.exception.code, 1)
                self.assertTrue(out.getvalue().startswith("merge: AGENTS.md\n"))
                self.assertIn("安装结果输出失败", err.getvalue())
                self.assertIn("入口可能已写入", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertTrue(entry.read_bytes().startswith(original))
                self.assertEqual(entry.read_bytes().count(install.REFERENCE), 1)
                self.assertEqual(entry.stat().st_ino, inode)
                self.assertEqual((protected.read_bytes(), protected.stat().st_ino,
                                  protected.stat().st_mtime_ns), protected_before)
                completed = snapshot()
                for flags in (["--dry-run"], ["--check-updates"], []):
                    checking = flags == ["--check-updates"]
                    expected = {p: ("different" if p == relative or
                                    (checking and p == "AGENTS.md") else
                                    "current" if checking else "unchanged")
                                for p in install.ENTRIES.values()}
                    if flags:
                        with self.subTest(readonly_failure=flags), \
                                contextlib.redirect_stdout(FailingOutput()) as out, \
                                contextlib.redirect_stderr(io.StringIO()) as err:
                            with self.assertRaises(SystemExit) as exited:
                                install.main([str(target)] + flags)
                        self.assertEqual(exited.exception.code, 1)
                        accepted = ["AGENTS.md"] if stage == "write" else expected
                        self.assertEqual(out.getvalue(), "".join(
                            f"{expected[p]}: {p}\n" for p in accepted))
                        self.assertIn("安装结果输出失败", err.getvalue())
                        self.assertIn("请检查输出设置后重试", err.getvalue())
                        self.assertNotIn("入口可能已写入", err.getvalue())
                        self.assertNotIn("Traceback", err.getvalue())
                        self.assertEqual(snapshot(), completed)
                    with contextlib.redirect_stdout(io.StringIO()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(install.main([str(target)] + flags), int(checking))
                    self.assertEqual(out.getvalue(), "".join(
                        f"{action}: {p}\n" for p, action in expected.items()))
                    self.assertEqual(err.getvalue(), "")
                    self.assertEqual(snapshot(), completed)

    def test_install_persistent_buffered_output_failure_keeps_exit_code_one(self):
        runner = """import io, runpy, sys
from pathlib import Path
script, target, code = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
flags = sys.argv[4:]
class FailingSink(io.RawIOBase):
    def writable(self):
        return True
    def write(self, data):
        raise OSError(code, "persistent install output failure")
sys.stdout = io.TextIOWrapper(io.BufferedWriter(FailingSink()), encoding="utf-8")
sys.path.insert(0, str(script.parent))
sys.argv = [str(script), target, *flags]
runpy.run_path(str(script), run_name="__main__")
"""
        for flags in ([], ["--dry-run"], ["--check-updates"]):
            for code in (errno.EPIPE, errno.ENOSPC):
                with self.subTest(flags=flags, errno=code):
                    root = self.project()
                    target = root / "target"
                    script = RUNS.parent / "install.py"
                    result = subprocess.run(
                        [sys.executable, "-B", "-c", runner, str(script), str(target),
                         str(code), *flags], cwd=root, capture_output=True, text=True,
                        encoding="utf-8", timeout=10)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("安装结果输出失败", result.stderr)
                    self.assertIn("persistent install output failure", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertNotIn("Exception ignored", result.stderr)
                    if flags:
                        self.assertFalse(target.exists())
                        continue
                    self.assertIn("入口可能已写入", result.stderr)
                    before = {p: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                              for p in target.rglob("*") if p.is_file()}
                    checked = subprocess.run(
                        [sys.executable, "-B", str(script), str(target), "--check-updates"],
                        cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10)
                    self.assertEqual((checked.returncode, checked.stderr), (0, ""))
                    self.assertEqual(checked.stdout, "".join(
                        f"current: {p}\n" for p in install.ENTRIES.values()))
                    self.assertEqual({p: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                                      for p in target.rglob("*") if p.is_file()}, before)

    def test_source_cli_output_io_failure_reports_written_state_and_can_retry(self):
        canonical = {n: (template_sync.TEMPLATES / n).read_bytes() for n in install.ENTRIES}
        for stage in ("write", "flush"):
            for write, code in ((write, code) for write in (False, True)
                                for code in (errno.EPIPE, errno.ENOSPC)):
                with self.subTest(stage=stage, write=write, errno=code):
                    source = self.project() / "templates"
                    mode = "--write" if write else "--check"
                    error = OSError(code, "simulated output failure")

                    class FailingOutput(io.StringIO):
                        def write(self, text):
                            if stage == "write" and "CLAUDE.md" in text:
                                raise error
                            return super().write(text)

                        def flush(self):
                            if stage == "flush":
                                raise error
                            return super().flush()

                    def snapshot():
                        return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                                for p in source.glob("*")}

                    with patch.object(template_sync, "TEMPLATES", source), \
                            contextlib.redirect_stdout(FailingOutput()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        with self.assertRaises(SystemExit) as raised:
                            template_sync.main([mode])
                    self.assertEqual(raised.exception.code, 1)
                    action = "updated" if write else "drift"
                    accepted = ["AGENTS.md"] if stage == "write" else canonical
                    self.assertEqual(out.getvalue(), "".join(f"{action}: {n}\n" for n in accepted))
                    self.assertIn("模板同步结果输出失败", err.getvalue())
                    self.assertIn("simulated output failure", err.getvalue())
                    self.assertNotIn("Traceback", err.getvalue())
                    if write:
                        self.assertIn("模板可能已写入", err.getvalue())
                        self.assertEqual({n: state[0] for n, state in snapshot().items()}, canonical)
                    else:
                        self.assertIn("请检查输出", err.getvalue())
                        self.assertFalse(source.exists())
                    before = snapshot()
                    class RecordedOutput(io.StringIO):
                        flushes = 0

                        def flush(self):
                            self.flushes += 1
                            return super().flush()

                    with patch.object(template_sync, "TEMPLATES", source), \
                            contextlib.redirect_stdout(RecordedOutput()) as out, \
                            contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(template_sync.main([mode]), 0 if write else 1)
                    self.assertEqual(err.getvalue(), "")
                    expected = "" if write else "".join(f"drift: {n}\n" for n in canonical)
                    self.assertEqual(out.getvalue(), expected)
                    self.assertEqual(out.flushes, int(not write))
                    self.assertEqual(snapshot(), before)

    def test_persistent_buffered_output_failure_keeps_cli_exit_code_and_retry_state(self):
        runner = """import io, runpy, sys
from pathlib import Path
code, script, mode = int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
class FailingSink(io.RawIOBase):
    def writable(self):
        return True
    def write(self, data):
        raise OSError(code, "persistent buffered output failure")
sys.stdout = io.TextIOWrapper(io.BufferedWriter(FailingSink()), encoding="utf-8")
sys.path.insert(0, str(script.parent))
sys.argv = [str(script), mode]
runpy.run_path(str(script), run_name="__main__")
"""
        for code in (errno.EPIPE, errno.ENOSPC):
            with self.subTest(errno=code):
                root = self.project()
                bundle = root / "bundle"
                bundle.mkdir()
                for name in ("template_sync.py", "automation_guidance.py",
                             "verification_template.py", "role_mapping_template.py"):
                    (bundle / name).write_bytes((RUNS.parent / name).read_bytes())
                source = bundle / "templates"

                def invoke(mode):
                    return subprocess.run(
                        [sys.executable, "-B", "-c", runner, str(code),
                         str(bundle / "template_sync.py"), mode], cwd=root,
                        capture_output=True, text=True, encoding="utf-8", timeout=10)

                for mode in ("--check", "--write"):
                    with self.subTest(mode=mode):
                        result = invoke(mode)
                        self.assertEqual(result.returncode, 1, result.stderr)
                        self.assertEqual(result.stdout, "")
                        self.assertIn("模板同步结果输出失败", result.stderr)
                        self.assertIn("persistent buffered output failure", result.stderr)
                        self.assertNotIn("Traceback", result.stderr)
                        self.assertNotIn("Exception ignored", result.stderr)
                        if mode == "--check":
                            self.assertFalse(source.exists())
                        else:
                            self.assertIn("模板可能已写入", result.stderr)
                before = {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                          for p in source.iterdir()}
                self.assertEqual({n: value[0] for n, value in before.items()},
                                 {n: (template_sync.TEMPLATES / n).read_bytes()
                                  for n in install.ENTRIES})
                for mode in ("--check", "--write"):
                    result = invoke(mode)
                    self.assertEqual((result.returncode, result.stdout, result.stderr),
                                     (0, "", ""))
                    self.assertEqual({p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                                      for p in source.iterdir()}, before)

    def test_source_cli_output_encoding_failure_is_reported_and_retry_preserves_templates(self):
        root = self.project()
        bundle = root / "bundle"
        bundle.mkdir()
        for name in ("template_sync.py", "automation_guidance.py",
                     "verification_template.py", "role_mapping_template.py"):
            (bundle / name).write_bytes((RUNS.parent / name).read_bytes())
        source = bundle / "templates"

        def invoke(mode, output_encoding="ascii"):
            return subprocess.run(
                [sys.executable, "-B", str(bundle / "template_sync.py"), mode],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10,
                env={"PYTHONIOENCODING": output_encoding})

        diagnostic = "模板同步结果输出失败".encode("ascii", "backslashreplace").decode("ascii")
        for mode in ("--check", "--write"):
            with self.subTest(mode=mode):
                result = invoke(mode)
                self.assertEqual(result.returncode, 1)
                self.assertIn(diagnostic, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertTrue(result.stdout)
                if mode == "--check":
                    self.assertFalse(source.exists())
                    recovered = invoke(mode, "utf-8")
                    self.assertEqual(recovered.returncode, 1)
                    self.assertEqual(recovered.stderr, "")
                    self.assertEqual(recovered.stdout,
                                     "".join(f"drift: {name}\n" for name in install.ENTRIES))
                    self.assertFalse(source.exists())
                else:
                    warning = "模板可能已写入".encode("ascii", "backslashreplace").decode("ascii")
                    self.assertIn(warning, result.stderr)
                    self.assertEqual({p.name: p.read_bytes() for p in source.iterdir()},
                                     {n: (template_sync.TEMPLATES / n).read_bytes()
                                      for n in install.ENTRIES})
        before = {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                  for p in source.iterdir()}
        for mode in ("--check", "--write"):
            with self.subTest(retry=mode):
                result = invoke(mode)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
                self.assertEqual({p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                                  for p in source.iterdir()}, before)

        changed = "README-片段.md"
        (source / changed).write_bytes(b"local template drift\n")
        for mode, code, output in (("--check", 1, f"drift: {changed}\n"),
                                   ("--write", 0, f"updated: {changed}\n"),
                                   ("--check", 0, ""), ("--write", 0, "")):
            with self.subTest(utf8_recovery=mode):
                previous = {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                            for p in source.iterdir()}
                result = invoke(mode, "utf-8")
                self.assertEqual((result.returncode, result.stdout, result.stderr),
                                 (code, output, ""))
                after = {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                         for p in source.iterdir()}
                if mode == "--write" and output:
                    self.assertEqual(after[changed][0], before[changed][0])
                    self.assertEqual(after[changed][1], before[changed][1])
                    self.assertEqual({n: v for n, v in after.items() if n != changed},
                                     {n: v for n, v in previous.items() if n != changed})
                else:
                    self.assertEqual(after, previous)

    def test_real_source_repair_unblocks_installation(self):
        for partial in (False, True):
            with self.subTest(partial=partial):
                root = self.project()
                scripts = Path(__file__).resolve().parents[1]
                bundle = root / "bundle"
                source = bundle / "templates"
                source.mkdir(parents=True)
                for name in ("install.py", "template_sync.py", "automation_guidance.py",
                             "verification_template.py", "role_mapping_template.py"):
                    (bundle / name).write_bytes((scripts / name).read_bytes())
                canonical = {name: (template_sync.TEMPLATES / name).read_bytes()
                             for name in install.ENTRIES}
                for name, content in canonical.items():
                    if not partial or name in ("AGENTS.md", "CLAUDE.md"):
                        (source / name).write_bytes(content)
                damaged = {} if partial else {
                    "AGENTS.md": b"\xff", "GEMINI.md": b"drift\n", "ROLE-MAP.md": b"drift\n"}
                for name, content in damaged.items():
                    (source / name).write_bytes(content)
                changed = set(canonical) - {"AGENTS.md", "CLAUDE.md"} if partial else set(damaged)

                def snapshot():
                    return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                            for p in source.iterdir()}

                def invoke(script, *arguments, expected=0):
                    result = subprocess.run(
                        [sys.executable, "-B", str(bundle / script), *arguments],
                        cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10)
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    return result

                before = snapshot()
                checked = invoke("template_sync.py", "--check", expected=1)
                self.assertEqual(set(checked.stdout.splitlines()), {f"drift: {n}" for n in changed})
                self.assertEqual(checked.stderr, "")
                self.assertEqual(snapshot(), before)
                for flags in ([], ["--dry-run"], ["--check-updates"]):
                    with self.subTest(flags=flags):
                        rejected = invoke("install.py", "target", *flags, expected=1)
                        self.assertEqual(rejected.stdout, "")
                        self.assertIn("源模板存在漂移", rejected.stderr)
                        self.assertFalse((root / "target").exists())
                        self.assertEqual(snapshot(), before)
                repaired = invoke("template_sync.py", "--write")
                self.assertEqual(set(repaired.stdout.splitlines()), {f"updated: {n}" for n in changed})
                self.assertEqual(repaired.stderr, "")
                after = snapshot()
                self.assertEqual(canonical, {n: state[0] for n, state in after.items()})
                self.assertEqual({n: state for n, state in after.items() if n not in changed},
                                 {n: state for n, state in before.items() if n not in changed})
                checked = invoke("template_sync.py", "--check")
                self.assertEqual((checked.stdout, checked.stderr), ("", ""))
                installed = invoke("install.py", "target")
                self.assertEqual(set(installed.stdout.splitlines()),
                                 {f"create: {path}" for path in install.ENTRIES.values()})
                self.assertEqual(installed.stderr, "")
                current = invoke("install.py", "target", "--check-updates")
                self.assertEqual(set(current.stdout.splitlines()),
                                 {f"current: {path}" for path in install.ENTRIES.values()})
                self.assertEqual(current.stderr, "")
                self.assertEqual(snapshot(), after)

    def test_partial_source_bundle_blocks_install_until_missing_templates_are_repaired(self):
        root = self.project()
        source, target = root / "templates", root / "target"
        source.mkdir()
        target.mkdir()
        names = list(install.ENTRIES)
        entry = target / "AGENTS.md"
        original = b"# Local rules awaiting merge\n"
        entry.write_bytes(original)

        def snapshot(folder):
            return {str(p.relative_to(folder)): (
                p.read_bytes() if p.is_file() else None,
                p.stat().st_ino, p.stat().st_mtime_ns) for p in folder.rglob("*")}

        target_before = snapshot(target)
        original_open = Path.open
        blocked = source / names[2]

        def fail_source_write(path, mode="r", *args, **kwargs):
            if path == blocked and mode == "xb":
                raise OSError(errno.ENOSPC, "simulated source disk full", str(path))
            return original_open(path, mode, *args, **kwargs)

        with patch.object(template_sync, "TEMPLATES", source), \
                patch.object(Path, "open", fail_source_write):
            error = self.assert_failure(template_sync.main, ["--write"], 1)
        self.assertIn(f"写入模板 {names[2]} 失败", error)
        self.assertIn("simulated source disk full", error)
        self.assertEqual({p.name for p in source.iterdir()}, set(names[:2]))
        self.assertEqual(snapshot(target), target_before)
        source_before = snapshot(source)
        original_read = Path.read_bytes

        def guarded_read(path):
            self.assertNotEqual(path, entry, "source preflight must finish before target reads")
            return original_read(path)

        with patch.object(install, "TEMPLATES", source):
            for flags in ([], ["--dry-run"], ["--check-updates"]):
                with self.subTest(flags=flags), patch.object(Path, "read_bytes", guarded_read):
                    error = self.assert_failure(install.main, [str(target)] + flags, 1)
                self.assertIn("源模板存在漂移", error)
                self.assertEqual(snapshot(source), source_before)
                self.assertEqual(snapshot(target), target_before)
            self.assertEqual(template_sync.synchronize(source, write=True), names[2:])
            repaired = snapshot(source)
            self.assertEqual({name: repaired[name] for name in source_before}, source_before)
            with contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(install.main([str(target)]), 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(set(out.getvalue().splitlines()), {"merge: AGENTS.md"} |
                             {f"create: {p}" for p in install.ENTRIES.values()
                              if p != "AGENTS.md"})
            self.assertEqual(snapshot(source), repaired)
        self.assertTrue(entry.read_bytes().startswith(original))
        self.assertEqual(entry.read_bytes().count(install.REFERENCE), 1)

    def test_source_stat_failure_blocks_target_reads_and_recovers_when_fault_clears(self):
        root = self.project()
        source, target = root / "templates", root / "target"
        template_sync.synchronize(source, write=True)
        target.mkdir()
        entry = target / "AGENTS.md"
        original = b"# Local rules awaiting merge\n"
        entry.write_bytes(original)

        def snapshot(folder):
            return {str(p.relative_to(folder)): (
                p.read_bytes() if p.is_file() else None,
                p.stat().st_ino, p.stat().st_mtime_ns) for p in folder.rglob("*")}

        source_before, target_before = snapshot(source), snapshot(target)
        original_exists, original_stat, original_read = Path.exists, Path.stat, Path.read_bytes

        def guarded_read(path):
            self.assertNotEqual(path, entry, "source metadata must pass before target reads")
            return original_read(path)

        with patch.object(install, "TEMPLATES", source):
            for name, code in (("CLAUDE.md", errno.EACCES), ("ROLE-MAP.md", errno.EIO)):
                blocked = source / name

                def exists(path):
                    return False if path == blocked else original_exists(path)

                def stat(path, *args, **kwargs):
                    if path == blocked and kwargs.get("follow_symlinks", True):
                        raise OSError(code, "simulated source stat failure", str(path))
                    return original_stat(path, *args, **kwargs)

                for flags in ([], ["--dry-run"], ["--check-updates"]):
                    with self.subTest(name=name, flags=flags):
                        with patch.object(Path, "exists", exists), \
                                patch.object(Path, "stat", stat), \
                                patch.object(Path, "read_bytes", guarded_read):
                            error = self.assert_failure(install.main, [str(target)] + flags, 1)
                        self.assertIn(f"读取模板元数据 {name} 失败", error)
                        self.assertIn("simulated source stat failure", error)
                        self.assertEqual(snapshot(source), source_before)
                        self.assertEqual(snapshot(target), target_before)
            with contextlib.redirect_stdout(io.StringIO()) as out, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(install.main([str(target)]), 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(set(out.getvalue().splitlines()), {"merge: AGENTS.md"} |
                             {f"create: {p}" for p in install.ENTRIES.values()
                              if p != "AGENTS.md"})
        self.assertEqual(snapshot(source), source_before)
        self.assertTrue(entry.read_bytes().startswith(original))
        self.assertEqual(entry.read_bytes().count(install.REFERENCE), 1)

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
                for name in ("VERIFY.md", "ROLE-MAP.md"):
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

    def test_dangling_source_link_is_not_treated_as_missing_template(self):
        for name in ("README-片段.md", "ROLE-MAP.md"):
            with self.subTest(source=name):
                root = self.project()
                source, target = root / "templates", root / "target"
                source.mkdir()
                for other in install.ENTRIES:
                    if other != name:
                        (source / other).write_bytes((template_sync.TEMPLATES / other).read_bytes())
                missing = root / "missing-destination"
                conflict = source / name
                conflict.symlink_to(missing)
                link_before = (conflict.readlink(), conflict.lstat().st_mtime_ns)
                before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                          for p in source.iterdir() if not p.is_symlink()}
                calls = [(install.main, [str(target)] + mode)
                         for mode in ([], ["--dry-run"], ["--check-updates"])]
                calls += [(template_sync.main, [mode]) for mode in ("--check", "--write")]
                with patch.object(install, "TEMPLATES", source), \
                        patch.object(template_sync, "TEMPLATES", source):
                    for main, args in calls:
                        with self.subTest(tool=main.__module__, args=args):
                            self.assert_failure(main, args, 1)
                            self.assertFalse(target.exists())
                            self.assertFalse(missing.exists())
                            self.assertTrue(conflict.is_symlink())
                            self.assertEqual((conflict.readlink(), conflict.lstat().st_mtime_ns),
                                             link_before)
                            self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                                      for p in source.iterdir() if not p.is_symlink()})

    def test_managed_source_hardlink_conflict_blocks_all_install_modes(self):
        root = self.project()
        source, target = root / "templates", root / "target"
        source.mkdir()
        for name in install.ENTRIES:
            if name != "ROLE-MAP.md":
                (source / name).write_bytes((install.TEMPLATES / name).read_bytes())
        os.link(source / "AGENTS.md", source / "ROLE-MAP.md")
        entry = target / "AGENTS.md"
        target.mkdir()
        entry.write_bytes(b"# Local rules\n")
        source_before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
                         for p in source.iterdir()}
        target_before = (entry.read_bytes(), entry.stat().st_mtime_ns,
                         entry.stat().st_ino, {p.name for p in target.iterdir()})

        with patch.object(install, "TEMPLATES", source):
            for mode in ([], ["--dry-run"], ["--check-updates"]):
                with self.subTest(mode=mode):
                    error = self.assert_failure(install.main, [str(target)] + mode, 1)
                    self.assertIn("受管模板硬链接冲突", error)
                    self.assertIn("AGENTS.md", error)
                    self.assertIn("ROLE-MAP.md", error)
                    self.assertEqual(source_before, {
                        p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
                        for p in source.iterdir()})
                    self.assertEqual(target_before, (
                        entry.read_bytes(), entry.stat().st_mtime_ns,
                        entry.stat().st_ino, {p.name for p in target.iterdir()}))

    def test_normalized_source_path_supports_all_install_modes_without_extra_directory(self):
        root = self.project()
        source = root / "bundle/templates"
        template_sync.synchronize(source, write=True)
        missing = source.parent / "unused"
        target = root / "target"
        target.mkdir()
        entry = target / "AGENTS.md"
        entry.write_bytes(b"# Local rules\n")
        before = (entry.read_bytes(), entry.stat().st_ino, entry.stat().st_mtime_ns)

        def source_snapshot():
            return {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
                    for p in source.iterdir()}

        source_before = source_snapshot()
        with patch.object(install, "TEMPLATES", missing / ".." / "templates"):
            for flags, code, others, local in (
                    (["--dry-run"], 0, "create", "merge"),
                    (["--check-updates"], 1, "missing", "different"),
                    ([], 0, "create", "merge")):
                with self.subTest(flags=flags), \
                        contextlib.redirect_stdout(io.StringIO()) as out, \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(install.main([str(target)] + flags), code)
                    self.assertEqual(err.getvalue(), "")
                    self.assertEqual(set(out.getvalue().splitlines()),
                                     {f"{local}: AGENTS.md"} |
                                     {f"{others}: {p}" for p in install.ENTRIES.values()
                                      if p != "AGENTS.md"})
                    self.assertFalse(missing.exists())
                    self.assertEqual(source_snapshot(), source_before)
                    if flags:
                        self.assertEqual(list(target.iterdir()), [entry])
                        self.assertEqual((entry.read_bytes(), entry.stat().st_ino,
                                          entry.stat().st_mtime_ns), before)
        self.assertTrue(entry.read_bytes().startswith(before[0]))
        self.assertEqual(entry.read_bytes().count(install.REFERENCE), 1)

    def test_normalized_source_file_rejects_all_clis_before_reads_or_writes(self):
        root = self.project()
        source = root / "templates"
        source.write_bytes(b"# Preserve local file\n")
        target = root / "target"
        target.mkdir()
        (target / "AGENTS.md").write_bytes(b"# Local rules awaiting merge\n")
        missing = root / "unused"

        def snapshot():
            return {str(p.relative_to(root)): (
                p.read_bytes() if p.is_file() else None,
                p.stat().st_ino, p.stat().st_mtime_ns, p.stat().st_size)
                for p in root.rglob("*")}

        before = snapshot()
        calls = [(install.main, [str(target)] + mode)
                 for mode in ([], ["--dry-run"], ["--check-updates"])]
        calls += [(template_sync.main, [mode]) for mode in ("--check", "--write")]
        for candidate in (source, missing / ".." / "templates"):
            with patch.object(install, "TEMPLATES", candidate), \
                    patch.object(template_sync, "TEMPLATES", candidate):
                for main, args in calls:
                    with self.subTest(source=candidate, tool=main.__module__, args=args):
                        with patch.object(Path, "read_bytes") as reader:
                            error = self.assert_failure(main, args, 1)
                            reader.assert_not_called()
                        self.assertIn("模板目录必须是普通目录", error)
                        self.assertEqual(snapshot(), before)
                        self.assertFalse(missing.exists())

    def test_source_ancestor_link_blocks_all_install_modes_and_plain_path_recovers(self):
        root = self.project()
        source = root / "bundle/templates"
        template_sync.synchronize(source, write=True)
        alias = root / "alias"
        alias.symlink_to(source.parent, target_is_directory=True)
        target = root / "target"
        target.mkdir()
        entry = target / "AGENTS.md"
        entry.write_bytes(b"# Local rules\n")
        before = (entry.read_bytes(), entry.stat().st_mtime_ns)
        source_before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                         for p in source.iterdir()}
        with patch.object(install, "TEMPLATES", alias / "templates"):
            for mode in ([], ["--dry-run"], ["--check-updates"]):
                with self.subTest(mode=mode):
                    with patch.object(Path, "read_bytes") as reader:
                        self.assert_failure(install.main, [str(target)] + mode, 1)
                        reader.assert_not_called()
                    self.assertEqual(list(target.iterdir()), [entry])
                    self.assertEqual((entry.read_bytes(), entry.stat().st_mtime_ns), before)
                    self.assertEqual(source_before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                                     for p in source.iterdir()})
        with patch.object(template_sync, "TEMPLATES", alias / "templates"):
            for mode in (("--check",), ("--write",)):
                with self.subTest(tool="template_sync", mode=mode):
                    with patch.object(Path, "read_bytes") as reader:
                        self.assert_failure(template_sync.main, list(mode), 1)
                        reader.assert_not_called()
                    self.assertEqual(source_before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                                     for p in source.iterdir()})
        with patch.object(install, "TEMPLATES", source):
            changes = install.install_entries(target)
        self.assertIn(("merge", "AGENTS.md"), changes)
        self.assertEqual(len(changes), 8)
        self.assertTrue(entry.read_bytes().startswith(before[0]))

    def test_source_parent_symlink_loop_blocks_all_five_modes_without_reads(self):
        root = self.project()
        first, second = root / "first", root / "second"
        first.symlink_to(second, target_is_directory=True)
        second.symlink_to(first, target_is_directory=True)
        before = {p.name: (p.readlink(), p.lstat().st_mtime_ns)
                  for p in root.iterdir()}
        source, target = first / "templates", root / "target"
        calls = [(install.main, [str(target)] + mode)
                 for mode in ([], ["--dry-run"], ["--check-updates"])]
        calls += [(template_sync.main, [mode]) for mode in ("--check", "--write")]
        with patch.object(install, "TEMPLATES", source), \
                patch.object(template_sync, "TEMPLATES", source):
            for main, args in calls:
                with self.subTest(tool=main.__module__, args=args):
                    with patch.object(Path, "read_bytes") as reader:
                        self.assert_failure(main, args, 1)
                        reader.assert_not_called()
                    self.assertFalse(target.exists())
                    self.assertEqual(before, {p.name: (p.readlink(), p.lstat().st_mtime_ns)
                                              for p in root.iterdir()})
        ordinary = root / "ordinary"
        self.assertEqual(len(template_sync.synchronize(ordinary, write=True)), 8)
        self.assertEqual(template_sync.synchronize(ordinary), [])

    def test_target_parent_symlink_loop_exits_cleanly_without_writes(self):
        root = self.project()
        first, second = root / "first", root / "second"
        first.symlink_to(second, target_is_directory=True)
        second.symlink_to(first, target_is_directory=True)
        before = {p.name: (p.readlink(), p.lstat().st_mtime_ns)
                  for p in root.iterdir()}
        target = first / "target"
        for mode in ([], ["--dry-run"], ["--check-updates"]):
            with self.subTest(mode=mode):
                self.assert_failure(install.main, [str(target)] + mode, 1)
                self.assertEqual(before, {p.name: (p.readlink(), p.lstat().st_mtime_ns)
                                          for p in root.iterdir()})
        # 同一进程仍可正常预览普通路径，且不创建目标。
        ordinary = root / "ordinary"
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(install.main([str(ordinary), "--dry-run"]), 0)
        self.assertIn("create: AGENTS.md", out.getvalue())
        self.assertFalse(ordinary.exists())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFO")
    def test_fifo_source_rejects_all_modes_before_opening_or_repairing(self):
        root = self.project()
        source, target = root / "templates", root / "target"
        source.mkdir()
        for name in (*template_sync.HEADINGS, "VERIFY.md"):
            (source / name).write_bytes((template_sync.TEMPLATES / name).read_bytes())
        (source / "AGENTS.md").write_bytes(b"drift pending repair\n")
        blocked = source / "ROLE-MAP.md"
        os.mkfifo(blocked)
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in source.iterdir() if p != blocked}
        fifo_before = blocked.lstat()
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            if path == blocked:
                self.fail("source FIFO must be rejected before opening")
            return original_open(path, *args, **kwargs)

        calls = [(install.main, [str(target)] + mode)
                 for mode in ([], ["--dry-run"], ["--check-updates"])]
        calls += [(template_sync.main, [mode]) for mode in ("--check", "--write")]
        with patch.object(install, "TEMPLATES", source), \
                patch.object(template_sync, "TEMPLATES", source), \
                patch.object(Path, "open", guarded_open):
            for main, args in calls:
                with self.subTest(tool=main.__module__, args=args):
                    self.assert_failure(main, args, 1)
                    self.assertFalse(target.exists())
                    self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                              for p in source.iterdir() if p != blocked})
                    self.assertEqual(blocked.lstat(), fifo_before)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFO")
    def test_fifo_entry_is_rejected_without_opening_or_partial_merge(self):
        root = self.project()
        entry = root / "AGENTS.md"
        original = b"# Local rules requiring reference merge\n"
        entry.write_bytes(original)
        blocked = root / ".agent/ROLE-MAP.md"
        blocked.parent.mkdir()
        os.mkfifo(blocked)
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            if path == blocked:
                self.fail("FIFO must be rejected before opening; opening could block")
            return original_open(path, *args, **kwargs)

        def snapshot():
            result = {}
            for path in root.rglob("*"):
                info = path.lstat()
                result[str(path.relative_to(root))] = (
                    info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns)
            return result

        before = snapshot()
        for mode in ([], ["--dry-run"], ["--check-updates"]):
            with self.subTest(mode=mode), patch.object(Path, "open", guarded_open):
                self.assert_failure(install.main, [str(root)] + mode, 1)
                self.assertEqual(entry.read_bytes(), original)
                self.assertEqual(snapshot(), before)

    def test_hardlinked_entry_preview_preserves_bytes_and_merge_is_idempotent(self):
        root = self.project()
        entry, alias = root / 'AGENTS.md', root / 'local-rules.md'
        original = b'# Local rules\r\nKeep this instruction.\r\n'
        entry.write_bytes(original)
        os.link(entry, alias)
        inode = entry.stat().st_ino
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                  for p in root.iterdir()}
        for mode in ('--dry-run', '--check-updates'):
            with self.subTest(mode=mode), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(install.main([str(root), mode]),
                                 int(mode == '--check-updates'))
            self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                                      for p in root.iterdir()})
        self.assertIn(('merge', 'AGENTS.md'), install.install_entries(root))
        merged = entry.read_bytes()
        self.assertTrue(merged.startswith(original))
        self.assertEqual(merged.count(install.REFERENCE), 1)
        self.assertEqual(alias.read_bytes(), merged)
        self.assertEqual(entry.stat().st_ino, inode)
        self.assertEqual(alias.stat().st_ino, inode)
        after_merge = {p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
                       for p in root.iterdir() if p.is_file()}
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(install.main([str(root), '--check-updates']), 1)
        self.assertIn('different: AGENTS.md', output.getvalue())
        self.assertTrue(all(action == 'unchanged'
                            for action, _ in install.install_entries(root)))
        self.assertEqual(after_merge, {
            p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_ino)
            for p in root.iterdir() if p.is_file()})
        self.assertEqual(entry.read_bytes(), merged)
        self.assertEqual(alias.read_bytes(), merged)
