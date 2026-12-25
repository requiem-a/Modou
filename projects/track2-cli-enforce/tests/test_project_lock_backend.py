from contextlib import redirect_stderr, redirect_stdout
import errno
import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import agentspec


@unittest.skipUnless(os.name == "posix", "requires POSIX project locks")
class ProjectLockBackendTests(unittest.TestCase):
    def setUp(self):
        import fcntl
        self.native = fcntl
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        agentspec.init_project(self.root)

    def backend(self):
        return SimpleNamespace(flock=Mock(wraps=self.native.flock),
                               LOCK_EX=self.native.LOCK_EX, LOCK_UN=self.native.LOCK_UN)

    def check_backend(self, backend, *, error=None):
        for json_output in (False, True):
            with self.subTest(json_output=json_output):
                def snapshot():
                    return {p.relative_to(self.root): p.read_bytes()
                            for p in self.root.rglob("*") if p.is_file()}
                before = snapshot()
                descriptors = []
                native_open = os.open

                def tracked_open(*args, **kwargs):
                    descriptor = native_open(*args, **kwargs)
                    descriptors.append(descriptor)
                    return descriptor

                stdout, stderr = io.StringIO(), io.StringIO()
                with patch.dict(sys.modules, {"fcntl": backend}), \
                        patch.object(agentspec.Path, "cwd", return_value=self.root), \
                        patch.object(agentspec.os, "open", side_effect=tracked_open) as opener, \
                        patch.object(agentspec.os, "supports_dir_fd", {opener}), \
                        redirect_stdout(stdout), redirect_stderr(stderr):
                    code = agentspec.main(["check", "--json"] if json_output else ["check"])
                self.assertEqual(code, 1 if error else 0, stderr.getvalue())
                if error:
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertIn(error, stderr.getvalue())
                    self.assertEqual(len(descriptors), 2, "metadata read before lock acquisition")
                else:
                    self.assertEqual(stderr.getvalue(), "")
                    self.assertIn('"task_count": 0' if json_output else "Project check passed",
                                  stdout.getvalue())
                self.assertNotIn("Traceback", stderr.getvalue())
                for descriptor in set(descriptors):
                    with self.assertRaises(OSError) as caught:
                        os.fstat(descriptor)
                    self.assertEqual(caught.exception.errno, errno.EBADF)
                self.assertEqual(snapshot(), before)

    def test_missing_module_rejects_check_and_closes_opened_descriptors(self):
        self.check_backend(None, error="unavailable project lock backend: fcntl")

    def test_invalid_interfaces_fail_before_metadata_reads_and_restore_cleanly(self):
        for member in ("flock", "LOCK_EX", "LOCK_UN"):
            for value in (None, False, "invalid", 1.0):
                with self.subTest(member=member, value=value):
                    backend = self.backend()
                    setattr(backend, member, value)
                    self.check_backend(backend, error="unavailable project lock backend: fcntl." + member)
                    if member != "flock":
                        backend.flock.assert_not_called()
            with self.subTest(missing=member):
                backend = self.backend()
                delattr(backend, member)
                self.check_backend(backend, error="unavailable project lock backend: fcntl." + member)
        self.check_backend(self.backend())

    def test_acquire_oserror_is_reported_without_writes_and_releases_descriptors(self):
        backend = self.backend()
        backend.flock = Mock(side_effect=OSError("injected lock API failure"))
        self.check_backend(backend, error="injected lock API failure")
        self.check_backend(self.backend())


if __name__ == "__main__":
    unittest.main()
