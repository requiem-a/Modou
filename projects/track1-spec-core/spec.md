# Modou（墨斗）多级 agent 协作规范

共享接口以 CONTRACT.md 为准；本文件随校验库逐步补齐。

## 会话命名与登记
- 主会话名称只能为 `主会话`；一级为 `一级-<领域>`；二级为 `二级-<领域>-<两位数序号>`。
- 领域非空且不得含空白或连字符；完整名称须匹配契约正则，不接受尾随换行。
- 默认领域为架构、开发、测试、审查、文档、运维；扩展领域须登记。
- 启动时须登记名称、父会话、目标、目录，所有层级均拒绝重名。

已实现的格式与重名检查：`validate_session_name(name, existing_names=())`。
成功返回 `None`，格式非法或重名抛出 `ValueError`，不修改已登记名称集合。
已登记名称须通过非字符串 Collection 提供，支持列表、元组、集合、映射键及键视图；字符串/字节串和非集合参数统一抛出 ValueError，避免把子串当作重名匹配。映射仅比较键，不读取会话记录值；组合登记入口 validate_session_domain 复用此检查。
调用方应在写入登记表前传入全部已登记名称；持久化、并发登记和其他登记字段不由此纯函数处理。
领域登记检查由独立接口提供；当前格式检查接受扩展领域名称，不代表已获登记。

正例：`主会话`、`一级-开发`、`二级-测试-01`（名称尚未登记）。
反例：`一级-开 发`、`二级-开发-1`、已登记的 `主会话`。
序号沿用契约 `\d{2}` 的 Unicode 十进制数字语义，不附加 ASCII 限制。

本地验证：`python3 -m unittest discover -s tests`。

## 领域登记
`validate_domain_registration(domain, registered_domains=BUILTIN_DOMAINS)` 分别检查领域格式及登记状态。领域名须非空且不含空白、连字符；扩展领域须由调用方显式加入 list/tuple/set/frozenset 登记集合，该集合与 CONTRACT.md 六个内置领域合并。格式错误、登记集合格式错误或领域未登记均抛出 ValueError；不会因会话名称格式有效而推断领域已登记。正反例见 tests/test_domain_registration.py。

会话登记前可调用 `validate_session_domain(name, existing_names=(), *, registered_domains=BUILTIN_DOMAINS)` 组合格式、重名与领域登记检查。登记集合通过关键字参数显式传入并与内置领域合并；主会话无领域，仅检查名称与重名，不查询领域集合。函数成功返回 None，失败抛出 ValueError，不修改输入或读取文件。正例为默认开发领域或显式登记的数据领域；未登记的数据领域为反例，见 tests/test_session_domain.py。

## 自动化授权配置入口
流水线见 AUTOMATION.md：触发→授权→建票→分派→执行→验证→交付→跟进。
配置入口 `validate_authorization_mode(mode="observe")` 校验并返回合法模式；缺省返回 observe。
仅接受精确的 off、observe、auto；非法值抛出 ValueError，不去除空白、不转换大小写、不将 null 当默认值。
正例：省略参数返回 observe，传入 auto 返回 auto；反例：AUTO、null、尾随空白，见 tests/test_authorization_modes.py。
此函数仅校验模式配置，须结合下述评估决策；不能仅凭配置有效就开工。

## 自动化流水线与本轨边界
触发→授权→建票→分派→执行→验证→交付→跟进由流程层编排；本库提供逐步可调用的纯函数门，不启动进程、不修改状态文件。
授权使用 assess_authorization_with_basis，只有 execute 可继续；would-accept 仅记录观察事件。建票使用 validate_ticket_intent，再校验任务 schema；auth 字段需显式调用授权门，不能仅凭任务卡 schema 合法认定已授权。主会话分派至一级，再由一级分至二级，领取使用 validate_task_claim 检查主目标/父任务/依赖与领域。执行中的状态转移使用 validate_task_transition；review→done 必须通过按 cmd 关联的验收谓词和证据快照，失败交由流程层打回/重试或升级。
交付和跟进分别记录 deliver/followup 事件，使用 validate_event_task_reference 校验任务引用，使用 canonical_blackboard_event_hash 和 validate_blackboard_hash_chain 校验留痕；事件类型校验不自动授权交付，也不验证外部产物存在。持久化追加、head 原子更新、session/domain 文件读取、隔离目录、路由、Watchdog 与报告/PR 属于其他轨；本轨不宣称实现无人值守运行器。集成正反例见 tests/test_s1_workflow.py，覆盖授权→分层领取→验收失败/成功→交付跟进摘要及篡改拒绝。

