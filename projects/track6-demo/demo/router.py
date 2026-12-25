"""Small authorization gate for the end-to-end demo router."""
import re
import shlex
import subprocess

MODES = {"off", "observe", "auto"}
TICKET_FIELDS = {"id", "title", "level", "domain", "owner", "parent",
                 "deps", "status", "acceptance", "created_at"}


def make_ticket(fields, authorization):
    """Build a pending task card and persist its authorization basis."""
    if not isinstance(fields, dict):
        raise TypeError("ticket fields must be a mapping")
    missing = TICKET_FIELDS - fields.keys()
    if missing:
        raise ValueError(f"missing ticket fields: {', '.join(sorted(missing))}")
    if not isinstance(fields["id"], str) or not re.fullmatch(r"T-\d{4}", fields["id"]):
        raise ValueError("ticket id must match T-0000")
    if type(fields["level"]) is not int or fields["level"] not in (1, 2) or fields["status"] != "pending":
        raise ValueError("new tickets require level 1 or 2 and pending status")
    if not all(isinstance(fields[key], str) and fields[key] for key in ("title", "domain", "owner", "created_at")):
        raise ValueError("title, domain, owner and created_at must be non-empty strings")
    if fields["parent"] is not None and not isinstance(fields["parent"], str):
        raise ValueError("parent must be a task id or null")
    if not isinstance(fields["deps"], list) or not isinstance(fields["acceptance"], list) or not fields["acceptance"]:
        raise ValueError("ticket requires acceptance criteria")
    if not isinstance(authorization, dict) or authorization.get("mode") not in MODES:
        raise ValueError("ticket requires valid authorization")
    auth_keys = ("mode", "rule_id", "approved_by")
    if not all(key in authorization and isinstance(authorization[key], str) for key in auth_keys):
        raise ValueError("authorization fields must be strings")
    auth = {key: authorization[key] for key in auth_keys}
    return {**fields, "auth": auth}


def assign_subtask(parent_ticket, fields, authorization):
    """Create a level-two card only under its matching level-one task."""
    if not isinstance(parent_ticket, dict) or parent_ticket.get("level") != 1:
        raise ValueError("subtask parent must be a level-one ticket")
    if fields.get("level") != 2 or fields.get("parent") != parent_ticket.get("id"):
        raise ValueError("subtask must be level two and reference its parent ticket")
    domain = parent_ticket.get("domain")
    if fields.get("domain") != domain or parent_ticket.get("owner") != f"一级-{domain}":
        raise ValueError("parent and subtask domain/owner must match")
    if not isinstance(fields.get("owner"), str) or not re.fullmatch(
            rf"二级-{re.escape(domain)}-\d{{2}}", fields["owner"]):
        raise ValueError("subtask owner must be 二级-<domain>-<two digits>")
    return make_ticket(fields, authorization)


def claim_task(task, tasks):
    """Claim a pending task when its parent is active and dependencies are done."""
    if not isinstance(task, dict) or task.get("status") != "pending":
        raise ValueError("only pending tasks can be claimed")
    by_id = {item.get("id"): item for item in tasks if isinstance(item, dict)}
    if task.get("level") == 2:
        parent = by_id.get(task.get("parent"))
        if not parent or parent.get("status") not in {"claimed", "doing", "review", "done"}:
            raise ValueError("subtask parent must be active before claim")
    dependencies = task.get("deps")
    if not isinstance(dependencies, list):
        raise ValueError("dependencies must be a list")
    for dependency in dependencies:
        if not isinstance(dependency, str) or not re.fullmatch(r"T-\d{4}", dependency):
            raise ValueError("dependency must be a task id")
        prerequisite = by_id.get(dependency)
        if prerequisite is None or prerequisite.get("status") != "done":
            raise ValueError(f"dependency is not done: {dependency}")
    return {**task, "status": "claimed"}


