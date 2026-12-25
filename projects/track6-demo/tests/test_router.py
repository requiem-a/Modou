import unittest
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch

from demo.router import (assign_subtask, assess, claim_task, make_ticket, route_trigger,
                         execute_acceptance, verify_task)


class AuthorizationTests(unittest.TestCase):
    def test_execute_acceptance_captures_real_process_evidence(self):
        task = {"status": "claimed", "acceptance": [
            {"cmd": "python3 -c \"print('demo-ok')\"", "expect_exit": 0}]}
        evidence = execute_acceptance(task)
        self.assertEqual(evidence[0]["exit"], 0)
        self.assertIn("demo-ok", evidence[0]["output_tail"])
        reviewed = verify_task(task, evidence)
        self.assertEqual(reviewed["status"], "review")

    def test_execute_acceptance_rejects_empty_or_unclaimable_task(self):
        with self.assertRaises(ValueError):
            execute_acceptance({"status": "pending", "acceptance": []})
        with self.assertRaises(ValueError):
            execute_acceptance({"status": "claimed",
                                "acceptance": [{"cmd": "  "}]})

    def test_execute_acceptance_turns_timeout_and_startup_errors_into_evidence(self):
        task = {"status": "doing", "acceptance":
                [{"cmd": "python3 -c pass"}]}
        with patch("demo.router.subprocess.run",
                   side_effect=TimeoutExpired(["python3"], 1)):
            timed_out = execute_acceptance(task, timeout=1)
        self.assertEqual(timed_out, [{"cmd": "python3 -c pass",
                                      "exit": 124,
                                      "output_tail": "command timed out"}])
        with patch("demo.router.subprocess.run",
                   side_effect=FileNotFoundError(2, "missing executable")):
            failed = execute_acceptance(task)
        self.assertEqual(failed[0]["exit"], 127)
        self.assertIn("command failed to start", failed[0]["output_tail"])
        self.assertEqual(failed[0]["cmd"], task["acceptance"][0]["cmd"])

    def test_execute_acceptance_decodes_timeout_output_bytes_safely(self):
        task = {"status": "doing", "acceptance":
                [{"cmd": "python3 -c pass"}]}
        timeout_error = TimeoutExpired("python3", 1,
                                       output=b"partial:\xff",
                                       stderr=b":stderr")
        with patch("demo.router.subprocess.run", side_effect=timeout_error):
            evidence = execute_acceptance(task, timeout=1)
        self.assertEqual(evidence[0]["exit"], 124)
        self.assertEqual(evidence[0]["output_tail"],
                         "partial:\ufffd:stderrcommand timed out")

    def test_execute_acceptance_combines_and_limits_output_tail(self):
        task = {"status": "claimed", "acceptance":
                [{"cmd": "python3 -c pass"}]}
        result = CompletedProcess("python3", 7, stdout="a" * 1600,
                                  stderr="b" * 800)
        with patch("demo.router.subprocess.run", return_value=result):
            evidence = execute_acceptance(task)
        self.assertEqual(evidence[0]["exit"], 7)
        self.assertEqual(len(evidence[0]["output_tail"]), 2000)
        self.assertEqual(evidence[0]["output_tail"], "a" * 1200 + "b" * 800)

    def test_execute_acceptance_continues_after_one_command_failure(self):
        task = {"status": "doing", "acceptance": [
            {"cmd": "first"}, {"cmd": "second"}]}
        successful = CompletedProcess("second", 0, stdout="ok", stderr="")
        with patch("demo.router.subprocess.run",
                   side_effect=[TimeoutExpired("first", 1), successful]):
            evidence = execute_acceptance(task, timeout=1)
        self.assertEqual([item["cmd"] for item in evidence], ["first", "second"])
        self.assertEqual(evidence[0]["exit"], 124)
        self.assertEqual(evidence[1], {"cmd": "second", "exit": 0,
                                       "output_tail": "ok"})
        with patch("demo.router.subprocess.run",
                   side_effect=[FileNotFoundError(2, "first missing"), successful]):
            evidence = execute_acceptance(task)
        self.assertEqual([item["exit"] for item in evidence], [127, 0])
        self.assertEqual(evidence[1]["output_tail"], "ok")

    def test_execute_acceptance_normalizes_non_string_process_output(self):
        task = {"status": "claimed", "acceptance":
                [{"cmd": "odd-output"}]}
        result = CompletedProcess("odd-output", 0, stdout=None, stderr=42)
        with patch("demo.router.subprocess.run", return_value=result):
            evidence = execute_acceptance(task)
        self.assertEqual(evidence[0]["output_tail"], "42")
        result = CompletedProcess("odd-output", 0, stdout=b"left:\xff",
                                  stderr=b"right")
        with patch("demo.router.subprocess.run", return_value=result):
            evidence = execute_acceptance(task)
        self.assertEqual(evidence[0]["output_tail"], "left:\ufffdright")

    def test_execute_acceptance_records_parse_error_and_continues(self):
        task = {"status": "doing", "acceptance": [
            {"cmd": "python3 -c 'unterminated"},
            {"cmd": "second"},
        ]}
        successful = CompletedProcess("second", 0, stdout="ok", stderr="")
        with patch("demo.router.subprocess.run", return_value=successful) as run:
            evidence = execute_acceptance(task)
        self.assertEqual(evidence[0]["exit"], 2)
        self.assertIn("command parse failed", evidence[0]["output_tail"])
        self.assertEqual(evidence[1], {"cmd": "second", "exit": 0,
                                       "output_tail": "ok"})
        run.assert_called_once()

    def test_verify_task_matches_every_acceptance_predicate(self):
        task = {"id": "T-0001", "status": "doing",
                "acceptance": [{"cmd": "check", "expect_exit": 0,
                                "expect_contains": "OK"}]}
        evidence = [{"cmd": "check", "exit": 0, "output_tail": "OK"}]
        reviewed = verify_task(task, evidence)
        self.assertEqual(reviewed["status"], "review")
        self.assertEqual(reviewed["evidence"], evidence)
        self.assertEqual(task["status"], "doing")

    def test_verify_task_rejects_missing_or_failed_evidence(self):
        task = {"id": "T-0001", "status": "claimed",
                "acceptance": [{"cmd": "check", "expect_exit": 0,
                                "expect_contains": "OK"}]}
        with self.assertRaisesRegex(ValueError, "evidence"):
            verify_task(task, [])
        with self.assertRaisesRegex(ValueError, "evidence"):
            verify_task(task, [{"cmd": "check", "exit": 1,
                                "output_tail": "failed"}])
        with self.assertRaises(ValueError):
            verify_task({**task, "status": "pending"},
                        [{"cmd": "check", "exit": 0, "output_tail": ""}])
        with self.assertRaisesRegex(ValueError, "evidence"):
            verify_task(task, [{"cmd": "check", "exit": True,
                                "output_tail": "OK"}])
        with self.assertRaisesRegex(ValueError, "evidence"):
            verify_task(task, [{"cmd": "check", "exit": 0,
                                "output_tail": "missing marker"}])

    def test_claim_requires_active_parent_and_done_dependencies(self):
        parent = {"id": "T-0001", "level": 1, "status": "pending"}
        dependency = {"id": "T-0003", "status": "doing"}
        child = {"id": "T-0002", "level": 2, "parent": "T-0001",
                 "deps": ["T-0003"], "status": "pending"}
        with self.assertRaisesRegex(ValueError, "parent"):
            claim_task(child, [parent, dependency])
        parent["status"] = "doing"
        with self.assertRaisesRegex(ValueError, "dependency"):
            claim_task(child, [parent, dependency])
        dependency["status"] = "done"
        claimed = claim_task(child, [parent, dependency])
        self.assertEqual(claimed["status"], "claimed")
        self.assertEqual(child["status"], "pending")

    def test_claim_rejects_missing_dependency_and_repeated_claim(self):
        task = {"id": "T-0001", "level": 1, "status": "pending",
                "deps": ["T-9999"]}
        with self.assertRaisesRegex(ValueError, "dependency"):
            claim_task(task, [])
        task["deps"] = []
        claimed = claim_task(task, [])
        self.assertEqual(claimed["status"], "claimed")
        with self.assertRaisesRegex(ValueError, "pending"):
            claim_task(claimed, [])
        for deps in (None, "T-9999", [{}]):
            with self.subTest(deps=deps), self.assertRaises(ValueError):
                claim_task({**task, "deps": deps}, [])

    def test_subtask_assignment_checks_level_parent_and_owner(self):
        parent = {"id": "T-0001", "level": 1, "domain": "开发",
                  "owner": "一级-开发"}
        child = {"id": "T-0002", "title": "implement slice", "level": 2,
                 "domain": "开发", "owner": "二级-开发-01", "parent": "T-0001",
                 "deps": [], "status": "pending", "acceptance": ["works"],
                 "created_at": "2026-12-17T00:00:00Z"}
        auth = {"mode": "auto", "rule_id": "dispatch", "approved_by": "lead"}
        self.assertEqual(assign_subtask(parent, child, auth)["owner"], "二级-开发-01")
        child["owner"] = "一级-开发"
        with self.assertRaises(ValueError):
            assign_subtask(parent, child, auth)
        child["owner"] = "二级-开发-01"
        child["parent"] = "T-9999"
        with self.assertRaises(ValueError):
            assign_subtask(parent, child, auth)

    def test_ticket_keeps_authorization_basis(self):
        fields = {"id": "T-0001", "title": "demo task", "level": 1,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0001",
                  "deps": [], "status": "pending", "acceptance": ["works"],
                  "created_at": "2026-12-17T00:00:00Z"}
        auth = {"mode": "auto", "rule_id": "issue-label", "approved_by": "rule-owner"}
        ticket = make_ticket(fields, auth)
        self.assertEqual(ticket["auth"], auth)
        self.assertNotIn("auth", fields)

    def test_ticket_rejects_missing_acceptance_or_invalid_id(self):
        fields = {"id": "bad", "title": "x", "level": 1, "domain": "开发",
                  "owner": "一级-开发", "parent": "G-0001", "deps": [],
                  "status": "pending", "acceptance": [], "created_at": "now"}
        with self.assertRaises(ValueError):
            make_ticket(fields, {"mode": "auto"})

    def test_ticket_rejects_wrong_field_types_and_incomplete_auth(self):
        fields = {"id": "T-0002", "title": "x", "level": True,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0001",
                  "deps": [], "status": "pending", "acceptance": ["works"],
                  "created_at": "2026-12-17T00:00:00Z"}
        auth = {"mode": "auto", "rule_id": "r1", "approved_by": "owner"}
        with self.assertRaises(ValueError):
            make_ticket(fields, auth)
        fields["level"] = 1
        with self.assertRaises(ValueError):
            make_ticket(fields, {"mode": "auto"})
        fields["id"] = "T-0001"
        with self.assertRaises(ValueError):
            make_ticket(fields, {"mode": "auto"})

    def test_observe_records_match_without_starting_work(self):
        result = assess("observe", matched=True, rule_id="issue-label")
        self.assertFalse(result["accepted"])
        self.assertEqual(result["event"]["decision"], "would-accept")
        self.assertEqual(result["event"]["rule_id"], "issue-label")

    def test_auto_accepts_matching_rule_only(self):
        self.assertTrue(assess("auto", matched=True)["accepted"])
        self.assertFalse(assess("auto", matched=False)["accepted"])

    def test_off_requires_explicit_instruction(self):
        self.assertTrue(assess("off", matched=True, explicit=True)["accepted"])
        self.assertFalse(assess("off", matched=True)["accepted"])

    def test_unknown_mode_rejected(self):
        with self.assertRaises(ValueError):
            assess("sometimes", matched=True)

    def test_only_authorized_trigger_creates_ticket(self):
        created = []
        fields = {"id": "T-0001", "title": "demo task", "level": 1,
                  "domain": "开发", "owner": "一级-开发", "parent": "G-0001",
                  "deps": [], "status": "pending", "acceptance": ["works"],
                  "created_at": "2026-12-17T00:00:00Z"}

        def create_ticket(authorization):
            ticket = make_ticket(fields, authorization)
            created.append(ticket)
            return ticket

        observe = route_trigger("observe", matched=True, create_ticket=create_ticket)
        rejected = route_trigger("auto", matched=False, create_ticket=create_ticket)
        self.assertIsNone(observe["ticket"])
        self.assertIsNone(rejected["ticket"])
        self.assertEqual(created, [])

        accepted = route_trigger("auto", matched=True, create_ticket=create_ticket,
                                 rule_id="issue-label", approved_by="rule-owner")
        self.assertEqual(accepted["ticket"]["id"], "T-0001")
        self.assertEqual(accepted["ticket"]["auth"],
                         {"mode": "auto", "rule_id": "issue-label",
                          "approved_by": "rule-owner"})
        self.assertEqual(len(created), 1)

    def test_ticket_creator_must_be_callable(self):
        with self.assertRaises(TypeError):
            route_trigger("auto", matched=True, create_ticket=None)


if __name__ == "__main__":
    unittest.main()