## 授权评估决策
`assess_authorization(mode="observe", *, explicit_instruction=False, rule_accepted=False)` 返回 `execute`、`would-accept` 或 `reject`，不执行任务、不写黑板。
off 只在明确指令时放行；observe 对明确指令或规则通过的候选只返回 would-accept，调用方不得据此执行；auto 只在预设规则评估通过时放行。
调用方须确认明确指令来源，并用人预先写明的规则评估请求后传入 rule_accepted；本函数不验证来源或代替规则匹配。
标志必须是布尔值；正反例覆盖全部 12 种模式与标志组合，见 tests/test_authorization_assessment.py。事件留痕由调用方记录，以保持核心函数无副作用。

`validate_authorization_basis(auth, *, reversible, human_approvers=())` 按 S1 裁决要求 auth 包含 mode、rule_id、approved_by；模式精确匹配 off/observe/auto，后两项须为字符串。可逆操作允许空字符串；reversible 须为严格布尔值。不可逆操作在任何模式（包括 auto）下均要求 approved_by 非空且精确匹配调用方提供的可信真人集合，缺省空集合拒绝。集合支持 list/tuple/set/frozenset，成员均须为非空字符串；不修改输入，非法值抛出 ValueError。集合来源及真人身份认证由调用方负责，此函数不证明身份，也不替代授权评估；组合执行门见 assess_authorization_with_basis。正反例见 tests/test_s1_authorization_basis.py。

## 票据目标与验收字段
`validate_ticket_intent(title, acceptance)` 校验 CONTRACT.md 已定义的标题和验收标准，成功返回 None，非法值抛出 ValueError，不修改输入。
title 必须是非空字符串；acceptance 支持非空的旧字符串数组或 DECISIONS.md 的 S1 谓词对象数组，不能混用，任一非法谓词均拒绝。纯空白按空值拒绝，不裁剪合法字符串、不自动将旧文本转换成命令。正反例见 tests/test_ticket_intent.py 及 tests/test_task_schema.py。
任务卡 schema 及领取入口复用此检查，S1 对象谓词可经建票、领取、review→done 证据门完成验证；旧字符串数组仅保留基础读取/领取兼容，完成前须由调用方显式迁移为谓词，不能绕过 done 门。授权依据可经独立的 validate_authorization_basis 校验；执行放行使用下述 S1 组合授权门。

迁移示例：调用方将旧标准 `["测试通过", "报告已生成"]` 显式改为 `[{"cmd":"local-check","expect_contains":"测试通过"},{"cmd":"report-check","expect_contains":"报告已生成"}]`，两项默认要求退出码 0。仅迁移一项会留下混合数组，建票检查和完成门均拒绝。
迁移后按每条原文 cmd 提供证据；缺少测试或报告结果、命令错配、报告非零退出或输出不符均拒绝完成，保留 review 后重试，补齐满足全部谓词的结果才通过。现有集成正反例及输入不变性检查见 tests/test_s1_workflow.py 的 test_legacy_task_needs_explicit_predicate_migration_before_done。

