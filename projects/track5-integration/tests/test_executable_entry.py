import builtins
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

from package import __main__ as entry


class ExecutableEntryTests(unittest.TestCase):
    fixture = "tests/fixtures/entry_component.py"

    def arguments(self):
        return [arg for role in entry.ROLES for arg in (f"--{role}", self.fixture)] + [
            "--entrypoint", "invoke"]

    def run_entry(self, args):
        return subprocess.run([sys.executable, "-B", "-m", "package", *args],
                              cwd=entry.PROJECT_ROOT, text=True, capture_output=True,
                              timeout=10)

    def test_executable_loads_local_components_and_preserves_exit_code(self):
        argv = ["assess", "--mode", "observe", "literal;$(no-shell)"]
        result = self.run_entry(self.arguments() + ["--", *argv])
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), argv)
        self.assertEqual(result.stderr, "")

    def test_nul_component_paths_are_rejected_without_loading(self):
        registrations = {
            f"package._component_{role}": (
                None if role == "cli" else types.ModuleType(role))
            for role in entry.ROLES
        }
        for role in entry.ROLES:
            with self.subTest(role=role), patch.dict(sys.modules, registrations):
                args = self.arguments()
                args[args.index(f"--{role}") + 1] = "tests/fixtures/\x00component.py"
                output, errors = io.StringIO(), io.StringIO()
                with patch.object(entry, "_load_component") as load:
                    with patch.object(entry, "_invoke_cli") as invoke:
                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                            with self.assertRaises(SystemExit) as raised:
                                entry.main(args)
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue().splitlines()[-1],
                                 f"modou: error: {role} component path cannot be resolved")
                load.assert_not_called()
                invoke.assert_not_called()
                for name, previous in registrations.items():
                    self.assertIs(sys.modules[name], previous)

    def test_executable_supports_empty_worker_arguments(self):
        result = self.run_entry(self.arguments())
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), [])

    def test_executable_accepts_absolute_project_component_paths(self):
        args = self.arguments()
        for role in entry.ROLES:
            args[args.index(f"--{role}") + 1] = str(entry.PROJECT_ROOT / self.fixture)
        argv = ["assess", "--mode", "observe", "absolute-path"]
        result = self.run_entry(args + ["--", *argv])
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), argv)
        self.assertEqual(result.stderr, "")

    def test_executable_accepts_explicit_current_directory_component_paths(self):
        args = self.arguments()
        for role in entry.ROLES:
            args[args.index(f"--{role}") + 1] = f"./{self.fixture}"
        argv = ["assess", "--mode", "observe", "dot-relative-path"]
        result = self.run_entry(args + ["--", *argv])
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), argv)
        self.assertEqual(result.stderr, "")

    def test_executable_accepts_mixed_local_component_path_forms(self):
        args = self.arguments()
        forms = {
            "core": self.fixture,
            "cli": f"./{self.fixture}",
            "blackboard": str(entry.PROJECT_ROOT / self.fixture),
            "gate": self.fixture,
        }
        for role, path in forms.items():
            args[args.index(f"--{role}") + 1] = path
        argv = ["assess", "--mode", "observe", "mixed-path-forms"]
        result = self.run_entry(args + ["--", *argv])
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), argv)
        self.assertEqual(result.stderr, "")

    def test_executable_accepts_project_local_component_symlinks(self):
        args = self.arguments()
        link = "tests/fixtures/entry_component_link.py"
        for role in entry.ROLES:
            args[args.index(f"--{role}") + 1] = link
        argv = ["assess", "--mode", "observe", "symlink-path"]
        result = self.run_entry(args + ["--", *argv])
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), argv)
        self.assertEqual(result.stderr, "")

    def test_executable_accepts_chained_project_local_component_symlinks(self):
        args = self.arguments()
        link = "tests/fixtures/entry_component_chain.py"
        for role in entry.ROLES:
            args[args.index(f"--{role}") + 1] = link
        argv = ["assess", "--mode", "observe", "symlink-chain"]
        result = self.run_entry(args + ["--", *argv])
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), argv)
        self.assertEqual(result.stderr, "")

    def test_local_component_symlinks_to_directories_are_rejected_before_import(self):
        link = "tests/fixtures/entry_component_directory_link.py"
        normalized_errors = []
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = link
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                normalized_errors.append(result.stderr.replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"))
                directory_args = self.arguments()
                for component_role in entry.ROLES:
                    directory_args[directory_args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                directory_args[directory_args.index(f"--{role}") + 1] = "tests"
                directory_result = self.run_entry(directory_args)
                self.assertEqual(directory_result.returncode, 2)
                self.assertEqual(directory_result.stdout, "")
                self.assertEqual(
                    directory_result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", directory_result.stderr)
                self.assertNotIn("Traceback", directory_result.stderr)
                self.assertEqual(
                    directory_result.stderr.replace(
                        f"modou: error: {role} component is not an existing .py file",
                        "modou: error: <role> component is not an existing .py file"),
                    normalized_errors[-1])
                for root_path in (".", "./"):
                    root_args = self.arguments()
                    for component_role in entry.ROLES:
                        root_args[root_args.index(f"--{component_role}") + 1] = (
                            "tests/fixtures/failing_component.py")
                    root_args[root_args.index(f"--{role}") + 1] = root_path
                    root_result = self.run_entry(root_args)
                    self.assertEqual(root_result.returncode, 2)
                    self.assertEqual(root_result.stdout, "")
                    self.assertEqual(
                        root_result.stderr.splitlines()[-1],
                        f"modou: error: {role} component is not an existing .py file")
                    self.assertNotIn("fixture component import failed", root_result.stderr)
                    self.assertNotIn("Traceback", root_result.stderr)
                    self.assertEqual(
                        root_result.stderr.replace(
                            f"modou: error: {role} component is not an existing .py file",
                            "modou: error: <role> component is not an existing .py file"),
                        normalized_errors[-1])
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))

    def test_project_local_py_symlink_to_non_python_file_is_rejected_before_import(self):
        link = "tests/fixtures/entry_component_nonpython_link.py"
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = link
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                file_args = self.arguments()
                for component_role in entry.ROLES:
                    file_args[file_args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                file_args[file_args.index(f"--{role}") + 1] = "PROGRESS.md"
                file_result = self.run_entry(file_args)
                self.assertEqual(file_result.returncode, 2)
                self.assertEqual(file_result.stdout, "")
                self.assertEqual(
                    file_result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", file_result.stderr)
                self.assertNotIn("Traceback", file_result.stderr)
                self.assertEqual(
                    result.stderr.replace(
                        f"modou: error: {role} component is not an existing .py file",
                        "modou: error: <role> component is not an existing .py file"),
                    file_result.stderr.replace(
                        f"modou: error: {role} component is not an existing .py file",
                        "modou: error: <role> component is not an existing .py file"))

    def test_broken_local_component_symlinks_are_rejected_before_import(self):
        link = "tests/fixtures/entry_component_broken_link.py"
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = link
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_broken_local_symlink_chains_are_rejected_before_import(self):
        link = "tests/fixtures/entry_component_broken_chain.py"
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = link
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_cyclic_local_component_symlinks_are_rejected_before_import(self):
        link = "tests/fixtures/entry_component_loop_a.py"
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = link
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component path cannot be resolved")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_help_does_not_require_components(self):
        result = self.run_entry(["--help"])
        self.assertEqual(result.returncode, 0)
        self.assertIn("--entrypoint", result.stdout)

    def test_missing_component_options_report_configuration_error(self):
        result = self.run_entry([])
        self.assertEqual(result.returncode, 2)
        for role in entry.ROLES:
            self.assertIn(f"--{role}", result.stderr)

    def test_all_paths_are_validated_before_any_component_executes(self):
        invalid = ("tests/fixtures/missing.py", "PROGRESS.md", "tests",
                   "../outside.py", str(Path(entry.PROJECT_ROOT.anchor) / "outside.py"))
        for path in invalid:
            args = self.arguments()
            args[args.index("--gate") + 1] = path
            with self.subTest(path=path), patch.object(entry, "_load_component") as load:
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                    entry.main(args)
                self.assertEqual(raised.exception.code, 2)
                load.assert_not_called()


    def test_invalid_entrypoint_names_are_rejected_before_component_loading(self):
        for name in ("", "_private", "__dict__", "cli.invoke", "two words", "2main", "invoke\n"):
            args = self.arguments()
            args[args.index("--entrypoint") + 1] = name
            with self.subTest(name=name), patch.object(entry, "_load_component") as load:
                with patch.object(entry, "_invoke_cli") as dispatch:
                    errors = io.StringIO()
                    with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                        entry.main(args)
                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn("entrypoint must name a public CLI callable", errors.getvalue())
                    load.assert_not_called()
                    dispatch.assert_not_called()

    def test_invalid_name_precedes_failing_import_in_executable(self):
        args = self.arguments()
        for role in entry.ROLES:
            args[args.index(f"--{role}") + 1] = "tests/fixtures/failing_component.py"
        args[args.index("--entrypoint") + 1] = "_private"
        result = self.run_entry(args)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("entrypoint must name a public CLI callable", result.stderr)
        self.assertNotIn("fixture component import failed", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


    def test_missing_or_non_callable_entry_reports_configuration_error(self):
        for name in ("missing", "json"):
            with self.subTest(name=name):
                args = self.arguments()
                args[args.index("--entrypoint") + 1] = name
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"CLI entrypoint is not callable: {name}", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_normalized_local_path_with_parent_segment_is_rejected_before_import(self):
        args = self.arguments()
        args[args.index("--core") + 1] = "tests/../tests/fixtures/failing_component.py"
        result = self.run_entry(args)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr.splitlines()[-1],
            "modou: error: core component must be inside the project")
        self.assertNotIn("fixture component import failed", result.stderr)
        self.assertNotIn("--mode", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_local_parent_segment_paths_in_remaining_roles_are_rejected(self):
        for role in entry.ROLES[1:]:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = (
                    "tests/../tests/fixtures/failing_component.py")
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component must be inside the project")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_absolute_external_component_path_is_rejected_before_import(self):
        args = self.arguments()
        for role in entry.ROLES:
            args[args.index(f"--{role}") + 1] = "tests/fixtures/failing_component.py"
        args[args.index("--core") + 1] = str(Path(entry.PROJECT_ROOT.anchor) / "outside.py")
        result = self.run_entry(args)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr.splitlines()[-1],
            "modou: error: core component must be inside the project")
        self.assertNotIn("fixture component import failed", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_absolute_external_component_paths_in_remaining_roles_are_rejected(self):
        for role in entry.ROLES[1:]:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = str(
                    Path(entry.PROJECT_ROOT.anchor) / "outside.py")
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component must be inside the project")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_relative_external_component_paths_in_remaining_roles_are_rejected(self):
        for role in entry.ROLES[1:]:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = "../outside.py"
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component must be inside the project")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_resolved_external_component_target_is_rejected_without_stat(self):
        args = self.arguments()
        errors = io.StringIO()
        with patch.object(Path, "resolve", return_value=Path("/outside/core.py")):
            with patch.object(Path, "is_file") as is_file:
                with patch.object(entry, "_load_component") as load:
                    with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                        entry.main(args)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("core component must be inside the project", errors.getvalue())
        is_file.assert_not_called()
        load.assert_not_called()

    def test_resolved_external_target_preserves_component_registrations(self):
        names = [f"package._component_{role}" for role in entry.ROLES]
        registrations = {name: (None if index == 1 else types.ModuleType(name))
                         for index, name in enumerate(names)}
        local = entry.PROJECT_ROOT / self.fixture
        external = Path("/outside/component.py")
        for failed_index, role in enumerate(entry.ROLES):
            with self.subTest(role=role), patch.dict(sys.modules, registrations):
                before = {name: sys.modules[name] for name in names}
                resolutions = [local] * failed_index + [external]
                errors = io.StringIO()
                output = io.StringIO()
                with patch.object(Path, "resolve", side_effect=resolutions):
                    with patch.object(Path, "is_file") as is_file:
                        with patch.object(entry, "_load_component") as load:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                                entry.main(self.arguments())
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue().splitlines()[-1],
                                 f"modou: error: {role} component must be inside the project")
                self.assertEqual(is_file.call_count, failed_index)
                for name in names:
                    self.assertIs(sys.modules[name], before[name])
                load.assert_not_called()

    def test_resolved_non_python_suffixes_reject_before_stat_and_loading(self):
        names = [f"package._component_{role}" for role in entry.ROLES]
        registrations = {name: (None if index == 1 else types.ModuleType(name))
                         for index, name in enumerate(names)}
        local_inputs = {role: f"tests/fixtures/{role}_component.py"
                        for role in entry.ROLES}
        local_resolved = {role: entry.PROJECT_ROOT / path
                          for role, path in local_inputs.items()}
        non_python_by_suffix = {
            suffix: {role: entry.PROJECT_ROOT / f"{role}_component{suffix}"
                     for role in entry.ROLES}
            for suffix in (".PY", ".py.txt", ".", "")}
        non_python_by_suffix["hidden-no-suffix"] = {
            role: entry.PROJECT_ROOT / f".{role}_component"
            for role in entry.ROLES}
        self.assertEqual(len(set(local_inputs.values())), len(entry.ROLES))
        self.assertEqual(len(set(local_resolved.values())), len(entry.ROLES))
        expected_path_suffix = {".PY": ".PY", ".py.txt": ".txt", ".": "", "": ""}
        expected_path_suffix["hidden-no-suffix"] = ""
        for suffix, expected in expected_path_suffix.items():
            for role in entry.ROLES:
                self.assertEqual(non_python_by_suffix[suffix][role].suffix, expected)
        for role in entry.ROLES:
            self.assertTrue(non_python_by_suffix["hidden-no-suffix"][role].name.startswith("."))
        for role in entry.ROLES:
            self.assertNotEqual(non_python_by_suffix["."][role],
                                non_python_by_suffix[""][role])
        normalized_errors = []
        hidden_normalized_errors = []
        hidden_usage_headers = []
        hidden_middle_errors = []
        hidden_error_endings = []
        extensionless_errors = {}
        extensionless_status = {}
        extensionless_probes = {}
        extensionless_registrations = {}
        extensionless_effects = {}
        extensionless_registration_ids = {}
        extensionless_privacy = {}
        extensionless_raw_lines = {}
        extensionless_line_counts = {}
        extensionless_boundaries = {}
        extensionless_blank_lines = {}
        for suffix, targets_by_role in non_python_by_suffix.items():
            for failed_index, role in enumerate(entry.ROLES):
                with self.subTest(suffix=suffix, role=role), patch.dict(sys.modules, registrations):
                    before = {name: sys.modules[name] for name in names}
                    resolutions = [local_resolved[item]
                                   for item in entry.ROLES[:failed_index]] + [
                                       targets_by_role[role]]
                    errors = io.StringIO()
                    output = io.StringIO()
                    args = self.arguments()
                    for component_role, path in local_inputs.items():
                        args[args.index(f"--{component_role}") + 1] = path
                    with patch.object(Path, "resolve", autospec=True,
                                      side_effect=resolutions) as resolve:
                        with patch.object(Path, "is_file", autospec=True, return_value=True) as is_file:
                            with patch.object(Path, "open") as path_open:
                                with patch.object(builtins, "open") as builtin_open:
                                    with patch.object(entry, "_load_component") as load:
                                        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                                            entry.main(args)
                    self.assertEqual(raised.exception.code, 2)
                    self.assertEqual(output.getvalue(), "")
                    if suffix == "":
                        extensionless_status[role] = (
                            raised.exception.code, output.getvalue())
                    elif suffix == "hidden-no-suffix":
                        self.assertEqual(
                            (raised.exception.code, output.getvalue()),
                            extensionless_status[role],
                            "hidden and ordinary extensionless status must match",
                        )
                    self.assertEqual(errors.getvalue().splitlines()[-1],
                                     f"modou: error: {role} component is not an existing .py file")
                    raw_error_line = errors.getvalue().splitlines()[-1]
                    error_line_count = len(errors.getvalue().splitlines())
                    error_boundaries = (errors.getvalue()[:1], errors.getvalue()[-1:])
                    blank_line_positions = tuple(
                        index for index, line in enumerate(errors.getvalue().splitlines())
                        if not line)
                    if suffix == "":
                        extensionless_blank_lines[role] = blank_line_positions
                    elif suffix == "hidden-no-suffix":
                        self.assertEqual(
                            blank_line_positions,
                            extensionless_blank_lines[role],
                            "hidden and ordinary extensionless blank-line structure must match",
                        )
                    if suffix == "":
                        extensionless_raw_lines[role] = raw_error_line
                        extensionless_line_counts[role] = error_line_count
                        extensionless_boundaries[role] = error_boundaries
                    elif suffix == "hidden-no-suffix":
                        self.assertEqual(
                            raw_error_line,
                            extensionless_raw_lines[role],
                            "hidden and ordinary extensionless role diagnostics must match",
                        )
                        self.assertEqual(
                            error_line_count,
                            extensionless_line_counts[role],
                            "hidden and ordinary extensionless stderr line counts must match",
                        )
                        self.assertEqual(
                            error_boundaries,
                            extensionless_boundaries[role],
                            "hidden and ordinary extensionless stderr boundaries must match",
                        )
                    if suffix == "hidden-no-suffix":
                        self.assertEqual(
                            errors.getvalue().splitlines()[-1],
                            f"modou: error: {role} component is not an existing .py file",
                            "hidden extensionless rejection must retain the exact role error line",
                        )
                    self.assertNotIn(str(targets_by_role[role]),
                                     errors.getvalue())
                    if suffix in ("", "hidden-no-suffix"):
                        self.assertFalse(
                            str(targets_by_role[role]) in errors.getvalue(),
                            "extensionless target path must stay out of diagnostics",
                        )
                        self.assertNotIn(
                            "Traceback", errors.getvalue(),
                            "extensionless rejection must not emit a traceback",
                        )
                        self.assertNotIn(
                            "fixture component import failed", errors.getvalue(),
                            "extensionless rejection must not import a failing fixture",
                        )
                    if suffix == "":
                        extensionless_errors[role] = errors.getvalue()
                        extensionless_privacy[role] = str(targets_by_role[role]) not in errors.getvalue()
                    elif suffix == "hidden-no-suffix":
                        self.assertEqual(
                            errors.getvalue(),
                            extensionless_errors[role],
                            "hidden and ordinary extensionless diagnostics must match",
                        )
                        self.assertEqual(
                            str(targets_by_role[role]) not in errors.getvalue(),
                            extensionless_privacy[role],
                            "hidden and ordinary extensionless diagnostics must preserve path privacy",
                        )
                    normalized_errors.append(errors.getvalue().replace(
                        f"{role} component", "<role> component"))
                    if suffix == "hidden-no-suffix":
                        hidden_normalized_errors.append(errors.getvalue().replace(
                            f"{role} component", "<role> component"))
                        hidden_lines = errors.getvalue().splitlines()
                        hidden_usage_headers.append(hidden_lines[0])
                        hidden_middle_errors.append(tuple(hidden_lines[1:-1]))
                        hidden_error_endings.append(errors.getvalue()[-1:])
                    self.assertEqual(resolve.call_count, failed_index + 1)
                    self.assertEqual(
                        [call.args[0] for call in resolve.call_args_list],
                        [entry.PROJECT_ROOT / local_inputs[item]
                         for item in entry.ROLES[:failed_index]] +
                        [entry.PROJECT_ROOT / local_inputs[role]])
                    self.assertNotIn(
                        targets_by_role[role],
                        [call.args[0] for call in resolve.call_args_list])
                    if suffix == "hidden-no-suffix":
                        self.assertNotIn(
                            targets_by_role[role],
                            [call.args[0] for call in resolve.call_args_list],
                            "hidden extensionless target must not be reused as a resolve input",
                        )
                        self.assertNotIn(
                            str(targets_by_role[role]),
                            errors.getvalue(),
                            "hidden extensionless target must not leak into diagnostics",
                        )
                    self.assertEqual(resolve.call_args_list[-1].args[0],
                                     entry.PROJECT_ROOT / local_inputs[role])
                    self.assertEqual(
                        [call.args[0] for call in is_file.call_args_list],
                        [local_resolved[item]
                         for item in entry.ROLES[:failed_index]])
                    self.assertEqual(is_file.call_count, failed_index)
                    self.assertNotIn(
                        targets_by_role[role],
                        [call.args[0] for call in is_file.call_args_list])
                    self.assertEqual(
                        [(resolve_call.args[0], file_call.args[0])
                         for resolve_call, file_call in zip(
                             resolve.call_args_list, is_file.call_args_list)],
                        [(entry.PROJECT_ROOT / local_inputs[item],
                          local_resolved[item])
                         for item in entry.ROLES[:failed_index]])
                    if suffix == "hidden-no-suffix":
                        self.assertEqual(
                            [(resolve_call.args[0], file_call.args[0])
                             for resolve_call, file_call in zip(
                                 resolve.call_args_list, is_file.call_args_list)],
                            [(entry.PROJECT_ROOT / local_inputs[item],
                              local_resolved[item])
                             for item in entry.ROLES[:failed_index]],
                            "hidden extensionless rejection must preserve prior role slot binding",
                        )
                        self.assertEqual(
                            is_file.call_args_list[failed_index:],
                            [],
                            "hidden extensionless rejection must stop file checks at the failed role",
                        )
                    probe_sequence = (
                        tuple(call.args[0] for call in resolve.call_args_list),
                        tuple(call.args[0] for call in is_file.call_args_list),
                    )
                    if suffix == "":
                        extensionless_probes[role] = probe_sequence
                    elif suffix == "hidden-no-suffix":
                        self.assertEqual(
                            probe_sequence,
                            extensionless_probes[role],
                            "hidden and ordinary extensionless probe sequences must match",
                        )
                    for name in names:
                        self.assertIs(sys.modules[name], before[name])
                    self.assertIs(sys.modules[f"package._component_{role}"],
                                  before[f"package._component_{role}"])
                    if suffix == "hidden-no-suffix":
                        self.assertEqual(
                            tuple(sys.modules[name] for name in names),
                            tuple(before[name] for name in names),
                            "hidden extensionless rejection must preserve all component registrations",
                        )
                    registration_state = tuple(sys.modules[name] for name in names)
                    registration_identity = tuple(id(sys.modules[name]) for name in names)
                    if suffix == "":
                        extensionless_registrations[role] = registration_state
                        extensionless_registration_ids[role] = registration_identity
                    elif suffix == "hidden-no-suffix":
                        self.assertEqual(
                            registration_state,
                            extensionless_registrations[role],
                            "hidden and ordinary extensionless registrations must match",
                        )
                        self.assertEqual(
                            registration_identity,
                            extensionless_registration_ids[role],
                            "hidden and ordinary extensionless registration identities must match",
                        )
                    load.assert_not_called()
                    if suffix == "hidden-no-suffix":
                        self.assertEqual(
                            load.call_args_list,
                            [],
                            "hidden extensionless rejection must keep component loading untouched",
                        )
                    path_open.assert_not_called()
                    builtin_open.assert_not_called()
                    if suffix == "hidden-no-suffix":
                        self.assertEqual(
                            path_open.call_args_list,
                            [],
                            "hidden extensionless rejection must not open the target path",
                        )
                        self.assertEqual(
                            builtin_open.call_args_list,
                            [],
                            "hidden extensionless rejection must not invoke builtins.open",
                        )
                    effect_calls = (
                        tuple(load.call_args_list),
                        tuple(path_open.call_args_list),
                        tuple(builtin_open.call_args_list),
                    )
                    if suffix in ("", "hidden-no-suffix"):
                        self.assertEqual(
                            effect_calls,
                            ((), (), ()),
                            "extensionless rejection must keep loader and read calls empty",
                        )
                    if suffix == "":
                        extensionless_effects[role] = effect_calls
                    elif suffix == "hidden-no-suffix":
                        self.assertEqual(
                            effect_calls,
                            extensionless_effects[role],
                            "hidden and ordinary extensionless loader/read calls must match",
                        )
        self.assertEqual(len(set(hidden_normalized_errors)), 1)
        self.assertEqual(len(set(hidden_usage_headers)), 1)
        self.assertEqual(len(set(hidden_middle_errors)), 1)
        self.assertEqual(len(set(hidden_error_endings)), 1)
        self.assertEqual(len(set(normalized_errors)), 1)

    def test_project_local_resolved_path_is_used_for_check_and_loading(self):
        resolved = entry.PROJECT_ROOT / (
            "tests/fixtures/../fixtures/.entry_component.py")
        component_input = "tests/fixtures/.entry_component.py"
        components = type("Components", (), {"cli": object()})()
        command = object()
        args = self.arguments()
        for role in entry.ROLES:
            args[args.index(f"--{role}") + 1] = component_input
        with patch.object(Path, "resolve", autospec=True,
                          return_value=resolved) as resolve:
            with patch.object(Path, "is_file", autospec=True, return_value=True) as is_file:
                with patch.object(entry, "_load_component", side_effect=lambda role, path: object()) as load:
                    with patch.object(entry, "assemble", return_value=components):
                        with patch.object(entry, "_resolve_cli_entrypoint", return_value=command):
                            with patch.object(entry, "_invoke_cli", return_value=0) as invoke:
                                result = entry.main(args)
        self.assertTrue(resolved.is_relative_to(entry.PROJECT_ROOT))
        self.assertIn("..", resolved.parts)
        self.assertEqual(resolved.name, ".entry_component.py")
        self.assertEqual(resolved.suffix, ".py")
        self.assertEqual(result, 0)
        self.assertEqual(resolve.call_count, len(entry.ROLES))
        self.assertEqual([call.args[0] for call in resolve.call_args_list],
                         [entry.PROJECT_ROOT / component_input] * len(entry.ROLES))
        self.assertEqual([call.args[0] for call in is_file.call_args_list],
                         [resolved] * len(entry.ROLES))
        self.assertEqual([(call.args[0], call.args[1]) for call in load.call_args_list],
                         [(role, resolved) for role in entry.ROLES])
        invoke.assert_called_once_with(command, [])

    def test_component_resolution_oserror_precedes_loading_for_every_role(self):
        resolved = entry.PROJECT_ROOT / self.fixture
        for failed_index, role in enumerate(entry.ROLES):
            with self.subTest(role=role):
                errors = io.StringIO()
                output = io.StringIO()
                outcomes = [resolved] * failed_index + [OSError("filesystem error")]
                with patch.object(Path, "resolve", side_effect=outcomes):
                    with patch.object(Path, "is_file", return_value=True) as is_file:
                        with patch.object(entry, "_load_component") as load:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                                entry.main(self.arguments())
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue().splitlines()[-1],
                                 f"modou: error: {role} component path cannot be resolved")
                self.assertEqual(is_file.call_count, failed_index)
                load.assert_not_called()

    def test_component_file_check_oserror_precedes_loading_for_every_role(self):
        normalized_errors = []
        for failed_index, role in enumerate(entry.ROLES):
            with self.subTest(role=role):
                role_paths = {component_role: f"tests/fixtures/{component_role}.py"
                              for component_role in entry.ROLES}
                args = self.arguments()
                for component_role, path in role_paths.items():
                    args[args.index(f"--{component_role}") + 1] = path
                errors = io.StringIO()
                output = io.StringIO()
                outcomes = [True] * failed_index + [OSError("stat failed")]
                resolve_inputs = []
                def resolve_path(path, strict=False):
                    resolve_inputs.append(path)
                    return entry.PROJECT_ROOT / path
                with patch.object(Path, "resolve", autospec=True, side_effect=resolve_path) as resolve:
                    with patch.object(Path, "is_file", autospec=True, side_effect=outcomes) as is_file:
                        with patch.object(entry, "_load_component") as load:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                                entry.main(args)
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue().splitlines()[-1],
                                 f"modou: error: {role} component file cannot be checked")
                self.assertNotIn("Traceback", errors.getvalue())
                self.assertNotIn("fixture component import failed", errors.getvalue())
                normalized_errors.append(errors.getvalue().replace(
                    f"modou: error: {role} component file cannot be checked",
                    "modou: error: <role> component file cannot be checked"))
                self.assertEqual(resolve.call_count, failed_index + 1)
                expected_roles = entry.ROLES[:failed_index + 1]
                self.assertEqual(resolve_inputs,
                                 [entry.PROJECT_ROOT / role_paths[item]
                                  for item in expected_roles])
                self.assertEqual(is_file.call_count, failed_index + 1)
                self.assertEqual([call.args[0] for call in is_file.call_args_list],
                                 [entry.PROJECT_ROOT / role_paths[item]
                                  for item in expected_roles])
                load.assert_not_called()
        self.assertTrue(normalized_errors)
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))

    def test_late_path_preflight_failure_preserves_component_registrations(self):
        names = [f"package._component_{role}" for role in entry.ROLES]
        registrations = {name: (None if index == 1 else object())
                         for index, name in enumerate(names)}
        resolved = entry.PROJECT_ROOT / self.fixture
        for failed_index, role in enumerate(entry.ROLES):
            with self.subTest(role=role), patch.dict(sys.modules, registrations):
                before = {name: sys.modules[name] for name in names}
                outcomes = [True] * failed_index + [OSError("stat failed")]
                with patch.object(Path, "resolve", side_effect=[resolved] * len(entry.ROLES)):
                    with patch.object(Path, "is_file", side_effect=outcomes):
                        with patch.object(entry, "_load_component") as load:
                            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                                entry.main(self.arguments())
                for name in names:
                    self.assertIs(sys.modules[name], before[name])
                load.assert_not_called()

    def test_non_file_path_preflight_failure_preserves_component_registrations(self):
        names = [f"package._component_{role}" for role in entry.ROLES]
        registrations = {name: (None if index == 1 else object())
                         for index, name in enumerate(names)}
        normalized_errors = []
        for failed_index, role in enumerate(entry.ROLES):
            with self.subTest(role=role), patch.dict(sys.modules, registrations):
                before = {name: sys.modules[name] for name in names}
                role_paths = {component_role: f"tests/fixtures/{component_role}.py"
                              for component_role in entry.ROLES}
                args = self.arguments()
                for component_role, path in role_paths.items():
                    args[args.index(f"--{component_role}") + 1] = path
                outcomes = [True] * failed_index + [False]
                errors = io.StringIO()
                output = io.StringIO()
                resolve_inputs = []
                def resolve_path(path, strict=False):
                    resolve_inputs.append(path)
                    return entry.PROJECT_ROOT / path
                with patch.object(Path, "resolve", autospec=True, side_effect=resolve_path) as resolve:
                    with patch.object(Path, "is_file", autospec=True, side_effect=outcomes) as is_file:
                        with patch.object(entry, "_load_component") as load:
                            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                                entry.main(args)
                self.assertEqual(raised.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertEqual(errors.getvalue().splitlines()[-1],
                                 f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("Traceback", errors.getvalue())
                self.assertNotIn("fixture component import failed", errors.getvalue())
                normalized_errors.append(errors.getvalue().replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"))
                self.assertEqual(resolve.call_count, failed_index + 1)
                expected_roles = entry.ROLES[:failed_index + 1]
                expected_paths = [entry.PROJECT_ROOT / role_paths[item]
                                  for item in expected_roles]
                self.assertEqual(resolve_inputs, expected_paths)
                self.assertEqual(is_file.call_count, failed_index + 1)
                self.assertEqual([call.args[0] for call in is_file.call_args_list],
                                 expected_paths)
                for name in names:
                    self.assertIs(sys.modules[name], before[name])
                load.assert_not_called()
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))
        for index, role in enumerate(entry.ROLES):
            with self.subTest(source="missing-file-process", role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = "tests/fixtures/missing.py"
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(result.stderr.replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"),
                    normalized_errors[index])
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_resolution_errors_preserve_component_registrations_for_every_role(self):
        names = [f"package._component_{role}" for role in entry.ROLES]
        registrations = {name: (None if index == 1 else object())
                         for index, name in enumerate(names)}
        resolved = entry.PROJECT_ROOT / self.fixture
        cycle_errors = {}
        for role in entry.ROLES:
            with self.subTest(source="real-cycle", role=role):
                args = self.arguments()
                args[args.index(f"--{role}") + 1] = (
                    "tests/fixtures/entry_component_loop_a.py")
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                cycle_errors[role] = result.stderr
        for error_type in (OSError, RuntimeError):
            for failed_index, role in enumerate(entry.ROLES):
                with self.subTest(error=error_type.__name__, role=role):
                    with patch.dict(sys.modules, registrations):
                        before = {name: sys.modules[name] for name in names}
                        outcomes = [resolved] * failed_index + [error_type("resolve failed")]
                        errors = io.StringIO()
                        output = io.StringIO()
                        with patch.object(Path, "resolve", side_effect=outcomes):
                            with patch.object(Path, "is_file", return_value=True) as is_file:
                                with patch.object(entry, "_load_component") as load:
                                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                                        entry.main(self.arguments())
                        self.assertEqual(raised.exception.code, 2)
                        self.assertEqual(output.getvalue(), "")
                        self.assertEqual(errors.getvalue().splitlines()[-1],
                                         f"modou: error: {role} component path cannot be resolved")
                        self.assertEqual(errors.getvalue(), cycle_errors[role])
                        self.assertEqual(is_file.call_count, failed_index)
                        for name in names:
                            self.assertIs(sys.modules[name], before[name])
                        load.assert_not_called()

    def test_all_component_paths_are_preflighted_before_first_load(self):
        events = []
        resolved = entry.PROJECT_ROOT / self.fixture

        def check_file(*args):
            events.append("validate")
            return True

        def load_component(role, path):
            events.append(f"load:{role}")
            return object()

        components = type("Components", (), {"cli": object()})()
        with patch.object(Path, "resolve", side_effect=[resolved] * len(entry.ROLES)) as resolve:
            with patch.object(Path, "is_file", side_effect=check_file) as is_file:
                with patch.object(entry, "_load_component", side_effect=load_component) as load:
                    with patch.object(entry, "assemble", return_value=components):
                        with patch.object(entry, "_resolve_cli_entrypoint", return_value=object()):
                            with patch.object(entry, "_invoke_cli", return_value=0) as invoke:
                                result = entry.main(self.arguments())
        expected = ["validate"] * len(entry.ROLES) + [
            f"load:{role}" for role in entry.ROLES]
        self.assertEqual(result, 0)
        self.assertEqual(events, expected)
        self.assertEqual(resolve.call_count, len(entry.ROLES))
        self.assertEqual(is_file.call_count, len(entry.ROLES))
        self.assertEqual(load.call_count, len(entry.ROLES))
        invoke.assert_called_once()

    def test_last_component_validation_failure_keeps_all_components_unloaded(self):
        events = []
        resolved = entry.PROJECT_ROOT / self.fixture

        def resolve(*args):
            events.append(f"resolve:{len(events)}")
            return resolved

        def check_file(*args):
            events.append("file-check")
            return len([event for event in events if event == "file-check"]) < len(entry.ROLES)

        errors = io.StringIO()
        with patch.object(Path, "resolve", side_effect=resolve):
            with patch.object(Path, "is_file", side_effect=check_file):
                with patch.object(entry, "_load_component") as load:
                    with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                        entry.main(self.arguments())
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("gate component is not an existing .py file", errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())
        self.assertEqual(events.count("file-check"), len(entry.ROLES))
        self.assertEqual(sum(event.startswith("resolve:") for event in events),
                         len(entry.ROLES))
        load.assert_not_called()

    def test_local_non_python_files_and_directories_are_rejected_before_import(self):
        normalized_errors = []
        for role in entry.ROLES:
            for path in ("PROGRESS.md", "tests"):
                with self.subTest(role=role, path=path):
                    args = self.arguments()
                    for component_role in entry.ROLES:
                        args[args.index(f"--{component_role}") + 1] = (
                            "tests/fixtures/failing_component.py")
                    args[args.index(f"--{role}") + 1] = path
                    result = self.run_entry(args)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(
                        result.stderr.splitlines()[-1],
                        f"modou: error: {role} component is not an existing .py file")
                    self.assertNotIn("fixture component import failed", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    normalized_errors.append(result.stderr.replace(
                        f"modou: error: {role} component is not an existing .py file",
                        "modou: error: <role> component is not an existing .py file"))
        self.assertEqual(normalized_errors, [normalized_errors[0]] * (2 * len(entry.ROLES)))

    def test_local_missing_python_component_paths_are_rejected_before_import(self):
        normalized_errors = []
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = "tests/fixtures/missing.py"
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                normalized_errors.append(result.stderr.replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"))
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))


    def test_empty_component_paths_are_rejected_before_import(self):
        normalized_errors = []
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = ""
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                normalized_errors.append(result.stderr.replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"))
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))

    def test_whitespace_component_paths_are_rejected_before_import(self):
        normalized_errors = []
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = " 	 "
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                normalized_errors.append(result.stderr.replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"))
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))

    def test_project_root_directory_component_paths_are_rejected_before_import(self):
        normalized_errors = []
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = "."
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                normalized_errors.append(result.stderr.replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"))
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))

    def test_project_root_trailing_separator_component_paths_are_rejected(self):
        normalized_errors = []
        for role in entry.ROLES:
            with self.subTest(role=role):
                args = self.arguments()
                for component_role in entry.ROLES:
                    args[args.index(f"--{component_role}") + 1] = (
                        "tests/fixtures/failing_component.py")
                args[args.index(f"--{role}") + 1] = "./"
                result = self.run_entry(args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1],
                    f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn("fixture component import failed", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                normalized_errors.append(result.stderr.replace(
                    f"modou: error: {role} component is not an existing .py file",
                    "modou: error: <role> component is not an existing .py file"))
        self.assertEqual(normalized_errors, [normalized_errors[0]] * len(entry.ROLES))

    def test_project_root_spellings_share_rejection_stderr(self):
        for role in entry.ROLES:
            with self.subTest(role=role):
                normalized_errors = []
                for path in (".", "./"):
                    args = self.arguments()
                    for component_role in entry.ROLES:
                        args[args.index(f"--{component_role}") + 1] = (
                            "tests/fixtures/failing_component.py")
                    args[args.index(f"--{role}") + 1] = path
                    result = self.run_entry(args)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(
                        result.stderr.splitlines()[-1],
                        f"modou: error: {role} component is not an existing .py file")
                    self.assertNotIn("fixture component import failed", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    normalized_errors.append(result.stderr.replace(
                        f"modou: error: {role} component is not an existing .py file",
                        "modou: error: <role> component is not an existing .py file"))
                self.assertEqual(normalized_errors[0], normalized_errors[1])


if __name__ == "__main__":
    unittest.main()
