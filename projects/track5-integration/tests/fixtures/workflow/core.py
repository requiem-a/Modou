"""Fixture-only task operations; not a production policy/schema validator."""

import shlex
import subprocess

TASKS = []
DELIVERIES = []
FOLLOWUPS = []


def authorize(mode):
    return mode == "auto"


def ticket(command):
    task = {"id": "T-0002", "owner": "二级-开发-01", "status": "pending",
            "acceptance": [{"cmd": shlex.join(command), "expect_exit": 0}]}
    TASKS.append(task)
    return task


def assign(task):
    task["status"] = "claimed"
    return task["owner"]


def execute(task, command):
    task["status"] = "doing"
    result = subprocess.run(command, capture_output=True, text=True, timeout=10)
    evidence = {"cmd": shlex.join(command), "exit": result.returncode,
                "output_tail": (result.stdout + result.stderr)[-200:]}
    task["evidence"] = [evidence]
    task["status"] = "review"
    return evidence


def deliver(task):
    task["status"] = "done"
    DELIVERIES.append({"taskId": task["id"], "dispatchId": "fixture-01"})


def followup(task):
    FOLLOWUPS.append(task["owner"])
    return task["owner"]
