"""多级 agent 协作规范的纯函数校验库，仅使用 Python 标准库。"""

import hashlib
import json
import re
from datetime import datetime
from decimal import Context, Decimal, MAX_EMAX, MIN_EMIN, ROUND_FLOOR, localcontext
from typing import Collection


_SESSION_NAME = re.compile(r"主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2}")
_DOMAIN_NAME = re.compile(r"[^\s-]+")
BUILTIN_DOMAINS = frozenset(("架构", "开发", "测试", "审查", "文档", "运维"))


def validate_session_name(name: str, existing_names: Collection[str] = ()) -> None:
    """校验共享契约中的命名格式及重名；失败抛出 ValueError。

    existing_names 是调用方提供的已登记名称集合；本函数不修改登记表。
    领域是否登记须单独校验，不在名称格式检查中隐式限制领域。
    """
    if not isinstance(name, str) or _SESSION_NAME.fullmatch(name) is None:
        raise ValueError("会话名称不符合契约格式")
    if (not isinstance(existing_names, Collection)
            or isinstance(existing_names, (str, bytes, bytearray))):
        raise ValueError("已登记名称集合须为非字符串 Collection")
    if name in existing_names:
        raise ValueError("会话名称已登记")


def validate_domain_registration(
    domain: str,
    registered_domains: Collection[str] = BUILTIN_DOMAINS,
) -> None:
    """校验领域格式及登记状态；调用方可提供扩展领域清单。"""
    if not isinstance(domain, str) or _DOMAIN_NAME.fullmatch(domain) is None:
        raise ValueError("领域须为非空且不含空白或连字符的字符串")
    if not isinstance(registered_domains, (list, tuple, set, frozenset)):
        raise ValueError("领域登记表须为 list、tuple、set 或 frozenset")
    for registered in registered_domains:
        if not isinstance(registered, str) or _DOMAIN_NAME.fullmatch(registered) is None:
            raise ValueError("领域登记表含非法领域名")
    if domain not in BUILTIN_DOMAINS and domain not in registered_domains:
        raise ValueError(f"领域尚未登记: {domain}")


def validate_session_domain(
    name: str,
    existing_names: Collection[str] = (),
    *,
    registered_domains: Collection[str] = BUILTIN_DOMAINS,
) -> None:
    """组合会话名称、重名和领域登记校验；主会话无领域。"""
    validate_session_name(name, existing_names)
    if name != "主会话":
        validate_domain_registration(name.split("-")[1], registered_domains)


def validate_authorization_mode(mode: str = "observe") -> str:
    """校验并返回授权模式；默认 observe，不从非法配置推断执行许可。"""
    if not isinstance(mode, str) or mode not in ("off", "observe", "auto"):
        raise ValueError("授权模式须为 off、observe 或 auto")
    return mode


def validate_authorization_basis(
    auth: dict,
    *,
    reversible: bool,
    human_approvers: Collection[str] = (),
) -> None:
    """校验 S1 授权依据；可信真人集合由调用方提供，不自行认证身份。"""
    if not isinstance(auth, dict):
        raise ValueError("授权依据须为对象")
    for field in ("mode", "rule_id", "approved_by"):
        if field not in auth:
            raise ValueError(f"授权依据缺少字段: {field}")
    validate_authorization_mode(auth["mode"])
    for field in ("rule_id", "approved_by"):
        if not isinstance(auth[field], str):
            raise ValueError(f"授权依据 {field} 须为字符串")
    if type(reversible) is not bool:
        raise ValueError("reversible 须为布尔值")
    if not isinstance(human_approvers, (list, tuple, set, frozenset)):
        raise ValueError("真人审批标识集合格式非法")
    if any(not isinstance(name, str) or not name.strip() for name in human_approvers):
        raise ValueError("真人审批标识须为非空字符串")
    if not reversible and (not auth["approved_by"].strip()
                           or auth["approved_by"] not in human_approvers):
        raise ValueError("不可逆操作须有可信真人 approved_by，auto 亦不例外")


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


