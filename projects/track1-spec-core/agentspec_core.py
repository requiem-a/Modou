"""多级 agent 协作规范的纯函数校验库，仅使用 Python 标准库。"""

import re
from datetime import datetime
from typing import Collection


_SESSION_NAME = re.compile(r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}")


def validate_session_name(name: str, existing_names: Collection[str] = ()) -> None:
    """校验共享契约中的命名格式及重名；失败抛出 ValueError。

    existing_names 是调用方提供的已登记名称集合；本函数不修改登记表。
    领域是否登记须单独校验，不在名称格式检查中隐式限制领域。
    """
    if not isinstance(name, str) or _SESSION_NAME.fullmatch(name) is None:
        raise ValueError("会话名称不符合契约格式")
    if name in existing_names:
        raise ValueError("会话名称已登记")


def validate_authorization_mode(mode: str = "observe") -> str:
    """校验并返回授权模式；默认 observe，不从非法配置推断执行许可。"""
    if not isinstance(mode, str) or mode not in ("off", "observe", "auto"):
        raise ValueError("授权模式须为 off、observe 或 auto")
    return mode


def validate_authorization_matrix(matrix: dict) -> None:
    """检查调用方提供的模式×可逆性配置，不填默认值或作执行决策。"""
    modes = {"off", "observe", "auto"}
    categories = {"reversible", "irreversible"}
    if not isinstance(matrix, dict) or set(matrix) != modes:
        raise ValueError("授权矩阵须完整包含 off、observe、auto 三行")
    for mode in ("off", "observe", "auto"):
        row = matrix[mode]
        if not isinstance(row, dict) or set(row) != categories:
            raise ValueError(f"{mode} 须完整包含 reversible、irreversible 两列")
        for category in ("reversible", "irreversible"):
            if type(row[category]) is not bool:
                raise ValueError(f"{mode}/{category} 须为布尔值")
        if mode == "observe" and any(row.values()):
            raise ValueError("observe 模式不可允许执行")


def assess_authorization(
    mode: str = "observe",
    *,
    explicit_instruction: bool = False,
    rule_accepted: bool = False,
) -> str:
    """返回 execute、would-accept 或 reject；不执行任务或写入事件。"""
    validate_authorization_mode(mode)
    if type(explicit_instruction) is not bool or type(rule_accepted) is not bool:
        raise ValueError("授权评估标志须为布尔值")
    if mode == "off":
        return "execute" if explicit_instruction else "reject"
    if mode == "observe":
        return "would-accept" if explicit_instruction or rule_accepted else "reject"
    return "execute" if rule_accepted else "reject"


def assess_authorization_with_matrix(
    matrix: dict,
    *,
    reversible: bool,
    mode: str = "observe",
    explicit_instruction: bool = False,
    rule_accepted: bool = False,
) -> str:
    """在既有授权决策上附加类别限制，不执行动作或修改配置。"""
    validate_authorization_matrix(matrix)
    if type(reversible) is not bool:
        raise ValueError("reversible 须为布尔值")
    decision = assess_authorization(
        mode, explicit_instruction=explicit_instruction, rule_accepted=rule_accepted)
    if decision != "execute":
        return decision
    category = "reversible" if reversible else "irreversible"
    return "execute" if matrix[mode][category] else "reject"


def validate_ticket_intent(title: str, acceptance: list) -> None:
    """校验票据目标和验收标准，不校验授权依据，不修改输入。"""
    if not isinstance(title, str) or not title.strip():
        raise ValueError("票据目标须为非空字符串")
    if not isinstance(acceptance, list) or not acceptance:
        raise ValueError("验收标准须为非空数组")
    if any(not isinstance(item, str) or not item.strip() for item in acceptance):
        raise ValueError("验收标准每项须为非空字符串")


_TASK_ID = re.compile(r"T-\d{4}")
_TASK_FIELDS = (
    "id", "title", "level", "domain", "owner", "parent",
    "deps", "status", "acceptance", "created_at",
)
_TASK_STATUSES = frozenset(("pending", "claimed", "doing", "review", "done", "blocked"))


