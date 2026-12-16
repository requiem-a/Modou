#!/usr/bin/env python3
"""Portable, standard-library CLI for the shared agent specification."""

import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


SPEC_TEXT = """# 多级 Agent 协作规范

- 主会话负责拆解、分派和验收；一级会话负责领域质量；二级只做原子任务。
- 会话名称：主会话、一级-<领域>、二级-<领域>-<两位数序号>。
- 会话开始时登记名称、父会话、目标和目录，禁止重名。
- 任务按 pending→claimed→doing→review→done 推进；依赖完成后才能认领。
- 二级任务必须关联一级父任务；一级任务必须关联主目标。
- 每个小步调用工具、运行测试并记录；完成前逐条提供验收证据。
- 验收证据须包含测试命令和退出码，未通过不得完成。
- 黑板只追加，事件须校验 schema、时间顺序和 prev_hash 哈希链。
- 进度数字由工具从任务卡和黑板生成。

此文件描述协作规则；各项代码校验的支持情况以 CLI 命令为准。
"""
ENTRY_REFERENCE = "请遵循 [.agent/spec.md](.agent/spec.md) 中的协作规范。\n"
DEFAULT_AUTHORIZATION = '{"mode": "observe", "rules": []}\n'
DEFAULT_CONTROL = '{"stopped": false, "reason": null}\n'
TASK_FIELDS = ("id", "title", "level", "domain", "owner", "parent", "deps",
               "status", "acceptance", "created_at")
TASK_STATUSES = ("pending", "claimed", "doing", "review", "done", "blocked")


def validate_task_card(card):
    """Check shared task schema only; this does not authorize or complete work."""
    if not isinstance(card, dict):
        raise ValueError("task card must be an object")
    for field in TASK_FIELDS:
        if field not in card:
            raise ValueError("missing task field: " + field)
    for field in ("title", "domain", "created_at"):
        if not isinstance(card[field], str) or not card[field].strip():
            raise ValueError("task " + field + " must be a nonempty string")
    if not isinstance(card["id"], str) or re.fullmatch(r"T-[0-9]{4}", card["id"]) is None:
        raise ValueError("task id must match T-0000")
    if type(card["level"]) is not int or card["level"] not in (1, 2):
        raise ValueError("task level must be integer 1 or 2")
    if not isinstance(card["owner"], str) or re.fullmatch(
            r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}", card["owner"]) is None:
        raise ValueError("task owner must be a valid session name")
    parent = card["parent"]
    if parent is not None and (not isinstance(parent, str)
                               or re.fullmatch(r"T-[0-9]{4}", parent) is None):
        raise ValueError("task parent must be a task id or null")
    if not isinstance(card["deps"], list) or any(
            not isinstance(dep, str) or re.fullmatch(r"T-[0-9]{4}", dep) is None
            for dep in card["deps"]):
        raise ValueError("task deps must be an array of task ids")
    if card["status"] not in TASK_STATUSES:
        raise ValueError("invalid task status")
    acceptance = card["acceptance"]
    if not isinstance(acceptance, list) or not acceptance or any(
            not isinstance(item, str) or not item.strip() for item in acceptance):
        raise ValueError("task acceptance must be a nonempty array of nonempty strings")
    if card["status"] == "done":
        evidence = card.get("evidence")
        if not isinstance(evidence, list) or len(evidence) != len(acceptance):
            raise ValueError("done task requires evidence for every acceptance criterion")
        for criterion, item in zip(acceptance, evidence):
            if (not isinstance(item, dict)
                    or set(item) != {"acceptance", "command", "exit_code", "result"}
                    or item["acceptance"] != criterion
                    or not isinstance(item["command"], str) or not item["command"].strip()
                    or type(item["exit_code"]) is not int or item["exit_code"] != 0
                    or not isinstance(item["result"], str) or not item["result"].strip()):
                raise ValueError("done task evidence must match acceptance and include a passing command result")


def assess_authorization(mode="observe", *, explicit_instruction=False, rule_matched=False):
    """Evaluate trusted internal facts; never execute work or persist state.

    Callers must derive facts from explicit instructions and prewritten rules,
    not from claims in an incoming trigger payload. Only 'accept' permits work;
    'would-accept' is an observation and must not create an executable ticket.
    """
    if not isinstance(mode, str) or mode not in ("off", "observe", "auto"):
        raise ValueError("authorization mode must be off, observe, or auto")
    if type(explicit_instruction) is not bool or type(rule_matched) is not bool:
        raise ValueError("authorization facts must be booleans")
    allowed = explicit_instruction if mode == "off" else rule_matched
    if not allowed:
        return "reject"
    return "would-accept" if mode == "observe" else "accept"