## 任务卡结构校验
按 DECISIONS.md，主目标身份由 `validate_main_goal(goal)` 单独检查：goal 须为对象、id 符合 `G-` 加四位数字、level 为精确整数 0、owner 为 `主会话`；允许额外字段。成功返回 None，失败抛 ValueError，不修改输入。该 helper 只校验裁决中明确的身份字段，不替主目标补写未裁决的任务卡 schema。正反例见 tests/test_main_goal.py。
`validate_task_domain(task, *, registered_domains=BUILTIN_DOMAINS)` 组合任务卡 schema、领域登记和 owner 领域/层级一致性检查；成功返回 None，失败抛出 ValueError。主会话没有领域，不能作为任务 owner；level=1 必须由一级会话负责，level=2 必须由二级会话负责，即使同领域也拒绝跨层分派。基础 schema 仅检查 owner 命名，分派和领取入口执行层级门。扩展领域由调用方显式传入登记集合，并与内置领域合并；不读取文件或修改输入。正例为已登记开发领域并由开发会话负责的任务；反例为未登记领域或 domain/owner 不一致，见 tests/test_task_domain.py。
`validate_task_schema(task)` 检查 CONTRACT.md 列出的全部必填字段及基础类型；成功返回 None，失败抛出 ValueError，不修改输入。
id/deps 使用 T-四位数字格式；按 DECISIONS.md，一级 parent 使用 G-四位数字，二级 parent 使用 T-四位数字。parent 在基础结构检查中允许 null，关系与领取入口会拒绝；level 仅接受整数 1 或 2（拒绝布尔值）；owner 使用会话命名校验；状态使用契约六种状态。额外字段保留，供授权依据、evidence 等扩展使用。
任务父子层级存在性、依赖是否完成、状态转移及 done evidence 门由独立校验负责。正反例见 tests/test_task_schema.py。

## 任务状态转移
`validate_task_transition(current, target, *, reason=None, acceptance=None, evidence=None)` 依照 CONTRACT.md 拒绝非法转移；成功返回 None。review→doing 须非空 reason；review→done 须显式提供 S1 acceptance 谓词数组和 evidence 快照，并通过 validate_acceptance_evidence。缺证据、缺验收项或任一谓词不符均拒绝；证据不能绕过状态机。其他合法转移不需要证据。函数不修改输入，正反例见 tests/test_task_transitions.py。

每层任务都按自身声明的 acceptance 验收。例如一级父任务要求 `domain-check` 返回 0 且输出包含“领域通过”时，缺少该命令证据、退出码非零或输出不符均拒绝完成，二级子任务已 done 且 `unit-check` 成功不改变判断；补齐满足父任务谓词的领域证据后才通过完成门。关系校验与状态转移的集成正反例见 tests/test_s1_workflow.py 的 test_parent_completion_requires_declared_domain_command_evidence。

完成门成功返回 None，不能把返回值当作布尔许可；应在调用正常结束后才构造下一状态，抛出 ValueError 时保留原状态并进入打回/重试流程。下面的 helper 返回目标状态，调用方在校验通过后更新本地 task 对象，不写文件或黑板；证据由调用方实际执行后提供。重试须读取当前状态，已完成任务即使证据有效也不能再次转为 done。

```python
from agentspec_core import validate_task_transition

def completion_target(current, acceptance, evidence):
    validate_task_transition(current, "done", acceptance=acceptance, evidence=evidence)
    return "done"

acceptance = [{"cmd": "local-check", "expect_contains": "通过"}]
evidence = [{"cmd": "local-check", "exit": 0, "output_tail": "检查通过"}]
task = {"status": "review"}
next_status = completion_target(task["status"], acceptance, evidence)
task["status"] = next_status
```

## 测试证据值检查
`validate_passing_test_evidence(command, exit_code)` 检查单条测试证据的值：命令为非空字符串、退出码为精确整数 0；非零退出码、布尔值或错误类型均抛出 ValueError。不执行命令、不规定 evidence 的存储结构。
此函数仅检查退出码为 0 的单条成功测试记录；S1 done 门按 DECISIONS.md 的谓词及 cmd 对应证据执行，可显式期望非零退出码。状态转移通过关键字参数接收验收与证据；此处 helper 的既有语义不变。正反例见 tests/test_done_evidence.py 与 tests/test_task_transitions.py。

## Claim 依赖门
领取任务前调用 `validate_claim_dependencies(dependencies, tasks_by_id)`。每个依赖 id 必须存在于任务索引且对应状态为 done；缺失、非对象记录或其他状态均抛出 ValueError。无依赖允许通过。函数仅读取输入，不修改任务状态；正反例见 tests/test_claim_dependencies.py。
依赖记录的 id 必须与索引键及请求的依赖 id 一致，缺失或错配时拒绝领取；避免把其他任务的 done 状态当作当前依赖已完成。领取组合入口同样执行此检查，见 tests/test_task_claim.py。

