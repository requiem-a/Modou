import errno
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentspec


class RegistrationWriteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        agentspec.init_project(self.root)
        self.agent = self.root / ".agent"

    def register(self):
        return agentspec.register_session(self.root, "主会话", None, "闭环", ".")

    def test_sessions_write_failure_replays_durable_event_once(self):
        write = agentspec.atomic_write_at
        before = (self.agent / "sessions.json").read_bytes()

        def fail(directory_fd, filename, content):
            if filename == "sessions.json":
                raise OSError("sessions injected failure")
            return write(directory_fd, filename, content)

        with patch("agentspec.atomic_write_at", side_effect=fail):
            with self.assertRaisesRegex(OSError, "sessions injected failure"):
                self.register()
        self.assertEqual((self.agent / "sessions.json").read_bytes(), before)
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        history = (self.agent / "blackboard.jsonl").read_bytes()
        self.register()
        self.assertEqual((self.agent / "blackboard.jsonl").read_bytes(), history)
        event = json.loads(history)
        self.assertEqual(agentspec.load_sessions_store(self.root)["sessions"]["主会话"],
                         json.loads(event["msg"])["registration"])

    def test_head_write_failure_never_publishes_session_and_check_fails_closed(self):
        before = (self.agent / "sessions.json").read_bytes()
        with patch("agentspec.atomic_write_at", side_effect=OSError("head injected failure")):
            with self.assertRaisesRegex(OSError, "head injected failure"):
                self.register()
        self.assertEqual((self.agent / "sessions.json").read_bytes(), before)
        with self.assertRaisesRegex(ValueError, "head does not match"):
            agentspec.check_blackboard(self.root)
        history = (self.agent / "blackboard.jsonl").read_bytes()
        self.register()
        self.assertEqual((self.agent / "blackboard.jsonl").read_bytes(), history)
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        event = json.loads(history)
        self.assertEqual(agentspec.load_sessions_store(self.root)["sessions"]["主会话"],
                         json.loads(event["msg"])["registration"])

    def test_head_directory_sync_failure_replays_already_published_event(self):
        sync = os.fsync
        calls = []
        before_sessions = (self.agent / "sessions.json").read_bytes()

        def fail_directory_sync(descriptor):
            calls.append(descriptor)
            if len(calls) == 3:  # log sync, head temp sync, then directory sync after replace
                raise OSError("head directory sync failed")
            return sync(descriptor)

        with patch("agentspec.os.fsync", side_effect=fail_directory_sync):
            with self.assertRaisesRegex(OSError, "head directory sync failed"):
                self.register()
        self.assertEqual((self.agent / "sessions.json").read_bytes(), before_sessions)
        history = (self.agent / "blackboard.jsonl").read_bytes()
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        self.register()
        self.assertEqual((self.agent / "blackboard.jsonl").read_bytes(), history)
        self.assertIn("主会话", agentspec.load_sessions_store(self.root)["sessions"])

    def test_sessions_directory_sync_failure_leaves_complete_registration_visible(self):
        sync = os.fsync
        calls = []
        before = (self.agent / "sessions.json").read_bytes()

        def fail_sessions_directory_sync(descriptor):
            calls.append(descriptor)
            if len(calls) == 5:  # append, head temp+directory, sessions temp, sessions directory
                raise OSError("sessions directory sync failed")
            return sync(descriptor)

        with patch("agentspec.os.fsync", side_effect=fail_sessions_directory_sync):
            with self.assertRaisesRegex(OSError, "sessions directory sync failed"):
                self.register()
        self.assertEqual(len(calls), 5)
        self.assertNotEqual((self.agent / "sessions.json").read_bytes(), before)
        self.assertIn("主会话", agentspec.load_sessions_store(self.root)["sessions"])
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        with self.assertRaisesRegex(ValueError, "already registered"):
            self.register()

    def test_directory_swap_during_sessions_replace_never_redirects_metadata(self):
        replace = os.replace
        backup = self.root / "saved-agent"
        sentinel = b'{"sessions":{}}\n'
        handles = []

        def swapped(source, target, **kwargs):
            if target == "sessions.json":
                self.agent.rename(backup)
                self.agent.mkdir()
                (self.agent / "sessions.json").write_bytes(sentinel)
                handles.append(kwargs["dst_dir_fd"])
            return replace(source, target, **kwargs)

        with patch("agentspec.os.replace", side_effect=swapped):
            with self.assertRaisesRegex(ValueError, "blackboard directory changed"):
                self.register()
        self.assertEqual((self.agent / "sessions.json").read_bytes(), sentinel)
        store = json.loads((backup / "sessions.json").read_text())
        self.assertIn("主会话", store["sessions"])
        self.assertFalse(list(backup.glob(".sessions.json.*.tmp")))
        self.assertEqual(len(handles), 1)
        with self.assertRaises(OSError) as error:
            os.fstat(handles[0])
        self.assertEqual(error.exception.errno, errno.EBADF)

    def test_directory_swap_after_head_rejects_sessions_publication(self):
        write = agentspec.atomic_write_at
        backup = self.root / "saved-agent"
        before = (self.agent / "sessions.json").read_bytes()
        published = []

        def swapped(directory_fd, filename, content):
            published.append(filename)
            write(directory_fd, filename, content)
            if filename == "blackboard.head":
                self.agent.rename(backup)
                self.agent.mkdir()
                (self.agent / "sessions.json").write_bytes(before)

        with patch("agentspec.atomic_write_at", side_effect=swapped):
            with self.assertRaisesRegex(ValueError, "blackboard directory changed"):
                self.register()
        self.assertEqual(published, ["blackboard.head"])
        self.assertEqual((self.agent / "sessions.json").read_bytes(), before)
        self.assertEqual((backup / "sessions.json").read_bytes(), before)

    def test_append_failure_leaves_all_metadata_unchanged(self):
        before = {p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}
        with patch("agentspec.os.write", side_effect=OSError("append injected failure")):
            with self.assertRaisesRegex(OSError, "append injected failure"):
                self.register()
        self.assertEqual({p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}, before)

    def test_conflicting_replay_request_never_repairs_head_or_publishes_session(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.register()
        before = {p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}
        with self.assertRaisesRegex(ValueError, "differs from request"):
            agentspec.register_session(self.root, "主会话", None, "另一个目标", ".")
        self.assertEqual({p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}, before)

    def test_partial_append_never_publishes_metadata_and_retry_rejects(self):
        write = os.write
        calls = []
        before = {name: (self.agent / name).read_bytes()
                  for name in ("sessions.json", "blackboard.head")}

        def partial(descriptor, payload):
            calls.append(True)
            if len(calls) == 1:
                return write(descriptor, payload[:12])
            raise OSError("partial append injected")

        with patch("agentspec.os.write", side_effect=partial):
            with self.assertRaisesRegex(OSError, "partial append injected"):
                self.register()
        history = (self.agent / "blackboard.jsonl").read_bytes()
        self.assertEqual(len(history), 12)
        with self.assertRaisesRegex(ValueError, "newline-terminated"):
            self.register()
        self.assertEqual((self.agent / "blackboard.jsonl").read_bytes(), history)
        self.assertEqual({name: (self.agent / name).read_bytes() for name in before}, before)

    def test_tampered_complete_tail_is_never_recovered(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.register()
        board = self.agent / "blackboard.jsonl"
        event = json.loads(board.read_text())
        event["msg"] += "tampered"
        board.write_text(json.dumps(event) + "\n")
        before = {p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}
        with self.assertRaisesRegex(ValueError, "event hash"):
            self.register()
        self.assertEqual({p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}, before)

    def test_failed_append_fsync_is_resynced_before_head_and_sessions_publish(self):
        with patch("agentspec.os.fsync", side_effect=OSError("initial sync failed")):
            with self.assertRaisesRegex(OSError, "initial sync failed"):
                self.register()
        history = (self.agent / "blackboard.jsonl").read_bytes()
        order = []
        sync, write, write_at = os.fsync, agentspec.atomic_write, agentspec.atomic_write_at

        def synced(descriptor):
            sync(descriptor)
            order.append("fsync")

        def published(path, content):
            order.append(path.name)
            return write(path, content)

        def published_at(directory_fd, filename, content):
            order.append(filename)
            return write_at(directory_fd, filename, content)

        with patch("agentspec.os.fsync", side_effect=synced), \
                patch("agentspec.atomic_write", side_effect=published), \
                patch("agentspec.atomic_write_at", side_effect=published_at):
            self.register()
        self.assertEqual(order[0], "fsync")
        self.assertLess(order.index("blackboard.head"), order.index("sessions.json"))
        self.assertEqual((self.agent / "blackboard.jsonl").read_bytes(), history)
        self.assertEqual(agentspec.check_blackboard(self.root), 1)

    def test_recovery_sync_failure_does_not_update_head_or_sessions(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaises(OSError):
                self.register()
        before = {p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}
        with patch("agentspec.os.fsync", side_effect=OSError("recovery sync failed")), \
                patch("agentspec.atomic_write_at") as writer:
            with self.assertRaisesRegex(OSError, "recovery sync failed"):
                self.register()
            writer.assert_not_called()
        self.assertEqual({p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}, before)

    def test_multiple_unconfirmed_tail_events_cannot_repair_head(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaises(OSError):
                self.register()
        board = self.agent / "blackboard.jsonl"
        first = json.loads(board.read_text())
        second = {**first, "prev_hash": first["hash"]}
        second["hash"] = agentspec.blackboard_event_hash(second)
        with board.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(second) + "\n")
        before = {p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}
        with self.assertRaisesRegex(ValueError, "head does not match"):
            self.register()
        self.assertEqual({p.name: p.read_bytes() for p in self.agent.iterdir() if p.is_file()}, before)

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"),
                         "requires non-following directory opens")
    def test_recovery_file_replacement_rejected_without_publishing_metadata(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaises(OSError):
                self.register()
        board = self.agent / "blackboard.jsonl"
        metadata = {name: (self.agent / name).read_bytes()
                    for name in ("blackboard.head", "sessions.json")}
        sync = agentspec.sync_blackboard_locked
        real_open = os.open
        for replacement in ("regular", "symlink"):
            with self.subTest(replacement=replacement):
                backup = self.agent / ("history-" + replacement)
                handles = []

                def opened(path, flags, *args, **kwargs):
                    if path == "blackboard.jsonl":
                        board.rename(backup)
                        if replacement == "regular":
                            board.write_bytes(backup.read_bytes())
                        else:
                            board.symlink_to(backup)
                    descriptor = real_open(path, flags, *args, **kwargs)
                    handles.append(descriptor)
                    return descriptor

                def raced(root, events, **kwargs):
                    with patch("agentspec.os.open", side_effect=opened):
                        return sync(root, events, **kwargs)

                with patch("agentspec.sync_blackboard_locked", side_effect=raced), \
                        patch("agentspec.os.fsync") as synced, \
                        patch("agentspec.atomic_write_at") as published:
                    with self.assertRaises((ValueError, OSError)):
                        self.register()
                    synced.assert_not_called()
                    published.assert_not_called()
                self.assertEqual({name: (self.agent / name).read_bytes() for name in metadata}, metadata)
                for descriptor in handles:
                    with self.assertRaises(OSError) as error:
                        os.fstat(descriptor)
                    self.assertEqual(error.exception.errno, errno.EBADF)
                board.rename(self.agent / ("replacement-" + replacement))
                backup.rename(board)

    def test_recovery_same_size_content_change_rejected_without_head_update(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaises(OSError):
                self.register()
        board = self.agent / "blackboard.jsonl"
        original = board.read_bytes()
        modified = original.replace("闭环".encode(), "替换".encode())
        self.assertNotEqual(original, modified)
        self.assertEqual(len(original), len(modified))
        metadata = {name: (self.agent / name).read_bytes()
                    for name in ("blackboard.head", "sessions.json")}
        sync = agentspec.sync_blackboard_locked

        def changed(root, events, **kwargs):
            board.write_bytes(modified)
            return sync(root, events, **kwargs)

        with patch("agentspec.sync_blackboard_locked", side_effect=changed), \
                patch("agentspec.os.fsync") as synced, \
                patch("agentspec.atomic_write_at") as published:
            with self.assertRaisesRegex(ValueError, "changed before recovery sync"):
                self.register()
            synced.assert_not_called()
            published.assert_not_called()
        self.assertEqual(board.read_bytes(), modified)
        self.assertEqual({name: (self.agent / name).read_bytes() for name in metadata}, metadata)

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"),
                         "requires non-following directory opens")
    def test_recovery_sync_closes_file_and_directory_on_success_or_sync_failure(self):
        self.register()
        events = [json.loads(line) for line in (self.agent / "blackboard.jsonl").read_text().splitlines()]
        real_open, real_sync = os.open, os.fsync
        for failed in (False, True):
            with self.subTest(failed=failed):
                handles = []

                def opened(*args, **kwargs):
                    descriptor = real_open(*args, **kwargs)
                    handles.append(descriptor)
                    return descriptor

                def synced(descriptor):
                    if failed:
                        raise OSError("sync injected failure")
                    return real_sync(descriptor)

                with patch("agentspec.os.open", side_effect=opened), \
                        patch("agentspec.os.fsync", side_effect=synced):
                    if failed:
                        with self.assertRaisesRegex(OSError, "sync injected failure"):
                            agentspec.sync_blackboard_locked(self.root, events)
                    else:
                        agentspec.sync_blackboard_locked(self.root, events)
                self.assertEqual(len(handles), 2)
                for descriptor in handles:
                    with self.assertRaises(OSError) as error:
                        os.fstat(descriptor)
                    self.assertEqual(error.exception.errno, errno.EBADF)