def assess_authorization_with_basis(
    auth: dict,
    matrix: dict,
    *,
    reversible: bool,
    human_approvers: Collection[str] = (),
    explicit_instruction: bool = False,
    rule_accepted: bool = False,
) -> str:
    """组合 S1 授权依据、真人审批及既有模式/矩阵决策，不执行动作。"""
    validate_authorization_basis(auth, reversible=reversible,
                                 human_approvers=human_approvers)
    return assess_authorization_with_matrix(
        matrix, reversible=reversible, mode=auth["mode"],
        explicit_instruction=explicit_instruction, rule_accepted=rule_accepted)


def validate_ticket_intent(title: str, acceptance: list) -> None:
    """校验票据目标和验收标准，不校验授权依据，不修改输入。"""
    if not isinstance(title, str) or not title.strip():
        raise ValueError("票据目标须为非空字符串")
    if not isinstance(acceptance, list) or not acceptance:
        raise ValueError("验收标准须为非空数组")
    if all(isinstance(item, dict) for item in acceptance):
        for predicate in acceptance:
            validate_acceptance_predicate(predicate)
        return
    if any(not isinstance(item, str) or not item.strip() for item in acceptance):
        raise ValueError("验收标准须为非空字符串数组或 S1 谓词对象数组，不得混用")


_TASK_ID = re.compile(r"T-\d{4}")
_GOAL_ID = re.compile(r"G-\d{4}")
_TASK_FIELDS = (
    "id", "title", "level", "domain", "owner", "parent",
    "deps", "status", "acceptance", "created_at",
)
_TASK_STATUSES = frozenset(("pending", "claimed", "doing", "review", "done", "blocked"))


def _validate_task_id(value: object) -> None:
    if not isinstance(value, str) or _TASK_ID.fullmatch(value) is None:
        raise ValueError("任务 id 须符合 T-四位数字格式")


def validate_main_goal(goal: dict) -> None:
    """按 DECISIONS.md 校验主目标身份：G-四位数、level=0、owner=主会话。"""
    if not isinstance(goal, dict):
        raise ValueError("主目标须为对象")
    if not isinstance(goal.get("id"), str) or _GOAL_ID.fullmatch(goal["id"]) is None:
        raise ValueError("主目标 id 须为 G-四位数字格式")
    if type(goal.get("level")) is not int or goal["level"] != 0:
        raise ValueError("主目标 level 须为整数 0")
    if goal.get("owner") != "主会话":
        raise ValueError("主目标 owner 须为主会话")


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
        if task["level"] == 1:
            if not isinstance(task["parent"], str) or _GOAL_ID.fullmatch(task["parent"]) is None:
                raise ValueError("一级任务 parent 须为 G-四位数字格式")
        else:
            _validate_task_id(task["parent"])
    if not isinstance(task["deps"], list):
        raise ValueError("deps 须为数组")
    for dependency in task["deps"]:
        _validate_task_id(dependency)
    if not isinstance(task["status"], str) or task["status"] not in _TASK_STATUSES:
        raise ValueError("status 非法")
    if not isinstance(task["created_at"], str) or not task["created_at"].strip():
        raise ValueError("created_at 须为非空字符串")


def validate_task_domain(task: dict, *, registered_domains: Collection[str] = BUILTIN_DOMAINS) -> None:
    """检查任务领域登记及 owner 的领域和层级一致性。"""
    validate_task_schema(task)
    validate_domain_registration(task["domain"], registered_domains)
    owner = task["owner"]
    if owner == "主会话":
        raise ValueError("任务 owner 须为有领域的会话")
    if owner.split("-")[1] != task["domain"]:
        raise ValueError("任务 domain 与 owner 领域不一致")
    expected_prefix = "一级-" if task["level"] == 1 else "二级-"
    if not owner.startswith(expected_prefix):
        raise ValueError("任务 level 与 owner 会话层级不一致")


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
    if "\x00" in command:
        raise ValueError("测试命令不得包含 NUL 字符")
    if type(exit_code) is not int:
        raise ValueError("测试退出码须为整数")
    if exit_code != 0:
        raise ValueError("测试未通过，不能作为成功验收证据")


