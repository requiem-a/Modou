from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agentspec


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        agentspec.init_project(self.root)
        agentspec.create_task_card(self.root, {
            "id": "G-0001", "title": "自动化收口", "level": 0, "domain": "开发",
            "owner": "主会话", "parent": None, "deps": [], "status": "pending",
            "acceptance": [{"cmd": "python3 -m unittest"}],
            "auth": {"mode": "off", "rule_id": "explicit", "approved_by": "主会话"},
            "created_at": datetime.now(timezone.utc).isoformat()})
        agentspec.claim_task(self.root, "G-0001", "主会话")
        agentspec.start_task(self.root, "G-0001", "主会话")

    def events(self):
        return [json.loads(line) for line in
                (self.root / ".agent/blackboard.jsonl").read_text().splitlines()]

    def append(self, kind, message):
        with agentspec.project_lock(self.root / ".agent", create=False):
            events, head = agentspec.load_blackboard_locked(self.root)
            event = {"ts": datetime.now(timezone.utc).isoformat(), "session": "主会话",
                     "task": "G-0001", "type": kind, "msg": json.dumps(message), "prev_hash": head}
            event["hash"] = agentspec.blackboard_event_hash(event)
            agentspec.append_blackboard_locked(self.root, event, events, head, agentspec.BUILTIN_DOMAINS)

    def test_stalled_diagnosis_is_recorded_in_note_and_persisted_report(self):
        card = self.root / ".agent/tasks/G-0001.json"
        before = card.read_bytes()
        now = datetime.now(timezone.utc) + timedelta(seconds=301)
        content = agentspec.run_watchdog(self.root, now=now)
        finding = json.loads(self.events()[-1]["msg"])
        self.assertEqual(finding, {"kind": "watchdog", "decision": "stalled", "session": "主会话",
                                  "task": "G-0001", "reason": "no progress for at least 300 seconds",
                                  "ts": now.isoformat()})
        self.assertEqual(json.loads(json.loads(content)["recent_events"][-1]["msg"]), finding)
        report = next((self.root / ".agent/reports").glob("G-0001-*.json"))
        self.assertEqual(report.read_text(), content)
        self.assertEqual(card.read_bytes(), before)
        self.assertEqual(agentspec.check_blackboard(self.root), 3)

    def test_repeated_failures_record_diagnosis_and_success_resets_counter(self):
        self.append("test", {"exit_code": 1})
        self.append("note", {"kind": "error", "code": "gateway", "message": "故障", "retryable": True})
        agentspec.run_watchdog(self.root, failure_limit=2)
        self.assertEqual(json.loads(self.events()[-1]["msg"])["decision"], "repeated_failure")
        self.append("test", {"exit_code": 0})
        before = self.events()
        agentspec.run_watchdog(self.root, failure_limit=2)
        self.assertEqual(self.events(), before)

    def test_invalid_threshold_cli_fails_without_report_or_board_write(self):
        before = self.events()
        out, err = StringIO(), StringIO()
        with patch.object(agentspec.Path, "cwd", return_value=self.root), \
                redirect_stdout(out), redirect_stderr(err):
            result = agentspec.main(["watchdog", "--failure-limit", "0"])
        self.assertEqual(result, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("positive integers", err.getvalue())
        self.assertEqual(self.events(), before)
        self.assertEqual(list((self.root / ".agent/reports").iterdir()), [])

    def test_invalid_watchdog_note_fields_are_rejected_before_append(self):
        before = self.events()
        with self.assertRaisesRegex(ValueError, "watchdog note"):
            self.append("note", {"kind": "watchdog", "decision": "dispatch", "reason": "timeout"})
        self.assertEqual(self.events(), before)