验收→后续领取的衔接示例使用同一任务对象和索引：前置任务完成门通过后，索引记录仍为 review 时，依赖它的后续任务领取仍被拒绝；流程层记录 done 后，再用该索引校验后续领取即可通过。两次领取校验均不修改任务索引，正反例见 tests/test_s1_workflow.py 的 test_authorized_hierarchy_acceptance_and_delivery_audit；冲突快照的权威来源继续见 PROGRESS.md 的契约疑问 6。

## 任务领取校验入口
`validate_task_claim(task, tasks_by_id, *, registered_domains=BUILTIN_DOMAINS)` 组合任务卡 schema、领域登记与 owner 一致性、pending→claimed 转移、依赖完成及父任务关系检查，并拒绝直接自依赖；成功返回 None，失败抛出 ValueError。扩展领域清单由调用方显式传入，不读取文件。
二级任务领取时须有 ID 一致且 level=1 的父任务；即使无依赖也不能绕过父任务检查。正例为合法父任务下无依赖或全部依赖 done；反例包括缺失字段、重复领取、依赖未完成、父任务缺失/层级错误或自指，见 tests/test_task_claim.py。
一级任务领取时必须引用存在且通过主目标身份校验的 G-四位数字记录。函数不执行领取或持久化；授权决策由 assess_authorization 处理。

## 任务 parent 校验
`validate_task_parent_relation(task, tasks_by_id)` 校验任务自身 id 格式；对 level=2 要求 parent id 存在于索引，且父记录 id 一致、level=1，并拒绝 parent 自指。对 level=1 要求 G-四位数字 parent 存在、记录 id 一致、level 为精确整数 0、owner 为主会话。函数只读输入，正反例见 tests/test_task_parent.py，领取集成见 tests/test_task_claim.py。

parent 表示拆分归属，deps 表示完成前置条件；父任务可在 doing/review 时分派二级任务。把父任务显式列入 deps 后，其记录也必须为 done。正常领域拆分无需自动把 parent 复制到 deps；以下示例仅展示通过授权门后的领取校验，不执行或持久化领取。正反例见 tests/test_task_claim.py 的父任务/依赖组合测试。

```python
from agentspec_core import validate_task_claim

child = dict(id="T-0002", title="检查本步产物", level=2, domain="开发",
             owner="二级-开发-01", parent="T-0001", deps=[], status="pending",
             acceptance=[{"cmd": "python3 -B -m unittest discover -s tests",
                          "expect_exit": 0, "expect_contains": "OK"}],
             created_at="2026-12-16T00:00:00Z")
parent = dict(child, id="T-0001", title="领域任务", level=1, owner="一级-开发",
              parent="G-0001", status="doing")
tasks_by_id = {parent["id"]: parent}
validate_task_claim(child, tasks_by_id)  # 父任务执行中，子任务仍可领取
```

## 黑板事件校验
`validate_blackboard_event(event)` 校验 ts、session、type、task、msg、prev_hash 六个必填字段；事件类型采用 CONTRACT.md 原九种枚举及 DECISIONS.md 扩展的 trigger、assess、decision、deliver、followup，须精确匹配，task 可为 null 或 T-四位数字，ts 必须带时区的 ISO 时间字符串，时区偏移的分钟和秒分量须小于 60，偏移小数只能跟随秒分量，prev_hash 为非空字符串。`validate_blackboard_events(events)` 逐条校验并拒绝时间倒退，允许相同时间戳；时间精度运算使用独立 Decimal 上下文，不继承调用方指数范围或陷阱设置。`validate_prev_hash_link(event, expected_prev_hash)` 比较链接值与调用方提供的前一事件摘要。正反例见 tests/test_blackboard_events.py 与 tests/test_event_task_reference.py。
时间戳按原文校验，拒绝首尾空白或任何 NUL 字符；日历日期与周日期均支持基本和扩展写法，周日期可省略日字段，日期与时间仅接受 `T` 或 ASCII 空格分隔。单事件、序列和哈希链入口执行相同词法检查，自动化事件采集方可直接捕获 ValueError 进入既有失败处理路径。
正例：`2026W51T000000Z`、`2026-W51 00:00:00Z`；反例：`2026-W51X00:00:00Z`、时间戳尾随空格或 NUL。已有正反例与输入不变性回归见 tests/test_blackboard_events.py 的周日期、outer_whitespace 和 timestamp_nul 用例。

