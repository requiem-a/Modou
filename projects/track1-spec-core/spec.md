# 多级 agent 协作规范

共享接口以 CONTRACT.md 为准；本文件随校验库逐步补齐。

## 会话命名与登记
- 主会话名称只能为 `主会话`；一级为 `一级-<领域>`；二级为 `二级-<领域>-<两位数序号>`。
- 领域非空且不得含空白或连字符；完整名称须匹配契约正则，不接受尾随换行。
- 默认领域为架构、开发、测试、审查、文档、运维；扩展领域须登记。
- 启动时须登记名称、父会话、目标、目录，所有层级均拒绝重名。

已实现的格式与重名检查：`validate_session_name(name, existing_names=())`。
成功返回 `None`，格式非法或重名抛出 `ValueError`，不修改已登记名称集合。
调用方应在写入登记表前传入全部已登记名称；持久化、并发登记和其他登记字段不由此纯函数处理。
领域登记检查将在独立接口实现；当前格式检查接受扩展领域名称，不代表已获登记。

正例：`主会话`、`一级-开发`、`二级-测试-01`（名称尚未登记）。
反例：`一级-开 发`、`二级-开发-1`、已登记的 `主会话`。
序号沿用契约 `\d{2}` 的 Unicode 十进制数字语义，不附加 ASCII 限制。

本地验证：`python3 -m unittest discover -s tests`。

## 自动化授权配置入口
流水线见 AUTOMATION.md：触发→授权→建票→分派→执行→验证→交付→跟进。
配置入口 `validate_authorization_mode(mode="observe")` 校验并返回合法模式；缺省返回 observe。
仅接受精确的 off、observe、auto；非法值抛出 ValueError，不去除空白、不转换大小写、不将 null 当默认值。
正例：省略参数返回 observe，传入 auto 返回 auto；反例：AUTO、null、尾随空白，见 tests/test_authorization_modes.py。
此函数仅校验模式配置，须结合下述评估决策；不能仅凭配置有效就开工。

## 授权评估决策
`assess_authorization(mode="observe", *, explicit_instruction=False, rule_accepted=False)` 返回 `execute`、`would-accept` 或 `reject`，不执行任务、不写黑板。
off 只在明确指令时放行；observe 对明确指令或规则通过的候选只返回 would-accept，调用方不得据此执行；auto 只在预设规则评估通过时放行。
调用方须确认明确指令来源，并用人预先写明的规则评估请求后传入 rule_accepted；本函数不验证来源或代替规则匹配。
标志必须是布尔值；正反例覆盖全部 12 种模式与标志组合，见 tests/test_authorization_assessment.py。事件留痕由调用方记录，以保持核心函数无副作用。

## 票据目标与验收字段
`validate_ticket_intent(title, acceptance)` 校验 CONTRACT.md 已定义的标题和验收标准，成功返回 None，非法值抛出 ValueError，不修改输入。
title 必须是非空字符串；acceptance 必须是至少一项非空字符串的数组。纯空白按空值拒绝，合法字符串不被裁剪。正反例见 tests/test_ticket_intent.py。
这是建票阶段的字段检查，不能代替完整任务卡、授权依据或 done 门校验；AUTOMATION.md 要求的授权依据字段名、类型及关联方式尚待共享契约明确。

## 任务卡结构校验
`validate_task_schema(task)` 检查 CONTRACT.md 列出的全部必填字段及基础类型；成功返回 None，失败抛出 ValueError，不修改输入。
id/parent/deps 使用 T-四位数字格式；parent 结构上允许 null；level 仅接受整数 1 或 2（拒绝布尔值）；owner 使用会话命名校验；状态使用契约六种状态。额外字段保留，供授权依据、evidence 等扩展使用。
任务父子层级存在性、依赖是否完成、状态转移及 done evidence 门由独立校验负责。正反例见 tests/test_task_schema.py。

## 任务状态转移
`validate_task_transition(current, target, reason=None)` 依照 CONTRACT.md 的有限状态机拒绝非法转移；成功返回 None。review→doing 表示打回，必须附非空字符串 reason；其他合法转移不要求 reason。函数只校验转移，不修改任务卡。正反例见 tests/test_task_transitions.py。

## 测试证据值检查
`validate_passing_test_evidence(command, exit_code)` 检查单条测试证据的值：命令为非空字符串、退出码为精确整数 0；非零退出码、布尔值或错误类型均抛出 ValueError。不执行命令、不规定 evidence 的存储结构。
契约要求每条 acceptance 都有 evidence，但尚未定义 evidence 字段名、与验收项的关联结构，也未定义 done 转移函数如何接收任务卡。本模块暂不宣称此函数已实现完整 done 门；字段关联及状态机集成待契约明确。正反例见 tests/test_done_evidence.py。

## Claim 依赖门
领取任务前调用 `validate_claim_dependencies(dependencies, tasks_by_id)`。每个依赖 id 必须存在于任务索引且对应状态为 done；缺失、非对象记录或其他状态均抛出 ValueError。无依赖允许通过。函数仅读取输入，不修改任务状态；正反例见 tests/test_claim_dependencies.py。
依赖记录的 id 必须与索引键及请求的依赖 id 一致，缺失或错配时拒绝领取；避免把其他任务的 done 状态当作当前依赖已完成。领取组合入口同样执行此检查，见 tests/test_task_claim.py。