def _validate_record_command(record: dict) -> None:
    if not isinstance(record, dict):
        raise ValueError("验收记录须为对象")
    command = record.get("cmd")
    if not isinstance(command, str) or not command.strip() or "\x00" in command:
        raise ValueError("cmd 须为非空且不含 NUL 的字符串")


def validate_acceptance_predicate(predicate: dict) -> None:
    """校验 S1 谓词字段，省略 expect_exit 时按 0 理解，不写入默认值。"""
    _validate_record_command(predicate)
    if type(predicate.get("expect_exit", 0)) is not int:
        raise ValueError("expect_exit 须为整数")
    if "expect_contains" in predicate and not isinstance(predicate["expect_contains"], str):
        raise ValueError("expect_contains 须为字符串")


def validate_evidence_schema(evidence: dict) -> None:
    """校验 S1 测试结果记录；记录结构有效不等于验收通过。"""
    _validate_record_command(evidence)
    if type(evidence.get("exit")) is not int:
        raise ValueError("exit 须为整数")
    if not isinstance(evidence.get("output_tail"), str):
        raise ValueError("output_tail 须为字符串")


def validate_acceptance_evidence(acceptance: list, evidence: list) -> None:
    """按精确 cmd 对应校验每条谓词；证据须为无歧义的单次结果快照。"""
    if not isinstance(acceptance, list) or not acceptance:
        raise ValueError("acceptance 须为非空谓词数组")
    if not isinstance(evidence, list):
        raise ValueError("evidence 须为数组")
    for predicate in acceptance:
        validate_acceptance_predicate(predicate)
    indexed = {}
    for record in evidence:
        validate_evidence_schema(record)
        if record["cmd"] in indexed:
            raise ValueError("evidence 含重复 cmd，无法确定对应执行结果")
        indexed[record["cmd"]] = record
    for predicate in acceptance:
        record = indexed.get(predicate["cmd"])
        if record is None:
            raise ValueError("验收谓词缺少对应 cmd 的 evidence")
        if record["exit"] != predicate.get("expect_exit", 0):
            raise ValueError("验收 evidence 退出码不符合期望")
        if "expect_contains" in predicate and predicate["expect_contains"] not in record["output_tail"]:
            raise ValueError("验收 evidence 输出不包含期望文本")


def validate_acceptance_result(
    command: str,
    exit_code: int,
    output: str,
    *,
    expected_exit_code: int = 0,
    output_pattern: str = None,
    max_command_chars: int = None,
    max_output_chars: int = None,
    max_pattern_chars: int = None,
) -> None:
    """检查已采集的命令结果是否满足谓词；不执行命令或定义任务卡字段。"""
    if not isinstance(command, str) or not command.strip():
        raise ValueError("验收命令须为非空字符串")
    if "\x00" in command:
        raise ValueError("验收命令不得包含 NUL 字符")
    if type(exit_code) is not int or type(expected_exit_code) is not int:
        raise ValueError("实际与期望退出码须为整数")
    if not isinstance(output, str):
        raise ValueError("验收输出须为字符串")
    for name, limit in (("max_command_chars", max_command_chars),
                        ("max_output_chars", max_output_chars),
                        ("max_pattern_chars", max_pattern_chars)):
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ValueError(f"{name} 须为非负整数或 None")
    if max_command_chars is not None and len(command) > max_command_chars:
        raise ValueError("验收命令超过字符上限")
    if max_output_chars is not None and len(output) > max_output_chars:
        raise ValueError("验收输出超过字符上限")
    pattern = None
    if output_pattern is not None:
        if not isinstance(output_pattern, str) or not output_pattern:
            raise ValueError("输出模式须为非空正则字符串或 None")
        if max_pattern_chars is not None and len(output_pattern) > max_pattern_chars:
            raise ValueError("输出模式超过字符上限")
    if exit_code != expected_exit_code:
        raise ValueError("验收命令退出码不符合期望")
    if output_pattern is not None:
        try:
            pattern = re.compile(output_pattern)
        except (re.error, OverflowError, RecursionError) as exc:
            raise ValueError("输出正则模式无效") from exc
    if pattern is not None:
        try:
            matched = pattern.search(output)
        except RecursionError as exc:
            raise ValueError("验收正则匹配递归过深") from exc
        if matched is None:
            raise ValueError("验收命令输出不匹配")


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


