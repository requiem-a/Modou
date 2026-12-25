import json
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agentspec


CLI = Path(__file__).resolve().parents[1] / "agentspec.py"
AUTH = {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}
OWNER = "二级-开发-01"
COMMANDS = ("python3 -m unittest tests.test_task_create",
            "python3 -m unittest tests.test_task_done")


class TaskDoneTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=CLI.parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.assertEqual(self.cli("init").returncode, 0)
        result = self.cli("task", "create", "T-0001", "task", "--level", "2",
                          "--domain", "开发", "--owner", OWNER, "--parent", "T-0000",
                          "--auth", json.dumps(AUTH), "--acceptance-predicate", json.dumps({"cmd": COMMANDS[0], "expect_contains": "OK"}),
                          "--acceptance-predicate", json.dumps({"cmd": COMMANDS[1], "expect_contains": "OK"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.path = self.root / ".agent/tasks/T-0001.json"
        for command in ("claim", "start", "review"):
            result = self.cli("task", command, "T-0001", "--session", OWNER)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.evidence = [{"cmd": command, "exit": 0, "output_tail": "OK"}
                         for command in COMMANDS]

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
        events, _ = agentspec.load_blackboard_locked(self.root)
        message = json.loads(events[-1]["msg"])
        self.assertEqual((events[-1]["type"], message["action"]), ("done", "completed"))

    def test_done_history_preserves_preexisting_evidence_for_source_hash(self):
        cards = {"T-0001": agentspec.read_task_card(self.path)}
        for number, previous in enumerate((None, [], self.evidence), start=2):
            task_id = "T-%04d" % number
            card = {**cards["T-0001"], "id": task_id, "status": "pending",
                    "evidence": previous}
            path = agentspec.create_task_card(self.root, card)
            for transition in (agentspec.claim_task, agentspec.start_task, agentspec.review_task):
                transition(self.root, task_id, OWNER)
            agentspec.done_task(self.root, task_id, OWNER, self.evidence)
            cards[task_id] = agentspec.read_task_card(path)
            events, _ = agentspec.load_blackboard_locked(self.root)
            before = {p.relative_to(self.root): p.read_bytes()
                      for p in self.root.rglob("*") if p.is_file()}
            agentspec.validate_task_event_consistency(cards, events)
            self.assertEqual({p.relative_to(self.root): p.read_bytes()
                              for p in self.root.rglob("*") if p.is_file()}, before)

    def test_previous_evidence_value_tampering_rejected_after_chain_rehash(self):
        template = agentspec.read_task_card(self.path)
        cards = {template["id"]: template}
        changed = [dict(item, output_tail="tampered") for item in self.evidence]
        cases = ((False, None, {"present": True, "value": None}),
                 (True, None, {"present": False, "value": None}),
                 (True, self.evidence, {"present": True, "value": changed}))
        for number, (present, value, forged) in enumerate(cases, start=2):
            with self.subTest(present=present, value=value):
                task_id = "T-%04d" % number
                card = {**template, "id": task_id, "status": "pending"}
                if present:
                    card["evidence"] = value
                path = agentspec.create_task_card(self.root, card)
                for transition in (agentspec.claim_task, agentspec.start_task, agentspec.review_task):
                    transition(self.root, task_id, OWNER)
                agentspec.done_task(self.root, task_id, OWNER, self.evidence)
                cards[task_id] = agentspec.read_task_card(path)
                events, _ = agentspec.load_blackboard_locked(self.root)
                before = {p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}
                agentspec.validate_task_event_consistency(cards, events)
                message = json.loads(events[-1]["msg"])
                message["previous_evidence"] = forged
                events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
                events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
                agentspec.validate_blackboard_chain(events, events[-1]["hash"],
                                                   agentspec.load_domains(self.root))
                inputs = json.dumps([cards, events], sort_keys=True)
                with self.assertRaisesRegex(ValueError, "source hash does not match"):
                    agentspec.validate_task_event_consistency(cards, events)
                self.assertEqual(json.dumps([cards, events], sort_keys=True), inputs)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, before)

    def test_done_card_failure_replays_event_without_duplicate(self):
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        history = (self.root / ".agent/blackboard.jsonl").read_bytes()
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), history)
        self.assertEqual(json.loads(self.path.read_text())["status"], "done")

    def test_done_head_failure_recovers_only_same_evidence(self):
        before = self.path.read_bytes()
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        changed = [dict(item, output_tail="different") for item in self.evidence]
        with self.assertRaisesRegex(ValueError, "head does not match"):
            agentspec.done_task(self.root, "T-0001", OWNER, changed)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)

    def test_done_append_fsync_failure_recovers_without_duplicate_event(self):
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board_before, head_before, card_before = (board.read_bytes(), head.read_bytes(),
                                                  self.path.read_bytes())
        with patch("agentspec.os.fsync", side_effect=OSError("append sync failed")):
            with self.assertRaisesRegex(OSError, "append sync failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        pending = board.read_bytes()
        self.assertNotEqual(pending, board_before)
        self.assertTrue(pending.endswith(b"\n"))
        self.assertEqual(head.read_bytes(), head_before)
        self.assertEqual(self.path.read_bytes(), card_before)
        self.assertEqual(len(pending.splitlines()), 4)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(board.read_bytes(), pending)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        card = agentspec.read_task_card(self.path)
        self.assertEqual(card["status"], "done")
        agentspec.validate_task_event_consistency(
            {card["id"]: card}, agentspec.load_blackboard_locked(self.root)[0])

    def test_done_partial_append_fails_closed_without_publishing_or_repair(self):
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board_before, head_before, card_before = (board.read_bytes(), head.read_bytes(),
                                                  self.path.read_bytes())
        write = agentspec.os.write
        calls = []

        def partial(descriptor, payload):
            calls.append(True)
            if len(calls) == 1:
                write(descriptor, payload[:max(1, len(payload) // 2)])
                raise OSError("partial done append failed")
            return write(descriptor, payload)

        with patch("agentspec.os.write", side_effect=partial):
            with self.assertRaisesRegex(OSError, "partial done append failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        pending = board.read_bytes()
        self.assertNotEqual(pending, board_before)
        self.assertFalse(pending.endswith(b"\n"))
        self.assertEqual(head.read_bytes(), head_before)
        self.assertEqual(self.path.read_bytes(), card_before)
        with self.assertRaisesRegex(ValueError, "newline-terminated events"):
            agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(board.read_bytes(), pending)
        self.assertEqual(head.read_bytes(), head_before)
        self.assertEqual(self.path.read_bytes(), card_before)

    def test_done_partial_append_allows_explicit_history_repair_then_retry(self):
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board_before, head_before, card_before = (board.read_bytes(), head.read_bytes(),
                                                  self.path.read_bytes())
        write = agentspec.os.write

        def partial(descriptor, payload):
            write(descriptor, payload[:max(1, len(payload) // 2)])
            raise OSError("partial done append failed")

        with patch("agentspec.os.write", side_effect=partial):
            with self.assertRaisesRegex(OSError, "partial done append failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertFalse(board.read_bytes().endswith(b"\n"))
        self.assertEqual(head.read_bytes(), head_before)
        self.assertEqual(self.path.read_bytes(), card_before)

        # Explicit operator repair restores the validated prefix before retrying.
        board.write_bytes(board_before)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        self.assertNotEqual(head.read_bytes(), head_before)
        card = agentspec.read_task_card(self.path)
        self.assertEqual(card["status"], "done")
        agentspec.validate_task_event_consistency(
            {card["id"]: card}, agentspec.load_blackboard_locked(self.root)[0])

    def test_done_partial_append_repair_with_mismatched_head_stays_closed(self):
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board_before, head_before, card_before = (board.read_bytes(), head.read_bytes(),
                                                  self.path.read_bytes())
        write = agentspec.os.write

        def partial(descriptor, payload):
            write(descriptor, payload[:max(1, len(payload) // 2)])
            raise OSError("partial done append failed")

        with patch("agentspec.os.write", side_effect=partial):
            with self.assertRaisesRegex(OSError, "partial done append failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)

        # Repair only the truncated log; a mismatching head must still block retry.
        board.write_bytes(board_before)
        head.write_bytes(b"0" * 64 + b"\n")
        damaged = (board.read_bytes(), head.read_bytes(), self.path.read_bytes())
        with self.assertRaisesRegex(ValueError, "head does not match chain"):
            agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual((board.read_bytes(), head.read_bytes(), self.path.read_bytes()), damaged)

        head.write_bytes(head_before)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        card = agentspec.read_task_card(self.path)
        self.assertEqual(card["status"], "done")
        agentspec.validate_task_event_consistency(
            {card["id"]: card}, agentspec.load_blackboard_locked(self.root)[0])

    def test_done_repaired_history_changed_before_append_stays_closed(self):
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board_before, head_before, card_before = (board.read_bytes(), head.read_bytes(),
                                                  self.path.read_bytes())
        write, open_file = agentspec.os.write, agentspec.os.open

        def partial(descriptor, payload):
            write(descriptor, payload[:max(1, len(payload) // 2)])
            raise OSError("partial done append failed")

        with patch("agentspec.os.write", side_effect=partial):
            with self.assertRaisesRegex(OSError, "partial done append failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board.write_bytes(board_before)
        changed = []
        real_fsync = agentspec.os.fsync

        def change_before_open(path, flags, *args, **kwargs):
            if path == "blackboard.jsonl" and flags & agentspec.os.O_APPEND:
                board.write_bytes(board_before + b" ")
                changed.append(board.read_bytes())
            return open_file(path, flags, *args, **kwargs)

        append = agentspec.append_blackboard_locked

        def append_with_race(*args, **kwargs):
            with patch("agentspec.os.open", side_effect=change_before_open):
                return append(*args, **kwargs)

        with patch("agentspec.append_blackboard_locked", side_effect=append_with_race):
            with self.assertRaisesRegex(ValueError, "blackboard changed before append"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(changed, [board_before + b" "])
        self.assertEqual(board.read_bytes(), changed[0])
        self.assertEqual(head.read_bytes(), head_before)
        self.assertEqual(self.path.read_bytes(), card_before)

        board.write_bytes(board_before)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        card = agentspec.read_task_card(self.path)
        self.assertEqual(card["status"], "done")
        agentspec.validate_task_event_consistency(
            {card["id"]: card}, agentspec.load_blackboard_locked(self.root)[0])

    def test_done_recovery_keeps_previous_and_completed_evidence_distinct(self):
        previous = [dict(item, output_tail="previous OK") for item in self.evidence]
        card = {**agentspec.read_task_card(self.path), "id": "T-0002",
                "status": "pending", "evidence": previous}
        path = agentspec.create_task_card(self.root, card)
        for transition in (agentspec.claim_task, agentspec.start_task, agentspec.review_task):
            transition(self.root, card["id"], OWNER)
        before = path.read_bytes()
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                agentspec.done_task(self.root, card["id"], OWNER, self.evidence)
        self.assertEqual(path.read_bytes(), before)
        events, _ = agentspec.load_blackboard_locked(self.root)
        message = json.loads(events[-1]["msg"])
        self.assertEqual(message["previous_evidence"], {"present": True, "value": previous})
        expected = hashlib.sha256(json.dumps(self.evidence, sort_keys=True,
                                  separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        self.assertEqual(message["evidence_hash"], expected)
        snapshot = {p.relative_to(self.root): p.read_bytes()
                    for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, "pending task transition conflicts"):
            agentspec.done_task(self.root, card["id"], OWNER, previous)
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, snapshot)
        agentspec.done_task(self.root, card["id"], OWNER, self.evidence)
        recovered = agentspec.read_task_card(path)
        self.assertEqual(recovered["evidence"], self.evidence)
        after_events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual(after_events, events)
        agentspec.validate_task_event_consistency(
            {"T-0001": agentspec.read_task_card(self.path), card["id"]: recovered}, after_events)

    def test_pending_done_missing_digest_fields_cannot_be_reused(self):
        card_before = self.path.read_bytes()
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board_before, head_before = board.read_bytes(), head.read_bytes()
        for field in ("source_hash", "evidence_hash", "previous_evidence"):
            with self.subTest(field=field):
                self.path.write_bytes(card_before)
                board.write_bytes(board_before)
                head.write_bytes(head_before)
                with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
                    with self.assertRaisesRegex(OSError, "card failed"):
                        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
                events = [json.loads(line) for line in board.read_text().splitlines()]
                message = json.loads(events[-1]["msg"])
                del message[field]
                events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
                events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
                board.write_text("".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events))
                head.write_text(events[-1]["hash"] + "\n")
                snapshot = {p.relative_to(self.root): p.read_bytes()
                            for p in self.root.rglob("*") if p.is_file()}
                with self.assertRaisesRegex(ValueError, "pending task transition conflicts"):
                    agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, snapshot)

    def test_pending_done_digest_value_conflicts_cannot_be_reused(self):
        card_before = self.path.read_bytes()
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        board_before, head_before = board.read_bytes(), head.read_bytes()
        mutations = (("source_hash", "0" * 64),
                     ("evidence_hash", "0" * 64),
                     ("previous_evidence", {"present": True, "value": []}))
        for field, value in mutations:
            with self.subTest(field=field):
                self.path.write_bytes(card_before)
                board.write_bytes(board_before)
                head.write_bytes(head_before)
                with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
                    with self.assertRaisesRegex(OSError, "card failed"):
                        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
                events = [json.loads(line) for line in board.read_text().splitlines()]
                message = json.loads(events[-1]["msg"])
                message[field] = value
                events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
                events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
                board.write_text("".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events))
                head.write_text(events[-1]["hash"] + "\n")
                snapshot = {p.relative_to(self.root): p.read_bytes()
                            for p in self.root.rglob("*") if p.is_file()}
                with self.assertRaisesRegex(ValueError, "pending task transition conflicts"):
                    agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
                self.assertEqual({p.relative_to(self.root): p.read_bytes()
                                  for p in self.root.rglob("*") if p.is_file()}, snapshot)

    def test_stop_blocks_pending_done_retry_until_release(self):
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        pending_events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        snapshot = {p.relative_to(self.root): p.read_bytes()
                    for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, "project is stopped"):
            agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, snapshot)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        completed_events, _ = agentspec.load_blackboard_locked(self.root)
        self.assertEqual(completed_events, pending_events)
        self.assertEqual(json.loads(self.path.read_text())["evidence"], self.evidence)

    def test_release_failure_keeps_pending_done_blocked(self):
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        agentspec.set_project_stopped(self.root, True, "incident")
        control = self.root / ".agent/control.json"
        control_before = control.read_bytes()
        pending_before = (self.root / ".agent/blackboard.jsonl").read_bytes()
        with patch("agentspec.atomic_write", side_effect=OSError("release failed")):
            with self.assertRaisesRegex(OSError, "release failed"):
                agentspec.set_project_stopped(self.root, False)
        self.assertEqual(control.read_bytes(), control_before)
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), pending_before)
        with self.assertRaisesRegex(ValueError, "project is stopped"):
            agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        agentspec.set_project_stopped(self.root, False)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual((self.root / ".agent/blackboard.jsonl").read_bytes(), pending_before)

    def test_release_does_not_mask_corrupt_pending_done_history(self):
        with patch("agentspec.atomic_write", side_effect=OSError("card failed")):
            with self.assertRaisesRegex(OSError, "card failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        events = [json.loads(line) for line in board.read_text().splitlines()]
        message = json.loads(events[-1]["msg"])
        message["evidence_hash"] = "0" * 64
        events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
        events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
        board.write_text("".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events))
        head.write_text(events[-1]["hash"] + "\n")
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        card_before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "pending task transition conflicts"):
            agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(self.path.read_bytes(), card_before)

    def test_release_then_invalid_head_path_blocks_recovery_until_restored(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        pending_before = board.read_bytes()
        agentspec.set_project_stopped(self.root, True, "incident")
        agentspec.set_project_stopped(self.root, False)
        head = self.root / ".agent/blackboard.head"
        saved_head = head.with_name("saved-head")
        head.rename(saved_head)
        head.mkdir()
        snapshot = {p.relative_to(self.root): p.read_bytes()
                    for p in self.root.rglob("*") if p.is_file()}
        result = self.cli(*self.args())
        self.assertEqual(result.returncode, 1)
        self.assertIn("blackboard.head must be a regular file", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertTrue(head.is_dir())
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, snapshot)
        head.rename(head.with_name("invalid-head-directory"))
        saved_head.rename(head)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(board.read_bytes(), pending_before)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        card = agentspec.read_task_card(self.path)
        self.assertEqual(card["status"], "done")
        self.assertEqual(card["evidence"], self.evidence)
        events, _ = agentspec.load_blackboard_locked(self.root)
        agentspec.validate_task_event_consistency({card["id"]: card}, events)

    def test_release_preserves_stale_head_retry_after_head_publish_failure(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        pending_board, stale_head = board.read_bytes(), head.read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        card_before = self.path.read_bytes()
        with patch("agentspec.atomic_write_at", side_effect=OSError("head republish failed")):
            with self.assertRaisesRegex(OSError, "head republish failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(board.read_bytes(), pending_board)
        self.assertEqual(head.read_bytes(), stale_head)
        self.assertEqual(self.path.read_bytes(), card_before)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(board.read_bytes(), pending_board)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        card = agentspec.read_task_card(self.path)
        agentspec.validate_task_event_consistency({card["id"]: card},
                                                   agentspec.load_blackboard_locked(self.root)[0])

    def test_recovery_rejects_blackboard_replacement_before_head_publish(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        control = self.root / ".agent/control.json"
        pending_board, stale_head, card_before = board.read_bytes(), head.read_bytes(), self.path.read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        control_before = control.read_bytes()
        real_fsync = agentspec.os.fsync
        swapped = []

        def replace_after_sync(descriptor):
            real_fsync(descriptor)
            if not swapped:
                replacement = board.with_name("blackboard.replacement")
                replacement.write_bytes(pending_board)
                replacement.replace(board)
                swapped.append(True)

        with patch("agentspec.os.fsync", side_effect=replace_after_sync):
            with self.assertRaisesRegex(ValueError, "blackboard changed before recovery publish"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(swapped, [True])
        self.assertEqual(board.read_bytes(), pending_board)
        self.assertEqual(head.read_bytes(), stale_head)
        self.assertEqual(self.path.read_bytes(), card_before)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)
        card = agentspec.read_task_card(self.path)
        self.assertEqual(card["status"], "done")
        agentspec.validate_task_event_consistency(
            {card["id"]: card}, agentspec.load_blackboard_locked(self.root)[0])

    def test_recovery_rejects_same_inode_size_change_before_head_publish(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        pending_board, stale_head, card_before = board.read_bytes(), head.read_bytes(), self.path.read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        changed = []
        real_fsync = agentspec.os.fsync

        def grow_after_sync(descriptor):
            real_fsync(descriptor)
            if not changed:
                with board.open("ab") as stream:
                    stream.write(b" ")
                changed.append(True)

        with patch("agentspec.os.fsync", side_effect=grow_after_sync):
            with self.assertRaisesRegex(ValueError, "blackboard changed before recovery publish"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(changed, [True])
        self.assertEqual(board.read_bytes(), pending_board + b" ")
        self.assertEqual(head.read_bytes(), stale_head)
        self.assertEqual(self.path.read_bytes(), card_before)
        board.write_bytes(pending_board)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)

    def test_recovery_rejects_blackboard_path_disappearance_before_head_publish(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        pending_board, stale_head, card_before = board.read_bytes(), head.read_bytes(), self.path.read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        removed = []
        real_fsync = agentspec.os.fsync

        def remove_after_sync(descriptor):
            real_fsync(descriptor)
            if not removed:
                board.unlink()
                removed.append(True)

        with patch("agentspec.os.fsync", side_effect=remove_after_sync):
            with self.assertRaisesRegex(ValueError, "blackboard changed before recovery publish"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(removed, [True])
        self.assertFalse(board.exists())
        self.assertEqual(head.read_bytes(), stale_head)
        self.assertEqual(self.path.read_bytes(), card_before)
        board.write_bytes(pending_board)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)

    def test_recovery_rolls_back_head_when_blackboard_changes_after_publish(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        pending_board, stale_head, card_before = board.read_bytes(), head.read_bytes(), self.path.read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        real_atomic = agentspec.atomic_write_at
        replaced = []

        def publish_with_race(directory, filename, content):
            if not replaced:
                replacement = board.with_name("blackboard.after-publish-race")
                replacement.write_bytes(pending_board)
                replacement.replace(board)
                replaced.append(True)
            return real_atomic(directory, filename, content)

        with patch("agentspec.atomic_write_at", side_effect=publish_with_race):
            with self.assertRaisesRegex(ValueError, "blackboard changed after recovery publish"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(replaced, [True])
        self.assertEqual(board.read_bytes(), pending_board)
        self.assertEqual(head.read_bytes(), stale_head)
        self.assertEqual(self.path.read_bytes(), card_before)
        board.write_bytes(pending_board)
        agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(agentspec.check_blackboard(self.root), 4)

    def test_recovery_rollback_failure_leaves_fail_closed_history(self):
        with patch("agentspec.atomic_write_at", side_effect=OSError("head failed")):
            with self.assertRaisesRegex(OSError, "head failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        control = self.root / ".agent/control.json"
        pending_board, stale_head, card_before = board.read_bytes(), head.read_bytes(), self.path.read_bytes()
        self.assertEqual(self.cli("automation", "stop", "--reason", "incident").returncode, 0)
        self.assertEqual(self.cli("automation", "release").returncode, 0)
        control_before = control.read_bytes()
        real_atomic = agentspec.atomic_write_at
        calls = []

        def publish_then_fail_rollback(directory, filename, content):
            calls.append(filename)
            if len(calls) == 1:
                replacement = board.with_name("blackboard.rollback-failure")
                replacement.write_bytes(pending_board.replace(b"completed", b"completeD", 1))
                replacement.replace(board)
                return real_atomic(directory, filename, content)
            raise OSError("rollback failed")

        with patch("agentspec.atomic_write_at", side_effect=publish_then_fail_rollback):
            with self.assertRaisesRegex(OSError, "rollback failed"):
                agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)
        self.assertEqual(calls, ["blackboard.head", "blackboard.head"])
        self.assertNotEqual(board.read_bytes(), pending_board)
        self.assertEqual(len(board.read_bytes().splitlines()), len(pending_board.splitlines()))
        self.assertNotEqual(head.read_bytes(), stale_head)
        self.assertEqual(self.path.read_bytes(), card_before)
        self.assertEqual(control.read_bytes(), control_before)
        snapshot = {path.relative_to(self.root): path.read_bytes()
                    for path in self.root.rglob("*") if path.is_file()}
        result = self.cli("blackboard", "check")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual({path.relative_to(self.root): path.read_bytes()
                          for path in self.root.rglob("*") if path.is_file()}, snapshot)
        with self.assertRaises(ValueError):
            agentspec.done_task(self.root, "T-0001", OWNER, self.evidence)

    def test_task_check_rejects_tampered_completion_digest(self):
        self.assertEqual(self.cli(*self.args()).returncode, 0)
        parent = {"id": "T-0000", "title": "parent", "level": 1,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0000",
                  "deps": [], "status": "pending", "acceptance": [{"cmd": "parent"}],
                  "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        (self.root / ".agent/tasks/T-0000.json").write_text(json.dumps(parent))
        goal = {"id": "G-0000", "title": "goal", "level": 0,
                "domain": "开发", "owner": "主会话", "parent": None,
                "deps": [], "status": "pending", "acceptance": [{"cmd": "goal"}],
                "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        (self.root / ".agent/tasks/G-0000.json").write_text(json.dumps(goal))
        board = self.root / ".agent/blackboard.jsonl"
        events = [json.loads(line) for line in board.read_text().splitlines()]
        message = json.loads(events[-1]["msg"])
        message["evidence_hash"] = "0" * 64
        events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
        events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
        board.write_text("".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events))
        (self.root / ".agent/blackboard.head").write_text(events[-1]["hash"] + "\n")
        result = self.cli("task", "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("completed event conflicts", result.stderr)

    def test_task_check_rejects_malformed_previous_evidence_metadata(self):
        self.assertEqual(self.cli(*self.args()).returncode, 0)
        parent = {"id": "T-0000", "title": "parent", "level": 1,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0000",
                  "deps": [], "status": "pending", "acceptance": [{"cmd": "parent"}],
                  "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        goal = {"id": "G-0000", "title": "goal", "level": 0,
                "domain": "开发", "owner": "主会话", "parent": None,
                "deps": [], "status": "pending", "acceptance": [{"cmd": "goal"}],
                "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        (self.root / ".agent/tasks/T-0000.json").write_text(json.dumps(parent))
        (self.root / ".agent/tasks/G-0000.json").write_text(json.dumps(goal))
        board = self.root / ".agent/blackboard.jsonl"
        head = self.root / ".agent/blackboard.head"
        original_board, original_head = board.read_bytes(), head.read_bytes()
        malformed = (
            {"present": False, "value": []},
            {"present": False},
            {"present": "false", "value": None},
            {"present": False, "value": None, "extra": True},
            {"present": True},
        )
        for previous_evidence in malformed:
            with self.subTest(previous_evidence=previous_evidence):
                board.write_bytes(original_board)
                head.write_bytes(original_head)
                events = [json.loads(line) for line in board.read_text().splitlines()]
                message = json.loads(events[-1]["msg"])
                message["previous_evidence"] = previous_evidence
                events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
                events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
                board.write_text("".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events))
                head.write_text(events[-1]["hash"] + "\n")
                result = self.cli("task", "check")
                self.assertEqual(result.returncode, 1)
                self.assertIn("completed event conflicts", result.stderr)

    def test_task_check_rejects_extra_lifecycle_message_fields(self):
        self.assertEqual(self.cli(*self.args()).returncode, 0)
        parent = {"id": "T-0000", "title": "parent", "level": 1,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0000",
                  "deps": [], "status": "pending", "acceptance": [{"cmd": "parent"}],
                  "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        goal = {"id": "G-0000", "title": "goal", "level": 0,
                "domain": "开发", "owner": "主会话", "parent": None,
                "deps": [], "status": "pending", "acceptance": [{"cmd": "goal"}],
                "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        (self.root / ".agent/tasks/T-0000.json").write_text(json.dumps(parent))
        (self.root / ".agent/tasks/G-0000.json").write_text(json.dumps(goal))
        board = self.root / ".agent/blackboard.jsonl"
        events = [json.loads(line) for line in board.read_text().splitlines()]
        message = json.loads(events[-1]["msg"]); message["extra"] = True
        events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
        events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
        board.write_text("".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events))
        (self.root / ".agent/blackboard.head").write_text(events[-1]["hash"] + "\n")
        result = self.cli("task", "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid lifecycle fields", result.stderr)

    def test_task_check_rejects_duplicate_claim_event(self):
        parent = {"id": "T-0000", "title": "parent", "level": 1,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0000",
                  "deps": [], "status": "pending", "acceptance": [{"cmd": "parent"}],
                  "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        goal = {"id": "G-0000", "title": "goal", "level": 0,
                "domain": "开发", "owner": "主会话", "parent": None,
                "deps": [], "status": "pending", "acceptance": [{"cmd": "goal"}],
                "created_at": "2026-12-17T00:00:00Z", "auth": AUTH}
        (self.root / ".agent/tasks/T-0000.json").write_text(json.dumps(parent))
        (self.root / ".agent/tasks/G-0000.json").write_text(json.dumps(goal))
        board = self.root / ".agent/blackboard.jsonl"
        events = [json.loads(line) for line in board.read_text().splitlines()]
        duplicate = dict(events[0], ts=events[-1]["ts"], prev_hash=events[-1]["hash"])
        duplicate["hash"] = agentspec.blackboard_event_hash(duplicate)
        events.append(duplicate)
        board.write_text("".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events))
        (self.root / ".agent/blackboard.head").write_text(events[-1]["hash"] + "\n")
        result = self.cli("task", "check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid lifecycle transition", result.stderr)

    def test_source_hash_tampering_rejected_after_chain_rehash(self):
        card = json.loads(self.path.read_text())
        events, _ = agentspec.load_blackboard_locked(self.root)
        cards = {card["id"]: card}
        agentspec.validate_task_event_consistency(cards, events)
        message = json.loads(events[-1]["msg"])
        message["source_hash"] = "0" * 64
        events[-1]["msg"] = json.dumps(message, sort_keys=True, separators=(",", ":"))
        events[-1]["hash"] = agentspec.blackboard_event_hash(events[-1])
        agentspec.validate_blackboard_chain(events, events[-1]["hash"],
                                           agentspec.load_domains(self.root))
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaisesRegex(ValueError, "source hash does not match"):
            agentspec.validate_task_event_consistency(cards, events)
        self.assertEqual({p.relative_to(self.root): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, before)

    def test_missing_incomplete_failed_or_mismatched_evidence_preserves_review(self):
        before = self.path.read_bytes()
        invalid = [[], [self.evidence[0]], [None, self.evidence[1]]]
        for field, value in (("exit", 1), ("exit", False), ("cmd", " "),
                             ("output_tail", ""), ("cmd", "unmatched command")):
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
        for raw in ("{broken", '{"exit":1,"exit":0}', "null"):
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

    def test_reversed_command_evidence_is_accepted_and_persisted(self):
        evidence = list(reversed(self.evidence))
        result = self.cli(*self.args(evidence))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.path.read_text())["evidence"], evidence)

    def test_legacy_evidence_cannot_complete_s1_card(self):
        before = self.path.read_bytes()
        legacy = [{"acceptance": "A", "command": COMMANDS[0], "exit_code": 0, "result": "OK"},
                  {"acceptance": "B", "command": COMMANDS[1], "exit_code": 0, "result": "OK"}]
        result = self.cli(*self.args(legacy))
        self.assertEqual(result.returncode, 1)
        self.assertIn("evidence", result.stderr)
        self.assertEqual(self.path.read_bytes(), before)
