"""Route follow-up messages to the worker and attempt that delivered the task."""
import json

from demo.delivery import validate_report
from demo.blackboard import verify_chain


def route_followup(report, message, *, task=None, blackboard=None):
    if not validate_report(report):
        raise ValueError("follow-up requires a valid delivery report")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("follow-up message must be non-empty text")
    if (not isinstance(task, dict) or task.get("status") != "done"
            or type(task.get("dispatchId")) is not int
            or any(report[key] != task.get(field) for key, field in
                   (("taskId", "id"), ("dispatchId", "dispatchId"),
                    ("worker", "owner"), ("acceptance", "acceptance"),
                    ("evidence", "evidence")))):
        raise ValueError("delivery must match the current done task and worker")
    if not isinstance(blackboard, list) or not verify_chain(blackboard):
        raise ValueError("follow-up requires a valid blackboard chain")
    deliveries = [event for event in blackboard
                  if event["type"] == "deliver" and event["task"] == task["id"]]
    if not deliveries:
        raise ValueError("follow-up requires a recorded delivery")
    latest = deliveries[-1]
    try:
        recorded_report = json.loads(latest["msg"])
    except ValueError as error:
        raise ValueError("recorded delivery is not JSON") from error
    if recorded_report != report or latest["session"] != task["owner"]:
        raise ValueError("report must match the latest recorded delivery")
    payload = {"taskId": report["taskId"],
               "dispatchId": report["dispatchId"],
               "message": message.strip()}
    return {"session": report["worker"], "type": "followup",
            "task": report["taskId"],
            "msg": json.dumps(payload, ensure_ascii=False)}
