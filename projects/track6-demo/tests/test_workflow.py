import json
import subprocess
import sys
import unittest
from decimal import Decimal
from fractions import Fraction
from subprocess import TimeoutExpired
from unittest.mock import patch

from demo.workflow import prepare_demo, run_demo
from demo.router import verify_task
from demo.delivery import validate_report
from demo.followup import route_followup
from demo.blackboard import chain_events, validate_events, verify_chain


class WorkflowTests(unittest.TestCase):
    def test_run_demo_executes_worker_and_records_done(self):
        result = run_demo("auto")
        child = result["tasks"][2]
        self.assertEqual(child["status"], "done")
        self.assertEqual(child["dispatchId"], 1)
        self.assertEqual(child["evidence"][0]["exit"], 0)
        self.assertIn("Ran 2 tests", child["evidence"][0]["output_tail"])
        self.assertEqual([e["type"] for e in result["blackboard"][-8:]],
                         ["claim", "progress", "claim", "progress",
                          "test", "review", "done", "deliver"])
        self.assertTrue(validate_report(result["delivery"]))
        attempt = {"taskId": child["id"], "dispatchId": child["dispatchId"]}
        delivered = json.loads(result["blackboard"][-1]["msg"])
        self.assertEqual({key: delivered[key] for key in ("taskId", "dispatchId")}, attempt)
        done_event = next(e for e in result["blackboard"] if e["type"] == "done")
        claim_event = next(e for e in result["blackboard"]
                           if e["type"] == "claim" and e["task"] == child["id"])
        self.assertEqual(json.loads(done_event["msg"]), attempt)
        self.assertEqual(json.loads(claim_event["msg"]), attempt)
        self.assertTrue(verify_chain(result["blackboard"]))

    def test_run_demo_rejects_completion_when_attempt_changes(self):
        def supersede_attempt(task, evidence):
            return verify_task({**task, "dispatchId": 2}, evidence)

        with patch("demo.workflow.verify_task", side_effect=supersede_attempt):
            result = run_demo("auto")
        self.assertEqual(result["tasks"][2]["status"], "review")
        self.assertEqual(result["tasks"][2]["dispatchId"], 2)
        self.assertFalse(any(e["type"] == "done" for e in result["blackboard"]))
        self.assertIn("completion rejected", result["blackboard"][-1]["msg"])
        self.assertTrue(verify_chain(result["blackboard"]))

    def test_followup_routes_directly_to_original_worker_and_attempt(self):
        result = run_demo("auto", followup_message="Please inspect one edge case")
        followup = result["followup"]
        self.assertEqual(followup["session"], "二级-开发-01")
        self.assertEqual(followup["type"], "followup")
        payload = json.loads(followup["msg"])
        self.assertEqual((payload["taskId"], payload["dispatchId"]),
                         (result["delivery"]["taskId"], result["delivery"]["dispatchId"]))
        self.assertEqual(result["blackboard"][-1]["type"], "followup")
        self.assertTrue(verify_chain(result["blackboard"]))

    def test_followup_rejects_blank_message_or_invalid_report(self):
        from demo.followup import route_followup
        result = run_demo("auto")
        with self.assertRaises(ValueError):
            route_followup(result["delivery"], "  ")
        with self.assertRaises(ValueError):
            route_followup({**result["delivery"], "dispatchId": True}, "retry")
        self.assertEqual([json.loads(line) for line in result["blackboard_jsonl"].splitlines()],
                         result["blackboard"])

    def test_followup_line_separators_round_trip_through_jsonl(self):
        message = "检查第一段\u0085第二段\u2028第三段\u2029第四段\n第五段"
        result = run_demo("auto", followup_message=message)
        lines = result["blackboard_jsonl"].splitlines()
        self.assertEqual(len(lines), len(result["blackboard"]))
        records = [json.loads(line) for line in lines]
        self.assertEqual(records, result["blackboard"])
        self.assertTrue(verify_chain(records))
        self.assertEqual(json.loads(records[-1]["msg"])["message"], message)

    def test_acceptance_output_line_separators_survive_delivery_jsonl(self):
        cmd = "python3 -m unittest discover -s demo/sample_tests"
        output = "验收输出\u0085分段\u2028继续\u2029结束"
        evidence = [{"cmd": cmd, "exit": 0, "output_tail": output}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        self.assertTrue(validate_report(result["delivery"]))
        self.assertEqual(result["delivery"]["evidence"], evidence)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(len(rows), len(result["blackboard"]))
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        self.assertEqual(json.loads(test_event["msg"]), evidence)
        self.assertEqual(json.loads(rows[-1]["msg"]), result["delivery"])

    def test_run_demo_rejected_trigger_never_executes(self):
        with patch("demo.workflow.execute_acceptance") as execute:
            for options in ({}, {"mode": "auto", "matched": False}):
                self.assertEqual(run_demo(**options)["tasks"], [])
            execute.assert_not_called()

    def test_run_demo_failed_verification_retains_evidence(self):
        cmd = "python3 -m unittest discover -s demo/sample_tests"
        evidence = [{"cmd": cmd, "exit": 1, "output_tail": "FAILED"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertEqual(result["tasks"][2]["evidence"], evidence)
        self.assertIn("rejected", result["blackboard"][-1]["msg"])
        self.assertTrue(verify_chain(result["blackboard"]))

    def test_command_timeout_and_startup_failure_are_recorded_without_delivery(self):
        failures = (
            (TimeoutExpired(["python3"], 1), 124, "command timed out"),
            (FileNotFoundError(2, "missing executable"), 127,
             "command failed to start"),
        )
        for error, exit_code, marker in failures:
            with self.subTest(exit=exit_code), \
                    patch("demo.router.subprocess.run", side_effect=error):
                result = run_demo("auto", followup_message="retry")
            task = result["tasks"][2]
            self.assertEqual(task["status"], "doing")
            self.assertEqual(task["evidence"][0]["exit"], exit_code)
            self.assertIn(marker, task["evidence"][0]["output_tail"])
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            test_event = next(row for row in rows if row["type"] == "test")
            self.assertEqual(json.loads(test_event["msg"]), task["evidence"])
            self.assertEqual(rows[-1]["type"], "review")
            self.assertIsNone(result["delivery"])
            self.assertIsNone(result["followup"])
            self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                 for row in rows))

    def test_parse_failure_evidence_is_recorded_without_delivery(self):
        evidence = [{"cmd": "python3 -c 'unterminated", "exit": 2,
                     "output_tail": "command parse failed: No closing quotation"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="retry parse")
        task = result["tasks"][2]
        self.assertEqual(task["status"], "doing")
        self.assertEqual(task["evidence"], evidence)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        self.assertEqual(json.loads(test_event["msg"]), evidence)
        self.assertEqual(rows[-1]["type"], "review")
        self.assertIsNone(result["delivery"])
        self.assertIsNone(result["followup"])

    def test_empty_or_malformed_evidence_is_recorded_and_rejected(self):
        cmd = "python3 -m unittest discover -s demo/sample_tests"
        malformed = (
            [], None, {"cmd": "bad"},
            [{"cmd": cmd, "output_tail": "missing exit"}],
            [{"cmd": cmd, "exit": True, "output_tail": "bool exit"}],
            [{"cmd": cmd, "exit": 0, "output_tail": None}],
            [{"cmd": cmd, "exit": 0, "output_tail": "ok"},
             {"cmd": cmd, "exit": 0, "output_tail": "duplicate"}],
        )
        for evidence in malformed:
            with self.subTest(evidence=evidence), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto", followup_message="retry evidence")
            task = result["tasks"][2]
            self.assertEqual(task["status"], "doing")
            self.assertEqual(task["evidence"], evidence)
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            test_event = next(row for row in rows if row["type"] == "test")
            self.assertEqual(json.loads(test_event["msg"]), evidence)
            self.assertEqual(rows[-1]["type"], "review")
            self.assertIn("rejected", rows[-1]["msg"])
            self.assertIsNone(result["delivery"])
            self.assertIsNone(result["followup"])

    def test_unserializable_evidence_is_stringified_for_test_event(self):
        marker = object()
        evidence = [{"cmd": "odd", "exit": marker,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="retry")
        task = result["tasks"][2]
        self.assertEqual(task["status"], "doing")
        self.assertIs(task["evidence"][0]["exit"], marker)
        with self.assertRaises(ValueError):
            verify_task(task, task["evidence"])
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        serialized = json.loads(test_event["msg"])
        self.assertEqual(serialized[0]["cmd"], "odd")
        self.assertEqual(serialized[0]["exit"], "<object object at <address>>")
        self.assertEqual(rows[-1]["type"], "review")
        self.assertFalse(any(row["type"] == "done" for row in rows))
        self.assertFalse(any(row["type"] == "deliver" for row in rows))
        self.assertFalse(any(row["type"] == "followup" for row in rows))
        self.assertIsNone(result["delivery"])
        self.assertIsNone(result["followup"])

    def test_evidence_stringification_error_uses_audit_fallback(self):
        class BadString:
            def __str__(self):
                raise RuntimeError("cannot stringify")

        marker = BadString()
        evidence = [{"cmd": "odd", "exit": marker,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="retry")
        task = result["tasks"][2]
        self.assertIs(task["evidence"][0]["exit"], marker)
        self.assertEqual(task["status"], "doing")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        self.assertEqual(json.loads(test_event["msg"])[0]["exit"],
                         "<unserializable BadString>")
        with self.assertRaises(ValueError):
            verify_task(task, task["evidence"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_nested_audit_fallback_round_trips_as_ascii_jsonl(self):
        class BadString:
            def __str__(self):
                raise RuntimeError("cannot stringify")

        marker = BadString()
        evidence = [{"cmd": "odd", "exit": {"nested": [marker]},
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertIs(task["evidence"][0]["exit"]["nested"][0], marker)
        self.assertTrue(result["blackboard_jsonl"].isascii())
        rows = [json.loads(line)
                for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        self.assertEqual(json.loads(test_event["msg"])[0]["exit"],
                         {"nested": ["<unserializable BadString>"]})
        with self.assertRaises(ValueError):
            verify_task(task, task["evidence"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_non_string_str_result_uses_audit_fallback(self):
        class NonString:
            def __str__(self):
                return 17

        marker = NonString()
        evidence = [{"cmd": "odd", "exit": marker,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertIs(task["evidence"][0]["exit"], marker)
        self.assertEqual(task["status"], "doing")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        self.assertEqual(json.loads(test_event["msg"])[0]["exit"],
                         "<unserializable NonString>")
        with self.assertRaises(ValueError):
            verify_task(task, task["evidence"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_circular_evidence_uses_audit_marker_without_crashing(self):
        evidence = [{"cmd": "odd", "exit": 0,
                     "output_tail": "bad evidence"}]
        evidence[0]["cycle"] = evidence
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertIs(task["evidence"][0]["cycle"], evidence)
        self.assertEqual(task["status"], "doing")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        serialized = json.loads(test_event["msg"])
        self.assertEqual(serialized[0]["cycle"],
                         "<unserializable CircularReference>")
        with self.assertRaises(ValueError):
            verify_task(task, task["evidence"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_circular_and_unstringifiable_values_keep_distinct_audit_markers(self):
        class BadString:
            def __str__(self):
                raise RuntimeError("cannot stringify")

        marker = BadString()
        item = {"cmd": "odd", "exit": marker,
                "output_tail": "bad evidence"}
        evidence = [item]
        item["cycle"] = evidence
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertIs(task["evidence"][0]["exit"], marker)
        self.assertIs(task["evidence"][0]["cycle"], evidence)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        serialized = json.loads(test_event["msg"])[0]
        self.assertEqual(serialized["exit"], "<unserializable BadString>")
        self.assertEqual(serialized["cycle"],
                         "<unserializable CircularReference>")
        with self.assertRaises(ValueError):
            verify_task(task, task["evidence"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_non_string_mapping_keys_do_not_collapse_in_audit_message(self):
        cmd = "python3 -m unittest discover -s demo/sample_tests"
        evidence = [{1: "integer key", "1": "string key",
                     "cmd": cmd, "exit": 1, "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertEqual(task["evidence"], evidence)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["<audit-mapping>"]
        labels = [(item["key"], item["value"]) for item in audited
                  if item["key"]["value"] == "1"]
        self.assertEqual(labels, [({"type": "int", "value": "1"},
                                   "integer key"),
                                  ({"type": "str", "value": "1"},
                                   "string key")])
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_non_string_mapping_with_cycle_keeps_audit_entries(self):
        evidence = [{"cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        nested = {1: "integer key", "cycle": evidence}
        evidence[0]["details"] = nested
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertIs(task["evidence"][0]["details"]["cycle"], evidence)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["details"]["<audit-mapping>"]
        self.assertEqual(audited[0]["key"], {"type": "int", "value": "1"})
        self.assertEqual(audited[0]["value"], "integer key")
        self.assertEqual(audited[1]["key"], {"type": "str", "value": "cycle"})
        self.assertEqual(audited[1]["value"],
                         "<unserializable CircularReference>")
        with self.assertRaises(ValueError):
            verify_task(task, task["evidence"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_nested_surrogate_mapping_collisions_keep_shared_and_cycle_records(self):
        shared = {"共享": ["value"]}
        inner_keys = ["内\ud800\\ud800", "内\\ud800\ud800", "内\\ud800\\ud800"]
        outer_keys = ["外\ud800\\ud800", "外\\ud800\ud800", "外\\ud800\\ud800"]
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                inner = dict.fromkeys(inner_keys[::-1] if reverse else inner_keys,
                                      shared)
                outer = dict.fromkeys(outer_keys[::-1] if reverse else outer_keys,
                                      inner)
                inner["回环"] = outer
                evidence = [{"cmd": "unexpected", "exit": 1,
                             "output_tail": "failed", "metadata": outer,
                             "shared_again": shared}]
                with patch("demo.workflow.execute_acceptance", return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                self.assertEqual(rows, result["blackboard"])
                self.assertTrue(verify_chain(rows))
                audited = json.loads(next(row["msg"] for row in rows
                                          if row["type"] == "test"))[0]
                outer_entries = audited["metadata"]["<audit-mapping>"]
                outer_keys_seen = [item["key"] for item in outer_entries]
                self.assertEqual(len({json.dumps(k, sort_keys=True)
                                      for k in outer_keys_seen}), 3)
                nested = outer_entries[0]["value"]
                nested_rows = nested["<audit-mapping>"]
                loop = next(item for item in nested_rows
                            if item["key"]["value"] == "回环")
                self.assertEqual(loop["value"],
                                 "<unserializable CircularReference>")
                inner_entries = [item for item in nested_rows
                                 if item["key"]["value"] != "回环"]
                self.assertEqual(len({json.dumps(item["key"], sort_keys=True)
                                      for item in inner_entries}), 3)
                self.assertTrue(all(item["value"] == {"共享": ["value"]}
                                    for item in inner_entries))
                self.assertEqual(audited["shared_again"], {"共享": ["value"]})
                self.assertIs(result["tasks"][2]["evidence"], evidence)
                self.assertIs(inner["回环"], outer)
                self.assertEqual(result["tasks"][2]["status"], "doing")
                self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                     for row in rows))

    def test_mapping_key_stringification_error_is_audited_safely(self):
        class BadKey:
            def __str__(self):
                raise RuntimeError("cannot stringify key")

        key = BadKey()
        evidence = [{key: "preserved value", "cmd": "odd",
                     "exit": 1, "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertIn(key, task["evidence"][0])
        self.assertEqual(task["evidence"][0][key], "preserved value")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["<audit-mapping>"]
        self.assertEqual(audited[0]["key"],
                         {"type": "BadKey",
                          "value": "<unserializable BadKey>"})
        self.assertEqual(audited[0]["value"], "preserved value")
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_duplicate_audit_key_markers_keep_all_mapping_entries(self):
        class BadKey:
            def __init__(self, value):
                self.value = value

            def __str__(self):
                raise RuntimeError("cannot stringify key")

        first, second = BadKey(1), BadKey(2)
        evidence = [{first: "first", second: "second",
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertEqual(task["evidence"][0][first], "first")
        self.assertEqual(task["evidence"][0][second], "second")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["<audit-mapping>"]
        bad_entries = [item for item in audited
                       if item["key"] == {"type": "BadKey",
                                             "value": "<unserializable BadKey>"}]
        self.assertEqual([item["value"] for item in bad_entries],
                         ["first", "second"])
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_nested_non_string_mapping_keys_preserve_order_and_types(self):
        nested = {1: {2: "deep integer"}, "outer": {3: "deep third"}}
        evidence = [{"cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence", "details": nested}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertIs(task["evidence"][0]["details"], nested)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        outer = json.loads(test_event["msg"])[0]["details"]["<audit-mapping>"]
        self.assertEqual(outer[0]["key"], {"type": "int", "value": "1"})
        inner = outer[0]["value"]["<audit-mapping>"]
        self.assertEqual(inner[0]["key"], {"type": "int", "value": "2"})
        self.assertEqual(inner[0]["value"], "deep integer")
        self.assertEqual(outer[1]["key"], {"type": "str", "value": "outer"})
        nested_value = outer[1]["value"]["<audit-mapping>"]
        self.assertEqual(nested_value[0]["key"], {"type": "int", "value": "3"})
        self.assertEqual(nested_value[0]["value"], "deep third")
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_composite_mapping_key_is_audited_stably(self):
        key = ("segment", 2, True)
        evidence = [{key: "composite value", "cmd": "odd",
                     "exit": 1, "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertEqual(task["evidence"][0][key], "composite value")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["<audit-mapping>"]
        self.assertEqual(audited[0]["key"],
                         {"type": "tuple", "value": "('segment', 2, True)",
                          "items": [{"type": "str", "value": "segment"},
                                    {"type": "int", "value": "2"},
                                    {"type": "bool", "value": "True"}]})
        self.assertEqual(audited[0]["value"], "composite value")
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_composite_key_with_unrepresentable_member_uses_type_marker(self):
        class BadRepr:
            def __repr__(self):
                raise RuntimeError("cannot represent key member")

        key = (BadRepr(), 2)
        evidence = [{key: "preserved composite value", "cmd": "odd",
                     "exit": 1, "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertEqual(task["evidence"][0][key], "preserved composite value")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["<audit-mapping>"]
        self.assertEqual(audited[0]["key"],
                         {"type": "tuple", "value": "<unserializable tuple>",
                          "items": [{"type": "BadRepr", "value": "<unserializable BadRepr>"},
                                    {"type": "int", "value": "2"}]})
        self.assertEqual(audited[0]["value"], "preserved composite value")
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_frozenset_mapping_key_audit_is_order_independent(self):
        messages = []
        for values in (("gamma", "alpha", "beta"),
                       ("beta", "gamma", "alpha")):
            key = frozenset(values)
            evidence = [{key: "frozen value", "cmd": "odd",
                         "exit": 1, "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            key_record = audited[0]["key"]
            self.assertEqual(key_record["type"], "frozenset")
            self.assertEqual([item["value"] for item in key_record["items"]],
                             ["alpha", "beta", "gamma"])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_frozenset_unstringifiable_member_uses_stable_marker(self):
        class BadRepr:
            def __hash__(self):
                return 41

            def __eq__(self, other):
                return isinstance(other, BadRepr)

            def __repr__(self):
                raise RuntimeError("cannot represent frozen member")

        messages = []
        for values in ((BadRepr(), "alpha"), ("alpha", BadRepr())):
            key = frozenset(values)
            evidence = [{key: "frozen value", "cmd": "odd",
                         "exit": 1, "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
            self.assertEqual(key_record["type"], "frozenset")
            self.assertEqual(key_record["items"], [
                {"type": "BadRepr",
                 "value": "<unserializable BadRepr>"},
                {"type": "str", "value": "alpha"}])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_nonfinite_float_values_use_json_safe_audit_markers(self):
        evidence = [{"cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence",
                     "nan": float("nan"),
                     "positive_inf": float("inf"),
                     "negative_inf": float("-inf")}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        self.assertNotIn("NaN", result["blackboard_jsonl"])
        self.assertNotIn("Infinity", result["blackboard_jsonl"])
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]
        self.assertEqual(audited["nan"], "<nonfinite float nan>")
        self.assertEqual(audited["positive_inf"], "<nonfinite float inf>")
        self.assertEqual(audited["negative_inf"], "<nonfinite float -inf>")
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_nonfinite_frozenset_key_member_uses_stable_marker(self):
        messages = []
        for values in ((float("inf"), "alpha"),
                       ("alpha", float("inf"))):
            key = frozenset(values)
            evidence = [{key: "frozen value", "cmd": "odd",
                         "exit": 1, "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
            self.assertEqual(key_record["items"], [
                {"type": "float", "value": "<nonfinite float inf>"},
                {"type": "str", "value": "alpha"}])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_composite_nonfinite_and_unstringifiable_markers_sort_by_type(self):
        class BadRepr:
            def __hash__(self):
                return 59

            def __eq__(self, other):
                return isinstance(other, BadRepr)

            def __repr__(self):
                raise RuntimeError("cannot represent composite member")

        messages = []
        values = (Decimal("NaN123"), float("inf"), BadRepr(),
                  "NaN123", "<nonfinite float inf>")
        for ordered in (values, tuple(reversed(values)),
                        (values[2], values[4], values[0], values[3], values[1])):
            key = frozenset(ordered)
            evidence = [{key: "composite frozen value", "cmd": "odd",
                         "exit": 1, "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
            self.assertEqual(key_record, {
                "type": "frozenset",
                "items": [
                    {"type": "BadRepr",
                     "value": "<unserializable BadRepr>"},
                    {"type": "Decimal", "value": "NaN123"},
                    {"type": "float", "value": "<nonfinite float inf>"},
                    {"type": "str", "value": "<nonfinite float inf>"},
                    {"type": "str", "value": "NaN123"},
                ],
            })
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])
        self.assertEqual(messages[1], messages[2])

    def test_shared_container_audit_copy_keeps_original_evidence_identity(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           Decimal("NaN1")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            Decimal("NaN2")))
        third = frozenset((Decimal("-Infinity"), float("-inf"),
                           "-Infinity"))
        shared = {
            "payloads": [Decimal("sNaN123"), Decimal("NaN123"),
                          float("nan"), Decimal("Infinity"),
                          float("inf"), "审 计\n副本 "],
            "cycle": None,
        }
        shared["cycle"] = shared
        cycle = {"shared": shared, "self": None}
        cycle["self"] = cycle
        nested = ([shared, (shared, cycle)], (cycle, [shared, shared]))
        evidence = [{first: nested, second: nested, third: nested,
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        original = result["tasks"][2]["evidence"][0]
        self.assertIs(original, evidence[0])
        keys = list(original)
        self.assertIs(keys[0], first)
        self.assertIs(keys[1], second)
        self.assertIs(keys[2], third)
        self.assertIs(original[first], nested)
        self.assertIs(nested[0][0], shared)
        self.assertIs(nested[0][1][1], cycle)
        self.assertIs(shared["cycle"], shared)
        self.assertIs(cycle["self"], cycle)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(event["msg"])[0]["<audit-mapping>"]
        audited_values = [item["value"] for item in audited
                          if item["key"]["type"] == "frozenset"]
        self.assertEqual(len(audited_values), 3)
        self.assertEqual(audited_values[0], audited_values[1])
        self.assertEqual(audited_values[1], audited_values[2])
        audit_text = json.dumps(audited_values, ensure_ascii=False)
        self.assertIn("<unserializable CircularReference>", audit_text)
        self.assertIn("\u2028", event["msg"])
        self.assertIn("\u2029", event["msg"])
        self.assertEqual(result["tasks"][2]["status"], "doing")

    def test_shared_container_audit_snapshot_survives_retry_and_followup(self):
        key = frozenset((Decimal("Infinity"), float("inf"), "Infinity"))
        shared = {"payloads": [Decimal("sNaN77"), float("nan"),
                               "复查\u2028 "], "cycle": None}
        shared["cycle"] = shared
        nested = [shared, (shared,)]
        evidence = [{key: nested, "cmd": "odd", "exit": 1,
                     "output_tail": "failed\n"}]
        success_evidence = [{"cmd": "python3 -m unittest discover -s demo/sample_tests",
                             "exit": 0, "output_tail": "ok"}]
        command = "python3 -m unittest discover -s demo/sample_tests"
        calls = []

        def retry_evidence(_task):
            calls.append(len(calls))
            return success_evidence if len(calls) == 2 else evidence

        with patch("demo.workflow.execute_acceptance", side_effect=retry_evidence):
            failed = run_demo("auto", followup_message="重试后复查")
            failed_evidence = failed["tasks"][2]["evidence"][0]
            failed_rows = [json.loads(line) for line in failed["blackboard_jsonl"].splitlines()]
            failed_test = next(row for row in failed_rows if row["type"] == "test")
            failed_message = failed_test["msg"]
            succeeded = run_demo("auto", followup_message="重试后复查")
        self.assertEqual(calls, [0, 1])
        self.assertIs(failed_evidence, evidence[0])
        self.assertIs(succeeded["tasks"][2]["evidence"][0], success_evidence[0])
        self.assertIs(evidence[0][key], nested)
        self.assertIs(nested[0], shared)
        self.assertIs(shared["cycle"], shared)
        self.assertEqual(failed["tasks"][2]["status"], "doing")
        self.assertIsNone(failed["followup"])
        self.assertIn("odd", failed_message)
        self.assertIn("<unserializable CircularReference>", failed_message)
        self.assertIn("\u2028", failed_message)
        self.assertIn("\u2029", failed_message)
        self.assertTrue(verify_chain(failed_rows))
        succeeded_rows = [json.loads(line) for line in succeeded["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(succeeded_rows))
        self.assertEqual(succeeded["tasks"][2]["status"], "done")
        self.assertEqual(json.loads(succeeded_rows[-1]["msg"])["message"], "重试后复查")

    def test_shared_container_audit_repeated_failures_isolate_evidence_identity(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        evidences = []
        payloads = ("NaN123", "NaN456", "NaN789")
        for index in range(3):
            key = frozenset((Decimal("Infinity"), float("inf"),
                             Decimal(payloads[index])))
            shared = {"payload": [Decimal("sNaN9"), float("nan"),
                                    "重试\u2028\u2029"], "cycle": None}
            shared["cycle"] = shared
            nested = [shared, (shared,)]
            evidences.append([{key: nested, "cmd": command, "exit": 1,
                               "output_tail": "failed"}])
        messages = []
        results = []
        with patch("demo.workflow.execute_acceptance", side_effect=evidences):
            for evidence in evidences:
                result = run_demo("auto")
                results.append(result)
                self.assertIs(result["tasks"][2]["evidence"][0], evidence[0])
                self.assertEqual(result["tasks"][2]["status"], "doing")
                rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                messages.append(event["msg"])
                self.assertIn("<unserializable CircularReference>", event["msg"])
                self.assertIn("\u2028", event["msg"])
                self.assertIn("\u2029", event["msg"])
        self.assertIsNot(results[0]["tasks"][2]["evidence"][0],
                         results[1]["tasks"][2]["evidence"][0])
        self.assertIsNot(results[1]["tasks"][2]["evidence"][0],
                         results[2]["tasks"][2]["evidence"][0])
        self.assertEqual(messages[0], messages[1].replace(payloads[1], payloads[0]))
        self.assertEqual(messages[1], messages[2].replace(payloads[2], payloads[1]))

    def test_shared_container_failed_retry_history_does_not_pollute_delivery_followup(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        failures = []
        for index in range(2):
            shared = {"payload": [Decimal("sNaN321"), float("nan"),
                                    "失败\u2028\u2029"], "cycle": None}
            shared["cycle"] = shared
            key = frozenset((Decimal("Infinity"), float("inf"),
                             Decimal(f"NaN{index + 4}56")))
            failures.append([{key: [shared, (shared,)], "cmd": command,
                              "exit": 1, "output_tail": f"failed-{index}"}])
        success = [{"cmd": command, "exit": 0, "output_tail": "passed"}]
        calls = []

        def attempts(_task):
            index = len(calls)
            calls.append(index)
            return failures[index] if index < len(failures) else success

        results = []
        with patch("demo.workflow.execute_acceptance", side_effect=attempts):
            results.append(run_demo("auto", followup_message="最终复查"))
            results.append(run_demo("auto", followup_message="最终复查"))
            results.append(run_demo("auto", followup_message="最终复查"))
        self.assertEqual(calls, [0, 1, 2])
        failure_messages = []
        for result, evidence in zip(results[:2], failures):
            self.assertIs(result["tasks"][2]["evidence"][0], evidence[0])
            self.assertEqual(result["tasks"][2]["status"], "doing")
            self.assertIsNone(result["delivery"])
            self.assertIsNone(result["followup"])
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            failure_messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
        final = results[2]
        self.assertIs(final["tasks"][2]["evidence"][0], success[0])
        self.assertEqual(final["tasks"][2]["status"], "done")
        final_rows = [json.loads(line) for line in final["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(final_rows))
        final_messages = [row["msg"] for row in final_rows if row["type"] in {"deliver", "followup"}]
        self.assertTrue(final_messages)
        self.assertTrue(all("failed-" not in message and "失败" not in message
                            for message in final_messages))
        self.assertEqual(json.loads(final_rows[-1]["msg"])["message"], "最终复查")
        self.assertTrue(all("<unserializable CircularReference>" in message
                            for message in failure_messages))

    def test_shared_container_retry_composite_key_order_stays_stable_for_followup(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        shared = {"payload": [Decimal("sNaN654"), float("nan"),
                               "顺序\u2028\u2029"], "cycle": None}
        shared["cycle"] = shared
        nested = [shared, (shared,)]
        key_members = ((Decimal("Infinity"), float("inf"), Decimal("NaN123")),
                       (float("-inf"), Decimal("-Infinity"), "-Infinity"))
        keys = [frozenset(members) for members in key_members]
        failures = []
        for order in (keys, keys):
            failures.append([{order[0]: nested, order[1]: nested, "cmd": command,
                              "exit": 1, "output_tail": "failed"}])
        success = [{"cmd": command, "exit": 0, "output_tail": "passed"}]
        calls = []

        def attempts(_task):
            index = len(calls)
            calls.append(index)
            return failures[index] if index < 2 else success

        with patch("demo.workflow.execute_acceptance", side_effect=attempts):
            first = run_demo("auto")
            second = run_demo("auto")
            final = run_demo("auto", followup_message="复核键顺序")
        self.assertEqual(calls, [0, 1, 2])
        self.assertIs(first["tasks"][2]["evidence"][0][keys[0]], nested)
        self.assertIs(second["tasks"][2]["evidence"][0][keys[1]], nested)
        first_rows = [json.loads(line) for line in first["blackboard_jsonl"].splitlines()]
        second_rows = [json.loads(line) for line in second["blackboard_jsonl"].splitlines()]
        first_msg = next(row["msg"] for row in first_rows if row["type"] == "test")
        second_msg = next(row["msg"] for row in second_rows if row["type"] == "test")
        self.assertEqual(first_msg, second_msg)
        self.assertTrue(verify_chain(first_rows))
        self.assertTrue(verify_chain(second_rows))
        final_rows = [json.loads(line) for line in final["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(final_rows))
        self.assertEqual(final["tasks"][2]["status"], "done")
        self.assertEqual(json.loads(final_rows[-1]["msg"])["message"], "复核键顺序")

    def test_shared_container_retry_changed_key_order_is_explicit_and_followup_clean(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        shared = {"payload": [Decimal("sNaN777"), float("nan"),
                               "顺序变更\u2028\u2029"], "cycle": None}
        shared["cycle"] = shared
        nested = [shared, (shared,)]
        positive = frozenset((Decimal("Infinity"), float("inf"), Decimal("NaN1")))
        negative = frozenset((Decimal("-Infinity"), float("-inf"), "-Infinity"))
        first_failure = [{positive: nested, negative: nested, "cmd": command,
                          "exit": 1, "output_tail": "failed-first"}]
        second_failure = [{negative: nested, positive: nested, "cmd": command,
                           "exit": 1, "output_tail": "failed-second"}]
        success = [{"cmd": command, "exit": 0, "output_tail": "passed"}]
        attempts = [first_failure, second_failure, success]
        with patch("demo.workflow.execute_acceptance", side_effect=attempts):
            first = run_demo("auto")
            second = run_demo("auto")
            final = run_demo("auto", followup_message="确认顺序")
        first_original = first["tasks"][2]["evidence"][0]
        second_original = second["tasks"][2]["evidence"][0]
        self.assertIs(first_original[positive], nested)
        self.assertIs(second_original[negative], nested)
        self.assertIsNot(first_original, second_original)
        first_rows = [json.loads(line) for line in first["blackboard_jsonl"].splitlines()]
        second_rows = [json.loads(line) for line in second["blackboard_jsonl"].splitlines()]
        first_msg = next(row["msg"] for row in first_rows if row["type"] == "test")
        second_msg = next(row["msg"] for row in second_rows if row["type"] == "test")
        self.assertNotEqual(first_msg, second_msg)
        first_keys = [item["key"] for item in json.loads(first_msg)[0]["<audit-mapping>"]
                      if item["key"]["type"] == "frozenset"]
        second_keys = [item["key"] for item in json.loads(second_msg)[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
        self.assertEqual(first_keys, [second_keys[1], second_keys[0]])
        self.assertTrue(verify_chain(first_rows))
        self.assertTrue(verify_chain(second_rows))
        final_rows = [json.loads(line) for line in final["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(final_rows))
        self.assertEqual(final["tasks"][2]["status"], "done")
        final_delivery = next(row["msg"] for row in final_rows if row["type"] == "deliver")
        final_followup = final_rows[-1]["msg"]
        self.assertNotIn("failed-first", final_delivery)
        self.assertNotIn("failed-second", final_delivery)
        self.assertNotIn("顺序变更", final_delivery)
        self.assertEqual(json.loads(final_followup)["message"], "确认顺序")

    def test_shared_container_retry_order_history_and_delivery_stay_long_term_consistent(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        shared = {"payload": [Decimal("sNaN888"), float("nan"),
                               "长期\u2028\u2029"], "cycle": None}
        shared["cycle"] = shared
        nested = [shared, (shared,)]
        positive = frozenset((Decimal("Infinity"), float("inf"), Decimal("NaN8")))
        negative = frozenset((Decimal("-Infinity"), float("-inf"), "-Infinity"))
        attempts = [
            [{positive: nested, negative: nested, "cmd": command, "exit": 1,
              "output_tail": "failed-a"}],
            [{negative: nested, positive: nested, "cmd": command, "exit": 1,
              "output_tail": "failed-b"}],
            [{positive: nested, negative: nested, "cmd": command, "exit": 1,
              "output_tail": "failed-c"}],
            [{"cmd": command, "exit": 0, "output_tail": "passed"}],
        ]
        calls = []

        def execute(_task):
            index = len(calls)
            calls.append(index)
            return attempts[index]

        with patch("demo.workflow.execute_acceptance", side_effect=execute):
            results = [run_demo("auto") for _ in range(3)]
            final = run_demo("auto", followup_message="最终长期复查")
        self.assertEqual(calls, [0, 1, 2, 3])
        history_messages = []
        history_orders = []
        for result, evidence in zip(results, attempts[:3]):
            self.assertIs(result["tasks"][2]["evidence"][0], evidence[0])
            self.assertEqual(result["tasks"][2]["status"], "doing")
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            message = next(row["msg"] for row in rows if row["type"] == "test")
            history_messages.append(message)
            history_orders.append([item["key"] for item in json.loads(message)[0]["<audit-mapping>"]
                                  if item["key"]["type"] == "frozenset"])
            self.assertIn("<unserializable CircularReference>", message)
        self.assertEqual(history_orders[0], history_orders[2])
        self.assertNotEqual(history_orders[0], history_orders[1])
        final_rows = [json.loads(line) for line in final["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(final_rows))
        self.assertEqual(final["tasks"][2]["status"], "done")
        delivery = json.loads(next(row["msg"] for row in final_rows if row["type"] == "deliver"))
        self.assertEqual(delivery["evidence"], attempts[3])
        self.assertNotIn("failed-a", json.dumps(delivery, ensure_ascii=False))
        self.assertNotIn("failed-b", json.dumps(delivery, ensure_ascii=False))
        self.assertNotIn("failed-c", json.dumps(delivery, ensure_ascii=False))
        self.assertEqual(json.loads(final_rows[-1]["msg"])["message"], "最终长期复查")

    def test_repeated_failure_success_sequence_keeps_audit_and_delivery_payloads_stable(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        positive = frozenset((Decimal("Infinity"), float("inf"), Decimal("NaN321")))
        negative = frozenset((Decimal("-Infinity"), float("-inf"), "-Infinity"))

        def run_sequence():
            shared = {"payload": [Decimal("sNaN42"), float("nan"),
                                    "重复序列\u2028\u2029"], "cycle": None}
            shared["cycle"] = shared
            nested = [shared, (shared,)]
            evidence = [
                [{positive: nested, negative: nested, "cmd": command,
                  "exit": 1, "output_tail": "failed-a"}],
                [{negative: nested, positive: nested, "cmd": command,
                  "exit": 1, "output_tail": "failed-b"}],
                [{"cmd": command, "exit": 0, "output_tail": "passed"}],
            ]
            with patch("demo.workflow.execute_acceptance", side_effect=evidence):
                failures = [run_demo("auto") for _ in range(2)]
                success = run_demo("auto", followup_message="重复序列复查")
            return failures, success, evidence

        first_failures, first_success, first_evidence = run_sequence()
        second_failures, second_success, second_evidence = run_sequence()
        for left, right in zip(first_failures, second_failures):
            left_rows = [json.loads(line) for line in left["blackboard_jsonl"].splitlines()]
            right_rows = [json.loads(line) for line in right["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(left_rows))
            self.assertTrue(verify_chain(right_rows))
            left_test = next(row["msg"] for row in left_rows if row["type"] == "test")
            right_test = next(row["msg"] for row in right_rows if row["type"] == "test")
            self.assertEqual(left_test, right_test)
        self.assertIs(first_failures[0]["tasks"][2]["evidence"][0], first_evidence[0][0])
        self.assertIs(second_failures[0]["tasks"][2]["evidence"][0], second_evidence[0][0])
        self.assertIsNot(first_evidence[0][0], second_evidence[0][0])
        first_rows = [json.loads(line) for line in first_success["blackboard_jsonl"].splitlines()]
        second_rows = [json.loads(line) for line in second_success["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(first_rows))
        self.assertTrue(verify_chain(second_rows))
        for event_type in ("test", "deliver", "followup"):
            left = next(row["msg"] for row in first_rows if row["type"] == event_type)
            right = next(row["msg"] for row in second_rows if row["type"] == event_type)
            if event_type == "deliver":
                left_report, right_report = json.loads(left), json.loads(right)
                left_report.pop("delivered_at")
                right_report.pop("delivered_at")
                left, right = json.dumps(left_report, ensure_ascii=False), json.dumps(right_report, ensure_ascii=False)
            self.assertEqual(left, right)
        self.assertEqual(first_success["tasks"][2]["evidence"], first_evidence[2])
        self.assertEqual(second_success["tasks"][2]["evidence"], second_evidence[2])

    def test_later_caller_mutation_cannot_change_recorded_audit_or_delivery_snapshot(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        shared = {"payload": [Decimal("sNaN12"), "before\u2028\u2029"],
                  "cycle": None}
        shared["cycle"] = shared
        key = frozenset((Decimal("Infinity"), float("inf"), Decimal("NaN2")))
        failed_evidence = [{key: shared, "cmd": command, "exit": 1,
                            "output_tail": "failure-before"}]
        with patch("demo.workflow.execute_acceptance", return_value=failed_evidence):
            failed = run_demo("auto")
        failed_rows = [json.loads(line) for line in failed["blackboard_jsonl"].splitlines()]
        failed_event = next(row for row in failed_rows if row["type"] == "test")
        recorded_audit = failed_event["msg"]
        shared["payload"].append("caller-mutated")
        failed_evidence[0]["output_tail"] = "failure-after"
        self.assertIs(failed["tasks"][2]["evidence"][0], failed_evidence[0])
        self.assertIn("before", recorded_audit)
        self.assertNotIn("caller-mutated", recorded_audit)
        self.assertNotIn("failure-after", recorded_audit)
        self.assertTrue(verify_chain(failed_rows))

        success_evidence = [{"cmd": command, "exit": 0,
                            "output_tail": "success-before"}]
        with patch("demo.workflow.execute_acceptance", return_value=success_evidence):
            delivered = run_demo("auto", followup_message="快照复核")
        delivery_snapshot = json.loads(json.dumps(delivered["delivery"]))
        delivered_rows = [json.loads(line) for line in delivered["blackboard_jsonl"].splitlines()]
        deliver_message = next(row["msg"] for row in delivered_rows if row["type"] == "deliver")
        success_evidence[0]["output_tail"] = "success-after"
        self.assertEqual(delivered["delivery"], delivery_snapshot)
        self.assertEqual(json.loads(deliver_message), delivery_snapshot)
        self.assertNotIn("success-after", deliver_message)
        self.assertTrue(verify_chain(delivered_rows))
        self.assertEqual(json.loads(delivered_rows[-1]["msg"])["message"], "快照复核")

    def test_nested_delivery_evidence_snapshot_survives_task_mutation_and_followup(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        nested_metadata = {"levels": [{"items": ["before", {"state": "ready"}]}]}
        evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                     "metadata": nested_metadata}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="核对嵌套快照")
        report_snapshot = json.loads(json.dumps(result["delivery"]))
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        delivery_message = next(row["msg"] for row in rows if row["type"] == "deliver")
        followup_message = rows[-1]["msg"]
        task_item = result["tasks"][2]["evidence"][0]
        self.assertIs(task_item["metadata"], nested_metadata)
        nested_metadata["levels"][0]["items"][1]["state"] = "caller-mutated"
        nested_metadata["levels"].append({"items": ["extra"]})
        self.assertEqual(result["delivery"], report_snapshot)
        self.assertEqual(json.loads(delivery_message), report_snapshot)
        self.assertNotIn("caller-mutated", delivery_message)
        self.assertNotIn("caller-mutated", followup_message)
        self.assertEqual(json.loads(followup_message)["message"], "核对嵌套快照")
        self.assertTrue(verify_chain(rows))

    def test_delivery_deepcopy_preserves_shared_nested_identity_without_aliasing_input(self):
        command = "python3 -m unittest discover -s demo/sample_tests"
        shared_child = {"items": ["original"]}
        metadata = {"left": shared_child, "right": shared_child}
        evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                     "metadata": metadata}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="共享关系复核")
        report_metadata = result["delivery"]["evidence"][0]["metadata"]
        self.assertIs(report_metadata["left"], report_metadata["right"])
        self.assertIsNot(report_metadata["left"], shared_child)
        self.assertIsNot(report_metadata["left"]["items"], shared_child["items"])
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        delivery_message = next(row["msg"] for row in rows if row["type"] == "deliver")
        shared_child["items"].append("caller-change")
        self.assertEqual(report_metadata["left"]["items"], ["original"])
        report_metadata["left"]["items"].append("report-change")
        self.assertEqual(report_metadata["right"]["items"],
                         ["original", "report-change"])
        self.assertNotIn("caller-change", delivery_message)
        self.assertNotIn("report-change", delivery_message)
        self.assertTrue(verify_chain(rows))

    def test_delivery_preserves_aliases_crossing_acceptance_and_evidence(self):
        shared_metadata = {"audit": ["same-object"]}
        command = "python3 -m unittest discover -s demo/sample_tests"

        def acceptance_with_shared_metadata(task):
            task["acceptance"][0]["metadata"] = shared_metadata
            return [{"cmd": command, "exit": 0, "output_tail": "passed",
                     "metadata": shared_metadata}]

        with patch("demo.workflow.execute_acceptance", side_effect=acceptance_with_shared_metadata):
            result = run_demo("auto", followup_message="跨字段复核")
        report = result["delivery"]
        acceptance_metadata = report["acceptance"][0]["metadata"]
        evidence_metadata = report["evidence"][0]["metadata"]
        self.assertIs(acceptance_metadata, evidence_metadata)
        self.assertIsNot(acceptance_metadata, shared_metadata)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        delivery_message = json.loads(next(row["msg"] for row in rows if row["type"] == "deliver"))
        shared_metadata["audit"].append("caller-change")
        self.assertEqual(acceptance_metadata["audit"], ["same-object"])
        self.assertEqual(evidence_metadata["audit"], ["same-object"])
        self.assertEqual(delivery_message["acceptance"][0]["metadata"],
                         delivery_message["evidence"][0]["metadata"])
        self.assertNotIn("caller-change", json.dumps(delivery_message))
        self.assertEqual(json.loads(rows[-1]["msg"])["message"], "跨字段复核")
        self.assertTrue(verify_chain(rows))

    def test_delivery_copy_failure_and_review_failure_leave_no_partial_report(self):
        from demo.delivery import build_report

        class CopyFailure:
            def __deepcopy__(self, memo):
                raise RuntimeError("snapshot unavailable")

        command = "python3 -m unittest discover -s demo/sample_tests"
        bad_copy = CopyFailure()
        task = {"id": "T-0002", "dispatchId": 1, "status": "done",
                "title": "task", "owner": "二级-开发-01",
                "acceptance": [{"cmd": command, "expect_exit": 0}],
                "evidence": [{"cmd": command, "exit": 0,
                               "output_tail": "passed", "extra": bad_copy}],
                "auth": {"rule_id": "demo-rule"}}
        original_evidence = task["evidence"]
        with self.assertRaisesRegex(RuntimeError, "snapshot unavailable"):
            build_report(task)
        self.assertEqual(task["status"], "done")
        self.assertIs(task["evidence"], original_evidence)
        self.assertIs(task["evidence"][0]["extra"], bad_copy)

        rejected_evidence = [{"cmd": command, "exit": 1,
                              "output_tail": "failed", "extra": bad_copy}]
        with patch("demo.workflow.execute_acceptance", return_value=rejected_evidence), \
                patch("demo.workflow.build_report") as build:
            result = run_demo("auto")
        build.assert_not_called()
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertIsNone(result["delivery"])
        self.assertIs(result["tasks"][2]["evidence"][0], rejected_evidence[0])
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_run_demo_copy_failure_is_recorded_without_partial_delivery(self):
        import demo.workflow as workflow

        class CopyFailure:
            def __deepcopy__(self, memo):
                raise RuntimeError("cannot snapshot evidence")

        command = "python3 -m unittest discover -s demo/sample_tests"
        evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                     "metadata": CopyFailure()}]
        chain_calls = []
        real_require_chain = workflow._require_chain

        def capture_chain(events):
            chain_calls.append(events)
            return real_require_chain(events)

        with patch("demo.workflow.execute_acceptance", return_value=evidence), \
                patch("demo.workflow._require_chain", side_effect=capture_chain):
            result = run_demo("auto", followup_message="never-routed")
        self.assertEqual(len(chain_calls), 2)
        self.assertEqual([event["type"] for event in chain_calls[0]],
                         ["trigger", "assess", "progress", "progress", "progress"])
        self.assertEqual(evidence[0]["exit"], 0)
        self.assertIsInstance(evidence[0]["metadata"], CopyFailure)
        self.assertEqual(result["tasks"][2]["status"], "done")
        self.assertIsNone(result["delivery"])
        self.assertIsNone(result["followup"])
        self.assertEqual(result["blackboard"][-1]["type"], "note")
        self.assertIn("delivery rejected: cannot snapshot evidence",
                      result["blackboard"][-1]["msg"])
        self.assertFalse(any(event["type"] == "deliver"
                             for event in result["blackboard"]))
        self.assertTrue(verify_chain(result["blackboard"]))

    def test_delivery_rejected_note_handles_control_chars_and_broken_exception_string(self):
        class BrokenStringError(Exception):
            def __str__(self):
                raise RuntimeError("broken exception string")

        class BrokenStringAndReprError(Exception):
            def __str__(self):
                raise RuntimeError("broken string")

            def __repr__(self):
                raise RuntimeError("broken repr")

        class CopyFailure:
            def __init__(self, error):
                self.error = error

            def __deepcopy__(self, memo):
                raise self.error

        command = "python3 -m unittest discover -s demo/sample_tests"
        errors = (ValueError("snapshot\u2028failed\nline"),
                  BrokenStringError(), BrokenStringAndReprError())
        notes = []
        for error in errors:
            evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                         "metadata": CopyFailure(error)}]
            with self.subTest(error_type=type(error).__name__), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto", followup_message="not-routed")
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(result["blackboard_jsonl"].isascii())
            self.assertTrue(verify_chain(rows))
            note = rows[-1]
            self.assertEqual(note["type"], "note")
            self.assertIn("delivery rejected:", note["msg"])
            notes.append(note["msg"])
            self.assertFalse(any(row["type"] in {"deliver", "followup"}
                                 for row in rows))
        self.assertIn("snapshot\u2028failed\nline", notes[0])
        self.assertIn("<unserializable BrokenStringError>", notes[1])
        self.assertIn("<unserializable BrokenStringAndReprError>", notes[2])

    def test_delivery_note_unicode_separator_exception_type_survives_jsonl(self):
        BrokenUnicodeError = type("Broken\u2028Error", (Exception,), {
            "__str__": lambda self: (_ for _ in ()).throw(RuntimeError("broken")),
            "__repr__": lambda self: (_ for _ in ()).throw(RuntimeError("broken repr")),
        })

        class CopyFailure:
            def __deepcopy__(self, memo):
                raise BrokenUnicodeError()

        command = "python3 -m unittest discover -s demo/sample_tests"
        evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                     "metadata": CopyFailure()}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="not-routed")
        note = result["blackboard"][-1]
        self.assertEqual(note["type"], "note")
        self.assertIn("<unserializable Broken\u2028Error>", note["msg"])
        self.assertTrue(result["blackboard_jsonl"].isascii())
        self.assertIn("\\u2028", result["blackboard_jsonl"])
        self.assertNotIn("\u2028", result["blackboard_jsonl"])
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))

    def test_delivery_note_additional_unicode_separators_survive_jsonl(self):
        class CopyFailure:
            def __init__(self, error_type):
                self.error_type = error_type

            def __deepcopy__(self, memo):
                raise self.error_type()

        command = "python3 -m unittest discover -s demo/sample_tests"
        for separator in ("\u0085", "\u2029"):
            error_type = type(f"Broken{separator}Error", (Exception,), {
                "__str__": lambda self: (_ for _ in ()).throw(RuntimeError("broken")),
                "__repr__": lambda self: (_ for _ in ()).throw(RuntimeError("broken repr")),
            })
            evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                         "metadata": CopyFailure(error_type)}]
            with self.subTest(separator=hex(ord(separator))), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto", followup_message="not-routed")
            note = result["blackboard"][-1]
            self.assertIn(f"<unserializable Broken{separator}Error>", note["msg"])
            self.assertTrue(result["blackboard_jsonl"].isascii())
            escaped = json.dumps(separator, ensure_ascii=True)[1:-1]
            self.assertIn(escaped, result["blackboard_jsonl"])
            self.assertNotIn(separator, result["blackboard_jsonl"])
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))

    def test_delivery_note_multiple_unicode_separators_keep_single_jsonl_record(self):
        message = "snapshot\u0085middle\u2028next\u2029line\nend"
        class CopyFailure:
            def __deepcopy__(self, memo):
                raise ValueError(message)

        command = "python3 -m unittest discover -s demo/sample_tests"
        evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                     "metadata": CopyFailure()}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="not-routed")
        note = result["blackboard"][-1]
        self.assertIn(message, note["msg"])
        self.assertTrue(result["blackboard_jsonl"].isascii())
        rows = result["blackboard_jsonl"].splitlines()
        self.assertEqual(len(rows), len(result["blackboard"]))
        records = [json.loads(line) for line in rows]
        self.assertEqual(records, result["blackboard"])
        self.assertTrue(verify_chain(records))
        self.assertEqual(records[-1]["msg"], note["msg"])

    def test_delivery_note_lone_surrogate_is_rejected_without_partial_result(self):
        class CopyFailure:
            def __deepcopy__(self, memo):
                raise ValueError("snapshot\ud800failed")

        command = "python3 -m unittest discover -s demo/sample_tests"
        evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                     "metadata": CopyFailure()}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto", followup_message="not-routed")
        self.assertEqual(result["blackboard"][-1]["type"], "note")
        self.assertIn("snapshot\\ud800failed", result["blackboard"][-1]["msg"])
        self.assertNotIn("\ud800", result["blackboard"][-1]["msg"])
        self.assertTrue(result["blackboard_jsonl"].isascii())
        rows = result["blackboard_jsonl"].splitlines()
        self.assertEqual(len(rows), len(result["blackboard"]))
        records = [json.loads(line) for line in rows]
        self.assertEqual(records, result["blackboard"])
        self.assertTrue(verify_chain(records))
        self.assertIsNone(result["delivery"])
        self.assertIsNone(result["followup"])

    def test_nested_evidence_surrogates_are_audited_as_safe_escape_text(self):
        composite_key = ("part\ud800key", 7)
        evidence = [{
            "cmd": "unexpected", "exit": 1,
            "output_tail": "bad\ud800output",
            "nested\ud800key": {"value": "inner\ud800value"},
            composite_key: "composite\ud800value",
        }]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(result["blackboard_jsonl"].isascii())
        self.assertTrue(verify_chain(rows))
        audited = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))
        entries = audited[0]["<audit-mapping>"]
        nested = next(item for item in entries
                      if item["key"]["type"] == "str"
                      and item["key"]["value"] == "nested\\ud800key")
        self.assertEqual(nested["value"]["value"], "inner\\ud800value")
        composite = next(item for item in entries
                         if item["key"]["type"] == "tuple")
        self.assertIn("\\ud800", composite["key"]["value"])
        self.assertIn("composite\\ud800value", composite["value"])
        self.assertEqual(result["tasks"][2]["evidence"], evidence)

    def test_nested_surrogate_escape_key_collision_preserves_both_entries(self):
        colliding = {"bad\ud800key": "surrogate value",
                     "bad\\ud800key": "literal escape value"}
        evidence = [{"cmd": "unexpected", "exit": 1,
                     "output_tail": "failed", "metadata": colliding}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        audited = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))
        outer = audited[0]["metadata"]
        entries = outer["<audit-mapping>"]
        self.assertEqual(len(entries), 2)
        self.assertEqual({item["value"] for item in entries},
                         {"surrogate value", "literal escape value"})
        surrogate = next(item for item in entries
                         if "surrogate_codes" in item["key"])
        self.assertEqual(surrogate["key"]["surrogate_codes"], [0xD800])

    def test_nested_mapping_audit_distinguishes_surrogate_positions(self):
        keys = ["前😀\ud800\\ud800", "前😀\\ud800\ud800", "前😀\\ud800\\ud800"]
        expected = [
            {"type": "str", "value": "前😀\\ud800\\ud800",
             "surrogate_codes": [0xD800], "surrogate_positions": [2]},
            {"type": "str", "value": "前😀\\ud800\\ud800",
             "surrogate_codes": [0xD800], "surrogate_positions": [8]},
            {"type": "str", "value": "前😀\\ud800\\ud800"},
        ]
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                ordered = keys[::-1] if reverse else keys
                metadata = dict.fromkeys(ordered, "same payload")
                evidence = [{"cmd": "unexpected", "exit": 1,
                             "output_tail": "failed", "metadata": metadata,
                             "ordinary": {"键😀": "unchanged"}}]
                with patch("demo.workflow.execute_acceptance", return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                self.assertEqual(rows, result["blackboard"])
                self.assertTrue(verify_chain(rows))
                audited = json.loads(next(row["msg"] for row in rows
                                          if row["type"] == "test"))[0]
                entries = audited["metadata"]["<audit-mapping>"]
                records = [item["key"] for item in entries]
                self.assertEqual(len({json.dumps(key, sort_keys=True)
                                      for key in records}), 3)
                self.assertEqual(records, expected[::-1] if reverse else expected)
                self.assertEqual([item["value"] for item in entries], ["same payload"] * 3)
                self.assertEqual(audited["ordinary"], {"键😀": "unchanged"})
                self.assertIs(result["tasks"][2]["evidence"], evidence)
                self.assertEqual(list(metadata), ordered)
                self.assertEqual(result["tasks"][2]["status"], "doing")
                self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                     for row in rows))

    def test_nested_composite_keys_preserve_surrogate_member_metadata(self):
        tuple_keys = [("prefix\ud800tail", 1), ("prefix\\ud800tail", 1),
                      ("pre\ud800fix\\ud800", 1)]
        set_key = frozenset(("member\ud800", "member\\ud800", 9))
        inner = {key: "tuple" for key in tuple_keys}
        inner[set_key] = "set"
        outer_keys = ["outer\ud800\\ud800", "outer\\ud800\ud800",
                      "outer\\ud800\\ud800"]
        outer = dict.fromkeys(outer_keys, inner)
        outer["cycle"] = outer
        evidence = [{"cmd": "unexpected", "exit": 1,
                     "output_tail": "failed", "metadata": outer}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        audit = json.loads(next(row["msg"] for row in rows
                                if row["type"] == "test"))[0]["metadata"]["<audit-mapping>"]
        nested = audit[0]["value"]["<audit-mapping>"]
        records = [item["key"] for item in nested]
        tuples = [record for record in records if record["type"] == "tuple"]
        self.assertEqual(len(tuples), 3)
        self.assertEqual(len({json.dumps(record, sort_keys=True) for record in tuples}), 3)
        self.assertTrue(all(record["items"][0]["type"] == "str"
                            for record in tuples))
        self.assertTrue(any("surrogate_positions" in record["items"][0]
                            for record in tuples))
        fset = next(record for record in records if record["type"] == "frozenset")
        strings = [item for item in fset["items"] if item["type"] == "str"]
        self.assertEqual(len(strings), 2)
        self.assertEqual(sum("surrogate_positions" in item for item in strings), 1)
        cycle = next(item for item in audit if item["key"]["value"] == "cycle")
        self.assertEqual(cycle["value"], "<unserializable CircularReference>")
        self.assertIs(outer["cycle"], outer)
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_composite_keys_distinguish_surrogate_from_literal_escape(self):
        evidence = [{
            ("part\ud800key", 7): "surrogate composite",
            ("part\\ud800key", 7): "literal escape composite",
            "cmd": "unexpected", "exit": 1, "output_tail": "failed",
        }]
        messages = []
        for _ in range(2):
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composites = [item for item in entries
                          if item["key"]["type"] == "tuple"]
            self.assertEqual(len(composites), 2)
            self.assertEqual({item["value"] for item in composites},
                             {"surrogate composite",
                              "literal escape composite"})
            self.assertEqual(len({item["key"]["value"]
                                  for item in composites}), 2)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_frozenset_key_distinguishes_surrogate_and_literal_escape_members(self):
        key = frozenset(("member\ud800", "member\\ud800", 3))
        evidence = [{key: "frozenset payload", "cmd": "unexpected",
                     "exit": 1, "output_tail": "failed"}]
        messages = []
        for _ in range(2):
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            mapping = json.loads(event["msg"])[0]["<audit-mapping>"]
            entry = next(item for item in mapping
                         if item["key"]["type"] == "frozenset")
            strings = [item for item in entry["key"]["items"]
                       if item["type"] == "str"]
            self.assertEqual(len(strings), 2)
            self.assertEqual({item["value"] for item in strings},
                             {"member\\ud800"})
            self.assertEqual(sum("surrogate_codes" in item for item in strings), 1)
            self.assertEqual(next(item["surrogate_codes"] for item in strings
                                  if "surrogate_codes" in item), [0xD800])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_frozenset_multiple_surrogate_members_have_stable_audit_order(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

members = ["member\ud800", "member\\ud800", "member\udfff", "member\\udfff",
           "member\ud800\udfff", "member\\ud800\\udfff"]
messages = []
for ordered in (members, members[::-1], members[2:] + members[:2]):
    key = frozenset(ordered)
    evidence = [{key: "payload", "cmd": "unexpected", "exit": 1,
                 "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert len(key) == 6 and next(iter(evidence[0])) is key
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=True)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)
        mapping = json.loads(messages[0])[0]["<audit-mapping>"]
        entry = next(item for item in mapping
                     if item["key"]["type"] == "frozenset")
        self.assertEqual(entry["key"]["items"], [
            {"type": "str", "value": "member\\ud800"},
            {"type": "str", "value": "member\\ud800", "surrogate_codes": [0xD800],
             "surrogate_positions": [6]},
            {"type": "str", "value": "member\\ud800\\udfff"},
            {"type": "str", "value": "member\\ud800\\udfff",
             "surrogate_codes": [0xD800, 0xDFFF], "surrogate_positions": [6, 7]},
            {"type": "str", "value": "member\\udfff"},
            {"type": "str", "value": "member\\udfff", "surrogate_codes": [0xDFFF],
             "surrogate_positions": [6]},
        ])

    def test_frozenset_nested_tuple_records_sort_by_full_metadata(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

class SameRepr:
    def __init__(self, label): self.label = label
    __hash__ = object.__hash__
    def __repr__(self): return "SameRepr()"
    def __str__(self): return self.label

members = [(SameRepr("alpha"), "x\ud800"), (SameRepr("omega"), "x\ud800"),
           frozenset(("x\ud800", "x\\ud800"))]
messages = []
for ordered in (members, members[::-1]):
    key = frozenset(ordered)
    evidence = [{key: "value", "cmd": "unexpected", "exit": 1,
                 "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2, 17):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=True)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)
        mapping = json.loads(messages[0])[0]["<audit-mapping>"]
        items = next(item["key"]["items"] for item in mapping
                     if item["key"]["type"] == "frozenset")
        self.assertEqual([item["items"][0]["value"] for item in items
                          if item["type"] == "tuple"],
                         ["alpha", "omega"])
        nested = next(item for item in items if item["type"] == "frozenset")
        self.assertEqual(len(nested["items"]), 2)
        self.assertEqual(sum("surrogate_positions" in item
                             for item in nested["items"]), 1)

    def test_frozenset_sort_key_handles_nonfinite_and_same_named_types(self):
        script = r'''
import json
from decimal import Decimal
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

def make_type(label):
    return type("Twin", (), {
        "__hash__": object.__hash__,
        "__str__": lambda self: label,
    })

alpha, omega = make_type("alpha"), make_type("omega")
members = [(alpha(), float("nan"), Decimal("NaN17")),
           (omega(), float("nan"), Decimal("NaN17"))]
messages = []
for ordered in (members, members[::-1]):
    key = frozenset(ordered)
    evidence = [{key: "nested", "cmd": "unexpected", "exit": 1,
                 "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2, 31):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=True)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)
        entries = json.loads(messages[0])[0]["<audit-mapping>"]
        key_record = next(item["key"] for item in entries
                          if item["key"]["type"] == "frozenset")
        tuples = key_record["items"]
        self.assertTrue(all("<address>" in item["value"] for item in tuples))
        self.assertTrue(all("0x" not in item["value"] for item in tuples))
        self.assertEqual([item["items"][0]["value"] for item in tuples],
                         ["alpha", "omega"])
        self.assertEqual([item["items"][1]["value"] for item in tuples],
                         ["<nonfinite float nan>"] * 2)
        self.assertEqual([item["items"][2]["value"] for item in tuples],
                         ["NaN17"] * 2)

    def test_default_object_addresses_are_stable_in_nested_key_audit(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

class AddressValue:
    pass

key = frozenset((AddressValue(), (AddressValue(), "nested")))
evidence = [{key: "payload", "extra": AddressValue(), "cmd": "unexpected",
             "exit": 1, "output_tail": "failed"}]
with patch("demo.workflow.execute_acceptance", return_value=evidence):
    result = run_demo("auto")
rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
assert rows == result["blackboard"] and verify_chain(rows)
assert result["tasks"][2]["evidence"] is evidence
assert result["tasks"][2]["status"] == "doing"
assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
print(next(row["msg"] for row in rows if row["type"] == "test"))
'''
        messages = []
        for seed in (0, 1, 2, 31):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=True)
                messages.append(completed.stdout)
        self.assertEqual(len(set(messages)), 1)
        self.assertNotIn("0x", messages[0])
        self.assertIn("<address>", messages[0])

    def test_literal_object_address_text_is_preserved_during_audit(self):
        metadata = {"bad\ud800 object at 0xabc123": "surrogate object at 0xdef456",
                    "bad\\ud800 object at 0xabc123": "literal object at 0x987654"}
        evidence = [{"cmd": "unexpected", "exit": 1,
                     "output_tail": "failed", "metadata": metadata,
                     "plain": "plain object at 0xabcdef \\ud800"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        audited = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]
        self.assertEqual(audited["plain"], "plain object at 0xabcdef \\ud800")
        nested = audited["metadata"]["<audit-mapping>"]
        self.assertEqual({item["key"]["value"] for item in nested},
                         {"bad\\ud800 object at 0xabc123"})
        surrogate = next(item["key"] for item in nested
                         if "surrogate_codes" in item["key"])
        self.assertEqual(surrogate["surrogate_codes"], [0xD800])
        self.assertEqual({item["value"] for item in nested},
                         {"surrogate object at 0xdef456",
                          "literal object at 0x987654"})
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_custom_stringification_with_address_text_is_preserved(self):
        class CustomAddress:
            def __str__(self):
                return "reported object at 0xabc123"

        marker = CustomAddress()
        set_key = frozenset((marker, "marker"))
        tuple_key = (marker, 4)
        evidence = [{set_key: "set value", tuple_key: "tuple value",
                     "custom": marker, "cmd": "unexpected", "exit": 1,
                     "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audit = json.loads(event["msg"])[0]["<audit-mapping>"]
        custom = next(item for item in audit
                      if item["key"] == {"type": "str", "value": "custom"})
        self.assertEqual(custom["value"], "reported object at 0xabc123")
        set_record = next(item["key"] for item in audit
                          if item["key"]["type"] == "frozenset")
        self.assertIn("reported object at 0xabc123",
                      [item["value"] for item in set_record["items"]])
        tuple_record = next(item["key"] for item in audit
                            if item["key"]["type"] == "tuple")
        self.assertIn("<address>", tuple_record["value"])
        self.assertNotIn("0x", tuple_record["value"])
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_default_repr_preserves_address_text_in_type_names(self):
        for name in ("Plain", "Odd object at 0xabc> <inner>",
                     "Odd<inner>\nLine object at 0xdef>"):
            with self.subTest(type_name=name):
                marker = type(name, (), {"__module__": "audit_fixture"})()
                tuple_key = (marker, (marker,))
                set_key = frozenset((marker,))
                evidence = [{tuple_key: "tuple", set_key: "set", "marker": marker,
                             "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
                with patch("demo.workflow.execute_acceptance", return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                self.assertEqual(rows, result["blackboard"])
                self.assertTrue(verify_chain(rows))
                audit = json.loads(next(row["msg"] for row in rows
                                        if row["type"] == "test"))[0]["<audit-mapping>"]
                expected = f"<audit_fixture.{name} object at <address>>"
                marker_row = next(item for item in audit
                                  if item["key"].get("value") == "marker")
                self.assertEqual(marker_row["value"], expected)
                tuple_record = next(item["key"] for item in audit
                                    if item["key"]["type"] == "tuple")
                self.assertEqual(tuple_record["value"], f"({expected}, ({expected},))")
                set_record = next(item["key"] for item in audit
                                  if item["key"]["type"] == "frozenset")
                self.assertEqual(set_record["items"], [{"type": name, "value": expected}])
                self.assertIs(result["tasks"][2]["evidence"], evidence)
                self.assertEqual(result["tasks"][2]["status"], "doing")
                self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                     for row in rows))

    def test_shared_default_object_is_normalized_in_every_composite_key_path(self):
        for name in ("Shared", "Shared<address> object at 0xabc>"):
            messages = []
            for attempt in range(2):
                with self.subTest(type_name=name, attempt=attempt):
                    marker = type(name, (), {"__module__": "audit_fixture"})()
                    pair = (marker, marker)
                    key = (marker, marker, (marker, frozenset((marker,))),
                           frozenset((pair,)))
                    set_key = frozenset((marker, (marker,)))
                    evidence = [{key: "tuple", set_key: "set", "shared": marker,
                                 "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
                    with patch("demo.workflow.execute_acceptance", return_value=evidence):
                        result = run_demo("auto")
                    rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                    self.assertEqual(rows, result["blackboard"])
                    self.assertTrue(verify_chain(rows))
                    event = next(row for row in rows if row["type"] == "test")
                    audit = json.loads(event["msg"])[0]["<audit-mapping>"]
                    stable = f"<audit_fixture.{name} object at <address>>"
                    record = next(item["key"] for item in audit
                                  if item["key"]["type"] == "tuple")
                    self.assertEqual(record["value"],
                                     f"({stable}, {stable}, ({stable}, frozenset({{{stable}}})), "
                                     f"frozenset({{({stable}, {stable})}}))")
                    self.assertEqual(record["value"].count(stable), 6)
                    set_record = next(item["key"] for item in audit
                                      if item["key"]["type"] == "frozenset")
                    self.assertEqual(set_record["items"][0],
                                     {"type": name, "value": stable})
                    self.assertEqual(set_record["items"][1]["value"], f"({stable},)")
                    shared = next(item for item in audit
                                  if item["key"].get("value") == "shared")
                    self.assertEqual(shared["value"], stable)
                    self.assertIs(result["tasks"][2]["evidence"], evidence)
                    self.assertIs(key[0], key[1])
                    self.assertIs(next(iter(key[2][1])), marker)
                    self.assertIs(next(iter(key[3])), pair)
                    self.assertIs(pair[0], pair[1])
                    self.assertEqual(result["tasks"][2]["status"], "doing")
                    self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                         for row in rows))
                    messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_repr_substring_is_replaced_only_at_member_boundaries(self):
        import re

        first_type = type("First", (), {"__module__": "audit_fixture"})
        first = first_type()
        embedded_repr = object.__repr__(first)
        second_type = type(f"Second {embedded_repr}", (),
                           {"__module__": "audit_fixture"})
        second = second_type()
        key = (first, second)
        evidence = [{key: "payload", "cmd": "unexpected", "exit": 1,
                     "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entry = next(item for item in json.loads(next(row["msg"] for row in rows
                                                       if row["type"] == "test"))[0]["<audit-mapping>"]
                     if item["key"]["type"] == "tuple")

        def normalized(instance):
            value = object.__repr__(instance)
            return re.sub(r" object at 0x[0-9a-fA-F]+>$",
                          " object at <address>>", value)

        expected = f"({normalized(first)}, {normalized(second)})"
        self.assertEqual(entry["key"]["value"], expected)
        self.assertIn(embedded_repr, entry["key"]["value"])
        self.assertNotIn("0x", normalized(first))
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_recursive_tuple_repr_keeps_empty_nonfinite_and_error_formats(self):
        class BadRepr:
            def __repr__(self):
                raise RuntimeError("no representation")

        empty = ()
        single = (Decimal("NaN17"),)
        nested = ((float("inf"),), frozenset(),
                  (Decimal("NaN123"), frozenset((float("nan"),))))
        bad = (BadRepr(),)
        evidence = [{empty: "empty", single: "single", nested: "nested",
                     bad: "bad", "cmd": "unexpected", "exit": 1,
                     "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entries = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]["<audit-mapping>"]
        records = [item["key"] for item in entries if item["key"]["type"] == "tuple"]
        by_value = {record["value"]: record for record in records}
        self.assertEqual(by_value["()"]["items"], [])
        self.assertEqual(by_value["(Decimal('NaN17'),)"]["items"],
                         [{"type": "Decimal", "value": "NaN17"}])
        self.assertEqual(by_value[
            "((inf,), frozenset(), (Decimal('NaN123'), frozenset({nan})))"
        ]["items"][1], {"type": "frozenset", "items": []})
        self.assertEqual(by_value["<unserializable tuple>"]["items"],
                         [{"type": "BadRepr", "value": "<unserializable BadRepr>"}])
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_container_key_subclasses_keep_custom_repr_and_type(self):
        class TaggedTuple(tuple):
            def __repr__(self):
                return "tagged tuple object at 0xabc123"

        class TaggedFrozen(frozenset):
            def __repr__(self):
                return "tagged frozen object at 0xdef456"

        tuple_key = TaggedTuple(("member", 3))
        frozen_key = TaggedFrozen(("member", 4))
        evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                     "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entries = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]["<audit-mapping>"]
        records = {item["value"]: item["key"] for item in entries}
        tuple_record = records["tuple"]
        frozen_record = records["frozen"]
        self.assertEqual(tuple_record["type"], "TaggedTuple")
        self.assertEqual(tuple_record["value"], "tagged tuple object at 0xabc123")
        self.assertEqual(tuple_record["items"], [
            {"type": "str", "value": "member"}, {"type": "int", "value": "3"}])
        self.assertEqual(frozen_record["type"], "TaggedFrozen")
        self.assertEqual(frozen_record["value"], "tagged frozen object at 0xdef456")
        self.assertEqual(frozen_record["items"], [
            {"type": "int", "value": "4"}, {"type": "str", "value": "member"}])
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_container_subclass_repr_errors_keep_type_and_member_records(self):
        class BadTuple(tuple):
            def __repr__(self):
                raise RuntimeError("tuple repr failed")

        class BadFrozen(frozenset):
            def __repr__(self):
                raise RuntimeError("frozenset repr failed")

        tuple_key = BadTuple(("tuple member", 7))
        frozen_key = BadFrozen(("frozen member", 8))
        evidence = [{tuple_key: "tuple payload", frozen_key: "frozen payload",
                     "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entries = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]["<audit-mapping>"]
        records = {item["value"]: item["key"] for item in entries}
        self.assertEqual(records["tuple payload"], {
            "type": "BadTuple", "value": "<unserializable BadTuple>",
            "items": [{"type": "str", "value": "tuple member"},
                      {"type": "int", "value": "7"}],
        })
        self.assertEqual(records["frozen payload"], {
            "type": "BadFrozen", "value": "<unserializable BadFrozen>",
            "items": [{"type": "int", "value": "8"},
                      {"type": "str", "value": "frozen member"}],
        })
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_container_subclass_repr_non_string_uses_type_marker(self):
        class IntReprTuple(tuple):
            def __repr__(self):
                return 7

        class NoneReprFrozen(frozenset):
            def __repr__(self):
                return None

        tuple_key = IntReprTuple(("tuple member", 9))
        frozen_key = NoneReprFrozen(("frozen member", 5))
        evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                     "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        jsonl = result["blackboard_jsonl"]
        self.assertTrue(jsonl.isascii())
        rows = [json.loads(line) for line in jsonl.splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entries = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]["<audit-mapping>"]
        records = {item["value"]: item["key"] for item in entries}
        self.assertEqual(records["tuple"], {
            "type": "IntReprTuple", "value": "<unserializable IntReprTuple>",
            "items": [{"type": "str", "value": "tuple member"},
                      {"type": "int", "value": "9"}],
        })
        self.assertEqual(records["frozen"], {
            "type": "NoneReprFrozen", "value": "<unserializable NoneReprFrozen>",
            "items": [{"type": "int", "value": "5"},
                      {"type": "str", "value": "frozen member"}],
        })
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_container_subclass_repr_str_subclass_is_preserved_safely(self):
        class ReprText(str):
            pass

        class TextTuple(tuple):
            def __repr__(self):
                return ReprText("tuple\nrepr" + chr(0xD800) + chr(0x2028))

        class TextFrozen(frozenset):
            def __repr__(self):
                return ReprText("frozen\nrepr" + chr(0xDFFF) + chr(0x2029))

        member = "member\n" + chr(0xDFFF) + chr(0x2029)
        tuple_key = TextTuple((member, 2))
        frozen_key = TextFrozen((member, 3))
        self.assertIsInstance(repr(tuple_key), ReprText)
        self.assertIsInstance(repr(frozen_key), ReprText)
        evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                     "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        jsonl = result["blackboard_jsonl"]
        self.assertTrue(jsonl.isascii())
        rows = [json.loads(line) for line in jsonl.splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entries = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]["<audit-mapping>"]
        records = {item["value"]: item["key"] for item in entries}
        self.assertEqual(records["tuple"]["value"],
                         "tuple\nrepr" + chr(92) + "ud800" + chr(0x2028))
        self.assertEqual(records["frozen"]["value"],
                         "frozen\nrepr" + chr(92) + "udfff" + chr(0x2029))
        expected_member = "member\n" + chr(92) + "udfff" + chr(0x2029)
        self.assertEqual(records["tuple"]["items"], [
            {"type": "str", "value": expected_member,
             "surrogate_codes": [0xDFFF], "surrogate_positions": [7]},
            {"type": "int", "value": "2"},
        ])
        self.assertEqual(records["frozen"]["items"], [
            {"type": "int", "value": "3"},
            {"type": "str", "value": expected_member,
             "surrogate_codes": [0xDFFF], "surrogate_positions": [7]},
        ])
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_repr_text_encode_override_cannot_change_or_interrupt_audit(self):
        for behavior in ("raises", "rewrites", "returns-text",
                         "returns-bytes-subclass", "returns-length-trap"):
            with self.subTest(behavior=behavior):
                calls = []
                length_calls = []

                class ReprText(str):
                    def encode(self, *args, **kwargs):
                        calls.append(behavior)
                        if behavior == "raises":
                            raise RuntimeError("custom encode failed")
                        return b"rewritten"

                class RewrittenBytes(bytes):
                    def __len__(self):
                        length_calls.append("bytes")
                        raise RuntimeError("custom bytes length failed")

                class LengthTrap:
                    def __len__(self):
                        length_calls.append("object")
                        raise RuntimeError("custom length failed")

                    def decode(self, *args, **kwargs):
                        return "rewritten"

                if behavior == "returns-text":
                    ReprText.encode = lambda self, *args, **kwargs: calls.append(behavior) or "rewritten"
                elif behavior == "returns-bytes-subclass":
                    ReprText.encode = lambda self, *args, **kwargs: calls.append(behavior) or RewrittenBytes(b"rewritten")
                elif behavior == "returns-length-trap":
                    ReprText.encode = lambda self, *args, **kwargs: calls.append(behavior) or LengthTrap()

                text = ("repr\n" + chr(0) + chr(0x85) + chr(0xD800)
                        + chr(0x2028) + chr(0x2029) + "😀")

                class TextTuple(tuple):
                    def __repr__(self):
                        return ReprText(text)

                class TextFrozen(frozenset):
                    def __repr__(self):
                        return ReprText(text)

                tuple_key = TextTuple(("tuple member",))
                frozen_key = TextFrozen(("frozen member",))
                evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                             (tuple_key, frozen_key): "nested",
                             "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
                with patch("demo.workflow.execute_acceptance", return_value=evidence):
                    result = run_demo("auto", followup_message="retry")
                jsonl = result["blackboard_jsonl"]
                self.assertTrue(jsonl.isascii())
                self.assertEqual(len(jsonl.splitlines()), len(result["blackboard"]))
                rows = [json.loads(line) for line in jsonl.splitlines()]
                self.assertEqual(rows, result["blackboard"])
                self.assertTrue(verify_chain(rows))
                entries = json.loads(next(row["msg"] for row in rows
                                          if row["type"] == "test"))[0]["<audit-mapping>"]
                records = {item["value"]: item["key"] for item in entries}
                safe = ("repr\n" + chr(0) + chr(0x85) + chr(92) + "ud800"
                        + chr(0x2028) + chr(0x2029) + "😀")
                self.assertEqual(records["tuple"], {
                    "type": "TextTuple", "value": safe,
                    "items": [{"type": "str", "value": "tuple member"}],
                })
                self.assertEqual(records["frozen"], {
                    "type": "TextFrozen", "value": safe,
                    "items": [{"type": "str", "value": "frozen member"}],
                })
                self.assertEqual(records["nested"], {
                    "type": "tuple", "value": f"({safe}, {safe})",
                    "items": [records["tuple"], records["frozen"]],
                })
                self.assertEqual(calls, [])
                self.assertEqual(length_calls, [])
                self.assertIs(result["tasks"][2]["evidence"], evidence)
                self.assertEqual(result["tasks"][2]["status"], "doing")
                self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                     for row in rows))

    def test_default_addresses_and_repr_encode_isolation_do_not_interfere(self):
        for behavior in ("raises", "rewrites"):
            with self.subTest(behavior=behavior):
                calls = []

                class ReprText(str):
                    def encode(self, *args, **kwargs):
                        calls.append(behavior)
                        if behavior == "raises":
                            raise RuntimeError("custom encode failed")
                        return b"rewritten"

                text = "literal object at 0xabc123 <address>\n" + chr(0) + chr(0xD800)

                class TextTuple(tuple):
                    def __repr__(self):
                        return ReprText(text)

                class TextFrozen(frozenset):
                    def __repr__(self):
                        return ReprText(text)

                marker = type("AddressMarker", (), {"__module__": "audit_fixture"})()
                tuple_key = TextTuple(("member", marker))
                frozen_key = TextFrozen((marker, tuple_key))
                key = (marker, tuple_key, frozen_key, (marker,), frozenset((marker,)))
                evidence = [{key: "nested", "marker": marker,
                             "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
                with patch("demo.workflow.execute_acceptance", return_value=evidence):
                    result = run_demo("auto", followup_message="retry")
                jsonl = result["blackboard_jsonl"]
                self.assertTrue(jsonl.isascii())
                self.assertEqual(len(jsonl.splitlines()), len(result["blackboard"]))
                rows = [json.loads(line) for line in jsonl.splitlines()]
                self.assertEqual(rows, result["blackboard"])
                self.assertTrue(verify_chain(rows))
                entries = json.loads(next(row["msg"] for row in rows
                                          if row["type"] == "test"))[0]["<audit-mapping>"]
                records = {item["value"]: item["key"] for item in entries}
                stable = "<audit_fixture.AddressMarker object at <address>>"
                safe = "literal object at 0xabc123 <address>\n" + chr(0) + chr(92) + "ud800"
                marker_record = {"type": "AddressMarker", "value": stable}
                tuple_record = {"type": "TextTuple", "value": safe,
                                "items": [{"type": "str", "value": "member"}, marker_record]}
                frozen_record = {"type": "TextFrozen", "value": safe,
                                 "items": [marker_record, tuple_record]}
                self.assertEqual(records["nested"], {
                    "type": "tuple",
                    "value": f"({stable}, {safe}, {safe}, ({stable},), frozenset({{{stable}}}))",
                    "items": [marker_record, tuple_record, frozen_record,
                              {"type": "tuple", "value": f"({stable},)", "items": [marker_record]},
                              {"type": "frozenset", "items": [marker_record]}],
                })
                self.assertEqual(entries[1]["value"], stable)
                self.assertEqual(calls, [])
                self.assertIs(result["tasks"][2]["evidence"], evidence)
                self.assertIs(tuple_key[1], marker)
                self.assertEqual(result["tasks"][2]["status"], "doing")
                self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                     for row in rows))

    def test_address_type_names_and_repr_errors_keep_encode_isolation(self):
        self._check_address_type_names_and_repr_errors()

    def _check_address_type_names_and_repr_errors(self):
        messages = []
        for name in ("AddressMarker", "Address<odd> object at 0xabc>\n" + chr(0x2028)):
            for broken in (False, True):
                with self.subTest(type_name=name, broken=broken):
                    calls = []

                    class ReprText(str):
                        def encode(self, *args, **kwargs):
                            calls.append(True)
                            raise RuntimeError("encode override called")

                    class TextTuple(tuple):
                        def __repr__(self):
                            return ReprText("literal object at 0xabc\n" + chr(0xDFFF))

                    def fail_repr(self):
                        raise RuntimeError("repr unavailable")

                    attrs = {"__module__": "audit_fixture"}
                    if broken:
                        attrs["__repr__"] = fail_repr
                    marker = type(name, (), attrs)()
                    text_key = TextTuple(("member",))
                    evidence = [{marker: "direct", (marker, text_key): "combined",
                                 "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
                    with patch("demo.workflow.execute_acceptance", return_value=evidence):
                        result = run_demo("auto", followup_message="retry")
                    jsonl = result["blackboard_jsonl"]
                    self.assertTrue(jsonl.isascii())
                    self.assertEqual(len(jsonl.splitlines()), len(result["blackboard"]))
                    rows = [json.loads(line) for line in jsonl.splitlines()]
                    self.assertEqual(rows, result["blackboard"])
                    self.assertTrue(verify_chain(rows))
                    event = next(row for row in rows if row["type"] == "test")
                    entries = json.loads(event["msg"])[0]["<audit-mapping>"]
                    records = {item["value"]: item["key"] for item in entries}
                    value = (f"<unserializable {name}>" if broken else
                             f"<audit_fixture.{name} object at <address>>")
                    marker_record = {"type": name, "value": value}
                    safe_text = "literal object at 0xabc\n" + chr(92) + "udfff"
                    self.assertEqual(records["direct"], marker_record)
                    self.assertEqual(records["combined"], {
                        "type": "tuple",
                        "value": "<unserializable tuple>" if broken else f"({value}, {safe_text})",
                        "items": [marker_record, {
                            "type": "TextTuple", "value": safe_text,
                            "items": [{"type": "str", "value": "member"}],
                        }],
                    })
                    self.assertEqual(calls, [])
                    self.assertIs(result["tasks"][2]["evidence"], evidence)
                    self.assertEqual(result["tasks"][2]["status"], "doing")
                    self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                         for row in rows))
                    messages.append(event["msg"])
        return messages

    def test_address_type_names_and_repr_error_audits_are_hash_seed_stable(self):
        script = '''
import json
import sys
sys.path.insert(0, "tests")
from test_workflow import WorkflowTests
case = WorkflowTests()
print(json.dumps(case._check_address_type_names_and_repr_errors()))
'''
        snapshots = []
        for seed in (0, 1, 2, 71):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                messages = json.loads(completed.stdout)
                self.assertEqual(len(messages), 4)
                snapshots.append(messages)
        self.assertTrue(snapshots)
        for snapshot in snapshots[1:]:
            self.assertEqual(snapshot, snapshots[0])

    def test_repr_failure_snapshot_stays_separate_from_later_delivery(self):
        command = "python3 -m unittest discover -s demo/sample_tests"

        class BrokenKey(tuple):
            def __repr__(self):
                raise RuntimeError("broken repr should remain an audit marker")

        failure_key = BrokenKey(("failure-only-key",))
        failed_evidence = [{failure_key: "failure-only-evidence",
                            "cmd": command, "exit": 1,
                            "output_tail": "failure-only-output"}]
        with patch("demo.workflow.execute_acceptance", return_value=failed_evidence):
            failed = run_demo("auto", followup_message="retry after failure")
        failure_jsonl = failed["blackboard_jsonl"]
        failure_test_msg = next(row["msg"] for row in failed["blackboard"]
                                if row["type"] == "test")
        self.assertIn("<unserializable BrokenKey>", failure_test_msg)
        self.assertIn("failure-only-evidence", failure_test_msg)
        self.assertIs(failed["tasks"][2]["evidence"], failed_evidence)
        self.assertEqual(failed["tasks"][2]["status"], "doing")
        self.assertIsNone(failed["delivery"])
        self.assertIsNone(failed["followup"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in failed["blackboard"]))

        failed_evidence[0][failure_key] = "mutated-after-failure"
        failed_evidence[0]["output_tail"] = "mutated-output"
        successful_evidence = [{
            "cmd": command, "exit": 0, "output_tail": "success-only-evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=successful_evidence):
            delivered = run_demo("auto", followup_message="followup after recovery")

        self.assertEqual(failed["blackboard_jsonl"], failure_jsonl)
        self.assertEqual(next(row["msg"] for row in failed["blackboard"]
                              if row["type"] == "test"), failure_test_msg)
        self.assertTrue(verify_chain(failed["blackboard"]))
        self.assertTrue(verify_chain(delivered["blackboard"]))
        self.assertEqual(delivered["tasks"][2]["status"], "done")
        self.assertEqual(delivered["delivery"]["evidence"], successful_evidence)
        self.assertNotIn("failure-only-evidence", delivered["blackboard_jsonl"])
        self.assertNotIn("<unserializable BrokenKey>", delivered["blackboard_jsonl"])
        self.assertIn("success-only-evidence", delivered["blackboard_jsonl"])
        self.assertEqual(json.loads(delivered["followup"]["msg"]), {
            "taskId": delivered["tasks"][2]["id"], "dispatchId": 1,
            "message": "followup after recovery",
        })
        deliver_event = next(row for row in delivered["blackboard"]
                             if row["type"] == "deliver")
        self.assertEqual(json.loads(deliver_event["msg"]), delivered["delivery"])

    def _run_repr_failure_shared_metadata_recovery(self):
        command = "python3 -m unittest discover -s demo/sample_tests"

        class BrokenKey(tuple):
            def __repr__(self):
                raise RuntimeError("unavailable repr")

        shared_leaf = {"items": ["failure-state"]}
        shared = {"levels": [{"left": shared_leaf, "right": shared_leaf}]}
        failed_evidence = [{BrokenKey(("failure-key",)): "failure-only",
                            "cmd": command, "exit": 1, "output_tail": "failed",
                            "metadata": shared}]
        with patch("demo.workflow.execute_acceptance", return_value=failed_evidence):
            failed = run_demo("auto", followup_message="retry")
        failure_jsonl = failed["blackboard_jsonl"]
        failure_msg = next(row["msg"] for row in failed["blackboard"]
                           if row["type"] == "test")
        failure_entries = json.loads(failure_msg)[0]["<audit-mapping>"]
        failure_metadata = next(item["value"] for item in failure_entries
                                if item["key"].get("value") == "metadata")
        self.assertEqual(failure_metadata, {
            "levels": [{"left": {"items": ["failure-state"]},
                        "right": {"items": ["failure-state"]}}]})
        self.assertIn("<unserializable BrokenKey>", failure_msg)
        self.assertEqual(failed["tasks"][2]["status"], "doing")
        self.assertIsNone(failed["delivery"])
        self.assertIsNone(failed["followup"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in failed["blackboard"]))

        shared_leaf["items"][0] = "recovered-state"
        success_evidence = [{"cmd": command, "exit": 0, "output_tail": "passed",
                             "metadata": shared}]

        def execute_with_cross_field_alias(task):
            task["acceptance"][0]["metadata"] = shared_leaf
            return success_evidence

        with patch("demo.workflow.execute_acceptance", side_effect=execute_with_cross_field_alias):
            delivered = run_demo("auto", followup_message="verify recovery")
        report_snapshot = json.loads(json.dumps(delivered["delivery"]))
        success_jsonl = delivered["blackboard_jsonl"]
        success_msg = next(row["msg"] for row in delivered["blackboard"]
                           if row["type"] == "test")
        expected = {
            "levels": [{"left": {"items": ["recovered-state"]},
                        "right": {"items": ["recovered-state"]}}]}
        self.assertEqual(json.loads(success_msg)[0]["metadata"], expected)
        report_metadata = delivered["delivery"]["evidence"][0]["metadata"]
        self.assertEqual(report_metadata, expected)
        self.assertIsNot(report_metadata, shared)
        report_left = report_metadata["levels"][0]["left"]
        report_right = report_metadata["levels"][0]["right"]
        self.assertIs(report_left, report_right)
        self.assertIsNot(report_left, shared_leaf)
        self.assertIsNot(report_left["items"], shared_leaf["items"])
        report_acceptance_metadata = delivered["delivery"]["acceptance"][0]["metadata"]
        self.assertIs(report_acceptance_metadata, report_left)
        self.assertEqual(report_acceptance_metadata, {"items": ["recovered-state"]})

        restored_rows = [json.loads(line) for line in success_jsonl.splitlines()]
        restored_deliver_msg = next(row["msg"] for row in restored_rows
                                    if row["type"] == "deliver")
        restored_report = json.loads(restored_deliver_msg)
        restored_acceptance = restored_report["acceptance"][0]["metadata"]
        restored_evidence = restored_report["evidence"][0]["metadata"]
        self.assertEqual(restored_acceptance, restored_evidence["levels"][0]["left"])
        self.assertIsNot(restored_acceptance, restored_evidence["levels"][0]["left"])
        restored_followup = route_followup(
            restored_report, "continue after reload", task=delivered["tasks"][2],
            blackboard=restored_rows)
        self.assertEqual(restored_followup, {
            "session": delivered["delivery"]["worker"], "type": "followup",
            "task": delivered["delivery"]["taskId"],
            "msg": json.dumps({"taskId": delivered["delivery"]["taskId"],
                               "dispatchId": delivered["delivery"]["dispatchId"],
                               "message": "continue after reload"}, ensure_ascii=False),
        })
        for field in ("acceptance", "evidence"):
            with self.subTest(changed_field=field):
                changed_report = json.loads(restored_deliver_msg)
                metadata = changed_report[field][0]["metadata"]
                leaf = metadata if field == "acceptance" else metadata["levels"][0]["left"]
                leaf["items"].append("changed-after-reload")
                self.assertTrue(validate_report(changed_report))
                with self.assertRaisesRegex(ValueError, "delivery must match the current done task"):
                    route_followup(changed_report, "reject changed report",
                                   task=delivered["tasks"][2], blackboard=restored_rows)
                changed_task = {
                    **delivered["tasks"][2],
                    "acceptance": json.loads(json.dumps(changed_report["acceptance"])),
                    "evidence": json.loads(json.dumps(changed_report["evidence"])),
                }
                self.assertEqual(changed_task["acceptance"], changed_report["acceptance"])
                self.assertEqual(changed_task["evidence"], changed_report["evidence"])
                changed_snapshot = json.loads(json.dumps(changed_report))
                self.assertTrue(verify_chain(restored_rows))
                with self.assertRaisesRegex(ValueError, "^report must match the latest recorded delivery$"):
                    route_followup(changed_report, "reject jointly changed context",
                                   task=changed_task, blackboard=restored_rows)
                self.assertEqual(changed_report, changed_snapshot)
                self.assertEqual(changed_task["acceptance"], changed_snapshot["acceptance"])
                self.assertEqual(changed_task["evidence"], changed_snapshot["evidence"])
        self.assertEqual(restored_report, report_snapshot)
        self.assertEqual(restored_rows, delivered["blackboard"])
        self.assertTrue(verify_chain(restored_rows))
        self.assertEqual(route_followup(
            restored_report, "continue after reload", task=delivered["tasks"][2],
            blackboard=restored_rows), restored_followup)

        continued_rows = chain_events([
            *restored_rows, {"ts": restored_rows[-1]["ts"], **restored_followup}])
        self.assertIsNotNone(continued_rows)
        self.assertEqual(continued_rows[:-1], restored_rows)
        self.assertEqual(len(continued_rows), len(restored_rows) + 1)
        self.assertEqual(continued_rows[-1]["prev_hash"], restored_rows[-1]["hash"])
        self.assertEqual({key: continued_rows[-1][key] for key in restored_followup},
                         restored_followup)
        continued_jsonl = "\n".join(json.dumps(row, ensure_ascii=True)
                                    for row in continued_rows)
        self.assertTrue(continued_jsonl.isascii())
        self.assertTrue(continued_jsonl.startswith(success_jsonl + "\n"))
        continued_snapshot = [json.loads(line) for line in continued_jsonl.splitlines()]
        self.assertEqual(len(continued_jsonl.splitlines()), len(continued_rows))
        self.assertEqual(continued_snapshot, continued_rows)
        self.assertTrue(verify_chain(continued_snapshot))
        self.assertEqual(restored_rows, delivered["blackboard"])
        self.assertEqual(restored_report, report_snapshot)

        shared_leaf["items"][0] = "caller-mutated"
        shared["levels"].append({"left": {"items": ["after-delivery"]}})
        self.assertIs(failed["tasks"][2]["evidence"][0]["metadata"], shared)
        self.assertIs(delivered["tasks"][2]["evidence"][0]["metadata"], shared)
        self.assertIs(delivered["tasks"][2]["acceptance"][0]["metadata"], shared_leaf)
        self.assertEqual(failed["blackboard_jsonl"], failure_jsonl)
        self.assertEqual(delivered["blackboard_jsonl"], success_jsonl)
        self.assertEqual(delivered["delivery"], report_snapshot)
        self.assertEqual(continued_snapshot[:-1], delivered["blackboard"])
        self.assertEqual(json.loads(next(row["msg"] for row in continued_snapshot
                                         if row["type"] == "deliver")), report_snapshot)
        self.assertTrue(verify_chain(continued_snapshot))
        for result, message in ((failed, failure_msg), (delivered, success_msg)):
            self.assertEqual(next(row["msg"] for row in result["blackboard"]
                                  if row["type"] == "test"), message)
            self.assertTrue(result["blackboard_jsonl"].isascii())
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
        self.assertNotIn("failure-state", success_jsonl)
        self.assertNotIn("<unserializable BrokenKey>", success_jsonl)
        self.assertNotIn("caller-mutated", success_jsonl)
        self.assertEqual(delivered["tasks"][2]["status"], "done")
        self.assertEqual(report_left["items"], ["recovered-state"])
        self.assertIs(report_acceptance_metadata, report_right)
        self.assertEqual(report_acceptance_metadata["items"], ["recovered-state"])
        self.assertIs(report_metadata["levels"][0]["left"],
                      report_metadata["levels"][0]["right"])
        deliver_msg = next(row["msg"] for row in delivered["blackboard"]
                           if row["type"] == "deliver")
        self.assertEqual(json.loads(deliver_msg), report_snapshot)
        serialized_report = json.loads(deliver_msg)
        serialized_metadata = serialized_report["evidence"][0]["metadata"]
        self.assertEqual(serialized_metadata["levels"][0]["left"],
                         serialized_metadata["levels"][0]["right"])
        self.assertIsNot(serialized_metadata["levels"][0]["left"],
                         serialized_metadata["levels"][0]["right"])
        serialized_acceptance = serialized_report["acceptance"][0]["metadata"]
        self.assertEqual(serialized_acceptance, serialized_metadata["levels"][0]["left"])
        self.assertIsNot(serialized_acceptance, serialized_metadata["levels"][0]["left"])
        self.assertEqual(delivered["followup"]["session"], delivered["delivery"]["worker"])
        self.assertEqual(json.loads(delivered["followup"]["msg"]), {
            "taskId": delivered["delivery"]["taskId"],
            "dispatchId": delivered["delivery"]["dispatchId"],
            "message": "verify recovery",
        })
        followup_event = next(row for row in delivered["blackboard"]
                              if row["type"] == "followup")
        self.assertEqual(json.loads(followup_event["msg"]),
                         json.loads(delivered["followup"]["msg"]))
        alias_preserved = report_left is report_right
        alias_detached = report_left is not shared_leaf
        serialized_alias_values_equal = (
            serialized_metadata["levels"][0]["left"]
            == serialized_metadata["levels"][0]["right"])
        serialized_alias_identity_distinct = (
            serialized_metadata["levels"][0]["left"]
            is not serialized_metadata["levels"][0]["right"])
        self.assertTrue(alias_preserved and alias_detached)
        self.assertTrue(serialized_alias_values_equal and serialized_alias_identity_distinct)
        return {
            "failure_test": failure_msg,
            "failure_metadata": failure_metadata,
            "success_test": success_msg,
            "delivery": {key: value for key, value in report_snapshot.items()
                         if key != "delivered_at"},
            "followup": json.loads(delivered["followup"]["msg"]),
            "restored_followup": json.loads(restored_followup["msg"]),
            "delivery_alias_preserved": alias_preserved,
            "delivery_alias_detached": alias_detached,
            "serialized_alias_values_equal": serialized_alias_values_equal,
            "serialized_alias_identity_distinct": serialized_alias_identity_distinct,
            "cross_field_alias_preserved": report_acceptance_metadata is report_left,
            "cross_field_alias_detached": (
                report_acceptance_metadata is not shared_leaf
                and report_acceptance_metadata["items"] is not shared_leaf["items"]),
        }

    def test_repr_failure_recovery_with_shared_metadata_keeps_snapshots_isolated(self):
        self._run_repr_failure_shared_metadata_recovery()

    def test_repr_failure_shared_recovery_is_hash_seed_stable(self):
        script = """
import json
import sys
sys.path.insert(0, "tests")
from test_workflow import WorkflowTests
print(json.dumps(WorkflowTests()._run_repr_failure_shared_metadata_recovery(),
                 ensure_ascii=True))
"""
        snapshots = []
        for seed in (0, 1, 2, 71):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                snapshot = json.loads(completed.stdout)
                self.assertEqual(snapshot["failure_metadata"],
                                 {"levels": [{"left": {"items": ["failure-state"]},
                                              "right": {"items": ["failure-state"]}}]})
                self.assertIn("<unserializable BrokenKey>", snapshot["failure_test"])
                self.assertEqual(snapshot["delivery"]["evidence"][0]["metadata"],
                                 {"levels": [{"left": {"items": ["recovered-state"]},
                                              "right": {"items": ["recovered-state"]}}]})
                self.assertEqual(snapshot["followup"]["message"], "verify recovery")
                self.assertEqual(snapshot["restored_followup"], {
                    "taskId": snapshot["delivery"]["taskId"],
                    "dispatchId": snapshot["delivery"]["dispatchId"],
                    "message": "continue after reload",
                })
                self.assertTrue(snapshot["delivery_alias_preserved"])
                self.assertTrue(snapshot["delivery_alias_detached"])
                self.assertTrue(snapshot["serialized_alias_values_equal"])
                self.assertTrue(snapshot["serialized_alias_identity_distinct"])
                self.assertEqual(snapshot["delivery"]["acceptance"][0]["metadata"],
                                 {"items": ["recovered-state"]})
                self.assertTrue(snapshot["cross_field_alias_preserved"])
                self.assertTrue(snapshot["cross_field_alias_detached"])
                snapshots.append(snapshot)
        for snapshot in snapshots[1:]:
            self.assertEqual(snapshot, snapshots[0])

    def test_repr_encode_override_and_separator_text_are_hash_seed_stable(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

calls = []
literal = "literal object at 0xabc123 <address>"
class ReprText(str):
    def encode(self, *args, **kwargs):
        calls.append(True)
        return b"corrupted"
class TextTuple(tuple):
    def __repr__(self): return ReprText(literal + "tuple" + chr(0) + chr(0x85) + chr(0xD800) + chr(0x2028) + chr(0x2029))
class TextFrozen(frozenset):
    def __repr__(self): return ReprText(literal + "frozen" + chr(0) + chr(0x85) + chr(0xDFFF) + chr(0x2028) + chr(0x2029))

members = ["段" + chr(0x2028), "孤" + chr(0xDFFF), "行" + chr(0x2029)]
messages = []
for ordered in (members, members[::-1], members[1:] + members[:1]):
    marker = type("AddressMarker", (), {"__module__": "audit_fixture"})()
    tuple_key = TextTuple(("tuple member", marker))
    frozen_key = TextFrozen([marker, *ordered])
    nested_key = (marker, tuple_key, frozen_key, (marker,), frozenset((marker,)))
    evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                 nested_key: "nested",
                 "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    jsonl = result["blackboard_jsonl"]
    assert jsonl.isascii()
    rows = [json.loads(line) for line in jsonl.splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    entries = json.loads(next(row["msg"] for row in rows if row["type"] == "test"))[0]["<audit-mapping>"]
    records = {item["value"]: item["key"] for item in entries}
    safe_tuple = literal + "tuple" + chr(0) + chr(0x85) + chr(92) + "ud800" + chr(0x2028) + chr(0x2029)
    safe_frozen = literal + "frozen" + chr(0) + chr(0x85) + chr(92) + "udfff" + chr(0x2028) + chr(0x2029)
    raw_address = object.__repr__(marker)
    stable = raw_address[:raw_address.rfind("0x")] + "<address>>"
    marker_record = {"type": "AddressMarker", "value": stable}
    assert records["tuple"]["value"] == safe_tuple
    assert records["tuple"]["items"] == [{"type": "str", "value": "tuple member"}, marker_record]
    assert records["frozen"]["value"] == safe_frozen
    assert records["frozen"]["items"] == [
        marker_record,
        {"type": "str", "value": "孤" + chr(92) + "udfff", "surrogate_codes": [57343], "surrogate_positions": [1]},
        {"type": "str", "value": "段" + chr(0x2028)},
        {"type": "str", "value": "行" + chr(0x2029)},
    ]
    assert records["nested"] == {
        "type": "tuple",
        "value": f"({stable}, {safe_tuple}, {safe_frozen}, ({stable},), frozenset({{{stable}}}))",
        "items": [marker_record, records["tuple"], records["frozen"],
                  {"type": "tuple", "value": f"({stable},)", "items": [marker_record]},
                  {"type": "frozenset", "items": [marker_record]}],
    }
    assert records["nested"]["value"].count(stable) == 3
    assert raw_address not in json.dumps(records)
    assert tuple_key[1] is marker and marker in frozen_key
    assert nested_key[0] is nested_key[3][0] is next(iter(nested_key[4])) is marker
    assert not calls
    messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2, 71):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)

    def test_str_subclass_repr_is_hash_seed_stable(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

class ReprText(str): pass
class TextTuple(tuple):
    def __repr__(self): return ReprText("tuple" + chr(10) + "repr" + chr(0xD800) + chr(0x2028))
class TextFrozen(frozenset):
    def __repr__(self): return ReprText("frozen" + chr(10) + "repr" + chr(0xDFFF) + chr(0x2029))

member = "member" + chr(10) + chr(0xDFFF) + chr(0x2029)
members = [member, "other" + chr(0xD800), "段" + chr(0x2028)]
messages = []
for ordered in (members, members[::-1], members[1:] + members[:1]):
    evidence = [{TextTuple((member, member, 2)): "tuple",
                 TextFrozen(ordered): "frozen", "cmd": "unexpected",
                 "exit": 1, "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    jsonl = result["blackboard_jsonl"]
    assert jsonl.isascii()
    rows = [json.loads(line) for line in jsonl.splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    entries = json.loads(next(row["msg"] for row in rows if row["type"] == "test"))[0]["<audit-mapping>"]
    records = {item["value"]: item["key"] for item in entries}
    safe_member = "member" + chr(10) + chr(92) + "udfff" + chr(0x2029)
    safe_other = "other" + chr(92) + "ud800"
    assert records["tuple"]["value"] == "tuple" + chr(10) + "repr" + chr(92) + "ud800" + chr(0x2028)
    assert records["tuple"]["items"] == [
        {"type": "str", "value": safe_member, "surrogate_codes": [57343],
         "surrogate_positions": [7]},
        {"type": "str", "value": safe_member, "surrogate_codes": [57343],
         "surrogate_positions": [7]},
        {"type": "int", "value": "2"},
    ]
    assert records["frozen"]["value"] == "frozen" + chr(10) + "repr" + chr(92) + "udfff" + chr(0x2029)
    assert records["frozen"]["items"] == [
        {"type": "str", "value": safe_member, "surrogate_codes": [57343],
         "surrogate_positions": [7]},
        {"type": "str", "value": safe_other, "surrogate_codes": [55296],
         "surrogate_positions": [5]},
        {"type": "str", "value": "段" + chr(0x2028)},
    ]
    messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2, 71):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=True)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)

    def test_str_subclass_repr_empty_long_and_non_ascii_values_roundtrip(self):
        class ReprText(str):
            pass

        class EmptyTuple(tuple):
            def __repr__(self):
                return ReprText("")

        class LongFrozen(frozenset):
            def __repr__(self):
                return ReprText("墨" * 2300)

        class UnicodeTuple(tuple):
            def __repr__(self):
                return ReprText("مرحبا 🐙 café")

        empty_key = EmptyTuple()
        long_key = LongFrozen(("member",))
        unicode_key = UnicodeTuple(("member",))
        evidence = [{empty_key: "empty", long_key: "long",
                     unicode_key: "unicode", "cmd": "unexpected",
                     "exit": 1, "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        jsonl = result["blackboard_jsonl"]
        self.assertTrue(jsonl.isascii())
        rows = [json.loads(line) for line in jsonl.splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entries = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]["<audit-mapping>"]
        records = {item["value"]: item["key"] for item in entries}
        self.assertEqual(records["empty"], {
            "type": "EmptyTuple", "value": "", "items": []})
        self.assertEqual(records["long"]["type"], "LongFrozen")
        self.assertEqual(records["long"]["value"], "墨" * 2300)
        self.assertEqual(len(records["long"]["value"]), 2300)
        self.assertEqual(records["long"]["items"],
                         [{"type": "str", "value": "member"}])
        self.assertEqual(records["unicode"], {
            "type": "UnicodeTuple", "value": "مرحبا 🐙 café",
            "items": [{"type": "str", "value": "member"}],
        })
        self.assertGreater(len(jsonl), 2300)
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_container_subclass_repr_control_surrogates_keep_single_jsonl_lines(self):
        class NoisyTuple(tuple):
            def __repr__(self):
                raise RuntimeError("bad\nrepr\ud800")

        class NoisyFrozen(frozenset):
            def __repr__(self):
                raise RuntimeError("frozen\nrepr\udfff")

        tuple_key = NoisyTuple(("段\u2028",))
        frozen_key = NoisyFrozen(("行\u2029",))
        evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                     "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        jsonl = result["blackboard_jsonl"]
        self.assertTrue(jsonl.isascii())
        self.assertTrue(all("\n" not in line for line in jsonl.splitlines()))
        rows = [json.loads(line) for line in jsonl.splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        entries = json.loads(next(row["msg"] for row in rows
                                  if row["type"] == "test"))[0]["<audit-mapping>"]
        records = {item["value"]: item["key"] for item in entries}
        self.assertEqual(records["tuple"]["value"], "<unserializable NoisyTuple>")
        self.assertEqual(records["tuple"]["items"],
                         [{"type": "str", "value": "段\u2028"}])
        self.assertEqual(records["frozen"]["value"], "<unserializable NoisyFrozen>")
        self.assertEqual(records["frozen"]["items"],
                         [{"type": "str", "value": "行\u2029"}])
        self.assertIs(result["tasks"][2]["evidence"], evidence)
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_container_subclass_control_character_audit_is_repeatable(self):
        class BadTuple(tuple):
            def __repr__(self):
                raise RuntimeError("tuple\n\ud800\u2028")

        class BadFrozen(frozenset):
            def __repr__(self):
                raise RuntimeError("frozen\n\udfff\u2029")

        messages = []
        for _ in range(3):
            tuple_key = BadTuple(("段\u2028", "孤\ud800"))
            frozen_key = BadFrozen(("行\u2029", "孤\udfff"))
            evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                         "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            jsonl = result["blackboard_jsonl"]
            self.assertTrue(jsonl.isascii())
            rows = [json.loads(line) for line in jsonl.splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            messages.append(event["msg"])
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            records = {item["value"]: item["key"] for item in entries}
            self.assertEqual(records["tuple"], {
                "type": "BadTuple", "value": "<unserializable BadTuple>",
                "items": [{"type": "str", "value": "段\u2028"},
                          {"type": "str", "value": "孤\\ud800",
                           "surrogate_codes": [0xD800],
                           "surrogate_positions": [1]}],
            })
            self.assertEqual(records["frozen"], {
                "type": "BadFrozen", "value": "<unserializable BadFrozen>",
                "items": [{"type": "str", "value": "孤\\udfff",
                           "surrogate_codes": [0xDFFF],
                           "surrogate_positions": [1]},
                          {"type": "str", "value": "行\u2029"}],
            })
            self.assertIs(result["tasks"][2]["evidence"], evidence)
            self.assertEqual(result["tasks"][2]["status"], "doing")
            self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                 for row in rows))
        self.assertEqual(len(set(messages)), 1)

    def test_container_subclass_control_audit_is_hash_seed_stable(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

class BadTuple(tuple):
    def __repr__(self): raise RuntimeError("tuple\n\ud800\u2028")
class BadFrozen(frozenset):
    def __repr__(self): raise RuntimeError("frozen\n\udfff\u2029")

members = ["行\u2029", "孤\udfff", "段\u2028", "孤\ud800"]
messages = []
for ordered in (members, members[::-1], members[2:] + members[:2]):
    evidence = [{BadTuple(("段\u2028", "孤\ud800")): "tuple",
                 BadFrozen(ordered): "frozen", "cmd": "unexpected",
                 "exit": 1, "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    jsonl = result["blackboard_jsonl"]
    assert jsonl.isascii()
    rows = [json.loads(line) for line in jsonl.splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    msg = next(row["msg"] for row in rows if row["type"] == "test")
    entries = json.loads(msg)[0]["<audit-mapping>"]
    frozen = next(item["key"] for item in entries if item["value"] == "frozen")
    assert frozen["items"] == [
        {"type": "str", "value": "孤\\ud800", "surrogate_codes": [55296],
         "surrogate_positions": [1]},
        {"type": "str", "value": "孤\\udfff", "surrogate_codes": [57343],
         "surrogate_positions": [1]},
        {"type": "str", "value": "段\u2028"},
        {"type": "str", "value": "行\u2029"},
    ]
    messages.append(msg)
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2, 71):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=True)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)

    def test_container_subclass_success_repr_with_controls_is_safe_and_stable(self):
        class GoodTuple(tuple):
            def __repr__(self):
                return "good\nrepr\ud800\u2028"

        class GoodFrozen(frozenset):
            def __repr__(self):
                return "frozen\nrepr\udfff\u2029"

        messages = []
        for ordered in (("段\u2028", "孤\ud800"), ("段\u2028", "孤\ud800")):
            tuple_key = GoodTuple(ordered)
            frozen_key = GoodFrozen(ordered)
            evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                         "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            jsonl = result["blackboard_jsonl"]
            self.assertTrue(jsonl.isascii())
            self.assertTrue(all("\n" not in line for line in jsonl.splitlines()))
            rows = [json.loads(line) for line in jsonl.splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            entries = json.loads(next(row["msg"] for row in rows
                                      if row["type"] == "test"))[0]["<audit-mapping>"]
            records = {item["value"]: item["key"] for item in entries}
            self.assertEqual(records["tuple"]["value"],
                             "good" + chr(10) + "repr" + chr(92) + "ud800" + chr(0x2028))
            self.assertEqual({item["value"] for item in records["tuple"]["items"]},
                             {"段" + chr(0x2028), "孤" + chr(92) + "ud800"})
            self.assertEqual(sum("surrogate_codes" in item
                                 for item in records["tuple"]["items"]), 1)
            self.assertEqual(records["frozen"]["value"],
                             "frozen" + chr(10) + "repr" + chr(92) + "udfff" + chr(0x2029))
            self.assertEqual(records["frozen"]["items"], [
                {"type": "str", "value": "孤" + chr(92) + "ud800",
                 "surrogate_codes": [0xD800], "surrogate_positions": [1]},
                {"type": "str", "value": "段" + chr(0x2028)},
            ])
            self.assertIs(result["tasks"][2]["evidence"], evidence)
            self.assertEqual(result["tasks"][2]["status"], "doing")
            self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                 for row in rows))
            messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
        self.assertEqual(json.loads(messages[0]), json.loads(messages[1]))

    def test_success_repr_subclass_audit_is_hash_seed_stable(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

class GoodTuple(tuple):
    def __repr__(self): return "tuple\nrepr\ud800\u2028"
class GoodFrozen(frozenset):
    def __repr__(self): return "frozen\nrepr\udfff\u2029"

members = ["行\u2029", "孤\udfff", "段\u2028", "孤\ud800"]
messages = []
for ordered in (members, members[::-1], members[2:] + members[:2]):
    evidence = [{GoodTuple(("段\u2028", "孤\ud800")): "tuple",
                 GoodFrozen(ordered): "frozen", "cmd": "unexpected",
                 "exit": 1, "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    jsonl = result["blackboard_jsonl"]
    assert jsonl.isascii()
    rows = [json.loads(line) for line in jsonl.splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    entries = json.loads(next(row["msg"] for row in rows if row["type"] == "test"))[0]["<audit-mapping>"]
    by_payload = {item["value"]: item["key"] for item in entries}
    frozen = by_payload["frozen"]
    assert frozen["value"] == "frozen\nrepr\\udfff\u2029"
    assert frozen["items"] == [
        {"type": "str", "value": "孤\\ud800", "surrogate_codes": [55296],
         "surrogate_positions": [1]},
        {"type": "str", "value": "孤\\udfff", "surrogate_codes": [57343],
         "surrogate_positions": [1]},
        {"type": "str", "value": "段\u2028"},
        {"type": "str", "value": "行\u2029"},
    ]
    messages.append(next(row["msg"] for row in rows if row["type"] == "test"))
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2, 71):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=True)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)

    def test_success_repr_repeated_members_keep_counts_and_order(self):
        class Shared:
            __hash__ = object.__hash__

            def __repr__(self):
                return "same\n" + chr(0xD800) + chr(0x2028)

        class RepeatingTuple(tuple):
            def __repr__(self):
                return "tuple<" + "|".join(repr(item) for item in self) + ">"

        class RepeatingFrozen(frozenset):
            def __repr__(self):
                item = next(iter(self))
                return "frozen<" + repr(item) + "|" + repr(item) + ">\n" + chr(0xDFFF) + chr(0x2029)

        messages = []
        for _ in range(2):
            shared = Shared()
            text = "value\n" + chr(0xDFFF) + chr(0x2029)
            tuple_key = RepeatingTuple((shared, shared, text, text))
            frozen_key = RepeatingFrozen((shared,))
            evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                         "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            jsonl = result["blackboard_jsonl"]
            self.assertTrue(jsonl.isascii())
            rows = [json.loads(line) for line in jsonl.splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            records = {item["value"]: item["key"] for item in entries}
            tuple_record = records["tuple"]
            safe_shared = "same\n" + chr(92) + "ud800" + chr(0x2028)
            safe_text = "value\n" + chr(92) + "udfff" + chr(0x2029)
            self.assertEqual(tuple_record["value"].count(safe_shared), 2)
            self.assertEqual(tuple_record["value"].count(repr(text)), 2)
            self.assertEqual([item["type"] for item in tuple_record["items"]],
                             ["Shared", "Shared", "str", "str"])
            self.assertEqual([item["value"] for item in tuple_record["items"]],
                             [safe_shared, safe_shared, safe_text, safe_text])
            self.assertEqual(tuple_record["items"][0], tuple_record["items"][1])
            frozen_record = records["frozen"]
            self.assertEqual(frozen_record["value"].count(safe_shared), 2)
            self.assertEqual(frozen_record["value"].count(chr(92) + "udfff"), 1)
            self.assertEqual(frozen_record["items"],
                             [{"type": "Shared", "value": safe_shared}])
            self.assertIs(result["tasks"][2]["evidence"], evidence)
            self.assertEqual(result["tasks"][2]["status"], "doing")
            self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                 for row in rows))
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_repeated_success_repr_is_hash_seed_stable(self):
        script = r'''
import json
from unittest.mock import patch
from demo.blackboard import verify_chain
from demo.workflow import run_demo

class Shared:
    __hash__ = object.__hash__
    def __init__(self, label): self.label = label
    def __repr__(self): return self.label + "\n" + chr(0xD800) + chr(0x2028)
class RepeatingTuple(tuple):
    def __repr__(self): return "tuple<" + "|".join(repr(item) for item in self) + ">"
class RepeatingFrozen(frozenset):
    def __repr__(self):
        ordered = sorted(self, key=repr)
        return "frozen<" + "|".join([repr(item) for item in ordered] + [repr(ordered[0])]) + ">" + chr(0xDFFF) + chr(0x2029)

messages = []
members = [Shared("alpha"), Shared("beta"), "value\n" + chr(0xDFFF) + chr(0x2029)]
for order in (members, members[::-1], members[1:] + members[:1]):
    shared, other = members[:2]
    text = "value\n" + chr(0xDFFF) + chr(0x2029)
    tuple_key = RepeatingTuple((shared, shared, text, text))
    frozen_key = RepeatingFrozen(order)
    evidence = [{tuple_key: "tuple", frozen_key: "frozen",
                 "cmd": "unexpected", "exit": 1, "output_tail": "failed"}]
    with patch("demo.workflow.execute_acceptance", return_value=evidence):
        result = run_demo("auto")
    jsonl = result["blackboard_jsonl"]
    assert jsonl.isascii()
    rows = [json.loads(line) for line in jsonl.splitlines()]
    assert rows == result["blackboard"] and verify_chain(rows)
    assert result["tasks"][2]["evidence"] is evidence
    assert result["tasks"][2]["status"] == "doing"
    assert not any(row["type"] in {"done", "deliver", "followup"} for row in rows)
    msg = next(row["msg"] for row in rows if row["type"] == "test")
    entries = json.loads(msg)[0]["<audit-mapping>"]
    records = {item["value"]: item["key"] for item in entries}
    tuple_record = records["tuple"]
    slash = chr(92)
    safe_shared = lambda value: value.label + "\n" + slash + "ud800" + chr(0x2028)
    safe_text = "value\n" + slash + "udfff" + chr(0x2029)
    expected_tuple = ("tuple<" + safe_shared(shared) + "|" + safe_shared(shared)
                      + "|" + repr(text) + "|" + repr(text) + ">")
    assert tuple_record["value"] == expected_tuple
    assert tuple_record["items"] == [
        {"type": "Shared", "value": safe_shared(shared)},
        {"type": "Shared", "value": safe_shared(shared)},
        {"type": "str", "value": safe_text, "surrogate_codes": [57343],
         "surrogate_positions": [6]},
        {"type": "str", "value": safe_text, "surrogate_codes": [57343],
         "surrogate_positions": [6]},
    ]
    frozen = records["frozen"]
    ordered_frozen = sorted(frozen_key, key=repr)
    stable_reprs = [repr(item).encode("utf-8", "backslashreplace").decode("utf-8")
                    for item in ordered_frozen]
    expected_frozen = ("frozen<" + "|".join(stable_reprs + [stable_reprs[0]])
                       + ">" + slash + "udfff" + chr(0x2029))
    assert frozen["value"] == expected_frozen
    assert frozen["items"] == [
        {"type": "Shared", "value": safe_shared(item)}
        for item in sorted((shared, other), key=lambda item: safe_shared(item))
    ] + [{"type": "str", "value": safe_text, "surrogate_codes": [57343],
          "surrogate_positions": [6]}]
    messages.append(msg)
print(json.dumps(messages))
'''
        messages = []
        for seed in (0, 1, 2, 71):
            with self.subTest(hash_seed=seed):
                completed = subprocess.run(
                    [sys.executable, "-c", script],
                    env={"PYTHONHASHSEED": str(seed)},
                    capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                messages.extend(json.loads(completed.stdout))
        self.assertEqual(len(set(messages)), 1)

    def test_frozenset_audit_preserves_surrogate_positions(self):
        members = ["\ud800\\ud800", "\\ud800\ud800", "\\ud800\\ud800"]
        messages = []
        for ordered in (members, members[::-1]):
            key = frozenset(ordered)
            evidence = [{key: "payload", "cmd": "unexpected", "exit": 1,
                         "output_tail": "failed"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            mapping = json.loads(event["msg"])[0]["<audit-mapping>"]
            items = next(item["key"]["items"] for item in mapping
                         if item["key"]["type"] == "frozenset")
            self.assertEqual(len({json.dumps(item, sort_keys=True)
                                  for item in items}), 3)
            self.assertEqual(items, [
                {"type": "str", "value": "\\ud800\\ud800"},
                {"type": "str", "value": "\\ud800\\ud800",
                 "surrogate_codes": [0xD800], "surrogate_positions": [0]},
                {"type": "str", "value": "\\ud800\\ud800",
                 "surrogate_codes": [0xD800], "surrogate_positions": [6]},
            ])
            self.assertIs(result["tasks"][2]["evidence"], evidence)
            self.assertEqual(set(key), set(members))
            self.assertEqual(result["tasks"][2]["status"], "doing")
            self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                 for row in rows))
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_composite_decimal_payload_and_nested_cycle_are_audited_together(self):
        key = (Decimal("NaN123"), float("inf"), "<nonfinite float inf>")
        details = {"payload": Decimal("NaN123"),
                   "infinity": float("inf")}
        details["cycle"] = details
        evidence = [{key: "composite value", "details": details,
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        original = result["tasks"][2]["evidence"][0]
        self.assertEqual(original[key], "composite value")
        self.assertIs(original["details"]["cycle"], details)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(event["msg"])[0]["<audit-mapping>"]
        composite = audited[0]["key"]
        self.assertEqual(composite, {
            "type": "tuple",
            "value": "(Decimal('NaN123'), inf, '<nonfinite float inf>')",
            "items": [{"type": "Decimal", "value": "NaN123"},
                      {"type": "float", "value": "<nonfinite float inf>"},
                      {"type": "str", "value": "<nonfinite float inf>"}],
        })
        nested = next(item["value"] for item in audited
                      if item["key"] == {"type": "str", "value": "details"})
        self.assertEqual(nested, {
            "payload": "NaN123",
            "infinity": "<nonfinite float inf>",
            "cycle": "<unserializable CircularReference>",
        })
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_composite_nonfinite_key_json_escaping_keeps_chain_stable(self):
        key = ("段\u2028换\n行", Decimal("NaN123"), float("inf"))
        messages = []
        for _ in range(2):
            evidence = [{key: "escaped composite", "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            self.assertEqual(audited[0]["key"],
                             {"type": "tuple", "value": repr(key),
                              "items": [{"type": "str", "value": "段\u2028换\n行"},
                                        {"type": "Decimal", "value": "NaN123"},
                                        {"type": "float", "value": "<nonfinite float inf>"}]})
            self.assertIn("\\u2028", audited[0]["key"]["value"])
            self.assertIn("\\n", audited[0]["key"]["value"])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_multilevel_composite_failure_markers_are_json_deterministic(self):
        class BadStr:
            def __hash__(self):
                return 97

            def __eq__(self, other):
                return isinstance(other, BadStr)

            def __str__(self):
                raise RuntimeError("cannot stringify nested marker")

        messages = []
        for _ in range(2):
            bad = BadStr()
            inner_key = frozenset((bad, "marker"))
            details = {("outer", 1): {
                inner_key: [Decimal("NaN123"), float("inf")]
            }}
            evidence = [{"details": details, "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["details"]["<audit-mapping>"]
            self.assertEqual(audited, [{
                "key": {"type": "tuple", "value": "('outer', 1)",
                        "items": [{"type": "str", "value": "outer"},
                                  {"type": "int", "value": "1"}]},
                "value": {"<audit-mapping>": [{
                    "key": {"type": "frozenset", "items": [
                        {"type": "BadStr",
                         "value": "<unserializable BadStr>"},
                        {"type": "str", "value": "marker"},
                    ]},
                    "value": ["NaN123", "<nonfinite float inf>"],
                }]},
            }])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_repeated_failure_markers_and_same_name_strings_keep_all_members(self):
        class BadStr:
            __hash__ = object.__hash__

            def __str__(self):
                raise RuntimeError("cannot stringify repeated marker")

        messages = []
        for _ in range(2):
            key = frozenset((BadStr(), BadStr(),
                             "<unserializable BadStr>", "marker"))
            evidence = [{key: "repeated marker value", "cmd": "odd",
                         "exit": 1, "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
            self.assertEqual(key_record, {
                "type": "frozenset",
                "items": [
                    {"type": "BadStr",
                     "value": "<unserializable BadStr>"},
                    {"type": "BadStr",
                     "value": "<unserializable BadStr>"},
                    {"type": "str", "value": "<unserializable BadStr>"},
                    {"type": "str", "value": "marker"},
                ],
            })
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_frozenset_nonfinite_equivalent_members_follow_dedup_semantics(self):
        cases = (
            ((Decimal("Infinity"), float("inf"), Decimal("-Infinity"),
              float("-inf"), Decimal("NaN"), float("nan"),
              "Infinity", "<nonfinite float inf>", "NaN"),
             {"Decimal": {"Infinity", "-Infinity", "NaN"},
              "float": {"<nonfinite float nan>"},
              "str": {"<nonfinite float inf>", "Infinity", "NaN"}}),
            ((float("inf"), Decimal("Infinity"), float("-inf"),
              Decimal("-Infinity"), float("nan"), Decimal("NaN"),
              "Infinity", "<nonfinite float inf>", "NaN"),
             {"Decimal": {"NaN"},
              "float": {"<nonfinite float inf>", "<nonfinite float -inf>",
                        "<nonfinite float nan>"},
              "str": {"<nonfinite float inf>", "Infinity", "NaN"}}),
        )
        for values, expected_types in cases:
            key = frozenset(values)
            self.assertEqual(len(key), 7)
            evidence = [{key: "dedup value", "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with self.subTest(first_type=type(values[0]).__name__), patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
            self.assertEqual(key_record["type"], "frozenset")
            actual = {}
            for item in key_record["items"]:
                actual.setdefault(item["type"], set()).add(item["value"])
            self.assertEqual(actual, expected_types)
            self.assertEqual(result["tasks"][2]["status"], "doing")

    def test_frozenset_equivalent_nonfinite_order_keeps_first_type_stable(self):
        cases = (
            ((Decimal("Infinity"), float("inf")), "Decimal", "Infinity"),
            ((float("inf"), Decimal("Infinity")), "float",
             "<nonfinite float inf>"),
        )
        for (first, second), expected_type, expected_value in cases:
            messages = []
            for _ in range(2):
                key = frozenset((first, second, Decimal("NaN"), float("nan")))
                evidence = [{key: "ordered infinity", "cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with self.subTest(expected_type=expected_type), patch(
                        "demo.workflow.execute_acceptance", return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
                self.assertEqual(len(key_record["items"]), 3)
                infinity = next(item for item in key_record["items"]
                                if item["value"] in {
                                    "Infinity", "<nonfinite float inf>"})
                self.assertEqual((infinity["type"], infinity["value"]),
                                 (expected_type, expected_value))
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_frozenset_mixed_nonfinite_entries_keep_complete_sorted_order(self):
        class BadStr:
            __hash__ = object.__hash__

            def __str__(self):
                raise RuntimeError("cannot stringify mixed marker")

        messages = []
        for _ in range(2):
            key = frozenset((
                Decimal("Infinity"), float("inf"), Decimal("NaN"), float("nan"),
                BadStr(), BadStr(), "<unserializable BadStr>",
                "<nonfinite float inf>", "<nonfinite float nan>", "Infinity",
            ))
            evidence = [{key: "mixed entries", "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
            self.assertEqual(key_record["items"], [
                {"type": "BadStr", "value": "<unserializable BadStr>"},
                {"type": "BadStr", "value": "<unserializable BadStr>"},
                {"type": "Decimal", "value": "Infinity"},
                {"type": "Decimal", "value": "NaN"},
                {"type": "float", "value": "<nonfinite float nan>"},
                {"type": "str", "value": "<nonfinite float inf>"},
                {"type": "str", "value": "<nonfinite float nan>"},
                {"type": "str", "value": "<unserializable BadStr>"},
                {"type": "str", "value": "Infinity"},
            ])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_frozenset_signed_infinity_and_repeated_nan_counts_are_preserved(self):
        key = frozenset((
            Decimal("Infinity"), float("inf"), Decimal("-Infinity"), float("-inf"),
            Decimal("NaN"), Decimal("NaN"), float("nan"), float("nan"),
        ))
        self.assertEqual(len(key), 6)
        evidence = [{key: "counted nonfinite", "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line)
                for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
        self.assertEqual(key_record["type"], "frozenset")
        self.assertEqual(key_record["items"].count(
            {"type": "Decimal", "value": "NaN"}), 2)
        self.assertEqual(key_record["items"].count(
            {"type": "float", "value": "<nonfinite float nan>"}), 2)
        self.assertIn({"type": "Decimal", "value": "Infinity"},
                      key_record["items"])
        self.assertIn({"type": "Decimal", "value": "-Infinity"},
                      key_record["items"])
        self.assertEqual(len(key_record["items"]), len(key))

    def test_frozenset_signed_infinity_first_type_and_nan_sort_are_stable(self):
        cases = (
            (
                lambda: (Decimal("Infinity"), float("inf"),
                         Decimal("-Infinity"), float("-inf"),
                         Decimal("NaN"), Decimal("NaN"),
                         float("nan"), float("nan")),
                [
                    {"type": "Decimal", "value": "-Infinity"},
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "Decimal", "value": "NaN"},
                    {"type": "Decimal", "value": "NaN"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                ],
            ),
            (
                lambda: (float("inf"), Decimal("Infinity"),
                         float("-inf"), Decimal("-Infinity"),
                         Decimal("NaN"), Decimal("NaN"),
                         float("nan"), float("nan")),
                [
                    {"type": "Decimal", "value": "NaN"},
                    {"type": "Decimal", "value": "NaN"},
                    {"type": "float", "value": "<nonfinite float -inf>"},
                    {"type": "float", "value": "<nonfinite float inf>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                ],
            ),
        )
        for build_key, expected_items in cases:
            messages = []
            for _ in range(2):
                key = frozenset(build_key())
                self.assertEqual(len(key), len(expected_items))
                evidence = [{key: "stable signed nonfinite", "cmd": "odd",
                             "exit": 1, "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                key_record = json.loads(event["msg"])[0]["<audit-mapping>"][0]["key"]
                self.assertEqual(key_record["items"], expected_items)
                self.assertEqual(key_record["items"].count(
                    {"type": "Decimal", "value": "NaN"}), 2)
                self.assertEqual(key_record["items"].count(
                    {"type": "float",
                     "value": "<nonfinite float nan>"}), 2)
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_nonfinite_float_mapping_keys_use_audit_markers(self):
        evidence = [{float("inf"): "positive", float("-inf"): "negative",
                     1.5: "finite", "cmd": "odd",
                     "exit": 1, "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["<audit-mapping>"]
        entries = {item["key"]["value"]: item["value"]
                   for item in audited}
        self.assertEqual(entries["<nonfinite float inf>"], "positive")
        self.assertEqual(entries["<nonfinite float -inf>"], "negative")
        self.assertEqual(entries["1.5"], "finite")
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_mapping_keeps_order_for_multiple_nonfinite_composite_keys(self):
        first = frozenset((Decimal("Infinity"), Decimal("NaN"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("-NaN"),
                            float("nan")))
        evidence = [{first: "first composite", second: "second composite",
                     float("-inf"): "negative scalar", "cmd": "odd",
                     "exit": 1, "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        entries = json.loads(event["msg"])[0]["<audit-mapping>"]
        composite = [item for item in entries
                     if item["key"]["type"] == "frozenset"]
        self.assertEqual([item["value"] for item in composite],
                         ["first composite", "second composite"])
        self.assertEqual(composite[0]["key"]["items"], [
            {"type": "Decimal", "value": "Infinity"},
            {"type": "Decimal", "value": "NaN"},
            {"type": "float", "value": "<nonfinite float nan>"},
        ])
        self.assertEqual(composite[1]["key"]["items"], [
            {"type": "Decimal", "value": "-NaN"},
            {"type": "float", "value": "<nonfinite float inf>"},
            {"type": "float", "value": "<nonfinite float nan>"},
        ])
        scalar = next(item for item in entries
                      if item["key"] == {"type": "float",
                                             "value": "<nonfinite float -inf>"})
        self.assertEqual(scalar["value"], "negative scalar")
        self.assertEqual(result["tasks"][2]["status"], "doing")

    def test_multigroup_nonfinite_keys_and_cycles_keep_audit_stable(self):
        messages = []
        for _ in range(2):
            first_cycle = {}
            first_cycle["self"] = first_cycle
            second_cycle = []
            second_cycle.append(second_cycle)
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((float("-inf"), Decimal("-NaN")))
            evidence = [{
                first: {"cycle": first_cycle, "value": float("inf")},
                second: {"cycle": second_cycle, "value": Decimal("NaN")},
                "cmd": "odd", "exit": 1,
                "output_tail": "bad evidence",
            }]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            self.assertEqual([item["key"]["items"] for item in composite], [
                [
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                ],
                [
                    {"type": "Decimal", "value": "-NaN"},
                    {"type": "float", "value": "<nonfinite float -inf>"},
                ],
            ])
            self.assertEqual(composite[0]["value"], {
                "cycle": {"self": "<unserializable CircularReference>"},
                "value": "<nonfinite float inf>",
            })
            self.assertEqual(composite[1]["value"], {
                "cycle": ["<unserializable CircularReference>"],
                "value": "NaN",
            })
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_cycle_marker_value_and_same_name_string_key_stay_type_isolated(self):
        messages = []
        for _ in range(2):
            cycle = {}
            cycle["self"] = cycle
            composite = frozenset((Decimal("Infinity"), float("nan")))
            evidence = [{
                composite: cycle,
                "<unserializable CircularReference>": "literal marker",
                "cmd": "odd", "exit": 1,
                "output_tail": "bad evidence",
            }]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite_entry = next(item for item in entries
                                   if item["key"]["type"] == "frozenset")
            self.assertEqual(composite_entry["key"]["items"], [
                {"type": "Decimal", "value": "Infinity"},
                {"type": "float", "value": "<nonfinite float nan>"},
            ])
            self.assertEqual(composite_entry["value"],
                             {"self": "<unserializable CircularReference>"})
            literal = next(item for item in entries
                           if item["key"] == {"type": "str",
                                                  "value": "<unserializable CircularReference>"})
            self.assertEqual(literal["value"], "literal marker")
            self.assertEqual(len(entries), len(evidence[0]))
            child = result["tasks"][2]
            self.assertIs(child["evidence"], evidence)
            self.assertIs(child["evidence"][0][composite]["self"], cycle)
            self.assertEqual(child["status"], "doing")
            self.assertTrue(any(row["type"] == "review" and
                                row["msg"].startswith("rejected:")
                                for row in rows))
            self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                                 for row in rows))
            self.assertIsNone(result["delivery"])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_deep_list_tuple_cycles_keep_nonfinite_audit_markers_stable(self):
        messages = []
        for _ in range(2):
            nested_list = []
            nested_tuple = (Decimal("NaN123"), nested_list, float("inf"))
            nested_list.extend((nested_tuple, Decimal("-Infinity")))
            key = frozenset((Decimal("Infinity"), float("-inf")))
            evidence = [{key: {"nested": nested_tuple},
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
            self.assertEqual(entry["key"], {
                "type": "frozenset",
                "items": [
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "float", "value": "<nonfinite float -inf>"},
                ],
            })
            self.assertEqual(entry["value"], {
                "nested": [
                    "NaN123",
                    ["<unserializable CircularReference>", "-Infinity"],
                    "<nonfinite float inf>",
                ],
            })
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_deep_nested_duplicates_and_same_name_markers_keep_counts(self):
        messages = []
        for _ in range(2):
            decimal_one, decimal_two = Decimal("NaN"), Decimal("NaN")
            float_one, float_two = float("nan"), float("nan")
            nested_map = {
                decimal_one: "decimal one", decimal_two: "decimal two",
                float_one: "float one", float_two: "float two",
                "NaN": "string nan",
                "<nonfinite float nan>": "string marker",
            }
            nested_tuple = (nested_map, Decimal("NaN"), float("nan"),
                            "NaN", "<nonfinite float nan>")
            key = frozenset((Decimal("Infinity"), float("-inf"),
                             "Infinity", "<nonfinite float -inf>"))
            evidence = [{key: {"deep": nested_tuple},
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
            self.assertEqual(entry["key"]["items"], [
                {"type": "Decimal", "value": "Infinity"},
                {"type": "float", "value": "<nonfinite float -inf>"},
                {"type": "str", "value": "<nonfinite float -inf>"},
                {"type": "str", "value": "Infinity"},
            ])
            deep = entry["value"]["deep"]
            nested_entries = deep[0]["<audit-mapping>"]
            self.assertEqual([(item["key"]["type"],
                               item["key"]["value"], item["value"])
                              for item in nested_entries], [
                ("Decimal", "NaN", "decimal one"),
                ("Decimal", "NaN", "decimal two"),
                ("float", "<nonfinite float nan>", "float one"),
                ("float", "<nonfinite float nan>", "float two"),
                ("str", "NaN", "string nan"),
                ("str", "<nonfinite float nan>", "string marker"),
            ])
            self.assertEqual(deep[1:], [
                "NaN", "<nonfinite float nan>", "NaN",
                "<nonfinite float nan>",
            ])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_deeper_nested_markers_and_cycles_keep_entry_order(self):
        messages = []
        for _ in range(2):
            decimal_nan = Decimal("NaN")
            float_nan = float("nan")
            cycle = {}
            cycle["self"] = cycle
            nested_map = {
                decimal_nan: cycle, float_nan: cycle,
                "NaN": "string nan",
                "<nonfinite float nan>": "string marker",
            }
            nested_list = [nested_map, cycle, Decimal("NaN"),
                           float("nan"), "NaN",
                           "<nonfinite float nan>"]
            nested_tuple = (nested_list, cycle)
            key = frozenset((Decimal("Infinity"), float("-inf"),
                             "Infinity"))
            evidence = [{key: {"deep": nested_tuple},
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
            deep = entry["value"]["deep"]
            nested_entries = deep[0][0]["<audit-mapping>"]
            self.assertEqual([(item["key"]["type"],
                               item["key"]["value"], item["value"])
                              for item in nested_entries], [
                ("Decimal", "NaN", {"self": "<unserializable CircularReference>"}),
                ("float", "<nonfinite float nan>",
                 {"self": "<unserializable CircularReference>"}),
                ("str", "NaN", "string nan"),
                ("str", "<nonfinite float nan>", "string marker"),
            ])
            self.assertEqual(deep[0][1], {"self": "<unserializable CircularReference>"})
            self.assertEqual(deep[0][2:], [
                "NaN", "<nonfinite float nan>", "NaN",
                "<nonfinite float nan>",
            ])
            self.assertEqual(deep[1], {"self": "<unserializable CircularReference>"})
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_repeated_reference_is_serialized_while_true_cycle_gets_marker(self):
        messages = []
        for _ in range(2):
            shared = {"value": Decimal("NaN"),
                      "marker": float("inf")}
            cycle = {"self": None, "shared": shared}
            cycle["self"] = cycle
            key = frozenset((Decimal("Infinity"), float("nan")))
            evidence = [{key: {"refs": (shared, shared, cycle)},
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
            refs = entry["value"]["refs"]
            shared_audit = {"value": "NaN",
                            "marker": "<nonfinite float inf>"}
            self.assertEqual(refs[0], shared_audit)
            self.assertEqual(refs[1], shared_audit)
            self.assertEqual(refs[2], {
                "self": "<unserializable CircularReference>",
                "shared": shared_audit,
            })
            original = result["tasks"][2]["evidence"][0][key]["refs"]
            self.assertIs(original[0], shared)
            self.assertIs(original[1], shared)
            self.assertIs(original[2]["self"], cycle)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_reference_across_mapping_keys_preserves_order_and_hash(self):
        messages = []
        for _ in range(2):
            shared = {"payload": Decimal("-Infinity"),
                      "marker": float("inf")}
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((float("-inf"), Decimal("NaN")))
            evidence = [{first: shared, second: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            self.assertEqual([item["value"] for item in composite],
                             [
                                 {"payload": "-Infinity",
                                  "marker": "<nonfinite float inf>"},
                                 {"payload": "-Infinity",
                                  "marker": "<nonfinite float inf>"},
                             ])
            original = result["tasks"][2]["evidence"][0]
            self.assertIs(original[first], shared)
            self.assertIs(original[second], shared)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_and_cycle_references_cross_mapping_keys_stay_ordered(self):
        messages = []
        for _ in range(2):
            shared = {"value": Decimal("NaN"),
                      "marker": float("inf")}
            cycle = {"self": None, "shared": shared}
            cycle["self"] = cycle
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((float("-inf"), Decimal("NaN")))
            third = frozenset((Decimal("-Infinity"), float("nan")))
            evidence = [{first: shared, second: cycle, third: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            shared_audit = {"value": "NaN",
                            "marker": "<nonfinite float inf>"}
            self.assertEqual([item["value"] for item in composite], [
                shared_audit,
                {"self": "<unserializable CircularReference>",
                 "shared": shared_audit},
                shared_audit,
            ])
            original = result["tasks"][2]["evidence"][0]
            self.assertIs(original[first], shared)
            self.assertIs(original[second], cycle)
            self.assertIs(original[third], shared)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_cycle_and_decimal_payloads_keep_signed_nonfinite_order(self):
        messages = []
        for _ in range(2):
            shared = {
                "payloads": (Decimal("NaN123"), Decimal("-Infinity"),
                              float("inf"), float("-inf"), "NaN123"),
                "marker": "<nonfinite float inf>",
            }
            cycle = {"self": None, "shared": shared}
            cycle["self"] = cycle
            first = frozenset((Decimal("Infinity"), float("nan"),
                               "Infinity"))
            second = frozenset((Decimal("-Infinity"), float("-inf"),
                                "<nonfinite float -inf>"))
            evidence = [{first: shared, second: cycle,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            self.assertEqual([item["key"]["items"] for item in composite], [
                [
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "Infinity"},
                ],
                [
                    {"type": "Decimal", "value": "-Infinity"},
                    {"type": "str", "value": "<nonfinite float -inf>"},
                ],
            ])
            shared_audit = {
                "payloads": [
                    "NaN123", "-Infinity", "<nonfinite float inf>",
                    "<nonfinite float -inf>", "NaN123",
                ],
                "marker": "<nonfinite float inf>",
            }
            self.assertEqual(composite[0]["value"], shared_audit)
            self.assertEqual(composite[1]["value"], {
                "self": "<unserializable CircularReference>",
                "shared": shared_audit,
            })
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_cycle_mapping_keeps_signaling_nan_payloads_safe(self):
        messages = []
        for _ in range(2):
            shared = {
                "payloads": (Decimal("sNaN123"), Decimal("-sNaN7"),
                              Decimal("NaN123"), float("nan"),
                              "sNaN123"),
                "infinity": Decimal("Infinity"),
            }
            cycle = {"self": None, "shared": shared}
            cycle["self"] = cycle
            first = frozenset((Decimal("Infinity"), float("inf"),
                               "Infinity"))
            second = frozenset((Decimal("NaN123"), float("nan"),
                                "NaN123"))
            evidence = [{first: shared, second: cycle,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            self.assertEqual([item["key"]["items"] for item in composite], [
                [
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "str", "value": "Infinity"},
                ],
                [
                    {"type": "Decimal", "value": "NaN123"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "NaN123"},
                ],
            ])
            shared_audit = {
                "payloads": ["sNaN123", "-sNaN7", "NaN123",
                              "<nonfinite float nan>", "sNaN123"],
                "infinity": "Infinity",
            }
            self.assertEqual(composite[0]["value"], shared_audit)
            self.assertEqual(composite[1]["value"], {
                "self": "<unserializable CircularReference>",
                "shared": shared_audit,
            })
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_signaling_nan_same_name_keys_and_shared_refs_keep_counts(self):
        messages = []
        for _ in range(2):
            shared = {"payload": Decimal("sNaN123"),
                      "marker": "sNaN123"}
            decimal_key, float_key = Decimal("NaN123"), float("nan")
            nested = {
                decimal_key: shared, float_key: shared,
                "NaN123": "decimal name",
                "<nonfinite float nan>": "float name",
                "sNaN123": shared,
            }
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((Decimal("-Infinity"), float("-inf")))
            evidence = [{first: nested, second: nested,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            nested_entries = composite[0]["value"]["<audit-mapping>"]
            self.assertEqual([(item["key"]["type"],
                               item["key"]["value"])
                              for item in nested_entries], [
                ("Decimal", "NaN123"),
                ("float", "<nonfinite float nan>"),
                ("str", "NaN123"),
                ("str", "<nonfinite float nan>"),
                ("str", "sNaN123"),
            ])
            shared_audit = {"payload": "sNaN123",
                            "marker": "sNaN123"}
            self.assertEqual([item["value"] for item in nested_entries], [
                shared_audit, shared_audit, "decimal name",
                "float name", shared_audit,
            ])
            self.assertEqual(composite[1]["value"], composite[0]["value"])
            original = result["tasks"][2]["evidence"][0]
            self.assertIs(original[first], nested)
            self.assertIs(original[second], nested)
            self.assertIs(original[first][decimal_key], shared)
            self.assertIs(original[first][float_key], shared)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_signaling_nan_shared_cycle_references_keep_marker_order(self):
        messages = []
        for _ in range(2):
            shared = {"payload": Decimal("sNaN123"),
                      "marker": float("nan")}
            cycle = {"self": None, "shared": shared}
            cycle["self"] = cycle
            container = (shared, cycle, shared)
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((Decimal("-Infinity"), float("-inf")))
            evidence = [{first: container, second: container,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            shared_audit = {"payload": "sNaN123",
                            "marker": "<nonfinite float nan>"}
            expected = [shared_audit,
                        {"self": "<unserializable CircularReference>",
                         "shared": shared_audit},
                        shared_audit]
            self.assertEqual(composite[0]["value"], expected)
            self.assertEqual(composite[1]["value"], expected)
            original = result["tasks"][2]["evidence"][0]
            self.assertIs(original[first], container)
            self.assertIs(original[second], container)
            self.assertIs(original[first][0], shared)
            self.assertIs(original[first][1], cycle)
            self.assertIs(original[first][2], shared)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_containers_json_escape_across_mapping_keys_stays_stable(self):
        messages = []
        for _ in range(2):
            shared = {
                "text": "段\u2028换\n行\u2029",
                "payload": Decimal("NaN123"),
                "marker": float("inf"),
            }
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((Decimal("-Infinity"), float("-inf")))
            evidence = [{first: shared, second: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            self.assertIn("\\u2028", result["blackboard_jsonl"])
            self.assertIn("\\u2029", result["blackboard_jsonl"])
            self.assertIn("\\n", result["blackboard_jsonl"])
            self.assertNotIn("\u2028", result["blackboard_jsonl"])
            self.assertNotIn("\u2029", result["blackboard_jsonl"])
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            self.assertEqual(composite[0]["value"], composite[1]["value"])
            self.assertEqual(composite[0]["value"], {
                "text": "段\u2028换\n行\u2029",
                "payload": "NaN123",
                "marker": "<nonfinite float inf>",
            })
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_json_container_cycle_marker_keeps_chain_stable(self):
        messages = []
        for _ in range(2):
            shared = {
                "text": "段\u2028换\n行\u2029",
                "payload": Decimal("sNaN123"),
                "cycle": None,
            }
            shared["cycle"] = shared
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((Decimal("-Infinity"), float("-inf")))
            evidence = [{first: shared, second: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            self.assertIn("\\u2028", result["blackboard_jsonl"])
            self.assertIn("\\u2029", result["blackboard_jsonl"])
            self.assertIn("\\n", result["blackboard_jsonl"])
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            expected = {
                "text": "段\u2028换\n行\u2029",
                "payload": "sNaN123",
                "cycle": "<unserializable CircularReference>",
            }
            self.assertEqual(composite[0]["value"], expected)
            self.assertEqual(composite[1]["value"], expected)
            original = result["tasks"][2]["evidence"][0]
            self.assertIs(original[first], shared)
            self.assertIs(original[second], shared)
            self.assertIs(original[first]["cycle"], shared)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_duplicate_nonfinite_counts_with_cycle(self):
        messages = []
        for _ in range(2):
            shared = {
                "items": [Decimal("NaN"), Decimal("NaN"),
                          float("nan"), float("nan"),
                          Decimal("Infinity"), float("inf"),
                          "NaN", "<nonfinite float nan>"],
                "cycle": None,
            }
            shared["cycle"] = shared
            first = frozenset((Decimal("Infinity"), float("nan")))
            second = frozenset((Decimal("-Infinity"), float("-inf")))
            evidence = [{first: shared, second: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = json.loads(event["msg"])[0]["<audit-mapping>"]
            composite = [item for item in entries
                         if item["key"]["type"] == "frozenset"]
            expected = {
                "items": ["NaN", "NaN",
                           "<nonfinite float nan>",
                           "<nonfinite float nan>",
                           "Infinity", "<nonfinite float inf>",
                           "NaN", "<nonfinite float nan>"],
                "cycle": "<unserializable CircularReference>",
            }
            self.assertEqual(composite[0]["value"], expected)
            self.assertEqual(composite[1]["value"], expected)
            items = expected["items"]
            self.assertEqual(items.count("NaN"), 3)
            self.assertEqual(items.count("<nonfinite float nan>"), 3)
            self.assertEqual(items.count("Infinity"), 1)
            self.assertEqual(items.count("<nonfinite float inf>"), 1)
            original = result["tasks"][2]["evidence"][0]
            self.assertIs(original[first], shared)
            self.assertIs(original[second], shared)
            self.assertIs(original[first]["cycle"], shared)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_signed_infinity_first_type_order_is_stable(self):
        cases = (
            (
                lambda: (Decimal("Infinity"), float("inf"),
                         Decimal("-Infinity"), float("-inf")),
                [
                    {"type": "Decimal", "value": "-Infinity"},
                    {"type": "Decimal", "value": "Infinity"},
                ],
            ),
            (
                lambda: (float("inf"), Decimal("Infinity"),
                         float("-inf"), Decimal("-Infinity")),
                [
                    {"type": "float", "value": "<nonfinite float -inf>"},
                    {"type": "float", "value": "<nonfinite float inf>"},
                ],
            ),
        )
        for build_key, expected_items in cases:
            messages = []
            for _ in range(2):
                shared = {"items": [Decimal("NaN"), float("nan"),
                                  Decimal("NaN"), float("nan")],
                          "cycle": None}
                shared["cycle"] = shared
                key = frozenset(build_key())
                evidence = [{key: shared, "cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
                self.assertEqual(entry["key"]["items"], expected_items)
                self.assertEqual(entry["value"], {
                    "items": ["NaN", "<nonfinite float nan>",
                               "NaN", "<nonfinite float nan>"],
                    "cycle": "<unserializable CircularReference>",
                })
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_container_composite_mapping_orders_keep_audit_and_hash_stable(self):
        keys = (
            frozenset((Decimal("Infinity"), float("nan"))),
            frozenset((Decimal("-Infinity"), float("nan"))),
            frozenset((Decimal("NaN"), float("inf"))),
        )
        expected_keys = {
            keys[0]: [
                {"type": "Decimal", "value": "Infinity"},
                {"type": "float", "value": "<nonfinite float nan>"},
            ],
            keys[1]: [
                {"type": "Decimal", "value": "-Infinity"},
                {"type": "float", "value": "<nonfinite float nan>"},
            ],
            keys[2]: [
                {"type": "Decimal", "value": "NaN"},
                {"type": "float", "value": "<nonfinite float inf>"},
            ],
        }
        for order in (keys, (keys[2], keys[0], keys[1]),
                      (keys[1], keys[2], keys[0])):
            messages = []
            for _ in range(2):
                shared = {"items": [Decimal("NaN"), float("nan"),
                                      Decimal("Infinity"), float("inf"),
                                      "NaN", "<nonfinite float nan>"],
                          "cycle": None}
                shared["cycle"] = shared
                evidence = [{key: shared for key in order} |
                            {"cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                           if item["key"]["type"] == "frozenset"]
                self.assertEqual([entry["key"]["items"] for entry in entries],
                                 [expected_keys[key] for key in order])
                self.assertTrue(all(entry["value"] == {
                    "items": ["NaN", "<nonfinite float nan>",
                               "Infinity", "<nonfinite float inf>",
                               "NaN", "<nonfinite float nan>"],
                    "cycle": "<unserializable CircularReference>",
                } for entry in entries))
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_container_composite_first_type_switch_keeps_dedup_order(self):
        cases = (
            (
                lambda: frozenset((Decimal("Infinity"), float("inf"),
                                   Decimal("-Infinity"), float("-inf"),
                                   Decimal("NaN"), float("nan"))),
                [
                    {"type": "Decimal", "value": "-Infinity"},
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "Decimal", "value": "NaN"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                ],
            ),
            (
                lambda: frozenset((float("inf"), Decimal("Infinity"),
                                   float("-inf"), Decimal("-Infinity"),
                                   float("nan"), Decimal("NaN"))),
                [
                    {"type": "Decimal", "value": "NaN"},
                    {"type": "float", "value": "<nonfinite float -inf>"},
                    {"type": "float", "value": "<nonfinite float inf>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                ],
            ),
        )
        for build_key, expected_items in cases:
            messages = []
            for _ in range(2):
                shared = {"items": [Decimal("NaN"), float("nan"),
                                      Decimal("Infinity"), float("inf"),
                                      Decimal("NaN"), float("nan")],
                          "cycle": None}
                shared["cycle"] = shared
                composite = build_key()
                marker = frozenset((Decimal("NaN123"), "marker"))
                evidence = [{composite: shared, marker: shared,
                             "cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                           if item["key"]["type"] == "frozenset"]
                self.assertEqual(entries[0]["key"]["items"], expected_items)
                self.assertEqual(entries[1]["key"]["items"], [
                    {"type": "Decimal", "value": "NaN123"},
                    {"type": "str", "value": "marker"},
                ])
                self.assertEqual(entries[0]["value"]['cycle'],
                                 "<unserializable CircularReference>")
                self.assertEqual(entries[0]["value"]['items'].count("NaN"), 2)
                self.assertEqual(entries[0]["value"]['items'].count("<nonfinite float nan>"), 2)
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_container_composite_nan_payload_counts_stay_type_isolated(self):
        cases = (
            (
                lambda: frozenset((Decimal("NaN123"), Decimal("NaN123"),
                                   float("nan"), float("nan"),
                                   "NaN123", "<nonfinite float nan>")),
                [
                    {"type": "Decimal", "value": "NaN123"},
                    {"type": "Decimal", "value": "NaN123"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "NaN123"},
                ],
            ),
            (
                lambda: frozenset((float("nan"), Decimal("NaN456"),
                                   Decimal("-NaN123"), Decimal("NaN123"),
                                   float("nan"), "NaN123")),
                [
                    {"type": "Decimal", "value": "-NaN123"},
                    {"type": "Decimal", "value": "NaN123"},
                    {"type": "Decimal", "value": "NaN456"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "NaN123"},
                ],
            ),
        )
        for build_key, expected_items in cases:
            messages = []
            for _ in range(2):
                shared = {"payloads": [Decimal("NaN123"), Decimal("-NaN123"),
                                          Decimal("NaN123"), float("nan"),
                                          float("nan"), "NaN123",
                                          "<nonfinite float nan>"],
                          "cycle": None}
                shared["cycle"] = shared
                key = build_key()
                evidence = [{key: shared, "cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
                self.assertEqual(entry["key"]["items"], expected_items)
                self.assertEqual(entry["value"]["payloads"].count("NaN123"), 3)
                self.assertEqual(entry["value"]["payloads"].count("-NaN123"), 1)
                self.assertEqual(entry["value"]["payloads"].count("<nonfinite float nan>"), 3)
                self.assertEqual(entry["value"]["cycle"],
                                 "<unserializable CircularReference>")
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_container_composite_value_signaling_nan_counts_stay_stable(self):
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("sNaN123"),
                                      Decimal("-sNaN7"), Decimal("NaN123"),
                                      float("nan"), float("nan"),
                                      "sNaN123", "<nonfinite float nan>"],
                      "cycle": None}
            shared["cycle"] = shared
            key = frozenset((Decimal("NaN123"), float("nan"),
                             "sNaN123"))
            evidence = [{key: shared, "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
            self.assertEqual(entry["key"]["items"], [
                {"type": "Decimal", "value": "NaN123"},
                {"type": "float", "value": "<nonfinite float nan>"},
                {"type": "str", "value": "sNaN123"},
            ])
            payloads = entry["value"]["payloads"]
            self.assertEqual(payloads.count("sNaN123"), 3)
            self.assertEqual(payloads.count("-sNaN7"), 1)
            self.assertEqual(payloads.count("NaN123"), 1)
            self.assertEqual(payloads.count("<nonfinite float nan>"), 3)
            self.assertEqual(entry["value"]["cycle"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_composite_value_signaling_nan_infinity_order_stays_isolated(self):
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("Infinity"),
                                      float("inf"), Decimal("-Infinity"),
                                      float("-inf"), Decimal("sNaN123"),
                                      "Infinity", "<nonfinite float inf>"],
                      "cycle": None}
            shared["cycle"] = shared
            key = frozenset((Decimal("Infinity"), float("inf"),
                             float("nan"), "Infinity"))
            evidence = [{key: shared, "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
            self.assertEqual(entry["key"]["items"], [
                {"type": "Decimal", "value": "Infinity"},
                {"type": "float", "value": "<nonfinite float nan>"},
                {"type": "str", "value": "Infinity"},
            ])
            payloads = entry["value"]["payloads"]
            self.assertEqual(payloads.count("sNaN123"), 2)
            self.assertEqual(payloads.count("Infinity"), 2)
            self.assertEqual(payloads.count("-Infinity"), 1)
            self.assertEqual(payloads.count("<nonfinite float inf>"), 2)
            self.assertEqual(payloads.count("<nonfinite float -inf>"), 1)
            self.assertEqual(entry["value"]["cycle"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_signaling_nan_with_signed_infinity_type_switch_is_stable(self):
        cases = (
            (
                lambda: frozenset((Decimal("Infinity"), float("inf"),
                                   Decimal("-Infinity"), float("-inf"),
                                   "Infinity", float("nan"))),
                [
                    {"type": "Decimal", "value": "-Infinity"},
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "Infinity"},
                ],
            ),
            (
                lambda: frozenset((float("inf"), Decimal("Infinity"),
                                   float("-inf"), Decimal("-Infinity"),
                                   "Infinity", float("nan"))),
                [
                    {"type": "float", "value": "<nonfinite float -inf>"},
                    {"type": "float", "value": "<nonfinite float inf>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "Infinity"},
                ],
            ),
        )
        for build_key, expected_items in cases:
            messages = []
            for _ in range(2):
                shared = {"payloads": [Decimal("sNaN123"), Decimal("Infinity"),
                                          float("inf"), Decimal("-Infinity"),
                                          float("-inf"), Decimal("sNaN123"),
                                          "Infinity"],
                          "cycle": None}
                shared["cycle"] = shared
                key = build_key()
                evidence = [{key: shared, "cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
                self.assertEqual(entry["key"]["items"], expected_items)
                self.assertEqual(entry["value"]["payloads"].count("sNaN123"), 2)
                self.assertEqual(entry["value"]["payloads"].count("Infinity"), 2)
                self.assertEqual(entry["value"]["payloads"].count("-Infinity"), 1)
                self.assertEqual(entry["value"]["cycle"],
                                 "<unserializable CircularReference>")
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_container_duplicate_signaling_nan_with_infinity_type_switch_counts(self):
        cases = (
            (
                lambda: frozenset((Decimal("Infinity"), float("inf"),
                                   Decimal("-Infinity"), float("-inf"),
                                   "Infinity", float("nan"))),
                [
                    {"type": "Decimal", "value": "-Infinity"},
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "Infinity"},
                ],
            ),
            (
                lambda: frozenset((float("inf"), Decimal("Infinity"),
                                   float("-inf"), Decimal("-Infinity"),
                                   "Infinity", float("nan"))),
                [
                    {"type": "float", "value": "<nonfinite float -inf>"},
                    {"type": "float", "value": "<nonfinite float inf>"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                    {"type": "str", "value": "Infinity"},
                ],
            ),
        )
        for build_key, expected_items in cases:
            messages = []
            for _ in range(2):
                shared = {"payloads": [Decimal("sNaN123"), Decimal("sNaN123"),
                                          Decimal("-sNaN7"), Decimal("Infinity"),
                                          float("inf"), Decimal("-Infinity"),
                                          float("-inf"), "sNaN123",
                                          "Infinity", "<nonfinite float inf>"],
                          "cycle": None}
                shared["cycle"] = shared
                key = build_key()
                evidence = [{key: shared, "cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                entry = json.loads(event["msg"])[0]["<audit-mapping>"][0]
                self.assertEqual(entry["key"]["items"], expected_items)
                payloads = entry["value"]["payloads"]
                self.assertEqual(payloads.count("sNaN123"), 3)
                self.assertEqual(payloads.count("-sNaN7"), 1)
                self.assertEqual(payloads.count("Infinity"), 2)
                self.assertEqual(payloads.count("-Infinity"), 1)
                self.assertEqual(payloads.count("<nonfinite float inf>"), 2)
                self.assertEqual(payloads.count("<nonfinite float -inf>"), 1)
                self.assertEqual(entry["value"]["cycle"],
                                 "<unserializable CircularReference>")
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_container_multi_key_signaling_nan_infinity_references_stay_consistent(self):
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("sNaN123"),
                                      Decimal("-sNaN7"), Decimal("Infinity"),
                                      float("inf"), Decimal("-Infinity"),
                                      float("-inf"), "sNaN123",
                                      "Infinity", "<nonfinite float inf>"],
                      "cycle": None}
            shared["cycle"] = shared
            first = frozenset((Decimal("Infinity"), float("inf"),
                               float("nan")))
            second = frozenset((float("inf"), Decimal("Infinity"),
                                Decimal("NaN")))
            third = frozenset((Decimal("-Infinity"), float("-inf"),
                               "Infinity"))
            evidence = [{first: shared, second: shared, third: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual([entry["key"]["items"] for entry in entries], [
                [
                    {"type": "Decimal", "value": "Infinity"},
                    {"type": "float", "value": "<nonfinite float nan>"},
                ],
                [
                    {"type": "Decimal", "value": "NaN"},
                    {"type": "float", "value": "<nonfinite float inf>"},
                ],
                [
                    {"type": "Decimal", "value": "-Infinity"},
                    {"type": "str", "value": "Infinity"},
                ],
            ])
            self.assertTrue(all(entry["value"] == entries[0]["value"]
                                for entry in entries))
            payloads = entries[0]["value"]["payloads"]
            self.assertEqual(payloads.count("sNaN123"), 3)
            self.assertEqual(payloads.count("Infinity"), 2)
            self.assertEqual(payloads.count("<nonfinite float inf>"), 2)
            self.assertEqual(entries[0]["value"]["cycle"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_multi_key_signaling_nan_unicode_escape_stays_stable(self):
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("Infinity"),
                                      float("inf"), "段\u2028换\n行\u2029",
                                      "<nonfinite float inf>"],
                      "cycle": None}
            shared["cycle"] = shared
            first = frozenset((Decimal("Infinity"), float("inf"),
                               float("nan")))
            second = frozenset((float("inf"), Decimal("Infinity"),
                                Decimal("NaN")))
            evidence = [{first: shared, second: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            self.assertIn("\\u2028", result["blackboard_jsonl"])
            self.assertIn("\\u2029", result["blackboard_jsonl"])
            self.assertIn("\\n", result["blackboard_jsonl"])
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            self.assertEqual(entries[0]["value"]["payloads"].count("sNaN123"), 1)
            self.assertEqual(entries[0]["value"]["payloads"].count("Infinity"), 1)
            self.assertEqual(entries[0]["value"]["cycle"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_unicode_escape_duplicate_nonfinite_counts_stay_stable(self):
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("NaN"), Decimal("NaN"),
                                      float("nan"), float("nan"),
                                      Decimal("Infinity"), float("inf"),
                                      "NaN", "<nonfinite float nan>",
                                      "段\u2028换\n行\u2029"],
                      "cycle": None}
            shared["cycle"] = shared
            first = frozenset((Decimal("Infinity"), float("inf"),
                               float("nan")))
            second = frozenset((float("inf"), Decimal("Infinity"),
                                Decimal("NaN")))
            evidence = [{first: shared, second: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            jsonl = result["blackboard_jsonl"]
            self.assertTrue(jsonl.isascii())
            self.assertIn("\\u2028", jsonl)
            self.assertIn("\\u2029", jsonl)
            self.assertIn("\\n", jsonl)
            rows = [json.loads(line) for line in jsonl.splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            payloads = entries[0]["value"]["payloads"]
            self.assertEqual(payloads.count("NaN"), 3)
            self.assertEqual(payloads.count("<nonfinite float nan>"), 3)
            self.assertEqual(payloads.count("Infinity"), 1)
            self.assertEqual(payloads.count("<nonfinite float inf>"), 1)
            self.assertEqual(entries[0]["value"]["cycle"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_comprehensive_unicode_payload_type_switch_is_stable(self):
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("sNaN123"),
                                      Decimal("NaN123"), float("nan"),
                                      float("nan"), Decimal("Infinity"),
                                      float("inf"), Decimal("-Infinity"),
                                      float("-inf"), "sNaN123",
                                      "Infinity", "<nonfinite float inf>",
                                      "段\u2028换\n行\u2029"],
                      "cycle": None}
            shared["cycle"] = shared
            first = frozenset((Decimal("Infinity"), float("inf"),
                               Decimal("-Infinity"), float("-inf"),
                               float("nan")))
            second = frozenset((float("inf"), Decimal("Infinity"),
                                float("-inf"), Decimal("-Infinity"),
                                Decimal("NaN123")))
            evidence = [{first: shared, second: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            jsonl = result["blackboard_jsonl"]
            self.assertTrue(jsonl.isascii())
            self.assertIn("\\u2028", jsonl)
            self.assertIn("\\u2029", jsonl)
            self.assertIn("\\n", jsonl)
            rows = [json.loads(line) for line in jsonl.splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["key"]["items"], [
                {"type": "Decimal", "value": "-Infinity"},
                {"type": "Decimal", "value": "Infinity"},
                {"type": "float", "value": "<nonfinite float nan>"},
            ])
            self.assertEqual(entries[1]["key"]["items"], [
                {"type": "Decimal", "value": "NaN123"},
                {"type": "float", "value": "<nonfinite float -inf>"},
                {"type": "float", "value": "<nonfinite float inf>"},
            ])
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            payloads = entries[0]["value"]["payloads"]
            self.assertEqual(payloads.count("sNaN123"), 3)
            self.assertEqual(payloads.count("NaN123"), 1)
            self.assertEqual(payloads.count("Infinity"), 2)
            self.assertEqual(payloads.count("-Infinity"), 1)
            self.assertEqual(payloads.count("<nonfinite float inf>"), 2)
            self.assertEqual(payloads.count("<nonfinite float -inf>"), 1)
            self.assertEqual(payloads.count("<nonfinite float nan>"), 2)
            self.assertEqual(entries[0]["value"]["cycle"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_comprehensive_multi_key_order_and_type_switch_stay_stable(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           Decimal("-Infinity"), float("-inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            float("-inf"), Decimal("-Infinity"),
                            Decimal("NaN123")))
        third = frozenset((Decimal("NaN123"), "marker"))
        expected = {
            first: [
                {"type": "Decimal", "value": "-Infinity"},
                {"type": "Decimal", "value": "Infinity"},
                {"type": "float", "value": "<nonfinite float nan>"},
            ],
            second: [
                {"type": "Decimal", "value": "NaN123"},
                {"type": "float", "value": "<nonfinite float -inf>"},
                {"type": "float", "value": "<nonfinite float inf>"},
            ],
            third: [
                {"type": "Decimal", "value": "NaN123"},
                {"type": "str", "value": "marker"},
            ],
        }
        for order in ((first, second, third), (third, first, second),
                      (second, third, first)):
            messages = []
            for _ in range(2):
                shared = {"payloads": [Decimal("sNaN123"), Decimal("NaN123"),
                                          float("nan"), float("nan"),
                                          Decimal("Infinity"), float("inf"),
                                          Decimal("-Infinity"), float("-inf"),
                                          "段\u2028换\n行\u2029"],
                          "cycle": None}
                shared["cycle"] = shared
                evidence = [{key: shared for key in order} |
                            {"cmd": "odd", "exit": 1,
                             "output_tail": "bad evidence"}]
                with patch("demo.workflow.execute_acceptance",
                           return_value=evidence):
                    result = run_demo("auto")
                self.assertTrue(result["blackboard_jsonl"].isascii())
                rows = [json.loads(line)
                        for line in result["blackboard_jsonl"].splitlines()]
                self.assertEqual(rows, result["blackboard"])
                self.assertTrue(verify_chain(rows))
                event = next(row for row in rows if row["type"] == "test")
                entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                           if item["key"]["type"] == "frozenset"]
                self.assertEqual([entry["key"]["items"] for entry in entries],
                                 [expected[key] for key in order])
                self.assertTrue(all(entry["value"] == entries[0]["value"]
                                    for entry in entries))
                self.assertEqual(entries[0]["value"]["payloads"].count("<nonfinite float nan>"), 2)
                self.assertEqual(entries[0]["value"]["payloads"].count("Infinity"), 1)
                self.assertEqual(entries[0]["value"]["payloads"].count("-Infinity"), 1)
                self.assertEqual(entries[0]["value"]["cycle"],
                                 "<unserializable CircularReference>")
                messages.append(event["msg"])
            self.assertEqual(messages[0], messages[1])

    def test_shared_container_multi_key_shared_and_cycle_order_stays_stable(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            Decimal("NaN")))
        third = frozenset((Decimal("-Infinity"), float("-inf"),
                           "Infinity"))
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("NaN123"),
                                      float("nan"), Decimal("Infinity"),
                                      float("inf"), "段\u2028换\n行\u2029"],
                      "cycle": None}
            shared["cycle"] = shared
            cycle = {"shared": shared, "self": None}
            cycle["self"] = cycle
            evidence = [{first: shared, second: cycle, third: shared,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(len(entries), 3)
            self.assertEqual(entries[0]["value"], entries[2]["value"])
            self.assertEqual(entries[1]["value"]["self"],
                             "<unserializable CircularReference>")
            self.assertEqual(entries[1]["value"]["shared"], entries[0]["value"])
            self.assertEqual(entries[0]["value"]["cycle"],
                             "<unserializable CircularReference>")
            self.assertEqual(entries[0]["value"]["payloads"].count("sNaN123"), 1)
            self.assertEqual(entries[0]["value"]["payloads"].count("<nonfinite float nan>"), 1)
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_repeated_object_and_cycle_nested_order_stays_stable(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            Decimal("NaN")))
        messages = []
        for _ in range(2):
            shared = {"payload": Decimal("sNaN123"),
                      "marker": "段\u2028换\n行\u2029",
                      "cycle": None}
            shared["cycle"] = shared
            cycle = {"shared": shared, "self": None}
            cycle["self"] = cycle
            container = (shared, shared, cycle, shared)
            evidence = [{first: container, second: container,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            value = entries[0]["value"]
            self.assertEqual(len(value), 4)
            self.assertEqual(value[0], value[1])
            self.assertEqual(value[0], value[3])
            self.assertEqual(value[0]["payload"], "sNaN123")
            self.assertEqual(value[0]["cycle"],
                             "<unserializable CircularReference>")
            self.assertEqual(value[2]["self"],
                             "<unserializable CircularReference>")
            self.assertEqual(value[2]["shared"], value[0])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_deep_list_tuple_references_and_cycles_stay_ordered(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            Decimal("NaN")))
        messages = []
        for _ in range(2):
            shared = {"payload": Decimal("sNaN123"),
                      "marker": "段\u2028换\n行\u2029",
                      "cycle": None}
            shared["cycle"] = shared
            cycle = {"shared": shared, "self": None}
            cycle["self"] = cycle
            nested = ([shared, (shared, cycle)],
                      (cycle, [shared]))
            evidence = [{first: nested, second: nested,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            self.assertTrue(result["blackboard_jsonl"].isascii())
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            value = entries[0]["value"]
            self.assertEqual(value[0][0], value[0][1][0])
            self.assertEqual(value[0][0]["payload"], "sNaN123")
            self.assertEqual(value[0][1][1]["self"],
                             "<unserializable CircularReference>")
            self.assertEqual(value[1][0]["self"],
                             "<unserializable CircularReference>")
            self.assertEqual(value[1][1][0], value[0][0])
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_deep_nested_duplicate_nonfinite_counts_type_switch(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           Decimal("-Infinity"), float("-inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            float("-inf"), Decimal("-Infinity"),
                            Decimal("NaN123")))
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("NaN"), Decimal("NaN"),
                                      float("nan"), float("nan"),
                                      Decimal("Infinity"), float("inf"),
                                      "NaN", "<nonfinite float nan>"],
                      "cycle": None}
            shared["cycle"] = shared
            cycle = {"shared": shared, "self": None}
            cycle["self"] = cycle
            nested = ([shared, (cycle, [shared, shared])], (shared, cycle))
            evidence = [{first: nested, second: nested,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            deep = entries[0]["value"]
            payloads = deep[0][0]["payloads"]
            self.assertEqual(payloads.count("NaN"), 3)
            self.assertEqual(payloads.count("<nonfinite float nan>"), 3)
            self.assertEqual(payloads.count("Infinity"), 1)
            self.assertEqual(payloads.count("<nonfinite float inf>"), 1)
            self.assertEqual(deep[0][1][0]["self"],
                             "<unserializable CircularReference>")
            self.assertEqual(deep[1][1]["self"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_deep_signaling_nan_unicode_nested_stability(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            Decimal("NaN123")))
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("sNaN123"),
                                      Decimal("-sNaN7"), Decimal("NaN123"),
                                      float("nan"), "sNaN123",
                                      "段\u2028换\n行\u2029"],
                      "cycle": None}
            shared["cycle"] = shared
            cycle = {"shared": shared, "self": None}
            cycle["self"] = cycle
            nested = ([shared, (cycle, [shared, cycle])], (shared, [cycle]))
            evidence = [{first: nested, second: nested,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            jsonl = result["blackboard_jsonl"]
            self.assertTrue(jsonl.isascii())
            self.assertIn("\\u2028", jsonl)
            self.assertIn("\\u2029", jsonl)
            self.assertIn("\\n", jsonl)
            rows = [json.loads(line) for line in jsonl.splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            value = entries[0]["value"]
            payloads = value[0][0]["payloads"]
            self.assertEqual(payloads.count("sNaN123"), 3)
            self.assertEqual(payloads.count("-sNaN7"), 1)
            self.assertEqual(payloads.count("NaN123"), 1)
            self.assertEqual(value[0][0]["cycle"],
                             "<unserializable CircularReference>")
            self.assertEqual(value[0][1][0]["self"],
                             "<unserializable CircularReference>")
            self.assertEqual(value[1][1][0]["self"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_deep_signaling_nan_infinity_cycle_counts_stay_stable(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           Decimal("-Infinity"), float("-inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            float("-inf"), Decimal("-Infinity"),
                            Decimal("NaN123")))
        messages = []
        for _ in range(2):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("sNaN123"),
                                      Decimal("-sNaN7"), Decimal("Infinity"),
                                      float("inf"), Decimal("-Infinity"),
                                      float("-inf"), float("nan"),
                                      "sNaN123", "Infinity"],
                      "cycle": None}
            shared["cycle"] = shared
            cycle = {"shared": shared, "self": None}
            cycle["self"] = cycle
            nested = ([shared, (cycle, [shared, cycle])], (shared, [cycle]))
            evidence = [{first: nested, second: nested,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            payloads = entries[0]["value"][0][0]["payloads"]
            self.assertEqual(payloads.count("sNaN123"), 3)
            self.assertEqual(payloads.count("-sNaN7"), 1)
            self.assertEqual(payloads.count("Infinity"), 2)
            self.assertEqual(payloads.count("-Infinity"), 1)
            self.assertEqual(payloads.count("<nonfinite float inf>"), 1)
            self.assertEqual(payloads.count("<nonfinite float -inf>"), 1)
            self.assertEqual(payloads.count("<nonfinite float nan>"), 1)
            self.assertEqual(entries[0]["value"][0][0]["cycle"],
                             "<unserializable CircularReference>")
            self.assertEqual(entries[0]["value"][0][1][0]["self"],
                             "<unserializable CircularReference>")
            messages.append(event["msg"])
        self.assertEqual(messages[0], messages[1])

    def test_shared_container_deep_type_switch_references_unicode_long_hash_stability(self):
        first = frozenset((Decimal("Infinity"), float("inf"),
                           float("nan")))
        second = frozenset((float("inf"), Decimal("Infinity"),
                            Decimal("NaN123")))
        messages = []
        for _ in range(3):
            shared = {"payloads": [Decimal("sNaN123"), Decimal("NaN123"),
                                      float("nan"), Decimal("Infinity"),
                                      float("inf"), "段\u2028换\n行\u2029"],
                      "cycle": None}
            shared["cycle"] = shared
            cycle = {"shared": shared, "self": None}
            cycle["self"] = cycle
            nested = ([shared, (shared, cycle)], (cycle, [shared, shared]))
            evidence = [{first: nested, second: nested,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with patch("demo.workflow.execute_acceptance",
                       return_value=evidence):
                result = run_demo("auto")
            jsonl = result["blackboard_jsonl"]
            self.assertTrue(jsonl.isascii())
            self.assertIn("\\u2028", jsonl)
            self.assertIn("\\u2029", jsonl)
            rows = [json.loads(line) for line in jsonl.splitlines()]
            self.assertEqual(rows, result["blackboard"])
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            messages.append(event["msg"])
            entries = [item for item in json.loads(event["msg"])[0]["<audit-mapping>"]
                       if item["key"]["type"] == "frozenset"]
            self.assertEqual(entries[0]["value"], entries[1]["value"])
            self.assertEqual(entries[0]["value"][0][0]["cycle"],
                             "<unserializable CircularReference>")
            self.assertEqual(entries[0]["value"][0][1][1]["self"],
                             "<unserializable CircularReference>")
        self.assertEqual(messages[0], messages[1])
        self.assertEqual(messages[1], messages[2])

    def test_distinct_nan_mapping_keys_keep_separate_audit_entries(self):
        first_nan, second_nan = float("nan"), float("nan")
        evidence = [{first_nan: "first nan", second_nan: "second nan",
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertEqual(task["evidence"][0][first_nan], "first nan")
        self.assertEqual(task["evidence"][0][second_nan], "second nan")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(test_event["msg"])[0]["<audit-mapping>"]
        nan_entries = [item for item in audited
                       if item["key"]["value"] == "<nonfinite float nan>"]
        self.assertEqual([item["value"] for item in nan_entries],
                         ["first nan", "second nan"])
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_bool_int_equivalent_mapping_keys_follow_python_dict_semantics(self):
        cases = ((True, "bool first", 1, "int overwrite", "bool"),
                 (1, "int first", True, "bool overwrite", "int"))
        for first_key, first_value, second_key, second_value, expected_type in cases:
            evidence = [{first_key: first_value, second_key: second_value,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with self.subTest(case=cases.index((first_key, first_value, second_key,
                                                second_value, expected_type))), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            numeric = [item for item in audited
                       if item["key"]["type"] in {"bool", "int"}]
            self.assertEqual(len(numeric), 1)
            self.assertEqual(numeric[0]["key"]["type"], expected_type)
            self.assertEqual(numeric[0]["value"], second_value)

    def test_float_int_equivalent_mapping_keys_follow_python_dict_semantics(self):
        cases = ((1, "int first", 1.0, "float overwrite", "int"),
                 (1.0, "float first", 1, "int overwrite", "float"))
        for first_key, first_value, second_key, second_value, expected_type in cases:
            evidence = [{first_key: first_value, second_key: second_value,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with self.subTest(first_key=first_key), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            numeric = [item for item in audited
                       if item["key"]["type"] in {"int", "float"}]
            self.assertEqual(len(numeric), 1)
            self.assertEqual(numeric[0]["key"]["type"], expected_type)
            self.assertEqual(numeric[0]["value"], second_value)

    def test_decimal_fraction_equivalent_mapping_keys_keep_python_semantics(self):
        cases = ((Decimal(1), "decimal first", Fraction(1, 1),
                  "fraction overwrite", "Decimal"),
                 (Fraction(1, 1), "fraction first", Decimal(1),
                  "decimal overwrite", "Fraction"))
        for first_key, first_value, second_key, second_value, expected_type in cases:
            evidence = [{first_key: first_value, second_key: second_value,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            self.assertEqual(len(evidence[0]), 4)
            with self.subTest(expected_type=expected_type), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            numeric = [item for item in audited
                       if item["key"]["type"] in {"Decimal", "Fraction"}]
            self.assertEqual(len(numeric), 1)
            self.assertEqual(numeric[0]["key"]["type"], expected_type)
            self.assertEqual(numeric[0]["value"], second_value)

    def test_decimal_float_equivalent_mapping_keys_keep_python_semantics(self):
        cases = ((Decimal(1), "decimal first", 1.0, "float overwrite", "Decimal"),
                 (1.0, "float first", Decimal(1), "decimal overwrite", "float"))
        for first_key, first_value, second_key, second_value, expected_type in cases:
            evidence = [{first_key: first_value, second_key: second_value,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with self.subTest(expected_type=expected_type), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            numeric = [item for item in audited
                       if item["key"]["type"] in {"Decimal", "float"}]
            self.assertEqual(len(numeric), 1)
            self.assertEqual(numeric[0]["key"]["type"], expected_type)
            self.assertEqual(numeric[0]["value"], second_value)

    def test_decimal_integer_and_fraction_equivalent_keys_keep_semantics(self):
        cases = ((Decimal(1), "decimal first", 1, "int overwrite", "Decimal"),
                 (1, "int first", Decimal(1), "decimal overwrite", "int"),
                 (Decimal(1), "decimal first", Fraction(1, 1),
                  "fraction overwrite", "Decimal"),
                 (Fraction(1, 1), "fraction first", Decimal(1),
                  "decimal overwrite", "Fraction"))
        for first_key, first_value, second_key, second_value, expected_type in cases:
            evidence = [{first_key: first_value, second_key: second_value,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with self.subTest(expected_type=expected_type), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            numeric = [item for item in audited
                       if item["key"]["type"] in {"Decimal", "Fraction", "int"}]
            self.assertEqual(len(numeric), 1)
            self.assertEqual(numeric[0]["key"]["type"], expected_type)
            self.assertEqual(numeric[0]["value"], second_value)

    def test_unequal_decimal_fraction_keys_remain_separate(self):
        decimal_key, fraction_key = Decimal("1.1"), Fraction(3, 2)
        evidence = [{decimal_key: "decimal value", fraction_key: "fraction value",
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        self.assertNotEqual(decimal_key, fraction_key)
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertEqual(task["evidence"][0][decimal_key], "decimal value")
        self.assertEqual(task["evidence"][0][fraction_key], "fraction value")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(event["msg"])[0]["<audit-mapping>"]
        numeric = [item for item in audited
                   if item["key"]["type"] in {"Decimal", "Fraction"}]
        self.assertEqual([(item["key"]["type"], item["key"]["value"],
                           item["value"]) for item in numeric],
                         [("Decimal", "1.1", "decimal value"),
                          ("Fraction", "3/2", "fraction value")])
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_signed_zero_numeric_keys_follow_overwrite_semantics(self):
        cases = ((-0.0, "negative float zero", 0.0, "positive float overwrite",
                  "float", "-0.0"),
                 (Decimal("-0"), "negative decimal zero", Decimal("0"),
                  "positive decimal overwrite", "Decimal", "-0"),
                 (-0.0, "negative float zero", Decimal("0"),
                  "decimal overwrite", "float", "-0.0"))
        for first_key, first_value, second_key, second_value, expected_type, expected_value in cases:
            evidence = [{first_key: first_value, second_key: second_value,
                         "cmd": "odd", "exit": 1,
                         "output_tail": "bad evidence"}]
            with self.subTest(expected_type=expected_type), \
                    patch("demo.workflow.execute_acceptance", return_value=evidence):
                result = run_demo("auto")
            rows = [json.loads(line)
                    for line in result["blackboard_jsonl"].splitlines()]
            self.assertTrue(verify_chain(rows))
            event = next(row for row in rows if row["type"] == "test")
            audited = json.loads(event["msg"])[0]["<audit-mapping>"]
            numeric = [item for item in audited
                       if item["key"]["type"] in {"float", "Decimal"}]
            self.assertEqual(len(numeric), 1)
            self.assertEqual(numeric[0]["key"]["type"], expected_type)
            self.assertEqual(numeric[0]["key"]["value"], expected_value)
            self.assertEqual(numeric[0]["value"], second_value)

    def test_failed_verification_unicode_output_survives_jsonl(self):
        cmd = "python3 -m unittest discover -s demo/sample_tests"
        output = "失败\u0085细节\u2028继续\u2029结束\n尾部"
        evidence = [{"cmd": cmd, "exit": 1, "output_tail": output}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence), \
                patch("demo.workflow.route_followup") as followup:
            result = run_demo("auto", followup_message="继续排查")
            followup.assert_not_called()
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertEqual(result["tasks"][2]["evidence"], evidence)
        self.assertIsNone(result["delivery"])
        self.assertIsNone(result["followup"])
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        test_event = next(row for row in rows if row["type"] == "test")
        self.assertEqual(json.loads(test_event["msg"]), evidence)
        self.assertEqual(rows[-1]["type"], "review")
        self.assertIn("rejected", rows[-1]["msg"])
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_decimal_nan_and_infinity_keys_have_explicit_audit_semantics(self):
        nan_one, nan_two = Decimal("NaN"), Decimal("NaN")
        evidence = [{nan_one: "first nan", nan_two: "second nan",
                     Decimal("Infinity"): "decimal infinity",
                     float("inf"): "float infinity overwrite",
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        task = result["tasks"][2]
        self.assertEqual(task["evidence"][0][nan_one], "first nan")
        self.assertEqual(task["evidence"][0][nan_two], "second nan")
        self.assertEqual(task["evidence"][0][Decimal("Infinity")],
                         "float infinity overwrite")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(event["msg"])[0]["<audit-mapping>"]
        decimal_keys = [item for item in audited
                        if item["key"]["type"] == "Decimal"]
        self.assertEqual([(item["key"]["value"], item["value"])
                          for item in decimal_keys],
                         [("NaN", "first nan"), ("NaN", "second nan"),
                          ("Infinity", "float infinity overwrite")])
        self.assertEqual(task["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_nonfinite_decimal_and_float_keys_keep_nan_identity_and_infinity_overwrite(self):
        decimal_nan, float_nan = Decimal("NaN"), float("nan")
        evidence = [{decimal_nan: "decimal nan", float_nan: "float nan",
                     Decimal("-Infinity"): "decimal negative infinity",
                     float("-inf"): "float negative overwrite",
                     Decimal("Infinity"): "decimal infinity",
                     float("inf"): "float positive overwrite",
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        original = result["tasks"][2]["evidence"][0]
        self.assertEqual(original[decimal_nan], "decimal nan")
        self.assertEqual(original[float_nan], "float nan")
        self.assertEqual(original[Decimal("-Infinity")], "float negative overwrite")
        self.assertEqual(original[Decimal("Infinity")], "float positive overwrite")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(event["msg"])[0]["<audit-mapping>"]
        numeric = [item for item in audited
                   if item["key"]["type"] in {"Decimal", "float"}]
        self.assertEqual(
            [(item["key"]["type"], item["key"]["value"], item["value"])
             for item in numeric],
            [("Decimal", "NaN", "decimal nan"),
             ("float", "<nonfinite float nan>", "float nan"),
             ("Decimal", "-Infinity", "float negative overwrite"),
             ("Decimal", "Infinity", "float positive overwrite")])
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_decimal_nan_payload_and_signaling_nan_audit_boundaries(self):
        positive, negative = Decimal("NaN123"), Decimal("-NaN123")
        signaling_values = [Decimal("sNaN123"), Decimal("-sNaN7")]
        evidence = [{positive: "positive payload", negative: "negative payload",
                     "meta": signaling_values, "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        original = result["tasks"][2]["evidence"][0]
        self.assertEqual(original[positive], "positive payload")
        self.assertEqual(original[negative], "negative payload")
        self.assertEqual(original["meta"], signaling_values)
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(event["msg"])[0]["<audit-mapping>"]
        payloads = [item for item in audited
                    if item["key"]["type"] == "Decimal"]
        self.assertEqual([(item["key"]["value"], item["value"])
                          for item in payloads],
                         [("NaN123", "positive payload"),
                          ("-NaN123", "negative payload")])
        meta = next(item["value"] for item in audited
                    if item["key"] == {"type": "str", "value": "meta"})
        self.assertEqual(meta, ["sNaN123", "-sNaN7"])
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_decimal_nan_payload_and_float_nan_markers_do_not_collide_with_strings(self):
        decimal_key, float_key = Decimal("NaN123"), float("nan")
        evidence = [{decimal_key: "decimal payload", "NaN123": "string payload",
                     float_key: "float nan", "<nonfinite float nan>": "string marker",
                     "cmd": "odd", "exit": 1,
                     "output_tail": "bad evidence"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            result = run_demo("auto")
        original = result["tasks"][2]["evidence"][0]
        self.assertEqual(original[decimal_key], "decimal payload")
        self.assertEqual(original["NaN123"], "string payload")
        self.assertEqual(original[float_key], "float nan")
        self.assertEqual(original["<nonfinite float nan>"], "string marker")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(verify_chain(rows))
        event = next(row for row in rows if row["type"] == "test")
        audited = json.loads(event["msg"])[0]["<audit-mapping>"]
        self.assertEqual(
            [(item["key"]["type"], item["key"]["value"], item["value"])
             for item in audited[:4]],
            [("Decimal", "NaN123", "decimal payload"),
             ("str", "NaN123", "string payload"),
             ("float", "<nonfinite float nan>", "float nan"),
             ("str", "<nonfinite float nan>", "string marker")])
        self.assertEqual(result["tasks"][2]["status"], "doing")
        self.assertFalse(any(row["type"] in {"done", "deliver", "followup"}
                             for row in rows))

    def test_review_error_control_chars_survive_jsonl(self):
        error = ValueError("审核失败\u0085细节\u2028继续\u2029结束\n尾部")
        with patch("demo.workflow.verify_task", side_effect=error):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        self.assertEqual(rows[-1]["type"], "review")
        self.assertEqual(rows[-1]["msg"], f"rejected: {error}")
        self.assertEqual(result["tasks"][2]["status"], "doing")

    def test_completion_rejection_control_chars_survive_jsonl(self):
        error = ValueError("完成失败\u0085细节\u2028继续\u2029结束\n尾部")
        with patch("demo.workflow.complete_task", side_effect=error):
            result = run_demo("auto")
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        self.assertEqual(rows[-1]["type"], "note")
        self.assertEqual(rows[-1]["msg"], f"completion rejected: {error}")
        self.assertEqual(result["tasks"][2]["status"], "review")
        self.assertIsNone(result["delivery"])

    def test_delivery_control_chars_survive_jsonl(self):
        from demo.delivery import build_report as real_build_report

        def custom_report(task):
            report = real_build_report(task)
            report["title"] = "交付\u0085标题\u2028继续\u2029结束\n尾部"
            report["source"] = "规则\u0085来源\u2028继续\u2029结束"
            return report

        with patch("demo.workflow.build_report", side_effect=custom_report):
            result = run_demo("auto")
        self.assertTrue(validate_report(result["delivery"]))
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        self.assertEqual(json.loads(rows[-1]["msg"]), result["delivery"])
        self.assertEqual(result["delivery"]["title"], "交付\u0085标题\u2028继续\u2029结束\n尾部")
        self.assertEqual(result["delivery"]["source"], "规则\u0085来源\u2028继续\u2029结束")

    def test_delivery_and_followup_control_chars_survive_jsonl(self):
        from demo.delivery import build_report as real_build_report
        title = "交付\u0085标题\u2028继续\u2029结束"
        source = "规则\u0085来源\u2028继续\u2029结束"
        message = "跟进\u0085消息\u2028继续\u2029结束\n尾部"

        def custom_report(task):
            report = real_build_report(task)
            report["title"] = title
            report["source"] = source
            return report

        with patch("demo.workflow.build_report", side_effect=custom_report):
            result = run_demo("auto", followup_message=message)
        self.assertTrue(validate_report(result["delivery"]))
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertTrue(verify_chain(rows))
        self.assertEqual(json.loads(rows[-1]["msg"])["message"], message)
        self.assertEqual(json.loads(rows[-2]["msg"]), result["delivery"])

    def test_authorized_trigger_builds_complete_hierarchy(self):
        result = prepare_demo("auto", approved_by="demo-owner")
        goal, parent, child = result["tasks"]
        self.assertEqual([t["level"] for t in result["tasks"]], [0, 1, 2])
        self.assertEqual([t["owner"] for t in result["tasks"]],
                         ["主会话", "一级-开发", "二级-开发-01"])
        self.assertIsNone(goal["parent"])
        self.assertEqual(parent["parent"], goal["id"])
        self.assertEqual(child["parent"], parent["id"])
        for task in result["tasks"]:
            self.assertEqual(task["status"], "pending")
            self.assertEqual(task["auth"], {"mode": "auto",
                             "rule_id": "demo-local-greeting",
                             "approved_by": "demo-owner"})
            self.assertEqual(task["acceptance"][0]["expect_exit"], 0)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertTrue(verify_chain(result["blackboard"]))
        self.assertEqual(len(result["blackboard"]), 5)
        self.assertEqual(len(result["blackboard_jsonl"].splitlines()), 5)

    def test_blackboard_chain_detects_tampering(self):
        records = prepare_demo("auto")["blackboard"]
        records[1]["msg"] = "tampered"
        self.assertFalse(verify_chain(records))

    def test_blackboard_rejects_bad_event_schema_and_time_order(self):
        valid = {"ts": "2026-12-17T00:00:00+00:00", "session": "主会话",
                 "type": "trigger", "task": None, "msg": "start"}
        bad_type = {**valid, "type": "unknown"}
        self.assertFalse(validate_events([bad_type]))
        bad_session = {**valid, "session": "二级-开发-1"}
        self.assertFalse(validate_events([bad_session]))
        later = {**valid, "ts": "2026-12-17T00:00:01+00:00"}
        self.assertFalse(validate_events([later, valid]))
        self.assertFalse(verify_chain(chain_events([bad_type])))

    def test_observe_or_rejection_never_reaches_dispatch(self):
        with patch("demo.workflow.assign_subtask") as dispatch:
            for options in ({}, {"mode": "auto", "matched": False},
                            {"mode": "off"}):
                with self.subTest(options=options):
                            result = prepare_demo(**options)
                            self.assertEqual(result["tasks"], [])
                            self.assertTrue(verify_chain(result["blackboard"]))
                            self.assertEqual(
                                [json.loads(line) for line in result["blackboard_jsonl"].splitlines()],
                                result["blackboard"],
                            )
            dispatch.assert_not_called()
        self.assertEqual(prepare_demo()["assessment"]["decision"], "would-accept")

    def test_empty_chain_has_empty_jsonl_representation(self):
        self.assertEqual(chain_events([]), [])
        self.assertTrue(verify_chain([]))
        self.assertEqual("".splitlines(), [])

    def test_explicit_instruction_can_build_hierarchy_in_off_mode(self):
        self.assertEqual(len(prepare_demo("off", matched=False,
                                         explicit=True)["tasks"]), 3)

    def test_dispatch_failure_returns_no_partial_result(self):
        with patch("demo.workflow.assign_subtask", side_effect=ValueError("bad owner")):
            with self.assertRaisesRegex(ValueError, "bad owner"):
                prepare_demo("auto")

    def test_blackboard_chain_failure_is_explicit(self):
        with patch("demo.workflow.chain_events", return_value=None):
            with self.assertRaisesRegex(ValueError, "blackboard chain failed"):
                prepare_demo("auto")

    def test_followup_blackboard_failure_is_explicit(self):
        from demo.blackboard import chain_events as real_chain_events
        calls = []

        def fail_followup_chain(events):
            calls.append(events)
            return real_chain_events(events) if len(calls) == 1 else None

        with patch("demo.workflow.chain_events", side_effect=fail_followup_chain):
            with self.assertRaisesRegex(ValueError, "blackboard chain failed"):
                run_demo("auto", followup_message="retry")
        self.assertEqual(len(calls), 2)

    def test_final_blackboard_failure_prevents_jsonl_serialization(self):
        from demo.blackboard import chain_events as real_chain_events
        calls = []

        def fail_final_chain(events):
            calls.append(events)
            return real_chain_events(events) if len(calls) < 3 else None

        with patch("demo.workflow.chain_events", side_effect=fail_final_chain):
            with self.assertRaisesRegex(ValueError, "blackboard chain failed"):
                run_demo("auto", followup_message="retry")
        self.assertEqual(len(calls), 3)
