import io
import json
import errno
from datetime import datetime, timedelta, timezone
from copy import deepcopy
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from blackboard import BlackboardError, append_event, read_events
from examples.verification_flow import run_example, verify_delivery_audit
from gate import check_verification
from metrics import export_report
from watchdog import observe_blackboard


class IntegrationExampleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_real_test_review_observation_and_report_flow(self):
        result = run_example(self.root / "accepted")
        self.assertTrue(result["verification"]["passed"])
        self.assertTrue(result["audit"]["passed"])
        self.assertEqual(result["observation"]["event_count"], 3)
        self.assertEqual(result["observation"]["decisions"], [])
        artifact = Path.cwd() / result["artifact"]["path"]
        self.assertIn("100.0%", artifact.read_text(encoding="utf-8"))
        events = read_events(self.root / "accepted" / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events],
                         ["claim", "test", "review", "note", "note"])
        self.assertEqual(len(events), result["observation"]["event_count"] + 2)
        self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
        delivery_note, audit_note = (json.loads(event["msg"]) for event in events[-2:])
        self.assertEqual(delivery_note["artifact"], result["artifact"])
        self.assertEqual(audit_note["source"], "track4-example")
        self.assertEqual(audit_note["artifact"], result["artifact"])
        self.assertEqual(audit_note["delivery_audit"], result["audit"])
        latest_events = read_events(self.root / "accepted" / "blackboard.jsonl")
        latest_audit_note = json.loads(latest_events[-1]["msg"])
        retry = verify_delivery_audit(
            latest_events, result["artifact"], provenance="track4-example")
        self.assertEqual(retry, {"passed": True, "reasons": []})
        self.assertEqual(latest_audit_note["delivery_audit"], result["audit"])
        self.assertEqual(len(latest_events), result["observation"]["event_count"] + 2)
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_delivery_audit_failure_is_returned_with_blackboard_evidence(self):
        real_audit = verify_delivery_audit
        original_reports = []

        def audit_after_artifact_change(events, artifact, *, provenance):
            report = Path.cwd() / artifact["path"]

            def corrupt_after_events():
                yield from events
                original = report.read_bytes()
                self.assertIn(b"100.0%", original)
                changed = original.replace(b"100.0%", b"000.0%", 1)
                original_reports.append(original)
                report.write_bytes(changed)

            return real_audit(corrupt_after_events(), artifact, provenance=provenance)

        directory = self.root / "audit-failed"
        with patch("examples.verification_flow.verify_delivery_audit",
                   side_effect=audit_after_artifact_change):
            result = run_example(directory)

        self.assertTrue(result["verification"]["passed"])
        self.assertEqual(result["audit"], {
            "passed": False, "reasons": ["invalid artifact"]})
        self.assertIsNotNone(result["artifact"])
        report = directory / "report.html"
        self.assertTrue(report.is_file())
        self.assertIn(b"000.0%", report.read_bytes())
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events],
                         ["claim", "test", "review", "note", "note"])
        self.assertEqual(result["observation"]["event_count"], 3)
        self.assertEqual(len(events), result["observation"]["event_count"] + 2)
        self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
        delivery_note, audit_note = (json.loads(event["msg"]) for event in events[-2:])
        self.assertEqual(delivery_note["artifact"], result["artifact"])
        self.assertEqual(delivery_note["source"], "track4-example")
        self.assertEqual(audit_note["artifact"], result["artifact"])
        self.assertEqual(audit_note["source"], "track4-example")
        self.assertEqual(audit_note["delivery_audit"], result["audit"])
        self.assertEqual(json.loads(json.dumps(result)), result)
        persisted_board = (directory / "blackboard.jsonl").read_bytes()
        report.write_bytes(original_reports[0])
        retry = verify_delivery_audit(
            read_events(directory / "blackboard.jsonl"), result["artifact"],
            provenance="track4-example")
        self.assertEqual(retry, {"passed": True, "reasons": []})
        self.assertEqual((directory / "blackboard.jsonl").read_bytes(), persisted_board)
        self.assertEqual(json.loads(read_events(directory / "blackboard.jsonl")[-1]["msg"])
                         ["delivery_audit"], result["audit"])

        recovered = real_audit(
            read_events(directory / "blackboard.jsonl"), result["artifact"],
            provenance="track4-example")
        append_event(directory / "blackboard.jsonl", {
            "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
            "task": "T-0001", "type": "note", "msg": json.dumps({
                "source": "track4-example", "artifact": result["artifact"],
                "delivery_audit": recovered})})
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual(recovered, {"passed": True, "reasons": []})
        self.assertEqual(json.loads(events[-2]["msg"])["delivery_audit"], result["audit"])
        self.assertEqual(json.loads(events[-1]["msg"])["delivery_audit"], recovered)
        self.assertEqual(len(events), result["observation"]["event_count"] + 3)
        self.assertEqual(report.read_bytes(), original_reports[0])

    def test_pre_audit_history_read_failure_preserves_delivery_evidence(self):
        real_open = Path.open
        for fault, error, message in (
                ("permission", PermissionError, "pre-audit history reload denied"),
                ("incomplete", BlackboardError, "incomplete line")):
            with self.subTest(fault=fault):
                directory = self.root / ("pre-audit-reload-" + fault)
                board = directory / "blackboard.jsonl"
                delivered, injected, incomplete_streams = [], [], []

                def record_delivery(path, event, **kwargs):
                    stored = append_event(path, event, **kwargs)
                    if event["type"] == "note":
                        delivered.append(json.loads(event["msg"]))
                    return stored

                def fail_after_delivery(path, mode="r", *args, **kwargs):
                    if path == board and mode == "rb" and delivered:
                        injected.append(True)
                        if fault == "permission":
                            raise PermissionError(message)
                        with real_open(path, "rb") as stream:
                            incomplete = io.BytesIO(stream.read()[:-1])
                        incomplete_streams.append(incomplete)
                        return incomplete
                    return real_open(path, mode, *args, **kwargs)

                with patch("examples.verification_flow.append_event",
                           side_effect=record_delivery), patch.object(
                        Path, "open", autospec=True, side_effect=fail_after_delivery), patch(
                        "examples.verification_flow.verify_delivery_audit") as audit:
                    with self.assertRaisesRegex(error, message):
                        run_example(directory)
                    audit.assert_not_called()
                self.assertEqual(injected, [True])
                self.assertEqual(len(incomplete_streams), int(fault == "incomplete"))
                self.assertTrue(all(stream.closed for stream in incomplete_streams))
                events = read_events(board)
                self.assertEqual([event["type"] for event in events],
                                 ["claim", "test", "review", "note"])
                self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
                self.assertTrue(json.loads(events[2]["msg"])["approved"])
                delivery_note = json.loads(events[-1]["msg"])
                self.assertEqual(delivered, [delivery_note])
                self.assertNotIn("delivery_audit", delivery_note)
                report = directory / "report.html"
                content, history = report.read_bytes(), board.read_bytes()
                self.assertEqual(delivery_note["artifact"]["path"],
                                 report.relative_to(Path.cwd()).as_posix())
                self.assertEqual(delivery_note["artifact"]["bytes_written"], len(content))
                with patch("examples.verification_flow.subprocess.run") as command:
                    changed = b"X" + content[1:]
                    report.write_bytes(changed)
                    rejected = verify_delivery_audit(
                        read_events(board), delivery_note["artifact"],
                        provenance=delivery_note["source"])
                    self.assertEqual(rejected, {"passed": False, "reasons": [
                        "invalid artifact", "invalid note artifact"]})
                    self.assertEqual((board.read_bytes(), report.read_bytes()), (history, changed))
                    rejected_note = dict(delivery_note, delivery_audit=rejected)
                    append_event(board, {
                        "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                        "task": "T-0001", "type": "note", "msg": json.dumps(rejected_note)})
                    rejected_events = read_events(board)
                    self.assertEqual(rejected_events[:-1], events)
                    self.assertEqual(json.loads(rejected_events[-1]["msg"]), rejected_note)
                    self.assertTrue(board.read_bytes().startswith(history))
                    rejected_history = board.read_bytes()
                    report.write_bytes(content)
                    recovered = verify_delivery_audit(
                        read_events(board), delivery_note["artifact"],
                        provenance=delivery_note["source"])
                    self.assertEqual(recovered, {"passed": True, "reasons": []})
                    self.assertEqual((board.read_bytes(), report.read_bytes()),
                                     (rejected_history, content))
                    followup = dict(delivery_note, delivery_audit=recovered)
                    append_event(board, {
                        "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                        "task": "T-0001", "type": "note", "msg": json.dumps(followup)})
                    command.assert_not_called()
                recovered_events = read_events(board)
                self.assertEqual(recovered_events[:-1], rejected_events)
                self.assertEqual(json.loads(recovered_events[-2]["msg"]), rejected_note)
                self.assertEqual(json.loads(recovered_events[-1]["msg"]), followup)
                delivery_event = events[-1]
                identity = (delivery_event["task"], delivery_event["session"])
                self.assertEqual(
                    [(event["task"], event["session"]) for event in recovered_events[-3:]],
                    [identity] * 3)
                self.assertTrue(board.read_bytes().startswith(rejected_history))
                self.assertEqual(report.read_bytes(), content)

    def test_delivery_note_write_failure_preserves_evidence_without_starting_audit(self):
        attempted = []

        def fail_delivery_note(board, event, **kwargs):
            if event["type"] == "note":
                attempted.append(json.loads(event["msg"]))
                raise PermissionError("delivery note write denied")
            return append_event(board, event, **kwargs)

        directory = self.root / "delivery-note-write-failed"
        with patch("examples.verification_flow.append_event",
                   side_effect=fail_delivery_note), patch(
                "examples.verification_flow.verify_delivery_audit") as audit:
            with self.assertRaisesRegex(PermissionError, "delivery note write denied"):
                run_example(directory)
            audit.assert_not_called()
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events],
                         ["claim", "test", "review"])
        self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
        self.assertTrue(json.loads(events[2]["msg"])["approved"])
        self.assertEqual(len(attempted), 1)
        self.assertNotIn("delivery_audit", attempted[0])
        self.assertEqual(attempted[0]["source"], "track4-example")
        report = directory / "report.html"
        content = report.read_bytes()
        self.assertTrue(content.startswith(b"<!doctype html>"))
        self.assertTrue(content.endswith(b"</body></html>"))
        self.assertEqual(attempted[0]["artifact"], {
            "path": report.relative_to(Path.cwd()).as_posix(),
            "format": "html", "bytes_written": len(content)})

        board = directory / "blackboard.jsonl"
        prior_history = board.read_bytes()
        with patch("examples.verification_flow.subprocess.run") as command:
            missing = verify_delivery_audit(
                read_events(board), attempted[0]["artifact"],
                provenance=attempted[0]["source"])
            self.assertEqual(missing, {
                "passed": False, "reasons": ["missing delivery note"]})
            self.assertEqual(board.read_bytes(), prior_history)
            delivery_event = {
                "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                "task": "T-0001", "type": "note", "msg": json.dumps(attempted[0])}
            real_open = Path.open

            def deny_retry_append(path, mode="r", *args, **kwargs):
                if path == board and mode == "ab":
                    raise PermissionError("delivery retry append denied")
                return real_open(path, mode, *args, **kwargs)

            with patch.object(Path, "open", autospec=True, side_effect=deny_retry_append):
                with self.assertRaisesRegex(PermissionError, "delivery retry append denied"):
                    append_event(board, delivery_event)
            self.assertEqual(board.read_bytes(), prior_history)
            self.assertEqual(read_events(board), events)
            self.assertEqual(report.read_bytes(), content)
            self.assertEqual(verify_delivery_audit(
                read_events(board), attempted[0]["artifact"],
                provenance=attempted[0]["source"]), missing)
            append_event(board, delivery_event)
            recovered = verify_delivery_audit(
                read_events(board), attempted[0]["artifact"],
                provenance=attempted[0]["source"])
            self.assertEqual(recovered, {"passed": True, "reasons": []})
            followup = dict(attempted[0], delivery_audit=recovered)
            append_event(board, {
                "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                "task": "T-0001", "type": "note", "msg": json.dumps(followup)})
            command.assert_not_called()
        recovered_events = read_events(board)
        self.assertEqual(recovered_events[:-2], events)
        self.assertEqual([event["type"] for event in recovered_events[-2:]], ["note", "note"])
        self.assertEqual(json.loads(recovered_events[-2]["msg"]), attempted[0])
        self.assertEqual(json.loads(recovered_events[-1]["msg"]), followup)
        self.assertTrue(board.read_bytes().startswith(prior_history))
        self.assertEqual(report.read_bytes(), content)

    def test_committed_delivery_note_is_not_duplicated_after_confirmation_failure(self):
        def lose_delivery_confirmation(board, event, **kwargs):
            stored = append_event(board, event, **kwargs)
            if event["type"] == "note":
                raise OSError("delivery confirmation lost")
            return stored

        directory = self.root / "delivery-confirmation-lost"
        with patch("examples.verification_flow.append_event",
                   side_effect=lose_delivery_confirmation), patch(
                "examples.verification_flow.verify_delivery_audit") as audit:
            with self.assertRaisesRegex(OSError, "delivery confirmation lost"):
                run_example(directory)
            audit.assert_not_called()
        board, report = directory / "blackboard.jsonl", directory / "report.html"
        events = read_events(board)
        self.assertEqual([event["type"] for event in events],
                         ["claim", "test", "review", "note"])
        prior_history, prior_report = board.read_bytes(), report.read_bytes()
        delivery_note = json.loads(events[-1]["msg"])
        self.assertNotIn("delivery_audit", delivery_note)
        with patch("examples.verification_flow.subprocess.run") as command:
            recovered = verify_delivery_audit(
                read_events(board), delivery_note["artifact"],
                provenance=delivery_note["source"])
            self.assertEqual(recovered, {"passed": True, "reasons": []})
            followup = dict(delivery_note, delivery_audit=recovered)
            append_event(board, {
                "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                "task": "T-0001", "type": "note", "msg": json.dumps(followup)})
            command.assert_not_called()
        recovered_events = read_events(board)
        self.assertEqual(recovered_events[:-1], events)
        self.assertEqual(json.loads(recovered_events[-1]["msg"]), followup)
        self.assertTrue(board.read_bytes().startswith(prior_history))
        self.assertEqual(report.read_bytes(), prior_report)

    def test_committed_audit_note_is_readable_after_confirmation_failure(self):
        def lose_audit_confirmation(board, event, **kwargs):
            stored = append_event(board, event, **kwargs)
            if event["type"] == "note" and "delivery_audit" in json.loads(event["msg"]):
                raise OSError("audit confirmation lost")
            return stored

        directory = self.root / "audit-confirmation-lost"
        with patch("examples.verification_flow.append_event",
                   side_effect=lose_audit_confirmation):
            with self.assertRaisesRegex(OSError, "audit confirmation lost"):
                run_example(directory)
        board, report = directory / "blackboard.jsonl", directory / "report.html"
        events = read_events(board)
        self.assertEqual([event["type"] for event in events],
                         ["claim", "test", "review", "note", "note"])
        prior_history, prior_report = board.read_bytes(), report.read_bytes()
        delivery_note, audit_note = (json.loads(event["msg"]) for event in events[-2:])
        self.assertNotIn("delivery_audit", delivery_note)
        self.assertEqual(audit_note["artifact"], delivery_note["artifact"])
        self.assertEqual(audit_note["source"], delivery_note["source"])
        self.assertEqual(audit_note["delivery_audit"], {"passed": True, "reasons": []})
        real_open = Path.open

        def deny_history_reload(path, mode="r", *args, **kwargs):
            if path == board and mode == "rb":
                raise PermissionError("blackboard reload denied")
            return real_open(path, mode, *args, **kwargs)

        with patch("examples.verification_flow.subprocess.run") as command:
            with patch.object(Path, "open", autospec=True, side_effect=deny_history_reload):
                with self.assertRaisesRegex(PermissionError, "blackboard reload denied"):
                    verify_delivery_audit(
                        read_events(board), audit_note["artifact"],
                        provenance=audit_note["source"])
            incomplete_history = io.BytesIO(prior_history[:-1])

            def read_incomplete_history(path, mode="r", *args, **kwargs):
                if path == board and mode == "rb":
                    return incomplete_history
                return real_open(path, mode, *args, **kwargs)

            with patch.object(Path, "open", autospec=True,
                              side_effect=read_incomplete_history):
                with self.assertRaisesRegex(BlackboardError, "incomplete line"):
                    verify_delivery_audit(
                        read_events(board), audit_note["artifact"],
                        provenance=audit_note["source"])
            self.assertTrue(incomplete_history.closed)
            self.assertEqual(board.read_bytes(), prior_history)
            self.assertEqual(report.read_bytes(), prior_report)
            recovered = verify_delivery_audit(
                read_events(board), audit_note["artifact"], provenance=audit_note["source"])
            self.assertEqual(recovered, audit_note["delivery_audit"])
            command.assert_not_called()
        self.assertEqual(read_events(board), events)
        self.assertEqual(board.read_bytes(), prior_history)
        self.assertEqual(report.read_bytes(), prior_report)

        changed = b"X" + prior_report[1:]
        report.write_bytes(changed)
        with patch("examples.verification_flow.subprocess.run") as command:
            rejected = verify_delivery_audit(
                read_events(board), audit_note["artifact"], provenance=audit_note["source"])
            self.assertEqual(rejected, {"passed": False, "reasons": [
                "invalid artifact", "invalid note artifact", "invalid note artifact"]})
            followup = dict(delivery_note, delivery_audit=rejected)
            append_event(board, {
                "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                "task": "T-0001", "type": "note", "msg": json.dumps(followup)})
            command.assert_not_called()
        rejected_events = read_events(board)
        self.assertEqual(rejected_events[:-1], events)
        self.assertEqual(json.loads(rejected_events[-2]["msg"]), audit_note)
        self.assertEqual(json.loads(rejected_events[-1]["msg"]), followup)
        self.assertTrue(board.read_bytes().startswith(prior_history))
        self.assertEqual(report.read_bytes(), changed)

    def test_audit_result_write_failure_is_not_returned_as_complete_success(self):
        def fail_audit_note(board, event, **kwargs):
            payload = json.loads(event["msg"])
            if event["type"] == "note" and "delivery_audit" in payload:
                raise PermissionError("audit result write denied")
            return append_event(board, event, **kwargs)

        directory = self.root / "audit-note-write-failed"
        with patch("examples.verification_flow.append_event", side_effect=fail_audit_note):
            with self.assertRaisesRegex(PermissionError, "audit result write denied"):
                run_example(directory)
        report = directory / "report.html"
        self.assertTrue(report.is_file())
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events],
                         ["claim", "test", "review", "note"])
        self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
        delivery_note = json.loads(events[-1]["msg"])
        self.assertEqual(delivery_note["source"], "track4-example")
        self.assertEqual(delivery_note["artifact"]["path"],
                         report.relative_to(Path.cwd()).as_posix())
        self.assertNotIn("delivery_audit", delivery_note)

        board = directory / "blackboard.jsonl"
        prior_history, prior_report = board.read_bytes(), report.read_bytes()
        with patch("examples.verification_flow.subprocess.run") as command:
            recovered = verify_delivery_audit(
                read_events(board), delivery_note["artifact"],
                provenance=delivery_note["source"])
            self.assertEqual(recovered, {"passed": True, "reasons": []})
            followup = dict(delivery_note, delivery_audit=recovered)
            append_event(board, {
                "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                "task": "T-0001", "type": "note", "msg": json.dumps(followup)})
            command.assert_not_called()
        recovered_events = read_events(board)
        self.assertEqual(recovered_events[:-1], events)
        self.assertEqual(json.loads(recovered_events[-1]["msg"]), followup)
        self.assertTrue(board.read_bytes().startswith(prior_history))
        self.assertEqual(report.read_bytes(), prior_report)

    def test_write_failure_recovery_persists_current_artifact_rejection(self):
        attempted = []

        def fail_audit_note(board, event, **kwargs):
            payload = json.loads(event["msg"])
            if event["type"] == "note" and "delivery_audit" in payload:
                attempted.append(payload["delivery_audit"])
                raise PermissionError("audit result write denied")
            return append_event(board, event, **kwargs)

        directory = self.root / "changed-before-followup"
        with patch("examples.verification_flow.append_event", side_effect=fail_audit_note):
            with self.assertRaises(PermissionError):
                run_example(directory)
        self.assertEqual(attempted, [{"passed": True, "reasons": []}])
        board, report = directory / "blackboard.jsonl", directory / "report.html"
        prior_history = board.read_bytes()
        prior_events = read_events(board)
        delivery_note = json.loads(prior_events[-1]["msg"])
        original = report.read_bytes()
        changed = b"X" + original[1:]
        report.write_bytes(changed)
        with patch("examples.verification_flow.subprocess.run") as command:
            rejected = verify_delivery_audit(
                read_events(board), delivery_note["artifact"],
                provenance=delivery_note["source"])
            self.assertEqual(rejected, {"passed": False, "reasons": [
                "invalid artifact", "invalid note artifact"]})
            followup = dict(delivery_note, delivery_audit=rejected)
            append_event(board, {
                "ts": datetime.now(timezone.utc).isoformat(), "session": "二级-开发-01",
                "task": "T-0001", "type": "note", "msg": json.dumps(followup)})
            command.assert_not_called()
        persisted = read_events(board)
        self.assertEqual(persisted[:-1], prior_events)
        self.assertEqual(json.loads(persisted[-1]["msg"]), followup)
        self.assertTrue(board.read_bytes().startswith(prior_history))
        self.assertEqual(report.read_bytes(), changed)

    def test_audit_note_serialization_failure_leaves_prior_evidence_readable(self):
        real_dumps = json.dumps

        def fail_audit_serialization(payload, *args, **kwargs):
            if isinstance(payload, dict) and "delivery_audit" in payload:
                raise TypeError("audit note serialization failed")
            return real_dumps(payload, *args, **kwargs)

        directory = self.root / "audit-note-serialization-failed"
        with patch("examples.verification_flow.json.dumps",
                   side_effect=fail_audit_serialization):
            with self.assertRaisesRegex(TypeError, "audit note serialization failed"):
                run_example(directory)
        report = directory / "report.html"
        self.assertTrue(report.is_file())
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events],
                         ["claim", "test", "review", "note"])
        self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
        delivery_note = json.loads(events[-1]["msg"])
        self.assertEqual(delivery_note["artifact"]["path"],
                         report.relative_to(Path.cwd()).as_posix())
        self.assertNotIn("delivery_audit", delivery_note)
        board = directory / "blackboard.jsonl"
        preserved = (board.read_bytes(), report.read_bytes())
        with patch("examples.verification_flow.subprocess.run") as command, patch(
                "examples.verification_flow.append_event") as append:
            with self.assertRaises(FileExistsError):
                run_example(directory)
            command.assert_not_called()
            append.assert_not_called()
        self.assertEqual((board.read_bytes(), report.read_bytes()), preserved)
        self.assertEqual(read_events(board), events)

        fresh_directory = self.root / "fresh-after-serialization-failure"
        fresh = run_example(fresh_directory)
        self.assertTrue(fresh["verification"]["passed"])
        self.assertEqual(fresh["audit"], {"passed": True, "reasons": []})
        fresh_events = read_events(fresh_directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in fresh_events],
                         ["claim", "test", "review", "note", "note"])
        self.assertEqual(json.loads(fresh_events[1]["msg"])["exit"], 0)
        self.assertEqual(Path.cwd() / fresh["artifact"]["path"],
                         fresh_directory / "report.html")
        fresh_note = json.loads(fresh_events[-1]["msg"])
        self.assertEqual(fresh_note["artifact"], fresh["artifact"])
        self.assertEqual(fresh_note["delivery_audit"], fresh["audit"])
        self.assertEqual((board.read_bytes(), report.read_bytes()), preserved)
        self.assertEqual(read_events(board), events)

    def test_test_evidence_write_failure_stops_review_and_delivery(self):
        real_run = subprocess.run
        for exit_code in (0, 7):
            with self.subTest(exit_code=exit_code):
                attempted, completed_commands = [], []

                def run_command(argv, **kwargs):
                    argv[-1] = f"print('execution-finished'); raise SystemExit({exit_code})"
                    completed = real_run(argv, **kwargs)
                    completed_commands.append(completed)
                    return completed

                def fail_test_write(board, event, **kwargs):
                    attempted.append(deepcopy(event))
                    if event["type"] == "test":
                        raise PermissionError("test evidence write denied")
                    return append_event(board, event, **kwargs)

                directory = self.root / f"test-write-failed-{exit_code}"
                with patch("examples.verification_flow.subprocess.run",
                           side_effect=run_command) as command, patch(
                        "examples.verification_flow.append_event", side_effect=fail_test_write), patch(
                        "examples.verification_flow.check_verification") as verification, patch(
                        "examples.verification_flow.observe_blackboard") as observation, patch(
                        "examples.verification_flow.export_report") as export, patch(
                        "examples.verification_flow.verify_delivery_audit") as audit:
                    with self.assertRaisesRegex(PermissionError, "test evidence write denied"):
                        run_example(directory)
                    command.assert_called_once()
                    verification.assert_not_called()
                    observation.assert_not_called()
                    export.assert_not_called()
                    audit.assert_not_called()
                self.assertEqual(len(completed_commands), 1)
                completed = completed_commands[0]
                self.assertEqual(completed.returncode, exit_code)
                self.assertEqual([event["type"] for event in attempted], ["claim", "test"])
                self.assertEqual(json.loads(attempted[-1]["msg"]), {
                    "cmd": shlex.join(completed.args), "exit": exit_code,
                    "output_tail": "execution-finished\n"})
                events = read_events(directory / "blackboard.jsonl")
                self.assertEqual([event["type"] for event in events], ["claim"])
                self.assertEqual(json.loads(events[0]["msg"]), {"source": "track4-example"})
                self.assertFalse((directory / "report.html").exists())

    def test_observation_read_failure_preserves_verified_evidence_and_stops_delivery(self):
        real_open, real_run = Path.open, subprocess.run
        for approved, fault in ((True, "permission"), (False, "permission"),
                                (True, "incomplete"), (False, "incomplete")):
            with self.subTest(approved=approved, fault=fault):
                directory = self.root / f"observation-read-failed-{approved}-{fault}"
                board = directory / "blackboard.jsonl"
                verdicts, verified_history, injected, fault_streams = [], [], [], []
                error = PermissionError if fault == "permission" else BlackboardError
                message = ("watchdog observation denied" if fault == "permission"
                           else "incomplete line")

                def capture_verification(*args, **kwargs):
                    verdict = check_verification(*args, **kwargs)
                    with real_open(board, "rb") as stream:
                        verified_history.append(stream.read())
                    verdicts.append(verdict)
                    return verdict

                def fail_observation_read(path, mode="r", *args, **kwargs):
                    if path == board and mode == "rb" and verdicts:
                        injected.append(True)
                        if fault == "permission":
                            raise PermissionError(message)
                        incomplete = io.BytesIO(verified_history[0][:-1])
                        fault_streams.append(incomplete)
                        return incomplete
                    return real_open(path, mode, *args, **kwargs)

                with patch("examples.verification_flow.subprocess.run", wraps=real_run) as command, patch(
                        "examples.verification_flow.check_verification",
                        side_effect=capture_verification) as verification, patch(
                        "watchdog.read_events", wraps=read_events) as observed_read, patch.object(
                        Path, "open", autospec=True, side_effect=fail_observation_read), patch(
                        "examples.verification_flow.export_report") as export, patch(
                        "examples.verification_flow.verify_delivery_audit") as audit:
                    with self.assertRaisesRegex(error, message):
                        run_example(directory, approved=approved)
                    command.assert_called_once()
                    verification.assert_called_once()
                    observed_read.assert_called_once_with(board, lock_timeout=None)
                    export.assert_not_called()
                    audit.assert_not_called()

                self.assertEqual(injected, [True])
                self.assertEqual(len(fault_streams), 0 if fault == "permission" else 1)
                self.assertTrue(all(stream.closed for stream in fault_streams))
                self.assertEqual(len(verdicts), 1)
                self.assertEqual(verdicts[0]["passed"], approved)
                self.assertEqual([reason["code"] for reason in verdicts[0]["reasons"]],
                                 [] if approved else ["missing_review_failure_evidence"])
                events = read_events(board)
                self.assertEqual([event["type"] for event in events], ["claim", "test", "review"])
                self.assertEqual(events, verification.call_args.args[3])
                self.assertEqual([event["session"] for event in events],
                                 ["二级-开发-01", "二级-开发-01", "一级-审查"])
                self.assertTrue(all(event["task"] == "T-0001" for event in events))
                self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
                self.assertEqual(json.loads(events[2]["msg"]), {"approved": approved})
                self.assertEqual(verified_history, [board.read_bytes()])
                self.assertFalse((directory / "report.html").exists())

                evidence = [json.loads(events[1]["msg"])]
                predicates = [{"cmd": evidence[0]["cmd"], "expect_exit": 0,
                               "expect_contains": ""}]
                before_recovery = deepcopy((predicates, evidence, events, board.read_bytes()))
                last_activity = datetime.fromisoformat(events[0]["ts"])
                delayed_now = datetime.fromisoformat(events[-1]["ts"]) + timedelta(seconds=301)
                with patch("examples.verification_flow.subprocess.run") as rerun:
                    recovered_verdict = check_verification(
                        "T-0001", predicates, evidence, events, owner="二级-开发-01",
                        review_approved=lambda event: json.loads(event["msg"])["approved"])
                    recovered_observation = observe_blackboard(
                        board, now=datetime.now(timezone.utc), timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    delayed_observation = observe_blackboard(
                        board, now=delayed_now, timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    rerun.assert_not_called()
                self.assertEqual(recovered_verdict, verdicts[0])
                self.assertEqual(recovered_observation["event_count"], 3)
                self.assertEqual(recovered_observation["decisions"], [])
                self.assertEqual(delayed_observation["observed_at"], delayed_now.isoformat())
                self.assertEqual(delayed_observation["event_count"], 3)
                self.assertEqual(delayed_observation["decisions"], [{
                    "session": "二级-开发-01", "task": "T-0001", "reason": "no_progress",
                    "last_activity_at": last_activity.isoformat(),
                    "idle_seconds": (delayed_now - last_activity).total_seconds()}])
                self.assertEqual((predicates, evidence, events, board.read_bytes()),
                                 before_recovery)
                self.assertEqual(read_events(board), events)
                self.assertFalse((directory / "report.html").exists())

                progress_at = delayed_now - timedelta(seconds=1)
                progress = append_event(board, {
                    "ts": progress_at.isoformat(), "session": "二级-开发-01",
                    "task": "T-0001", "type": "progress", "msg": "恢复跟进"})
                progress_events, progress_history = read_events(board), board.read_bytes()
                self.assertEqual(progress_events, events + [progress])
                self.assertTrue(progress_history.startswith(before_recovery[3]))
                threshold_at = progress_at + timedelta(seconds=300)
                exceeded_at = threshold_at + timedelta(microseconds=1)
                with patch("examples.verification_flow.subprocess.run") as rerun:
                    refreshed = observe_blackboard(
                        board, now=delayed_now, timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    at_threshold = observe_blackboard(
                        board, now=threshold_at, timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    exceeded = observe_blackboard(
                        board, now=exceeded_at, timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    restalled = observe_blackboard(
                        board, now=progress_at + timedelta(seconds=301), timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    rerun.assert_not_called()
                self.assertEqual(refreshed["observed_at"], delayed_now.isoformat())
                self.assertEqual(refreshed["event_count"], 4)
                self.assertEqual(refreshed["decisions"], [])
                self.assertEqual(at_threshold["observed_at"], threshold_at.isoformat())
                self.assertEqual(at_threshold["event_count"], 4)
                self.assertEqual(at_threshold["decisions"], [])
                self.assertEqual(exceeded["observed_at"], exceeded_at.isoformat())
                self.assertEqual(exceeded["event_count"], 4)
                self.assertEqual(exceeded["decisions"], [{
                    "session": "二级-开发-01", "task": "T-0001", "reason": "no_progress",
                    "last_activity_at": progress_at.isoformat(), "idle_seconds": 300.000001}])
                self.assertEqual(restalled["event_count"], 4)
                self.assertEqual(restalled["decisions"], [{
                    "session": "二级-开发-01", "task": "T-0001", "reason": "no_progress",
                    "last_activity_at": progress_at.isoformat(), "idle_seconds": 301.0}])
                self.assertEqual(read_events(board), progress_events)
                self.assertEqual(board.read_bytes(), progress_history)
                self.assertFalse((directory / "report.html").exists())

                note_at = progress_at + timedelta(seconds=301)
                note = append_event(board, {
                    "ts": note_at.isoformat(), "session": "二级-开发-01",
                    "task": "T-0001", "type": "note", "msg": "停滞告警已记录"})
                noted_events, noted_history = read_events(board), board.read_bytes()
                self.assertEqual(noted_events, progress_events + [note])
                self.assertTrue(noted_history.startswith(progress_history))
                with patch("examples.verification_flow.subprocess.run") as rerun:
                    noted_observation = observe_blackboard(
                        board, now=note_at, timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    rerun.assert_not_called()
                self.assertEqual(noted_observation["observed_at"], note_at.isoformat())
                self.assertEqual(noted_observation["event_count"], 5)
                self.assertEqual(noted_observation["decisions"], restalled["decisions"])
                self.assertEqual(read_events(board), noted_events)
                self.assertEqual(board.read_bytes(), noted_history)
                self.assertFalse((directory / "report.html").exists())

                done_at = note_at
                unrelated_events, unrelated_history = noted_events, noted_history
                for kind, session, task in (
                        ("progress", "二级-开发-02", "T-0001"),
                        ("progress", "二级-开发-01", "T-0002"),
                        ("done", "二级-开发-02", "T-0001"),
                        ("done", "二级-开发-01", "T-0002")):
                    with self.subTest(event_type=kind, session=session, task=task):
                        unrelated_event = append_event(board, {
                            "ts": done_at.isoformat(), "session": session, "task": task,
                            "type": kind, "msg": "其他会话或任务跟进"})
                        unrelated_events = unrelated_events + [unrelated_event]
                        stored = board.read_bytes()
                        self.assertTrue(stored.startswith(unrelated_history))
                        unrelated_history = stored
                        with patch("examples.verification_flow.subprocess.run") as rerun:
                            still_stalled = observe_blackboard(
                                board, now=done_at, timeout_seconds=300,
                                exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                            rerun.assert_not_called()
                        self.assertEqual(still_stalled["observed_at"], done_at.isoformat())
                        self.assertEqual(still_stalled["event_count"], len(unrelated_events))
                        self.assertEqual(still_stalled["decisions"], restalled["decisions"])
                        self.assertEqual(read_events(board), unrelated_events)
                        self.assertEqual(board.read_bytes(), unrelated_history)
                        if kind == "progress" and task == "T-0002":
                            multiple_at = done_at + timedelta(seconds=301)
                            with patch("examples.verification_flow.subprocess.run") as rerun:
                                multiple = observe_blackboard(
                                    board, now=multiple_at, timeout_seconds=300,
                                    exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                                rerun.assert_not_called()
                            self.assertEqual(multiple["observed_at"], multiple_at.isoformat())
                            self.assertEqual(multiple["event_count"], 7)
                            self.assertCountEqual(multiple["decisions"], [
                                {"session": active_session, "task": active_task,
                                 "reason": "no_progress", "last_activity_at": activity.isoformat(),
                                 "idle_seconds": idle}
                                for active_session, active_task, activity, idle in (
                                    ("二级-开发-01", "T-0001", progress_at, 602.0),
                                    ("二级-开发-02", "T-0001", done_at, 301.0),
                                    ("二级-开发-01", "T-0002", done_at, 301.0))])
                            self.assertEqual(multiple["attention"], {
                                "unique_decisions": 3, "no_progress_decisions": 3,
                                "escalation_decisions": 0, "by_session": {
                                    "二级-开发-01": {"unique_decisions": 2,
                                                 "no_progress_decisions": 2,
                                                 "escalation_decisions": 0},
                                    "二级-开发-02": {"unique_decisions": 1,
                                                 "no_progress_decisions": 1,
                                                 "escalation_decisions": 0}}})
                            self.assertEqual(read_events(board), unrelated_events)
                            self.assertEqual(board.read_bytes(), unrelated_history)
                            self.assertFalse((directory / "report.html").exists())
                        elif kind == "done":
                            partial_at = done_at + timedelta(seconds=301)
                            with patch("examples.verification_flow.subprocess.run") as rerun:
                                partial = observe_blackboard(
                                    board, now=partial_at, timeout_seconds=300,
                                    exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                                rerun.assert_not_called()
                            remaining = [{
                                "session": "二级-开发-01", "task": "T-0001",
                                "reason": "no_progress", "last_activity_at": progress_at.isoformat(),
                                "idle_seconds": 602.0}]
                            if task == "T-0001":
                                remaining.append({
                                    "session": "二级-开发-01", "task": "T-0002",
                                    "reason": "no_progress", "last_activity_at": done_at.isoformat(),
                                    "idle_seconds": 301.0})
                            self.assertEqual(partial["observed_at"], partial_at.isoformat())
                            self.assertEqual(partial["event_count"], len(unrelated_events))
                            self.assertCountEqual(partial["decisions"], remaining)
                            remaining_counts = {
                                "unique_decisions": len(remaining),
                                "no_progress_decisions": len(remaining), "escalation_decisions": 0}
                            self.assertEqual(partial["attention"], dict(
                                remaining_counts, by_session={"二级-开发-01": remaining_counts}))
                            self.assertEqual(read_events(board), unrelated_events)
                            self.assertEqual(board.read_bytes(), unrelated_history)
                            self.assertFalse((directory / "report.html").exists())
                reclaim_at = done_at + timedelta(seconds=301)
                reclaim = append_event(board, {
                    "ts": reclaim_at.isoformat(), "session": "二级-开发-02",
                    "task": "T-0001", "type": "claim", "msg": "完成后重新认领"})
                reclaimed_events, reclaimed_history = read_events(board), board.read_bytes()
                self.assertEqual(reclaimed_events, unrelated_events + [reclaim])
                self.assertTrue(reclaimed_history.startswith(unrelated_history))
                with patch("examples.verification_flow.subprocess.run") as rerun:
                    for elapsed in (0, 300, 301):
                        observed_at = reclaim_at + timedelta(seconds=elapsed)
                        reopened = observe_blackboard(
                            board, now=observed_at, timeout_seconds=300,
                            exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                        expected = [{
                            "session": "二级-开发-01", "task": "T-0001", "reason": "no_progress",
                            "last_activity_at": progress_at.isoformat(),
                            "idle_seconds": 602.0 + elapsed}]
                        if elapsed == 301:
                            expected.append({
                                "session": "二级-开发-02", "task": "T-0001",
                                "reason": "no_progress", "last_activity_at": reclaim_at.isoformat(),
                                "idle_seconds": 301.0})
                        self.assertEqual(reopened["observed_at"], observed_at.isoformat())
                        self.assertEqual(reopened["event_count"], 10)
                        self.assertCountEqual(reopened["decisions"], expected)
                        attention = {
                            "unique_decisions": len(expected),
                            "no_progress_decisions": len(expected),
                            "escalation_decisions": 0,
                            "by_session": {"二级-开发-01": {
                                "unique_decisions": 1, "no_progress_decisions": 1,
                                "escalation_decisions": 0}}}
                        if elapsed == 301:
                            attention["by_session"]["二级-开发-02"] = {
                                "unique_decisions": 1, "no_progress_decisions": 1,
                                "escalation_decisions": 0}
                        self.assertEqual(reopened["attention"], attention)
                    rerun.assert_not_called()
                self.assertEqual(read_events(board), reclaimed_events)
                self.assertEqual(board.read_bytes(), reclaimed_history)
                self.assertFalse((directory / "report.html").exists())

                done_at = reclaim_at + timedelta(seconds=301)
                reclosed = append_event(board, {
                    "ts": done_at.isoformat(), "session": "二级-开发-02",
                    "task": "T-0001", "type": "done", "msg": "重新认领后完成"})
                unrelated_events = reclaimed_events + [reclosed]
                unrelated_history = board.read_bytes()
                self.assertEqual(read_events(board), unrelated_events)
                self.assertTrue(unrelated_history.startswith(reclaimed_history))
                with patch("examples.verification_flow.subprocess.run") as rerun:
                    reclosed_observation = observe_blackboard(
                        board, now=done_at, timeout_seconds=300,
                        exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                    rerun.assert_not_called()
                self.assertEqual(reclosed_observation["observed_at"], done_at.isoformat())
                self.assertEqual(reclosed_observation["event_count"], 11)
                self.assertEqual(reclosed_observation["decisions"], [{
                    "session": "二级-开发-01", "task": "T-0001", "reason": "no_progress",
                    "last_activity_at": progress_at.isoformat(), "idle_seconds": 903.0}])
                self.assertEqual(reclosed_observation["attention"], {
                    "unique_decisions": 1, "no_progress_decisions": 1,
                    "escalation_decisions": 0, "by_session": {"二级-开发-01": {
                        "unique_decisions": 1, "no_progress_decisions": 1,
                        "escalation_decisions": 0}}})
                self.assertEqual(read_events(board), unrelated_events)
                self.assertEqual(board.read_bytes(), unrelated_history)
                done = append_event(board, {
                    "ts": done_at.isoformat(), "session": "二级-开发-01",
                    "task": "T-0001", "type": "done", "msg": "恢复跟进完成"})
                done_events, done_history = read_events(board), board.read_bytes()
                self.assertEqual(done_events, unrelated_events + [done])
                self.assertTrue(done_history.startswith(unrelated_history))
                with patch("examples.verification_flow.subprocess.run") as rerun:
                    for observed_at in (done_at, done_at + timedelta(seconds=301)):
                        completed = observe_blackboard(
                            board, now=observed_at, timeout_seconds=300,
                            exit_code_of=lambda event: json.loads(event["msg"])["exit"])
                        self.assertEqual(completed["observed_at"], observed_at.isoformat())
                        self.assertEqual(completed["event_count"], 12)
                        self.assertEqual(completed["decisions"], [])
                        self.assertEqual(completed["attention"], {
                            "unique_decisions": 0, "no_progress_decisions": 0,
                            "escalation_decisions": 0, "by_session": {}})
                    rerun.assert_not_called()
                self.assertEqual(read_events(board), done_events)
                self.assertEqual(board.read_bytes(), done_history)
                self.assertFalse((directory / "report.html").exists())

    def test_pre_verification_reload_failure_preserves_review_evidence(self):
        real_open, real_run = Path.open, subprocess.run
        for approved, fault in ((True, "permission"), (False, "permission"),
                                (True, "incomplete"), (False, "incomplete")):
            with self.subTest(approved=approved, fault=fault):
                directory = self.root / f"pre-verification-reload-{approved}-{fault}"
                board = directory / "blackboard.jsonl"
                reviewed, committed_history, injected, fault_streams = [], [], [], []
                error = PermissionError if fault == "permission" else BlackboardError
                message = ("pre-verification reload denied" if fault == "permission"
                           else "incomplete line")

                def record_review(path, event, **kwargs):
                    stored = append_event(path, event, **kwargs)
                    if event["type"] == "review":
                        with real_open(path, "rb") as stream:
                            committed_history.append(stream.read())
                        reviewed.append(stored)
                    return stored

                def deny_after_review(path, mode="r", *args, **kwargs):
                    if path == board and mode == "rb" and reviewed:
                        injected.append(True)
                        if fault == "permission":
                            raise PermissionError(message)
                        incomplete = io.BytesIO(committed_history[0][:-1])
                        fault_streams.append(incomplete)
                        return incomplete
                    return real_open(path, mode, *args, **kwargs)

                with patch("examples.verification_flow.subprocess.run", wraps=real_run) as command, patch(
                        "examples.verification_flow.append_event", side_effect=record_review), patch.object(
                        Path, "open", autospec=True, side_effect=deny_after_review), patch(
                        "examples.verification_flow.check_verification") as verification, patch(
                        "examples.verification_flow.observe_blackboard") as observation, patch(
                        "examples.verification_flow.export_report") as export, patch(
                        "examples.verification_flow.verify_delivery_audit") as audit:
                    with self.assertRaisesRegex(error, message):
                        run_example(directory, approved=approved)
                    command.assert_called_once()
                    verification.assert_not_called()
                    observation.assert_not_called()
                    export.assert_not_called()
                    audit.assert_not_called()
                self.assertEqual(injected, [True])
                self.assertEqual(len(fault_streams), int(fault == "incomplete"))
                self.assertTrue(all(stream.closed for stream in fault_streams))
                events = read_events(board)
                self.assertEqual([event["type"] for event in events],
                                 ["claim", "test", "review"])
                self.assertEqual(json.loads(events[1]["msg"]), {
                    "cmd": shlex.join(command.call_args.args[0]), "exit": 0, "output_tail": ""})
                self.assertEqual(reviewed, [events[-1]])
                self.assertEqual(json.loads(events[-1]["msg"]), {"approved": approved})
                self.assertEqual(events[-1]["session"], "一级-审查")
                self.assertEqual(events[-1]["task"], events[1]["task"])
                self.assertEqual(committed_history, [board.read_bytes()])
                self.assertFalse((directory / "report.html").exists())

                with patch("examples.verification_flow.subprocess.run") as rerun:
                    restored_events = read_events(board)
                    evidence = [json.loads(restored_events[1]["msg"])]
                    acceptance = [{"cmd": evidence[0]["cmd"], "expect_exit": 0,
                                   "expect_contains": ""}]
                    before = deepcopy((acceptance, evidence, restored_events))
                    recovered = check_verification(
                        "T-0001", acceptance, evidence, restored_events,
                        owner="二级-开发-01",
                        review_approved=lambda event: json.loads(event["msg"])["approved"])
                    rerun.assert_not_called()
                self.assertEqual(recovered["passed"], approved)
                self.assertEqual([reason["code"] for reason in recovered["reasons"]],
                                 [] if approved else ["missing_review_failure_evidence"])
                self.assertEqual((acceptance, evidence, restored_events), before)
                self.assertEqual(restored_events, events)
                self.assertEqual(committed_history, [board.read_bytes()])
                self.assertFalse((directory / "report.html").exists())

    def test_review_write_failure_preserves_test_evidence_and_stops_delivery(self):
        real_run = subprocess.run
        for approved in (True, False):
            with self.subTest(approved=approved):
                attempted_reviews = []

                def fail_review_write(board, event, **kwargs):
                    if event["type"] == "review":
                        attempted_reviews.append(deepcopy(event))
                        raise PermissionError("review write denied")
                    return append_event(board, event, **kwargs)

                directory = self.root / f"review-write-failed-{approved}"
                with patch("examples.verification_flow.subprocess.run",
                           wraps=real_run) as command, patch(
                        "examples.verification_flow.append_event", side_effect=fail_review_write), patch(
                        "examples.verification_flow.check_verification") as verification, patch(
                        "examples.verification_flow.observe_blackboard") as observation, patch(
                        "examples.verification_flow.export_report") as export, patch(
                        "examples.verification_flow.verify_delivery_audit") as audit:
                    with self.assertRaisesRegex(PermissionError, "review write denied"):
                        run_example(directory, approved=approved)
                    command.assert_called_once()
                    verification.assert_not_called()
                    observation.assert_not_called()
                    export.assert_not_called()
                    audit.assert_not_called()
                events = read_events(directory / "blackboard.jsonl")
                self.assertEqual([event["type"] for event in events], ["claim", "test"])
                self.assertEqual(json.loads(events[-1]["msg"]), {
                    "cmd": shlex.join(command.call_args.args[0]), "exit": 0, "output_tail": ""})
                self.assertEqual(len(attempted_reviews), 1)
                self.assertEqual(json.loads(attempted_reviews[0]["msg"]), {"approved": approved})
                self.assertEqual(attempted_reviews[0]["session"], "一级-审查")
                self.assertEqual(attempted_reviews[0]["task"], events[-1]["task"])
                self.assertFalse((directory / "report.html").exists())

    def test_committed_review_confirmation_failure_prevents_command_retry(self):
        real_run = subprocess.run
        for approved in (True, False):
            with self.subTest(approved=approved):
                def lose_review_confirmation(board, event, **kwargs):
                    stored = append_event(board, event, **kwargs)
                    if event["type"] == "review":
                        raise OSError("review confirmation lost")
                    return stored

                directory = self.root / f"review-confirmation-lost-{approved}"
                with patch("examples.verification_flow.subprocess.run",
                           wraps=real_run) as command, patch(
                        "examples.verification_flow.append_event",
                        side_effect=lose_review_confirmation) as append, patch(
                        "examples.verification_flow.check_verification") as verification, patch(
                        "examples.verification_flow.observe_blackboard") as observation, patch(
                        "examples.verification_flow.export_report") as export, patch(
                        "examples.verification_flow.verify_delivery_audit") as audit:
                    with self.assertRaisesRegex(OSError, "review confirmation lost"):
                        run_example(directory, approved=approved)
                    board = directory / "blackboard.jsonl"
                    history, events = board.read_bytes(), read_events(board)
                    with self.assertRaises(FileExistsError):
                        run_example(directory, approved=approved)
                    command.assert_called_once()
                    self.assertEqual(append.call_count, 3)
                    verification.assert_not_called()
                    observation.assert_not_called()
                    export.assert_not_called()
                    audit.assert_not_called()
                self.assertEqual([event["type"] for event in events],
                                 ["claim", "test", "review"])
                self.assertEqual(json.loads(events[1]["msg"]), {
                    "cmd": shlex.join(command.call_args.args[0]), "exit": 0, "output_tail": ""})
                self.assertEqual(json.loads(events[-1]["msg"]), {"approved": approved})
                self.assertEqual(events[-1]["session"], "一级-审查")
                self.assertEqual(events[-1]["task"], events[1]["task"])
                self.assertEqual((board.read_bytes(), read_events(board)), (history, events))
                self.assertFalse((directory / "report.html").exists())

    def test_committed_test_confirmation_failure_prevents_command_retry(self):
        real_run = subprocess.run
        for exit_code in (0, 7):
            with self.subTest(exit_code=exit_code):
                completed_commands = []

                def run_command(argv, **kwargs):
                    argv[-1] = f"print('execution-finished'); raise SystemExit({exit_code})"
                    completed = real_run(argv, **kwargs)
                    completed_commands.append(completed)
                    return completed

                def lose_test_confirmation(board, event, **kwargs):
                    stored = append_event(board, event, **kwargs)
                    if event["type"] == "test":
                        raise OSError("test confirmation lost")
                    return stored

                directory = self.root / f"test-confirmation-lost-{exit_code}"
                with patch("examples.verification_flow.subprocess.run",
                           side_effect=run_command) as command, patch(
                        "examples.verification_flow.append_event",
                        side_effect=lose_test_confirmation) as append, patch(
                        "examples.verification_flow.check_verification") as verification, patch(
                        "examples.verification_flow.export_report") as export, patch(
                        "examples.verification_flow.verify_delivery_audit") as audit:
                    with self.assertRaisesRegex(OSError, "test confirmation lost"):
                        run_example(directory)
                    board = directory / "blackboard.jsonl"
                    history = board.read_bytes()
                    events = read_events(board)
                    with self.assertRaises(FileExistsError):
                        run_example(directory)
                    command.assert_called_once()
                    self.assertEqual(append.call_count, 2)
                    verification.assert_not_called()
                    export.assert_not_called()
                    audit.assert_not_called()
                self.assertEqual(len(completed_commands), 1)
                self.assertEqual([event["type"] for event in events], ["claim", "test"])
                self.assertEqual(json.loads(events[-1]["msg"]), {
                    "cmd": shlex.join(completed_commands[0].args), "exit": exit_code,
                    "output_tail": "execution-finished\n"})
                self.assertEqual((board.read_bytes(), read_events(board)), (history, events))
                self.assertFalse((directory / "report.html").exists())

    def test_nonzero_execution_preserves_failure_evidence_and_blocks_delivery(self):
        real_run = subprocess.run
        executed = []

        def run_failed_assertion(argv, **kwargs):
            # Keep the recorded argv identical to the actual failing command.
            argv[-1] = "raise AssertionError('intentional execution failure')"
            executed.append(list(argv))
            return real_run(argv, **kwargs)

        directory = self.root / "execution-failed"
        with patch("examples.verification_flow.subprocess.run",
                   side_effect=run_failed_assertion), patch(
                "examples.verification_flow.export_report") as export, patch(
                "examples.verification_flow.verify_delivery_audit") as audit:
            result = run_example(directory)
            export.assert_not_called()
            audit.assert_not_called()
        self.assertEqual(len(executed), 1)
        self.assertFalse(result["verification"]["passed"])
        self.assertEqual([reason["code"] for reason in result["verification"]["reasons"]],
                         ["test_failed"])
        self.assertIsNone(result["artifact"])
        self.assertIsNone(result["audit"])
        self.assertFalse((directory / "report.html").exists())
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events], ["claim", "test", "review"])
        evidence = json.loads(events[1]["msg"])
        self.assertEqual(evidence["cmd"], shlex.join(executed[0]))
        self.assertEqual(evidence["exit"], 1)
        self.assertIn("AssertionError: intentional execution failure", evidence["output_tail"])
        self.assertTrue(json.loads(events[2]["msg"])["approved"])
        self.assertEqual(result["observation"]["event_count"], len(events))

    def test_empty_execution_output_preserves_exit_based_delivery_decision(self):
        real_run = subprocess.run
        for exit_code in (0, 7):
            with self.subTest(exit_code=exit_code):
                executed = []

                def run_silent_command(argv, **kwargs):
                    argv[-1] = f"raise SystemExit({exit_code})"
                    executed.append(list(argv))
                    return real_run(argv, **kwargs)

                directory = self.root / f"silent-exit-{exit_code}"
                with patch("examples.verification_flow.subprocess.run",
                           side_effect=run_silent_command), patch(
                        "examples.verification_flow.export_report", wraps=export_report) as export, patch(
                        "examples.verification_flow.verify_delivery_audit",
                        wraps=verify_delivery_audit) as audit:
                    result = run_example(directory)
                    if exit_code == 0:
                        export.assert_called_once()
                        audit.assert_called_once()
                    else:
                        export.assert_not_called()
                        audit.assert_not_called()
                self.assertEqual(len(executed), 1)
                events = read_events(directory / "blackboard.jsonl")
                evidence = json.loads(events[1]["msg"])
                self.assertEqual(evidence, {
                    "cmd": shlex.join(executed[0]), "exit": exit_code, "output_tail": ""})
                self.assertTrue(json.loads(events[2]["msg"])["approved"])
                self.assertEqual(result["verification"]["passed"], exit_code == 0)
                self.assertEqual((directory / "report.html").exists(), exit_code == 0)
                if exit_code == 0:
                    self.assertEqual(result["audit"], {"passed": True, "reasons": []})
                    self.assertEqual([event["type"] for event in events],
                                     ["claim", "test", "review", "note", "note"])
                else:
                    self.assertEqual([reason["code"] for reason in
                                      result["verification"]["reasons"]], ["test_failed"])
                    self.assertIsNone(result["artifact"])
                    self.assertIsNone(result["audit"])
                    self.assertEqual([event["type"] for event in events],
                                     ["claim", "test", "review"])

    def test_nonzero_execution_output_tail_replaces_split_utf8_character(self):
        real_run = subprocess.run
        executed = []

        def run_large_output_failure(argv, **kwargs):
            argv[-1] = (
                "import sys; sys.stdout.buffer.write("
                "b'DISCARDED:' + b'A' * 9000 + bytes([228, 184, 173]) + b'B' * 8191); "
                "sys.exit(7)")
            executed.append(list(argv))
            return real_run(argv, **kwargs)

        directory = self.root / "execution-output-tail"
        with patch("examples.verification_flow.subprocess.run",
                   side_effect=run_large_output_failure), patch(
                "examples.verification_flow.export_report") as export, patch(
                "examples.verification_flow.verify_delivery_audit") as audit:
            result = run_example(directory)
            export.assert_not_called()
            audit.assert_not_called()
        self.assertEqual(len(executed), 1)
        self.assertFalse(result["verification"]["passed"])
        self.assertEqual([reason["code"] for reason in result["verification"]["reasons"]],
                         ["test_failed"])
        self.assertIsNone(result["artifact"])
        self.assertIsNone(result["audit"])
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events], ["claim", "test", "review"])
        evidence = json.loads(events[1]["msg"])
        self.assertEqual(evidence["cmd"], shlex.join(executed[0]))
        self.assertEqual(evidence["exit"], 7)
        self.assertEqual(evidence["output_tail"], "\ufffd" + "B" * 8191)
        self.assertNotIn("DISCARDED:", evidence["output_tail"])

    def test_nonzero_execution_merges_stdout_stderr_in_write_order(self):
        real_run = subprocess.run
        executed = []

        def run_mixed_output_failure(argv, **kwargs):
            argv[-1] = (
                "import os; os.write(1, b'out-before\\n'); "
                "os.write(2, b'err-middle\\n'); os.write(1, b'out-after\\n'); "
                "raise SystemExit(9)")
            executed.append(list(argv))
            return real_run(argv, **kwargs)

        directory = self.root / "execution-mixed-output"
        with patch("examples.verification_flow.subprocess.run",
                   side_effect=run_mixed_output_failure), patch(
                "examples.verification_flow.export_report") as export, patch(
                "examples.verification_flow.verify_delivery_audit") as audit:
            result = run_example(directory)
            export.assert_not_called()
            audit.assert_not_called()
        self.assertEqual(len(executed), 1)
        self.assertFalse(result["verification"]["passed"])
        self.assertEqual([reason["code"] for reason in result["verification"]["reasons"]],
                         ["test_failed"])
        self.assertIsNone(result["artifact"])
        self.assertIsNone(result["audit"])
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events], ["claim", "test", "review"])
        evidence = json.loads(events[1]["msg"])
        self.assertEqual(evidence["cmd"], shlex.join(executed[0]))
        self.assertEqual(evidence["exit"], 9)
        self.assertEqual(evidence["output_tail"], "out-before\nerr-middle\nout-after\n")
        self.assertFalse((directory / "report.html").exists())

    def test_command_start_failure_preserves_claim_and_stops_delivery(self):
        real_run = subprocess.run
        directory = self.root / "command-start-failed"
        missing_executable = directory / "missing-python"

        def start_missing_command(argv, **kwargs):
            argv[0] = str(missing_executable)
            return real_run(argv, **kwargs)

        with patch("examples.verification_flow.subprocess.run",
                   side_effect=start_missing_command) as command, patch(
                "examples.verification_flow.check_verification") as verification, patch(
                "examples.verification_flow.export_report") as export, patch(
                "examples.verification_flow.verify_delivery_audit") as audit:
            with self.assertRaises(FileNotFoundError) as raised:
                run_example(directory)
            self.assertEqual(raised.exception.errno, errno.ENOENT)
            command.assert_called_once()
            verification.assert_not_called()
            export.assert_not_called()
            audit.assert_not_called()
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events], ["claim"])
        self.assertEqual(json.loads(events[0]["msg"]), {"source": "track4-example"})
        self.assertFalse((directory / "report.html").exists())
        self.assertFalse(missing_executable.exists())

    def test_command_timeout_preserves_claim_and_stops_delivery(self):
        real_run = subprocess.run

        def run_slow_command(argv, **kwargs):
            self.assertEqual(kwargs["timeout"], 5)
            argv[-1] = "import time; time.sleep(2)"
            kwargs["timeout"] = 0.05
            return real_run(argv, **kwargs)

        directory = self.root / "command-timeout"
        with patch("examples.verification_flow.subprocess.run",
                   side_effect=run_slow_command) as command, patch(
                "examples.verification_flow.check_verification") as verification, patch(
                "examples.verification_flow.export_report") as export, patch(
                "examples.verification_flow.verify_delivery_audit") as audit:
            with self.assertRaises(subprocess.TimeoutExpired) as raised:
                run_example(directory)
            self.assertEqual(raised.exception.timeout, 0.05)
            self.assertEqual(raised.exception.cmd, command.call_args.args[0])
            command.assert_called_once()
            verification.assert_not_called()
            export.assert_not_called()
            audit.assert_not_called()
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events], ["claim"])
        self.assertEqual(json.loads(events[0]["msg"]), {"source": "track4-example"})
        self.assertFalse((directory / "report.html").exists())

    def test_rejected_review_preserves_audit_without_export(self):
        directory = self.root / "rejected"
        result = run_example(directory, approved=False)
        self.assertFalse(result["verification"]["passed"])
        self.assertEqual(result["verification"]["reasons"][0]["code"],
                         "missing_review_failure_evidence")
        self.assertIsNone(result["artifact"])
        self.assertIsNone(result["audit"])
        self.assertFalse((directory / "report.html").exists())
        self.assertEqual(len(read_events(directory / "blackboard.jsonl")), 3)

    def test_exported_markdown_delivery_note_and_same_size_corruption(self):
        directory = self.root / "markdown-delivery"
        accepted = run_example(directory)
        self.assertTrue(accepted["verification"]["passed"])
        board = directory / "blackboard.jsonl"
        target = directory / "report.md"
        provenance = "track4-报告示例"
        artifact = export_report(
            board, target, format="markdown", now=datetime.now(timezone.utc),
            provenance=provenance,
            test_result_of=lambda event: json.loads(event["msg"])["exit"] == 0)
        append_event(board, {"ts": datetime.now(timezone.utc).isoformat(),
                             "session": "二级-开发-01", "task": "T-0001",
                             "type": "note", "msg": json.dumps({
                                 "source": provenance, "artifact": artifact})})
        original = target.read_bytes()
        self.assertEqual(artifact["bytes_written"], len(original))
        self.assertTrue(original.startswith(b"# Agent run report\n\n"))
        self.assertFalse(original.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", original)
        self.assertIn("Source: track4-报告示例".encode("utf-8"), original)
        self.assertIn(b"100.0%", original)
        before = board.read_bytes()
        self.assertEqual(verify_delivery_audit(
            read_events(board), artifact, provenance=provenance),
            {"passed": True, "reasons": []})
        events = read_events(board)
        for malformed in (b"\xef\xbb\xbf" + original,
                          original.replace(b"\n\n", b"\r\n\n", 1)):
            with self.subTest(prefix=malformed[:8]):
                forged_artifact = dict(artifact, bytes_written=len(malformed))
                forged_events = deepcopy(events)
                forged_events[-1]["msg"] = json.dumps({
                    "source": provenance, "artifact": forged_artifact})
                target.write_bytes(malformed)
                self.assertEqual(verify_delivery_audit(
                    forged_events, forged_artifact, provenance=provenance),
                    {"passed": False,
                     "reasons": ["invalid artifact", "invalid note artifact"]})
        target.write_bytes(original)
        corrupted = original.replace(b"# Agent run report\n", b"# Agent run reportX", 1)
        self.assertNotEqual(corrupted, original)
        self.assertEqual(len(corrupted), len(original))
        target.write_bytes(corrupted)
        self.assertEqual(verify_delivery_audit(
            read_events(board), artifact, provenance=provenance),
            {"passed": False,
             "reasons": ["invalid artifact", "invalid note artifact"]})
        self.assertEqual(target.read_bytes(), corrupted)
        target.write_bytes(original)
        self.assertEqual(verify_delivery_audit(
            read_events(board), artifact, provenance=provenance),
            {"passed": True, "reasons": []})
        self.assertEqual(board.read_bytes(), before)

    def test_repeated_run_and_invalid_approval_do_not_overwrite(self):
        directory = self.root / "existing"
        run_example(directory)
        before = (directory / "blackboard.jsonl").read_bytes()
        with self.assertRaises(FileExistsError):
            run_example(directory)
        self.assertEqual((directory / "blackboard.jsonl").read_bytes(), before)
        with self.assertRaises(ValueError):
            run_example(self.root / "invalid", approved="yes")
        self.assertFalse((self.root / "invalid").exists())

    def test_exported_artifact_cannot_pass_with_swapped_format_metadata(self):
        for actual, declared in (("html", "markdown"), ("markdown", "html")):
            with self.subTest(actual=actual, declared=declared):
                directory = self.root / actual
                accepted = run_example(directory)
                self.assertTrue(accepted["verification"]["passed"])
                board = directory / "blackboard.jsonl"
                target = directory / "exported-report"
                provenance = "format-audit"
                artifact = export_report(
                    board, target, format=actual, now=datetime.now(timezone.utc),
                    provenance=provenance,
                    test_result_of=lambda event: json.loads(event["msg"])["exit"] == 0)
                append_event(board, {"ts": datetime.now(timezone.utc).isoformat(),
                                     "session": "二级-开发-01", "task": "T-0001",
                                     "type": "note", "msg": json.dumps({
                                         "source": provenance, "artifact": artifact})})
                original_board, original_report = board.read_bytes(), target.read_bytes()
                events = read_events(board)
                forged_artifact = dict(artifact, format=declared)
                forged_events = deepcopy(events)
                forged_events[-1]["msg"] = json.dumps({
                    "source": provenance, "artifact": forged_artifact})
                before = deepcopy((forged_events, forged_artifact))
                self.assertEqual(verify_delivery_audit(
                    forged_events, forged_artifact, provenance=provenance),
                    {"passed": False,
                     "reasons": ["invalid artifact", "invalid note artifact"]})
                self.assertEqual((forged_events, forged_artifact), before)
                self.assertEqual(verify_delivery_audit(
                    events, artifact, provenance=provenance),
                    {"passed": True, "reasons": []})
                self.assertEqual(board.read_bytes(), original_board)
                self.assertEqual(target.read_bytes(), original_report)

    def test_delivery_audit_rejects_mismatched_note(self):
        artifact_path = self.root / "report.html"
        artifact_bytes = b"<!doctype html><html><body></body></html>"
        artifact_path.write_bytes(artifact_bytes)
        artifact = {"path": artifact_path.relative_to(Path.cwd()).as_posix(),
                    "format": "html", "bytes_written": len(artifact_bytes)}
        event = {"type": "note", "msg": json.dumps({
            "source": "other", "artifact": artifact})}
        result = verify_delivery_audit([event], artifact,
                                       provenance="track4-example")
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"], ["source mismatch"])

    def test_publish_failure_never_records_delivery_note(self):
        directory = self.root / "publish-failed"
        with patch("metrics.os.link", side_effect=OSError(errno.ENOTSUP, "unsupported")):
            with self.assertRaises(OSError) as raised:
                run_example(directory)
        self.assertEqual(raised.exception.errno, errno.ENOTSUP)
        self.assertFalse((directory / "report.html").exists())
        events = read_events(directory / "blackboard.jsonl")
        self.assertEqual([event["type"] for event in events], ["claim", "test", "review"])
        self.assertEqual(json.loads(events[1]["msg"])["exit"], 0)
        self.assertEqual(len(list(directory.glob(".report.html.*.pending"))), 1)