def _validate_task_id(value: object) -> None:
    if not isinstance(value, str) or _TASK_ID.fullmatch(value) is None:
        raise ValueError("任务 id 须符合 T-四位数字格式")


def validate_task_schema(task: dict) -> None:
    """校验任务卡共享字段结构；关系、转移和验收门由独立函数校验。"""
    if not isinstance(task, dict):
        raise ValueError("任务卡须为对象")
    for field in _TASK_FIELDS:
        if field not in task:
            raise ValueError(f"任务卡缺少字段: {field}")
    _validate_task_id(task["id"])
    validate_ticket_intent(task["title"], task["acceptance"])
    if type(task["level"]) is not int or task["level"] not in (1, 2):
        raise ValueError("level 须为整数 1 或 2")
    if not isinstance(task["domain"], str) or not task["domain"].strip():
        raise ValueError("domain 须为非空字符串")
    validate_session_name(task["owner"])
    if task["parent"] is not None:
        _validate_task_id(task["parent"])
    if not isinstance(task["deps"], list):
        raise ValueError("deps 须为数组")
    for dependency in task["deps"]:
        _validate_task_id(dependency)
    if not isinstance(task["status"], str) or task["status"] not in _TASK_STATUSES:
        raise ValueError("status 非法")
    if not isinstance(task["created_at"], str) or not task["created_at"].strip():
        raise ValueError("created_at 须为非空字符串")


TASK_TRANSITIONS = {
    "pending": frozenset(("claimed",)),
    "claimed": frozenset(("doing",)),
    "doing": frozenset(("review", "blocked")),
    "review": frozenset(("done", "doing")),
    "blocked": frozenset(("doing",)),
    "done": frozenset(),
}


def validate_passing_test_evidence(command: str, exit_code: int) -> None:
    """校验一条成功测试证据的值，不约定存储字段、不执行命令。"""
    if not isinstance(command, str) or not command.strip():
        raise ValueError("测试命令须为非空字符串")
    if type(exit_code) is not int:
        raise ValueError("测试退出码须为整数")
    if exit_code != 0:
        raise ValueError("测试未通过，不能作为成功验收证据")


def validate_claim_dependencies(dependencies: list, tasks_by_id: dict) -> None:
    """拒绝依赖缺失或状态未 done 的任务领取请求。"""
    if not isinstance(dependencies, list):
        raise ValueError("deps 须为数组")
    if not isinstance(tasks_by_id, dict):
        raise ValueError("任务索引须为对象")
    for dependency_id in dependencies:
        _validate_task_id(dependency_id)
        dependency = tasks_by_id.get(dependency_id)
        if not isinstance(dependency, dict):
            raise ValueError(f"依赖任务不存在: {dependency_id}")
        if dependency.get("id") != dependency_id:
            raise ValueError(f"依赖任务 id 不匹配: {dependency_id}")
        if dependency.get("status") != "done":
            raise ValueError(f"依赖任务尚未 done: {dependency_id}")


def validate_task_transition(current: str, target: str, *, reason: str = None) -> None:
    """校验状态机转移；review 打回到 doing 必须提供非空 reason。"""
    if not isinstance(current, str) or current not in TASK_TRANSITIONS:
        raise ValueError("当前任务状态非法")
    if not isinstance(target, str) or target not in TASK_TRANSITIONS:
        raise ValueError("目标任务状态非法")
    if target not in TASK_TRANSITIONS[current]:
        raise ValueError(f"非法任务状态转移: {current} -> {target}")
    if current == "review" and target == "doing":
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("review 打回到 doing 必须提供非空 reason")


def validate_task_claim(task: dict, tasks_by_id: dict) -> None:
    """组合领取前的结构、转移、依赖和父任务检查；不修改输入。"""
    validate_task_schema(task)
    validate_task_transition(task["status"], "claimed")
    if task["id"] in task["deps"]:
        raise ValueError("任务不能依赖自身")
    validate_claim_dependencies(task["deps"], tasks_by_id)
    validate_task_parent_relation(task, tasks_by_id)


