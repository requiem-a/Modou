"""Exercise the copied package without importing the source package."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ROLES = ("core", "cli", "blackboard", "gate")
STAGES = ["trigger", "assess", "ticket", "dispatch", "execute", "verify", "deliver", "followup"]


class CopiedDistributionTests(unittest.TestCase):
    def test_copied_package_runs_workflow_with_its_own_project_boundary(self):
        self.assert_copied_workflow(".distribution-copy-", "components", "")

    def test_copied_package_supports_spaces_and_unicode_in_component_paths(self):
        self.assert_copied_workflow(".distribution-copy-墨斗 空格-", "组件 目录", " 组件")

    def test_copied_package_help_and_missing_arguments_without_components(self):
        copied_root = self.copy_package(".distribution-bootstrap-")
        for arguments in (["--help"], []):
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    [sys.executable, "-E", "-s", "-B", "-m", "package", *arguments],
                    cwd=copied_root, capture_output=True, text=True, timeout=10)
                if arguments:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, "")
                    self.assertIn("usage: modou", result.stdout)
                    for option in (*ROLES, "entrypoint"):
                        self.assertIn(f"--{option}", result.stdout)
                else:
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(
                        result.stderr.splitlines()[-1],
                        "modou: error: the following arguments are required: "
                        "--core, --cli, --blackboard, --gate, --entrypoint")
                    self.assertNotIn("Traceback", result.stderr)

    def test_copied_package_reports_missing_component_file_with_complete_options(self):
        copied_root = self.copy_package(".distribution-bootstrap-")
        arguments = [item for role in ROLES
                     for item in (f"--{role}", f"components/{role}.py")]
        arguments += ["--entrypoint", "invoke", "--", "--mode", "auto"]
        command = [sys.executable, "-E", "-s", "-B", "-m", "package", *arguments]
        result = subprocess.run(
            command,
            cwd=copied_root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.splitlines()[-1],
                         "modou: error: core component is not an existing .py file")
        self.assertNotIn("Traceback", result.stderr)

        (copied_root / "components").mkdir()
        import_marker = copied_root / "components/core-imported.txt"
        for index, role in enumerate(ROLES):
            source = (PROJECT_ROOT / "tests/fixtures/workflow" / f"{role}.py").read_bytes()
            if role == "core":
                source += (
                    b"\nfrom pathlib import Path\n"
                    b"Path(__file__).with_name('core-imported.txt').write_text("
                    b"'core imported', encoding='utf-8')\n")
            (copied_root / "components" / f"{role}.py").write_bytes(source)
            if index < len(ROLES) - 1:
                with self.subTest(missing_role=ROLES[index + 1]):
                    partial = subprocess.run(
                        command, cwd=copied_root, capture_output=True, text=True, timeout=10)
                    self.assertEqual(partial.returncode, 2)
                    self.assertEqual(partial.stdout, "")
                    self.assertEqual(
                        partial.stderr.splitlines()[-1],
                        f"modou: error: {ROLES[index + 1]} component is not an existing .py file")
                    self.assertNotIn("Traceback", partial.stderr)
                    self.assertFalse(import_marker.exists(), "partial components were imported")
        recovered = subprocess.run(
            command, cwd=copied_root, capture_output=True, text=True, timeout=10)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(recovered.stderr, "")
        self.assertEqual(import_marker.read_text(encoding="utf-8"), "core imported")
        report = json.loads(recovered.stdout)
        self.assertEqual(report["status"], "done")
        self.assertEqual([event["stage"] for event in report["trace"]], STAGES)
        self.assertEqual(report["checks"], [True])
        self.assertEqual(len(report["tasks"]), 1)
        task = report["tasks"][0]
        self.assertEqual(task["status"], "done")
        self.assertEqual(task["evidence"], [{
            "cmd": task["acceptance"][0]["cmd"], "exit": 0,
            "output_tail": "fixture worker\n"}])
        self.assertEqual(report["deliveries"], [{
            "taskId": task["id"], "dispatchId": "fixture-01"}])
        self.assertEqual(report["worker"], task["owner"])
        self.assertEqual(report["followups"], [task["owner"]])

    def copy_package(self, root_prefix):
        # Retain this project-local directory; no test artifacts are deleted.
        copied_root = Path(tempfile.mkdtemp(prefix=root_prefix, dir=PROJECT_ROOT))
        (copied_root / "package").mkdir()
        for name in ("__init__.py", "__main__.py", "agentspec.py"):
            (copied_root / "package" / name).write_bytes(
                (PROJECT_ROOT / "package" / name).read_bytes())
        return copied_root

    def assert_copied_workflow(self, root_prefix, component_directory, component_suffix):
        copied_root = self.copy_package(root_prefix)
        (copied_root / component_directory).mkdir()
        component_paths = {
            role: Path(component_directory) / f"{role}{component_suffix}.py" for role in ROLES}
        for role in ROLES:
            (copied_root / component_paths[role]).write_bytes(
                (PROJECT_ROOT / "tests/fixtures/workflow" / f"{role}.py").read_bytes())

        runtime_marker = copied_root / "worker-runtime.json"
        runtime_probe = (
            "import json, os, sys; from pathlib import Path; "
            "Path('worker-runtime.json').write_text(json.dumps({"
            "'cwd': os.getcwd(), 'executable': sys.executable"
            "}), encoding='utf-8'); \n"
            "with Path('worker-starts.log').open('a', encoding='utf-8') as probe:\n"
            "    probe.write('started\\n')\n")
        with (copied_root / component_paths["core"]).open("a", encoding="utf-8") as core:
            core.write(
                "\n_original_ticket = ticket\n"
                "def ticket(command):\n"
                f"    command[2] = {runtime_probe!r} + command[2]\n"
                "    return _original_ticket(command)\n")

        invocation_marker = copied_root / component_directory / "cli-invoked.txt"
        argv_marker = copied_root / component_directory / "cli-argv.json"
        with (copied_root / component_paths["cli"]).open("a", encoding="utf-8") as cli:
            cli.write(
                "\nfrom pathlib import Path\n"
                "noncallable_entrypoint = 7\n"
                "_original_invoke = invoke\n"
                "def invoke(argv):\n"
                "    Path(__file__).with_name('cli-invoked.txt').write_text("
                "'invoked', encoding='utf-8')\n"
                "    Path(__file__).with_name('cli-argv.json').write_text("
                "json.dumps(argv, ensure_ascii=False), encoding='utf-8')\n"
                "    return _original_invoke(argv)\n")
        stage_marker = copied_root / component_directory / "workflow-started.txt"
        with (copied_root / component_paths["blackboard"]).open("a", encoding="utf-8") as board:
            board.write(
                "\nfrom pathlib import Path\n"
                "_original_record = record\n"
                "def record(stage, task=None):\n"
                "    Path(__file__).with_name('workflow-started.txt').write_text("
                "stage, encoding='utf-8')\n"
                "    return _original_record(stage, task)\n")

        args = [item for role in ROLES
                for item in (f"--{role}", str(component_paths[role]))]
        args += ["--entrypoint", "invoke"]

        nested_directory = "运行 子目录"
        (copied_root / nested_directory / component_directory).mkdir(parents=True)
        for role in ROLES:
            shadow_path = copied_root / nested_directory / component_paths[role]
            shadow_path.write_text(
                f"raise RuntimeError('cwd shadow {role} imported')\n", encoding="utf-8")

        def run(*arguments, switch_cwd=False):
            launch = ["-m", "package"]
            if switch_cwd:
                launch = ["-c", "import os, sys; from package.__main__ import main; "
                          f"os.chdir({nested_directory!r}); raise SystemExit(main(sys.argv[1:]))"]
            return subprocess.run(
                [sys.executable, "-E", "-s", "-B", *launch, *arguments],
                cwd=copied_root, capture_output=True, text=True, timeout=10)

        for entrypoint in ("missing_entrypoint", "noncallable_entrypoint"):
            with self.subTest(entrypoint=entrypoint):
                invalid_args = args.copy()
                invalid_args[invalid_args.index("--entrypoint") + 1] = entrypoint
                rejected = run(*invalid_args, "--", "--mode", "auto")
                self.assertEqual(rejected.returncode, 2)
                self.assertEqual(rejected.stdout, "")
                self.assertEqual(
                    rejected.stderr.splitlines()[-1],
                    f"modou: error: CLI entrypoint is not callable: {entrypoint}")
                self.assertNotIn("Traceback", rejected.stderr)
                self.assertFalse(invocation_marker.exists(), "workflow CLI was invoked")

        entry_help = run(*args, "--help")
        self.assertEqual(entry_help.returncode, 0, entry_help.stderr)
        self.assertEqual(entry_help.stderr, "")
        self.assertIn("usage: modou", entry_help.stdout)
        self.assertIn("--entrypoint", entry_help.stdout)
        self.assertNotIn("--worker-exit", entry_help.stdout)
        self.assertFalse(invocation_marker.exists(), "entry help invoked the component CLI")
        self.assertFalse(stage_marker.exists())

        for help_args in (["--help"], ["--mode", "auto", "--help"]):
            with self.subTest(component_help=help_args):
                component_help = run(*args, "--", *help_args)
                self.assertEqual(component_help.returncode, 0, component_help.stderr)
                self.assertEqual(component_help.stderr, "")
                self.assertIn("--mode {observe,auto}", component_help.stdout)
                self.assertIn("--worker-exit {0,5}", component_help.stdout)
                self.assertNotIn("--entrypoint", component_help.stdout)
                self.assertNotIn('"status"', component_help.stdout)
                self.assertEqual(invocation_marker.read_text(encoding="utf-8"), "invoked")
                self.assertFalse(stage_marker.exists(), "component help started a workflow")

        invalid_mode = run(*args, "--", "--mode", "invalid")
        self.assertEqual(invalid_mode.returncode, 2)
        self.assertEqual(invalid_mode.stdout, "")
        self.assertIn("usage:", invalid_mode.stderr)
        self.assertIn("argument --mode: invalid choice: 'invalid'", invalid_mode.stderr)
        self.assertNotIn("Traceback", invalid_mode.stderr)
        self.assertFalse(stage_marker.exists(), "invalid mode started a workflow")

        for option in (*ROLES, "entrypoint"):
            with self.subTest(forwarded_option=option):
                value = ("_invoke" if option == "entrypoint" else
                         str(Path(component_directory) / "未选择 组件.py"))
                forwarded = ["--mode", "auto", f"--{option}", value]
                rejected = run(*args, "--", *forwarded)
                self.assertEqual(rejected.returncode, 2)
                self.assertEqual(rejected.stdout, "")
                self.assertIn(f"unrecognized arguments: --{option} {value}", rejected.stderr)
                self.assertNotIn("Traceback", rejected.stderr)
                self.assertEqual(json.loads(argv_marker.read_text(encoding="utf-8")),
                                 forwarded)
                self.assertFalse(stage_marker.exists(), "forwarded option started a workflow")

        for role in ROLES:
            with self.subTest(shadow_control=role):
                shadow_args = args.copy()
                shadow_args[shadow_args.index(f"--{role}") + 1] = str(
                    Path(nested_directory) / component_paths[role])
                control = run(*shadow_args, "--", "--mode", "auto", switch_cwd=True)
                self.assertEqual(control.returncode, 1)
                self.assertEqual(control.stdout, "")
                self.assertIn(f"RuntimeError: cwd shadow {role} imported", control.stderr)

        mode_cases = [(switch_cwd, mode_args) for switch_cwd in (False, True)
                      for mode_args in ([], ["--", "--mode", "auto"])]
        for switch_cwd, mode_args in mode_cases:
            with self.subTest(mode_args=mode_args, switch_cwd=switch_cwd):
                expected_cwd = copied_root / nested_directory if switch_cwd else copied_root
                active_runtime_marker = expected_cwd / runtime_marker.name
                result = run(*args, *mode_args, switch_cwd=switch_cwd)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                self.assertEqual(invocation_marker.read_text(encoding="utf-8"), "invoked")
                self.assertEqual(json.loads(argv_marker.read_text(encoding="utf-8")),
                                 mode_args[1:] if mode_args else [])
                self.assertEqual(stage_marker.read_text(encoding="utf-8"),
                                 "followup" if mode_args else "assess")
                report = json.loads(result.stdout)
                if mode_args:
                    self.assertEqual(json.loads(active_runtime_marker.read_text(encoding="utf-8")), {
                        "cwd": str(expected_cwd), "executable": sys.executable})
                    self.assertEqual(report["status"], "done")
                    self.assertEqual([event["stage"] for event in report["trace"]], STAGES)
                    self.assertEqual(report["checks"], [True])
                    self.assertEqual(len(report["tasks"]), 1)
                    task = report["tasks"][0]
                    self.assertEqual(task["status"], "done")
                    self.assertEqual(task["evidence"][0]["exit"], 0)
                    self.assertIn("fixture worker", task["evidence"][0]["output_tail"])
                    self.assertEqual(report["deliveries"], [{
                        "taskId": task["id"], "dispatchId": "fixture-01"}])
                    self.assertEqual(report["followups"], [task["owner"]])
                else:
                    self.assertFalse(active_runtime_marker.exists(), "observe started a worker")
                    self.assertEqual(report["status"], "would-accept")
                    self.assertEqual([event["stage"] for event in report["trace"]], STAGES[:2])
                    for key in ("tasks", "checks", "deliveries", "followups"):
                        self.assertEqual(report[key], [], key)

        for switch_cwd in (False, True):
            with self.subTest(worker_exit=5, switch_cwd=switch_cwd):
                expected_cwd = copied_root / nested_directory if switch_cwd else copied_root
                active_runtime_marker = expected_cwd / runtime_marker.name
                worker_starts = expected_cwd / "worker-starts.log"
                inactive_cwd = copied_root if switch_cwd else copied_root / nested_directory
                inactive_observations = {
                    inactive_cwd / name: (inactive_cwd / name).read_bytes()
                    for name in (runtime_marker.name, worker_starts.name)}
                previous_starts = worker_starts.read_bytes()
                active_runtime_marker.write_text("awaiting failed worker\n", encoding="utf-8")
                failed_args = ["--mode", "auto", "--worker-exit", "5"]
                failed = run(*args, "--", *failed_args, switch_cwd=switch_cwd)
                self.assertEqual(failed.returncode, 1, failed.stderr)
                self.assertEqual(failed.stderr, "")
                self.assertEqual(json.loads(active_runtime_marker.read_text(encoding="utf-8")), {
                    "cwd": str(expected_cwd), "executable": sys.executable})
                self.assertEqual(worker_starts.read_bytes(), previous_starts + b"started\n")
                self.assertEqual(json.loads(argv_marker.read_text(encoding="utf-8")), failed_args)
                self.assertEqual(stage_marker.read_text(encoding="utf-8"), "verify")
                report = json.loads(failed.stdout)
                self.assertEqual(report["status"], "blocked")
                self.assertEqual([event["stage"] for event in report["trace"]], STAGES[:6])
                self.assertEqual(report["checks"], [False])
                self.assertEqual(len(report["tasks"]), 1)
                task = report["tasks"][0]
                self.assertEqual(task["status"], "blocked")
                self.assertEqual(task["acceptance"][0]["expect_exit"], 0)
                self.assertEqual(task["evidence"], [{
                    "cmd": task["acceptance"][0]["cmd"], "exit": 5,
                    "output_tail": "fixture worker\n"}])
                self.assertEqual(report["worker"], task["owner"])
                self.assertEqual(report["deliveries"], [])
                self.assertEqual(report["followups"], [])
                for marker, snapshot in inactive_observations.items():
                    self.assertEqual(marker.read_bytes(), snapshot,
                                     f"failed auto changed inactive cwd: {marker.name}")

                runtime_snapshot = active_runtime_marker.read_bytes()
                starts_snapshot = worker_starts.read_bytes()
                observe_args = ["--mode", "observe", "--worker-exit", "5"]
                observed_after_failure = run(*args, "--", *observe_args, switch_cwd=switch_cwd)
                self.assertEqual(observed_after_failure.returncode, 0, observed_after_failure.stderr)
                self.assertEqual(observed_after_failure.stderr, "")
                self.assertEqual(json.loads(argv_marker.read_text(encoding="utf-8")), observe_args)
                self.assertEqual(stage_marker.read_text(encoding="utf-8"), "assess")
                observed_report = json.loads(observed_after_failure.stdout)
                self.assertEqual(observed_report["status"], "would-accept")
                self.assertEqual([event["stage"] for event in observed_report["trace"]], STAGES[:2])
                for key in ("tasks", "checks", "deliveries", "followups"):
                    self.assertEqual(observed_report[key], [], key)
                self.assertEqual(active_runtime_marker.read_bytes(), runtime_snapshot)
                self.assertEqual(worker_starts.read_bytes(), starts_snapshot)
                for marker, snapshot in inactive_observations.items():
                    self.assertEqual(marker.read_bytes(), snapshot,
                                     f"observe changed inactive cwd: {marker.name}")

                retry_args = failed_args.copy()
                retry_args[-1] = "0"
                active_runtime_marker.write_text("awaiting corrected worker\n", encoding="utf-8")
                retried_after_observe = run(*args, "--", *retry_args, switch_cwd=switch_cwd)
                self.assertEqual(retried_after_observe.returncode, 0, retried_after_observe.stderr)
                self.assertEqual(retried_after_observe.stderr, "")
                self.assertEqual(json.loads(argv_marker.read_text(encoding="utf-8")), retry_args)
                self.assertEqual(stage_marker.read_text(encoding="utf-8"), "followup")
                self.assertEqual(worker_starts.read_bytes(), starts_snapshot + b"started\n")
                self.assertEqual(json.loads(active_runtime_marker.read_text(encoding="utf-8")), {
                    "cwd": str(expected_cwd), "executable": sys.executable})
                retried_report = json.loads(retried_after_observe.stdout)
                self.assertEqual(retried_report["status"], "done")
                self.assertEqual([event["stage"] for event in retried_report["trace"]], STAGES)
                self.assertEqual(retried_report["checks"], [True])
                self.assertEqual(len(retried_report["tasks"]), 1)
                retried_task = retried_report["tasks"][0]
                self.assertEqual(retried_task["status"], "done")
                self.assertEqual(retried_task["acceptance"][0]["expect_exit"], 0)
                self.assertNotEqual(retried_task["acceptance"][0]["cmd"], task["acceptance"][0]["cmd"])
                self.assertEqual(retried_task["evidence"], [{
                    "cmd": retried_task["acceptance"][0]["cmd"], "exit": 0,
                    "output_tail": "fixture worker\n"}])
                self.assertEqual(retried_report["worker"], retried_task["owner"])
                self.assertEqual(retried_report["deliveries"], [{
                    "taskId": retried_task["id"], "dispatchId": "fixture-01"}])
                self.assertEqual(retried_report["followups"], [retried_task["owner"]])
                for marker, snapshot in inactive_observations.items():
                    self.assertEqual(marker.read_bytes(), snapshot,
                                     f"corrected auto changed inactive cwd: {marker.name}")

        guard_path = Path(component_directory) / "preflight guard.py"
        guard_message = "copied preflight guard imported"
        (copied_root / guard_path).write_text(
            f"raise RuntimeError({guard_message!r})\n", encoding="utf-8")
        guard_args = args.copy()
        for role in ROLES:
            guard_args[guard_args.index(f"--{role}") + 1] = str(guard_path)
        control = run(*guard_args)
        self.assertEqual(control.returncode, 1)
        self.assertIn(f"RuntimeError: {guard_message}", control.stderr)

        for role in ROLES:
            with self.subTest(cwd_only_role=role):
                cwd_only_path = Path(component_directory) / f"cwd-only {role}{component_suffix}.py"
                cwd_only_message = f"cwd-only {role} imported"
                (copied_root / nested_directory / cwd_only_path).write_text(
                    f"raise RuntimeError({cwd_only_message!r})\n", encoding="utf-8")
                self.assertFalse((copied_root / cwd_only_path).exists())
                control_args = args.copy()
                control_args[control_args.index(f"--{role}") + 1] = str(
                    Path(nested_directory) / cwd_only_path)
                control = run(*control_args, "--", "--mode", "auto", switch_cwd=True)
                self.assertEqual(control.returncode, 1)
                self.assertEqual(control.stdout, "")
                self.assertIn(f"RuntimeError: {cwd_only_message}", control.stderr)

                rejected_args = guard_args.copy()
                rejected_args[rejected_args.index(f"--{role}") + 1] = str(cwd_only_path)
                rejected = run(*rejected_args, "--", "--mode", "auto", switch_cwd=True)
                self.assertEqual(rejected.returncode, 2)
                self.assertEqual(rejected.stdout, "")
                self.assertEqual(rejected.stderr.splitlines()[-1],
                                 f"modou: error: {role} component is not an existing .py file")
                self.assertNotIn(cwd_only_message, rejected.stderr)
                self.assertNotIn(guard_message, rejected.stderr)
                self.assertNotIn("Traceback", rejected.stderr)

        for entrypoint in ("_invoke", "cli.invoke", "invoke-now"):
            with self.subTest(invalid_entrypoint=entrypoint):
                rejected_args = guard_args.copy()
                rejected_args[rejected_args.index("--entrypoint") + 1] = entrypoint
                rejected = run(*rejected_args, "--", "--mode", "auto")
                self.assertEqual(rejected.returncode, 2)
                self.assertEqual(rejected.stdout, "")
                self.assertEqual(
                    rejected.stderr.splitlines()[-1],
                    "modou: error: entrypoint must name a public CLI callable")
                self.assertNotIn(guard_message, rejected.stderr)
                self.assertNotIn("Traceback", rejected.stderr)

        for role in ROLES:
            with self.subTest(external_role=role):
                rejected_args = guard_args.copy()
                rejected_args[rejected_args.index(f"--{role}") + 1] = str(
                    PROJECT_ROOT / "tests/fixtures/workflow" / f"{role}.py")
                rejected = run(*rejected_args, "--", "--mode", "auto")
                self.assertEqual(rejected.returncode, 2)
                self.assertEqual(rejected.stdout, "")
                self.assertEqual(rejected.stderr.splitlines()[-1],
                                 f"modou: error: {role} component must be inside the project")
                self.assertNotIn(guard_message, rejected.stderr)
                self.assertNotIn("Traceback", rejected.stderr)
