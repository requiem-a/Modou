from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit", "approved_by": "主会话"}
PREDICATE = {"cmd": "python3 -m unittest discover -s tests", "expect_contains": "OK"}


class ProgressReportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cli("init")

    def cli(self, *args):
        reports = self.root / ".agent/reports"
        before = {path.name: path.read_bytes() for path in reports.glob("*.json")}
        result = subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                                text=True, capture_output=True, timeout=10)
        if args == ("report",):
            after = {path.name: path.read_bytes() for path in reports.glob("*.json")}
            if result.returncode == 0:
                matching = [name for name, content in after.items()
                            if content == result.stdout.encode("utf-8")]
                self.assertTrue(matching, "successful report must persist identical stdout bytes")
                self.assertRegex(matching[0], r"^(?:[TG]-[0-9]{4}|project)-[0-9]{8}-[0-9]{6}\.json$")
            else:
                self.assertEqual(after, before)
        return result

    def snapshot(self):
        return {path.relative_to(self.root): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()
                and self.root / ".agent/reports" not in path.parents}

    def test_initialized_empty_project_reports_zeroes_and_persists_matching_json(self):
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["task_count"], 0)
        self.assertEqual(set(data["task_status_counts"].values()), {0})
        self.assertEqual(data["tasks"], [])
        self.assertEqual(data["blackboard_event_count"], 0)
        self.assertEqual(data["recent_events"], [])
        self.assertEqual(self.snapshot(), before)

    def test_report_counts_tasks_and_preserves_task_and_blackboard_state(self):
        result = self.cli("task", "create", "G-0001", "自动目标", "--level", "0",
                          "--domain", "开发", "--owner", "主会话", "--auth",
                          json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.cli("task", "claim", "G-0001", "--session", "主会话").returncode, 0)
        self.assertEqual(self.cli("task", "start", "G-0001", "--session", "主会话").returncode, 0)
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(report.stderr, "")
        data = json.loads(report.stdout)
        self.assertEqual((data["task_count"], data["task_status_counts"]["doing"]), (1, 1))
        self.assertEqual(data["tasks"][0]["title"], "自动目标")
        self.assertEqual(data["blackboard_event_count"], 2)
        self.assertEqual([event["type"] for event in data["recent_events"]],
                         ["claim", "progress"])
        self.assertEqual(self.snapshot(), before)

    def test_report_write_failure_returns_error_without_stdout_or_artifact(self):
        before = self.snapshot()
        out, err = StringIO(), StringIO()
        with patch.object(agentspec.Path, "cwd", return_value=self.root), \
                patch.object(agentspec, "atomic_write_at", side_effect=OSError("report disk full")), \
                redirect_stdout(out), redirect_stderr(err):
            result = agentspec.main(["report"])
        self.assertEqual(result, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("report disk full", err.getvalue())
        self.assertEqual(list((self.root / ".agent/reports").iterdir()), [])
        self.assertEqual(self.snapshot(), before)

    def test_stopped_project_reports_existing_work_without_releasing_stop(self):
        created = self.cli("task", "create", "G-0001", "暂停期间排查目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        for command in ("claim", "start"):
            result = self.cli("task", command, "G-0001", "--session", "主会话")
            self.assertEqual(result.returncode, 0, result.stderr)
        original = self.cli("report")
        self.assertEqual(original.returncode, 0, original.stderr)
        stopped = self.cli("automation", "stop", "--reason", "等待故障排查")
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        control = self.root / ".agent/control.json"
        self.assertEqual(json.loads(control.read_text(encoding="utf-8")),
                         {"stopped": True, "reason": "等待故障排查"})
        before = self.snapshot()

        denied = self.cli("task", "review", "G-0001", "--session", "主会话")
        self.assertEqual(denied.returncode, 1)
        self.assertIn("stopped", denied.stderr)
        self.assertEqual(denied.stdout, "")

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(report.stderr, "")
        data = json.loads(report.stdout)
        self.assertEqual(data, json.loads(original.stdout))
        self.assertEqual(data["task_status_counts"]["doing"], 1)
        self.assertEqual(data["blackboard_event_count"], 2)
        self.assertEqual(self.snapshot(), before)

    def test_report_does_not_publish_pending_claim_head_or_repair_task(self):
        created = self.cli("task", "create", "G-0001", "恢复检查目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        head = self.root / ".agent/blackboard.head"
        board = self.root / ".agent/blackboard.jsonl"
        original_head = head.read_bytes()
        with patch.object(agentspec, "atomic_write_at", side_effect=OSError("head publish failed")):
            with self.assertRaisesRegex(OSError, "head publish failed"):
                agentspec.claim_task(self.root, "G-0001", "主会话")
        history = board.read_bytes()
        self.assertTrue(history.endswith(b"\n"))
        self.assertEqual(json.loads(history)["type"], "claim")
        self.assertEqual(head.read_bytes(), original_head)
        card = self.root / ".agent/tasks/G-0001.json"
        self.assertEqual(json.loads(card.read_text(encoding="utf-8"))["status"], "pending")
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 1)
        self.assertEqual(report.stdout, "")
        self.assertIn("blackboard head does not match chain", report.stderr)
        self.assertNotIn("Traceback", report.stderr)
        self.assertEqual(self.snapshot(), before)

        recovered = self.cli("task", "claim", "G-0001", "--session", "主会话")
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(board.read_bytes(), history)
        before = self.snapshot()
        report = self.cli("report")
        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["task_status_counts"]["claimed"], 1)
        self.assertEqual(data["blackboard_event_count"], 1)
        self.assertEqual(self.snapshot(), before)

    def test_report_rejects_committed_claim_with_unwritten_card_until_explicit_retry(self):
        created = self.cli("task", "create", "G-0001", "卡片恢复检查目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        card = self.root / ".agent/tasks/G-0001.json"
        original_card = card.read_bytes()
        with patch.object(agentspec, "atomic_write", side_effect=OSError("task publish failed")):
            with self.assertRaisesRegex(OSError, "task publish failed"):
                agentspec.claim_task(self.root, "G-0001", "主会话")
        self.assertEqual(card.read_bytes(), original_card)
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        history, committed_head = board.read_bytes(), head.read_bytes()
        self.assertEqual(json.loads(history)["type"], "claim")
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 1)
        self.assertEqual(report.stdout, "")
        self.assertIn("task status does not match events: G-0001", report.stderr)
        self.assertNotIn("Traceback", report.stderr)
        self.assertEqual(self.snapshot(), before)

        recovered = self.cli("task", "claim", "G-0001", "--session", "主会话")
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(board.read_bytes(), history)
        self.assertEqual(head.read_bytes(), committed_head)
        before = self.snapshot()
        report = self.cli("report")
        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["task_status_counts"]["claimed"], 1)
        self.assertEqual(data["blackboard_event_count"], 1)
        self.assertEqual(self.snapshot(), before)

    def test_corrupt_blackboard_fails_without_repair_or_report_output(self):
        head = self.root / ".agent/blackboard.head"
        head.write_text("f" * 64 + "\n", encoding="utf-8")
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 1)
        self.assertEqual(report.stdout, "")
        self.assertIn("blackboard head does not match chain", report.stderr)
        self.assertNotIn("Traceback", report.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_task_status_history_mismatch_rejects_entire_report_without_writes(self):
        for task_id in ("G-0001", "G-0002"):
            agentspec.create_task_card(self.root, {
                "id": task_id, "title": "自动目标", "level": 0, "domain": "开发",
                "owner": "主会话", "parent": None, "deps": [], "status": "pending",
                "acceptance": [PREDICATE], "auth": AUTH,
                "created_at": "2026-12-20T10:00:00Z"})
        agentspec.claim_task(self.root, "G-0002", "主会话")
        agentspec.start_task(self.root, "G-0002", "主会话")
        valid = self.cli("report")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual([card["status"] for card in json.loads(valid.stdout)["tasks"]],
                         ["pending", "doing"])

        path = self.root / ".agent/tasks/G-0002.json"
        card = json.loads(path.read_text(encoding="utf-8"))
        card["status"] = "review"
        agentspec.validate_task_card(card)
        path.write_text(json.dumps(card, ensure_ascii=False) + "\n", encoding="utf-8")
        self.assertEqual(agentspec.check_blackboard(self.root), 2)
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 1)
        self.assertEqual(report.stdout, "")
        self.assertIn("task status does not match events: G-0002", report.stderr)
        self.assertNotIn("Traceback", report.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_completed_goal_report_requires_passing_evidence_without_writes(self):
        created = self.cli("task", "create", "G-0001", "自动交付目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        for command in ("claim", "start", "review"):
            result = self.cli("task", command, "G-0001", "--session", "主会话")
            self.assertEqual(result.returncode, 0, result.stderr)
        evidence = {"cmd": PREDICATE["cmd"], "exit": 0, "output_tail": "OK"}
        completed = self.cli("task", "done", "G-0001", "--session", "主会话",
                             "--evidence", json.dumps(evidence))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(report.stderr, "")
        data = json.loads(report.stdout)
        self.assertEqual((data["task_count"], data["task_status_counts"]["done"]), (1, 1))
        self.assertEqual(data["tasks"][0]["status"], "done")
        self.assertEqual(data["blackboard_event_count"], 4)
        self.assertEqual(data["recent_events"][-1]["type"], "done")
        self.assertEqual(self.snapshot(), before)

        path = self.root / ".agent/tasks/G-0001.json"
        card = json.loads(path.read_text(encoding="utf-8"))
        for invalid in ([], [{**evidence, "exit": 1}],
                        [{**evidence, "output_tail": "FAILED"}]):
            with self.subTest(evidence=invalid):
                path.write_text(json.dumps({**card, "evidence": invalid}, ensure_ascii=False)
                                + "\n", encoding="utf-8")
                before = self.snapshot()
                report = self.cli("report")
                self.assertEqual(report.returncode, 1)
                self.assertEqual(report.stdout, "")
                self.assertIn("evidence", report.stderr)
                self.assertNotIn("Traceback", report.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_report_counts_all_events_but_shows_only_the_latest_twenty(self):
        for count, first in ((21, 1), (25, 5)):
            with self.subTest(event_count=count):
                events = []
                previous = agentspec.GENESIS_HASH
                for index in range(count):
                    event = {"ts": f"2026-12-20T10:00:{index:02d}Z", "session": "主会话",
                             "type": "note", "task": None, "msg": f"note-{index}",
                             "prev_hash": previous}
                    event["hash"] = agentspec.blackboard_event_hash(event)
                    events.append(event)
                    previous = event["hash"]
                (self.root / ".agent/blackboard.jsonl").write_text(
                    "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
                    encoding="utf-8")
                (self.root / ".agent/blackboard.head").write_text(
                    previous + "\n", encoding="utf-8")
                before = self.snapshot()

                report = self.cli("report")

                self.assertEqual(report.returncode, 0, report.stderr)
                self.assertEqual(report.stderr, "")
                data = json.loads(report.stdout)
                self.assertEqual(data["blackboard_event_count"], count)
                self.assertEqual(len(data["recent_events"]), 20)
                self.assertEqual([event["msg"] for event in data["recent_events"]],
                                 [f"note-{index}" for index in range(first, count)])
                self.assertEqual(data["recent_events"][0]["ts"],
                                 f"2026-12-20T10:00:{first:02d}Z")
                self.assertEqual(data["recent_events"][-1]["ts"],
                                 f"2026-12-20T10:00:{count - 1:02d}Z")
                self.assertEqual(self.snapshot(), before)

    def test_invalid_task_event_outside_recent_window_rejects_entire_report(self):
        for task_id in (None, "T-0002"):
            with self.subTest(prefix_task=task_id):
                events = []
                previous = agentspec.GENESIS_HASH
                for index in range(21):
                    event = {"ts": f"2026-12-20T10:00:{index:02d}Z", "session": "主会话",
                             "type": "followup" if index == 0 else "note",
                             "task": task_id if index == 0 else None,
                             "msg": f"message-{index}", "prev_hash": previous}
                    event["hash"] = agentspec.blackboard_event_hash(event)
                    events.append(event)
                    previous = event["hash"]
                (self.root / ".agent/blackboard.jsonl").write_text(
                    "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
                    encoding="utf-8")
                (self.root / ".agent/blackboard.head").write_text(
                    previous + "\n", encoding="utf-8")
                self.assertEqual(agentspec.check_blackboard(self.root), 21)
                before = self.snapshot()

                report = self.cli("report")

                if task_id is None:
                    self.assertEqual(report.returncode, 0, report.stderr)
                    data = json.loads(report.stdout)
                    self.assertEqual(data["blackboard_event_count"], 21)
                    self.assertEqual([event["msg"] for event in data["recent_events"]],
                                     [f"message-{index}" for index in range(1, 21)])
                else:
                    self.assertEqual(report.returncode, 1)
                    self.assertEqual(report.stdout, "")
                    self.assertIn("event references missing task: T-0002", report.stderr)
                    self.assertNotIn("Traceback", report.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_report_includes_every_event_when_history_has_exactly_twenty(self):
        events = []
        previous = agentspec.GENESIS_HASH
        for index in range(20):
            event = {"ts": f"2026-12-20T10:00:{index:02d}Z", "session": "主会话",
                     "type": "note", "task": None, "msg": f"note-{index}",
                     "prev_hash": previous}
            event["hash"] = agentspec.blackboard_event_hash(event)
            events.append(event)
            previous = event["hash"]
        (self.root / ".agent/blackboard.jsonl").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8")
        (self.root / ".agent/blackboard.head").write_text(previous + "\n", encoding="utf-8")
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["blackboard_event_count"], 20)
        self.assertEqual(len(data["recent_events"]), 20)
        self.assertEqual(data["recent_events"][0]["msg"], "note-0")
        self.assertEqual(data["recent_events"][-1]["msg"], "note-19")
        self.assertEqual(self.snapshot(), before)

    def test_report_keeps_all_events_when_history_has_nineteen(self):
        events = []
        previous = agentspec.GENESIS_HASH
        for index in range(19):
            event = {"ts": f"2026-12-20T10:00:{index:02d}Z", "session": "主会话",
                     "type": "note", "task": None, "msg": f"note-{index}",
                     "prev_hash": previous}
            event["hash"] = agentspec.blackboard_event_hash(event)
            events.append(event)
            previous = event["hash"]
        (self.root / ".agent/blackboard.jsonl").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8")
        (self.root / ".agent/blackboard.head").write_text(previous + "\n", encoding="utf-8")
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["blackboard_event_count"], 19)
        self.assertEqual(len(data["recent_events"]), 19)
        self.assertEqual(data["recent_events"][0]["msg"], "note-0")
        self.assertEqual(data["recent_events"][-1]["msg"], "note-18")
        self.assertEqual(self.snapshot(), before)

    def test_report_rejects_valid_evidence_that_disagrees_with_done_event_hash(self):
        created = self.cli("task", "create", "G-0001", "自动交付目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        for command in ("claim", "start", "review"):
            result = self.cli("task", command, "G-0001", "--session", "主会话")
            self.assertEqual(result.returncode, 0, result.stderr)
        evidence = {"cmd": PREDICATE["cmd"], "exit": 0, "output_tail": "OK"}
        completed = self.cli("task", "done", "G-0001", "--session", "主会话",
                             "--evidence", json.dumps(evidence))
        self.assertEqual(completed.returncode, 0, completed.stderr)

        path = self.root / ".agent/tasks/G-0001.json"
        card = json.loads(path.read_text(encoding="utf-8"))
        changed = [{**evidence, "output_tail": "OK, but different"}]
        agentspec.validate_task_card({**card, "evidence": changed})
        path.write_text(json.dumps({**card, "evidence": changed}, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 1)
        self.assertEqual(report.stdout, "")
        self.assertIn("completed event conflicts with task: G-0001", report.stderr)
        self.assertNotIn("Traceback", report.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_task_scoped_followup_message_is_preserved_in_report(self):
        created = self.cli("task", "create", "G-0001", "跟进目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        message = "请回到二级会话继续处理阻塞项。"
        event = {"ts": "2026-12-20T10:00:00Z", "session": "主会话",
                 "type": "followup", "task": "G-0001", "msg": message,
                 "prev_hash": agentspec.GENESIS_HASH}
        event["hash"] = agentspec.blackboard_event_hash(event)
        (self.root / ".agent/blackboard.jsonl").write_text(
            json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")
        (self.root / ".agent/blackboard.head").write_text(event["hash"] + "\n", encoding="utf-8")
        self.assertEqual(agentspec.check_blackboard(self.root), 1)
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["recent_events"][0], {
            "ts": event["ts"], "session": "主会话", "type": "followup",
            "task": "G-0001", "msg": message})
        self.assertEqual(self.snapshot(), before)

    def test_global_note_and_followup_without_task_are_in_report(self):
        events = []
        previous = agentspec.GENESIS_HASH
        for second, event_type, message in (
                (0, "note", "流水线已启动"), (1, "followup", "继续观察全局队列")):
            event = {"ts": f"2026-12-20T10:00:0{second}Z", "session": "主会话",
                     "type": event_type, "task": None, "msg": message,
                     "prev_hash": previous}
            event["hash"] = agentspec.blackboard_event_hash(event)
            events.append(event)
            previous = event["hash"]
        (self.root / ".agent/blackboard.jsonl").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8")
        (self.root / ".agent/blackboard.head").write_text(previous + "\n", encoding="utf-8")
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["blackboard_event_count"], 2)
        self.assertEqual([(event["type"], event["task"], event["msg"])
                          for event in data["recent_events"]],
                         [("note", None, "流水线已启动"),
                          ("followup", None, "继续观察全局队列")])
        self.assertEqual(self.snapshot(), before)

    def test_global_trigger_and_assess_events_keep_order_and_messages(self):
        events = []
        previous = agentspec.GENESIS_HASH
        for second, event_type, message in (
                (0, "trigger", "issue:42"), (1, "assess", "observe/reject")):
            event = {"ts": f"2026-12-20T10:00:0{second}Z", "session": "主会话",
                     "type": event_type, "task": None, "msg": message,
                     "prev_hash": previous}
            event["hash"] = agentspec.blackboard_event_hash(event)
            events.append(event)
            previous = event["hash"]
        (self.root / ".agent/blackboard.jsonl").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8")
        (self.root / ".agent/blackboard.head").write_text(previous + "\n", encoding="utf-8")
        self.assertEqual(agentspec.check_blackboard(self.root), 2)
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual(data["blackboard_event_count"], 2)
        self.assertEqual([(event["type"], event["msg"])
                          for event in data["recent_events"]],
                         [("trigger", "issue:42"), ("assess", "observe/reject")])
        self.assertEqual(self.snapshot(), before)

    def test_global_and_task_scoped_deliver_events_are_reported(self):
        created = self.cli("task", "create", "G-0001", "交付目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        events = []
        previous = agentspec.GENESIS_HASH
        for second, task_id, message in ((0, None, "全局交付摘要"),
                                         (1, "G-0001", "任务产物已发布")):
            event = {"ts": f"2026-12-20T10:00:0{second}Z", "session": "主会话",
                     "type": "deliver", "task": task_id, "msg": message,
                     "prev_hash": previous}
            event["hash"] = agentspec.blackboard_event_hash(event)
            events.append(event)
            previous = event["hash"]
        (self.root / ".agent/blackboard.jsonl").write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8")
        (self.root / ".agent/blackboard.head").write_text(previous + "\n", encoding="utf-8")
        self.assertEqual(agentspec.check_blackboard(self.root), 2)
        before = self.snapshot()

        report = self.cli("report")

        self.assertEqual(report.returncode, 0, report.stderr)
        data = json.loads(report.stdout)
        self.assertEqual([(event["task"], event["msg"])
                          for event in data["recent_events"]],
                         [(None, "全局交付摘要"), ("G-0001", "任务产物已发布")])
        self.assertEqual(self.snapshot(), before)

    def test_invalid_deliver_task_reference_or_owner_rejects_report(self):
        created = self.cli("task", "create", "G-0001", "交付目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        cases = (("T-0002", "主会话", "event references missing task: T-0002"),
                 ("G-0001", "二级-开发-01", "event session does not own task: G-0001"))
        for task_id, session, message in cases:
            with self.subTest(task=task_id, session=session):
                event = {"ts": "2026-12-20T10:00:00Z", "session": session,
                         "type": "deliver", "task": task_id, "msg": "交付产物",
                         "prev_hash": agentspec.GENESIS_HASH}
                event["hash"] = agentspec.blackboard_event_hash(event)
                (self.root / ".agent/blackboard.jsonl").write_text(
                    json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")
                (self.root / ".agent/blackboard.head").write_text(
                    event["hash"] + "\n", encoding="utf-8")
                self.assertEqual(agentspec.check_blackboard(self.root), 1)
                before = self.snapshot()

                report = self.cli("report")

                self.assertEqual(report.returncode, 1)
                self.assertEqual(report.stdout, "")
                self.assertIn(message, report.stderr)
                self.assertNotIn("Traceback", report.stderr)
                self.assertEqual(self.snapshot(), before)

    def test_invalid_followup_task_reference_or_owner_rejects_report(self):
        created = self.cli("task", "create", "G-0001", "跟进目标", "--level", "0",
                           "--domain", "开发", "--owner", "主会话", "--auth",
                           json.dumps(AUTH), "--acceptance-predicate", json.dumps(PREDICATE))
        self.assertEqual(created.returncode, 0, created.stderr)
        cases = (("T-0002", "主会话", "event references missing task: T-0002"),
                 ("G-0001", "一级-开发", "event session does not own task: G-0001"))
        for task_id, session, message in cases:
            with self.subTest(task=task_id, session=session):
                event = {"ts": "2026-12-20T10:00:00Z", "session": session,
                         "type": "followup", "task": task_id, "msg": "继续跟进",
                         "prev_hash": agentspec.GENESIS_HASH}
                event["hash"] = agentspec.blackboard_event_hash(event)
                (self.root / ".agent/blackboard.jsonl").write_text(
                    json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")
                (self.root / ".agent/blackboard.head").write_text(
                    event["hash"] + "\n", encoding="utf-8")
                self.assertEqual(agentspec.check_blackboard(self.root), 1)
                before = self.snapshot()

                report = self.cli("report")

                self.assertEqual(report.returncode, 1)
                self.assertEqual(report.stdout, "")
                self.assertIn(message, report.stderr)
                self.assertNotIn("Traceback", report.stderr)
                self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