def validate_task_parent_relation(task: dict, tasks_by_id: dict) -> None:
    """校验二级任务 parent 存在且为一级任务；不定义主目标表示。"""
    if not isinstance(task, dict) or type(task.get("level")) is not int:
        raise ValueError("任务须含整数 level")
    if task["level"] not in (1, 2):
        raise ValueError("level 须为 1 或 2")
    task_id = task.get("id")
    _validate_task_id(task_id)
    if not isinstance(tasks_by_id, dict):
        raise ValueError("任务索引须为对象")
    if task["level"] == 1:
        return
    parent_id = task.get("parent")
    if parent_id is None:
        raise ValueError("二级任务必须有一级 parent")
    _validate_task_id(parent_id)
    if parent_id == task_id:
        raise ValueError("任务不能以自身作为 parent")
    parent = tasks_by_id.get(parent_id)
    if not isinstance(parent, dict) or parent.get("id") != parent_id:
        raise ValueError("一级 parent 不存在或 id 不匹配")
    if type(parent.get("level")) is not int or parent["level"] != 1:
        raise ValueError("二级任务 parent 必须是一级任务")


BLACKBOARD_EVENT_TYPES = frozenset((
    "register", "claim", "progress", "test", "review", "done",
    "blocked", "handoff", "note",
))


