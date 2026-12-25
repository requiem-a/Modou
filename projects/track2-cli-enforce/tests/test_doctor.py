from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from enum import IntEnum
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import agentspec


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class DoctorTests(unittest.TestCase):
    @contextmanager
    def platform(self, name="posix"):
        backend = (SimpleNamespace(locking=Mock(), LK_LOCK=1, LK_UNLCK=0) if name == "nt"
                   else SimpleNamespace(flock=Mock(), LOCK_EX=1, LOCK_UN=2))
        module = "msvcrt" if name == "nt" else "fcntl"
        with patch.object(agentspec.os, "name", name), \
                patch.multiple(agentspec.os, O_NOFOLLOW=1, O_DIRECTORY=2, O_NONBLOCK=4, create=True), \
                patch.object(agentspec.os, "supports_dir_fd", {os.open}), \
                patch.dict(sys.modules, {module: backend}):
            yield backend

    def invoke(self, *, json_output=False):
        stdout, stderr = io.StringIO(), io.StringIO()
        original_open = getattr(os, "open", None)
        capabilities = getattr(os, "supports_dir_fd", None)
        with redirect_stdout(stdout), redirect_stderr(stderr), \
                patch.object(Path, "open") as file_open, patch.object(Path, "cwd") as cwd, \
                patch.object(agentspec, "project_lock") as lock, ExitStack() as changes:
            fd_open = None
            if callable(original_open):
                fd_open = changes.enter_context(patch.object(agentspec.os, "open"))
                if isinstance(capabilities, (set, frozenset)):
                    mapped = type(capabilities)(fd_open if item is original_open else item
                                                for item in capabilities)
                    changes.enter_context(patch.object(agentspec.os, "supports_dir_fd", mapped))
            code = agentspec.main(["doctor", "--json"] if json_output else ["doctor"])
            file_open.assert_not_called()
            if fd_open is not None:
                fd_open.assert_not_called()
            cwd.assert_not_called()
            lock.assert_not_called()
        return code, stdout.getvalue(), stderr.getvalue()

    def assert_missing(self, name):
        for json_output in (False, True):
            with self.subTest(json_output=json_output):
                code, stdout, stderr = self.invoke(json_output=json_output)
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn("unavailable platform prerequisites", stderr)
                self.assertIn(name, stderr)
                self.assertNotIn("Traceback", stderr)

    def test_supported_backends_do_not_access_project_or_acquire_lock(self):
        for name in ("posix", "nt"):
            with self.subTest(platform=name), self.platform(name) as backend:
                self.assertEqual(self.invoke(), (
                    0, "Doctor check passed (platform prerequisites available)\n", ""))
                getattr(backend, "locking" if name == "nt" else "flock").assert_not_called()

    def test_json_success_reports_platform_and_boolean_prerequisites_without_side_effects(self):
        for name in ("posix", "nt"):
            with self.subTest(platform=name), self.platform(name) as backend:
                code, stdout, stderr = self.invoke(json_output=True)
                self.assertEqual((code, stderr), (0, ""))
                data = json.loads(stdout)
                self.assertEqual(data, {"platform": name, "prerequisites_available": True})
                self.assertIsInstance(data["platform"], str)
                self.assertIs(data["prerequisites_available"], True)
                getattr(backend, "locking" if name == "nt" else "flock").assert_not_called()

    def test_noninteger_open_flags_and_lock_constants_fail_without_side_effects(self):
        for name, module, constants in (("posix", "fcntl", ("LOCK_EX", "LOCK_UN")),
                                        ("nt", "msvcrt", ("LK_LOCK", "LK_UNLCK"))):
            with self.platform(name) as backend:
                attributes = [(os, flag, "os." + flag)
                              for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")]
                attributes += [(backend, constant, module + "." + constant) for constant in constants]
                for owner, attribute, label in attributes:
                    for value in (None, "1", 1.0, True, False, []):
                        with self.subTest(platform=name, attribute=label, value=value):
                            with patch.object(owner, attribute, value):
                                self.assert_missing(label)
                self.assertEqual(self.invoke(), (
                    0, "Doctor check passed (platform prerequisites available)\n", ""))
                getattr(backend, "locking" if name == "nt" else "flock").assert_not_called()

    def test_integer_enum_constants_and_zero_windows_unlock_are_supported(self):
        class Constant(IntEnum):
            ZERO = 0
            ONE = 1
            TWO = 2
            FOUR = 4

        for name, constants in (("posix", ("LOCK_EX", "LOCK_UN")),
                                 ("nt", ("LK_LOCK", "LK_UNLCK"))):
            with self.subTest(platform=name), self.platform(name) as backend, ExitStack() as changes:
                for owner, attributes in ((os, ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")),
                                           (backend, constants)):
                    for attribute in attributes:
                        value = Constant(getattr(owner, attribute))
                        changes.enter_context(patch.object(owner, attribute, value))
                for json_output in (False, True):
                    code, stdout, stderr = self.invoke(json_output=json_output)
                    self.assertEqual((code, stderr), (0, ""))
                    if json_output:
                        self.assertEqual(json.loads(stdout), {
                            "platform": name, "prerequisites_available": True})
                    else:
                        self.assertEqual(stdout, "Doctor check passed (platform prerequisites available)\n")
                getattr(backend, "locking" if name == "nt" else "flock").assert_not_called()

    def test_missing_safe_open_flags_fail_without_success_output(self):
        for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK"):
            with self.subTest(flag=flag), self.platform(), patch.object(agentspec.os, flag):
                delattr(agentspec.os, flag)
                self.assert_missing("os." + flag)

    def test_missing_dir_fd_fails_without_success_output(self):
        with self.platform(), patch.object(agentspec.os, "supports_dir_fd", set()):
            self.assert_missing("os.open(dir_fd)")

    def test_missing_invalid_or_empty_dir_fd_table_has_clear_diagnostic(self):
        for name in ("posix", "nt"):
            with self.platform(name) as backend:
                for value in (None, False, 0, 1.0, "invalid", [], (), {}, set(), frozenset(), object()):
                    with self.subTest(platform=name, capabilities=value):
                        with patch.object(agentspec.os, "supports_dir_fd", value):
                            self.assert_missing("os.open(dir_fd)")
                with patch.object(agentspec.os, "supports_dir_fd"):
                    delattr(agentspec.os, "supports_dir_fd")
                    self.assert_missing("os.open(dir_fd)")
                self.assertEqual(self.invoke(), (
                    0, "Doctor check passed (platform prerequisites available)\n", ""))
                getattr(backend, "locking" if name == "nt" else "flock").assert_not_called()

    def test_missing_or_noncallable_open_is_rejected_even_when_table_claims_support(self):
        class UnqueriedTable:
            def __contains__(self, item):
                raise AssertionError("capability table queried for a noncallable opener")

        for name in ("posix", "nt"):
            with self.platform(name) as backend:
                for value in (None, False, 0, 1.0, "open", [], {}, object()):
                    for capabilities in ((value,), UnqueriedTable()):
                        with self.subTest(platform=name, opener=value, table=type(capabilities).__name__):
                            with patch.object(agentspec.os, "open", value), \
                                    patch.object(agentspec.os, "supports_dir_fd", capabilities):
                                self.assert_missing("os.open(dir_fd)")
                with patch.object(agentspec.os, "open"):
                    delattr(agentspec.os, "open")
                    self.assert_missing("os.open(dir_fd)")
                self.assertEqual(self.invoke(), (
                    0, "Doctor check passed (platform prerequisites available)\n", ""))
                getattr(backend, "locking" if name == "nt" else "flock").assert_not_called()

    def test_set_and_frozenset_dir_fd_tables_preserve_supported_members(self):
        for name in ("posix", "nt"):
            for container in (set, frozenset):
                with self.subTest(platform=name, container=container.__name__), self.platform(name) as backend:
                    with patch.object(agentspec.os, "supports_dir_fd", container((os.open, os.stat))):
                        for json_output in (False, True):
                            code, stdout, stderr = self.invoke(json_output=json_output)
                            self.assertEqual((code, stderr), (0, ""))
                            if json_output:
                                self.assertEqual(json.loads(stdout), {
                                    "platform": name, "prerequisites_available": True})
                            else:
                                self.assertEqual(stdout, "Doctor check passed (platform prerequisites available)\n")
                    getattr(backend, "locking" if name == "nt" else "flock").assert_not_called()

    def test_unavailable_lock_backend_module_is_reported(self):
        for name, module in (("posix", "fcntl"), ("nt", "msvcrt")):
            with self.subTest(platform=name), self.platform(name), patch.dict(sys.modules, {module: None}):
                self.assert_missing(module)

    def test_missing_lock_function_or_windows_constants_are_reported(self):
        for name, module, member in (("posix", "fcntl", "flock"), ("nt", "msvcrt", "locking"),
                                     ("posix", "fcntl", "LOCK_EX"), ("posix", "fcntl", "LOCK_UN"),
                                     ("nt", "msvcrt", "LK_LOCK"), ("nt", "msvcrt", "LK_UNLCK")):
            with self.subTest(member=member), self.platform(name) as backend:
                if member in ("flock", "locking"):
                    setattr(backend, member, None)
                else:
                    delattr(backend, member)
                self.assert_missing(module + "." + member)

    def test_multiple_missing_prerequisites_are_reported_together_and_restore_cleanly(self):
        flags = ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")
        for name, module, function in (("posix", "fcntl", "flock"), ("nt", "msvcrt", "locking")):
            for missing_module in (False, True):
                with self.subTest(platform=name, missing_module=missing_module), self.platform(name) as backend:
                    missing = ["os." + flag for flag in flags] + ["os.open(dir_fd)"]
                    with ExitStack() as changes:
                        for flag in flags:
                            changes.enter_context(patch.object(agentspec.os, flag))
                            delattr(agentspec.os, flag)
                        changes.enter_context(patch.object(agentspec.os, "supports_dir_fd", set()))
                        if missing_module:
                            changes.enter_context(patch.dict(sys.modules, {module: None}))
                            missing.append(module)
                        else:
                            changes.enter_context(patch.object(backend, function, None))
                            missing.append(module + "." + function)
                            if name == "nt":
                                for constant in ("LK_LOCK", "LK_UNLCK"):
                                    changes.enter_context(patch.object(backend, constant))
                                    delattr(backend, constant)
                                    missing.append(module + "." + constant)
                        for json_output in (False, True):
                            with self.subTest(json_output=json_output):
                                self.assertEqual(self.invoke(json_output=json_output), (
                                    1, "", "error: unavailable platform prerequisites: "
                                    + ", ".join(missing) + "\n"))
                    self.assertEqual(self.invoke(), (
                        0, "Doctor check passed (platform prerequisites available)\n", ""))
                    getattr(backend, function).assert_not_called()

    @unittest.skipUnless(os.name == "posix" and os.open in os.supports_dir_fd
                         and all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")),
                         "requires native POSIX prerequisites")
    def test_cli_doctor_leaves_uninitialized_project_empty(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)
            for json_output in (False, True):
                with self.subTest(json_output=json_output):
                    command = [sys.executable, "-B", str(CLI), "doctor"]
                    if json_output:
                        command.append("--json")
                    result = subprocess.run(command, cwd=root, text=True, capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    if json_output:
                        self.assertEqual(json.loads(result.stdout), {
                            "platform": os.name, "prerequisites_available": True})
                    else:
                        self.assertEqual(result.stdout, "Doctor check passed (platform prerequisites available)\n")
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(list(root.iterdir()), [])

    @unittest.skipUnless(os.name == "posix" and os.open in os.supports_dir_fd
                         and all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK")),
                         "requires native POSIX prerequisites")
    def test_doctor_then_check_rejects_uninitialized_or_corrupt_project_until_explicit_repair(self):
        with tempfile.TemporaryDirectory(dir=CLI.parent) as directory:
            root = Path(directory)

            def snapshot():
                return {p.relative_to(root): None if p.is_dir() else p.read_bytes()
                        for p in root.rglob("*")}

            def read_only(*args, code=0, message=""):
                before = snapshot()
                result = subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=root,
                                        text=True, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(snapshot(), before)
                if code:
                    self.assertEqual(result.stdout, "")
                    self.assertIn(message, result.stderr)
                else:
                    self.assertEqual(result.stderr, "")
                    return json.loads(result.stdout)

            capabilities = {"platform": os.name, "prerequisites_available": True}
            self.assertEqual(read_only("doctor", "--json"), capabilities)
            read_only("check", "--json", code=1, message="cannot open project lock directory")
            self.assertEqual(list(root.iterdir()), [])

            initialized = subprocess.run([sys.executable, "-B", str(CLI), "init"], cwd=root,
                                         text=True, capture_output=True, timeout=10)
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            counts = {"session_count": 0, "task_count": 0, "blackboard_event_count": 0}
            self.assertEqual(read_only("doctor", "--json"), capabilities)
            self.assertEqual(read_only("check", "--json"), counts)

            cases = ((".agent/sessions.json", "{", "invalid session store"),
                     (".agent/blackboard.head", "f" * 64 + "\n", "blackboard head does not match chain"),
                     ("AGENTS.md", "project notes only\n", "AGENTS.md must reference .agent/spec.md"))
            for filename, content, message in cases:
                with self.subTest(filename=filename):
                    path = root / filename
                    original = path.read_text(encoding="utf-8")
                    agentspec.atomic_write(path, content)
                    self.assertEqual(read_only("doctor", "--json"), capabilities)
                    read_only("check", "--json", code=1, message=message)
                    self.assertEqual(path.read_text(encoding="utf-8"), content)
                    agentspec.atomic_write(path, original)
                    self.assertEqual(read_only("check", "--json"), counts)


if __name__ == "__main__":
    unittest.main()
