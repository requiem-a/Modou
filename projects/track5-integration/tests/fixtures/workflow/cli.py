"""Fixture orchestration; its component APIs do not describe sibling interfaces."""

import argparse
import importlib
import json
import sys


def invoke(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("observe", "auto"), default="observe")
    parser.add_argument("--worker-exit", type=int, choices=(0, 5), default=0)
    options = parser.parse_args(argv)
    core = importlib.import_module("package._component_core")
    board = importlib.import_module("package._component_blackboard")
    gate = importlib.import_module("package._component_gate")

    def finish(status, code, worker=None):
        print(json.dumps({"status": status, "trace": board.TRACE,
                          "tasks": core.TASKS, "deliveries": core.DELIVERIES,
                          "followups": core.FOLLOWUPS, "worker": worker,
                          "checks": gate.CHECKS}, ensure_ascii=False))
        return code

    board.record("trigger")
    allowed = core.authorize(options.mode)
    board.record("assess")
    if not allowed:
        return finish("would-accept", 0)
    command = [sys.executable, "-c",
               f"print('fixture worker'); raise SystemExit({options.worker_exit})"]
    task = core.ticket(command)
    board.record("ticket", task)
    worker = core.assign(task)
    board.record("dispatch", task)
    evidence = core.execute(task, command)
    board.record("execute", task)
    verified = gate.verify(task, evidence)
    board.record("verify", task)
    if not verified:
        task["status"] = "blocked"
        return finish("blocked", 1, worker)
    core.deliver(task)
    board.record("deliver", task)
    core.followup(task)
    board.record("followup", task)
    return finish("done", 0, worker)