def _parse_event_time(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("事件 ts 须为非空 ISO 时间字符串")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("事件 ts 不是有效 ISO 时间") from exc
    if parsed.tzinfo is None:
        raise ValueError("事件 ts 必须带时区")
    return parsed


def validate_blackboard_event(event: dict) -> None:
    """校验单条黑板事件的契约字段，不写入黑板。"""
    if not isinstance(event, dict):
        raise ValueError("黑板事件须为对象")
    required = ("ts", "session", "type", "task", "msg", "prev_hash")
    for field in required:
        if field not in event:
            raise ValueError(f"黑板事件缺少字段: {field}")
    _parse_event_time(event["ts"])
    validate_session_name(event["session"])
    if not isinstance(event["type"], str) or event["type"] not in BLACKBOARD_EVENT_TYPES:
        raise ValueError("黑板事件 type 非法")
    if event["task"] is not None:
        _validate_task_id(event["task"])
    if not isinstance(event["msg"], str) or not event["msg"].strip():
        raise ValueError("黑板事件 msg 须为非空字符串")
    if not isinstance(event["prev_hash"], str) or not event["prev_hash"]:
        raise ValueError("黑板事件 prev_hash 须为非空字符串")


def validate_prev_hash_link(event: dict, expected_prev_hash: str) -> None:
    """校验事件 prev_hash 与调用方提供的前一事件摘要一致。"""
    if not isinstance(event, dict):
        raise ValueError("黑板事件须为对象")
    if not isinstance(expected_prev_hash, str) or not expected_prev_hash:
        raise ValueError("前一事件摘要须为非空字符串")
    if "prev_hash" not in event:
        raise ValueError("黑板事件缺少字段: prev_hash")
    if not isinstance(event["prev_hash"], str) or not event["prev_hash"]:
        raise ValueError("黑板事件 prev_hash 须为非空字符串")
    if event["prev_hash"] != expected_prev_hash:
        raise ValueError("黑板事件 prev_hash 与前一事件摘要不匹配")


def validate_blackboard_events(events: list) -> None:
    """校验事件列表并确保 ts 时间单调不减。"""
    if not isinstance(events, list):
        raise ValueError("黑板事件序列须为数组")
    previous = None
    for event in events:
        validate_blackboard_event(event)
        current = _parse_event_time(event["ts"])
        if previous is not None and current < previous:
            raise ValueError("黑板事件 ts 必须单调不减")
        previous = current


def validate_event_task_reference(event: dict, tasks_by_id: dict) -> None:
    """校验事件关联任务的存在性、身份和 schema，不推断历史状态。"""
    validate_blackboard_event(event)
    if not isinstance(tasks_by_id, dict):
        raise ValueError("任务索引须为对象")
    task_id = event["task"]
    if task_id is None:
        return
    task = tasks_by_id.get(task_id)
    if not isinstance(task, dict):
        raise ValueError(f"事件关联任务不存在: {task_id}")
    if task.get("id") != task_id:
        raise ValueError(f"事件关联任务 id 不匹配: {task_id}")
    validate_task_schema(task)


def validate_rule_executor_map(required_rules: list, rule_executors: dict) -> None:
    """确保每条必需规则都有非空名称及可调用的校验执行者。"""
    if not isinstance(required_rules, list) or not required_rules:
        raise ValueError("required_rules 须为非空数组")
    if any(not isinstance(rule, str) or not rule.strip() for rule in required_rules):
        raise ValueError("规则名称须为非空字符串")
    if not isinstance(rule_executors, dict):
        raise ValueError("rule_executors 须为对象")
    for rule, executor in rule_executors.items():
        if not isinstance(rule, str) or not rule.strip() or not callable(executor):
            raise ValueError("规则映射须使用非空名称及可调用执行者")
    missing = [rule for rule in required_rules if rule not in rule_executors]
    if missing:
        raise ValueError(f"规则缺少执行者: {', '.join(missing)}")


CORE_REQUIRED_RULES = (
    "session_name", "authorization_mode", "authorization_assessment",
    "authorization_matrix",
    "authorization_matrix_assessment",
    "ticket_intent", "task_schema", "task_transition", "test_evidence_value",
    "claim_dependencies", "task_claim", "task_parent_relation",
    "blackboard_event", "blackboard_event_sequence", "prev_hash_link",
    "event_task_reference",
)

CORE_RULE_EXECUTORS = {
    "session_name": validate_session_name,
    "authorization_mode": validate_authorization_mode,
    "authorization_matrix": validate_authorization_matrix,
    "authorization_matrix_assessment": assess_authorization_with_matrix,
    "authorization_assessment": assess_authorization,
    "ticket_intent": validate_ticket_intent,
    "task_schema": validate_task_schema,
    "task_transition": validate_task_transition,
    "test_evidence_value": validate_passing_test_evidence,
    "claim_dependencies": validate_claim_dependencies,
    "task_claim": validate_task_claim,
    "task_parent_relation": validate_task_parent_relation,
    "blackboard_event": validate_blackboard_event,
    "blackboard_event_sequence": validate_blackboard_events,
    "prev_hash_link": validate_prev_hash_link,
    "event_task_reference": validate_event_task_reference,
}


def validate_rule_executor_documentation(spec_text: str) -> None:
    """校验规范中的规则表与核心代码映射一致；不读取文件或执行函数。"""
    if not isinstance(spec_text, str):
        raise ValueError("规范文本须为字符串")
    heading = "## 规则与执行者完整性"
    sections = spec_text.split(heading)
    if len(sections) != 2:
        raise ValueError("规则表章节须存在且唯一")
    section = sections[1].split("\n## ", 1)[0]
    rows = [line.strip() for line in section.splitlines() if line.strip().startswith("|")]
    if rows[:2] != ["| 规则 | 代码执行者 |", "| --- | --- |"]:
        raise ValueError("规则表表头无效")
    documented = {}
    for row in rows[2:]:
        match = re.fullmatch(r"\|\s*([a-z_]+)\s*\|\s*([a-z_]+)\s*\|", row)
        if match is None:
            raise ValueError("规则表行格式无效")
        rule, executor = match.groups()
        if rule in documented:
            raise ValueError(f"规则表重复规则: {rule}")
        documented[rule] = executor
    validate_rule_executor_map(list(CORE_REQUIRED_RULES), CORE_RULE_EXECUTORS)
    expected = {rule: executor.__name__ for rule, executor in CORE_RULE_EXECUTORS.items()}
    if documented != expected:
        raise ValueError("规范规则表与代码映射不一致")