`canonical_blackboard_event_hash(event)` 按 DECISIONS.md 的 S1 规则复制事件并移除 `hash` 字段，以 sort_keys、紧凑分隔符、ensure_ascii=False 编成 UTF-8 JSON，再返回 SHA256 十六进制摘要；其他字段（包括 prev_hash）均参与摘要。`validate_blackboard_hash_chain(events, expected_head=None)` 从 64 个零字符 genesis 开始逐条校验 prev_hash 与摘要，可校验事件自带 hash 及持久化 head；不执行 I/O。事件 schema 或 JSON 编码失败（含编码器递归上限异常）时统一抛出 ValueError；不修改输入。正反例见 tests/test_blackboard_events.py。

事件 type 必须为字符串；数组或对象等非法值统一抛出 ValueError，单条与序列入口行为一致，调用方可沿用校验失败处理路径。边界正反例见 tests/test_blackboard_events.py。
空哈希链允许省略 head 或提供 genesis；其他 head 均拒绝。提供的 head 及事件自带 hash 须为 64 位小写十六进制摘要且匹配计算结果；显式 null 事件 hash 不能作为省略处理。校验成功与失败均不修改事件数组。

下面只演示生成与校验摘要，不写文件。真实 check 应把独立保存的可信 `.agent/blackboard.head` 值作为 expected_head；不能从待检查的末条事件重新生成 head 后声称验证了历史完整性。示例用首次生成时保存的变量模拟可信 head，测试见 tests/test_documentation_examples.py。

```python
from agentspec_core import (
    BLACKBOARD_GENESIS_HASH, canonical_blackboard_event_hash,
    validate_blackboard_hash_chain,
)

event = dict(ts="2026-12-16T00:00:00Z", session="主会话", type="note",
             task=None, msg="自动化校验记录", prev_hash=BLACKBOARD_GENESIS_HASH)
event["hash"] = canonical_blackboard_event_hash(event)
trusted_head = event["hash"]
events = [event]
validate_blackboard_hash_chain(events, expected_head=trusted_head)
```

## 事件关联任务检查
`validate_event_task_reference(event, tasks_by_id)` 校验事件格式；task 非 null 时，索引中必须存在 ID 一致且通过任务卡 schema 校验的记录。成功返回 None，失败抛出 ValueError，不修改输入。
历史 claim 事件可以关联当前已 done 的任务；本函数检查引用与当前任务结构，不假定事件发生前后的状态快照，也不回放事件。正反例见 tests/test_event_task_reference.py。

## 规则与执行者完整性
下表是本轨已实现的核心检查；执行者为 Python 校验函数。`CORE_REQUIRED_RULES` 独立列出规则，`CORE_RULE_EXECUTORS` 保存函数引用；`validate_rule_executor_map(list(CORE_REQUIRED_RULES), CORE_RULE_EXECUTORS)` 拒绝缺项、空规则名和不可调用执行者。允许新增合法扩展，函数不调用执行者、不修改输入；它只验证绑定，不能证明每条业务规则均已执行。正反例见 tests/test_rule_executor_map.py。

| 规则 | 代码执行者 |
| --- | --- |
| session_name | validate_session_name |
| domain_registration | validate_domain_registration |
| session_domain | validate_session_domain |
| authorization_mode | validate_authorization_mode |
| authorization_basis | validate_authorization_basis |
| authorization_basis_assessment | assess_authorization_with_basis |
| authorization_matrix | validate_authorization_matrix |
| authorization_matrix_assessment | assess_authorization_with_matrix |
| authorization_assessment | assess_authorization |
| ticket_intent | validate_ticket_intent |
| task_schema | validate_task_schema |
| task_domain | validate_task_domain |
| main_goal | validate_main_goal |
| task_transition | validate_task_transition |
| test_evidence_value | validate_passing_test_evidence |
| acceptance_result | validate_acceptance_result |
| acceptance_predicate | validate_acceptance_predicate |
| evidence_schema | validate_evidence_schema |
| acceptance_evidence | validate_acceptance_evidence |
| claim_dependencies | validate_claim_dependencies |
| task_claim | validate_task_claim |
| task_parent_relation | validate_task_parent_relation |
| blackboard_event | validate_blackboard_event |
| blackboard_event_sequence | validate_blackboard_events |
| prev_hash_link | validate_prev_hash_link |
| blackboard_hash_chain | validate_blackboard_hash_chain |
| event_task_reference | validate_event_task_reference |