## 任务领取校验入口
`validate_task_claim(task, tasks_by_id)` 组合任务卡 schema、pending→claimed 转移、依赖完成及父任务关系检查，并拒绝直接自依赖；成功返回 None，失败抛出 ValueError。
二级任务领取时须有 ID 一致且 level=1 的父任务；即使无依赖也不能绕过父任务检查。正例为合法父任务下无依赖或全部依赖 done；反例包括缺失字段、重复领取、依赖未完成、父任务缺失/层级错误或自指，见 tests/test_task_claim.py。
函数不执行领取或持久化；授权决策由 assess_authorization 处理，一级任务的主目标表示仍待契约明确。

## 二级任务 parent 校验
`validate_task_parent_relation(task, tasks_by_id)` 校验任务自身 id 格式；对 level=2 要求 parent id 存在于索引，且父记录 id 一致、level=1，并拒绝 parent 与任务自身 id 相同。level=1 时本函数不推断主目标表示。函数只读输入，正反例见 tests/test_task_parent.py。

## 黑板事件校验
`validate_blackboard_event(event)` 校验 ts、session、type、task、msg、prev_hash 六个必填字段；事件类型采用 CONTRACT.md 的九种枚举，task 可为 null 或 T-四位数字，ts 必须带时区的 ISO 时间字符串，prev_hash 为非空字符串。`validate_blackboard_events(events)` 逐条校验并拒绝时间倒退，允许相同时间戳。`validate_prev_hash_link(event, expected_prev_hash)` 比较链接值与调用方提供的前一事件摘要。正反例见 tests/test_blackboard_events.py。
哈希算法、摘要序列化规则及首条事件的初始 prev_hash 值尚未定义；核心库不生成摘要，也不假定 genesis 值。

事件 type 必须为字符串；数组或对象等非法值统一抛出 ValueError，单条与序列入口行为一致，调用方可沿用校验失败处理路径。边界正反例见 tests/test_blackboard_events.py。

## 事件关联任务检查
`validate_event_task_reference(event, tasks_by_id)` 校验事件格式；task 非 null 时，索引中必须存在 ID 一致且通过任务卡 schema 校验的记录。成功返回 None，失败抛出 ValueError，不修改输入。
历史 claim 事件可以关联当前已 done 的任务；本函数检查引用与当前任务结构，不假定事件发生前后的状态快照，也不回放事件。正反例见 tests/test_event_task_reference.py。

## 规则与执行者完整性
下表是本轨已实现的核心检查；执行者为 Python 校验函数。`CORE_REQUIRED_RULES` 独立列出规则，`CORE_RULE_EXECUTORS` 保存函数引用；`validate_rule_executor_map(list(CORE_REQUIRED_RULES), CORE_RULE_EXECUTORS)` 拒绝缺项、空规则名和不可调用执行者。允许新增合法扩展，函数不调用执行者、不修改输入；它只验证绑定，不能证明每条业务规则均已执行。正反例见 tests/test_rule_executor_map.py。

| 规则 | 代码执行者 |
| --- | --- |
| session_name | validate_session_name |
| authorization_mode | validate_authorization_mode |
| authorization_matrix | validate_authorization_matrix |
| authorization_matrix_assessment | assess_authorization_with_matrix |
| authorization_assessment | assess_authorization |
| ticket_intent | validate_ticket_intent |
| task_schema | validate_task_schema |
| task_transition | validate_task_transition |
| test_evidence_value | validate_passing_test_evidence |
| claim_dependencies | validate_claim_dependencies |
| task_claim | validate_task_claim |
| task_parent_relation | validate_task_parent_relation |
| blackboard_event | validate_blackboard_event |
| blackboard_event_sequence | validate_blackboard_events |
| prev_hash_link | validate_prev_hash_link |
| event_task_reference | validate_event_task_reference |

此映射仅是库内 Python 元数据，不定义共享持久化 schema 或 CLI 命令。完整 done 门、哈希链生成、一级主目标关系和授权依据仍待契约明确。

`validate_rule_executor_documentation(spec_text)` 校验本章节的两列表格与实际代码绑定一致，拒绝漏项、重复规则、未知规则、错误函数名和无效表格；成功返回 None，失败抛出 ValueError，不读写文件。测试读取项目 spec.md，并用变更后的副本覆盖正反例，见 tests/test_rule_executor_documentation.py。

## 可逆性授权矩阵配置
`validate_authorization_matrix(matrix)` 校验调用方提供的 Python 配置：三行精确为 off、observe、auto，每行两列精确为 reversible、irreversible，六格均为布尔值；缺项、未知项、错误类型或 observe 任一格为 True 时抛出 ValueError，成功返回 None，不修改输入。
例如三行都配置 `{"reversible": False, "irreversible": False}` 可通过校验；缺少 auto 行或 observe 允许执行是反例。完整正反例见 tests/test_authorization_matrix.py。
格值表示调用方的类别许可配置；off/auto 的值由人预先配置，本函数不填默认策略、不证明预授权来源，不取代 assess_authorization 的明确指令/规则评估，也不定义共享持久化字段。

## 授权矩阵与决策组合
`assess_authorization_with_matrix(matrix, *, reversible, mode="observe", explicit_instruction=False, rule_accepted=False)` 校验矩阵和严格布尔分类后，复用原授权决策；仅当原决策为 execute 且对应类别格为 True 才返回 execute，否则该执行请求返回 reject。原 reject 保持拒绝，observe 仍只返回 would-accept 或 reject，保留观察记录语义。
例如 auto 下规则通过且 reversible 格为 True 时，可逆请求返回 execute；同一请求规则未通过或该格为 False 时返回 reject。分类必填，不推断操作是否可逆；矩阵由调用方提供，无内置放行策略。函数不执行或记录事件；observe 返回 would-accept 供流程层留痕。完整组合正反例见 tests/test_authorization_matrix_assessment.py。
