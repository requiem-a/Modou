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
        agentspec.atomic_write(self.policy, '{"mode":"observe","rules":[]}')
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
        before = self.policy.read_bytes()
        self.assertEqual(agentspec.assess_trigger(self.root, "issue"), ("observe", "reject"))
        self.assertEqual(self.policy.read_bytes(), before)

    def test_committed_policy_replacement_uses_current_rules_without_writes(self):
        for trigger_kind, decision in (("issue", "accept"), ("other", "reject")):
            with self.subTest(trigger_kind=trigger_kind):
                content = ('{"mode":"auto","rules":[{"rule_id":"issue-work",'
                           '"trigger_kind":"' + trigger_kind + '"}]}')
                agentspec.atomic_write(self.policy, content)
                before = self.policy.read_bytes()
                self.assertEqual(agentspec.assess_trigger(self.root, "issue"), ("auto", decision))
                self.assertEqual(self.policy.read_bytes(), before)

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

    def test_policy_mutated_in_place_during_read_is_rejected(self):
        original_fdopen = os.fdopen

        def mutate_then_read(fd, *args, **kwargs):
            self.policy.write_text(
                '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}',
                encoding="utf-8")
            return original_fdopen(fd, *args, **kwargs)

        with patch.object(agentspec.os, "fdopen", side_effect=mutate_then_read):
            with self.assertRaisesRegex(ValueError, "changed while reading"):
                agentspec.assess_trigger(self.root, "issue")

    def test_same_size_policy_mutation_during_read_is_rejected(self):
        agentspec.atomic_write(self.policy,
                               '{"mode":"auto","rules":[{"trigger_kind":"other"}]}')
        original_fdopen = os.fdopen

        def mutate_then_read(fd, *args, **kwargs):
            self.policy.write_text(
                '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}',
                encoding="utf-8")
            return original_fdopen(fd, *args, **kwargs)

        with patch.object(agentspec.os, "fdopen", side_effect=mutate_then_read):
            with self.assertRaisesRegex(ValueError, "changed while reading"):
                agentspec.assess_trigger(self.root, "issue")

    def test_policy_mutation_with_restored_mtime_is_rejected(self):
        agentspec.atomic_write(self.policy,
                               '{"mode":"auto","rules":[{"trigger_kind":"other"}]}')
        original_stat = self.policy.stat()
        original_fdopen = os.fdopen

        def mutate_then_read(fd, *args, **kwargs):
            self.policy.write_text(
                '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}',
                encoding="utf-8")
            os.utime(self.policy, ns=(original_stat.st_atime_ns,
                                      original_stat.st_mtime_ns))
            return original_fdopen(fd, *args, **kwargs)

        with patch.object(agentspec.os, "fdopen", side_effect=mutate_then_read):
            with self.assertRaisesRegex(ValueError, "changed while reading"):
                agentspec.assess_trigger(self.root, "issue")

    def test_policy_mutation_immediately_after_read_is_rejected(self):
        original_fdopen = os.fdopen

        class MutateAfterRead:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return self.stream.__exit__(*args)

            def read(self):
                content = self.stream.read()
                self_outer.policy.write_text(
                    '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}',
                    encoding="utf-8")
                return content

        self_outer = self

        def wrapped_fdopen(fd, *args, **kwargs):
            return MutateAfterRead(original_fdopen(fd, *args, **kwargs))

        with patch.object(agentspec.os, "fdopen", side_effect=wrapped_fdopen):
            with self.assertRaisesRegex(ValueError, "changed while reading"):
                agentspec.assess_trigger(self.root, "issue")

    def test_directory_replaced_by_symlink_uses_pinned_directory(self):
        replacement = self.root / "replacement"
        replacement.mkdir()
        (replacement / "authorization.json").write_text(
            '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}')

        def swap():
            self.agent.rename(self.root / "saved-agent")
            self.agent.symlink_to(replacement, target_is_directory=True)

        with self.assertRaisesRegex(ValueError, "real directory"):
            self.assess_with_swap(swap)
        # The replacement directory's auto rule is never read or accepted.
        self.assertEqual((replacement / "authorization.json").read_text(),
                         '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}')

    def test_agent_directory_replaced_by_fifo_before_open_is_rejected(self):
        def replacement(path, flags, *args, **kwargs):
            if path == self.agent:
                self.agent.rename(self.root / "saved-agent")
                os.mkfifo(self.agent)
            return self.real_open(path, flags, *args, **kwargs)

        with patch.object(agentspec.os, "open", side_effect=replacement) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                with self.assertRaisesRegex(ValueError, "cannot read authorization config"):
                    agentspec.assess_trigger(self.root, "issue")

    def test_agent_directory_replaced_by_another_directory_is_rejected(self):
        replacement = self.root / "replacement-agent"
        replacement.mkdir()
        (replacement / "authorization.json").write_text(
            '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}',
            encoding="utf-8")

        def intercepted(path, flags, *args, **kwargs):
            if path == self.agent:
                self.agent.rename(self.root / "saved-agent")
                replacement.rename(self.agent)
            return self.real_open(path, flags, *args, **kwargs)

        with patch.object(agentspec.os, "open", side_effect=intercepted) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                with self.assertRaisesRegex(ValueError, "authorization directory changed"):
                    agentspec.assess_trigger(self.root, "issue")

    def test_control_marker_replaced_by_symlink_is_rejected(self):
        control = self.agent / "control.json"
        control.write_text('{"stopped":false,"reason":null}', encoding="utf-8")
        target = self.agent / "replacement.json"
        target.write_text('{"stopped":true,"reason":"incident"}',
                          encoding="utf-8")

        def swap():
            control.rename(self.agent / "saved-control.json")
            control.symlink_to(target.name)

        def replacement(path, flags, *args, **kwargs):
            if path == "control.json":
                swap()
            return self.real_open(path, flags, *args, **kwargs)

        with patch.object(agentspec.os, "open", side_effect=replacement) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                    agentspec.load_control_state(self.agent)
        self.assertEqual(target.read_text(encoding="utf-8"),
                         '{"stopped":true,"reason":"incident"}')

    def test_control_marker_replaced_by_regular_file_is_rejected(self):
        control = self.agent / "control.json"
        control.write_text('{"stopped":false,"reason":null}', encoding="utf-8")

        def swap():
            control.rename(self.agent / "saved-control.json")
            control.write_text('{"stopped":true,"reason":"incident"}',
                               encoding="utf-8")

        def replacement(path, flags, *args, **kwargs):
            if path == "control.json":
                swap()
            return self.real_open(path, flags, *args, **kwargs)

        with patch.object(agentspec.os, "open", side_effect=replacement) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                    agentspec.load_control_state(self.agent)
        self.assertEqual(control.read_text(encoding="utf-8"),
                         '{"stopped":true,"reason":"incident"}')

    def test_control_marker_replaced_by_fifo_is_rejected_without_reading(self):
        control = self.agent / "control.json"
        control.write_text('{"stopped":false,"reason":null}', encoding="utf-8")

        def swap():
            control.rename(self.agent / "saved-control.json")
            os.mkfifo(control)

        def replacement(path, flags, *args, **kwargs):
            if path == "control.json":
                swap()
            return self.real_open(path, flags, *args, **kwargs)

        with patch.object(agentspec.os, "open", side_effect=replacement) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                with patch.object(agentspec.os, "fdopen") as reader:
                    with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                        agentspec.load_control_state(self.agent)
                    reader.assert_not_called()

    def test_control_marker_replaced_by_directory_is_rejected_without_reading(self):
        control = self.agent / "control.json"
        control.write_text('{"stopped":false,"reason":null}', encoding="utf-8")

        def swap():
            control.rename(self.agent / "saved-control.json")
            control.mkdir()
            (control / "sentinel").write_text("untouched", encoding="utf-8")

        def replacement(path, flags, *args, **kwargs):
            if path == "control.json":
                swap()
            return self.real_open(path, flags, *args, **kwargs)

        with patch.object(agentspec.os, "open", side_effect=replacement) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                with patch.object(agentspec.os, "fdopen") as reader:
                    with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                        agentspec.load_control_state(self.agent)
                    reader.assert_not_called()
        self.assertEqual((control / "sentinel").read_text(encoding="utf-8"),
                         "untouched")

    def test_control_marker_same_size_mutation_during_read_is_rejected(self):
        control = self.agent / "control.json"
        control.write_text('{"stopped":true,"reason":"incident"}',
                           encoding="utf-8")
        original_fdopen = os.fdopen

        def mutate_then_read(fd, *args, **kwargs):
            control.write_text('{"stopped":true,"reason":"accident"}',
                               encoding="utf-8")
            return original_fdopen(fd, *args, **kwargs)

        with patch.object(agentspec.os, "fdopen", side_effect=mutate_then_read):
            with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                agentspec.load_control_state(self.agent)

    def test_control_mutation_with_restored_mtime_is_rejected(self):
        control = self.agent / "control.json"
        control.write_text('{"stopped":true,"reason":"incident"}',
                           encoding="utf-8")
        original_stat = control.stat()
        original_fdopen = os.fdopen

        def mutate_then_read(fd, *args, **kwargs):
            control.write_text('{"stopped":true,"reason":"accident"}',
                               encoding="utf-8")
            os.utime(control, ns=(original_stat.st_atime_ns,
                                  original_stat.st_mtime_ns))
            return original_fdopen(fd, *args, **kwargs)

        with patch.object(agentspec.os, "fdopen", side_effect=mutate_then_read):
            with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                agentspec.load_control_state(self.agent)

    def test_control_directory_replaced_by_another_directory_is_rejected(self):
        (self.agent / "control.json").write_text(
            '{"stopped":false,"reason":null}', encoding="utf-8")
        replacement = self.root / "replacement-agent"
        replacement.mkdir()
        (replacement / "control.json").write_text(
            '{"stopped":true,"reason":"incident"}', encoding="utf-8")

        def intercepted(path, flags, *args, **kwargs):
            if path == self.agent:
                self.agent.rename(self.root / "saved-agent")
                replacement.rename(self.agent)
            return self.real_open(path, flags, *args, **kwargs)

        with patch.object(agentspec.os, "open", side_effect=intercepted) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                    agentspec.load_control_state(self.agent)

    def test_in_place_changes_before_open_with_restored_mtime_are_rejected(self):
        cases = (("authorization.json",
                  '{"mode":"auto","rules":[{"trigger_kind":"other"}]}',
                  '{"mode":"auto","rules":[{"trigger_kind":"issue"}]}'),
                 ("control.json", '{"stopped":true,"reason":"incident"}',
                  '{"stopped":true,"reason":"accident"}'))
        for filename, original, changed in cases:
            with self.subTest(filename=filename):
                path = self.agent / filename
                agentspec.atomic_write(path, original)
                before = path.stat()
                self.assertEqual(len(original), len(changed))

                def intercepted(name, flags, *args, **kwargs):
                    if name == filename:
                        path.write_text(changed, encoding="utf-8")
                        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                        self.assertEqual(path.stat().st_ino, before.st_ino)
                        self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)
                    return self.real_open(name, flags, *args, **kwargs)

                with patch.object(agentspec.os, "open", side_effect=intercepted) as mocked:
                    with patch.object(agentspec.os, "supports_dir_fd", {mocked}), \
                            patch.object(agentspec.os, "fdopen") as reader:
                        with self.assertRaisesRegex(ValueError, "config changed during loading"):
                            if filename == "control.json":
                                agentspec.load_control_state(self.agent)
                            else:
                                agentspec.assess_trigger(self.root, "issue")
                        reader.assert_not_called()
                self.assertEqual(path.read_text(encoding="utf-8"), changed)