def validate_task_transition(
    current: str, target: str, *, reason: str = None,
    acceptance: list = None, evidence: list = None,
) -> None:
    """校验转移；打回须有 reason，done 须通过 S1 逐谓词证据门。"""
    if not isinstance(current, str) or current not in TASK_TRANSITIONS:
        raise ValueError("当前任务状态非法")
    if not isinstance(target, str) or target not in TASK_TRANSITIONS:
        raise ValueError("目标任务状态非法")
    if target not in TASK_TRANSITIONS[current]:
        raise ValueError(f"非法任务状态转移: {current} -> {target}")
    if current == "review" and target == "doing":
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("review 打回到 doing 必须提供非空 reason")
    if target == "done":
        validate_acceptance_evidence(acceptance, evidence)


def validate_task_claim(
    task: dict,
    tasks_by_id: dict,
    *,
    registered_domains: Collection[str] = BUILTIN_DOMAINS,
) -> None:
    """组合领取前的结构、转移、依赖和父任务检查；不修改输入。"""
    validate_task_schema(task)
    validate_task_domain(task, registered_domains=registered_domains)
    validate_task_transition(task["status"], "claimed")
    if task["id"] in task["deps"]:
        raise ValueError("任务不能依赖自身")
    validate_claim_dependencies(task["deps"], tasks_by_id)
    validate_task_parent_relation(task, tasks_by_id)


def validate_task_parent_relation(task: dict, tasks_by_id: dict) -> None:
    """一级任务引用主目标，二级任务引用一级任务；不修改输入。"""
    if not isinstance(task, dict) or type(task.get("level")) is not int:
        raise ValueError("任务须含整数 level")
    if task["level"] not in (1, 2):
        raise ValueError("level 须为 1 或 2")
    task_id = task.get("id")
    _validate_task_id(task_id)
    if not isinstance(tasks_by_id, dict):
        raise ValueError("任务索引须为对象")
    if task["level"] == 1:
        parent_id = task.get("parent")
        if not isinstance(parent_id, str) or _GOAL_ID.fullmatch(parent_id) is None:
            raise ValueError("一级任务 parent 须为 G-四位数字格式")
        goal = tasks_by_id.get(parent_id)
        if not isinstance(goal, dict) or goal.get("id") != parent_id:
            raise ValueError("主目标 parent 不存在或 id 不匹配")
        validate_main_goal(goal)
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
    "trigger", "assess", "decision", "deliver", "followup",
))
BLACKBOARD_GENESIS_HASH = "0" * 64


