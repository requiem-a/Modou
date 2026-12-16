import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
OWNER = "二级-开发-01"


class TaskDoneTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "T-0001", "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER,
                          "--acceptance", "A", "--acceptance", "B")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.path = self.root / ".agent/tasks/T-0001.json"
        for command in ("claim", "start", "review"):
            result = self.cli("task", command, "T-0001", "--session", OWNER)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.evidence = [{"acceptance": criterion, "command": "python3 -m unittest",
                          "exit_code": 0, "result": "OK"} for criterion in ("A", "B")]

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, check=False, timeout=10)

    def args(self, evidence=None, session=OWNER, task_id="T-0001"):
        args = ["task", "done", task_id, "--session", session]
        for item in self.evidence if evidence is None else evidence:
            args.extend(("--evidence", json.dumps(item)))
        return args

    def test_complete_lifecycle_records_evidence_without_changing_other_fields(self):
        before = json.loads(self.path.read_text())
        result = self.cli(*self.args())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Completed .agent/tasks/T-0001.json")
        self.assertEqual(json.loads(self.path.read_text()),
                         {**before, "status": "done", "evidence": self.evidence})
        snapshot = self.path.read_bytes()
        self.assertEqual(self.cli(*self.args()).returncode, 1)
        self.assertEqual(self.path.read_bytes(), snapshot)

    def test_missing_incomplete_failed_or_mismatched_evidence_preserves_review(self):
        before = self.path.read_bytes()
        invalid = [[], [self.evidence[0]], [None, self.evidence[1]]]
        for field, value in (("exit_code", 1), ("exit_code", False),
                             ("command", " "), ("result", ""), ("acceptance", "C")):
            invalid.append([self.evidence[0], {**self.evidence[1], field: value}])
        for evidence in invalid:
            with self.subTest(evidence=evidence):
                result = self.cli(*self.args(evidence))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.path.read_bytes(), before)

    def test_malformed_and_duplicate_json_are_rejected(self):
        before = self.path.read_bytes()
        for raw in ("{broken", '{"exit_code":1,"exit_code":0}', "null"):
            result = self.cli("task", "done", "T-0001", "--session", OWNER, "--evidence", raw)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertEqual(self.path.read_bytes(), before)

    def test_owner_id_and_state_gates_preserve_task(self):
        before = self.path.read_bytes()
        for kwargs in ({"session": "一级-测试"}, {"session": "invalid"},
                       {"task_id": "../escape"}, {"task_id": "T-9999"}):
            result = self.cli(*self.args(**kwargs))
            self.assertEqual(result.returncode, 1)
            self.assertEqual(self.path.read_bytes(), before)
        for state in ("pending", "claimed", "doing", "blocked"):
            card = json.loads(before)
            card["status"] = state
            self.path.write_text(json.dumps(card))
            snapshot = self.path.read_bytes()
            result = self.cli(*self.args())
            self.assertEqual(result.returncode, 1)
            self.assertIn("only review", result.stderr)
            self.assertEqual(self.path.read_bytes(), snapshot)

    def test_concurrent_completion_has_single_winner(self):
        command = [sys.executable, "-B", str(CLI), *self.args()]
        processes = [subprocess.Popen(command, cwd=self.root, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                     for _ in range(2)]
        outputs = [p.communicate(timeout=10) for p in processes]
        self.assertEqual(sorted(p.returncode for p in processes), [0, 1], outputs)
        self.assertEqual(json.loads(self.path.read_text())["status"], "done")