def verify_task(task, evidence):
    """Match execution evidence to every acceptance predicate and open review."""
    if not isinstance(task, dict) or task.get("status") not in {"claimed", "doing"}:
        raise ValueError("only claimed or doing tasks can be verified")
    predicates = task.get("acceptance")
    if not isinstance(predicates, list) or not predicates or not isinstance(evidence, list):
        raise ValueError("verification requires acceptance predicates and evidence")
    by_cmd = {}
    for item in evidence:
        if (not isinstance(item, dict) or not isinstance(item.get("cmd"), str)
                or type(item.get("exit")) is not int
                or not isinstance(item.get("output_tail"), str)
                or item["cmd"] in by_cmd):
            raise ValueError("evidence must contain unique cmd, exit and output_tail")
        by_cmd[item["cmd"]] = item
    for predicate in predicates:
        if not isinstance(predicate, dict) or not isinstance(predicate.get("cmd"), str):
            raise ValueError("acceptance predicate must contain cmd")
        expected = predicate.get("expect_exit", 0)
        contains = predicate.get("expect_contains")
        record = by_cmd.get(predicate["cmd"])
        if (type(expected) is not int
                or ("expect_contains" in predicate and not isinstance(contains, str))
                or record is None
                or record["exit"] != expected
                or ("expect_contains" in predicate
                    and contains not in record["output_tail"])):
            raise ValueError(f"evidence does not satisfy: {predicate["cmd"]}")
    return {**task, "status": "review", "evidence": evidence}


def complete_task(task, *, taskId, dispatchId):
    """Accept completion only for the current reviewed demo attempt."""
    if not isinstance(task, dict) or task.get("status") != "review":
        raise ValueError("only reviewed tasks can complete")
    if not isinstance(taskId, str) or not taskId or taskId != task.get("id"):
        raise ValueError("completion taskId must match current task")
    current = task.get("dispatchId")
    if (type(current) is not int or current < 1
            or type(dispatchId) is not int or dispatchId != current):
        raise ValueError("completion dispatchId must match current attempt")
    verified = verify_task({**task, "status": "doing"}, task.get("evidence"))
    return {**verified, "status": "done"}


def _output_text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    if isinstance(value, str):
        return value
    return str(value)


def execute_acceptance(task, *, timeout=60):
    """Run each acceptance command directly and capture contract-shaped evidence."""
    if not isinstance(task, dict) or task.get("status") not in {"claimed", "doing"}:
        raise ValueError("only claimed or doing tasks can execute")
    predicates = task.get("acceptance")
    if not isinstance(predicates, list) or not predicates:
        raise ValueError("task requires acceptance commands")
    evidence = []
    for predicate in predicates:
        if not isinstance(predicate, dict) or not isinstance(predicate.get("cmd"), str):
            raise ValueError("acceptance predicate must contain cmd")
        try:
            argv = shlex.split(predicate["cmd"])
        except ValueError as error:
            evidence.append({"cmd": predicate["cmd"], "exit": 2,
                             "output_tail": f"command parse failed: {error}"[-2000:]})
            continue
        if not argv:
            raise ValueError("acceptance command must not be empty")
        try:
            result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                                    check=False)
        except subprocess.TimeoutExpired as error:
            output = _output_text(error.stdout) + _output_text(error.stderr)
            evidence.append({"cmd": predicate["cmd"], "exit": 124,
                             "output_tail": (output + "command timed out")[-2000:]})
        except OSError as error:
            evidence.append({"cmd": predicate["cmd"], "exit": 127,
                             "output_tail": f"command failed to start: {error}"[-2000:]})
        else:
            evidence.append({"cmd": predicate["cmd"], "exit": result.returncode,
                             "output_tail": (_output_text(result.stdout)
                                              + _output_text(result.stderr))[-2000:]})
    return evidence


def assess(mode, *, matched, explicit=False, rule_id="", approved_by=""):
    """Return whether a trigger may start work and the audit event to record."""
    if mode not in MODES:
        raise ValueError(f"unknown authorization mode: {mode}")
    if not isinstance(matched, bool) or not isinstance(explicit, bool):
        raise TypeError("matched and explicit must be booleans")
    if mode == "off":
        accepted = explicit
    else:
        accepted = matched and (mode == "auto")
    event = {"type": "assess", "mode": mode, "rule_id": rule_id,
             "approved_by": approved_by,
             "decision": "accept" if accepted else "would-accept" if matched else "reject"}
    return {"accepted": accepted, "event": event}


def route_trigger(mode, *, matched, create_ticket, explicit=False, rule_id="", approved_by=""):
    """Assess a trigger and call the ticket creator only when authorized."""
    if not callable(create_ticket):
        raise TypeError("create_ticket must be callable")
    result = assess(mode, matched=matched, explicit=explicit, rule_id=rule_id,
                    approved_by=approved_by)
    result["ticket"] = create_ticket(result["event"]) if result["accepted"] else None
    return result
