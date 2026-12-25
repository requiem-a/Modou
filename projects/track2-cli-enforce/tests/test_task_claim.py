import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
PREDICATE = {"cmd": "python3 -m unittest", "expect_contains": "OK"}


class TaskClaimTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.run_cli("init")

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(CLI), *args],
                              cwd=self.root, text=True, capture_output=True,
                              check=False, timeout=10)

    def create(self, task_id, *, deps=(), owner="二级-开发-01"):
        args = ["task", "create", task_id, "任务 " + task_id, "--level", "2",
                "--domain", "开发", "--owner", owner, "--parent", "T-0000", "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE)]
        for dep in deps:
            args.extend(("--dep", dep))
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.root / ".agent/tasks" / (task_id + ".json")
        return path, json.loads(path.read_text(encoding="utf-8"))

    def claim(self, task_id="T-0001", session="二级-开发-01"):
        return self.run_cli("task", "claim", task_id, "--session", session)

    def test_owned_pending_task_with_no_dependencies_is_claimed(self):
        path, _ = self.create("T-0001")
        result = self.claim()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(path.read_text())["status"], "claimed")

    def test_missing_or_incomplete_dependency_blocks_claim(self):
        for index, state in enumerate(("missing", "pending", "claimed", "doing", "review", "blocked"), 1):
            with self.subTest(state=state):
                task_id = "T-%04d" % (index * 10)
                dep_id = "T-%04d" % (index * 10 + 1)
                if state == "missing":
                    _, target = self.create(task_id, deps=(dep_id,))
                else:
                    dep_path, dep = self.create(dep_id)
                    dep["status"] = state
                    dep_path.write_text(json.dumps(dep), encoding="utf-8")
                    _, target = self.create(task_id, deps=(dep_id,))
                result = self.claim(task_id)
                self.assertEqual(result.returncode, 1)
                self.assertIn("dependency", result.stderr)
                self.assertEqual(target["status"], "pending")
                target_path = self.root / ".agent/tasks" / (task_id + ".json")
                self.assertEqual(json.loads(target_path.read_text())["status"], "pending")

    def test_done_dependency_allows_claim(self):
        dep_path, dep = self.create("T-0002")
        dep["status"] = "done"
        dep["acceptance"] = [{"cmd": "python3 -m unittest", "expect_contains": "OK"}]
        dep["evidence"] = [{"cmd": "python3 -m unittest", "exit": 0, "output_tail": "OK"}]
        dep_path.write_text(json.dumps(dep), encoding="utf-8")
        target_path, _ = self.create("T-0001", deps=("T-0002",))
        result = self.claim()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(target_path.read_text())["status"], "claimed")

    def test_corrupt_blackboard_blocks_claim_without_writes(self):
        self.create("T-0001")
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        for raw, digest in (("{broken}\n", "0" * 64),
                            ("", "f" * 64), ("", "invalid")):
            with self.subTest(raw=raw, digest=digest):
                board.write_text(raw)
                head.write_text(digest + "\n")
                before = {p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}
                result = self.claim()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

    def test_valid_registration_history_allows_claim_and_appends_event(self):
        self.create("T-0001")
        result = self.run_cli("session", "register", "主会话",
                              "--goal", "自动化闭环", "--dir", ".")
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = [self.root / ".agent" / name
                 for name in ("blackboard.jsonl", "blackboard.head")]
        before = [p.read_bytes() for p in paths]
        result = self.claim()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((paths[0].read_bytes()).startswith(before[0]))
        events, head = agentspec.load_blackboard_locked(self.root)
        self.assertEqual([event["type"] for event in events], ["register", "claim"])
        self.assertEqual(events[-1]["task"], "T-0001")
        self.assertEqual(paths[1].read_text().strip(), head)

    def test_task_write_failure_replays_claim_event_without_duplicate(self):
        path, _ = self.create("T-0001")
        with patch("agentspec.atomic_write", side_effect=OSError("task publish failed")):
            with self.assertRaisesRegex(OSError, "task publish failed"):
                agentspec.claim_task(self.root, "T-0001", "二级-开发-01")
        self.assertEqual(json.loads(path.read_text())["status"], "pending")
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        agentspec.claim_task(self.root, "T-0001", "二级-开发-01")
        self.assertEqual(json.loads(path.read_text())["status"], "claimed")
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual([(event["type"], event["task"]) for event in events],
                         [("claim", "T-0001")])

    def test_claim_head_failure_recovers_single_event_on_retry(self):
        self.create("T-0001")
        write = agentspec.atomic_write_at

        def fail_head(directory_fd, filename, content):
            if filename == "blackboard.head":
                raise OSError("head publish failed")
            return write(directory_fd, filename, content)

        with patch("agentspec.atomic_write_at", side_effect=fail_head):
            with self.assertRaisesRegex(OSError, "head publish failed"):
                agentspec.claim_task(self.root, "T-0001", "二级-开发-01")
        self.assertEqual(json.loads((self.root / ".agent/tasks/T-0001.json").read_text())["status"],
                         "pending")
        agentspec.claim_task(self.root, "T-0001", "二级-开发-01")
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual(len(events), 1)

    def test_wrong_owner_invalid_session_and_nonpending_state_are_rejected(self):
        path, card = self.create("T-0001")
        for session in ("一级-开发", "二级-测试-01", "not-a-session"):
            with self.subTest(session=session):
                result = self.claim(session=session)
                self.assertEqual(result.returncode, 1)
                self.assertIn("session" if session == "not-a-session" else "owner",
                              result.stderr)
                self.assertEqual(json.loads(path.read_text())["status"], "pending")
        card["status"] = "doing"
        path.write_text(json.dumps(card), encoding="utf-8")
        result = self.claim()
        self.assertEqual(result.returncode, 1)
        self.assertIn("pending", result.stderr)

    def test_concurrent_claim_has_single_winner(self):
        self.create("T-0001")
        command = [sys.executable, "-B", str(CLI), "task", "claim", "T-0001",
                   "--session", "二级-开发-01"]
        processes = [subprocess.Popen(command, cwd=self.root, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                     for _ in range(2)]
        outputs = [process.communicate(timeout=10) for process in processes]
        self.assertEqual(sorted(process.returncode for process in processes), [0, 1], outputs)
        self.assertEqual(json.loads((self.root / ".agent/tasks/T-0001.json").read_text())["status"],
                         "claimed")


if __name__ == "__main__":
    unittest.main()