def unique_authorization_fields(pairs):
    """Reject ambiguous JSON objects before any authorization is evaluated."""
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("duplicate authorization field: " + key)
        fields[key] = value
    return fields


def read_authorization_file(agent_dir, agent_info, config_info):
    """Pin the directory and reject path replacements before reading policy."""
    if (not all(hasattr(os, flag) for flag in ("O_NOFOLLOW", "O_DIRECTORY", "O_NONBLOCK"))
            or os.open not in os.supports_dir_fd):
        raise ValueError("safe authorization reads are unsupported on this platform")
    with ExitStack() as cleanup:
        directory_fd = os.open(agent_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        cleanup.callback(os.close, directory_fd)
        opened_dir = os.fstat(directory_fd)
        if (opened_dir.st_dev, opened_dir.st_ino) != (agent_info.st_dev, agent_info.st_ino):
            raise ValueError("authorization directory changed during loading")
        config_fd = os.open("authorization.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                            dir_fd=directory_fd)
        cleanup.callback(os.close, config_fd)
        opened_config = os.fstat(config_fd)
        if not stat.S_ISREG(opened_config.st_mode):
            raise ValueError("authorization config must be a regular file")
        if ((opened_config.st_dev, opened_config.st_ino)
                != (config_info.st_dev, config_info.st_ino)):
            raise ValueError("authorization config changed during loading")
        with os.fdopen(config_fd, "r", encoding="utf-8", closefd=False) as stream:
            return stream.read()


def load_authorization_config(root):
    """Validate prewritten rules using pinned, non-following file handles."""
    agent_dir = root / ".agent"
    path = agent_dir / "authorization.json"
    try:
        agent_info = agent_dir.lstat()
    except FileNotFoundError:
        return {"mode": "observe", "rules": []}
    if not stat.S_ISDIR(agent_info.st_mode):
        raise ValueError(".agent must be a real directory")
    try:
        config_info = path.lstat()
    except FileNotFoundError:
        return {"mode": "observe", "rules": []}
    if not stat.S_ISREG(config_info.st_mode):
        raise ValueError("authorization config must be a regular file")
    try:
        config = json.loads(read_authorization_file(agent_dir, agent_info, config_info),
                            object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("cannot read authorization config: " + str(error)) from error
    if not isinstance(config, dict) or set(config) != {"mode", "rules"}:
        raise ValueError("authorization config must contain only mode and rules")
    if config["mode"] not in ("off", "observe", "auto"):
        raise ValueError("authorization config has invalid mode")
    if not isinstance(config["rules"], list):
        raise ValueError("authorization rules must be a list")
    for rule in config["rules"]:
        if (not isinstance(rule, dict) or set(rule) != {"trigger_kind"}
                or not isinstance(rule["trigger_kind"], str)
                or not rule["trigger_kind"].strip()):
            raise ValueError("each authorization rule requires a nonempty trigger_kind")
    return config


def assess_trigger(root, trigger_kind, *, explicit_instruction=False):
    """Match trigger kind against trusted, prewritten project rules."""
    if trigger_kind is not None and (
            not isinstance(trigger_kind, str) or not trigger_kind.strip()):
        raise ValueError("trigger kind must be a nonempty string")
    config = load_authorization_config(root)
    matched = trigger_kind is not None and any(
        rule["trigger_kind"] == trigger_kind for rule in config["rules"])
    decision = assess_authorization(config["mode"],
                                    explicit_instruction=explicit_instruction,
                                    rule_matched=matched)
    return config["mode"], decision


def atomic_write(path, content):
    """Replace a UTF-8 file using a temporary file on the same filesystem."""
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix="." + path.name + ".", suffix=".tmp", delete=False,
    ) as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
        temporary_path = stream.name
    os.replace(temporary_path, path)


def load_control_state(agent_dir):
    """Read the project stop marker; malformed state fails closed."""
    path = agent_dir / "control.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {"stopped": False, "reason": None}
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("project control marker must be a regular file")
    try:
        state = json.loads(path.read_text(encoding="utf-8"),
                           object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError("invalid project control marker: " + str(error)) from error
    if (not isinstance(state, dict) or set(state) != {"stopped", "reason"}
            or type(state["stopped"]) is not bool
            or (state["reason"] is not None and
                (not isinstance(state["reason"], str) or not state["reason"].strip()))):
        raise ValueError("invalid project control marker schema")
    if not state["stopped"] and state["reason"] is not None:
        raise ValueError("active project control marker cannot have a stop reason")
    return state


def ensure_project_writable(agent_dir):
    state = load_control_state(agent_dir)
    if state["stopped"]:
        raise ValueError("project is stopped: " + state["reason"])


def set_project_stopped(root, stopped, reason=None):
    """Set the only stop-control marker without touching task cards or blackboard."""
    if type(stopped) is not bool:
        raise ValueError("stopped must be boolean")
    if stopped and (not isinstance(reason, str) or not reason.strip()):
        raise ValueError("stop reason must be nonempty")
    agent_dir = root / ".agent"
    if not stat.S_ISDIR(agent_dir.lstat().st_mode):
        raise ValueError(".agent must be a real directory")
    with project_lock(agent_dir):
        current = load_control_state(agent_dir)
        if current["stopped"] == stopped:
            return agent_dir / "control.json"
        state = {"stopped": stopped, "reason": reason.strip() if stopped else None}
        atomic_write(agent_dir / "control.json", json.dumps(state, indent=2) + "\n")
    return agent_dir / "control.json"


@contextmanager
def project_lock(directory):
    """Serialize project metadata updates; OS locks release when a process exits."""
    lock_path = directory / ".agentspec.lock"
    with lock_path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def atomic_create(path, content):
    """Publish a complete new file without overwriting a concurrent creation."""
    with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix="." + path.name + ".", suffix=".tmp", delete=False) as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
        temporary = Path(stream.name)
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink()


def create_task_card(root, card):
    """Validate and atomically create one task, serializing same-project writers."""
    validate_task_card(card)
    agent_dir = root / ".agent"
    try:
        agent_info = agent_dir.lstat()
    except FileNotFoundError as error:
        raise ValueError("project is not initialized; run init first") from error
    if not stat.S_ISDIR(agent_info.st_mode):
        raise ValueError(".agent must be a real directory")
    task_dir = agent_dir / "tasks"
    try:
        info = task_dir.lstat()
    except FileNotFoundError as error:
        raise ValueError("project is not initialized; run init first") from error
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(".agent/tasks must be a real directory")
    path = task_dir / (card["id"] + ".json")
    with project_lock(task_dir.parent):
        ensure_project_writable(task_dir.parent)
        try:
            atomic_create(path, json.dumps(card, ensure_ascii=False, indent=2) + "\n")
        except FileExistsError as error:
            raise ValueError("task already exists: " + card["id"]) from error
    return path


def read_task_card(path):
    """Read one non-symlink task card and validate its shared schema."""
    try:
        info = path.lstat()
    except FileNotFoundError as error:
        raise ValueError("task not found: " + path.stem) from error
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("task card must be a regular file: " + path.stem)
    try:
        card = json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=unique_authorization_fields)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError("invalid task card " + path.stem + ": " + str(error)) from error
    validate_task_card(card)
    if card["id"] != path.stem:
        raise ValueError("task card id does not match filename: " + path.stem)
    return card


def claim_task(root, task_id, session):
    """Claim a pending task only for its owner and after all dependencies are done."""
    if not isinstance(task_id, str) or re.fullmatch(r"T-[0-9]{4}", task_id) is None:
        raise ValueError("task id must match T-0000")
    if not isinstance(session, str) or re.fullmatch(
            r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}", session) is None:
        raise ValueError("invalid session name")
    task_dir = root / ".agent" / "tasks"
    with project_lock(root / ".agent"):
        ensure_project_writable(root / ".agent")
        path = task_dir / (task_id + ".json")
        card = read_task_card(path)
        if card["status"] != "pending":
            raise ValueError("only pending tasks can be claimed")
        if card["owner"] != session:
            raise ValueError("only the task owner can claim it")
        for dependency_id in card["deps"]:
            try:
                dependency = read_task_card(task_dir / (dependency_id + ".json"))
            except ValueError as error:
                raise ValueError("dependency is invalid or missing: " + dependency_id) from error
            if dependency["status"] != "done":
                raise ValueError("dependency is not done: " + dependency_id)
        card["status"] = "claimed"
        atomic_write(path, json.dumps(card, ensure_ascii=False, indent=2) + "\n")
    return path


def start_task(root, task_id, session):
    """Move an owner's claimed task into doing under the project lock."""
    return transition_owned_task(root, task_id, session, "claimed", "doing", "started")


def review_task(root, task_id, session):
    """Submit an owner's doing task for review, without approving or completing it."""
    return transition_owned_task(root, task_id, session, "doing", "review", "reviewed")


def block_task(root, task_id, session, reason):
    """Block an owner's doing task and preserve the required reason."""
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("block reason must be nonempty")
    return transition_owned_task(root, task_id, session, "doing", "blocked", "blocked",
                                 extra={"block_reason": reason.strip()})


def resume_task(root, task_id, session, note):
    """Resume an owner's blocked task without resetting its persisted work."""
    if not isinstance(note, str) or not note.strip():
        raise ValueError("resume note must be nonempty")
    return transition_owned_task(root, task_id, session, "blocked", "doing", "resumed",
                                 extra={"resume_note": note.strip()})


def reject_task(root, task_id, session, reason):
    """Return an owner's review task to doing with a required rework reason."""
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("review rejection reason must be nonempty")
    return transition_owned_task(root, task_id, session, "review", "doing", "rejected",
                                 extra={"reason": reason.strip()})


def done_task(root, task_id, session, evidence):
    """Record completion only when each acceptance criterion has passing evidence."""
    return transition_owned_task(root, task_id, session, "review", "done", "completed",
                                 extra={"evidence": evidence})


def transition_owned_task(root, task_id, session, source, target, action, extra=None):
    """Serialize an owner-checked transition used by task commands."""
    if not isinstance(task_id, str) or re.fullmatch(r"T-[0-9]{4}", task_id) is None:
        raise ValueError("task id must match T-0000")
    if not isinstance(session, str) or re.fullmatch(
            r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}", session) is None:
        raise ValueError("invalid session name")
    task_dir = root / ".agent" / "tasks"
    with project_lock(root / ".agent"):
        ensure_project_writable(root / ".agent")
        path = task_dir / (task_id + ".json")
        card = read_task_card(path)
        if card["status"] != source:
            raise ValueError("only " + source + " tasks can be " + action)
        if card["owner"] != session:
            raise ValueError("only the task owner can perform this transition")
        if extra:
            card.update(extra)
        card["status"] = target
        validate_task_card(card)
        atomic_write(path, json.dumps(card, ensure_ascii=False, indent=2) + "\n")
    return path


def init_project(root):
    """Initialize the layout without replacing existing project data."""
    agent = root / ".agent"
    directories = (agent, agent / "tasks", agent / "reports")
    defaults = {
        agent / "spec.md": SPEC_TEXT,
        agent / "sessions.json": '{"sessions": {}}\n',
        agent / "blackboard.jsonl": "",
        agent / "authorization.json": DEFAULT_AUTHORIZATION,
        agent / "control.json": DEFAULT_CONTROL,
        agent / ".agentspec.lock": "",
        root / "AGENTS.md": ENTRY_REFERENCE,
        root / "CLAUDE.md": ENTRY_REFERENCE,
    }
    # Check all known paths before writing so ordinary conflicts leave no layout.
    for path in directories:
        if path.exists() and not path.is_dir():
            raise ValueError(f"directory required: {path.relative_to(root)}")
    for path in defaults:
        if path.exists() and not path.is_file():
            raise ValueError(f"file required: {path.relative_to(root)}")
    if agent.is_dir() and not agent.is_symlink():
        ensure_project_writable(agent)
    for path in directories:
        path.mkdir(parents=True, exist_ok=True)
    for path, content in defaults.items():
        if not path.exists():
            atomic_write(path, content)
    for filename in ("AGENTS.md", "CLAUDE.md"):
        path = root / filename
        content = path.read_text(encoding="utf-8")
        if ".agent/spec.md" not in content:
            separator = "\n" if content and not content.endswith("\n") else ""
            atomic_write(path, content + separator + ENTRY_REFERENCE)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="initialize .agent and agent entry files")
    automation = commands.add_parser("automation", help="stop or release project task writes")
    automation_commands = automation.add_subparsers(dest="automation_command", required=True)
    stop = automation_commands.add_parser("stop", help="stop task writes without mutating task cards")
    stop.add_argument("--reason", required=True)
    automation_commands.add_parser("release", help="re-enable project task writes")
    task = commands.add_parser("task", help="manage task cards")
    task_commands = task.add_subparsers(dest="task_command", required=True)
    create = task_commands.add_parser("create", help="validate and create a task card")
    create.add_argument("id")
    create.add_argument("title")
    create.add_argument("--level", required=True, type=int, choices=(1, 2))
    create.add_argument("--domain", required=True)
    create.add_argument("--owner", required=True)
    create.add_argument("--parent")
    create.add_argument("--dep", dest="deps", action="append", default=[])
    create.add_argument("--acceptance", action="append", required=True)
    claim = task_commands.add_parser("claim", help="claim an owned task after dependencies finish")
    claim.add_argument("id")
    claim.add_argument("--session", required=True)
    start = task_commands.add_parser("start", help="start an owned claimed task")
    start.add_argument("id")
    start.add_argument("--session", required=True)
    review = task_commands.add_parser("review", help="submit an owned doing task for review")
    review.add_argument("id")
    review.add_argument("--session", required=True)
    block = task_commands.add_parser("block", aliases=["pause"],
                                     help="block or pause an owned doing task with a reason")
    block.add_argument("id")
    block.add_argument("--session", required=True)
    block.add_argument("--reason", required=True)
    resume = task_commands.add_parser("resume", help="resume an owned blocked task")
    resume.add_argument("id")
    resume.add_argument("--session", required=True)
    resume.add_argument("--note", required=True, help="recovery context; completed work is retained")
    reject = task_commands.add_parser("reject", help="return an owned review task for rework")
    reject.add_argument("id")
    reject.add_argument("--session", required=True)
    reject.add_argument("--reason", required=True)
    done = task_commands.add_parser("done", help="complete an owned review task with passing evidence")
    done.add_argument("id")
    done.add_argument("--session", required=True)
    done.add_argument("--evidence", action="append", required=True,
                      help="JSON object with acceptance, command, exit_code and result; repeat in criterion order")
    assess = commands.add_parser(
        "assess", help="evaluate trusted caller-supplied facts without executing work",
        description="Evaluate facts supplied by a trusted caller, not a trigger payload. "
                    "Exit 0: accept; 3: reject or observe. No files are written.")
    assess.add_argument("--trigger-kind", help="trigger kind to match against project rules")
    assess.add_argument("--json", action="store_true", help="output a JSON decision")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            init_project(Path.cwd())
            print("Initialized .agent layout.")
        elif args.command == "automation" and args.automation_command == "stop":
            path = set_project_stopped(Path.cwd(), True, args.reason)
            print("Project stopped; task cards and blackboard unchanged")
        elif args.command == "automation" and args.automation_command == "release":
            path = set_project_stopped(Path.cwd(), False)
            print("Project released; task cards and blackboard unchanged")
        elif args.command == "assess":
            mode, decision = assess_trigger(Path.cwd(), args.trigger_kind)
            allowed = decision == "accept"
            if args.json:
                print(json.dumps({"mode": mode, "decision": decision,
                                  "execution_allowed": allowed}))
            else:
                print(decision)
            return 0 if allowed else 3
        elif args.command == "task" and args.task_command == "create":
            card = {"id": args.id, "title": args.title, "level": args.level,
                    "domain": args.domain, "owner": args.owner,
                    "parent": args.parent, "deps": args.deps, "status": "pending",
                    "acceptance": args.acceptance,
                    "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
            path = create_task_card(Path.cwd(), card)
            print("Created " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "claim":
            path = claim_task(Path.cwd(), args.id, args.session)
            print("Claimed " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "start":
            path = start_task(Path.cwd(), args.id, args.session)
            print("Started " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "review":
            path = review_task(Path.cwd(), args.id, args.session)
            print("Submitted for review " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command in ("block", "pause"):
            path = block_task(Path.cwd(), args.id, args.session, args.reason)
            print("Blocked " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "resume":
            path = resume_task(Path.cwd(), args.id, args.session, args.note)
            print("Resumed " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "reject":
            path = reject_task(Path.cwd(), args.id, args.session, args.reason)
            print("Returned for rework " + path.relative_to(Path.cwd()).as_posix())
        elif args.command == "task" and args.task_command == "done":
            evidence = [json.loads(item, object_pairs_hook=unique_authorization_fields)
                        for item in args.evidence]
            path = done_task(Path.cwd(), args.id, args.session, evidence)
            print("Completed " + path.relative_to(Path.cwd()).as_posix())
    except (OSError, ValueError, UnicodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
