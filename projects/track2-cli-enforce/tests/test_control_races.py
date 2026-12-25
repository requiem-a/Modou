import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import agentspec


@unittest.skipUnless(os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"),
                     "requires directory-relative non-following opens")
class ControlMarkerRaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.agent = self.root / ".agent"
        self.agent.mkdir()
        self.marker = self.agent / "control.json"
        agentspec.atomic_write(self.marker, '{"stopped":false,"reason":null}')
        self.real_open = os.open

    def load_with_swap(self, swap):
        def intercepted(path, flags, *args, **kwargs):
            if path == "control.json":
                swap()
            return self.real_open(path, flags, *args, **kwargs)
        with patch.object(agentspec.os, "open", side_effect=intercepted) as mocked:
            with patch.object(agentspec.os, "supports_dir_fd", {mocked}):
                return agentspec.load_control_state(self.agent)

    def test_normal_marker_loads(self):
        self.assertEqual(agentspec.load_control_state(self.agent),
                         {"stopped": False, "reason": None})

    def test_ctime_only_drift_at_open_or_after_read_fails_closed(self):
        fields = ("st_mode", "st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
        real_fstat = os.fstat
        original = self.marker.read_bytes()
        for changed_sample, message in ((1, "changed during loading"),
                                         (2, "changed while reading")):
            with self.subTest(changed_sample=changed_sample):
                file_descriptors = []

                def observed_fstat(descriptor):
                    info = real_fstat(descriptor)
                    if stat.S_ISREG(info.st_mode):
                        file_descriptors.append(descriptor)
                        if len(file_descriptors) == changed_sample:
                            info = SimpleNamespace(**{field: getattr(info, field) for field in fields})
                            info.st_ctime_ns += 1
                    return info

                with patch.object(agentspec.os, "fstat", side_effect=observed_fstat):
                    with patch.object(agentspec.os, "fdopen", wraps=os.fdopen) as reader:
                        with self.assertRaisesRegex(ValueError, "invalid project control marker: .*" + message):
                            agentspec.load_control_state(self.agent)
                        self.assertEqual(reader.call_count, changed_sample - 1)
                self.assertEqual(len(file_descriptors), changed_sample)
                with self.assertRaises(OSError):
                    real_fstat(file_descriptors[0])
                self.assertEqual(self.marker.read_bytes(), original)

    def test_marker_replaced_by_symlink_is_rejected(self):
        target = self.agent / "other.json"
        target.write_text('{"stopped":true,"reason":"external"}')
        def swap():
            self.marker.rename(self.agent / "saved.json")
            self.marker.symlink_to(target.name)
        with self.assertRaisesRegex(ValueError, "invalid project control marker"):
            self.load_with_swap(swap)

    def test_marker_replaced_by_fifo_is_rejected_without_reading(self):
        def swap():
            self.marker.rename(self.agent / "saved.json")
            os.mkfifo(self.marker)
        with patch.object(agentspec.os, "fdopen") as reader:
            with self.assertRaisesRegex(ValueError, "invalid project control marker"):
                self.load_with_swap(swap)
            reader.assert_not_called()

    def test_marker_replaced_by_regular_file_is_rejected(self):
        def swap():
            self.marker.rename(self.agent / "saved.json")
            self.marker.write_text('{"stopped":false,"reason":null}')
        with self.assertRaisesRegex(ValueError, "invalid project control marker"):
            self.load_with_swap(swap)

    def test_agent_directory_replaced_by_symlink_is_rejected(self):
        replacement = self.root / "replacement"
        replacement.mkdir()
        (replacement / "control.json").write_text('{"stopped":false,"reason":null}')
        def swap():
            self.agent.rename(self.root / "saved-agent")
            self.agent.symlink_to(replacement, target_is_directory=True)
        state = self.load_with_swap(swap)
        self.assertEqual(state, {"stopped": False, "reason": None})
        self.assertEqual((replacement / "control.json").read_text(),
                         '{"stopped":false,"reason":null}')


if __name__ == "__main__":
    unittest.main()
