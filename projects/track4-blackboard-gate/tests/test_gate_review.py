from copy import deepcopy
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from blackboard import append_event, read_events
from gate import check_verification


class ReviewGateTests(unittest.TestCase):
    def event(self, *, kind="review", approved=True, task="T-0001", minute=0):
        return {"ts": f"2026-12-16T12:{minute:02d}:00Z", "session": "一级-审查",
                "type": kind, "task": task, "msg": json.dumps({"approved": approved})}

    def evidence(self, command="python3 -m unittest"):
        return [{"cmd": command, "exit": 0, "output_tail": ""}]

    def check(self, events, **kwargs):
        command = kwargs.pop("command", "python3 -m unittest")
        return check_verification("T-0001", [{"cmd": command}], self.evidence(command), events, owner="二级-开发-01",
                                  review_approved=lambda event: json.loads(event["msg"])["approved"],
                                  review_failure_evidence=lambda event: [
                                      {"cmd": command, "exit": 1, "output_tail": ""}],
                                  **kwargs)

    def test_blackboard_roundtrip_passes_without_mutation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            path = Path(directory) / "blackboard.jsonl"
            for event in (self.event(kind="test"), self.event()):
                append_event(path, event)
            events, before = read_events(path), path.read_bytes()
            original = deepcopy(events)
            result = self.check(iter(events))
            self.assertEqual(result, {"passed": True, "reasons": []})
            self.assertEqual(json.loads(json.dumps(result)), result)
            self.assertEqual(events, original)
            self.assertEqual(path.read_bytes(), before)

    def test_missing_or_unrelated_review_and_missing_evidence(self):
        for events in ([], [self.event(task="T-0002")], [self.event(kind="note")]):
            with self.subTest(events=events):
                self.assertEqual(self.check(events)["reasons"][0]["code"], "missing_review")
        result = check_verification("T-0001", [{"cmd": "python3 -m unittest"}], [], [], owner="二级-开发-01")
        self.assertEqual({item["code"] for item in result["reasons"]},
                         {"missing_evidence", "missing_review"})

    def test_latest_review_and_execution_order_control_result(self):
        result = self.check([self.event(), self.event(approved=False)])
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "review_rejected")
        self.assertTrue(self.check([self.event(approved=False), self.event()])["passed"])
        self.assertTrue(self.check([self.event(), self.event(kind="note")])["passed"])
        for kind in ("claim", "progress", "test"):
            with self.subTest(kind=kind):
                events = [self.event(), self.event(kind=kind)]
                self.assertEqual(self.check(events)["reasons"][0]["code"], "missing_review")
                self.assertTrue(self.check(events + [self.event()])["passed"])
        self.assertTrue(self.check([self.event(), self.event(kind="progress", task="T-0002")])["passed"])

    def test_bad_identifiers_and_event_streams_are_structured_rejections(self):
        for task in (None, True, "T-1"):
            with self.subTest(task=task):
                result = check_verification(task, [{"cmd": "python3 -m unittest"}],
                                            self.evidence(), [], owner="二级-开发-01")
                self.assertEqual(result["reasons"][0]["code"], "invalid_task")
        for events in (None, [{}], [self.event(kind="unknown")],
                       [self.event(minute=1), self.event()]):
            with self.subTest(events=events):
                self.assertEqual(self.check(events)["reasons"][0]["code"], "invalid_events")

    def test_approval_adapter_must_explicitly_return_a_boolean(self):
        adapters = [None, "approved", lambda event: 1, lambda event: "false",
                    lambda event: None, lambda event: event["missing"]]
        for adapter in adapters:
            with self.subTest(adapter=adapter):
                result = check_verification("T-0001", [{"cmd": "python3 -m unittest"}], self.evidence(),
                                            [self.event()], owner="二级-开发-01", review_approved=adapter)
                self.assertFalse(result["passed"])
                self.assertIn(result["reasons"][0]["code"],
                              {"invalid_review_adapter", "invalid_review_result"})

    def test_optional_rerun_executes_argv_without_shell_and_reports_exit(self):
        events = [self.event()]
        command = f'{sys.executable} -c "pass"'
        row = {"cmd": command, "exit": 0, "output_tail": ""}
        result = check_verification("T-0001", [{"cmd": command}], [row], events, owner="二级-开发-01",
                                    review_approved=lambda event: True, rerun=True,
                                    cwd=Path(__file__).resolve().parents[1])
        self.assertTrue(result["passed"])
        self.assertEqual(result["reruns"][0]["argv"], [sys.executable, "-c", "pass"])
        self.assertEqual(result["reruns"][0]["exit_code"], 0)

        command = f'{sys.executable} -c "raise SystemExit(7)"'
        row = {"cmd": command, "exit": 0, "output_tail": ""}
        result = check_verification("T-0001", [{"cmd": command}], [row], events, owner="二级-开发-01",
                                    review_approved=lambda event: True, rerun=True,
                                    cwd=Path(__file__).resolve().parents[1])
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "rerun_failed")
        self.assertEqual(result["reruns"][0]["exit_code"], 7)

    def test_rerun_checks_expected_exit_and_output_tail(self):
        command = f'{sys.executable} -c "print(\'READY\')"'
        predicate = {"cmd": command, "expect_exit": 0, "expect_contains": "READY"}
        evidence = [{"cmd": command, "exit": 0, "output_tail": "READY\n"}]
        result = check_verification(
            "T-0001", [predicate], evidence, [self.event()], owner="二级-开发-01",
            review_approved=lambda event: True, rerun=True,
            cwd=Path(__file__).resolve().parents[1])
        self.assertTrue(result["passed"])
        self.assertIn("READY", result["reruns"][0]["output_tail"])

        predicate["expect_contains"] = "MISSING"
        evidence[0]["output_tail"] = "MISSING"
        result = check_verification(
            "T-0001", [predicate], evidence, [self.event()], owner="二级-开发-01",
            review_approved=lambda event: True, rerun=True,
            cwd=Path(__file__).resolve().parents[1])
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "rerun_failed")

    def test_one_rerun_checks_all_predicates_and_combines_stderr(self):
        command = shlex.join([
            sys.executable, "-B", "-c",
            "import sys; print('STDOUT'); print('STDERR', file=sys.stderr)"])
        evidence = [{"cmd": command, "exit": 0,
                     "output_tail": "STDOUT STDERR RECORDED_ONLY"}]
        for required, passed in (("STDERR", True), ("RECORDED_ONLY", False)):
            acceptance = [{"cmd": command, "expect_contains": "STDOUT"},
                          {"cmd": command, "expect_contains": required}]
            before = deepcopy((acceptance, evidence))
            with self.subTest(required=required), patch(
                    "gate.subprocess.run", wraps=subprocess.run) as runner:
                result = check_verification(
                    "T-0001", acceptance, evidence, [self.event()],
                    owner="二级-开发-01", review_approved=lambda event: True,
                    rerun=True, cwd=Path(__file__).resolve().parents[1], timeout_seconds=5)
                runner.assert_called_once()
                self.assertEqual(runner.call_args.kwargs["stderr"], subprocess.STDOUT)
                self.assertEqual(result["passed"], passed)
                self.assertEqual(len(result["reruns"]), 1)
                self.assertIn("STDOUT", result["reruns"][0]["output_tail"])
                self.assertIn("STDERR", result["reruns"][0]["output_tail"])
                self.assertEqual([r["code"] for r in result["reasons"]],
                                 [] if passed else ["rerun_failed"])
                self.assertEqual((acceptance, evidence), before)

    def test_real_nonzero_expected_exit_controls_approval_and_rejection_replay(self):
        for actual in (7, 0):
            command = shlex.join([sys.executable, "-B", "-c",
                                  f"print('CHECKED'); raise SystemExit({actual})"])
            acceptance = [{"cmd": command, "expect_exit": 7,
                           "expect_contains": "CHECKED"}]
            evidence = [{"cmd": command, "exit": 7, "output_tail": "CHECKED"}]
            for approved in (True, False):
                with self.subTest(actual=actual, approved=approved):
                    result = check_verification(
                        "T-0001", acceptance, evidence, [self.event()],
                        owner="二级-开发-01", review_approved=lambda event: approved,
                        review_failure_evidence=lambda event: [
                            {"cmd": command, "exit": 0, "output_tail": "CHECKED"}],
                        rerun=approved, rerun_review_failures=not approved,
                        cwd=Path(__file__).resolve().parents[1], timeout_seconds=5)
                    key = "reruns" if approved else "review_failure_reruns"
                    self.assertEqual(result[key][0]["exit_code"], actual)
                    self.assertIn("CHECKED", result[key][0]["output_tail"])
                    if approved:
                        self.assertEqual(result["passed"], actual == 7)
                        self.assertEqual([r["code"] for r in result["reasons"]],
                                         [] if actual == 7 else ["rerun_failed"])
                    else:
                        self.assertFalse(result["passed"])
                        self.assertEqual(result[key][0]["reproduced"], actual != 7)
                        expected = ["review_rejected"]
                        if actual == 7:
                            expected.append("review_failure_not_reproduced")
                        self.assertEqual([r["code"] for r in result["reasons"]], expected)

    def test_rerun_timeout_and_invalid_setup_are_structured(self):
        events = [self.event()]
        command = f'{sys.executable} -c "import time; time.sleep(1)"'
        row = {"cmd": command, "exit": 0, "output_tail": ""}
        result = check_verification("T-0001", [{"cmd": command}], [row], events, owner="二级-开发-01",
                                    review_approved=lambda event: True, rerun=True,
                                    cwd=Path(__file__).resolve().parents[1], timeout_seconds=0.01)
        self.assertFalse(result["passed"])
        self.assertEqual(result["reasons"][0]["code"], "rerun_timeout")
        self.assertIsNone(result["reruns"][0]["exit_code"])

        for kwargs, code in (({"cwd": None}, "invalid_cwd"),
                             ({"cwd": "/definitely/missing"}, "invalid_cwd"),
                             ({"cwd": Path(__file__).parent, "timeout_seconds": True},
                              "invalid_timeout")):
            with self.subTest(kwargs=kwargs):
                result = check_verification("T-0001", [{"cmd": "python3 -m unittest"}], self.evidence(), events, owner="二级-开发-01",
                                            review_approved=lambda event: True,
                                            rerun=True, **kwargs)
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], code)

    def test_rerun_is_opt_in_and_skipped_when_static_gate_fails(self):
        events = [self.event()]
        self.assertTrue(self.check(events)["passed"])
        result = check_verification("T-0001", [{"cmd": "python3 -m unittest"}], self.evidence(), [], owner="二级-开发-01",
                                    rerun=True, cwd=Path(__file__).parent)
        self.assertEqual(result["reasons"][0]["code"], "missing_review")
        self.assertNotIn("reruns", result)

    def test_unrepresentable_integer_timeout_rejects_both_rerun_paths(self):
        for rejected in (False, True):
            with self.subTest(rejected=rejected), patch("gate.subprocess.run") as runner:
                result = check_verification(
                    "T-0001", [{"cmd": "python3 -m unittest"}], self.evidence(),
                    [self.event()], owner="二级-开发-01",
                    review_approved=lambda event: not rejected,
                    review_failure_evidence=lambda event: [
                        {"cmd": "python3 -m unittest", "exit": 1, "output_tail": ""}],
                    rerun=not rejected, rerun_review_failures=rejected,
                    cwd=Path(__file__).resolve().parents[1], timeout_seconds=10 ** 1000)
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][-1]["code"], "invalid_timeout")
                self.assertEqual(result["review_failure_reruns" if rejected else "reruns"], [])
                runner.assert_not_called()

    def test_finite_timeout_above_wait_range_rejects_before_process_start(self):
        command = shlex.join([sys.executable, "-B", "-c", "pass"])
        for approved in (True, False):
            with self.subTest(approved=approved), patch(
                    "gate.subprocess.run", wraps=subprocess.run) as runner:
                result = check_verification(
                    "T-0001", [{"cmd": command}], self.evidence(command),
                    [self.event()], owner="二级-开发-01",
                    review_approved=lambda event: approved,
                    review_failure_evidence=lambda event: [
                        {"cmd": command, "exit": 1, "output_tail": ""}],
                    rerun=approved, rerun_review_failures=not approved,
                    cwd=Path(__file__).resolve().parents[1], timeout_seconds=1e100)
                self.assertEqual(result["reasons"][-1]["code"], "invalid_timeout")
                runner.assert_not_called()
        # The inclusive upper bound remains usable for a short real command.
        result = check_verification(
            "T-0001", [{"cmd": command}], self.evidence(command), [self.event()],
            owner="二级-开发-01", review_approved=lambda event: True,
            rerun=True, cwd=Path(__file__).resolve().parents[1],
            timeout_seconds=2_147_483)
        self.assertTrue(result["passed"])

    @unittest.skipIf(os.name == "nt", "real symlink fixture requires POSIX")
    def test_cyclic_cwd_rejects_both_reruns_before_process_start(self):
        root = Path(tempfile.mkdtemp(prefix=".gate-cwd-",
                                    dir=Path(__file__).resolve().parents[1]))
        loop = root / "loop"
        loop.symlink_to("loop", target_is_directory=True)
        command = shlex.join([sys.executable, "-B", "-c", "pass"])
        evidence = [{"cmd": command, "exit": 0, "output_tail": ""}]
        for approved in (True, False):
            with self.subTest(approved=approved), patch("gate.subprocess.run") as runner:
                result = check_verification(
                    "T-0001", [{"cmd": command}], evidence, [self.event()],
                    owner="二级-开发-01", review_approved=lambda event: approved,
                    review_failure_evidence=lambda event: [
                        {"cmd": command, "exit": 1, "output_tail": ""}],
                    rerun=approved, rerun_review_failures=not approved, cwd=loop)
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][-1]["code"], "invalid_cwd")
                self.assertEqual(result["reruns" if approved else "review_failure_reruns"], [])
                runner.assert_not_called()
                self.assertEqual(os.readlink(loop), "loop")
        result = check_verification(
            "T-0001", [{"cmd": command}], evidence, [self.event()],
            owner="二级-开发-01", review_approved=lambda event: True,
            rerun=True, cwd=root, timeout_seconds=5)
        self.assertTrue(result["passed"])

    def test_success_batch_preflight_prevents_partial_command_side_effects(self):
        root = Path(tempfile.mkdtemp(prefix=".gate-batch-",
                                    dir=Path(__file__).resolve().parents[1]))
        marker = root / "executed.txt"
        first = shlex.join([
            sys.executable, "-B", "-c",
            "from pathlib import Path; Path('executed.txt').write_text('executed')"])
        second = shlex.join([sys.executable, "-B", "-c", "print('SECOND')"])

        def verify(command):
            return check_verification(
                "T-0001", [{"cmd": first}, {"cmd": command}],
                [{"cmd": first, "exit": 0, "output_tail": ""},
                 {"cmd": command, "exit": 0, "output_tail": ""}], [self.event()],
                owner="二级-开发-01", review_approved=lambda event: True,
                rerun=True, cwd=root, timeout_seconds=5)

        for malformed in ("unterminated '", "''", "bad\0argv"):
            with self.subTest(command=malformed), patch(
                    "gate.subprocess.run", wraps=subprocess.run) as runner:
                result = verify(malformed)
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], "invalid_rerun_command")
                self.assertEqual(result["reasons"][0]["evidence_index"], 1)
                self.assertEqual(result["reruns"], [])
                self.assertFalse(marker.exists())
                runner.assert_not_called()
        with patch("gate.subprocess.run", wraps=subprocess.run) as runner:
            result = verify(second)
            self.assertTrue(result["passed"])
            self.assertEqual(runner.call_count, 2)
            self.assertEqual(marker.read_text(), "executed")
            self.assertEqual([row["evidence_index"] for row in result["reruns"]], [0, 1])
            self.assertIn("SECOND", result["reruns"][1]["output_tail"])

    def test_runtime_predicate_failure_stops_batch_before_later_side_effect(self):
        root = Path(tempfile.mkdtemp(prefix=".gate-runtime-",
                                    dir=Path(__file__).resolve().parents[1]))
        second = shlex.join([
            sys.executable, "-B", "-c",
            "from pathlib import Path; Path('later.txt').write_text('ran')"])
        marker = root / "later.txt"
        cases = [
            ("raise SystemExit(7)", None, False),
            ("print('ACTUAL')", "RECORDED_ONLY", False),
            ("print('MATCHED')", "MATCHED", True),
        ]
        for script, required, passed in cases:
            first = shlex.join([sys.executable, "-B", "-c", script])
            predicate = {"cmd": first}
            if required is not None:
                predicate["expect_contains"] = required
            acceptance = [predicate, {"cmd": second}]
            evidence = [{"cmd": first, "exit": 0, "output_tail": required or ""},
                        {"cmd": second, "exit": 0, "output_tail": ""}]
            before = deepcopy((acceptance, evidence))
            with self.subTest(script=script), patch(
                    "gate.subprocess.run", wraps=subprocess.run) as runner:
                result = check_verification(
                    "T-0001", acceptance, evidence, [self.event()],
                    owner="二级-开发-01", review_approved=lambda event: True,
                    rerun=True, cwd=root, timeout_seconds=5)
                self.assertEqual(result["passed"], passed)
                self.assertEqual(runner.call_count, 2 if passed else 1)
                self.assertEqual([row["evidence_index"] for row in result["reruns"]],
                                 [0, 1] if passed else [0])
                self.assertEqual(marker.exists(), passed)
                if passed:
                    self.assertEqual(marker.read_text(), "ran")
                else:
                    self.assertEqual(result["reasons"][0]["code"], "rerun_failed")
                    self.assertEqual(result["reasons"][0]["evidence_index"], 0)
                self.assertEqual((acceptance, evidence), before)

    def test_timeout_or_start_failure_stops_success_batch_before_marker(self):
        root = Path(tempfile.mkdtemp(prefix=".gate-interrupted-",
                                    dir=Path(__file__).resolve().parents[1]))
        marker = root / "later.txt"
        second = shlex.join([
            sys.executable, "-B", "-c",
            "from pathlib import Path; Path('later.txt').write_text('ran')"])
        cases = [
            (shlex.join([sys.executable, "-B", "-c",
                         "import time; time.sleep(5)"]), "rerun_timeout"),
            (shlex.join([str(root / "missing-executable")]), "rerun_start_failed"),
        ]
        for first, reason in cases:
            with self.subTest(reason=reason), patch(
                    "gate.subprocess.run", wraps=subprocess.run) as runner:
                result = check_verification(
                    "T-0001", [{"cmd": first}, {"cmd": second}],
                    [{"cmd": first, "exit": 0, "output_tail": ""},
                     {"cmd": second, "exit": 0, "output_tail": ""}], [self.event()],
                    owner="二级-开发-01", review_approved=lambda event: True,
                    rerun=True, cwd=root, timeout_seconds=0.1)
                self.assertFalse(result["passed"])
                self.assertEqual(result["reasons"][0]["code"], reason)
                self.assertEqual(result["reasons"][0]["evidence_index"], 0)
                self.assertEqual(len(result["reruns"]), 1)
                self.assertIsNone(result["reruns"][0]["exit_code"])
                self.assertFalse(marker.exists())
                runner.assert_called_once()
        # The rejected batch leaves the working directory usable.
        result = check_verification(
            "T-0001", [{"cmd": second}],
            [{"cmd": second, "exit": 0, "output_tail": ""}], [self.event()],
            owner="二级-开发-01", review_approved=lambda event: True,
            rerun=True, cwd=root, timeout_seconds=5)
        self.assertTrue(result["passed"])
        self.assertEqual(marker.read_text(), "ran")