def _parse_event_time(value: object) -> tuple:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("事件 ts 须为非空 ISO 时间字符串")
    text = value
    if "\x00" in text:
        raise ValueError("事件 ts 不是有效 ISO 时间")
    # fromisoformat 接受任意单字符日期/时间分隔符；此处只接受标准 T 或空格。
    separator_index = None
    if len(text) > 4 and text[:4].isascii() and text[:4].isdigit():
        if text[4:6] == "-W":  # ISO 扩展周日期 YYYY-Www[-D]
            separator_index = 10 if text[8:9] == "-" else 8
        elif text[4:5] == "-" and text[7:8] == "-":  # 扩展日历日期 YYYY-MM-DD
            separator_index = 10
        elif text[4:5] == "W":  # 基本周日期 YYYYWww[D]
            separator_index = 8 if text[7:8].isdigit() else 7
        elif len(text) > 8 and text[:8].isdigit():  # 基本日历日期 YYYYMMDD
            if not text[:8].isascii():
                raise ValueError("事件 ts 不是有效 ISO 时间")
            separator_index = 8
    if (separator_index is not None and len(text) > separator_index
            and text[separator_index] not in ("T", " ")):
        raise ValueError("事件 ts 不是有效 ISO 时间")
    if re.search(r"[+-]\d{2}(?::?\d{2})?[.,]\d+$", text):
        raise ValueError("事件 ts 时区偏移小数必须跟随秒分量")
    offset_match = re.search(
        r"([+-])(\d{2})(?::?(\d{2}))?(?::?(\d{2})(?:[.,](\d+))?)?$", text)
    if offset_match is not None:
        if ((offset_match[3] is not None and int(offset_match[3]) > 59)
                or (offset_match[4] is not None and int(offset_match[4]) > 59)):
            raise ValueError("事件 ts 时区偏移分量超出范围")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("事件 ts 不是有效 ISO 时间") from exc
    if parsed.tzinfo is None:
        raise ValueError("事件 ts 必须带时区")

    # datetime 仅保留微秒；按精确秒数排序，同时保留时间与偏移中的长小数。
    # 省略秒的既有接受路径沿用 fromisoformat 的秒小数解释，仅补回精度。
    local_fraction_match = re.search(
        r"[Tt ]\d{2}(?::?\d{2}){0,2}[.,](\d+)", text)
    offset_match = re.search(
        r"([+-])(\d{2})(?::?(\d{2}))?(?::?(\d{2})(?:[.,](\d+))?)?$", text)
    local_digits = local_fraction_match[1] if local_fraction_match else ""
    offset_digits = (offset_match[5] or "") if offset_match else ""
    precision = max(len(local_digits), len(offset_digits), 16) + 16
    with localcontext(Context(prec=precision, Emax=MAX_EMAX, Emin=MIN_EMIN)) as context:
        local_fraction = (Decimal("0." + local_digits) if local_digits
                          else Decimal(parsed.microsecond).scaleb(-6))
        if offset_match:
            sign = 1 if offset_match[1] == "+" else -1
            offset_whole = (int(offset_match[2]) * 3600
                            + int(offset_match[3] or 0) * 60
                            + int(offset_match[4] or 0))
            offset = Decimal(sign * offset_whole)
            if offset_digits:
                offset += sign * Decimal("0." + offset_digits)
        else:
            delta = parsed.utcoffset()
            offset = Decimal(delta.days * 86400 + delta.seconds)
            offset += Decimal(delta.microseconds).scaleb(-6)
        local_whole = (parsed.date().toordinal() * 86400 + parsed.hour * 3600
                       + parsed.minute * 60 + parsed.second)
        instant = Decimal(local_whole) + local_fraction - offset
        whole_seconds = int(instant.to_integral_value(rounding=ROUND_FLOOR))
        return whole_seconds, instant - whole_seconds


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


def canonical_blackboard_event_hash(event: dict) -> str:
    """按 S1 规则生成事件摘要；只忽略事件自身的 hash 字段。"""
    validate_blackboard_event(event)
    payload = {key: value for key, value in event.items() if key != "hash"}
    try:
        # JSON 编码会把数字等对象键转为字符串；先拒绝以免不同输入共享摘要。
        pending, seen = [payload], set()
        while pending:
            node = pending.pop()
            if not isinstance(node, (dict, list, tuple)) or id(node) in seen:
                continue
            seen.add(id(node))
            if isinstance(node, dict):
                if any(not isinstance(key, str) for key in node):
                    raise ValueError("JSON 对象键须为字符串")
                pending.extend(node.values())
            else:
                pending.extend(node)
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("黑板事件不能按 canonical JSON 编码") from exc
    return hashlib.sha256(encoded).hexdigest()


def validate_blackboard_hash_chain(events: list, expected_head: str = None) -> None:
    """校验从固定 genesis 开始的事件摘要链及可选已保存 head。"""
    validate_blackboard_events(events)
    if expected_head is not None and not _is_sha256_digest(expected_head):
        raise ValueError("黑板 head 须为 64 位小写 SHA256")
    previous = BLACKBOARD_GENESIS_HASH
    for event in events:
        validate_prev_hash_link(event, previous)
        digest = canonical_blackboard_event_hash(event)
        if "hash" in event:
            if not _is_sha256_digest(event["hash"]) or event["hash"] != digest:
                raise ValueError("黑板事件 hash 与 canonical 摘要不匹配")
        previous = digest
    if expected_head is not None and expected_head != previous:
        raise ValueError("黑板 head 与末尾事件摘要不匹配")


