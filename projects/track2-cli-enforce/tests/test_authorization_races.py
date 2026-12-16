import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentspec


@unittest.skipUnless(os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"),
                     "requires directory-relative non-following opens")
class AuthorizationRaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.agent = self.root / ".agent"
        self.agent.mkdir()
        self.policy = self.agent / "authorization.json"
        self.policy.write_text('{"mode":"observe","rules":[]}', encoding="utf-8")
        self.real_open = os.open

    def open_with_swap(self, swap):
        def intercepted(path, flags, *args, **kwargs):
            if path == "authorization.json":
                swap()
            return self.real_open(path, flags, *args, **kwargs)
        return intercepted

    def assess_with_swap(self, swap):
        replacement = self.open_with_swap(swap)
        # Preserve the platform capability check when wrapping os.open.
        with patch.object(agentspec.os, "open", side_effect=replacement) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                return agentspec.assess_trigger(self.root, "issue")

    def test_normal_file_loads(self):
        self.assertEqual(agentspec.assess_trigger(self.root, "issue"), ("observe", "reject"))

    def test_policy_replaced_by_symlink_is_rejected(self):
        target = self.agent / "other.json"
        target.write_text('{"mode":"auto","rules":[{"trigger_kind":"issue"}]}')

        def swap():
            self.policy.rename(self.agent / "saved.json")
            self.policy.symlink_to(target.name)

        with self.assertRaisesRegex(ValueError, "cannot read authorization config"):
            self.assess_with_swap(swap)

    def test_policy_replaced_by_fifo_does_not_read(self):
        def swap():
            self.policy.rename(self.agent / "saved.json")
            os.mkfifo(self.policy)

        with patch.object(agentspec.os, "fdopen") as reader:
            with self.assertRaisesRegex(ValueError, "regular file"):
                self.assess_with_swap(swap)
            reader.assert_not_called()

    def test_policy_replaced_by_regular_file_is_rejected(self):
        def swap():
            self.policy.rename(self.agent / "saved.json")
            self.policy.write_text('{"mode":"auto","rules":[{"trigger_kind":"issue"}]}')

        with self.assertRaisesRegex(ValueError, "config changed"):
            self.assess_with_swap(swap)

    def test_directory_replaced_by_symlink_uses_pinned_directory(self):
        replacement = self.root / "replacement"
        replacement.mkdir()
        (replacement / "authorization.json").write_text(
            '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}')

        def swap():
            self.agent.rename(self.root / "saved-agent")
            self.agent.symlink_to(replacement, target_is_directory=True)

        self.assertEqual(self.assess_with_swap(swap), ("observe", "reject"))
