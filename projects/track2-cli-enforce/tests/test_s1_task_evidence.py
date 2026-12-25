import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
OWNER = "二级-开发-01"


class S1TaskEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        self.predicates = [{"cmd": "test", "expect_contains": "OK"},
                           {"cmd": "negative", "expect_exit": 2}]

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def create(self, predicates):
        args = ["task", "create", "T-0001", "S1 task", "--level", "2", "--domain", "开发",
                "--owner", OWNER, "--parent", "T-0000", "--auth", json.dumps(AUTH)]
        for predicate in predicates:
            args.extend(("--acceptance-predicate", json.dumps(predicate)))
        return self.cli(*args)

    def reviewed(self):
        result = self.create(self.predicates)
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ("claim", "start", "review"):
            result = self.cli("task", command, "T-0001", "--session", OWNER)
            self.assertEqual(result.returncode, 0, result.stderr)
        return self.root / ".agent/tasks/T-0001.json"

    def done(self, evidence):
        args = ["task", "done", "T-0001", "--session", OWNER]
        for item in evidence:
            args.extend(("--evidence", json.dumps(item)))
        return self.cli(*args)

    def test_cli_lifecycle_matches_s1_evidence_by_cmd(self):
        path = self.reviewed()
        evidence = [{"cmd": "negative", "exit": 2, "output_tail": ""},
                    {"cmd": "test", "exit": 0, "output_tail": "OK"}]
        result = self.done(evidence)
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads(path.read_text())
        self.assertEqual(card["status"], "done")
        self.assertEqual(card["acceptance"], self.predicates)
        self.assertEqual(card["evidence"], evidence)

    def test_invalid_predicate_never_creates_task(self):
        for predicate in ({"cmd": " "}, {"cmd": "test", "expect_exit": False}, "text"):
            with self.subTest(predicate=predicate):
                result = self.create([predicate])
                self.assertEqual(result.returncode, 1)
                self.assertFalse((self.root / ".agent/tasks/T-0001.json").exists())

    def test_failed_missing_duplicate_or_legacy_evidence_preserves_review(self):
        path = self.reviewed()
        before = path.read_bytes()
        first = {"cmd": "test", "exit": 0, "output_tail": "OK"}
        second = {"cmd": "negative", "exit": 2, "output_tail": ""}
        cases = ([first], [first, first], [first, {**second, "exit": 0}],
                 [{**first, "output_tail": "failed"}, second],
                 [{"acceptance": "test", "command": "test", "exit_code": 0, "result": "OK"}, second])
        for evidence in cases:
            with self.subTest(evidence=evidence):
                result = self.done(evidence)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertEqual(path.read_bytes(), before)