def _is_sha256_digest(value: object) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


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
    "session_name", "domain_registration", "session_domain",
    "authorization_mode", "authorization_assessment", "authorization_basis",
    "authorization_matrix",
    "authorization_matrix_assessment", "authorization_basis_assessment",
    "ticket_intent", "task_schema", "task_domain", "main_goal", "task_transition", "test_evidence_value",
    "acceptance_result",
    "acceptance_predicate", "evidence_schema", "acceptance_evidence",
    "claim_dependencies", "task_claim", "task_parent_relation",
    "blackboard_event", "blackboard_event_sequence", "prev_hash_link",
    "blackboard_hash_chain",
    "event_task_reference",
)

CORE_RULE_EXECUTORS = {
    "session_name": validate_session_name,
    "domain_registration": validate_domain_registration,
    "session_domain": validate_session_domain,
    "authorization_mode": validate_authorization_mode,
    "authorization_basis": validate_authorization_basis,
    "authorization_basis_assessment": assess_authorization_with_basis,
    "authorization_matrix": validate_authorization_matrix,
    "authorization_matrix_assessment": assess_authorization_with_matrix,
    "authorization_assessment": assess_authorization,
    "ticket_intent": validate_ticket_intent,
    "task_schema": validate_task_schema,
    "task_domain": validate_task_domain,
    "main_goal": validate_main_goal,
    "task_transition": validate_task_transition,
    "test_evidence_value": validate_passing_test_evidence,
    "acceptance_result": validate_acceptance_result,
    "acceptance_predicate": validate_acceptance_predicate,
    "evidence_schema": validate_evidence_schema,
    "acceptance_evidence": validate_acceptance_evidence,
    "claim_dependencies": validate_claim_dependencies,
    "task_claim": validate_task_claim,
    "task_parent_relation": validate_task_parent_relation,
    "blackboard_event": validate_blackboard_event,
    "blackboard_event_sequence": validate_blackboard_events,
    "prev_hash_link": validate_prev_hash_link,
    "blackboard_hash_chain": validate_blackboard_hash_chain,
    "event_task_reference": validate_event_task_reference,
}


