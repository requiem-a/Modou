import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"


class EvidenceCheckTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        agentspec.init_project(self.root)
        command = "python3 -c \"from pathlib import Path; Path('unexpected-run').touch()\""
        self.evidence = [{"cmd": command, "exit": 0, "output_tail": "OK"},
                         {"cmd": "lint", "exit": 2, "output_tail": "已审"}]
        agentspec.create_task_card(self.root, {
            "id": "G-0001", "title": "验收预检目标", "level": 0, "domain": "开发",
            "owner": "主会话", "parent": None, "deps": [], "status": "pending",
            "created_at": "2026-12-20T10:00:00Z",
            "auth": {"mode": "off", "rule_id": "explicit", "approved_by": "主会话"},
            "acceptance": [{"cmd": command, "expect_contains": "OK"},
                           {"cmd": "lint", "expect_exit": 2, "expect_contains": "已审"}]})
        for transition in (agentspec.claim_task, agentspec.start_task, agentspec.review_task):
            transition(self.root, "G-0001", "主会话")

    def snapshot(self, root=None):
        root = self.root if root is None else root
        return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10)

    def check(self, evidence, code, message, *, task_id="G-0001", root=None, json_output=False):
        root = self.root if root is None else root
        before = self.snapshot(root)
        command = [sys.executable, "-B", str(CLI), "task", "evidence-check", task_id]
        if json_output:
            command.append("--json")
        for item in evidence:
            command.extend(("--evidence", item if isinstance(item, str) else json.dumps(item)))
        result = subprocess.run(command, cwd=root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn(message, result.stderr if code else result.stdout)
        self.assertEqual(result.stdout if code else result.stderr, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.snapshot(root), before)
        return result

    def test_candidate_evidence_matches_by_command_while_stopped_without_executing_or_completing(self):
        agentspec.set_project_stopped(self.root, True, "等待独立审查")
        self.check(list(reversed(self.evidence)), 0, "Evidence check passed (2 commands)")
        card = json.loads((self.root / ".agent/tasks/G-0001.json").read_text(encoding="utf-8"))
        self.assertEqual(card["status"], "review")
        self.assertNotIn("evidence", card)
        self.assertFalse((self.root / "unexpected-run").exists())

    def test_precheck_done_and_project_check_form_explicit_cli_completion_flow(self):
        def snapshot():
            return {p.relative_to(self.root): p.read_bytes()
                    for p in self.root.rglob("*") if p.is_file()}

        def complete(evidence, session="主会话"):
            command = [sys.executable, "-B", str(CLI), "task", "done", "G-0001",
                       "--session", session]
            for item in evidence:
                command.extend(("--evidence", json.dumps(item)))
            return subprocess.run(command, cwd=self.root, text=True, capture_output=True, timeout=10)

        card_path = self.root / ".agent/tasks/G-0001.json"
        board_path = self.root / ".agent/blackboard.jsonl"
        before = snapshot()
        history = board_path.read_bytes()
        evidence = list(reversed(self.evidence))
        result = self.check(evidence, 0, '"command_count"', json_output=True)
        self.assertEqual(json.loads(result.stdout), {"task_id": "G-0001", "command_count": 2})
        self.assertEqual(snapshot(), before)
        card = json.loads(card_path.read_text(encoding="utf-8"))
        self.assertEqual(card["status"], "review")
        self.assertNotIn("evidence", card)

        invalid = [{**self.evidence[0], "exit": 1}, self.evidence[1]]
        for candidate, session, reason in ((invalid, "主会话", "evidence does not satisfy"),
                                           (evidence, "一级-开发", "owner")):
            with self.subTest(session=session, reason=reason):
                rejected = complete(candidate, session)
                self.assertEqual(rejected.returncode, 1)
                self.assertIn(reason, rejected.stderr)
                self.assertEqual(rejected.stdout, "")
                self.assertNotIn("Traceback", rejected.stderr)
                self.assertEqual(snapshot(), before)

        completed = complete(evidence)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, "")
        self.assertIn("Completed .agent/tasks/G-0001.json", completed.stdout)
        card = json.loads(card_path.read_text(encoding="utf-8"))
        self.assertEqual(card["status"], "done")
        self.assertEqual(card["evidence"], evidence)
        self.assertTrue(board_path.read_bytes().startswith(history))
        events = [json.loads(line) for line in board_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([event["type"] for event in events], ["claim", "progress", "review", "done"])
        self.assertEqual(events[-1]["task"], "G-0001")
        after = snapshot()
        self.assertEqual({path.as_posix() for path in before.keys() | after.keys()
                          if before.get(path) != after.get(path)},
                         {".agent/tasks/G-0001.json", ".agent/blackboard.jsonl", ".agent/blackboard.head"})

        checked = subprocess.run([sys.executable, "-B", str(CLI), "check", "--json"],
                                 cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(checked.stderr, "")
        self.assertEqual(json.loads(checked.stdout), {
            "session_count": 0, "task_count": 1, "blackboard_event_count": 4})
        self.assertEqual(snapshot(), after)
        self.assertFalse((self.root / "unexpected-run").exists())

    def test_completion_rechecks_changed_predicates_after_successful_precheck(self):
        self.check(self.evidence, 0, '"command_count"', json_output=True)
        path = self.root / ".agent/tasks/G-0001.json"
        original = json.loads(path.read_text(encoding="utf-8"))
        options = [option for item in self.evidence for option in ("--evidence", json.dumps(item))]
        for update in ({"cmd": "lint-v2"}, {"expect_exit": 3}, {"expect_contains": "需要更新证据"}):
            with self.subTest(update=update):
                predicates = [dict(item) for item in original["acceptance"]]
                predicates[1].update(update)
                card = {**original, "acceptance": predicates}
                agentspec.validate_task_card(card)
                agentspec.atomic_write(path, json.dumps(card, ensure_ascii=False) + "\n")
                before = self.snapshot()

                result = self.cli("task", "done", "G-0001", "--session", "主会话", *options)

                self.assertEqual(result.returncode, 1)
                self.assertIn("evidence does not satisfy acceptance cmd: " + predicates[1]["cmd"],
                              result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.root / "unexpected-run").exists())

    def test_completion_rechecks_state_after_precheck_and_requires_resubmitted_review(self):
        self.check(self.evidence, 0, '"command_count"', json_output=True)
        rejected = self.cli("task", "reject", "G-0001", "--session", "主会话", "--reason", "补充审查")
        self.assertEqual(rejected.returncode, 0, rejected.stderr)
        path = self.root / ".agent/tasks/G-0001.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["status"], "doing")
        options = [option for item in self.evidence for option in ("--evidence", json.dumps(item))]
        before = self.snapshot()

        stale = self.cli("task", "done", "G-0001", "--session", "主会话", *options)

        self.assertEqual(stale.returncode, 1)
        self.assertIn("only review tasks can be completed", stale.stderr)
        self.assertEqual(stale.stdout, "")
        self.assertNotIn("Traceback", stale.stderr)
        self.assertEqual(self.snapshot(), before)
        resubmitted = self.cli("task", "review", "G-0001", "--session", "主会话")
        self.assertEqual(resubmitted.returncode, 0, resubmitted.stderr)
        self.check(self.evidence, 0, '"command_count"', json_output=True)
        completed = self.cli("task", "done", "G-0001", "--session", "主会话", *options)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        card = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(card["status"], "done")
        self.assertEqual(card["evidence"], self.evidence)
        before = self.snapshot()
        checked = self.cli("check", "--json")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(checked.stderr, "")
        self.assertEqual(json.loads(checked.stdout), {
            "session_count": 0, "task_count": 1, "blackboard_event_count": 6})
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.root / "unexpected-run").exists())

    @unittest.skipUnless(os.name == "posix", "requires POSIX nonblocking flock probe")
    def test_snapshot_and_evidence_validation_hold_one_lock_and_release_on_failure(self):
        probe = (
            "import fcntl, sys\n"
            "with open('.agent/.agentspec.lock', 'r+b') as stream:\n"
            "    try:\n"
            "        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
            "    except BlockingIOError:\n"
            "        sys.exit(3)\n")

        def assert_competing_lock(expected):
            result = subprocess.run([sys.executable, "-B", "-c", probe], cwd=self.root,
                                    text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertEqual((result.stdout, result.stderr), ("", ""))

        real_lock = agentspec.project_lock
        real_snapshot = agentspec.load_task_snapshot_locked
        real_board = agentspec.load_blackboard_locked
        real_validate = agentspec.validate_predicate_evidence
        cases = ((self.evidence, True),
                 ([{**self.evidence[0], "exit": 1}, self.evidence[1]], False))
        for evidence, valid in cases:
            with self.subTest(valid=valid):
                before_files = {p.relative_to(self.root): p.read_bytes()
                                for p in self.root.rglob("*") if p.is_file()}
                before_input = json.dumps(evidence, sort_keys=True)
                observed = []

                def observe(stage):
                    assert_competing_lock(3)
                    observed.append(stage)

                def read_snapshot(root):
                    observe("snapshot")
                    return real_snapshot(root)

                def read_board(root):
                    observe("blackboard")
                    return real_board(root)

                def validate(predicates, candidate):
                    observe("evidence")
                    self.assertIs(candidate, evidence)
                    return real_validate(predicates, candidate)

                with patch.object(agentspec, "project_lock", wraps=real_lock) as lock, \
                        patch.object(agentspec, "load_task_snapshot_locked", side_effect=read_snapshot) as snapshot, \
                        patch.object(agentspec, "load_blackboard_locked", side_effect=read_board) as board, \
                        patch.object(agentspec, "validate_predicate_evidence", side_effect=validate) as validator:
                    if valid:
                        self.assertEqual(agentspec.check_task_evidence(self.root, "G-0001", evidence), 2)
                    else:
                        with self.assertRaisesRegex(ValueError, "evidence does not satisfy"):
                            agentspec.check_task_evidence(self.root, "G-0001", evidence)
                    lock.assert_called_once_with(self.root / ".agent", create=False)
                    snapshot.assert_called_once_with(self.root)
                    board.assert_called_once_with(self.root)
                    validator.assert_called_once()
                self.assertEqual(observed, ["snapshot", "blackboard", "evidence"])
                assert_competing_lock(0)
                self.assertEqual(json.dumps(evidence, sort_keys=True), before_input)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before_files)

    def test_invalid_candidate_evidence_fails_without_writes(self):
        first, second = self.evidence
        cases = (([first], "evidence required for every acceptance cmd"),
                 ([{**first, "exit": 1}, second], "evidence does not satisfy"),
                 ([first, {**second, "output_tail": "FAILED"}], "evidence does not satisfy"),
                 ([{**first, "exit": True}, second], "invalid predicate evidence"),
                 ([first, first], "duplicate evidence cmd"),
                 ([first, {**second, "extra": True}], "invalid predicate evidence"),
                 ([first, '{"cmd":"lint","exit":2,"exit":2,"output_tail":"已审"}'],
                  "duplicate authorization field"),
                 (["{", second], "error:"))
        for json_output in (False, True):
            for evidence, message in cases:
                with self.subTest(json_output=json_output, message=message, evidence=evidence):
                    self.check(evidence, 1, message, json_output=json_output)
            self.check([], 2, "--evidence", json_output=json_output)

    def test_json_success_returns_task_and_integer_count_while_stopped(self):
        agentspec.set_project_stopped(self.root, True, "等待独立审查")
        result = self.check(list(reversed(self.evidence)), 0, '"command_count"', json_output=True)
        data = json.loads(result.stdout)
        self.assertEqual(data, {"task_id": "G-0001", "command_count": 2})
        self.assertIs(type(data["command_count"]), int)
        card = json.loads((self.root / ".agent/tasks/G-0001.json").read_text(encoding="utf-8"))
        self.assertEqual(card["status"], "review")
        self.assertNotIn("evidence", card)
        self.assertFalse((self.root / "unexpected-run").exists())

    def test_invalid_ids_missing_tasks_and_corrupt_history_fail_without_repair(self):
        for json_output in (False, True):
            self.check(self.evidence, 1, "task id", task_id="../G-0001", json_output=json_output)
            self.check(self.evidence, 1, "task not found", task_id="G-9999", json_output=json_output)
        (self.root / ".agent/blackboard.head").write_text("f" * 64 + "\n", encoding="utf-8")
        for json_output in (False, True):
            self.check(self.evidence, 1, "blackboard head does not match chain", json_output=json_output)

    def test_uninitialized_project_is_not_created(self):
        with tempfile.TemporaryDirectory(dir=self.root) as directory:
            root = Path(directory)
            for json_output in (False, True):
                self.check(self.evidence, 1, "cannot open project lock directory",
                           root=root, json_output=json_output)
            self.assertEqual(list(root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
