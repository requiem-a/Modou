"""Local adapter fixtures exercise orchestration, not sibling implementations."""

import contextlib
import copy
import io
import json
import shlex
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from package import __main__ as entry


STAGES = ["trigger", "assess", "ticket", "dispatch", "execute", "verify", "deliver", "followup"]


class WorkflowIntegrationTests(unittest.TestCase):
    def arguments(self, *worker_args):
        args = []
        for role in entry.ROLES:
            args.extend((f"--{role}", f"tests/fixtures/workflow/{role}.py"))
        return args + ["--entrypoint", "invoke", "--", *worker_args]

    def run_workflow(self, *args):
        output = io.StringIO()
        with patch.dict(sys.modules), contextlib.redirect_stdout(output):
            code = entry.main(self.arguments(*args))
        return code, json.loads(output.getvalue())

    def test_authorized_success_verifies_delivers_and_routes_followup(self):
        code, result = self.run_workflow("--mode", "auto")
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "done")
        self.assertEqual([item["stage"] for item in result["trace"]], STAGES)
        self.assertEqual(result["checks"], [True])
        self.assertEqual(len(result["tasks"]), 1)
        task = result["tasks"][0]
        self.assertEqual(task["status"], "done")
        self.assertEqual(task["owner"], result["worker"])
        self.assertEqual(result["followups"], [result["worker"]])
        self.assertEqual(result["deliveries"], [{"taskId": task["id"], "dispatchId": "fixture-01"}])
        self.assertEqual(task["evidence"][0]["exit"], 0)
        self.assertEqual(task["evidence"][0]["cmd"], task["acceptance"][0]["cmd"])
        self.assertIn("fixture worker", task["evidence"][0]["output_tail"])
        self.assertTrue(all(item["task"] == task["id"] for item in result["trace"][2:]))

    def test_default_observe_does_not_ticket_execute_or_deliver(self):
        with patch.object(subprocess, "run", side_effect=AssertionError("unexpected worker")) as run:
            code, result = self.run_workflow()
            run.assert_not_called()
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "would-accept")
        self.assertEqual([item["stage"] for item in result["trace"]], STAGES[:2])
        for key in ("tasks", "checks", "deliveries", "followups"):
            self.assertEqual(result[key], [], key)

    def test_failed_worker_evidence_prevents_delivery_and_followup(self):
        code, result = self.run_workflow("--mode", "auto", "--worker-exit", "5")
        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual([item["stage"] for item in result["trace"]], STAGES[:6])
        self.assertEqual(result["checks"], [False])
        self.assertEqual(result["tasks"][0]["status"], "blocked")
        self.assertEqual(len(result["tasks"][0]["evidence"]), 1)
        self.assertEqual(result["tasks"][0]["evidence"][0]["exit"], 5)
        self.assertEqual(result["deliveries"], [])
        self.assertEqual(result["followups"], [])

    def test_distributed_entry_runs_all_four_fixture_components(self):
        result = subprocess.run([sys.executable, "-B", "-m", "package",
                                 *self.arguments("--mode", "auto")],
                                cwd=entry.PROJECT_ROOT, capture_output=True, text=True,
                                timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "done")
        self.assertEqual([item["stage"] for item in payload["trace"]], STAGES)
        self.assertEqual(payload["checks"], [True])


    def assert_worker_failure_stops_flow(self, failure):
        output = io.StringIO()
        with patch.dict(sys.modules), contextlib.redirect_stdout(output):
            with patch.object(subprocess, "run", side_effect=failure) as run:
                with self.assertRaises(type(failure)) as raised:
                    entry.main(self.arguments("--mode", "auto"))
                self.assertIs(raised.exception, failure)
                run.assert_called_once()
                self.assertEqual(run.call_args.kwargs["timeout"], 10)
            core = sys.modules["package._component_core"]
            board = sys.modules["package._component_blackboard"]
            gate = sys.modules["package._component_gate"]
            self.assertEqual([item["stage"] for item in board.TRACE], STAGES[:4])
            self.assertEqual(len(core.TASKS), 1)
            task = core.TASKS[0]
            self.assertEqual(task["status"], "doing")
            self.assertNotIn("evidence", task)
            self.assertEqual(gate.CHECKS, [])
            self.assertEqual(core.DELIVERIES, [])
            self.assertEqual(core.FOLLOWUPS, [])
            self.assertTrue(all(item["task"] == task["id"] for item in board.TRACE[2:]))
            self.assertEqual(output.getvalue(), "")

    def test_worker_timeout_propagates_without_evidence_or_delivery(self):
        failure = subprocess.TimeoutExpired(["fixture-worker"], 10,
                                            output="partial output", stderr="partial error")
        self.assert_worker_failure_stops_flow(failure)

    def test_worker_launch_error_propagates_without_evidence_or_delivery(self):
        self.assert_worker_failure_stops_flow(FileNotFoundError("fixture worker unavailable"))


    def assert_gate_failure_stops_flow(self, failure):
        original_load = entry._load_component
        verify = Mock(side_effect=failure)

        def load(role, path):
            module = original_load(role, path)
            if role == "gate":
                module.verify = verify
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules), contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with self.assertRaises(type(failure)) as raised:
                        entry.main(self.arguments("--mode", "auto"))
                    worker.assert_called_once()
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            self.assertIs(raised.exception, failure)
            core = sys.modules["package._component_core"]
            board = sys.modules["package._component_blackboard"]
            gate = sys.modules["package._component_gate"]
            self.assertEqual([item["stage"] for item in board.TRACE], STAGES[:5])
            self.assertEqual(len(core.TASKS), 1)
            task = core.TASKS[0]
            self.assertEqual(task["status"], "review")
            self.assertEqual(len(task["evidence"]), 1)
            evidence = task["evidence"][0]
            self.assertEqual(evidence["exit"], 0)
            self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
            self.assertIn("fixture worker", evidence["output_tail"])
            verify.assert_called_once()
            self.assertIs(verify.call_args.args[0], task)
            self.assertIs(verify.call_args.args[1], evidence)
            self.assertIs(gate.verify, verify)
            self.assertEqual(gate.CHECKS, [])
            self.assertEqual(core.DELIVERIES, [])
            self.assertEqual(core.FOLLOWUPS, [])
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(errors.getvalue(), "")

    def test_gate_error_preserves_evidence_without_delivery(self):
        for failure in (RuntimeError("fixture verifier crashed"),
                        ValueError("CLI entrypoint is not callable: invoke")):
            with self.subTest(failure=type(failure).__name__):
                self.assert_gate_failure_stops_flow(failure)

    def test_gate_interrupt_preserves_evidence_without_delivery(self):
        for failure in (SystemExit(9), KeyboardInterrupt()):
            with self.subTest(failure=type(failure).__name__):
                self.assert_gate_failure_stops_flow(failure)


    def assert_delivery_failure_stops_followup(self, failure, *, partial):
        original_load = entry._load_component

        def load(role, path):
            module = original_load(role, path)
            if role == "core":
                deliver = module.deliver

                def fail(task):
                    if partial:
                        deliver(task)
                    raise failure

                module.deliver = Mock(side_effect=fail)
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules), contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            with patch.object(entry, "_load_component", side_effect=load):
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with self.assertRaises(type(failure)) as raised:
                        entry.main(self.arguments("--mode", "auto"))
                    worker.assert_called_once()
            self.assertIs(raised.exception, failure)
            core = sys.modules["package._component_core"]
            board = sys.modules["package._component_blackboard"]
            gate = sys.modules["package._component_gate"]
            self.assertEqual([item["stage"] for item in board.TRACE], STAGES[:6])
            self.assertEqual(len(core.TASKS), 1)
            task = core.TASKS[0]
            core.deliver.assert_called_once_with(task)
            self.assertIs(core.deliver.call_args.args[0], task)
            self.assertEqual(task["status"], "done" if partial else "review")
            self.assertEqual(len(task["evidence"]), 1)
            evidence = task["evidence"][0]
            self.assertEqual(evidence["exit"], 0)
            self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
            self.assertIn("fixture worker", evidence["output_tail"])
            self.assertEqual(gate.CHECKS, [True])
            expected = [{"taskId": task["id"], "dispatchId": "fixture-01"}] if partial else []
            self.assertEqual(core.DELIVERIES, expected)
            self.assertEqual(core.FOLLOWUPS, [])
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(errors.getvalue(), "")

    def test_delivery_failure_before_side_effect_stops_followup(self):
        self.assert_delivery_failure_stops_followup(
            RuntimeError("delivery unavailable"), partial=False)

    def test_delivery_failure_after_side_effect_stops_followup(self):
        self.assert_delivery_failure_stops_followup(
            RuntimeError("delivery acknowledgement lost"), partial=True)


    def assert_followup_failure_preserves_delivery(self, failure, *, partial):
        original_load = entry._load_component

        def load(role, path):
            module = original_load(role, path)
            if role == "core":
                followup = module.followup

                def fail(task):
                    if partial:
                        followup(task)
                    raise failure

                module.followup = Mock(side_effect=fail)
                module.deliver = Mock(wraps=module.deliver)
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules), contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            with patch.object(entry, "_load_component", side_effect=load):
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with self.assertRaises(type(failure)) as raised:
                        entry.main(self.arguments("--mode", "auto"))
                    worker.assert_called_once()
            self.assertIs(raised.exception, failure)
            core = sys.modules["package._component_core"]
            board = sys.modules["package._component_blackboard"]
            gate = sys.modules["package._component_gate"]
            self.assertEqual([item["stage"] for item in board.TRACE], STAGES[:7])
            self.assertEqual(len(core.TASKS), 1)
            task = core.TASKS[0]
            self.assertEqual(task["status"], "done")
            core.deliver.assert_called_once_with(task)
            core.followup.assert_called_once_with(task)
            self.assertIs(core.followup.call_args.args[0], task)
            self.assertEqual(len(task["evidence"]), 1)
            evidence = task["evidence"][0]
            self.assertEqual(evidence["exit"], 0)
            self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
            self.assertIn("fixture worker", evidence["output_tail"])
            self.assertEqual(gate.CHECKS, [True])
            self.assertEqual(core.DELIVERIES, [{"taskId": task["id"], "dispatchId": "fixture-01"}])
            self.assertEqual(core.FOLLOWUPS, [task["owner"]] if partial else [])
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(errors.getvalue(), "")

    def test_followup_failure_before_routing_preserves_delivery(self):
        self.assert_followup_failure_preserves_delivery(
            RuntimeError("followup route unavailable"), partial=False)

    def test_followup_failure_after_routing_preserves_delivery(self):
        self.assert_followup_failure_preserves_delivery(
            RuntimeError("followup acknowledgement lost"), partial=True)


    def workflow_state(self, modules):
        core = modules["core"]
        return {"tasks": core.TASKS, "deliveries": core.DELIVERIES,
                "followups": core.FOLLOWUPS, "trace": modules["blackboard"].TRACE,
                "checks": modules["gate"].CHECKS}

    def assert_consecutive_invocations_are_isolated(self, first_mode, second_mode):
        history = []
        # Restore sys.modules only after both calls, as in one resident process.
        with patch.dict(sys.modules):
            for mode in (first_mode, second_mode):
                output, errors = io.StringIO(), io.StringIO()
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        code = entry.main(self.arguments("--mode", mode))
                    if mode == "auto":
                        worker.assert_called_once()
                    else:
                        worker.assert_not_called()
                self.assertEqual(code, 0)
                self.assertEqual(errors.getvalue(), "")
                result = json.loads(output.getvalue())
                modules = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                state = self.workflow_state(modules)
                self.assertEqual({key: result[key] for key in state}, state)
                expected_stages = STAGES if mode == "auto" else STAGES[:2]
                self.assertEqual([item["stage"] for item in result["trace"]], expected_stages)
                if mode == "auto":
                    self.assertEqual(result["status"], "done")
                    self.assertEqual(len(result["tasks"]), 1)
                    self.assertEqual(len(result["deliveries"]), 1)
                    self.assertEqual(result["checks"], [True])
                    self.assertEqual(result["followups"], [result["tasks"][0]["owner"]])
                else:
                    self.assertEqual(result["status"], "would-accept")
                    for key in ("tasks", "deliveries", "followups", "checks"):
                        self.assertEqual(result[key], [], key)
                if history:
                    previous_modules, previous_state = history[-1]
                    for role in entry.ROLES:
                        self.assertIsNot(modules[role], previous_modules[role], role)
                    self.assertEqual(self.workflow_state(previous_modules), previous_state)
                history.append((modules, copy.deepcopy(state)))

    def test_auto_then_observe_does_not_reuse_previous_delivery_state(self):
        self.assert_consecutive_invocations_are_isolated("auto", "observe")

    def test_observe_then_auto_uses_new_components_without_mutating_previous_state(self):
        self.assert_consecutive_invocations_are_isolated("observe", "auto")


    def test_failed_reassembly_preserves_completed_workflow_without_replaying_worker(self):
        with patch.dict(sys.modules):
            output = io.StringIO()
            with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                with contextlib.redirect_stdout(output):
                    self.assertEqual(entry.main(self.arguments("--mode", "auto")), 0)
                worker.assert_called_once()
            self.assertEqual(json.loads(output.getvalue())["status"], "done")
            previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
            snapshot = copy.deepcopy(self.workflow_state(previous))
            self.assertEqual([item["stage"] for item in snapshot["trace"]], STAGES)
            self.assertEqual(len(snapshot["deliveries"]), 1)
            self.assertEqual(snapshot["checks"], [True])
            self.assertEqual(snapshot["followups"], [snapshot["tasks"][0]["owner"]])

            for failed_index, failed_role in enumerate(entry.ROLES):
                with self.subTest(role=failed_role):
                    args = self.arguments("--mode", "auto")
                    args[args.index(f"--{failed_role}") + 1] = "tests/fixtures/failing_component.py"
                    output, errors = io.StringIO(), io.StringIO()
                    with patch.object(subprocess, "run", side_effect=AssertionError("worker replay")) as worker:
                        with patch.object(entry, "_load_component", wraps=entry._load_component) as loader:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                                with self.assertRaisesRegex(RuntimeError, "fixture component import failed"):
                                    entry.main(args)
                            self.assertEqual([call.args[0] for call in loader.call_args_list],
                                             list(entry.ROLES[:failed_index + 1]))
                        worker.assert_not_called()
                    for role in entry.ROLES:
                        self.assertIs(sys.modules[f"package._component_{role}"], previous[role], role)
                    self.assertEqual(self.workflow_state(previous), snapshot)
                    self.assertEqual(output.getvalue(), "")
                    self.assertEqual(errors.getvalue(), "")


    def test_invalid_entrypoint_restores_completed_workflow_without_replaying_worker(self):
        with patch.dict(sys.modules):
            output, errors = io.StringIO(), io.StringIO()
            with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    self.assertEqual(entry.main(self.arguments("--mode", "auto")), 0)
                worker.assert_called_once()
            self.assertEqual(json.loads(output.getvalue())["status"], "done")
            self.assertEqual(errors.getvalue(), "")
            previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
            snapshot = copy.deepcopy(self.workflow_state(previous))
            self.assertEqual([item["stage"] for item in snapshot["trace"]], STAGES)
            self.assertEqual(len(snapshot["deliveries"]), 1)
            self.assertEqual(snapshot["checks"], [True])
            self.assertEqual(snapshot["followups"], [snapshot["tasks"][0]["owner"]])

            for name in ("missing", "json"):
                with self.subTest(entrypoint=name):
                    args = self.arguments("--mode", "auto")
                    args[args.index("--entrypoint") + 1] = name
                    output, errors = io.StringIO(), io.StringIO()
                    with patch.object(subprocess, "run", side_effect=AssertionError("worker replay")) as worker:
                        with patch.object(entry, "_load_component", wraps=entry._load_component) as loader:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                                with self.assertRaises(SystemExit) as raised:
                                    entry.main(args)
                            self.assertEqual([call.args[0] for call in loader.call_args_list],
                                             list(entry.ROLES))
                        worker.assert_not_called()
                    self.assertEqual(raised.exception.code, 2)
                    self.assertEqual(output.getvalue(), "")
                    self.assertIn(f"CLI entrypoint is not callable: {name}", errors.getvalue())
                    self.assertNotIn("Traceback", errors.getvalue())
                    for role in entry.ROLES:
                        self.assertIs(sys.modules[f"package._component_{role}"], previous[role], role)
                    self.assertEqual(self.workflow_state(previous), snapshot)


    def test_preflight_errors_preserve_completed_workflow_without_loading_components(self):
        cases = (
            ("missing-option", "--entrypoint", None,
             "the following arguments are required: --entrypoint"),
            ("private-entrypoint", "--entrypoint", "_invoke",
             "entrypoint must name a public CLI callable"),
            ("dotted-entrypoint", "--entrypoint", "cli.invoke",
             "entrypoint must name a public CLI callable"),
            ("missing-path", "--gate", "tests/fixtures/workflow/missing.py",
             "gate component is not an existing .py file"),
            ("non-python-path", "--gate", "INTEGRATION-TESTS.md",
             "gate component is not an existing .py file"),
            ("directory-path", "--gate", "tests/fixtures/workflow",
             "gate component is not an existing .py file"),
            ("parent-path", "--gate", "tests/fixtures/workflow/../workflow/gate.py",
             "gate component must be inside the project"),
        )
        with patch.dict(sys.modules):
            output, errors = io.StringIO(), io.StringIO()
            with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    self.assertEqual(entry.main(self.arguments("--mode", "auto")), 0)
                worker.assert_called_once()
            self.assertEqual(json.loads(output.getvalue())["status"], "done")
            self.assertEqual(errors.getvalue(), "")
            previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
            snapshot = copy.deepcopy(self.workflow_state(previous))
            self.assertEqual([item["stage"] for item in snapshot["trace"]], STAGES)
            self.assertEqual(len(snapshot["deliveries"]), 1)
            self.assertEqual(snapshot["checks"], [True])
            self.assertEqual(snapshot["followups"], [snapshot["tasks"][0]["owner"]])

            for label, option, value, diagnostic in cases:
                with self.subTest(case=label):
                    args = self.arguments("--mode", "auto")
                    index = args.index(option)
                    args[index:index + 2] = [] if value is None else [option, value]
                    output, errors = io.StringIO(), io.StringIO()
                    with patch.object(subprocess, "run", side_effect=AssertionError("worker replay")) as worker:
                        with patch.object(entry, "_load_component", side_effect=AssertionError("component load")) as loader:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                                with self.assertRaises(SystemExit) as raised:
                                    entry.main(args)
                            loader.assert_not_called()
                        worker.assert_not_called()
                    self.assertEqual(raised.exception.code, 2)
                    self.assertEqual(output.getvalue(), "")
                    self.assertIn(diagnostic, errors.getvalue())
                    self.assertNotIn("Traceback", errors.getvalue())
                    for role in entry.ROLES:
                        self.assertIs(sys.modules[f"package._component_{role}"], previous[role], role)
                    self.assertEqual(self.workflow_state(previous), snapshot)


    def assert_auto_workflow_complete(self, args, worker_calls=None, report_out=None, *, worker_exit=0):
        output, errors = io.StringIO(), io.StringIO()
        with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
            with patch.object(entry, "_load_component", wraps=entry._load_component) as loader:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    self.assertEqual(entry.main(args), 0)
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            worker.assert_called_once()
            if worker_calls is not None:
                worker_calls.extend(worker.call_args_list)
        self.assertEqual(errors.getvalue(), "")
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "done")
        modules = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
        state = self.workflow_state(modules)
        self.assertEqual({key: result[key] for key in state}, state)
        self.assertEqual([item["stage"] for item in state["trace"]], STAGES)
        self.assertEqual(len(state["tasks"]), 1)
        task = state["tasks"][0]
        self.assertEqual(task["status"], "done")
        self.assertEqual(len(task["evidence"]), 1)
        self.assertEqual(task["evidence"][0]["cmd"], task["acceptance"][0]["cmd"])
        self.assertEqual(task["evidence"][0]["exit"], worker_exit)
        self.assertIn("fixture worker", task["evidence"][0]["output_tail"])
        self.assertEqual(state["checks"], [True])
        self.assertEqual(state["deliveries"], [{"taskId": task["id"], "dispatchId": "fixture-01"}])
        self.assertEqual(state["followups"], [task["owner"]])
        if report_out is not None:
            report_out.append(copy.deepcopy(result))
        return modules, copy.deepcopy(state)

    def test_corrected_preflight_configuration_runs_fresh_workflow_preserving_history(self):
        nul_errors = []
        nul_rejection_statuses = []
        cases = (("--entrypoint", "_invoke", "entrypoint must name a public CLI callable"),
                 ("--gate", "tests/fixtures/workflow/missing.py",
                  "gate component is not an existing .py file"),
                 *((f"--{role}", f"tests/fixtures/workflow/\x00{role}.py",
                    f"{role} component path cannot be resolved")
                   for role in entry.ROLES))
        for option, invalid, diagnostic in cases:
            with self.subTest(option=option, invalid=invalid), patch.dict(sys.modules):
                nul_workflow_workers = []
                invocation_stages = []
                args = self.arguments("--mode", "auto")
                history_marker = f"fixture-history-only:{option}"
                initial_load = entry._load_component

                def mark_initial_history(role, path):
                    module = initial_load(role, path)
                    if role == "blackboard" and "\x00" in invalid:
                        record = module.record

                        def marked_record(stage, task=None):
                            if task is not None:
                                task["history_marker"] = history_marker
                                if stage == "execute":
                                    task["evidence"][0]["history_marker"] = history_marker
                            return record(stage, task)

                        module.record = marked_record
                    return module

                with patch.object(entry, "_load_component", side_effect=mark_initial_history):
                    previous, snapshot = self.assert_auto_workflow_complete(
                        args, worker_calls=nul_workflow_workers)
                if "\x00" in invalid:
                    invocation_stages.extend(
                        ("initial-auto", item["stage"])
                        for item in snapshot["trace"])
                    completed_task = previous["core"].TASKS[0]
                    completed_evidence = completed_task["evidence"]
                    completed_deliveries = previous["core"].DELIVERIES
                    completed_followups = previous["core"].FOLLOWUPS

                    def assert_completed_history_unchanged():
                        self.assertIs(previous["core"].TASKS[0], completed_task)
                        self.assertIs(completed_task["evidence"], completed_evidence)
                        self.assertEqual(completed_evidence,
                                         snapshot["tasks"][0]["evidence"])
                        self.assertIs(previous["core"].DELIVERIES, completed_deliveries)
                        self.assertEqual(completed_deliveries, snapshot["deliveries"])
                        self.assertIs(previous["core"].FOLLOWUPS, completed_followups)
                        self.assertEqual(completed_followups, snapshot["followups"])
                index = args.index(option) + 1
                correct = args[index]
                args[index] = invalid
                output, errors = io.StringIO(), io.StringIO()
                with patch.object(subprocess, "run", side_effect=AssertionError("worker replay")) as worker:
                    with patch.object(entry, "_load_component", side_effect=AssertionError("component load")) as loader:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaises(SystemExit) as raised:
                                entry.main(args)
                        loader.assert_not_called()
                    worker.assert_not_called()
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertIn(diagnostic, errors.getvalue())
                self.assertNotIn("Traceback", errors.getvalue())
                if "\x00" in invalid:
                    rejection_status = (raised.exception.code, output.getvalue())
                    self.assertEqual(rejection_status, (2, ""))
                    nul_rejection_statuses.append(rejection_status)
                    expected_line = f"modou: error: {option[2:]} component path cannot be resolved"
                    self.assertEqual(errors.getvalue().splitlines()[-1], expected_line)
                    self.assertNotIn(invalid, errors.getvalue())
                    nul_errors.append(errors.getvalue().replace(
                        expected_line,
                        "modou: error: <role> component path cannot be resolved"))
                    self.assertEqual(
                        [item["stage"] for item in previous["blackboard"].TRACE],
                        STAGES,
                    )
                    self.assertEqual(len(previous["core"].TASKS), 1)
                    self.assertEqual(len(previous["core"].DELIVERIES), 1)
                    self.assertEqual(previous["core"].FOLLOWUPS,
                                     [previous["core"].TASKS[0]["owner"]])
                    self.assertEqual(self.workflow_state(previous), snapshot)
                    assert_completed_history_unchanged()
                    history_fragments = (
                        completed_task["id"],
                        completed_evidence[0]["cmd"],
                        completed_evidence[0]["output_tail"],
                        snapshot["deliveries"][0]["dispatchId"],
                        completed_task["owner"],
                    )
                    for fragment in history_fragments:
                        self.assertNotIn(fragment, errors.getvalue())
                    invocation_stages.append(("nul-rejected",))
                for role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{role}"], previous[role], role)
                self.assertEqual(self.workflow_state(previous), snapshot)

                args[index] = correct
                if "\x00" in invalid:
                    self.assertEqual(args[-2:], ["--mode", "auto"])
                    observe_args = args[:-2]
                    observe_output, observe_errors = io.StringIO(), io.StringIO()
                    original_observe_load = entry._load_component

                    def record_observe_stages(role, path):
                        module = original_observe_load(role, path)
                        if role == "blackboard":
                            record = module.record

                            def observe_record(stage, task=None):
                                invocation_stages.append(("observe", stage))
                                return record(stage, task)

                            module.record = observe_record
                        return module

                    with patch.object(subprocess, "run",
                                      side_effect=AssertionError("observe must not run worker")) as worker:
                        with patch.object(entry, "_load_component",
                                          side_effect=record_observe_stages):
                            with contextlib.redirect_stdout(observe_output), contextlib.redirect_stderr(observe_errors):
                                self.assertEqual(entry.main(observe_args), 0)
                        worker.assert_not_called()
                    invocation_stages.append(("observe-return",))
                    observed = json.loads(observe_output.getvalue())
                    self.assertEqual(observed["status"], "would-accept")
                    self.assertEqual([item["stage"] for item in observed["trace"]], STAGES[:2])
                    for key in ("tasks", "checks", "deliveries", "followups"):
                        self.assertEqual(observed[key], [], key)
                    self.assertEqual(observe_errors.getvalue(), "")
                    observed_modules = {
                        role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                    observed_snapshot = copy.deepcopy(self.workflow_state(observed_modules))
                    self.assertEqual({key: observed[key] for key in observed_snapshot},
                                     observed_snapshot)
                    for role in entry.ROLES:
                        self.assertIsNot(observed_modules[role], previous[role], role)
                    self.assertEqual(self.workflow_state(previous), snapshot)
                    assert_completed_history_unchanged()
                    args = observe_args + ["--mode", "auto"]
                original_load = entry._load_component
                recovery_reports = []

                def observe_followup(role, path):
                    module = original_load(role, path)
                    if role == "core":
                        module.followup = Mock(wraps=module.followup)
                    elif role == "blackboard":
                        record = module.record

                        def recovery_record(stage, task=None):
                            invocation_stages.append(("recovery-auto", stage))
                            return record(stage, task)

                        module.record = Mock(side_effect=recovery_record)
                    return module

                with patch.object(entry, "_load_component", side_effect=observe_followup):
                    recovered, recovered_snapshot = self.assert_auto_workflow_complete(
                        args, worker_calls=nul_workflow_workers,
                        report_out=recovery_reports)
                for role in entry.ROLES:
                    self.assertIsNot(recovered[role], previous[role], role)
                self.assertEqual(self.workflow_state(previous), snapshot)
                if "\x00" in invalid:
                    for role in entry.ROLES:
                        self.assertIsNot(recovered[role], observed_modules[role], role)
                    self.assertEqual(self.workflow_state(observed_modules), observed_snapshot)
                    old_task = previous["core"].TASKS[0]
                    new_task = recovered["core"].TASKS[0]
                    self.assertIsNot(old_task, new_task)
                    self.assertEqual(old_task["id"], new_task["id"],
                                     "fixture IDs are intentionally fixed across attempts")
                    self.assertEqual(old_task["history_marker"], history_marker)
                    self.assertEqual(old_task["evidence"][0]["history_marker"], history_marker)
                    self.assertIsNot(new_task["evidence"][0], old_task["evidence"][0])
                    for key in ("tasks", "deliveries", "followups"):
                        self.assertIsNot(self.workflow_state(recovered)[key],
                                         self.workflow_state(previous)[key])
                    self.assertEqual(len(recovery_reports), 1)
                    report = recovery_reports[0]
                    for key in ("tasks", "checks", "deliveries", "followups", "trace"):
                        self.assertEqual(report[key], self.workflow_state(recovered)[key])
                    self.assertNotIn(history_marker, json.dumps(report, ensure_ascii=False))
                    self.assertEqual(report["worker"], new_task["owner"])
                    self.assertEqual(snapshot["deliveries"], [{
                        "taskId": old_task["id"], "dispatchId": "fixture-01"}])
                    self.assertEqual(recovered_snapshot["deliveries"], [{
                        "taskId": new_task["id"], "dispatchId": "fixture-01"}])
                    self.assertEqual(snapshot["deliveries"][0]["dispatchId"],
                                     recovered_snapshot["deliveries"][0]["dispatchId"])
                    self.assertEqual(snapshot["followups"], [old_task["owner"]])
                    self.assertEqual(recovered_snapshot["followups"], [new_task["owner"]])
                    self.assertEqual(new_task["owner"], "二级-开发-01")
                    route = recovered["core"].followup
                    route.assert_called_once()
                    self.assertIs(route.call_args.args[0], new_task)
                    followup_events = [
                        call for call in recovered["blackboard"].record.call_args_list
                        if call.args[0] == "followup"]
                    auto_stage_calls = [call.args[0]
                                        for call in recovered["blackboard"].record.call_args_list]
                    self.assertEqual(auto_stage_calls, STAGES)
                    self.assertEqual(auto_stage_calls.count("trigger"), 1)
                    self.assertEqual(auto_stage_calls.count("assess"), 1)
                    self.assertEqual(
                        invocation_stages,
                        [("initial-auto", item["stage"]) for item in snapshot["trace"]]
                        + [("nul-rejected",), ("observe", "trigger"),
                           ("observe", "assess"), ("observe-return",)]
                        + [("recovery-auto", stage) for stage in STAGES],
                    )
                    self.assertEqual(len(followup_events), 1)
                    self.assertIs(followup_events[0].args[1], new_task)
                    self.assertEqual(recovered_snapshot["trace"][-1],
                                     {"stage": "followup", "task": new_task["id"]})
                    self.assertEqual(len(nul_workflow_workers), 2)
        self.assertEqual(nul_errors, [nul_errors[0]] * len(entry.ROLES))
        self.assertEqual(nul_rejection_statuses, [(2, "")] * len(entry.ROLES))


    def test_corrected_assembly_configuration_discards_failed_modules_and_preserves_history(self):
        cases = (("--gate", "tests/fixtures/failing_component.py", RuntimeError,
                  "fixture component import failed"),
                 ("--entrypoint", "missing", SystemExit,
                  "CLI entrypoint is not callable: missing"),
                 ("--entrypoint", "json", SystemExit,
                  "CLI entrypoint is not callable: json"))
        for option, invalid, error_type, diagnostic in cases:
            with self.subTest(value=invalid), patch.dict(sys.modules):
                args = self.arguments("--mode", "auto")
                previous, snapshot = self.assert_auto_workflow_complete(args)
                index = args.index(option) + 1
                correct = args[index]
                args[index] = invalid
                temporary = {}
                original_factory = entry.importlib.util.module_from_spec

                def create(spec):
                    module = original_factory(spec)
                    temporary[spec.name] = module
                    return module

                output, errors = io.StringIO(), io.StringIO()
                with patch.object(subprocess, "run", side_effect=AssertionError("worker replay")) as worker:
                    with patch.object(entry.importlib.util, "module_from_spec", side_effect=create):
                        with patch.object(entry, "_load_component", wraps=entry._load_component) as loader:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                                with self.assertRaises(error_type) as raised:
                                    entry.main(args)
                            self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                    worker.assert_not_called()
                self.assertEqual(output.getvalue(), "")
                if error_type is SystemExit:
                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn(diagnostic, errors.getvalue())
                    self.assertNotIn("Traceback", errors.getvalue())
                else:
                    self.assertEqual(str(raised.exception), diagnostic)
                    self.assertEqual(errors.getvalue(), "")
                self.assertEqual(set(temporary), {f"package._component_{role}" for role in entry.ROLES})
                for role in entry.ROLES:
                    name = f"package._component_{role}"
                    self.assertIsNot(temporary[name], previous[role], role)
                    self.assertIs(sys.modules[name], previous[role], role)
                self.assertEqual(self.workflow_state(previous), snapshot)

                args[index] = correct
                recovered, _ = self.assert_auto_workflow_complete(args)
                for role in entry.ROLES:
                    self.assertIsNot(recovered[role], previous[role], role)
                    self.assertIsNot(recovered[role], temporary[f"package._component_{role}"], role)
                self.assertEqual(self.workflow_state(previous), snapshot)


    def assert_observe_isolated_from(self, previous, snapshot):
        original_load = entry._load_component
        operations = []

        def load(role, path):
            module = original_load(role, path)
            names = ("deliver", "followup") if role == "core" else ("verify",) if role == "gate" else ()
            for name in names:
                operation = Mock(side_effect=AssertionError(f"unexpected {name}"))
                setattr(module, name, operation)
                operations.append(operation)
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.object(subprocess, "run", side_effect=AssertionError("implicit worker retry")) as worker:
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    self.assertEqual(entry.main(self.arguments()), 0)
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            worker.assert_not_called()
        self.assertEqual(errors.getvalue(), "")
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "would-accept")
        self.assertIsNone(result["worker"])
        current = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
        state = self.workflow_state(current)
        self.assertEqual({key: result[key] for key in state}, state)
        self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:2])
        for key in ("tasks", "checks", "deliveries", "followups"):
            self.assertEqual(state[key], [], key)
        for role in entry.ROLES:
            self.assertIsNot(current[role], previous[role], role)
        self.assertEqual(self.workflow_state(previous), snapshot)
        for operation in operations:
            operation.assert_not_called()


    def test_observe_after_worker_exception_preserves_failed_state_without_retry(self):
        failures = (subprocess.TimeoutExpired(["fixture-worker"], 10,
                                              output="partial output", stderr="partial error"),
                    FileNotFoundError("fixture worker unavailable"))
        for failure in failures:
            with self.subTest(failure=type(failure).__name__), patch.dict(sys.modules):
                output, errors = io.StringIO(), io.StringIO()
                with patch.object(subprocess, "run", side_effect=failure) as worker:
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        with self.assertRaises(type(failure)) as raised:
                            entry.main(self.arguments("--mode", "auto"))
                    worker.assert_called_once()
                    self.assertEqual(worker.call_args.kwargs["timeout"], 10)
                self.assertIs(raised.exception, failure)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue(), "")
                previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                snapshot = copy.deepcopy(self.workflow_state(previous))
                self.assertEqual([item["stage"] for item in snapshot["trace"]], STAGES[:4])
                self.assertEqual(len(snapshot["tasks"]), 1)
                self.assertEqual(snapshot["tasks"][0]["status"], "doing")
                self.assertNotIn("evidence", snapshot["tasks"][0])
                for key in ("checks", "deliveries", "followups"):
                    self.assertEqual(snapshot[key], [], key)

                self.assert_observe_isolated_from(previous, snapshot)


    def test_observe_after_gate_exception_preserves_review_evidence_without_retry(self):
        failures = (RuntimeError("fixture verifier crashed"),
                    ValueError("CLI entrypoint is not callable: invoke"),
                    SystemExit(9), KeyboardInterrupt())
        original_load = entry._load_component
        for failure in failures:
            with self.subTest(failure=type(failure).__name__), patch.dict(sys.modules):
                verify = Mock(side_effect=failure)
                delivery = Mock(side_effect=AssertionError("unexpected delivery"))

                def load(role, path):
                    module = original_load(role, path)
                    if role == "gate":
                        module.verify = verify
                    elif role == "core":
                        module.deliver = delivery
                    return module

                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaises(type(failure)) as raised:
                                entry.main(self.arguments("--mode", "auto"))
                        worker.assert_called_once()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertIs(raised.exception, failure)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue(), "")
                previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                state = self.workflow_state(previous)
                self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:5])
                self.assertEqual(len(state["tasks"]), 1)
                task = state["tasks"][0]
                self.assertEqual(task["status"], "review")
                self.assertEqual(len(task["evidence"]), 1)
                evidence = task["evidence"][0]
                self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
                self.assertEqual(evidence["exit"], 0)
                self.assertIn("fixture worker", evidence["output_tail"])
                verify.assert_called_once_with(task, evidence)
                for key in ("checks", "deliveries", "followups"):
                    self.assertEqual(state[key], [], key)
                self.assert_observe_isolated_from(previous, copy.deepcopy(state))
                verify.assert_called_once_with(task, evidence)
                delivery.assert_not_called()


    def test_observe_after_delivery_exception_preserves_delivery_state_without_retry(self):
        original_load = entry._load_component
        for partial in (False, True):
            with self.subTest(partial=partial), patch.dict(sys.modules):
                failure = RuntimeError("delivery acknowledgement lost" if partial else "delivery unavailable")

                def load(role, path):
                    module = original_load(role, path)
                    if role == "core":
                        deliver = module.deliver

                        def fail(task):
                            if partial:
                                deliver(task)
                            raise failure

                        module.deliver = Mock(side_effect=fail)
                        module.followup = Mock(side_effect=AssertionError("unexpected followup"))
                    elif role == "gate":
                        module.verify = Mock(wraps=module.verify)
                    return module

                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaises(RuntimeError) as raised:
                                entry.main(self.arguments("--mode", "auto"))
                        worker.assert_called_once()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertIs(raised.exception, failure)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue(), "")
                previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                core, gate = previous["core"], previous["gate"]
                state = self.workflow_state(previous)
                self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:6])
                self.assertEqual(len(state["tasks"]), 1)
                task = state["tasks"][0]
                self.assertEqual(task["status"], "done" if partial else "review")
                self.assertEqual(len(task["evidence"]), 1)
                evidence = task["evidence"][0]
                self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
                self.assertEqual(evidence["exit"], 0)
                self.assertIn("fixture worker", evidence["output_tail"])
                self.assertEqual(state["checks"], [True])
                delivery = {"taskId": task["id"], "dispatchId": "fixture-01"}
                self.assertEqual(state["deliveries"], [delivery] if partial else [])
                self.assertEqual(state["followups"], [])
                gate.verify.assert_called_once_with(task, evidence)
                core.deliver.assert_called_once_with(task)
                core.followup.assert_not_called()
                self.assert_observe_isolated_from(previous, copy.deepcopy(state))
                gate.verify.assert_called_once_with(task, evidence)
                core.deliver.assert_called_once_with(task)
                core.followup.assert_not_called()


    def test_observe_after_followup_exception_preserves_delivery_without_rerouting(self):
        original_load = entry._load_component
        for partial in (False, True):
            with self.subTest(partial=partial), patch.dict(sys.modules):
                failure = RuntimeError("followup acknowledgement lost" if partial else "followup route unavailable")

                def load(role, path):
                    module = original_load(role, path)
                    if role == "core":
                        followup = module.followup

                        def fail(task):
                            if partial:
                                followup(task)
                            raise failure

                        module.followup = Mock(side_effect=fail)
                        module.deliver = Mock(wraps=module.deliver)
                    elif role == "gate":
                        module.verify = Mock(wraps=module.verify)
                    return module

                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaises(RuntimeError) as raised:
                                entry.main(self.arguments("--mode", "auto"))
                        worker.assert_called_once()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertIs(raised.exception, failure)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue(), "")
                previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                core, gate = previous["core"], previous["gate"]
                state = self.workflow_state(previous)
                self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:7])
                self.assertEqual(len(state["tasks"]), 1)
                task = state["tasks"][0]
                self.assertEqual(task["status"], "done")
                self.assertEqual(len(task["evidence"]), 1)
                evidence = task["evidence"][0]
                self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
                self.assertEqual(evidence["exit"], 0)
                self.assertIn("fixture worker", evidence["output_tail"])
                self.assertEqual(state["checks"], [True])
                self.assertEqual(state["deliveries"], [{"taskId": task["id"], "dispatchId": "fixture-01"}])
                self.assertEqual(state["followups"], [task["owner"]] if partial else [])
                gate.verify.assert_called_once_with(task, evidence)
                core.deliver.assert_called_once_with(task)
                core.followup.assert_called_once_with(task)
                self.assert_observe_isolated_from(previous, copy.deepcopy(state))
                gate.verify.assert_called_once_with(task, evidence)
                core.deliver.assert_called_once_with(task)
                core.followup.assert_called_once_with(task)


    def assert_auto_workflow_rejected(self, args=None, *, worker_exit=5, expect_exit=0,
                                      acceptance_cmd=None):
        if args is None:
            args = self.arguments("--mode", "auto", "--worker-exit", str(worker_exit))
        original_load = entry._load_component

        def load(role, path):
            module = original_load(role, path)
            if role == "core":
                ticket = module.ticket

                def ticket_with_expectation(command):
                    task = ticket(command)
                    task["acceptance"][0]["expect_exit"] = expect_exit
                    if acceptance_cmd is not None:
                        task["acceptance"][0]["cmd"] = acceptance_cmd
                    return task

                module.ticket = ticket_with_expectation
                module.deliver = Mock(side_effect=AssertionError("unexpected delivery"))
                module.followup = Mock(side_effect=AssertionError("unexpected followup"))
            elif role == "gate":
                module.verify = Mock(wraps=module.verify)
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.object(entry, "_load_component", side_effect=load) as loader:
            with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    self.assertEqual(entry.main(args), 1)
                worker.assert_called_once()
                self.assertEqual(worker.call_args.kwargs["timeout"], 10)
            self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
        self.assertEqual(errors.getvalue(), "")
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "blocked")
        previous = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
        core, gate = previous["core"], previous["gate"]
        state = self.workflow_state(previous)
        self.assertEqual({key: result[key] for key in state}, state)
        self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:6])
        self.assertEqual(len(state["tasks"]), 1)
        task = state["tasks"][0]
        self.assertEqual(task["status"], "blocked")
        self.assertEqual(result["worker"], task["owner"])
        self.assertEqual(len(task["evidence"]), 1)
        evidence = task["evidence"][0]
        self.assertEqual(evidence["cmd"], shlex.join(worker.call_args.args[0]))
        if acceptance_cmd is None:
            self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
        else:
            self.assertEqual(task["acceptance"][0]["cmd"], acceptance_cmd)
            self.assertNotEqual(evidence["cmd"], acceptance_cmd)
        self.assertEqual(task["acceptance"][0]["expect_exit"], expect_exit)
        self.assertEqual(evidence["exit"], worker_exit)
        self.assertIn("fixture worker", evidence["output_tail"])
        self.assertEqual(state["checks"], [False])
        self.assertEqual(state["deliveries"], [])
        self.assertEqual(state["followups"], [])
        gate.verify.assert_called_once_with(task, evidence)
        core.deliver.assert_not_called()
        core.followup.assert_not_called()
        return previous, copy.deepcopy(state)


    def test_observe_after_worker_rejection_preserves_blocked_evidence_without_retry(self):
        with patch.dict(sys.modules):
            previous, snapshot = self.assert_auto_workflow_rejected()
            self.assert_observe_isolated_from(previous, snapshot)
            previous["gate"].verify.assert_called_once()
            previous["core"].deliver.assert_not_called()
            previous["core"].followup.assert_not_called()

    def test_auto_after_worker_rejection_uses_fresh_success_evidence_preserving_failure(self):
        with patch.dict(sys.modules):
            previous, snapshot = self.assert_auto_workflow_rejected()
            current, completed = self.assert_auto_workflow_complete(self.arguments("--mode", "auto"))
            for role in entry.ROLES:
                self.assertIsNot(current[role], previous[role], role)
            previous_state = self.workflow_state(previous)
            current_state = self.workflow_state(current)
            for key in snapshot:
                self.assertIsNot(current_state[key], previous_state[key], key)
            old_task, task = previous_state["tasks"][0], current_state["tasks"][0]
            self.assertIsNot(task, old_task)
            evidence, old_evidence = task["evidence"][0], old_task["evidence"][0]
            self.assertIsNot(evidence, old_evidence)
            self.assertNotEqual(evidence["cmd"], old_evidence["cmd"])
            self.assertEqual(evidence["exit"], 0)
            self.assertEqual(old_evidence["exit"], 5)
            self.assertEqual(previous_state, snapshot)
            self.assertEqual(current_state, completed)
            previous["gate"].verify.assert_called_once_with(old_task, old_evidence)
            previous["core"].deliver.assert_not_called()
            previous["core"].followup.assert_not_called()


    def test_rejection_after_success_uses_fresh_failure_evidence_preserving_delivery(self):
        with patch.dict(sys.modules):
            previous, snapshot = self.assert_auto_workflow_complete(self.arguments("--mode", "auto"))
            current, rejected = self.assert_auto_workflow_rejected()
            for role in entry.ROLES:
                self.assertIsNot(current[role], previous[role], role)
            previous_state = self.workflow_state(previous)
            current_state = self.workflow_state(current)
            for key in snapshot:
                self.assertIsNot(current_state[key], previous_state[key], key)
            old_task, task = previous_state["tasks"][0], current_state["tasks"][0]
            self.assertIsNot(task, old_task)
            evidence, old_evidence = task["evidence"][0], old_task["evidence"][0]
            self.assertIsNot(evidence, old_evidence)
            self.assertNotEqual(evidence["cmd"], old_evidence["cmd"])
            self.assertEqual(evidence["exit"], 5)
            self.assertEqual(old_evidence["exit"], 0)
            self.assertEqual(previous_state, snapshot)
            self.assertEqual(current_state, rejected)
            current["gate"].verify.assert_called_once_with(task, evidence)
            current["core"].deliver.assert_not_called()
            current["core"].followup.assert_not_called()

    def test_nul_correction_with_failed_worker_does_not_reuse_previous_success(self):
        self.assert_nul_correction_matches_acceptance(worker_exit=5, expect_exit=0)

    def test_nul_correction_successful_worker_must_satisfy_acceptance(self):
        self.assert_nul_correction_matches_acceptance(worker_exit=0, expect_exit=5)

    def test_nul_correction_expected_nonzero_worker_exit_allows_delivery(self):
        self.assert_nul_correction_matches_acceptance(worker_exit=5, expect_exit=5)

    def test_nul_correction_matching_exit_rejects_mismatched_acceptance_command(self):
        acceptance_cmd = shlex.join([
            sys.executable, "-c", "print('different acceptance command')"])
        for worker_exit in (0, 5):
            with self.subTest(worker_exit=worker_exit):
                self.assert_nul_correction_matches_acceptance(
                    worker_exit=worker_exit, expect_exit=worker_exit,
                    acceptance_cmd=acceptance_cmd)

    def assert_nul_correction_matches_acceptance(self, *, worker_exit, expect_exit,
                                               acceptance_cmd=None):
        for role in entry.ROLES:
            with self.subTest(role=role), patch.dict(sys.modules):
                previous, snapshot = self.assert_auto_workflow_complete(
                    self.arguments("--mode", "auto"))
                args = self.arguments("--mode", "auto", "--worker-exit", str(worker_exit))
                index = args.index(f"--{role}") + 1
                correct = args[index]
                args[index] = f"tests/fixtures/workflow/\x00{role}.py"
                output, errors = io.StringIO(), io.StringIO()
                with (
                    patch.object(entry, "_load_component") as loader,
                    patch.object(subprocess, "run") as worker,
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors),
                ):
                    with self.assertRaises(SystemExit) as raised:
                        entry.main(args)
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue().splitlines()[-1],
                                 f"modou: error: {role} component path cannot be resolved")
                loader.assert_not_called()
                worker.assert_not_called()
                for component_role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{component_role}"],
                                  previous[component_role])
                self.assertEqual(self.workflow_state(previous), snapshot)

                args[index] = correct
                accepted = worker_exit == expect_exit and acceptance_cmd is None
                if accepted:
                    original_load = entry._load_component

                    def load_accepted(component_role, path):
                        module = original_load(component_role, path)
                        if component_role == "core":
                            ticket = module.ticket

                            def ticket_with_expectation(command):
                                task = ticket(command)
                                task["acceptance"][0]["expect_exit"] = expect_exit
                                return task

                            module.ticket = ticket_with_expectation
                            module.deliver = Mock(wraps=module.deliver)
                            module.followup = Mock(wraps=module.followup)
                        elif component_role == "gate":
                            module.verify = Mock(wraps=module.verify)
                        return module

                    with patch.object(entry, "_load_component", side_effect=load_accepted):
                        current, outcome = self.assert_auto_workflow_complete(
                            args, worker_exit=worker_exit)
                else:
                    current, outcome = self.assert_auto_workflow_rejected(
                        args, worker_exit=worker_exit, expect_exit=expect_exit,
                        acceptance_cmd=acceptance_cmd)
                old_task = previous["core"].TASKS[0]
                task = current["core"].TASKS[0]
                self.assertIsNot(task, old_task)
                self.assertEqual(old_task["id"], task["id"])
                self.assertEqual(old_task["owner"], task["owner"])
                old_evidence = old_task["evidence"][0]
                evidence = task["evidence"][0]
                self.assertIsNot(evidence, old_evidence)
                if worker_exit != 0:
                    self.assertNotEqual(evidence["cmd"], old_evidence["cmd"])
                self.assertEqual((old_evidence["exit"], evidence["exit"]), (0, worker_exit))
                self.assertEqual(task["status"], "done" if accepted else "blocked")
                self.assertEqual(task["acceptance"][0]["expect_exit"], expect_exit)
                self.assertEqual(task["evidence"], [evidence])
                self.assertEqual(snapshot["deliveries"], [{
                    "taskId": old_task["id"], "dispatchId": "fixture-01"}])
                self.assertEqual(snapshot["followups"], [old_task["owner"]])
                self.assertEqual(outcome["deliveries"], [{
                    "taskId": task["id"], "dispatchId": "fixture-01"}] if accepted else [])
                self.assertEqual(outcome["followups"], [task["owner"]] if accepted else [])
                current["gate"].verify.assert_called_once_with(task, evidence)
                if accepted:
                    current["core"].deliver.assert_called_once_with(task)
                    current["core"].followup.assert_called_once_with(task)
                self.assertIs(previous["core"].TASKS[0], old_task)
                self.assertIs(current["core"].TASKS[0], task)
                self.assertEqual(self.workflow_state(current), outcome)
                self.assertEqual(self.workflow_state(previous), snapshot)

    def test_nul_correction_worker_launch_error_keeps_old_delivery_and_new_doing_state(self):
        self.assert_nul_correction_worker_exception_isolated(
            FileNotFoundError("recovered worker unavailable"))

    def test_nul_correction_worker_timeout_keeps_partial_output_without_evidence(self):
        for partial_stdout, partial_stderr in (
                ("partial worker stdout", "partial worker stderr"),
                (b"partial worker stdout", b"partial worker stderr"),
                (None, None),
                ("partial worker stdout", None),
                (None, "partial worker stderr"),
                (b"partial worker stdout", None),
                (None, b"partial worker stderr"),
                ("", ""),
                (b"", b""),
                ("", None),
                (None, ""),
                (b"", None),
                (None, b""),
                ("partial worker stdout", ""),
                ("", "partial worker stderr"),
                (b"partial worker stdout", b""),
                (b"", b"partial worker stderr")):
            with self.subTest(stdout=partial_stdout, stderr=partial_stderr):
                failure = subprocess.TimeoutExpired(
                    ["fixture-worker"], 10, output=partial_stdout, stderr=partial_stderr)
                self.assert_nul_correction_worker_exception_isolated(failure)
                self.assertEqual(failure.output, partial_stdout)
                self.assertEqual(failure.stderr, partial_stderr)

    def assert_nul_correction_worker_exception_isolated(self, failure):
        for role in entry.ROLES:
            with self.subTest(role=role), patch.dict(sys.modules):
                previous, snapshot = self.assert_auto_workflow_complete(
                    self.arguments("--mode", "auto"))
                old_task = previous["core"].TASKS[0]
                old_evidence = old_task["evidence"][0]
                old_delivery = previous["core"].DELIVERIES[0]
                args = self.arguments("--mode", "auto")
                index = args.index(f"--{role}") + 1
                correct = args[index]
                args[index] = f"tests/fixtures/workflow/\x00{role}.py"
                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component") as loader:
                    with patch.object(subprocess, "run") as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaises(SystemExit) as raised:
                                entry.main(args)
                    loader.assert_not_called()
                    worker.assert_not_called()
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertIn(f"{role} component path cannot be resolved", errors.getvalue())
                self.assertEqual(self.workflow_state(previous), snapshot)

                observe_output, observe_errors = io.StringIO(), io.StringIO()
                with patch.object(subprocess, "run", side_effect=AssertionError("implicit retry")) as observe_worker:
                    with contextlib.redirect_stdout(observe_output), contextlib.redirect_stderr(observe_errors):
                        self.assertEqual(entry.main(self.arguments()), 0)
                    observe_worker.assert_not_called()
                observed = json.loads(observe_output.getvalue())
                self.assertEqual(observed["status"], "would-accept")
                self.assertEqual(observed["trace"], [
                    {"stage": "trigger", "task": None},
                    {"stage": "assess", "task": None},
                ])
                self.assertEqual(observed["tasks"], [])
                self.assertEqual(observed["checks"], [])
                self.assertEqual(observed["deliveries"], [])
                self.assertEqual(observed["followups"], [])
                self.assertEqual(observe_errors.getvalue(), "")
                self.assertEqual(self.workflow_state(previous), snapshot)

                args[index] = correct
                output, errors = io.StringIO(), io.StringIO()
                original_load = entry._load_component
                forbidden_operations = {}

                def guard_post_worker_operations(component_role, path):
                    module = original_load(component_role, path)
                    names = {"core": ("deliver", "followup"),
                             "gate": ("verify",)}.get(component_role, ())
                    for name in names:
                        operation = Mock(side_effect=AssertionError(f"unexpected {name}"))
                        setattr(module, name, operation)
                        forbidden_operations[name] = operation
                    return module

                with (
                    patch.object(entry, "_load_component", side_effect=guard_post_worker_operations),
                    patch.object(subprocess, "run", side_effect=failure) as worker,
                ):
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        with self.assertRaises(type(failure)) as raised:
                            entry.main(args)
                    self.assertIs(raised.exception, failure)
                    worker.assert_called_once()
                    self.assertEqual(worker.call_args.kwargs["timeout"], 10)
                current = {component_role: sys.modules[f"package._component_{component_role}"]
                           for component_role in entry.ROLES}
                task = current["core"].TASKS[0]
                self.assertIsNot(task, old_task)
                self.assertEqual(task["id"], old_task["id"])
                self.assertEqual(old_task["status"], "done")
                self.assertIs(old_task["evidence"][0], old_evidence)
                self.assertIs(previous["core"].DELIVERIES[0], old_delivery)
                self.assertEqual(old_delivery["taskId"], old_task["id"])
                self.assertNotIn("evidence", task)
                for component_role in entry.ROLES:
                    self.assertIsNot(current[component_role], previous[component_role])
                self.assertEqual([item["stage"] for item in current["blackboard"].TRACE],
                                 STAGES[:4])
                self.assertEqual(task["status"], "doing")
                self.assertNotIn("evidence", task)
                self.assertEqual(
                    [item["stage"] for item in current["blackboard"].TRACE],
                    STAGES[:4],
                )
                self.assertEqual(
                    [item for item in current["blackboard"].TRACE if item["stage"] == "error"],
                    [],
                )
                self.assertEqual(current["core"].TASKS, [task])
                self.assertEqual(current["gate"].CHECKS, [])
                self.assertEqual(current["core"].DELIVERIES, [])
                self.assertEqual(current["core"].FOLLOWUPS, [])
                self.assertEqual(set(forbidden_operations), {"verify", "deliver", "followup"})
                for operation in forbidden_operations.values():
                    operation.assert_not_called()
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue(), "")
                self.assertEqual(self.workflow_state(previous), snapshot)
                failed_snapshot = copy.deepcopy(self.workflow_state(current))
                self.assert_observe_isolated_from(previous, snapshot)
                self.assertEqual(self.workflow_state(current), failed_snapshot)

                recovery_marker = f"recovered-worker-{role}"
                recovery_results = []
                recovery_operations = []
                original_run, original_load = subprocess.run, entry._load_component

                def track_recovery_operation(name, operation):
                    def invoke(*operation_args):
                        if name != "verify":
                            expected = ["verify"] if name == "deliver" else ["verify", "deliver"]
                            self.assertEqual([item[0] for item in recovery_operations], expected)
                            self.assertIs(recovery_operations[0][2], True)
                            self.assertIs(operation_args[0], recovery_operations[0][1][0])
                        result = operation(*operation_args)
                        recovery_operations.append((name, operation_args, result))
                        return result

                    return Mock(side_effect=invoke)

                def load_recovery(component_role, path):
                    module = original_load(component_role, path)
                    if component_role == "core":
                        ticket = module.ticket

                        def marked_ticket(command):
                            command[2] = f"print({recovery_marker!r}); " + command[2]
                            return ticket(command)

                        module.ticket = marked_ticket
                        for name in ("deliver", "followup"):
                            setattr(module, name, track_recovery_operation(name, getattr(module, name)))
                    elif component_role == "gate":
                        module.verify = track_recovery_operation("verify", module.verify)
                    return module

                def run_recovery(command, **kwargs):
                    result = original_run(command, **kwargs)
                    recovery_results.append((tuple(command), result))
                    return result

                with (
                    patch.object(entry, "_load_component", side_effect=load_recovery),
                    patch.object(subprocess, "run", side_effect=run_recovery),
                ):
                    recovered, recovered_state = self.assert_auto_workflow_complete(args)
                recovered_task = recovered["core"].TASKS[0]
                self.assertIsNot(recovered_task, task)
                self.assertEqual(
                    recovered_task["id"], task["id"],
                    "fixture reuses taskId; only task object isolation is verified",
                )
                self.assertEqual(recovered_task["status"], "done")
                self.assertEqual(len(recovered_task["evidence"]), 1)
                self.assertEqual(len(recovery_results), 1)
                command, result = recovery_results[0]
                evidence = recovered_task["evidence"][0]
                self.assertIsNot(evidence, old_evidence)
                verify = recovered["gate"].verify
                verify.assert_called_once()
                self.assertIs(verify.call_args.args[0], recovered_task)
                self.assertIs(verify.call_args.args[1], evidence)
                self.assertEqual(recovered["gate"].CHECKS, [True])
                self.assertEqual(evidence, {
                    "cmd": shlex.join(command), "exit": result.returncode,
                    "output_tail": result.stdout + result.stderr})
                self.assertIn(recovery_marker, result.stdout)
                self.assertNotIn(recovery_marker, old_evidence["output_tail"])
                if isinstance(failure, subprocess.TimeoutExpired):
                    for partial in (failure.output, failure.stderr):
                        if not partial:
                            continue
                        output_tail = evidence["output_tail"]
                        if isinstance(partial, bytes):
                            output_tail = output_tail.encode("utf-8")
                        self.assertNotIn(partial, output_tail)
                self.assertEqual(recovered["core"].DELIVERIES, [{
                    "taskId": recovered_task["id"], "dispatchId": "fixture-01"}])
                self.assertEqual(recovered["core"].FOLLOWUPS, [recovered_task["owner"]])
                self.assertEqual([item[0] for item in recovery_operations],
                                 ["verify", "deliver", "followup"])
                for name in ("deliver", "followup"):
                    operation = getattr(recovered["core"], name)
                    operation.assert_called_once()
                    self.assertIs(operation.call_args.args[0], recovered_task)
                self.assertEqual(recovered_state, self.workflow_state(recovered))
                self.assertEqual(self.workflow_state(current), failed_snapshot)
                for operation in forbidden_operations.values():
                    operation.assert_not_called()


    def assert_cli_exit_preserves_delivery(self, previous, snapshot, args, code):
        original_load = entry._load_component
        loaded, operations = {}, []

        def load(role, path):
            module = original_load(role, path)
            loaded[role] = module
            names = {"core": ("authorize", "ticket", "assign", "execute", "deliver", "followup"),
                     "blackboard": ("record",), "gate": ("verify",)}.get(role, ())
            for name in names:
                operation = Mock(side_effect=AssertionError(f"unexpected {name}"))
                setattr(module, name, operation)
                operations.append(operation)
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.object(subprocess, "run", side_effect=AssertionError("unexpected worker")) as worker:
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        entry.main(self.arguments(*args))
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            worker.assert_not_called()
        self.assertEqual(raised.exception.code, code)
        self.assertNotIn("Traceback", errors.getvalue())
        for role in entry.ROLES:
            self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
            self.assertIsNot(loaded[role], previous[role], role)
        for key, value in self.workflow_state(loaded).items():
            self.assertEqual(value, [], key)
        for operation in operations:
            operation.assert_not_called()
        self.assertEqual(self.workflow_state(previous), snapshot)
        return output.getvalue(), errors.getvalue()

    def test_cli_parse_errors_stop_before_workflow_preserving_previous_delivery(self):
        cases = ((("--mode", "invalid"), "argument --mode: invalid choice"),
                 (("--mode",), "argument --mode: expected one argument"),
                 (("--mode", "auto", "--worker-exit", "invalid"),
                  "argument --worker-exit: invalid int value"),
                 (("--mode", "auto", "--worker-exit", "7"),
                  "argument --worker-exit: invalid choice"),
                 (("--mode", "auto", "--unknown"), "unrecognized arguments: --unknown"))
        with patch.dict(sys.modules):
            previous, snapshot = self.assert_auto_workflow_complete(self.arguments("--mode", "auto"))
            for args, diagnostic in cases:
                with self.subTest(args=args):
                    output, errors = self.assert_cli_exit_preserves_delivery(previous, snapshot, args, 2)
                    self.assertEqual(output, "")
                    self.assertIn(diagnostic, errors)

    def test_cli_help_exits_without_workflow_preserving_previous_delivery(self):
        with patch.dict(sys.modules):
            previous, snapshot = self.assert_auto_workflow_complete(self.arguments("--mode", "auto"))
            for args in (("--help",), ("--mode", "auto", "--help")):
                with self.subTest(args=args):
                    output, errors = self.assert_cli_exit_preserves_delivery(previous, snapshot, args, 0)
                    self.assertEqual(errors, "")
                    self.assertIn("usage:", output)
                    self.assertIn("--mode {observe,auto}", output)
                    self.assertIn("--worker-exit {0,5}", output)
                    self.assertNotIn('"status"', output)


    def test_corrected_cli_arguments_run_fresh_workflow_preserving_previous_delivery(self):
        cases = (("--mode", "invalid", "argument --mode: invalid choice"),
                 ("--worker-exit", "invalid", "argument --worker-exit: invalid int value"))
        for option, invalid, diagnostic in cases:
            with self.subTest(option=option), patch.dict(sys.modules):
                args = ["--mode", "auto", "--worker-exit", "0"]
                previous, snapshot = self.assert_auto_workflow_complete(self.arguments(*args))
                index = args.index(option) + 1
                correct = args[index]
                args[index] = invalid
                output, errors = self.assert_cli_exit_preserves_delivery(previous, snapshot, args, 2)
                self.assertEqual(output, "")
                self.assertIn(diagnostic, errors)
                failed = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                failed_snapshot = copy.deepcopy(self.workflow_state(failed))
                operations = [value for module in failed.values() for value in vars(module).values()
                              if isinstance(value, Mock)]
                self.assertEqual(len(operations), 8)

                args[index] = correct
                current, completed = self.assert_auto_workflow_complete(self.arguments(*args))
                for role in entry.ROLES:
                    self.assertIsNot(current[role], previous[role], role)
                    self.assertIsNot(current[role], failed[role], role)
                state = self.workflow_state(current)
                previous_state = self.workflow_state(previous)
                failed_state = self.workflow_state(failed)
                for key in snapshot:
                    self.assertIsNot(state[key], previous_state[key], key)
                    self.assertIsNot(state[key], failed_state[key], key)
                self.assertIsNot(state["tasks"][0], previous_state["tasks"][0])
                self.assertIsNot(state["tasks"][0]["evidence"][0],
                                 previous_state["tasks"][0]["evidence"][0])
                self.assertEqual(state, completed)
                self.assertEqual(previous_state, snapshot)
                self.assertEqual(failed_state, failed_snapshot)
                for operation in operations:
                    operation.assert_not_called()


    def assert_report_write_failure_preserves_state(self, worker_exit, *, recovery_expect_exit=0):
        original_load = entry._load_component
        accepted = worker_exit == 0
        recovery_accepted = recovery_expect_exit == 0
        for failure_point in ("before", "partial", "newline"):
            with self.subTest(failure_point=failure_point), patch.dict(sys.modules):
                failure = BrokenPipeError("fixture report unavailable")
                loaded = {}
                emitted, errors = io.StringIO(), io.StringIO()

                def write(text):
                    if failure_point == "newline" and text != "\n":
                        return emitted.write(text)
                    if failure_point == "partial":
                        emitted.write(text[:len(text) // 2])
                    raise failure

                sink = Mock()
                sink.write.side_effect = write

                def load(role, path):
                    module = original_load(role, path)
                    loaded[role] = module
                    if role == "core":
                        for name in ("deliver", "followup"):
                            operation = (Mock(wraps=getattr(module, name)) if accepted else
                                         Mock(side_effect=AssertionError(f"unexpected {name}")))
                            setattr(module, name, operation)
                    elif role == "gate":
                        module.verify = Mock(wraps=module.verify)
                    return module

                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(errors):
                            with self.assertRaises(BrokenPipeError) as raised:
                                entry.main(self.arguments("--mode", "auto",
                                                          "--worker-exit", str(worker_exit)))
                        worker.assert_called_once()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertIs(raised.exception, failure)
                self.assertEqual(errors.getvalue(), "")
                self.assertEqual(sink.write.call_count, 2 if failure_point == "newline" else 1)
                attempted = sink.write.call_args_list[0].args[0]
                if failure_point == "newline":
                    self.assertEqual(sink.write.call_args_list[1].args, ("\n",))
                    self.assertEqual(emitted.getvalue(), attempted)
                else:
                    expected = attempted[:len(attempted) // 2] if failure_point == "partial" else ""
                    self.assertEqual(emitted.getvalue(), expected)
                    with self.assertRaises(json.JSONDecodeError):
                        json.loads(emitted.getvalue())
                result = json.loads(attempted)
                self.assertEqual(result["status"], "done" if accepted else "blocked")
                for role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
                state = self.workflow_state(loaded)
                self.assertEqual({key: result[key] for key in state}, state)
                self.assertEqual([item["stage"] for item in state["trace"]],
                                 STAGES if accepted else STAGES[:6])
                self.assertEqual(len(state["tasks"]), 1)
                task = state["tasks"][0]
                self.assertEqual(task["status"], "done" if accepted else "blocked")
                self.assertEqual(result["worker"], task["owner"])
                self.assertEqual(len(task["evidence"]), 1)
                evidence = task["evidence"][0]
                self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
                self.assertEqual(evidence["exit"], worker_exit)
                self.assertIn("fixture worker", evidence["output_tail"])
                self.assertEqual(state["checks"], [accepted])
                delivery = {"taskId": task["id"], "dispatchId": "fixture-01"}
                self.assertEqual(state["deliveries"], [delivery] if accepted else [])
                self.assertEqual(state["followups"], [task["owner"]] if accepted else [])
                snapshot = copy.deepcopy(state)
                self.assert_observe_isolated_from(loaded, snapshot)
                observed = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                observed_snapshot = copy.deepcopy(self.workflow_state(observed))
                recovery_marker = f"report-write-recovery:{worker_exit}:{failure_point}:{recovery_expect_exit}"
                recovery_results = []
                recovery_operations = []
                original_run = subprocess.run

                def track_recovery_operation(name, operation):
                    def invoke(*operation_args):
                        expected = {"verify": [], "deliver": ["verify"],
                                    "followup": ["verify", "deliver"]}[name]
                        self.assertEqual([item[0] for item in recovery_operations], expected)
                        if name != "verify":
                            self.assertIs(recovery_operations[0][2], True)
                            self.assertIs(operation_args[0], recovery_operations[0][1][0])
                        result = operation(*operation_args)
                        recovery_operations.append((name, operation_args, result))
                        return result

                    return Mock(side_effect=invoke)

                def load_recovery(role, path):
                    module = original_load(role, path)
                    if role == "core":
                        ticket = module.ticket

                        def marked_ticket(command):
                            command[2] = f"print({recovery_marker!r}); " + command[2]
                            return ticket(command)

                        module.ticket = marked_ticket
                        for name in ("deliver", "followup"):
                            setattr(module, name, track_recovery_operation(name, getattr(module, name)))
                    elif role == "gate":
                        module.verify = track_recovery_operation("verify", module.verify)
                    return module

                def run_recovery(command, **kwargs):
                    result = original_run(command, **kwargs)
                    recovery_results.append((tuple(command), result))
                    return result

                with (
                    patch.object(entry, "_load_component", side_effect=load_recovery),
                    patch.object(subprocess, "run", side_effect=run_recovery),
                ):
                    if recovery_accepted:
                        recovered, _ = self.assert_auto_workflow_complete(self.arguments("--mode", "auto"))
                    else:
                        recovered, _ = self.assert_auto_workflow_rejected(
                            self.arguments("--mode", "auto"), worker_exit=0,
                            expect_exit=recovery_expect_exit)
                for role in entry.ROLES:
                    self.assertIsNot(recovered[role], loaded[role], role)
                    self.assertIsNot(recovered[role], observed[role], role)
                recovered_task = recovered["core"].TASKS[0]
                self.assertEqual(recovered_task["acceptance"][0]["expect_exit"], recovery_expect_exit)
                self.assertIsNot(recovered_task, task)
                recovered_evidence = recovered_task["evidence"][0]
                self.assertIsNot(recovered_evidence, evidence)
                verify = recovered["gate"].verify
                verify.assert_called_once()
                self.assertIs(verify.call_args.args[0], recovered_task)
                self.assertIs(verify.call_args.args[1], recovered_evidence)
                self.assertEqual([item[0] for item in recovery_operations],
                                 ["verify", "deliver", "followup"] if recovery_accepted else ["verify"])
                self.assertIs(recovery_operations[0][2], recovery_accepted)
                for name in ("deliver", "followup"):
                    operation = getattr(recovered["core"], name)
                    if recovery_accepted:
                        operation.assert_called_once_with(recovered_task)
                    else:
                        operation.assert_not_called()
                self.assertEqual(len(recovery_results), 1)
                command, result = recovery_results[0]
                self.assertIn(recovery_marker, result.stdout)
                self.assertEqual(recovered_evidence, {
                    "cmd": shlex.join(command), "exit": result.returncode,
                    "output_tail": result.stdout + result.stderr})
                self.assertNotEqual(recovered_evidence["cmd"], evidence["cmd"])
                self.assertNotIn(recovery_marker, evidence["output_tail"])
                self.assertEqual(self.workflow_state(loaded), snapshot)
                self.assertEqual(self.workflow_state(observed), observed_snapshot)
                self.assertIs(loaded["core"].TASKS[0], task)
                self.assertIs(task["evidence"][0], evidence)
                loaded["gate"].verify.assert_called_once_with(task, evidence)
                for operation in (loaded["core"].deliver, loaded["core"].followup):
                    if accepted:
                        operation.assert_called_once_with(task)
                    else:
                        operation.assert_not_called()


    def test_success_report_write_failure_preserves_delivery_without_replaying(self):
        self.assert_report_write_failure_preserves_state(0)

    def test_rejection_report_write_failure_preserves_blocked_evidence_without_delivery(self):
        self.assert_report_write_failure_preserves_state(5)

    def test_report_write_failure_recovery_rejects_successful_worker(self):
        for worker_exit in (0, 5):
            with self.subTest(worker_exit=worker_exit):
                self.assert_report_write_failure_preserves_state(worker_exit, recovery_expect_exit=5)


    def test_observe_report_write_failure_preserves_assessment_without_retry(self):
        original_load = entry._load_component
        for partial in (False, True):
            with self.subTest(partial=partial), patch.dict(sys.modules):
                failure = BrokenPipeError("fixture observe report unavailable")
                loaded, operations = {}, []
                emitted, errors = io.StringIO(), io.StringIO()

                def write(text):
                    if partial:
                        emitted.write(text[:len(text) // 2])
                    raise failure

                sink = Mock()
                sink.write.side_effect = write

                def load(role, path):
                    module = original_load(role, path)
                    loaded[role] = module
                    names = {"core": ("authorize", "ticket", "assign", "execute", "deliver", "followup"),
                             "blackboard": ("record",), "gate": ("verify",)}.get(role, ())
                    for name in names:
                        original = getattr(module, name)
                        operation = Mock(wraps=original) if name in ("authorize", "record") else Mock(
                            side_effect=AssertionError(f"unexpected {name}"))
                        setattr(module, name, operation)
                        operations.append(operation)
                    return module

                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", side_effect=AssertionError("unexpected worker")) as worker:
                        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(errors):
                            with self.assertRaises(BrokenPipeError) as raised:
                                entry.main(self.arguments())
                        worker.assert_not_called()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertIs(raised.exception, failure)
                self.assertEqual(errors.getvalue(), "")
                sink.write.assert_called_once()
                attempted = sink.write.call_args.args[0]
                self.assertEqual(emitted.getvalue(), attempted[:len(attempted) // 2] if partial else "")
                with self.assertRaises(json.JSONDecodeError):
                    json.loads(emitted.getvalue())
                result = json.loads(attempted)
                self.assertEqual(result["status"], "would-accept")
                self.assertIsNone(result["worker"])
                for role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
                state = self.workflow_state(loaded)
                self.assertEqual({key: result[key] for key in state}, state)
                self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:2])
                for key in ("tasks", "checks", "deliveries", "followups"):
                    self.assertEqual(state[key], [], key)
                loaded["core"].authorize.assert_called_once_with("observe")
                self.assertEqual(loaded["blackboard"].record.call_args_list,
                                 [unittest.mock.call("trigger"), unittest.mock.call("assess")])
                for operation in operations:
                    if operation not in (loaded["core"].authorize, loaded["blackboard"].record):
                        operation.assert_not_called()


    def test_cli_json_serialization_failure_preserves_workflow_without_retry(self):
        self.assert_serialization_failure_recovery(expect_exit=0)

    def test_cli_json_serialization_failure_recovery_rejects_successful_worker(self):
        self.assert_serialization_failure_recovery(expect_exit=5)

    def assert_serialization_failure_recovery(self, *, expect_exit):
        accepted = expect_exit == 0
        scenarios = (("observe", None, "would-accept", STAGES[:2]),
                    ("auto", 0, "done", STAGES),
                    ("auto", 5, "blocked", STAGES[:6]))
        original_load = entry._load_component
        for mode, worker_exit, status, expected_stages in scenarios:
            with self.subTest(mode=mode, worker_exit=worker_exit), patch.dict(sys.modules):
                failure = TypeError("fixture report serialization failed")
                loaded, operations = {}, {}
                reporter = Mock()
                reporter.dumps.side_effect = failure

                def load(role, path):
                    module = original_load(role, path)
                    loaded[role] = module
                    if role == "cli":
                        module.json = reporter
                    elif role == "core":
                        for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                            operation = Mock(wraps=getattr(module, name))
                            setattr(module, name, operation)
                            operations[name] = operation
                    elif role == "blackboard":
                        module.record = Mock(wraps=module.record)
                        operations["record"] = module.record
                    elif role == "gate":
                        module.verify = Mock(wraps=module.verify)
                        operations["verify"] = module.verify
                    return module

                args = ["--mode", mode]
                if worker_exit is not None:
                    args.extend(("--worker-exit", str(worker_exit)))
                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaises(TypeError) as raised:
                                entry.main(self.arguments(*args))
                        if mode == "auto":
                            worker.assert_called_once()
                        else:
                            worker.assert_not_called()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertIs(raised.exception, failure)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue(), "")
                reporter.dumps.assert_called_once()
                self.assertEqual(reporter.dumps.call_args.args[0]["status"], status)
                for role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
                state = self.workflow_state(loaded)
                self.assertEqual([item["stage"] for item in state["trace"]], expected_stages)
                self.assertEqual(len(state["tasks"]), 0 if mode == "observe" else 1)
                snapshot = copy.deepcopy(state)
                self.assert_observe_isolated_from(loaded, snapshot)
                observed = {role: sys.modules[f"package._component_{role}"] for role in entry.ROLES}
                observed_snapshot = copy.deepcopy(self.workflow_state(observed))
                recovery_marker = f"serialization-recovery:{mode}:{worker_exit}:{expect_exit}"
                recovery_results = []
                recovery_operations = []
                original_run = subprocess.run

                def track_recovery_operation(name, operation):
                    def invoke(*operation_args):
                        expected = {"verify": [], "deliver": ["verify"],
                                    "followup": ["verify", "deliver"]}[name]
                        self.assertEqual([item[0] for item in recovery_operations], expected)
                        if name != "verify":
                            self.assertIs(recovery_operations[0][2], True)
                            self.assertIs(operation_args[0], recovery_operations[0][1][0])
                        result = operation(*operation_args)
                        recovery_operations.append((name, operation_args, result))
                        return result

                    return Mock(side_effect=invoke)

                def load_recovery(role, path):
                    module = original_load(role, path)
                    if role == "core":
                        ticket = module.ticket

                        def marked_ticket(command):
                            command[2] = f"print({recovery_marker!r}); " + command[2]
                            return ticket(command)

                        module.ticket = marked_ticket
                        for name in ("deliver", "followup"):
                            setattr(module, name, track_recovery_operation(name, getattr(module, name)))
                    elif role == "gate":
                        module.verify = track_recovery_operation("verify", module.verify)
                    return module

                def run_recovery(command, **kwargs):
                    result = original_run(command, **kwargs)
                    recovery_results.append((tuple(command), result))
                    return result

                with (
                    patch.object(entry, "_load_component", side_effect=load_recovery),
                    patch.object(subprocess, "run", side_effect=run_recovery),
                ):
                    if accepted:
                        recovered, _ = self.assert_auto_workflow_complete(self.arguments("--mode", "auto"))
                    else:
                        recovered, _ = self.assert_auto_workflow_rejected(
                            self.arguments("--mode", "auto"), worker_exit=0, expect_exit=expect_exit)
                for role in entry.ROLES:
                    self.assertIsNot(recovered[role], loaded[role], role)
                    self.assertIsNot(recovered[role], observed[role], role)
                recovered_task = recovered["core"].TASKS[0]
                self.assertEqual(recovered_task["acceptance"][0]["expect_exit"], expect_exit)
                recovered_evidence = recovered_task["evidence"][0]
                verify = recovered["gate"].verify
                verify.assert_called_once()
                self.assertIs(verify.call_args.args[0], recovered_task)
                self.assertIs(verify.call_args.args[1], recovered_evidence)
                self.assertEqual([item[0] for item in recovery_operations],
                                 ["verify", "deliver", "followup"] if accepted else ["verify"])
                self.assertIs(recovery_operations[0][2], accepted)
                for name in ("deliver", "followup"):
                    operation = getattr(recovered["core"], name)
                    if accepted:
                        operation.assert_called_once_with(recovered_task)
                    else:
                        operation.assert_not_called()
                self.assertEqual(len(recovery_results), 1)
                command, result = recovery_results[0]
                self.assertIn(recovery_marker, result.stdout)
                self.assertEqual(recovered_evidence, {
                    "cmd": shlex.join(command), "exit": result.returncode,
                    "output_tail": result.stdout + result.stderr})
                self.assertEqual(self.workflow_state(loaded), snapshot)
                self.assertEqual(self.workflow_state(observed), observed_snapshot)
                if mode == "observe":
                    self.assertEqual(state["checks"], [])
                    self.assertEqual(state["deliveries"], [])
                    self.assertEqual(state["followups"], [])
                    operations["authorize"].assert_called_once_with("observe")
                    operations["record"].assert_has_calls([unittest.mock.call("trigger"),
                                                           unittest.mock.call("assess")])
                    for name in ("ticket", "assign", "execute", "deliver", "followup", "verify"):
                        operations[name].assert_not_called()
                else:
                    task = state["tasks"][0]
                    self.assertIsNot(recovered_task, task)
                    self.assertIsNot(recovered_task["evidence"][0], task["evidence"][0])
                    self.assertEqual(task["status"], "done" if worker_exit == 0 else "blocked")
                    self.assertEqual(len(task["evidence"]), 1)
                    evidence = task["evidence"][0]
                    self.assertNotEqual(recovered_evidence["cmd"], evidence["cmd"])
                    self.assertNotIn(recovery_marker, evidence["output_tail"])
                    self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
                    self.assertEqual(evidence["exit"], worker_exit)
                    self.assertEqual(state["checks"], [worker_exit == 0])
                    self.assertEqual(len(state["deliveries"]), 1 if worker_exit == 0 else 0)
                    self.assertEqual(len(state["followups"]), 1 if worker_exit == 0 else 0)
                    operations["authorize"].assert_called_once_with("auto")
                    operations["verify"].assert_called_once_with(task, evidence)
                    for name in ("ticket", "assign", "execute"):
                        operations[name].assert_called_once()
                    for name in ("deliver", "followup"):
                        if worker_exit == 0:
                            operations[name].assert_called_once_with(task)
                        else:
                            operations[name].assert_not_called()
                self.assertEqual(operations["record"].call_count, len(expected_stages))
                reporter.dumps.assert_called_once()


    def test_non_integer_cli_return_after_delivery_preserves_completed_workflow(self):
        class IntegerSubclass(int):
            pass

        invalid_codes = (True, 0.0, None, "0", IntegerSubclass(0), IntegerSubclass(-7))
        original_load = entry._load_component
        for invalid_code in invalid_codes:
            with self.subTest(return_code=invalid_code), patch.dict(sys.modules):
                loaded, operations = {}, {}

                def load(role, path):
                    module = original_load(role, path)
                    loaded[role] = module
                    if role == "cli":
                        invoke = module.invoke
                        module.invoke = Mock(side_effect=lambda argv: (invoke(argv), invalid_code)[1])
                        operations["invoke"] = module.invoke
                    elif role == "core":
                        for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                            operation = Mock(wraps=getattr(module, name))
                            setattr(module, name, operation)
                            operations[name] = operation
                    elif role == "blackboard":
                        module.record = Mock(wraps=module.record)
                        operations["record"] = module.record
                    elif role == "gate":
                        module.verify = Mock(wraps=module.verify)
                        operations["verify"] = module.verify
                    return module

                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaisesRegex(TypeError,
                                    "CLI entrypoint must return an integer exit code"):
                                entry.main(self.arguments("--mode", "auto"))
                        worker.assert_called_once()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertEqual(errors.getvalue(), "")
                operations["invoke"].assert_called_once()
                result = json.loads(output.getvalue())
                self.assertEqual(result["status"], "done")
                for role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
                state = self.workflow_state(loaded)
                self.assertEqual({key: result[key] for key in state}, state)
                self.assertEqual([item["stage"] for item in state["trace"]], STAGES)
                self.assertEqual(len(state["tasks"]), 1)
                task = state["tasks"][0]
                self.assertEqual(task["status"], "done")
                self.assertEqual(len(task["evidence"]), 1)
                evidence = task["evidence"][0]
                self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
                self.assertEqual(evidence["exit"], 0)
                self.assertIn("fixture worker", evidence["output_tail"])
                self.assertEqual(state["checks"], [True])
                self.assertEqual(state["deliveries"], [{"taskId": task["id"], "dispatchId": "fixture-01"}])
                self.assertEqual(state["followups"], [task["owner"]])
                operations["authorize"].assert_called_once_with("auto")
                operations["verify"].assert_called_once_with(task, evidence)
                for name in ("ticket", "assign", "execute", "deliver", "followup"):
                    operations[name].assert_called_once_with(task) if name in ("deliver", "followup") else operations[name].assert_called_once()
                self.assertEqual(operations["record"].call_count, len(STAGES))


    def assert_integer_cli_return_is_forwarded_after_delivery(self, return_code, override_return=True):
        original_load = entry._load_component
        loaded, operations = {}, {}

        def load(role, path):
            module = original_load(role, path)
            loaded[role] = module
            if role == "cli":
                invoke = module.invoke
                module.invoke = Mock(wraps=invoke)
                if override_return:
                    module.invoke.side_effect = lambda argv: (invoke(argv), return_code)[1]
                operations["invoke"] = module.invoke
            elif role == "core":
                for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                    operation = Mock(wraps=getattr(module, name))
                    setattr(module, name, operation)
                    operations[name] = operation
            elif role == "blackboard":
                module.record = Mock(wraps=module.record)
                operations["record"] = module.record
            elif role == "gate":
                module.verify = Mock(wraps=module.verify)
                operations["verify"] = module.verify
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules):
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        result_code = entry.main(self.arguments("--mode", "auto"))
                    worker.assert_called_once()
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            self.assertEqual(type(result_code), int)
            self.assertEqual(result_code, return_code)
            self.assertEqual(errors.getvalue(), "")
            operations["invoke"].assert_called_once()
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "done")
            for role in entry.ROLES:
                self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
            state = self.workflow_state(loaded)
            self.assertEqual({key: result[key] for key in state}, state)
            self.assertEqual([item["stage"] for item in state["trace"]], STAGES)
            self.assertEqual(len(state["tasks"]), 1)
            task = state["tasks"][0]
            self.assertEqual(task["status"], "done")
            self.assertEqual(len(task["evidence"]), 1)
            evidence = task["evidence"][0]
            self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
            self.assertEqual(evidence["exit"], 0)
            self.assertIn("fixture worker", evidence["output_tail"])
            self.assertEqual(state["checks"], [True])
            self.assertEqual(state["deliveries"], [{"taskId": task["id"], "dispatchId": "fixture-01"}])
            self.assertEqual(state["followups"], [task["owner"]])
            operations["authorize"].assert_called_once_with("auto")
            operations["verify"].assert_called_once_with(task, evidence)
            for name in ("ticket", "assign", "execute", "deliver", "followup"):
                operations[name].assert_called_once_with(task) if name in ("deliver", "followup") else operations[name].assert_called_once()
            self.assertEqual(operations["record"].call_count, len(STAGES))


    def test_nonzero_integer_cli_return_is_forwarded_after_delivery_without_replay(self):
        self.assert_integer_cli_return_is_forwarded_after_delivery(7)

    def test_negative_integer_cli_return_is_forwarded_after_delivery_without_replay(self):
        self.assert_integer_cli_return_is_forwarded_after_delivery(-7)


    def test_native_done_cli_return_is_forwarded_after_delivery_without_replay(self):
        self.assert_integer_cli_return_is_forwarded_after_delivery(0, override_return=False)


    def assert_blocked_cli_return_is_preserved(self, return_code, override_return):
        original_load = entry._load_component
        loaded, operations = {}, {}

        def load(role, path):
            module = original_load(role, path)
            loaded[role] = module
            if role == "cli":
                invoke = module.invoke
                module.invoke = Mock(wraps=invoke)
                if override_return:
                    module.invoke.side_effect = lambda argv: (invoke(argv), return_code)[1]
                operations["invoke"] = module.invoke
            elif role == "core":
                for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                    operation = Mock(wraps=getattr(module, name))
                    setattr(module, name, operation)
                    operations[name] = operation
            elif role == "blackboard":
                module.record = Mock(wraps=module.record)
                operations["record"] = module.record
            elif role == "gate":
                module.verify = Mock(wraps=module.verify)
                operations["verify"] = module.verify
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules):
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        result_code = entry.main(self.arguments(
                            "--mode", "auto", "--worker-exit", "5"))
                    worker.assert_called_once()
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            self.assertEqual(type(result_code), int)
            self.assertEqual(result_code, return_code)
            self.assertEqual(errors.getvalue(), "")
            operations["invoke"].assert_called_once()
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "blocked")
            for role in entry.ROLES:
                self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
            state = self.workflow_state(loaded)
            self.assertEqual({key: result[key] for key in state}, state)
            self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:6])
            self.assertEqual(len(state["tasks"]), 1)
            task = state["tasks"][0]
            self.assertEqual(task["status"], "blocked")
            self.assertEqual(len(task["evidence"]), 1)
            evidence = task["evidence"][0]
            self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
            self.assertEqual(evidence["exit"], 5)
            self.assertIn("fixture worker", evidence["output_tail"])
            self.assertEqual(state["checks"], [False])
            self.assertEqual(state["deliveries"], [])
            self.assertEqual(state["followups"], [])
            operations["authorize"].assert_called_once_with("auto")
            operations["verify"].assert_called_once_with(task, evidence)
            for name in ("ticket", "assign", "execute"):
                operations[name].assert_called_once()
            for name in ("deliver", "followup"):
                operations[name].assert_not_called()
            self.assertEqual(operations["record"].call_count, len(STAGES) - 2)


    def test_nonzero_cli_return_is_forwarded_after_blocked_workflow_without_replay(self):
        self.assert_blocked_cli_return_is_preserved(7, override_return=True)

    def test_native_blocked_cli_return_is_forwarded_without_delivery(self):
        self.assert_blocked_cli_return_is_preserved(1, override_return=False)


    def test_non_integer_cli_return_after_blocked_workflow_preserves_failure(self):
        class IntegerSubclass(int):
            pass

        invalid_codes = (True, 1.0, None, "1", IntegerSubclass(1), IntegerSubclass(-7))
        original_load = entry._load_component
        for invalid_code in invalid_codes:
            with self.subTest(return_code=invalid_code), patch.dict(sys.modules):
                loaded, operations = {}, {}

                def load(role, path):
                    module = original_load(role, path)
                    loaded[role] = module
                    if role == "cli":
                        invoke = module.invoke
                        module.invoke = Mock(side_effect=lambda argv: (invoke(argv), invalid_code)[1])
                        operations["invoke"] = module.invoke
                    elif role == "core":
                        for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                            operation = Mock(wraps=getattr(module, name))
                            setattr(module, name, operation)
                            operations[name] = operation
                    elif role == "blackboard":
                        module.record = Mock(wraps=module.record)
                        operations["record"] = module.record
                    elif role == "gate":
                        module.verify = Mock(wraps=module.verify)
                        operations["verify"] = module.verify
                    return module

                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaisesRegex(TypeError,
                                    "CLI entrypoint must return an integer exit code"):
                                entry.main(self.arguments(
                                    "--mode", "auto", "--worker-exit", "5"))
                        worker.assert_called_once()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertEqual(errors.getvalue(), "")
                operations["invoke"].assert_called_once()
                result = json.loads(output.getvalue())
                self.assertEqual(result["status"], "blocked")
                for role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
                state = self.workflow_state(loaded)
                self.assertEqual({key: result[key] for key in state}, state)
                self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:6])
                self.assertEqual(len(state["tasks"]), 1)
                task = state["tasks"][0]
                self.assertEqual(task["status"], "blocked")
                self.assertEqual(len(task["evidence"]), 1)
                evidence = task["evidence"][0]
                self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
                self.assertEqual(evidence["exit"], 5)
                self.assertIn("fixture worker", evidence["output_tail"])
                self.assertEqual(state["checks"], [False])
                self.assertEqual(state["deliveries"], [])
                self.assertEqual(state["followups"], [])
                operations["authorize"].assert_called_once_with("auto")
                operations["verify"].assert_called_once_with(task, evidence)
                for name in ("ticket", "assign", "execute"):
                    operations[name].assert_called_once()
                for name in ("deliver", "followup"):
                    operations[name].assert_not_called()
                self.assertEqual(operations["record"].call_count, len(STAGES) - 2)


    def assert_integer_cli_return_after_observe(self, return_code, override_return=True):
        original_load = entry._load_component
        loaded, operations = {}, {}

        def load(role, path):
            module = original_load(role, path)
            loaded[role] = module
            if role == "cli":
                invoke = module.invoke
                module.invoke = Mock(wraps=invoke)
                if override_return:
                    module.invoke.side_effect = lambda argv: (invoke(argv), return_code)[1]
                operations["invoke"] = module.invoke
            elif role == "core":
                for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                    operation = Mock(wraps=getattr(module, name))
                    setattr(module, name, operation)
                    operations[name] = operation
            elif role == "blackboard":
                module.record = Mock(wraps=module.record)
                operations["record"] = module.record
            elif role == "gate":
                module.verify = Mock(wraps=module.verify)
                operations["verify"] = module.verify
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules):
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        result_code = entry.main(self.arguments())
                    worker.assert_not_called()
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            self.assertEqual(type(result_code), int)
            self.assertEqual(result_code, return_code)
            self.assertEqual(errors.getvalue(), "")
            operations["invoke"].assert_called_once()
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "would-accept")
            self.assertIsNone(result["worker"])
            for role in entry.ROLES:
                self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
            state = self.workflow_state(loaded)
            self.assertEqual({key: result[key] for key in state}, state)
            self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:2])
            self.assertEqual(state["tasks"], [])
            self.assertEqual(state["checks"], [])
            self.assertEqual(state["deliveries"], [])
            self.assertEqual(state["followups"], [])
            operations["authorize"].assert_called_once_with("observe")
            for name in ("ticket", "assign", "execute", "deliver", "followup", "verify"):
                operations[name].assert_not_called()
            self.assertEqual(operations["record"].call_count, 2)


    def test_nonzero_cli_return_is_forwarded_after_observe_without_execution(self):
        self.assert_integer_cli_return_after_observe(7)

    def test_zero_cli_return_is_forwarded_after_observe_without_execution(self):
        self.assert_integer_cli_return_after_observe(0)


    def test_native_observe_cli_return_is_forwarded_without_execution(self):
        self.assert_integer_cli_return_after_observe(0, override_return=False)


    def test_non_integer_cli_return_after_observe_preserves_assessment(self):
        class IntegerSubclass(int):
            pass

        invalid_codes = (True, 0.0, None, "0", IntegerSubclass(0))
        original_load = entry._load_component
        for invalid_code in invalid_codes:
            with self.subTest(return_code=invalid_code), patch.dict(sys.modules):
                loaded, operations = {}, {}

                def load(role, path):
                    module = original_load(role, path)
                    loaded[role] = module
                    if role == "cli":
                        invoke = module.invoke
                        module.invoke = Mock(side_effect=lambda argv: (invoke(argv), invalid_code)[1])
                        operations["invoke"] = module.invoke
                    elif role == "core":
                        for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                            operation = Mock(wraps=getattr(module, name))
                            setattr(module, name, operation)
                            operations[name] = operation
                    elif role == "blackboard":
                        module.record = Mock(wraps=module.record)
                        operations["record"] = module.record
                    elif role == "gate":
                        module.verify = Mock(wraps=module.verify)
                        operations["verify"] = module.verify
                    return module

                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component", side_effect=load) as loader:
                    with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaisesRegex(TypeError,
                                    "CLI entrypoint must return an integer exit code"):
                                entry.main(self.arguments())
                        worker.assert_not_called()
                    self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
                self.assertEqual(errors.getvalue(), "")
                operations["invoke"].assert_called_once()
                result = json.loads(output.getvalue())
                self.assertEqual(result["status"], "would-accept")
                self.assertIsNone(result["worker"])
                for role in entry.ROLES:
                    self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
                state = self.workflow_state(loaded)
                self.assertEqual({key: result[key] for key in state}, state)
                self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:2])
                self.assertEqual(state["tasks"], [])
                self.assertEqual(state["checks"], [])
                self.assertEqual(state["deliveries"], [])
                self.assertEqual(state["followups"], [])
                operations["authorize"].assert_called_once_with("observe")
                for name in ("ticket", "assign", "execute", "deliver", "followup", "verify"):
                    operations[name].assert_not_called()
                self.assertEqual(operations["record"].call_count, 2)


    def test_negative_cli_return_is_forwarded_after_observe_without_execution(self):
        original_load = entry._load_component
        loaded, operations = {}, {}

        def load(role, path):
            module = original_load(role, path)
            loaded[role] = module
            if role == "cli":
                invoke = module.invoke
                module.invoke = Mock(side_effect=lambda argv: (invoke(argv), -7)[1])
                operations["invoke"] = module.invoke
            elif role == "core":
                for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                    operation = Mock(wraps=getattr(module, name))
                    setattr(module, name, operation)
                    operations[name] = operation
            elif role == "blackboard":
                module.record = Mock(wraps=module.record)
                operations["record"] = module.record
            elif role == "gate":
                module.verify = Mock(wraps=module.verify)
                operations["verify"] = module.verify
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules):
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        result_code = entry.main(self.arguments())
                    worker.assert_not_called()
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            self.assertIs(type(result_code), int)
            self.assertEqual(result_code, -7)
            self.assertEqual(errors.getvalue(), "")
            operations["invoke"].assert_called_once()
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "would-accept")
            self.assertIsNone(result["worker"])
            state = self.workflow_state(loaded)
            self.assertEqual({key: result[key] for key in state}, state)
            self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:2])
            self.assertEqual(state["tasks"], [])
            self.assertEqual(state["checks"], [])
            self.assertEqual(state["deliveries"], [])
            self.assertEqual(state["followups"], [])
            operations["authorize"].assert_called_once_with("observe")
            for name in ("ticket", "assign", "execute", "deliver", "followup", "verify"):
                operations[name].assert_not_called()
            self.assertEqual(operations["record"].call_count, 2)


    def test_negative_cli_return_is_forwarded_after_blocked_workflow_without_replay(self):
        original_load = entry._load_component
        loaded, operations = {}, {}

        def load(role, path):
            module = original_load(role, path)
            loaded[role] = module
            if role == "cli":
                invoke = module.invoke
                module.invoke = Mock(side_effect=lambda argv: (invoke(argv), -7)[1])
                operations["invoke"] = module.invoke
            elif role == "core":
                for name in ("authorize", "ticket", "assign", "execute", "deliver", "followup"):
                    operation = Mock(wraps=getattr(module, name))
                    setattr(module, name, operation)
                    operations[name] = operation
            elif role == "blackboard":
                module.record = Mock(wraps=module.record)
                operations["record"] = module.record
            elif role == "gate":
                module.verify = Mock(wraps=module.verify)
                operations["verify"] = module.verify
            return module

        output, errors = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules):
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with patch.object(subprocess, "run", wraps=subprocess.run) as worker:
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        result_code = entry.main(self.arguments(
                            "--mode", "auto", "--worker-exit", "5"))
                    worker.assert_called_once()
                self.assertEqual([call.args[0] for call in loader.call_args_list], list(entry.ROLES))
            self.assertIs(type(result_code), int)
            self.assertEqual(result_code, -7)
            self.assertEqual(errors.getvalue(), "")
            operations["invoke"].assert_called_once()
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "blocked")
            for role in entry.ROLES:
                self.assertIs(sys.modules[f"package._component_{role}"], loaded[role], role)
            state = self.workflow_state(loaded)
            self.assertEqual({key: result[key] for key in state}, state)
            self.assertEqual([item["stage"] for item in state["trace"]], STAGES[:6])
            self.assertEqual(len(state["tasks"]), 1)
            task = state["tasks"][0]
            self.assertEqual(task["status"], "blocked")
            self.assertEqual(len(task["evidence"]), 1)
            evidence = task["evidence"][0]
            self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
            self.assertEqual(evidence["exit"], 5)
            self.assertIn("fixture worker", evidence["output_tail"])
            self.assertEqual(state["checks"], [False])
            self.assertEqual(state["deliveries"], [])
            self.assertEqual(state["followups"], [])
            operations["authorize"].assert_called_once_with("auto")
            operations["verify"].assert_called_once_with(task, evidence)
            for name in ("ticket", "assign", "execute"):
                operations[name].assert_called_once()
            for name in ("deliver", "followup"):
                operations[name].assert_not_called()
            self.assertEqual(operations["record"].call_count, len(STAGES) - 2)


    def test_module_process_observe_returns_zero_without_worker_execution(self):
        completed = subprocess.run(
            [sys.executable, "-m", "package", *self.arguments()],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, "")
        result = json.loads(completed.stdout)
        self.assertEqual(result["status"], "would-accept")
        self.assertIsNone(result["worker"])
        self.assertEqual([item["stage"] for item in result["trace"]], STAGES[:2])
        self.assertEqual(result["tasks"], [])
        self.assertEqual(result["checks"], [])
        self.assertEqual(result["deliveries"], [])
        self.assertEqual(result["followups"], [])


    def test_module_process_blocked_exit_preserves_failure_report(self):
        completed = subprocess.run(
            [sys.executable, "-m", "package",
             *self.arguments("--mode", "auto", "--worker-exit", "5")],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertEqual(completed.stderr, "")
        result = json.loads(completed.stdout)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual([item["stage"] for item in result["trace"]], STAGES[:6])
        self.assertEqual(len(result["tasks"]), 1)
        task = result["tasks"][0]
        self.assertEqual(task["status"], "blocked")
        self.assertEqual(len(task["evidence"]), 1)
        evidence = task["evidence"][0]
        self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
        self.assertEqual(evidence["exit"], 5)
        self.assertIn("fixture worker", evidence["output_tail"])
        self.assertEqual(result["checks"], [False])
        self.assertEqual(result["deliveries"], [])
        self.assertEqual(result["followups"], [])


    def test_module_process_success_exit_matches_delivery_report(self):
        completed = subprocess.run(
            [sys.executable, "-m", "package",
             *self.arguments("--mode", "auto")],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, "")
        result = json.loads(completed.stdout)
        self.assertEqual(result["status"], "done")
        self.assertEqual([item["stage"] for item in result["trace"]], STAGES)
        self.assertEqual(len(result["tasks"]), 1)
        task = result["tasks"][0]
        self.assertEqual(task["status"], "done")
        self.assertEqual(len(task["evidence"]), 1)
        evidence = task["evidence"][0]
        self.assertEqual(evidence["cmd"], task["acceptance"][0]["cmd"])
        self.assertEqual(evidence["exit"], 0)
        self.assertIn("fixture worker", evidence["output_tail"])
        self.assertEqual(result["checks"], [True])
        self.assertEqual(result["deliveries"], [{
            "taskId": task["id"], "dispatchId": "fixture-01"}])
        self.assertEqual(result["followups"], [task["owner"]])


    def test_module_process_invalid_component_argument_stops_before_report(self):
        completed = subprocess.run(
            [sys.executable, "-m", "package",
             *self.arguments("--mode", "invalid")],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertIn("argument --mode: invalid choice", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


    def test_module_process_missing_component_stops_in_main_parser(self):
        args = self.arguments()
        core_flag = args.index("--core")
        del args[core_flag:core_flag + 2]
        completed = subprocess.run(
            [sys.executable, "-m", "package", *args],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertIn("the following arguments are required: --core", completed.stderr)
        self.assertNotIn("--mode", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


    def test_module_process_missing_entrypoint_stops_in_main_parser(self):
        args = self.arguments()
        entrypoint_flag = args.index("--entrypoint")
        del args[entrypoint_flag:entrypoint_flag + 2]
        completed = subprocess.run(
            [sys.executable, "-m", "package", *args],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertIn("the following arguments are required: --entrypoint", completed.stderr)
        self.assertNotIn("--mode", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


    def test_module_process_noncallable_entrypoint_stops_before_cli(self):
        args = self.arguments()
        args[args.index("--entrypoint") + 1] = "missing"
        completed = subprocess.run(
            [sys.executable, "-m", "package", *args],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertIn("CLI entrypoint is not callable: missing", completed.stderr)
        self.assertNotIn('"status"', completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


    def test_module_process_private_entrypoint_name_is_rejected(self):
        args = self.arguments()
        args[args.index("--entrypoint") + 1] = "_private"
        completed = subprocess.run(
            [sys.executable, "-m", "package", *args],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertIn("entrypoint must name a public CLI callable", completed.stderr)
        self.assertNotIn("CLI entrypoint is not callable", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


    def test_module_process_non_identifier_entrypoint_name_is_rejected(self):
        args = self.arguments()
        args[args.index("--entrypoint") + 1] = "run-now"
        completed = subprocess.run(
            [sys.executable, "-m", "package", *args],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertIn("entrypoint must name a public CLI callable", completed.stderr)
        self.assertNotIn("CLI entrypoint is not callable", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


    def test_module_process_missing_component_file_is_rejected_before_import(self):
        args = self.arguments()
        args[args.index("--core") + 1] = "tests/fixtures/workflow/missing.py"
        completed = subprocess.run(
            [sys.executable, "-m", "package", *args],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertEqual(
            completed.stderr.splitlines()[-1],
            "modou: error: core component is not an existing .py file")
        self.assertNotIn("--mode", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


    def test_module_process_parent_component_path_is_rejected_without_access(self):
        args = self.arguments()
        args[args.index("--core") + 1] = "../outside.py"
        completed = subprocess.run(
            [sys.executable, "-m", "package", *args],
            capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, "")
        self.assertIn("usage:", completed.stderr)
        self.assertEqual(
            completed.stderr.splitlines()[-1],
            "modou: error: core component must be inside the project")
        self.assertNotIn("--mode", completed.stderr)
        self.assertNotIn("Traceback", completed.stderr)


if __name__ == "__main__":
    unittest.main()