def validate_rule_executor_documentation(spec_text: str) -> None:
    """校验规范中的规则表与核心代码映射一致；不读取文件或执行函数。"""
    if not isinstance(spec_text, str):
        raise ValueError("规范文本须为字符串")
    visible = []
    fence = None
    in_pre = False
    pre_close_pending = False
    in_comment = False

    def closes_pre(line: str) -> bool:
        nonlocal pre_close_pending
        if pre_close_pending:
            line = "</pre" + line
        # 仅 HTML 空白能连接结束标签；Unicode 空白仍是标签文本。
        closing = re.search(r"</pre[ \t\f]*>", line, re.IGNORECASE)
        if closing is not None:
            pre_close_pending = False
            # 结束标签后的注释属于块外内容，其状态须传递到下一行。
            remove_comments(line[closing.end():])
            return True
        # 仅保留待续标记，结束标签之间的空白不累积。
        pre_close_pending = re.search(r"</pre[ \t\f]*$", line, re.IGNORECASE) is not None
        return False

    def find_comment_opening(line: str) -> int:
        cursor = 0
        while True:
            marker = re.search(r"<!--|`+", line[cursor:])
            if marker is None:
                return -1
            start = cursor + marker.start()
            token = marker[0]
            cursor += marker.end()
            escaped = False
            slash = start - 1
            while slash >= 0 and line[slash] == "\\":
                escaped = not escaped
                slash -= 1
            if token == "<!--":
                if not escaped:
                    return start
                continue
            if escaped:
                token = token[1:]
            if not token:
                continue
            # 行内代码仅由长度相同的完整反引号串闭合。
            closing = re.search(rf"(?<!`){re.escape(token)}(?!`)", line[cursor:])
            if closing is not None:
                cursor += closing.end()

    def remove_comments(line: str) -> str:
        nonlocal in_comment
        fragments = []
        while True:
            if in_comment:
                closing = line.find("-->")
                if closing < 0:
                    return "".join(fragments)
                line = line[closing + 3:]
                in_comment = False
            opening = find_comment_opening(line)
            if opening < 0:
                return "".join(fragments) + line
            fragments.append(line[:opening])
            closing = line.find("-->", opening + 4)
            if closing < 0:
                in_comment = True
                return "".join(fragments)
            # 已处理前文只在返回时拼接，避免跨注释合成新的代码界定符。
            line = line[closing + 3:]

    # Markdown 物理换行仅为 CR、LF 或 CRLF；其他分隔符保留为行内文本。
    for line in re.split(r"\r\n?|\n", spec_text):
        if in_pre:
            visible.append("")
            if closes_pre(line):
                in_pre = False
            continue
        if fence is not None:
            marker, length = fence
            if re.fullmatch(rf" {{0,3}}{re.escape(marker)}{{{length},}}[ \t]*", line):
                fence = None
            continue
        # 缩进代码中的标记是字面量；已开启注释仍须读取缩进闭合行。
        if not in_comment and re.match(r"(?: {4}| {0,3}\t)", line):
            visible.append("")
            continue
        raw_heading = not in_comment and re.match(r" {0,3}#{1,2}(?:[ \t]+|$)", line)
        raw_row = not in_comment and re.match(r" {0,3}\|", line)
        raw_pre = not in_comment and re.match(r" {0,3}<pre(?:[ \t\f>]|$)", line, re.IGNORECASE)
        # 围栏起始标记及反引号信息串须在原文中成立。
        raw_opening = None if in_comment else re.match(r" {0,3}(`{3,}|~{3,})", line)
        invalid_backtick_fence = (
            raw_opening is not None and raw_opening[1][0] == "`"
            and "`" in line[raw_opening.end():])
        # 代码块起始行的信息串/属性不参与 HTML 注释解析；已有注释仍优先。
        if in_comment or re.match(
                r" {0,3}(?:`{3,}[^`]*$|~{3,}|<pre(?:[ \t\f>]|$))", line, re.IGNORECASE) is None:
            line = remove_comments(line)
        if not line:
            visible.append("")
            continue
        # 标题标记须在原文中成立，不能由注释删除生成。
        if not raw_heading and re.match(r" {0,3}#{1,2}(?:[ \t]+|$)", line):
            visible.append("")
            continue
        # 注释之前没有行首竖线的文本不能变成规则表行。
        if not raw_row and re.match(r" {0,3}\|", line):
            visible.append("")
            continue
        # 标签名不能由注释删除拼接生成。
        if raw_pre:
            visible.append("")
            in_pre = not closes_pre(line)
            continue
        if raw_opening is not None and not invalid_backtick_fence:
            fence = (raw_opening[1][0], len(raw_opening[1]))
            visible.append("")  # 保留代码块边界，避免两侧表格行被拼接。
            continue
        visible.append(line)
    if fence is not None:
        raise ValueError("规范代码围栏未闭合")
    spec_text = "\n".join(visible)
    heading = "规则与执行者完整性"
    sections = re.split(
        rf"(?m)^ {{0,3}}##[ \t]+{re.escape(heading)}(?:[ \t]+#+)?[ \t]*\r?$", spec_text)
    if len(sections) != 2:
        raise ValueError("规则表章节须存在且唯一")
    section = re.split(r"(?m)^ {0,3}#{1,2}(?:[ \t]+|$)", sections[1], maxsplit=1)[0]
    rows = []
    table_ended = False
    for line in section.split("\n"):
        if re.match(r" {0,3}\|", line):
            if table_ended:
                raise ValueError("规范规则表与代码映射不一致：规则表行须连续，不能跨块拼接")
            rows.append(line.strip())
        elif rows:
            table_ended = True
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
