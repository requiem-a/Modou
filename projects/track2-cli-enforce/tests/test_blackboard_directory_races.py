import errno
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentspec


@unittest.skipUnless(hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW"),
                     "requires directory-relative non-following opens")
class BlackboardDirectoryRaceTests(unittest.TestCase):
    def run_race(self, operation, stage):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as temporary:
            root = Path(temporary)
            agentspec.init_project(root)
            agent, backup = root / ".agent", root / "saved-agent"
            event = {"ts": "2026-12-16T10:00:00Z", "session": "主会话", "type": "register",
                     "task": None, "msg": "登记", "prev_hash": agentspec.GENESIS_HASH}
            event["hash"] = agentspec.blackboard_event_hash(event)
            if operation == "sync":
                (agent / "blackboard.jsonl").write_text(json.dumps(event) + "\n")
            original = (agent / "blackboard.jsonl").read_bytes()
            handles, snapshots = [], {}
            real_open, real_sync = os.open, os.fsync

            def snapshot():
                return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}

            def swap():
                agent.rename(backup)
                agent.mkdir()
                # Preserve the log inode: file identity checks alone cannot detect this swap.
                os.link(backup / "blackboard.jsonl", agent / "blackboard.jsonl")
                for name in ("blackboard.head", "sessions.json"):
                    (agent / name).write_bytes((backup / name).read_bytes())
                snapshots.update(snapshot())

            def opened(path, flags, *args, **kwargs):
                if path == agent and stage == "open":
                    swap()
                descriptor = real_open(path, flags, *args, **kwargs)
                handles.append(descriptor)
                return descriptor

            def synced(descriptor):
                real_sync(descriptor)
                if stage == "fsync":
                    swap()

            with agentspec.project_lock(agent):
                with patch("agentspec.os.open", side_effect=opened), \
                        patch("agentspec.os.fsync", side_effect=synced), \
                        patch("agentspec.atomic_write") as published:
                    with self.assertRaisesRegex(ValueError, "blackboard directory changed"):
                        if operation == "append":
                            agentspec.append_blackboard_locked(
                                root, event, [], agentspec.GENESIS_HASH, set(agentspec.BUILTIN_DOMAINS))
                        else:
                            agentspec.sync_blackboard_locked(root, [event])
                    published.assert_not_called()
            self.assertTrue(snapshots)
            self.assertEqual(snapshot(), snapshots)
            if stage == "open":
                self.assertEqual((backup / "blackboard.jsonl").read_bytes(), original)
                self.assertEqual(len(handles), 1)
            else:
                self.assertEqual(len(handles), 2)
            for descriptor in handles:
                with self.assertRaises(OSError) as error:
                    os.fstat(descriptor)
                self.assertEqual(error.exception.errno, errno.EBADF)

    def test_append_and_sync_reject_replacement_before_directory_open(self):
        for operation in ("append", "sync"):
            with self.subTest(operation=operation):
                self.run_race(operation, "open")

    def test_append_and_sync_reject_replacement_during_fsync(self):
        for operation in ("append", "sync"):
            with self.subTest(operation=operation):
                self.run_race(operation, "fsync")
