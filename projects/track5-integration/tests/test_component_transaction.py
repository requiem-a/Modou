import contextlib
import io
import importlib.machinery
import sys
import types
import unittest
from unittest.mock import Mock, patch

from package import __main__ as entry


ABSENT = object()


class ComponentTransactionTests(unittest.TestCase):
    def arguments(self, failing_role=None):
        args = []
        for role in entry.ROLES:
            fixture = "failing_component.py" if role == failing_role else "entry_component.py"
            args.extend((f"--{role}", f"tests/fixtures/{fixture}"))
        return args + ["--entrypoint", "invoke", "--", "assess"]

    def seed(self, kind):
        baseline = {}
        for index, role in enumerate(entry.ROLES):
            state = index % 3 if kind == "mixed" else kind
            value = (ABSENT if state == 0 else None if state == 1
                     else types.ModuleType(f"previous_{role}"))
            name = f"package._component_{role}"
            baseline[name] = value
            if value is ABSENT:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = value
        return baseline

    def assert_restored(self, baseline):
        for name, previous in baseline.items():
            self.assertIs(sys.modules.get(name, ABSENT), previous, name)

    def test_success_keeps_all_loaded_registrations_and_dispatches_once(self):
        with patch.dict(sys.modules):
            self.seed("mixed")
            with patch.object(entry, "_invoke_cli", return_value=7) as dispatch:
                self.assertEqual(entry.main(self.arguments()), 7)
            dispatch.assert_called_once()
            command, args = dispatch.call_args.args
            self.assertEqual(args, ["assess"])
            self.assertIs(command, sys.modules["package._component_cli"].invoke)
            for role in entry.ROLES:
                self.assertEqual(sys.modules[f"package._component_{role}"].__file__,
                                 str(entry.PROJECT_ROOT / "tests/fixtures/entry_component.py"))

    def test_nul_preflight_failure_can_be_corrected_without_implicit_retry(self):
        original_load = entry._load_component
        for role in entry.ROLES:
            with self.subTest(role=role), patch.dict(sys.modules):
                baseline = self.seed("mixed")
                args = self.arguments()
                args[args.index(f"--{role}") + 1] = "tests/fixtures/\x00component.py"
                errors = io.StringIO()
                output = io.StringIO()
                loaded = {}

                def record_load(component_role, path):
                    module = original_load(component_role, path)
                    loaded[component_role] = module
                    return module

                with (
                    patch.object(entry, "_invoke_cli", wraps=entry._invoke_cli) as dispatch,
                    patch.object(entry, "_load_component", wraps=record_load) as load,
                ):
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                        entry.main(args)
                    self.assertEqual(raised.exception.code, 2)
                    dispatch.assert_not_called()
                    load.assert_not_called()
                    self.assertIn(f"{role} component path cannot be resolved", errors.getvalue())
                    self.assert_restored(baseline)

                    args[args.index(f"--{role}") + 1] = "tests/fixtures/entry_component.py"
                    with contextlib.redirect_stdout(output):
                        self.assertEqual(entry.main(args), 7)
                    dispatch.assert_called_once()
                    self.assertEqual(output.getvalue(), '["assess"]\n')
                    self.assertEqual(dispatch.call_args.args[1], ["assess"])
                    self.assertEqual(
                        [call.args for call in load.call_args_list],
                        [(component_role, entry.PROJECT_ROOT / "tests/fixtures/entry_component.py")
                         for component_role in entry.ROLES],
                    )
                    for component_role in entry.ROLES:
                        self.assertIs(sys.modules[f"package._component_{component_role}"],
                                      loaded[component_role])
                    self.assertIs(dispatch.call_args.args[0], loaded["cli"].invoke)

    def test_import_failure_at_each_role_restores_all_previous_states(self):
        for failed_index, role in enumerate(entry.ROLES):
            for kind in (0, 1, 2, "mixed"):
                with self.subTest(role=role, state=kind), patch.dict(sys.modules):
                    baseline = self.seed(kind)
                    with patch.object(entry, "_invoke_cli") as dispatch:
                        with patch.object(entry, "_load_component",
                                          wraps=entry._load_component) as load:
                            with self.assertRaisesRegex(RuntimeError, "fixture component import failed"):
                                entry.main(self.arguments(role))
                            self.assertEqual([call.args[0] for call in load.call_args_list],
                                             list(entry.ROLES[:failed_index + 1]))
                        dispatch.assert_not_called()
                    self.assert_restored(baseline)

    def test_interrupts_restore_batch_and_propagate_original_exception(self):
        original_execute = importlib.machinery.SourceFileLoader.exec_module
        for failure in (SystemExit(9), KeyboardInterrupt()):
            with self.subTest(failure=type(failure).__name__), patch.dict(sys.modules):
                baseline = self.seed("mixed")
                executed = []

                def execute(loader, module):
                    if module.__name__.startswith("package._component_"):
                        executed.append(module.__name__)
                    if module.__name__ == "package._component_blackboard":
                        raise failure
                    return original_execute(loader, module)

                with patch.object(importlib.machinery.SourceFileLoader, "exec_module", execute):
                    with patch.object(entry, "_invoke_cli") as dispatch:
                        with self.assertRaises(type(failure)) as raised:
                            entry.main(self.arguments())
                        self.assertIs(raised.exception, failure)
                        dispatch.assert_not_called()
                self.assertEqual(executed, [f"package._component_{role}"
                                            for role in entry.ROLES[:3]])
                self.assert_restored(baseline)

    def test_worker_failure_preserves_successful_imports_without_retry(self):
        failure = RuntimeError("worker failed after imports")
        with patch.dict(sys.modules):
            self.seed("mixed")
            with patch.object(entry, "_invoke_cli", side_effect=failure) as dispatch:
                with self.assertRaises(RuntimeError) as raised:
                    entry.main(self.arguments())
                self.assertIs(raised.exception, failure)
                dispatch.assert_called_once()
            command = dispatch.call_args.args[0]
            self.assertIs(command, sys.modules["package._component_cli"].invoke)
            for role in entry.ROLES:
                self.assertEqual(sys.modules[f"package._component_{role}"].__file__,
                                 str(entry.PROJECT_ROOT / "tests/fixtures/entry_component.py"))


    def test_invalid_callable_restores_batch_without_dispatch(self):
        for name in ("missing", "json"):
            for kind in (0, 1, 2, "mixed"):
                with self.subTest(name=name, state=kind), patch.dict(sys.modules):
                    baseline = self.seed(kind)
                    args = self.arguments()
                    args[args.index("--entrypoint") + 1] = name
                    errors = io.StringIO()
                    with patch.object(entry, "_invoke_cli") as dispatch:
                        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                            entry.main(args)
                        dispatch.assert_not_called()
                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn(f"CLI entrypoint is not callable: {name}", errors.getvalue())
                    self.assert_restored(baseline)

    def test_worker_value_error_is_not_reclassified_or_retried(self):
        failure = ValueError("CLI entrypoint is not callable: invoke")
        command = Mock(side_effect=failure)
        original_load = entry._load_component
        loaded = {}

        def load(role, path):
            module = original_load(role, path)
            loaded[role] = module
            if role == "cli":
                module.invoke = command
            return module

        with patch.dict(sys.modules):
            self.seed("mixed")
            errors = io.StringIO()
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with contextlib.redirect_stderr(errors), self.assertRaises(ValueError) as raised:
                    entry.main(self.arguments())
                self.assertEqual(loader.call_count, 4)
            self.assertIs(raised.exception, failure)
            command.assert_called_once_with(["assess"])
            self.assertEqual(errors.getvalue(), "")
            for role, module in loaded.items():
                self.assertIs(sys.modules[f"package._component_{role}"], module)

    def test_import_value_error_preserves_original_error_and_restores_batch(self):
        failure = ValueError("component import failed")
        original_load = entry._load_component

        def load(role, path):
            if role == "cli":
                raise failure
            return original_load(role, path)

        with patch.dict(sys.modules):
            baseline = self.seed("mixed")
            errors = io.StringIO()
            with patch.object(entry, "_load_component", side_effect=load) as loader:
                with contextlib.redirect_stderr(errors), self.assertRaises(ValueError) as raised:
                    entry.main(self.arguments())
                self.assertEqual(loader.call_count, 2)
            self.assertIs(raised.exception, failure)
            self.assertEqual(errors.getvalue(), "")
            self.assert_restored(baseline)


if __name__ == "__main__":
    unittest.main()
