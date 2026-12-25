"""Small real-source distribution acceptance: success and rejected evidence."""

import json
from datetime import datetime, timezone
import importlib.util
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from package.build_real import build


ROOT = Path(__file__).resolve().parents[1]
AUTH = '{"mode":"auto","rule_id":"issue-rule","approved_by":""}'


class RealDistributionTests(unittest.TestCase):
    def test_real_package_lifecycle_verification_and_preserved_rejection(self):
        project = Path(tempfile.mkdtemp(prefix=".modou-real-", dir=ROOT))
        package = build(project)
        commands = []
        environment = {key: value for key, value in os.environ.items()
                       if key not in {"PYTHONPATH", "PYTHONHOME"}}

        def run(*args, expected=0):
            result = subprocess.run(
                [sys.executable, "-E", "-s", "-m", "modou", *args],
                cwd=project, env=environment, capture_output=True, text=True,
                timeout=20)
            self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
            commands.append({"argv": ["python3", "-E", "-s", "-m", "modou", *args],
                             "exit": result.returncode,
                             "output": (result.stdout + result.stderr).strip()})
            return result

        installed = subprocess.run(
            [sys.executable, str(package / "install.py"), str(project)],
            cwd=project, env=environment, capture_output=True, text=True, timeout=20)
        self.assertEqual(installed.returncode, 0, installed.stderr + installed.stdout)
        commands.append({"argv": ["python3", "modou/install.py", "<project-root>"],
                         "exit": installed.returncode,
                         "output": (installed.stdout + installed.stderr).strip()})
        run("init")
        (project / ".agent/authorization.json").write_text(
            '{"mode":"auto","rules":[{"trigger_kind":"issue",'
            '"rule_id":"issue-rule"}]}\n', encoding="utf-8")

        def create(task_id, title, level, owner, parent, acceptance):
            args = ["task", "create", task_id, title, "--level", str(level),
                    "--domain", "开发", "--owner", owner, "--auth", AUTH,
                    "--acceptance-predicate", json.dumps(acceptance)]
            if parent is not None:
                args.extend(("--parent", parent))
            run(*args)

        module_name = "_track5_real_modou"
        spec = importlib.util.spec_from_file_location(
            module_name, package / "__init__.py",
            submodule_search_locations=[str(package)])
        real_modou = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = real_modou
        spec.loader.exec_module(real_modou)
        agentspec_core, blackboard, gate = (real_modou.agentspec_core,
                                            real_modou.blackboard, real_modou.gate)
        self.assertIs(gate.validate_event, blackboard.validate_event)
        log = project / ".agent/blackboard.jsonl"

        def append(event_type, task_id, event_session, message):
            blackboard.append_event(log, {
                "ts": datetime.now(timezone.utc).isoformat(),
                "session": event_session, "type": event_type,
                "task": task_id, "msg": message})

        run("session", "register", "主会话", "--goal", "G-0001", "--dir", ".")
        append("trigger", None, "主会话", "issue received")
        assessed = run("assess", "--trigger-kind", "issue")
        self.assertEqual(assessed.stdout.strip(), "accept")
        append("assess", None, "主会话", "auto accepted issue-rule")
        predicate = {"cmd": "unused", "expect_exit": 0}
        create("G-0001", "automation target", 0, "主会话", None, predicate)
        run("task", "claim", "G-0001", "--session", "主会话")
        (project / "workers/lead").mkdir(parents=True)
        (project / "workers/worker-01").mkdir()
        run("session", "register", "一级-开发", "--parent", "主会话",
            "--goal", "G-0001", "--dir", "workers/lead")
        run("session", "register", "二级-开发-01", "--parent", "一级-开发",
            "--goal", "G-0001", "--dir", "workers/worker-01")
        create("T-0001", "domain work", 1, "一级-开发", "G-0001", predicate)

        command = shlex.join([sys.executable, "-c", "print('real-ok')"])
        acceptance = {"cmd": command, "expect_exit": 0, "expect_contains": "real-ok"}
        create("T-0002", "accepted work", 2, "二级-开发-01", "T-0001", acceptance)
        failure_command = shlex.join([
            sys.executable, "-c", "import sys; print('worker failed'); sys.exit(5)"])
        failure_acceptance = {"cmd": failure_command, "expect_exit": 0,
                              "expect_contains": "worker failed"}
        create("T-0003", "rejected work", 2, "二级-开发-01", "T-0001",
               failure_acceptance)

        run("task", "claim", "T-0003", "--session", "二级-开发-01")
        run("task", "start", "T-0003", "--session", "二级-开发-01")
        run("task", "review", "T-0003", "--session", "二级-开发-01")
        failed_process = subprocess.run(shlex.split(failure_command), cwd=project,
                                        capture_output=True, text=True, timeout=10)
        failing = {"cmd": failure_command, "exit": failed_process.returncode,
                   "output_tail": failed_process.stdout + failed_process.stderr}
        with self.assertRaises(ValueError):
            agentspec_core.validate_acceptance_evidence([failure_acceptance], [failing])
        rejected = gate.check_evidence([failure_acceptance], [failing])
        self.assertFalse(rejected["passed"])
        (project / "failed-evidence.json").write_text(
            json.dumps({"task": "T-0003", "evidence": failing,
                        "gate": rejected}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        append("test", "T-0003", "二级-开发-01", json.dumps({
            "exit_code": failing["exit"], "cmd": failing["cmd"],
            "output_tail": failing["output_tail"]}))
        rejected_done = run("task", "done", "T-0003", "--session", "二级-开发-01",
                            "--evidence", json.dumps(failing), expected=1)
        card = json.loads((project / ".agent/tasks/T-0003.json").read_text())
        self.assertEqual(card["status"], "review")
        self.assertEqual(json.loads((project / "failed-evidence.json").read_text())
                         ["evidence"], failing)

        run("task", "claim", "T-0002", "--session", "二级-开发-01")
        run("task", "start", "T-0002", "--session", "二级-开发-01")
        run("task", "review", "T-0002", "--session", "二级-开发-01")
        passing = subprocess.run(shlex.split(command), cwd=project, capture_output=True,
                                 text=True, timeout=10)
        evidence = {"cmd": command, "exit": passing.returncode,
                    "output_tail": passing.stdout + passing.stderr}
        agentspec_core.validate_acceptance_evidence([acceptance], [evidence])
        self.assertTrue(gate.check_evidence([acceptance], [evidence])["passed"])
        run("task", "done", "T-0002", "--session", "二级-开发-01",
            "--evidence", json.dumps(evidence))
        append("deliver", "T-0002", "二级-开发-01", "successful task delivered")
        append("followup", "T-0002", "二级-开发-01", "routed to original worker")
        checked = run("check", "--json")
        self.assertIn('"task_count": 4', checked.stdout)
        report = json.loads(run("report").stdout)
        self.assertEqual(report["tasks"][2]["status"], "done")
        event_types = [event["type"] for event in blackboard.read_events(log)]
        self.assertIn("G-0001", {event["task"] for event in blackboard.read_events(log)})
        with self.assertRaises(blackboard.BlackboardError):
            blackboard.validate_event({
                "ts": datetime.now(timezone.utc).isoformat(),
                "session": "主会话", "type": "note", "task": "X-0001", "msg": "invalid",
            })
        pipeline_order = [kind for kind in event_types if kind in {
            "trigger", "assess", "test", "done", "deliver", "followup"}]
        self.assertEqual(pipeline_order, ["trigger", "assess", "test",
                                          "done", "deliver", "followup"])
        cards = {task_id: json.loads((project / f".agent/tasks/{task_id}.json").read_text())
                 for task_id in ("G-0001", "T-0001", "T-0002", "T-0003")}
        for task_id in ("T-0001", "T-0002", "T-0003"):
            agentspec_core.validate_task_schema(cards[task_id])
            agentspec_core.validate_task_parent_relation(cards[task_id], cards)
        for loaded in tuple(sys.modules):
            if loaded == module_name or loaded.startswith(module_name + "."):
                sys.modules.pop(loaded, None)
        output_root = os.environ.get("MODOU_REAL_OUTPUT")
        if output_root:
            destination = Path(output_root).resolve()
            if destination.exists():
                raise AssertionError(f"real evidence destination exists: {destination}")
            destination.mkdir(parents=True)
            shutil.copytree(project, destination / "project")
            evidence = {
                "kind": "real-sibling-source-integration",
                "distribution_manifest": json.loads(
                    (package / "BUILD-MANIFEST.json").read_text(encoding="utf-8")),
                "commands": commands,
                "pipeline_event_order": pipeline_order,
                "module_checks": {
                    "track1_core": "acceptance evidence pass and fail; task parent relations checked",
                    "track2_cli": "init, assess, register, create, claim, start, review, done, check, report",
                    "track3_adapter": "install.py installed templates into copied project",
                    "track4_gate_blackboard": "gate accepts/rejects evidence; board appends and reads hash chain",
                    "gate_blackboard_binding": "gate.validate_event is package blackboard.validate_event",
                },
                "rejected_task": {
                    "id": "T-0003", "done_exit": rejected_done.returncode,
                    "worker_exit": failing["exit"], "gate_passed": rejected["passed"],
                    "status": "review", "evidence_file": "project/failed-evidence.json",
                },
                "check_stdout": checked.stdout.strip(),
                "report_task_status": report["tasks"][2]["status"],
                "last_blackboard_event": "followup",
            }
            (destination / "evidence.json").write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")

    def test_real_package_missing_blackboard_is_rejected(self):
        workspace = Path(tempfile.mkdtemp(prefix=".modou-missing-", dir=ROOT))
        source = workspace / "source"
        project = workspace / "project"
        source.mkdir()
        project.mkdir()
        package = build(source)
        shutil.copytree(package, project / "modou",
                        ignore=shutil.ignore_patterns("blackboard.py", "__pycache__"))
        argv = [sys.executable, "-E", "-s", "-m", "modou", "init"]
        result = subprocess.run(argv, cwd=project, capture_output=True,
                                text=True, timeout=20)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("blackboard", result.stderr)
        self.assertFalse((project / ".agent").exists())
        output_root = os.environ.get("MODOU_REAL_OUTPUT")
        if output_root:
            destination = Path(output_root + "-missing-blackboard").resolve()
            shutil.copytree(workspace, destination)
            (destination / "evidence.json").write_text(json.dumps({
                "kind": "real-package-missing-dependency-rejection",
                "omitted_dependency": "modou/blackboard.py",
                "argv": ["python3", *argv[1:]], "cwd": "project",
                "exit": result.returncode, "stdout": result.stdout,
                "stderr": result.stderr, "agent_state_created": False,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
