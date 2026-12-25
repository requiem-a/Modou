import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agentspec import project_lock


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
OWNER = "二级-开发-01"
PREDICATE = {"cmd": "python3 -m unittest", "expect_contains": "OK"}


class AutomationStopTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        self.create_card("T-0001")
        self.control_path = self.root / ".agent/control.json"

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def create_card(self, task_id):
        result = self.cli("task", "create", task_id, "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--parent", "T-0000",
                          "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(result.returncode, 0, result.stderr)
        return self.root / ".agent/tasks" / (task_id + ".json")

    def project_snapshot(self):
        return {p.relative_to(self.root): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def test_stop_changes_only_control_marker_and_release_reopens_gate(self):
        before = self.project_snapshot()
        result = self.cli("automation", "stop", "--reason", "incident")
        self.assertEqual(result.returncode, 0, result.stderr)
        stopped = self.project_snapshot()
        marker_rel = Path(".agent/control.json")
        self.assertEqual({k: v for k, v in stopped.items() if k != marker_rel},
                         {k: v for k, v in before.items() if k != marker_rel})
        self.assertEqual(json.loads(stopped[marker_rel]), {"stopped": True, "reason": "incident"})
        stopped_marker = stopped[marker_rel]
        self.assertEqual(self.cli("automation", "stop", "--reason", "replacement").returncode, 0)
        self.assertEqual(self.control_path.read_bytes(), stopped_marker)

        result = self.cli("automation", "release")
        self.assertEqual(result.returncode, 0, result.stderr)
        released = self.project_snapshot()
        self.assertEqual({k: v for k, v in released.items() if k != marker_rel},
                         {k: v for k, v in before.items() if k != marker_rel})
        self.assertEqual(json.loads(released[marker_rel]), {"stopped": False, "reason": None})
        self.create_card("T-0002")

    def test_stop_blocks_every_task_mutation_without_touching_task_or_blackboard(self):
        path = self.root / ".agent/tasks/T-0001.json"
        before_card = path.read_bytes()
        before_board = (self.root / ".agent/blackboard.jsonl").read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "halt").returncode, 0)
        commands = (
            ("task", "create", "T-0002", "task", "--level", "2", "--domain", "开发",
             "--owner", OWNER, "--parent", "T-0000", "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE)),
            ("task", "claim", "T-0001", "--session", OWNER),
            ("task", "start", "T-0001", "--session", OWNER),
            ("task", "review", "T-0001", "--session", OWNER),
            ("task", "block", "T-0001", "--session", OWNER, "--reason", "pause"),
            ("task", "pause", "T-0001", "--session", OWNER, "--reason", "pause"),
            ("task", "resume", "T-0001", "--session", OWNER, "--note", "resume"),
            ("task", "reject", "T-0001", "--session", OWNER, "--reason", "reject"),
            ("task", "done", "T-0001", "--session", OWNER, "--evidence",
             json.dumps({"cmd": PREDICATE["cmd"], "exit": 0, "output_tail": "OK"})),
        )
        for command in commands:
            with self.subTest(command=command):
                result = self.cli(*command)
                self.assertEqual(result.returncode, 1)
                self.assertIn("project is stopped", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(path.read_bytes(), before_card)
                self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), before_board)
                self.assertFalse((self.root / ".agent/tasks/T-0002.json").exists())

    def test_stop_requires_reason_and_release_is_idempotent(self):
        before = self.control_path.read_bytes()
        for args in (("automation", "stop"),
                     ("automation", "stop", "--reason", " ")):
            result = self.cli(*args)
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.control_path.read_bytes(), before)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        self.assertEqual(self.control_path.read_bytes(), before)

    def test_corrupt_or_linked_marker_fails_closed(self):
        path = self.root / ".agent/tasks/T-0001.json"
        before = path.read_bytes()
        for raw in ('{"stopped":"false","reason":null}',
                    '{"stopped":false,"reason":null,"stopped":true}'):
            self.control_path.write_text(raw)
            result = self.cli("task", "claim", "T-0001", "--session", OWNER)
            self.assertEqual(result.returncode, 1)
            self.assertIn("control marker", result.stderr)
            self.assertEqual(path.read_bytes(), before)
        self.control_path.rename(self.root / ".agent/control-backup.json")
        self.control_path.symlink_to("authorization.json")
        result = self.cli("task", "claim", "T-0001", "--session", OWNER)
        self.assertEqual(result.returncode, 1)
        self.assertIn("regular file", result.stderr)
        self.assertEqual(path.read_bytes(), before)

    def test_invalid_stop_reason_combinations_reject_claim_and_release_without_writes(self):
        states = (
            {"stopped": True, "reason": None},
            {"stopped": True, "reason": ""},
            {"stopped": True, "reason": " \n"},
            {"stopped": True, "reason": False},
            {"stopped": True, "reason": 0},
            {"stopped": True, "reason": []},
            {"stopped": False, "reason": "incident"},
        )
        for state in states:
            self.control_path.write_text(json.dumps(state), encoding="utf-8")
            before = self.project_snapshot()
            for command in (("task", "claim", "T-0001", "--session", OWNER),
                            ("automation", "release")):
                with self.subTest(state=state, command=command):
                    result = self.cli(*command)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("control marker", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(self.project_snapshot(), before)

    def test_valid_stop_reason_blocks_claim_and_explicit_release_allows_it(self):
        self.control_path.write_text(json.dumps({
            "stopped": True, "reason": "等待故障恢复"}), encoding="utf-8")
        before = self.project_snapshot()
        result = self.cli("task", "claim", "T-0001", "--session", OWNER)
        self.assertEqual(result.returncode, 1)
        self.assertIn("等待故障恢复", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.project_snapshot(), before)
        result = self.cli("automation", "release")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.cli("task", "claim", "T-0001", "--session", OWNER)
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads((self.root / ".agent/tasks/T-0001.json").read_text())
        self.assertEqual(card["status"], "claimed")

    @unittest.skipUnless(os.name != "nt" and hasattr(os, "O_NOFOLLOW"), "POSIX safe lock open")
    def test_symlinked_lock_cannot_change_control_or_task_files(self):
        lock_path = self.root / ".agent/.agentspec.lock"
        lock_path.rename(self.root / ".agent/saved-lock")
        lock_path.symlink_to("control.json")
        before = self.project_snapshot()
        for command in (("automation", "stop", "--reason", "incident"),
                        ("automation", "release"),
                        ("task", "claim", "T-0001", "--session", OWNER)):
            with self.subTest(command=command):
                result = self.cli(*command)
                self.assertEqual(result.returncode, 1)
                self.assertIn("project lock", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(self.project_snapshot(), before)

    @unittest.skipUnless(hasattr(os, "mkfifo") and os.name != "nt", "POSIX FIFO")
    def test_fifo_lock_is_rejected_without_waiting_for_a_pipe_peer(self):
        lock_path = self.root / ".agent/.agentspec.lock"
        lock_path.rename(self.root / ".agent/saved-lock")
        os.mkfifo(lock_path)
        before = self.project_snapshot()
        for command in (("automation", "stop", "--reason", "incident"),
                        ("automation", "release")):
            with self.subTest(command=command):
                result = self.cli(*command)
                self.assertEqual(result.returncode, 1)
                self.assertIn("project lock must be a regular file", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.project_snapshot(), before)

    def test_normal_lock_is_reused_across_stop_and_release(self):
        lock_path = self.root / ".agent/.agentspec.lock"
        before = lock_path.stat()
        for command in (("stop", "--reason", "incident"), ("release",)):
            result = self.cli("automation", *command)
            self.assertEqual(result.returncode, 0, result.stderr)
            current = lock_path.stat()
            self.assertEqual((current.st_dev, current.st_ino), (before.st_dev, before.st_ino))

    def test_windows_style_lock_open_failure_is_wrapped(self):
        with patch("agentspec.os.name", "nt"):
            with patch("agentspec.Path.open", side_effect=OSError("permission denied")):
                with self.assertRaisesRegex(ValueError, "cannot open project lock"):
                    with project_lock(self.root / ".agent"):
                        self.fail("open failure entered critical section")

    def test_windows_style_lock_rejects_nonregular_stream(self):
        class FakeStream:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def fileno(self):
                return 42

        with patch("agentspec.os.name", "nt"):
            with patch("agentspec.Path.open", return_value=FakeStream()):
                with patch("agentspec.os.fstat", return_value=type("S", (), {"st_mode": 0})()):
                    with self.assertRaisesRegex(ValueError, "project lock must be a regular file"):
                        with project_lock(self.root / ".agent"):
                            self.fail("nonregular fake lock entered critical section")

    @unittest.skipUnless(hasattr(os, "mkfifo") and os.name != "nt", "POSIX FIFO")
    def test_fifo_descriptor_is_closed_before_stream_wrapping(self):
        lock_path = self.root / ".agent/.agentspec.lock"
        lock_path.rename(self.root / ".agent/saved-lock")
        os.mkfifo(lock_path)
        real_close = os.close
        with patch("agentspec.os.fdopen") as wrap_stream:
            with patch("agentspec.os.close", wraps=real_close) as close:
                with self.assertRaisesRegex(ValueError, "project lock must be a regular file"):
                    with project_lock(lock_path.parent):
                        self.fail("invalid lock entered critical section")
                wrap_stream.assert_not_called()
                self.assertEqual(close.call_count, 2)
                descriptors = [call.args[0] for call in close.call_args_list]
        for descriptor in descriptors:
            with self.assertRaises(OSError):
                os.fstat(descriptor)

    @unittest.skipUnless(os.name != "nt" and hasattr(os, "O_NOFOLLOW"), "POSIX safe lock open")
    def test_fdopen_failure_closes_descriptor_and_reports_lock_error(self):
        real_open = os.open
        opened = []

        def track_open(*args, **kwargs):
            descriptor = real_open(*args, **kwargs)
            opened.append(descriptor)
            return descriptor

        with patch("agentspec.os.open", side_effect=track_open) as mocked_open:
            with patch("agentspec.os.supports_dir_fd", {mocked_open}):
                with patch("agentspec.os.fdopen", side_effect=OSError("wrap failed")):
                    with self.assertRaisesRegex(ValueError, "cannot wrap project lock"):
                        with project_lock(self.root / ".agent"):
                            self.fail("fdopen failure entered critical section")
        self.assertEqual(len(opened), 2)
        for descriptor in opened:
            with self.assertRaises(OSError):
                os.fstat(descriptor)

    @unittest.skipUnless(os.name != "nt" and hasattr(os, "O_NOFOLLOW"), "POSIX safe lock open")
    def test_unexpected_fdopen_exception_also_closes_descriptors(self):
        real_open = os.open
        opened = []

        def track_open(*args, **kwargs):
            descriptor = real_open(*args, **kwargs)
            opened.append(descriptor)
            return descriptor

        with patch("agentspec.os.open", side_effect=track_open) as mocked_open:
            with patch("agentspec.os.supports_dir_fd", {mocked_open}):
                with patch("agentspec.os.fdopen", side_effect=RuntimeError("unexpected")):
                    with self.assertRaisesRegex(RuntimeError, "unexpected"):
                        with project_lock(self.root / ".agent"):
                            self.fail("fdopen exception entered critical section")
        self.assertEqual(len(opened), 2)
        for descriptor in opened:
            with self.assertRaises(OSError):
                os.fstat(descriptor)

    @unittest.skipUnless(os.name != "nt" and hasattr(os, "O_NOFOLLOW"), "POSIX safe lock open")
    def test_directory_replaced_after_open_keeps_lock_in_pinned_directory(self):
        original = self.root / ".agent"
        replacement = self.root / "replacement-agent"
        replacement.mkdir()
        real_open = os.open

        swapped = []

        def swap_then_open(path, flags, *args, **kwargs):
            if path == ".agentspec.lock" and not swapped:
                original.rename(self.root / "saved-agent")
                original.symlink_to(replacement, target_is_directory=True)
                swapped.append(True)
            return real_open(path, flags, *args, **kwargs)

        with patch("agentspec.os.open", side_effect=swap_then_open) as mocked_open:
            with patch("agentspec.os.supports_dir_fd", {mocked_open}):
                with project_lock(original):
                    self.assertFalse((replacement / ".agentspec.lock").exists())
                    self.assertTrue((self.root / "saved-agent/.agentspec.lock").is_file())
        self.assertFalse((replacement / ".agentspec.lock").exists())

    @unittest.skipUnless(os.name != "nt" and hasattr(os, "O_NOFOLLOW"), "POSIX flock")
    def test_flock_failure_closes_stream_and_directory_descriptors(self):
        real_open = os.open
        opened = []

        def track_open(*args, **kwargs):
            descriptor = real_open(*args, **kwargs)
            opened.append(descriptor)
            return descriptor

        with patch("agentspec.os.open", side_effect=track_open) as mocked_open:
            with patch("agentspec.os.supports_dir_fd", {mocked_open}):
                with patch("fcntl.flock", side_effect=OSError("lock unavailable")):
                    with self.assertRaisesRegex(OSError, "lock unavailable"):
                        with project_lock(self.root / ".agent"):
                            self.fail("failed flock entered critical section")
        self.assertEqual(len(opened), 2)
        for descriptor in opened:
            with self.assertRaises(OSError):
                os.fstat(descriptor)


if __name__ == "__main__":
    unittest.main()
