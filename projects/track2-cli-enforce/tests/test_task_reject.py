import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from agentspec import reject_task


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
OWNER = "二级-开发-01"
PREDICATE = {"cmd": "python3 -m unittest", "expect_contains": "OK"}


class TaskRejectTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "T-0001", "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--parent", "T-0000",
                          "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.path = self.root / ".agent/tasks/T-0001.json"
        for command in ("claim", "start", "review"):
            result = self.cli("task", command, "T-0001", "--session", OWNER)
            self.assertEqual(result.returncode, 0, result.stderr)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def reject(self, reason="补充边界测试", session=OWNER, task_id="T-0001"):
        return self.cli("task", "reject", task_id, "--session", session, "--reason", reason)

    def test_rejection_persists_reason_and_allows_resubmission(self):
        before = json.loads(self.path.read_text())
        result = self.reject("  补充边界测试\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.path.read_text()),
                         {**before, "status": "doing", "reason": "补充边界测试"})
        result = self.cli("task", "review", "T-0001", "--session", OWNER)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.path.read_text())["status"], "review")

    def test_missing_empty_and_non_string_reason_cannot_change_card(self):
        before = self.path.read_bytes()
        missing = self.cli("task", "reject", "T-0001", "--session", OWNER)
        self.assertEqual(missing.returncode, 2)
        for reason in ("", " \n"):
            result = self.reject(reason)
            self.assertEqual(result.returncode, 1)
            self.assertIn("reason", result.stderr)
        for reason in (None, 1, False, []):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "reason"):
                reject_task(self.root, "T-0001", OWNER, reason)
        self.assertEqual(self.path.read_bytes(), before)

    def test_all_other_states_are_rejected_without_writing(self):
        card = json.loads(self.path.read_text())
        for state in ("pending", "claimed", "doing", "blocked", "done"):
            with self.subTest(state=state):
                candidate = {**card, "status": state}
                if state == "done":
                    candidate["acceptance"] = [PREDICATE]
                    candidate["evidence"] = [{"cmd": PREDICATE["cmd"], "exit": 0,
                                              "output_tail": "OK"}]
                self.path.write_text(json.dumps(candidate))
                before = self.path.read_bytes()
                result = self.reject()
                self.assertEqual(result.returncode, 1)
                self.assertIn("only review", result.stderr)
                self.assertEqual(self.path.read_bytes(), before)

    def test_wrong_owner_bad_session_and_bad_ids_preserve_card(self):
        before = self.path.read_bytes()
        for kwargs, message in (({"session": "二级-测试-01"}, "owner"),
                                ({"session": "invalid"}, "session"),
                                ({"task_id": "../escape"}, "task id"),
                                ({"task_id": "T-9999"}, "not found")):
            with self.subTest(kwargs=kwargs):
                result = self.reject(**kwargs)
                self.assertEqual(result.returncode, 1)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.path.read_bytes(), before)

    def test_concurrent_rejections_have_one_winner_and_matching_reason(self):
        processes = [subprocess.Popen(
            [sys.executable, "-B", str(CLI), "task", "reject", "T-0001",
             "--session", OWNER, "--reason", reason], cwd=self.root, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE) for reason in ("A", "B")]
        outputs = [p.communicate(timeout=10) for p in processes]
        self.assertEqual(sorted(p.returncode for p in processes), [0, 1], outputs)
        card = json.loads(self.path.read_text())
        self.assertEqual(card["status"], "doing")
        self.assertEqual(card["reason"], "A" if processes[0].returncode == 0 else "B")