此映射仅是库内 Python 元数据，不定义共享持久化 schema 或 CLI 命令；S1 done 门、一级主目标关系、哈希链及授权依据独立校验已实现，授权依据与模式/矩阵执行决策已通过独立组合门衔接。

`validate_rule_executor_documentation(spec_text)` 校验本章节的两列表格与实际代码绑定一致，拒绝漏项、重复规则、未知规则、错误函数名和无效表格；章节须使用完整行的二级标题，允许行尾空格/制表符及 CRLF，正文中提及标题或标题加后缀不算该章节；反引号/波浪号代码围栏中的标题及表格均不作为正式规则映射，围栏必须闭合且闭合标记须使用相同字符、长度不少于开启围栏。未闭合围栏会抛出 ValueError，避免截断后续规则章节导致完整性检查漏过。成功返回 None，失败抛出 ValueError，不读写文件。正反例见 tests/test_rule_executor_documentation.py。

## 可逆性授权矩阵配置
`validate_authorization_matrix(matrix)` 校验调用方提供的 Python 配置：三行精确为 off、observe、auto，每行两列精确为 reversible、irreversible，六格均为布尔值；缺项、未知项、错误类型或 observe 任一格为 True 时抛出 ValueError，成功返回 None，不修改输入。
例如三行都配置 `{"reversible": False, "irreversible": False}` 可通过校验；缺少 auto 行或 observe 允许执行是反例。完整正反例见 tests/test_authorization_matrix.py。
格值表示调用方的类别许可配置；off/auto 的值由人预先配置，本函数不填默认策略、不证明预授权来源，不取代 assess_authorization 的明确指令/规则评估，也不定义共享持久化字段。

## 授权矩阵与决策组合
`assess_authorization_with_matrix(matrix, *, reversible, mode="observe", explicit_instruction=False, rule_accepted=False)` 校验矩阵和严格布尔分类后，复用原授权决策；仅当原决策为 execute 且对应类别格为 True 才返回 execute，否则该执行请求返回 reject。原 reject 保持拒绝，observe 仍只返回 would-accept 或 reject，保留观察记录语义。
例如 auto 下规则通过且 reversible 格为 True 时，可逆请求返回 execute；同一请求规则未通过或该格为 False 时返回 reject。分类必填，不推断操作是否可逆；矩阵由调用方提供，无内置放行策略。函数不执行或记录事件；observe 返回 would-accept 供流程层留痕。完整组合正反例见 tests/test_authorization_matrix_assessment.py。

