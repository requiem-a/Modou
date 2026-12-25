import builtins
from contextlib import redirect_stderr, redirect_stdout
import io
import errno
import io
import os
import sys
from types import SimpleNamespace
from pathlib import Path
import tempfile
import sys
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import agentspec
import agentspec
from agentspec import check_task_hierarchy, init_project, read_authorization_file, register_session


class SafeReaderPlatformTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)
        self.agent = self.root / ".agent"

    def test_missing_dir_fd_capability_fails_closed_for_all_shared_metadata_files(self):
        for filename in ("authorization.json", "control.json", "domains.json", "sessions.json",
                         "blackboard.jsonl", "blackboard.head", "spec.md"):
            with self.subTest(filename=filename):
                path = self.agent / filename
                before = path.read_bytes()
                agent_info, file_info = self.agent.lstat(), path.lstat()
                with patch("agentspec.os.supports_dir_fd", set()), \
                        patch("agentspec.os.open") as opener:
                    with self.assertRaisesRegex(ValueError, "safe authorization reads are unsupported"):
                        read_authorization_file(self.agent, agent_info, file_info,
                                                filename=filename, label=filename)
                    opener.assert_not_called()
                self.assertEqual(path.read_bytes(), before)

    def test_missing_nofollow_directory_or_nonblocking_flag_fails_closed(self):
        original_hasattr = builtins.hasattr
        for missing in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK"):
            with self.subTest(missing=missing):
                path = self.agent / "authorization.json"
                before = path.read_bytes()
                agent_info, file_info = self.agent.lstat(), path.lstat()

                def capability(obj, name):
                    if obj is os and name == missing:
                        return False
                    return original_hasattr(obj, name)

                with patch("builtins.hasattr", side_effect=capability), \
                        patch("agentspec.os.open") as opener:
                    with self.assertRaisesRegex(ValueError, "safe authorization reads are unsupported"):
                        read_authorization_file(self.agent, agent_info, file_info)
                    opener.assert_not_called()
                self.assertEqual(path.read_bytes(), before)

    @unittest.skipIf(os.name == "nt", "tests POSIX project-lock capability gate")
    def test_task_check_and_session_register_fail_without_lock_capability(self):
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        with patch("agentspec.os.supports_dir_fd", set()):
            for operation in (lambda: check_task_hierarchy(self.root),
                              lambda: register_session(self.root, "主会话", None, "目标", ".")):
                with self.subTest(operation=operation):
                    with self.assertRaisesRegex(ValueError,
                            "safe project lock directory opens are unsupported"):
                        operation()
                    self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                      for p in self.root.rglob("*") if p.is_file()}, before)

    @unittest.skipIf(os.name == "nt", "tests POSIX project-lock flag gate")
    def test_missing_lock_nofollow_or_directory_flag_fails_without_writes(self):
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        original_hasattr = builtins.hasattr
        for missing in ("O_NOFOLLOW", "O_DIRECTORY"):
            with self.subTest(missing=missing):
                def capability(obj, name):
                    if obj is os and name == missing:
                        return False
                    return original_hasattr(obj, name)

                with patch("builtins.hasattr", side_effect=capability):
                    for operation in (lambda: check_task_hierarchy(self.root),
                                      lambda: register_session(self.root, "主会话", None, "目标", ".")):
                        with self.assertRaisesRegex(ValueError,
                                "safe project lock.*opens are unsupported"):
                            operation()
                        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                          for p in self.root.rglob("*") if p.is_file()}, before)

    @unittest.skipIf(os.name == "nt", "tests POSIX project-lock file handling")
    def test_lock_symlink_and_fifo_reject_check_and_register_without_writes(self):
        lock = self.agent / ".agentspec.lock"
        for kind in ("symlink", "fifo"):
            with self.subTest(kind=kind):
                backup = self.agent / ".agentspec.lock.saved"
                if lock.exists() or lock.is_symlink():
                    lock.rename(backup)
                if kind == "symlink":
                    lock.symlink_to("control.json")
                else:
                    os.mkfifo(lock)
                before = {p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}
                for operation in (lambda: check_task_hierarchy(self.root),
                                  lambda: register_session(self.root, "主会话", None, "目标", ".")):
                    with self.assertRaisesRegex(ValueError, "project lock"):
                        operation()
                    self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                      for p in self.root.rglob("*") if p.is_file()}, before)
                    self.assertTrue(lock.is_symlink() if kind == "symlink" else lock.is_fifo())
                lock.unlink()
                if backup.exists():
                    backup.rename(lock)

    @unittest.skipIf(os.name == "nt", "tests POSIX project-lock descriptor cleanup")
    def test_lock_open_failure_closes_directory_handle_for_check_and_register(self):
        real_open = os.open
        for operation in (lambda: check_task_hierarchy(self.root),
                          lambda: register_session(self.root, "主会话", None, "目标", ".")):
            descriptors = []

            def intercepted(path, flags, *args, **kwargs):
                if path == ".agentspec.lock":
                    raise PermissionError("injected lock failure")
                descriptor = real_open(path, flags, *args, **kwargs)
                descriptors.append(descriptor)
                return descriptor

            with patch("agentspec.os.open", side_effect=intercepted) as mocked:
                with patch("agentspec.os.supports_dir_fd", {mocked}):
                    with self.assertRaisesRegex(ValueError, "cannot open project lock"):
                        operation()
            self.assertEqual(len(descriptors), 1)
            with self.assertRaises(OSError) as error:
                os.fstat(descriptors[0])
            self.assertEqual(error.exception.errno, errno.EBADF)

    @unittest.skipIf(os.name == "nt", "simulates Windows lock API on POSIX")
    def test_windows_lock_api_failure_is_reported_by_cli_without_writes(self):
        lock = self.agent / ".agentspec.lock"
        lock.write_bytes(b"\0")
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        windows_lock = SimpleNamespace(LK_LOCK=1, LK_UNLCK=2,
                                       locking=lambda *args: (_ for _ in ()).throw(
                                           OSError("injected Windows lock failure")))
        for command in (("task", "check"),
                        ("session", "register", "主会话", "--goal", "目标", "--dir", ".")):
            with self.subTest(command=command):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch("agentspec.os.name", "nt"), \
                        patch("agentspec.Path.cwd", return_value=self.root), \
                        patch.dict(sys.modules, {"msvcrt": windows_lock}), \
                        redirect_stdout(stdout), redirect_stderr(stderr):
                    result = agentspec.main(list(command))
                self.assertEqual(result, 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn("injected Windows lock failure", stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

    @unittest.skipIf(os.name == "nt", "simulates Windows lock open on POSIX")
    def test_windows_lock_open_failure_is_reported_by_cli_without_writes(self):
        lock = self.agent / ".agentspec.lock"
        lock.write_bytes(b"\0")
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        for command in (("task", "check"),
                        ("session", "register", "主会话", "--goal", "目标", "--dir", ".")):
            with self.subTest(command=command):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch("agentspec.os.name", "nt"), \
                        patch("agentspec.Path.cwd", return_value=self.root), \
                        patch("agentspec.Path.open", side_effect=PermissionError("injected lock open failure")), \
                        redirect_stdout(stdout), redirect_stderr(stderr):
                    result = agentspec.main(list(command))
                self.assertEqual(result, 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn("cannot open project lock", stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

    @unittest.skipIf(os.name == "nt", "tests POSIX project-lock directory opens")
    def test_agent_lock_directory_symlink_and_fifo_reject_cli_without_writes(self):
        snapshot = lambda: {p.relative_to(self.root): p.read_bytes()
                            for p in self.root.rglob("*") if p.is_file()}
        for kind in ("symlink", "fifo"):
            with self.subTest(kind=kind):
                saved = self.root / "saved-agent"
                self.agent.rename(saved)
                if kind == "symlink":
                    self.agent.symlink_to(saved, target_is_directory=True)
                else:
                    os.mkfifo(self.agent)
                before = snapshot()
                for command in (("task", "check"),
                                ("session", "register", "主会话", "--goal", "目标", "--dir", ".")):
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with patch("agentspec.Path.cwd", return_value=self.root), \
                            redirect_stdout(stdout), redirect_stderr(stderr):
                        result = agentspec.main(list(command))
                    self.assertEqual(result, 1)
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertIn("cannot open project lock directory", stderr.getvalue())
                    self.assertNotIn("Traceback", stderr.getvalue())
                    self.assertEqual(snapshot(), before)
                    self.assertTrue(self.agent.is_symlink() if kind == "symlink" else self.agent.is_fifo())
                self.agent.unlink()
                saved.rename(self.agent)

    @unittest.skipIf(os.name == "nt", "tests POSIX project-lock directory validation")
    def test_agent_lock_directory_regular_file_rejects_cli_without_writes(self):
        saved = self.root / "saved-agent"
        self.agent.rename(saved)
        self.agent.write_bytes(b"sentinel")
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        for command in (("task", "check"),
                        ("session", "register", "主会话", "--goal", "目标", "--dir", ".")):
            with self.subTest(command=command):
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch("agentspec.Path.cwd", return_value=self.root), \
                        redirect_stdout(stdout), redirect_stderr(stderr):
                    result = agentspec.main(list(command))
                self.assertEqual(result, 1)
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn("cannot open project lock directory", stderr.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

    @unittest.skipUnless(os.name != "nt" and os.open in os.supports_dir_fd
                         and hasattr(os, "O_NOFOLLOW"), "requires POSIX directory-relative opens")
    def test_replaced_lock_directory_open_failure_closes_original_descriptor(self):
        real_open = os.open
        commands = (("task", "check"),
                    ("session", "register", "主会话", "--goal", "目标", "--dir", "."))
        for kind in ("symlink", "fifo", "file"):
            for command in commands:
                with self.subTest(kind=kind, command=command), \
                        tempfile.TemporaryDirectory(dir=self.root) as directory:
                    project = Path(directory)
                    init_project(project)
                    agent = project / ".agent"
                    original = agent.stat()
                    descriptors, swapped = [], {}

                    def snapshot():
                        return {p.relative_to(project): p.read_bytes()
                                for p in project.rglob("*") if p.is_file()}

                    def intercepted(path, flags, *args, **kwargs):
                        if path == ".agentspec.lock":
                            self.assertEqual(kwargs["dir_fd"], descriptors[0])
                            opened = os.fstat(descriptors[0])
                            self.assertEqual((opened.st_dev, opened.st_ino),
                                             (original.st_dev, original.st_ino))
                            agent.rename(project / "saved-agent")
                            if kind == "symlink":
                                agent.symlink_to(project / "saved-agent", target_is_directory=True)
                            elif kind == "fifo":
                                os.mkfifo(agent)
                            else:
                                agent.write_bytes(b"replacement sentinel")
                            swapped.update(snapshot())
                            raise PermissionError("injected lock failure after directory replacement")
                        descriptor = real_open(path, flags, *args, **kwargs)
                        descriptors.append(descriptor)
                        return descriptor

                    stdout, stderr = io.StringIO(), io.StringIO()
                    with patch("agentspec.os.open", side_effect=intercepted) as mocked:
                        with patch("agentspec.os.supports_dir_fd", {mocked}), \
                                patch("agentspec.Path.cwd", return_value=project), \
                                redirect_stdout(stdout), redirect_stderr(stderr):
                            result = agentspec.main(list(command))
                    self.assertEqual(result, 1)
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertIn("cannot open project lock", stderr.getvalue())
                    self.assertIn("after directory replacement", stderr.getvalue())
                    self.assertNotIn("Traceback", stderr.getvalue())
                    self.assertTrue(swapped)
                    self.assertEqual(snapshot(), swapped)
                    self.assertEqual(len(descriptors), 1)
                    with self.assertRaises(OSError) as error:
                        os.fstat(descriptors[0])
                    self.assertEqual(error.exception.errno, errno.EBADF)
