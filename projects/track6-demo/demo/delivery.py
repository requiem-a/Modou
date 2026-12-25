"""Build and validate machine-readable demo delivery reports."""
from datetime import datetime, timezone
from copy import deepcopy
import re

from demo.router import verify_task

TASK_ID = re.compile(r"^T-\d{4}$")
WORKER = re.compile(r"^二级-[^\s-]+-\d{2}$")


def _timestamp(value):
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def validate_report(report):
    required = {"taskId", "dispatchId", "status", "title", "worker",
                "acceptance", "evidence", "delivered_at", "source"}
    shape_valid = (isinstance(report, dict) and required <= report.keys()
            and isinstance(report["taskId"], str) and TASK_ID.fullmatch(report["taskId"])
            and type(report["dispatchId"]) is int and report["dispatchId"] > 0
            and report["status"] == "done" and isinstance(report["title"], str)
            and isinstance(report["worker"], str) and WORKER.fullmatch(report["worker"])
            and isinstance(report["acceptance"], list) and bool(report["acceptance"])
            and isinstance(report["evidence"], list) and bool(report["evidence"])
            and all(isinstance(item, dict) and isinstance(item.get("cmd"), str)
                    and type(item.get("expect_exit", 0)) is int
                    for item in report["acceptance"])
            and all(isinstance(item, dict) and isinstance(item.get("cmd"), str)
                    and type(item.get("exit")) is int
                    and isinstance(item.get("output_tail"), str)
                    for item in report["evidence"])
            and _timestamp(report["delivered_at"])
            and isinstance(report["source"], str) and bool(report["source"]))
    if not shape_valid:
        return False
    try:
        verify_task({"status": "doing", "acceptance": report["acceptance"]},
                    report["evidence"])
    except ValueError:
        return False
    return True


def build_report(task):
    if not isinstance(task, dict) or task.get("status") != "done":
        raise ValueError("delivery requires a done task")
    verified = verify_task({**task, "status": "doing"}, task.get("evidence"))
    acceptance_snapshot, evidence_snapshot = deepcopy(
        (verified["acceptance"], verified["evidence"]))
    report = {"taskId": task["id"], "dispatchId": task.get("dispatchId"),
              "status": "done", "title": task.get("title", ""),
              "worker": task.get("owner", ""),
              "acceptance": acceptance_snapshot,
              "evidence": evidence_snapshot,
              "delivered_at": datetime.now(timezone.utc).isoformat(),
              "source": task.get("auth", {}).get("rule_id", "")}
    if not validate_report(report):
        raise ValueError("delivery report schema invalid")
    return report