## 独立验收谓词助手
`validate_acceptance_evidence(acceptance, evidence)` 校验非空 S1 谓词数组及证据快照，并按 cmd 原文精确关联；每条谓词的 expect_exit（默认 0）必须匹配，expect_contains 使用字面子串检查，不是正则。缺证据、退出码或输出不符均抛出 ValueError；成功返回 None，不修改输入。同一 cmd 可有多条谓词且必须同时成立；证据快照中重复 cmd 因有歧义被拒绝，重试历史的结果选择由调用方明确。正反例见 tests/test_s1_acceptance_evidence.py；该校验已接入 review→done 转移。
S1 裁决字段校验：`validate_acceptance_predicate` 接受 `{cmd, expect_exit=0, expect_contains?}`，`validate_evidence_schema` 接受 `{cmd, exit, output_tail}`。cmd 须非空且无 NUL；退出码须为精确整数；expect_contains 提供时须为字符串（可为空，省略表示无此条件），output_tail 必填且可为空。保留扩展字段、不补写默认值；成功返回 None，错误抛出 ValueError。证据可记录非零退出码，schema 通过不代表验收通过；cmd 关联验收门已接入 review→done。正反例见 tests/test_s1_acceptance_schema.py。
验收命令及成功测试证据的命令均不得含 NUL（U+0000），含有时抛出 ValueError；避免无法交给进程启动接口的命令被接受为证据。此检查不限制输出数据中的 NUL，也不检查命令存在性或实际执行结果来源。正反例见 tests/test_done_evidence.py 与 tests/test_acceptance_result.py。
`validate_acceptance_result(command, exit_code, output, *, expected_exit_code=0, output_pattern=None, max_command_chars=None, max_output_chars=None, max_pattern_chars=None)` 检查已采集的结果：命令非空、实际/期望退出码为严格整数且相等；参数类型与配置上限先校验，退出码不符时拒绝且不编译或匹配正则。输出须为字符串，提供模式时用 Python 正则 search 匹配，不自动开启多行或 dotall 标志。锚点和零宽断言遵循 Python re 语义；无效及超范围重复次数等正则配置抛出 ValueError。成功返回 None。
例如 `validate_acceptance_result("python3 check.py", 0, "通过: 12", output_pattern=r"通过: \d+")` 成功；退出码 1 或输出不匹配则失败。正反例见 tests/test_acceptance_result.py。
可选 max_command_chars、max_output_chars 与 max_pattern_chars 是非负整数上限，按 Python 字符数计算，边界值包含在内；超过上限在正则编译或匹配前拒绝。None 表示调用方不在此 helper 设置上限；无人值守入口应设置符合自身预算的有限上限，避免超大输入占用资源。
Python 标准库 `re` 不提供匹配超时；长度上限能限制输入规模，但不能保证恶意或病态正则的 CPU 时间上界。编译或匹配发生递归深度错误时转换为 ValueError。output_pattern 应来自可信的预配置规则；调用方应设置有限的命令、输出和模式上限。若规则来自不可信来源，须由调用方在可终止的隔离执行层中匹配，本纯函数不宣称具备硬超时或完整 ReDoS 防护。
此函数不执行命令，调用方负责提供对应执行结果；显式期望非零可表达负例测试，不能替代退出码必须为 0 的成功证据值检查。任务卡 acceptance 已支持 S1 对象谓词并保留旧字符串数组读取兼容；完成必须使用 S1 谓词和按 cmd 对应的证据。

## S1 组合授权门
`assess_authorization_with_basis(auth, matrix, *, reversible, human_approvers=(), explicit_instruction=False, rule_accepted=False)` 先校验 S1 授权依据及真人审批，再复用模式与矩阵决策；模式仅取 auth.mode，返回 execute、would-accept 或 reject，不执行动作或写文件。不可逆操作缺少可信真人审批时抛出 ValueError，即使规则通过、矩阵允许或模式为 auto 也不能放行；非法依据在观察或拒绝路径同样报错。真人审批仅满足必要条件，仍须通过原有明确指令/规则和类别许可；observe 始终不执行。合法可逆操作无需真人审批。调用方负责可信真人集合及规则匹配来源，rule_id 为留痕字符串，本函数不认证身份或执行规则。正反例及输入不变性见 tests/test_s1_authorization_gate.py。

下面是可逆任务的配置示例，矩阵由调用方提供。返回值是非空字符串，不能使用 `if decision:` 判断放行；必须精确比较 `execute`。示例只计算是否可分派，不执行动作；真实流程须从可信预设规则取得 rule_accepted。

```python
from agentspec_core import assess_authorization_with_basis

matrix = {
    "off": {"reversible": False, "irreversible": False},
    "observe": {"reversible": False, "irreversible": False},
    "auto": {"reversible": True, "irreversible": False},
}

def can_dispatch_reversible(auth, *, rule_accepted=False):
    decision = assess_authorization_with_basis(
        auth, matrix, reversible=True, rule_accepted=rule_accepted)
    return decision == "execute"

auth = {"mode": "observe", "rule_id": "local-check", "approved_by": ""}
should_dispatch = can_dispatch_reversible(auth, rule_accepted=True)  # False
```
