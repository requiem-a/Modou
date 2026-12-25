import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentspec


@unittest.skipUnless(os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"),
                     "requires directory-relative non-following opens")
class SessionDirectoryRaceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        agentspec.init_project(self.root)
        (self.root / "dev/worker").mkdir(parents=True)

    def test_directory_replacement_during_spec_read_rejects_before_write(self):
        reader = agentspec.read_authorization_file
        for replacement in ("directory", "symlink"):
            with self.subTest(replacement=replacement):
                target = self.root / "dev/worker"
                backup = self.root / ("saved-" + replacement)
                sessions = self.root / ".agent/sessions.json"
                before = sessions.read_bytes()

                def swap(*args, **kwargs):
                    if kwargs.get("filename") == "spec.md":
                        target.rename(backup)
                        if replacement == "symlink":
                            target.symlink_to(backup, target_is_directory=True)
                        else:
                            target.mkdir()
                    return reader(*args, **kwargs)

                with patch("agentspec.read_authorization_file", side_effect=swap), \
                        patch("agentspec.atomic_write") as writer:
                    with self.assertRaisesRegex(ValueError, "session dir changed"):
                        agentspec.register_session(self.root, "主会话", None, "目标", "dev/worker")
                    writer.assert_not_called()
                self.assertEqual(sessions.read_bytes(), before)
                # Move the substituted path aside without deleting any files.
                target.rename(self.root / ("replacement-" + replacement))
                backup.rename(target)

    def test_open_failure_closes_previously_opened_directory_handles(self):
        real_open = os.open
        descriptors = []

        def intercepted(path, flags, *args, **kwargs):
            if path == "worker":
                raise PermissionError("injected")
            descriptor = real_open(path, flags, *args, **kwargs)
            descriptors.append(descriptor)
            return descriptor

        with patch("agentspec.os.open", side_effect=intercepted) as opened:
            with patch("agentspec.os.supports_dir_fd", {opened}):
                with self.assertRaisesRegex(ValueError, "cannot open session dir safely"):
                    with agentspec.pinned_session_directory(self.root, Path("dev/worker")):
                        self.fail("must not enter")
        self.assertEqual(len(descriptors), 2)
        for descriptor in descriptors:
            with self.assertRaises(OSError):
                os.fstat(descriptor)

    def test_ancestor_replacement_rejects_even_with_original_worker_still_open(self):
        reader = agentspec.read_authorization_file
        target = self.root / "dev"
        backup = self.root / "saved-dev"
        snapshot = {}

        def swap(*args, **kwargs):
            if kwargs.get("filename") == "spec.md":
                target.rename(backup)
                (target / "worker").mkdir(parents=True)
                snapshot.update({p.relative_to(self.root): p.read_bytes()
                                 for p in self.root.rglob("*") if p.is_file()})
            return reader(*args, **kwargs)

        with patch("agentspec.read_authorization_file", side_effect=swap), \
                patch("agentspec.atomic_write") as writer:
            with self.assertRaisesRegex(ValueError, "session dir changed"):
                agentspec.register_session(self.root, "主会话", None, "目标", "dev/worker")
            writer.assert_not_called()
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, snapshot)
        self.assertTrue((backup / "worker").is_dir())

    def test_directory_handles_close_after_success_verification_and_body_failures(self):
        real_open = os.open
        for outcome in ("success", "verification_failure", "body_failure"):
            with self.subTest(outcome=outcome):
                descriptors = []

                def intercepted(*args, **kwargs):
                    descriptor = real_open(*args, **kwargs)
                    descriptors.append(descriptor)
                    return descriptor

                with patch("agentspec.os.open", side_effect=intercepted) as opened:
                    with patch("agentspec.os.supports_dir_fd", {opened}):
                        try:
                            with agentspec.pinned_session_directory(self.root, Path("dev/worker")) as verify:
                                self.assertEqual(len(descriptors), 3)
                                for descriptor in descriptors:
                                    os.fstat(descriptor)
                                if outcome == "verification_failure":
                                    worker = self.root / "dev/worker"
                                    worker.rename(self.root / "saved-worker")
                                    worker.mkdir()
                                    verify()
                                    self.fail("directory replacement must be rejected")
                                elif outcome == "body_failure":
                                    raise RuntimeError("injected body failure")
                                else:
                                    verify()
                        except ValueError as error:
                            self.assertEqual(outcome, "verification_failure")
                            self.assertIn("session dir changed", str(error))
                        except RuntimeError as error:
                            self.assertEqual(outcome, "body_failure")
                            self.assertEqual(str(error), "injected body failure")
                for descriptor in descriptors:
                    with self.assertRaises(OSError) as error:
                        os.fstat(descriptor)
                    self.assertEqual(error.exception.errno, 9)

    def test_spec_in_place_change_before_open_with_restored_mtime_is_rejected(self):
        spec = self.root / ".agent/spec.md"
        original = spec.read_text(encoding="utf-8")
        changed = original.replace("协作规范", "协洽规范", 1)
        self.assertNotEqual(original, changed)
        self.assertEqual(len(original.encode("utf-8")), len(changed.encode("utf-8")))
        before_stat = spec.stat()
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        real_open = os.open

        def intercepted(name, flags, *args, **kwargs):
            if name == "spec.md":
                spec.write_text(changed, encoding="utf-8")
                os.utime(spec, ns=(before_stat.st_atime_ns, before_stat.st_mtime_ns))
                current = spec.stat()
                self.assertEqual(current.st_ino, before_stat.st_ino)
                self.assertEqual(current.st_mtime_ns, before_stat.st_mtime_ns)
            return real_open(name, flags, *args, **kwargs)

        with patch("agentspec.os.open", side_effect=intercepted) as mocked:
            with patch("agentspec.os.supports_dir_fd", {mocked}), \
                    patch("agentspec.atomic_write_at") as published:
                with self.assertRaisesRegex(ValueError, "config changed during loading|spec changed while reading"):
                    agentspec.register_session(self.root, "主会话", None, "目标", "dev/worker")
                published.assert_not_called()
        after = {p.relative_to(self.root): p.read_bytes()
                 for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(after, {**before, Path(".agent/spec.md"): changed.encode("utf-8")})
