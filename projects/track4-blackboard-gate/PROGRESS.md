# PROGRESS

- S1-READY
- 主智能体验收（2026-12-20）：裁决 9 decision/supersede 已逐项通过；定向 `test_s1_closure` + `test_blackboard` 30 项、全量 `python3 -B -m unittest discover -s tests` 390 项均通过，退出码 0。提交由主会话完成。
- S1 交付摘要：`blackboard.py` 提供事件 schema/时序/哈希链、按会话/任务查询及 decision payload 校验；`gate.py` 提供验收门；`metrics.py` 与 `watchdog.py` 提供指标和停滞观测。裁决 9 覆盖固定字段与 D-#### 格式、可选 evidence_ref、同任务既存 supersedes、append-only 历史、多次替代按黑板顺序取最后项，以及缺失/自指/跨任务/成环拒绝。
- 状态：本轨 S1 适用项完成，待集成；冻结新增功能。

## 首步完成
- 新增 `blackboard.py`：`append_event`、`read_events`、`validate_event`；追加前校验已有日志与新事件，失败不写入。
- 校验必填字段、会话命名、事件类型、任务 ID、消息类型、带时区 ISO 时间及时间单调不减；同一时刻允许追加。
- 哈希约定：首行 `prev_hash` 为 64 个零，后续为上一行原始 UTF-8 字节（含换行）的 SHA-256；拒绝损坏 JSON、未结束行与断链。读写通过持久 sibling 锁串行化。
- 新增 5 个 unittest，覆盖读写正例、命名与字段反例、跨时区顺序、历史行篡改检出、坏日志禁止追加及拒绝后内容保持。

## 首步验证
- `python3 -m unittest discover -s tests`：5 项测试通过，退出码 0。

## 下一步
- 已完成拒绝审查失败命令的显式复跑小步；后续深化边界测试或审计产物真实性，CLI 仍归 track2。
- 后续补边界：跨平台原生锁验证、审计与实际产物内容的关联。

## 过滤查询小步
- 新增 `query_events(path, *, session=None, task=...)`：按会话/任务过滤，组合条件取交集，保持日志顺序；过滤前校验完整日志，供原 worker 跟进并避免筛选绕过损坏检测。
- task 省略匹配所有任务，显式 `None` 只匹配无任务事件；非法筛选值抛出 `BlackboardError`，缺失日志返回空列表且不创建文件。
- 增加 4 项正反例测试，覆盖过滤组合/顺序、空结果、null、非法参数及筛选范围外哈希损坏。
- 验证：`python3 -B -m unittest discover -s tests`，9 项通过，退出码 0。

## Watchdog 超时判定小步
- 新增 `watchdog.find_stalled(events, *, now, timeout_seconds)`：对每个 (session, task) 从 claim/progress 计时，progress 重置计时，done/blocked/handoff 终结当前活动；test/note 不重置。
- 超时严格大于阈值才报告；无起始 claim/progress 的任务不报，恢复 progress 后重新计时。输入需为按时序提供的已验证事件，拒绝逆序、未来事件、无时区时钟及非法阈值。
- 报告含 session、task、reason=no_progress、last_activity_at、idle_seconds，供 watchdog 定点接力与观察。
- 新增 5 项边界测试，覆盖超时/精确阈值、重置、终态、非进度事件、坏时钟/阈值/事件序列。
- 验证：`python3 -B -m unittest discover -s tests`，14 项通过，退出码 0。

## 契约疑问
- P0 decision 的 evidence 指针、supersede 目标标识与跨任务/重复替代规则尚未定义；当前仅支持事件类型，不自创共享 payload。请主会话裁决字段和验证语义；countersign 的 S1 范围亦待明确。
- 契约未指定哈希序列化和首行锚点，当前采用上述局部约定，未改 `CONTRACT.md`，待上级统一。
- 只有 `prev_hash` 无法独立检出末行内容被改或完整尾行被删除；可信链头摘要应存放何处尚未规定。当前仅保证 schema、时间与内部链连续性，不宣称可检测所有篡改。
- S1 裁决已指定规范化 event hash 与 `.agent/blackboard.head`，和当前“上一行原始字节哈希”实现不兼容；待单独原子迁移，勿将既有日志误读为新格式。
- JSONL 追加与 head 原子替换是两个文件系统操作；若追加完成、head 替换前进程崩溃，当前实现会检测不一致并 fail closed，不自动重建 head，以免掩盖合法尾部被截断。恢复/人工审计流程待主会话裁决。
- `CONTRACT.md` 旧事件枚举不含 `trigger/assess/decision/deliver/followup`；S1 `DECISIONS.md` 已裁决扩展，黑板本轮只加事件类型，未新增字段且未改契约文档。
- Watchdog 直接消费调用方提供的完整、有序黑板事件；黑板无任务 owner/status 字段，异常提醒和单 worker 接力动作仍需上游编排定义。
- test 事件尚未约定结果字段：重复失败判定通过必传的 `exit_code_of(event)` 适配调用方格式，要求结果为整数；未向共享 schema 添加字段，待上级统一持久化格式。
- acceptance/evidence 已按 S1 裁决采用 predicate `{cmd, expect_exit, expect_contains?}` 与 row `{cmd, exit, output_tail}`；按精确命令关联，重复/多余/缺失项拒绝。输入为调用方当前证据快照，历史失败如何被新结果替代交由调用方选取。
- review 的批准/拒绝格式未在事件契约中定义；`check_verification` 要求调用方传 `review_approved(event) -> bool` 适配器，不猜测 `msg` 文本；审查后同任务的 claim/progress/test 会使该审查失效。审查人身份/权限由上游保证。
- 交付来源未在共享事件/报告 schema 中定义；导出 API 增加本地参数 `provenance`，默认为 `unspecified`，HTML 会转义，Markdown 标记明文来源；上游仍需统一自动化来源的受控枚举或黑板事件字段。
- 示例 note 审计使用本地 JSON `source`/`artifact` 字段，由 `verify_delivery_audit` 检查最后一条交付相关 note 与导出结果相同；契约未定义正式 deliver 事件和 payload，故审计仅用于示例组合，上游需统一生产 schema。
- 证据命令是可执行输入；仅显式 `rerun=True` 或 `rerun_review_failures=True` 时重跑，使用 shlex argv + `shell=False`、要求调用方传已存在 cwd 且设置超时。成功复跑最多返回合并输出末尾 8192 字节；调用方须在执行前授权命令，超时仅限制直接子进程。
- 黑板事件没有明确的工具调用类型或测试结果字段；报告统计事件数/类型而不虚构工具次数，测试通过率只有调用方提供 `test_result_of(event) -> bool | None` 时可计算。
- 阻塞时长采用局部口径：blocked 开始，同任务后续 claim/progress/done/handoff 结束；重复 blocked 不重置，未结束区间累计到报告传入的 now。若实际执行层的恢复事件不同，需上游统一映射。
- 并发追加通过黑板同名 sibling `.lock` 文件串行化：线程用 RLock，POSIX 用 flock，Windows 用 msvcrt；锁文件在首次写入时产生，缺失日志的 read 不创建父目录/锁文件。多个进程必须共享同一绝对路径规范。
- 默认 POSIX 锁阻塞、Windows LK_LOCK 有限重试；显式 lock_timeout 使用同一线程/文件锁预算。Windows 原生行为尚未实测，不能据 mock 宣称跨平台验收通过。
- 任务状态不是共享黑板字段；报告只从可见 lifecycle 事件推导“最近观察到的状态”，不代表任务卡权威状态或依赖门验证结果。

## Watchdog 重复失败小步
- 新增 `find_repeated_failures(events, *, exit_code_of, failure_limit=3)`：按 (session, task) 累计连续测试失败，达到阈值返回 action=escalate 结构化判定。
- exit_code=0、done、handoff 清零；progress/claim/blocked 不掩盖连续失败；不同会话/任务隔离，负退出码同样计失败。
- 校验阈值为正整数、适配器可调用、退出码为整数（拒绝 bool）及事件时序；只返回判定，通知、去重与调度交由上游编排。
- 新增 4 项测试，覆盖阈值边界、重置/隔离、错误参数/结果、真实黑板读写链路及 JSON 序列化。
- 验证：`python3 -B -m unittest discover -s tests`，18 项通过，退出码 0。

## 自动化注意力指标小步
- 新增 `metrics.summarize_attention(decisions)`，汇总全局及按 session 的唯一停滞/升级判定数；同一异常的重复轮询去重，停滞按 session/task/最后活动时刻去重，升级按 session/task/最后失败时刻/失败次数去重。
- 指标明确为观察到的唯一判定，不代表已发送通知、实际人工介入或唯一故障事件；函数不修改输入，结果可 JSON 序列化，输入顺序无关。
- 拒绝未知原因、非法 session/task、时区时间缺失、无效 idle 秒数、错误升级动作/次数及坏对象。
- 新增 4 项测试，覆盖去重、offset 等价时刻、session 汇总、异常变化、错误输入以及与两个 Watchdog 输出的组合。
- 验证：`python3 -B -m unittest discover -s tests`，22 项通过，退出码 0。

## Evidence 子检查小步
- 新增 `gate.check_evidence(acceptance, evidence)`：逐条要求命令和整数退出码，拒绝无证据、覆盖不全、失败测试及非法记录；相同文本的验收条目按索引分别核验。
- 返回可 JSON 序列化的 passed/reasons，拒绝原因含机器代码、说明及条目/证据索引；不执行命令、不改任务状态，其结果仅表示 evidence 子检查。
- 新增 5 项正反例测试，覆盖完整通过、不修改输入、缺失/部分证据、非零与 bool 退出码、非法命令/索引/容器、无效验收标准和完整覆盖中夹杂坏证据。
- 验证：`python3 -B -m unittest discover -s tests`，27 项通过，退出码 0。

## Evidence 与审查门组合小步
- 新增 `gate.check_verification(task_id, acceptance, evidence, events, *, review_approved)`，合并逐条 evidence 结果与对应 task 最新有效 review；缺审查、驳回审查、非法事件及 evidence 问题均返回机器可读拒绝原因。
- review 之后同 task 的 claim/progress/test 使 review 失效；其他 task 的事件不影响当前判定。传入黑板读取结果供哈希链验证，函数检查时序但不改黑板/任务状态。
- 审查审批格式通过严格返回 bool 的适配器提供，不改共享事件 schema；纯 note 等非执行事件不使审查失效。
- 新增 5 项测试，覆盖追加式黑板链路、缺失/无关审查、先后顺序、执行后失效、适配器反例、非法事件及输入不变。
- 验证：`python3 -B -m unittest discover -s tests`，32 项通过，退出码 0。

## 可选测试重跑小步
- `check_verification(..., rerun=True, cwd=..., timeout_seconds=...)` 在 evidence 和最新审查均通过后，逐条重跑命令；默认关闭，静态门失败时不执行。
- 命令用 `shlex.split` 解析并以 `shell=False` 运行，不继承 stdin，丢弃 stdout/stderr；返回 argv 与退出码，不把输出写入报告。启动失败、非零退出、非法 cwd/超时和超时均生成结构化拒绝原因。
- 新增 3 项测试，使用 Python 子进程验证成功/失败退出码、超时、无效设置、默认不执行及静态拒绝时不执行。
- 验证：`python3 -B -m unittest discover -s tests`，35 项通过，退出码 0。

## 黑板运行报告小步
- 新增 `metrics.summarize_blackboard(events, *, now, test_result_of=None)` 与 `render_markdown(report)`，输出全局及按会话的事件数/类型、测试事件数和通过率、阻塞秒数及 Markdown 表格。
- 时间要求带时区、事件有序且不晚于 now。测试结果通过可选适配器明确映射；没有结果时 pass rate 为 null/n/a，不将 test 事件数误当运行次数。
- 阻塞按 (session, task) 计时，blocked 开始，claim/progress/done/handoff 结束；重复 blocked 保留第一次，未结束区间累计到 now。报告是纯派生数据，不修改事件。
- 新增 3 项测试，覆盖会话汇总、通过率、结束/开放阻塞、重复 blocked、未知结果、空报告及非法时间/适配器。
- 首次测试发现样例的阻塞区间期望多算 60 秒，修正测试期望为 360 秒后通过；最终 `python3 -B -m unittest discover -s tests`：38 项通过，退出码 0。

## HTML 报告小步
- 新增 `metrics.render_html(report)`：从派生汇总生成独立 UTF-8 静态 HTML，包含全局与按会话事件数、测试通过率及阻塞时长，未知通过率显示 n/a。
- 所有动态单元格均按文本转义，含契约允许域名中的 HTML 特殊字符；无脚本或外部资源，不改输入、不写文件，会话按名称排序。
- 新增 3 项测试，用标准库 HTMLParser 检查真实汇总数值、空报告、输入不变及合法会话域包含脚本标签/引号/与号时无法插入 HTML 节点。
- 验证：`python3 -B -m unittest discover -s tests`，41 项通过，退出码 0。

## 报告导出小步
- 新增 `metrics.export_report(blackboard_path, output_path, *, format, now, test_result_of=None)`：先用 `read_events` 完整校验黑板并派生报告，再独占创建 Markdown/HTML 文件；已有目标拒绝覆盖，校验/派生失败不创建目标。
- 输出路径和输入黑板必须解析到当前项目目录内；使用 `O_EXCL`、权限 0600、UTF-8 写入并 fsync，返回相对路径、格式与字节数；函数不修改黑板。
- 新增 3 项测试，覆盖两种格式与内容、禁止覆盖、损坏黑板不落盘、非法格式/时间、项目路径边界及输入不变。
- 验证：`python3 -B -m unittest discover -s tests`，44 项通过，退出码 0。

## 异常模式文件观测小步
- 复用已完成的停滞/重复失败检测，新增 `watchdog.observe_blackboard(path, *, now, timeout_seconds, exit_code_of, failure_limit=3)`：完整读取校验一次，两个检测器消费同一快照，返回观测时间、事件数、异常及注意力汇总。
- 缺失黑板、哈希损坏、未来事件、非法配置/退出码均报错，不误报为健康；合法空文件或正常活动返回空判定。仅观测，不执行通知、接力或写入；跨轮询去重由上游持久化。
- 新增 4 项测试，覆盖文件到异常/指标闭环、JSON 序列化、重复扫描稳定性、空/健康日志、缺失/损坏/未来日志及非法配置。
- 验证：`python3 -B -m unittest discover -s tests`，48 项通过，退出码 0。

## 并发追加保护小步
- `blackboard.append_event` 与 `read_events` 现在在完整读校验/取链头/追加临界区持有 sibling `.lock`：线程内 RLock，POSIX `fcntl.flock`，Windows `msvcrt.locking`；解决多 worker 同时读取旧链头导致断链的问题。
- 锁释放使用上下文管理，即使候选事件非法或历史链损坏也不持锁；缺失日志读取仍返回空且不创建父目录/锁文件。哈希链序列化和事件时间规则保持不变。
- 新增 4 项测试，覆盖 40 线程追加链完整、24 独立进程追加、拒绝追加后可继续写、缺失父路径不创建；完整测试：`python3 -B -m unittest discover -s tests`，52 项通过，退出码 0。

## 逆序时间边界小步
- 新增独立黑板边界测试，构造哈希链连续但第二行 UTC 时间逆序的日志；用带不同时区偏移的时间证明比较基于真实时刻而非字符串排序。
- 验证读取、按会话/任务查询、追加、Watchdog 文件观测及报告导出都拒绝同一坏日志，追加不改变原始字节、导出不生成文件，失败后锁可恢复使用。
- 新增 3 项正反例测试，覆盖逆序、相同瞬间及后续递增时间；完整测试 `python3 -B -m unittest discover -s tests`：55 项通过，退出码 0。

## 跨平台锁边界小步
- 新增 4 项标准库 mock 测试：Windows 字节 0 初始化/已有锁内容保留、临界区抛错后解锁、取锁失败禁止进入且不误解锁，以及 POSIX 对应异常边界。
- 新增 `LOCKING.md`，明确协作锁、持久锁文件、读权限要求、别名/网络文件系统限制及平台等待差异；Windows 分支仅 mock 验证，POSIX 保留真实并发验证。
- 验证：`python3 -B -m unittest discover -s tests`，59 项通过，退出码 0。

## 本轨模块组合示例小步
- 新增 `INTEGRATION.md`，列明 CLI/编排调用本轨的入口与失败处理，明确任务/会话设置属上游、验收通过不自动改 done，不实现其他轨命令。
- 新增 `examples/verification_flow.py`：独占创建项目内示例目录，运行真实 Python 断言，追加测试/演示审查，组合验收与 Watchdog，再于通过时导出 HTML 并 note 记录 source/产物。
- 新增 3 项集成测试：真实通过与报告、审查拒绝保留审计且不导出、重复运行不覆盖及非法审批输入不创建目录。示例审查决定仅供演示，不作为生产自动批准策略。
- 验证：`python3 -B -m unittest discover -s tests`，62 项通过，退出码 0。

## 报告来源标记小步
- `render_markdown`/`render_html` 增加 `provenance` 标记；`export_report` 将其写入实际产物，默认 `unspecified`，示例交付显式标记 `track4-example`。
- HTML 来源使用标准库 escape；来源必须是非空字符串，检验发生在产物创建之前，避免参数错误遗留空报告。共享报告来源 schema 待上级统一，未改契约。
- 新增来源明文/HTML 注入转义、默认标记、非法来源不落盘测试，并更新组合示例。
- 验证：`python3 -B -m unittest discover -s tests`，63 项通过，退出码 0。

## 报告任务进度摘要小步
- `summarize_blackboard` 新增逐 (session, task) 的事件数、最后事件时间/类型及最近可识别 lifecycle 状态；状态映射来自 register/claim/progress/review/blocked/done/handoff，其他事件只更新最后事件信息，不伪造状态。
- Markdown 与 HTML 增加 Task progress 表，任务按 session/task 稳定排序；任务状态明确为日志观察值，非任务卡权威状态。
- 新增正反例覆盖不同 worker/session 下同一 task 的隔离统计及 lifecycle 迁移；更新报告渲染断言。最终 `python3 -B -m unittest discover -s tests`：64 项通过，退出码 0。

## 报告导出失败边界小步
- 修复导出缺失黑板的误判：`read_events` 对不存在路径返回空列表以支持查询，但 `export_report` 现在要求源路径是现存普通文件，避免把缺失日志当作健康空运行导出。
- 新增真实边界测试：缺失源和缺失目标目录均抛错且不创建报告/目录；模拟目标独占创建失败，确认错误传播且无产物，不返回成功结果。
- 已知边界：write/fsync 失败会留下随机名 sibling `.pending` 诊断文件，但最终目标名未出现；成功后 pending 与最终名是同一 inode 硬链接。按“不删文件”约束不自动清理 pending，需部署方定义安全清理策略；文件系统不支持硬链接时导出失败且不宣称成功。
- 验证：`python3 -B -m unittest discover -s tests`，65 项通过，退出码 0。

## 报告原子发布与失败边界小步
- 改为先用 `O_EXCL` 创建随机名 sibling `.pending`，完整写入并 fsync 后以 `os.link` 原子创建最终名；不使用覆盖型 rename/replace，目标已存在或并发竞争时拒绝覆盖。
- 测试覆盖 write 部分失败、fsync 失败、创建权限错误、缺失目录、源日志缺失、link 竞争及成功后 pending/final 同 inode；失败不会返回成功，且写入未完成时正式目标名不存在。
- 为遵守禁止删除文件的约束，失败/成功的 pending 均保留作诊断；文档标明需要部署方制定清理策略和文件系统硬链接兼容要求。
- 验证：`python3 -B -m unittest discover -s tests`，68 项通过，退出码 0。

## 报告 pending 重试策略文档小步
- 新增 `EXPORTING.md`，说明先完整校验/渲染、pending 写入+fsync、硬链接原子发布、禁止覆盖、重试使用新 pending，以及暂存保留带来的隐私/运维责任。
- 记录支持边界：同文件系统硬链接要求、崩溃遗留 pending、目录项断电持久性未保证；更新 `INTEGRATION.md` 导航。
- 验证：`python3 -B -m unittest discover -s tests`，68 项通过，退出码 0（文档变更后复跑全套）。

## 示例交付来源审计小步
- 新增 `verify_delivery_audit(events, artifact, *, provenance)`，检查最后一条含 source/artifact 的 note 与已导出产物路径/字节数信息匹配；缺 note、无效 JSON、来源或 artifact 不一致返回结构化拒绝原因。
- 集成示例在验收通过、报告导出及 note 留痕后执行审计并返回结果；审查驳回时保留验证/观测但无导出，audit 为 null。
- 新增正反例测试覆盖成功闭环、驳回不交付及来源不匹配；契约未规定生产 deliver 事件/payload，本轮未扩展 schema。
- 验证：`python3 -B -m unittest discover -s tests`，69 项通过，退出码 0。

## 锁等待超时小步
- 黑板读/查/追加新增可选 `lock_timeout=None`，保持原默认行为；有限非负秒数用 monotonic 预算限制线程/文件锁竞争等待，超时抛 TimeoutError，不进入日志临界区。
- POSIX 有限预算采用 LOCK_NB，Windows 采用 LK_NBLCK；仅重试竞争错误，其他 I/O 错误传播。0 立即尝试，拒绝 bool/负数/非有限或超大值。
- 新增 4 项测试，覆盖真实线程竞争、POSIX 文件锁阻塞读查写且不改日志、Windows mock 重试/超时/其他错误以及非法参数；更新 LOCKING.md。
- 验证：`python3 -B -m unittest discover -s tests`，73 项通过，退出码 0；Windows 仍未原生实测。

## 锁超时上传调用入口小步
- `watchdog.observe_blackboard(..., lock_timeout=None)` 与 `metrics.export_report(..., lock_timeout=None)` 将等待预算透传给 `blackboard.read_events`；默认保持原行为。
- 超时在加载快照时直接传播，测试适配器不调用、导出不渲染/创建产物，避免无人值守上层在锁争用时无界等待。
- 新增 2 项正反例测试分别验证观测和导出入口的透传及提前失败；更新 `INTEGRATION.md` 调用表与 `LOCKING.md` 命名说明。
- 验证：`python3 -B -m unittest discover -s tests`，75 项通过，退出码 0。

## 审计畸形 note 拒绝小步
- 修复示例审计在 JSON null/数组/标量上调用 `.get` 崩溃，以及最新 note 的 source/artifact 均为 null 时被忽略而回退旧成功记录的问题。
- 校验 artifact 含非空相对路径、支持的格式及非负整数 bytes_written（拒绝 bool）；相同但非法的两份元数据也不能通过，非法事件/JSON 返回拒绝结果。
- 新增 4 项正反例测试，覆盖合法流与输入不变、非对象 payload、字段缺失/null、来源/字节数不一致及伪造格式；仅保证元数据一致性，不证明作者身份或实际产物真实性，生产 schema 仍待上级统一。
- 验证：`python3 -B -m unittest discover -s tests`，79 项通过，退出码 0。

## 硬链接发布失败语义小步
- 新增 2 项边界/集成测试，注入 EXDEV、EPERM、ENOTSUP，确认原 OSError/errno 原样传播、正式目标不出现、完整 pending 保留且黑板不被改写。
- 重试实际执行新的暂存写入与硬链接：不复用/修改旧 pending，成功文件字节正确；示例发布失败仅保留 claim/test/review，不写交付 note，不把暂存误报为交付。
- 更新 `EXPORTING.md`，说明不降级为复制/覆盖、保留错误码以及模拟平台错误的验证范围；不修改共享契约。
- 验证：`python3 -B -m unittest discover -s tests`，81 项通过，退出码 0。

## 可选目录同步小步
- `export_report(..., sync_directory=False)` 保留默认行为；显式 True 在 POSIX 发布硬链接后 fsync 父目录，文件/目录描述符均正确关闭。非法参数与非 POSIX 请求在创建产物前拒绝。
- 目录同步失败原样传播 OSError，不返回成功；此时最终报告已可见，保留文件且重试不覆盖，更新 EXPORTING.md 明确不能据可见性宣告持久交付。
- 新增 4 项正反例测试：真实 POSIX 文件同步→发布→目录同步顺序、目录同步失败及描述符关闭、默认只同步文件、非法/不支持平台不落盘；未执行机器断电或 Windows 原生验证。
- 验证：`python3 -B -m unittest discover -s tests`，85 项通过，退出码 0。

## 验收独立性小步
- `check_verification(..., owner=None)` 增加任务 owner 上下文，必须为合法会话名；省略/非法 owner 返回 invalid_owner，最新有效 review 的 session 等于 owner 返回 self_review，不调用批准适配器和测试重跑。
- 使用原任务卡 owner 与原黑板 session 字段，不修改共享 schema。调用方需迁移为显式传入可信任务卡 owner；不同会话背后的真实身份认证仍由上游负责。
- 更新已有验收调用、组合示例和 INTEGRATION.md；新增 3 项正反例测试，覆盖缺失/非法 owner、自批覆盖旧独立审查、随后独立审查恢复及各层级 owner 自批拒绝。
- 验证：`python3 -B -m unittest discover -s tests`，88 项通过，退出码 0。

## 打回失败证据小步
- `check_verification` 对拒绝 review 要求 `review_failure_evidence(event)` 适配器提供至少一项失败 evidence row；当前格式统一为 `{cmd, exit, output_tail}`，须关联验收命令并违反至少一个 predicate，否则拒绝。
- 失败证据校验在常规 review adapter 拒绝后执行；owner 自审/非法 owner 分支不调用证据适配器，失败证据不进入成功测试 rerun 路径。
- 新增 3 项测试，涵盖实际 Python 子进程失败码记录、缺失/畸形/伪造证据拒绝、批准与自审路径不误调用；`INTEGRATION.md` 说明 payload 由调用方解析且需区分已记录与现场复现。
- 共享契约没有 failure evidence/review payload 字段，本轨只定义适配器结构，不改黑板 schema。
- 验证：`python3 -B -m unittest discover -s tests`，91 项通过，退出码 0。

## 拒绝审查失败证据显式复跑小步
- `check_verification` 新增默认关闭的 `rerun_review_failures=False`；非 bool 参数拒绝。只有失败记录通过校验且调用方明确开启时，才用 argv/`shell=False`、显式 cwd 和超时执行命令。
- 返回 `review_failure_reruns`，区分本次非零退出复现、零退出未复现、超时/启动/命令错误；报告记录退出码是否匹配，不要求完全相同。审查拒绝始终令门禁失败。
- 增加真实子进程正反例，验证默认不执行、失败复现、当前成功不复现、退出码差异及畸形命令预检；更新 `INTEGRATION.md` 授权与结果语义。
- 验证：定向 `python3 -B -m unittest tests.test_gate_failure_evidence tests.test_gate_review` 14 项通过；完整 `python3 -B -m unittest discover -s tests` 94 项通过，退出码 0。
- 下一步：补边界覆盖并继续 track4 深化；不扩展共享事件 schema。

## 拒绝复跑异常语义边界小步
- 为失败命令复跑补充超时、可执行文件不存在的真实子进程边界；结果保留记录退出码，现场退出码/复现标记为 null，结构化原因区分 rerun timeout 与启动失败，并停止后续命令，表示“无法判定”。
- 补充后续命令解析失败时整批预检、不启动前置有效命令，以及 owner 自审/批准 review/无效 owner 路径不调用失败证据或进程适配器。
- 新增 3 项边界测试；定向 `python3 -B -m unittest tests.test_gate_failure_evidence` 9 项通过，完整 `python3 -B -m unittest discover -s tests` 97 项通过，退出码 0。
- 下一步：继续深化 Track4 观测/交付门边界；共享事件类型未统一前不扩展 schema。

## Watchdog 未来测试事件失败关闭边界小步
- 为文件观测补充哈希链有效但时间晚于 now 的 test 事件反例；Watchdog 在解析测试退出码之前拒绝整个快照，失败计数适配器保持未调用，避免未来证据被计入升级判定。
- 验证：`python3 -B -m unittest tests.test_watchdog_observation` 6 项通过；`python3 -B -m unittest discover -s tests` 98 项通过，退出码 0。
- 下一步：继续深化 Watchdog/交付审计边界；契约未统一的事件字段不自行扩展。

## S1 冻结事件类型裁决落地小步
- 按 `DECISIONS.md` 将 `trigger/assess/decision/deliver/followup` 加入黑板允许类型；字段结构、时间和哈希校验规则不变，未编辑共享契约。
- 正例测试五类事件追加并回读完整链，反例确认未裁决的 `authorize` 仍被拒绝且不改日志。
- 验证：`python3 -B -m unittest tests.test_blackboard` 14 项通过；`python3 -B -m unittest discover -s tests` 99 项通过，退出码 0。
- 下一步：按 S1 裁决将规范化事件哈希接入 JSONL 链与链头文件；旧原始行哈希格式不可静默混用。

## S1 规范事件哈希原语小步
- 新增 `canonical_event_hash(event)`：按裁决移除派生的 `hash` 字段后，使用 sort_keys、紧凑分隔符、UTF-8 与 ensure_ascii=False 计算 SHA-256；拒绝非对象、NaN 和不可序列化值。
- 正反例验证字段顺序稳定、派生 hash 不参与、prev_hash 参与摘要，及非法输入拒绝；尚未改变现有日志写入/校验格式。
- 验证：`python3 -B -m unittest tests.test_blackboard` 15 项通过；`python3 -B -m unittest discover -s tests` 100 项通过，退出码 0。
- 下一步：补充追加完成但 head 更新失败的故障注入及明确的失败恢复边界，不做自动修复。

## S1 规范事件链与链头接入小步
- JSONL 事件现在持久化 canonical `hash`，`prev_hash` 指向前一事件 hash；每次追加后 fsync 事件行，再将终端摘要写入 sibling `blackboard.head` 暂存文件并原子替换。标准布局 `.agent/blackboard.jsonl` 对应裁决指定的 `.agent/blackboard.head`。
- 读取逐行校验事件 hash 与 prev_hash，并要求链头与末行一致；拒绝旧原始行格式、缺失/错误/孤立 head，不静默迁移或修复。原子替换前失败可能留下 pending，遵守不自动删除约束。
- 更新链篡改、时间顺序及并发追加测试以使用 canonical hash；新增格式正反例覆盖，证明错误格式追加前不改原日志。
- 验证：定向 `python3 -B -m unittest tests.test_blackboard tests.test_blackboard_chronology` 19 项通过；完整 `python3 -B -m unittest discover -s tests` 101 项通过，退出码 0。
- 下一步：针对“JSONL 已追加但 head 替换失败”注入故障，确认返回错误、检测不一致且后续不会误报健康；恢复策略待主会话裁决。

## S1 链头发布失败注入小步
- 新增 2 项正反例测试，在首次追加和已有日志追加时注入 head 替换 EIO：原错误传播、完整新事件与 pending 留存、原 head 保持不变；随后读/过滤/重试追加/Watchdog/报告导出均拒绝，适配器不执行且磁盘快照不再变化。
- 正例以真实 os.replace 验证发布时完整事件和 pending 已可读、替换前仍是旧 head，发布后链与 head 一致；更新 blackboard.py 的过时哈希说明。项目内测试诊断目录按不删文件约束保留。
- 验证：`python3 -B -m unittest tests.test_blackboard_head_failures` 2 项通过；`python3 -B -m unittest discover -s tests` 103 项通过，退出码 0。
- 下一步：对齐 S1 裁决的 review 拒绝证据适配器格式；链头不一致仍拒绝，不自动恢复，也尚未标记 S1-READY。

## S1 验收谓词与测试证据格式小步
- `check_evidence` 改用裁决格式 acceptance `{cmd, expect_exit=0, expect_contains?}` 与 evidence `{cmd, exit, output_tail}`；按命令关联、校验退出码及可选输出文本，并拒绝重复/多余/缺失证据和未识别字段。
- 授权成功命令复跑时捕获 stdout/stderr 合并流，保留最多末尾 8192 字节，并重新检查 expect_exit/expect_contains；验收 example 与正反例调用迁移至新格式。
- review 驳回适配器当前仍沿用旧的局部 failure row 格式，单独下一步迁移；未修改 DECISIONS/CONTRACT。
- 验证：定向 gate 与集成测试 32 项通过；`python3 -B -m unittest discover -s tests` 105 项通过，退出码 0。
- 下一步：将 review_failure_evidence 改为同一 cmd/exit/output_tail 格式，并按 acceptance 谓词识别实际失败。

## S1 审查拒绝证据格式对齐小步
- review_failure_evidence 统一为 `{cmd, exit, output_tail}`；每条须关联验收命令并违反至少一个谓词，拒绝旧格式、无关/重复命令及无实际失败的记录。证据可覆盖验收项子集。
- 授权复跑按同一组谓词判断 reproduced，支持零退出但缺少输出的失败，以及预期非零退出的反向判定；审查拒绝始终阻止交付，超时/启动失败仍为无法判定。
- 迁移已有拒绝/预检/超时测试与集成说明，新增输出失败真实复现、预期非零退出及无关/重复/畸形证据正反例。
- 验证：定向 `python3 -B -m unittest tests.test_gate_failure_evidence tests.test_gate_review` 20 项通过；`python3 -B -m unittest discover -s tests` 107 项通过，退出码 0。
- 下一步：检查 S1 冻结清单的接口与文档一致性，补交付摘要及剩余限制；未标记 S1-READY。

## S1 Track4 交付摘要与状态核对
- 已实现：canonical 黑板事件链与 sibling head、S1 决策事件类型、验收谓词/evidence 与独立审查门、失败证据及受授权复跑、Watchdog 停滞/重复失败、注意力统计、报告导出与示例审计。
- 主路径验证：测试共 107 项，全套 unittest 通过；当前 API/格式说明见 `INTEGRATION.md`，锁/导出限制见 `LOCKING.md` 与 `EXPORTING.md`。
- 未知限制：链行追加成功但 head 原子替换失败时 fail closed，恢复不自动执行；Windows 原生锁未经实机验证；示例交付审计只验证元数据，不认证主体或文件内容；review 审批仍由上游 adapter 提供可信身份/决定。
- S1 未就绪：P0 decision evidence 指针与 supersede 的 payload/行为尚未落地；countersign 仅见于 AUTOMATION 的 P1 采纳项，DECISIONS 未给具体 payload，需主会话确定本轮是否纳入。未设置 S1-READY。
- 下一步：在不改共享契约字段的前提下，处理 P0 decision 的 supersede 语义或将其契约疑问交主会话裁决；再更新测试数及 S1 状态。

## S1 可选输出谓词 null 拒绝修复小步
- 将 decision/supersede 未定义的共享语义记入「契约疑问」，不擅自新增 payload；继续修复已有 S1 验收格式校验漏洞。
- 修复 expect_contains 显式 null 被当作字段省略、可让非法谓词通过并执行受授权复跑的问题；字段存在时必须为字符串，省略及空字符串仍合法。
- 新增 2 项正反例测试，覆盖省略/空串/null/非字符串，以及 review 通过且 rerun=True 时非法谓词仍不启动进程。
- 验证：`python3 -B -m unittest tests.test_gate` 8 项通过；`python3 -B -m unittest discover -s tests` 109 项通过，退出码 0。
- 下一步：待主会话裁决 decision/supersede payload；本轨继续核对现有 S1 实现边界，未标记 S1-READY。

## S1 显式事件 hash 校验修复小步
- 修复 append_event 将显式 hash=null 当作未提供而自动补算并追加的问题；传入 hash 时必须精确等于本次 canonical 摘要，省略字段仍可自动计算。
- 新增 1 项正反例测试，覆盖 null/错误类型/错误值/大写摘要拒绝后日志与 head 字节不变、正确摘要接纳、随后省略摘要可继续追加及输入不变。
- 验证：修复前定向反例复现错误追加；修复后 `python3 -B -m unittest tests.test_blackboard` 17 项通过，`python3 -B -m unittest discover -s tests` 110 项通过，退出码 0。
- 下一步：继续核对现有 S1 黑板/门禁边界；decision/supersede 的共享 payload 仍待主会话裁决，未标记 S1-READY。

## S1 日志与链头路径重名修复小步
- 修复传入 .head 日志路径时，派生链头与日志同名、head 原子替换会覆盖刚追加的 JSONL 且返回成功的问题；读写入口在文件操作前拒绝日志与链头路径重名。
- 新增 2 项正反例测试，覆盖缺失/已有 .head 路径均拒绝且原内容不变，以及普通 events.jsonl 与 events.head 正常追加/校验。
- 验证：修复前定向测试复现未拒绝；修复后 `python3 -B -m unittest tests.test_blackboard` 19 项通过，`python3 -B -m unittest discover -s tests` 112 项通过，退出码 0。
- 下一步：继续核对 S1 黑板/验收门现有边界；共享 decision/supersede payload 待主会话裁决，未标记 S1-READY。

## S1 黑板重复 JSON 字段拒绝修复小步
- 修复 JSON 读取默认保留最后一个重复字段值、导致含歧义的事件行在 hash/head 匹配时仍被接纳的问题；通过 object_pairs_hook 在顶层与嵌套对象中拒绝重复键，包含 Unicode 转义后相同的键。
- 新增 2 项正反例测试，覆盖重复 msg/hash/嵌套字段的读取、过滤和追加拒绝，日志与 head 字节不变；唯一键的不同顺序、空格及转义仍可通过 canonical 摘要校验并继续追加。
- 验证：修复前定向反例复现四种重复键被接纳；修复后 `python3 -B -m unittest tests.test_blackboard` 21 项通过，`python3 -B -m unittest discover -s tests` 114 项通过，退出码 0。
- 下一步：继续核对 S1 黑板/验收门现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 非字符串对象键拒绝修复小步
- 修复 canonical 摘要接受嵌套非字符串键的问题：JSON 编码会将数字/布尔/null 键转为字符串，数字排序与回读后的字符串排序可能不同，造成已追加成功的事件无法通过摘要校验。
- 摘要计算前遍历对象与数组，要求所有对象键为字符串；非法输入在写日志/head 前拒绝，未增加共享字段。
- 新增 2 项正反例测试，覆盖数字/布尔/null/浮点键及数组嵌套拒绝、拒绝后历史可读且字节不变，以及数字形字符串键正常回读。
- 验证：修复前五组反例未被拒绝；修复后 `python3 -B -m unittest tests.test_blackboard` 23 项通过，`python3 -B -m unittest discover -s tests` 116 项通过，退出码 0。
- 下一步：继续核对 S1 现有黑板/验收门边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 复跑超大整数超时拒绝修复小步
- 修复 timeout_seconds 为无法转换为浮点数的超大整数时，math.isfinite 抛 OverflowError 导致验收流程中断的问题；现在返回结构化 invalid_timeout 且不启动命令。
- 新增 1 项正反路径回归测试，覆盖批准后的成功证据复跑与拒绝审查后的失败证据复跑，确认两条路径均拒绝配置、返回空复跑记录且不调用进程。
- 验证：修复前两条路径均复现 OverflowError；修复后 `python3 -B -m unittest tests.test_gate_review` 10 项通过，`python3 -B -m unittest discover -s tests` 117 项通过，退出码 0。
- 下一步：继续核对 S1 现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 黑板 UTF-8 读取一致性修复小步
- 修复 json.loads(bytes) 自动识别 UTF-16/32 与 BOM，导致黑板读取接受异编码日志、后续却追加 UTF-8 行形成混合编码的问题；读取现在明确按 UTF-8 解码后解析，不接受 BOM。
- 新增 1 项回归测试，覆盖摘要和 head 均匹配的 UTF-16BE、UTF-32BE、UTF-8 BOM 日志，确认读取/过滤/追加全部拒绝且日志/head 字节不变；已有中文 UTF-8 与转义正例继续通过。
- 验证：修复前三组反例均被接纳；修复后 `python3 -B -m unittest tests.test_blackboard` 24 项通过，`python3 -B -m unittest discover -s tests` 118 项通过，退出码 0。
- 下一步：继续核对现有 S1 黑板/验收门边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 锁等待超大整数预算拒绝修复小步
- 修复 lock_timeout 为超大整数时在 math.isfinite 中溢出的问题；先比较 threading.TIMEOUT_MAX，再执行有限性检查，保持既有 ValueError 配置错误接口。
- 新增 1 项正反路径测试，覆盖读取/查询/追加三个入口均在日志、锁文件与 head 创建前拒绝，以及随后 lock_timeout=0 可正常追加和读取。
- 验证：修复前三个入口复现 OverflowError；修复后 `python3 -B -m unittest tests.test_blackboard_locks` 9 项通过，`python3 -B -m unittest discover -s tests` 119 项通过，退出码 0。
- 下一步：继续核对现有 S1 黑板/验收门边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 过深 JSON 嵌套错误归一修复小步
- 修复过深事件 payload 在 canonical 编码或 JSONL 解码时泄漏 RecursionError 的问题；统一转换为 BlackboardError，历史读取错误保留行号，追加失败不写日志/head。
- 新增 2 项正反例测试，覆盖过深输入摘要/追加拒绝、过深历史行读取/查询/追加拒绝且字节不变，以及正常嵌套事件成功回读；不调整进程递归上限。
- 验证：修复前定向反例复现 RecursionError；修复后 `python3 -B -m unittest tests.test_blackboard` 26 项通过，`python3 -B -m unittest discover -s tests` 121 项通过，退出码 0。
- 下一步：继续核对现有 S1 黑板/验收门边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 注意力指标超大空闲秒数拒绝修复小步
- 修复 summarize_attention 遇到无法转换为浮点数的 idle_seconds 整数时泄漏 OverflowError 的问题；现在按既有 ValueError 接口拒绝，避免异常观测数据中断指标处理。
- 新增 1 项正反例测试，覆盖单独非法判定、已有同一判定后仍校验重复输入、输入不变，以及可表示的大浮点秒数仍正常去重。
- 验证：修复前两种排列复现 OverflowError；修复后 `python3 -B -m unittest tests.test_metrics` 9 项通过，`python3 -B -m unittest discover -s tests` 122 项通过，退出码 0。
- 下一步：继续核对 S1 观测/验收现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 可信链头防截断与末行重算边界小步
- 新增 1 项跨模块正反例测试：保持 head 不变，分别截去末行、截空日志、改写末行并重算该行 hash；三种日志均在读取/过滤/追加/Watchdog/报告导出时拒绝，测试适配器不执行且不生成交付报告。
- 确认拒绝后日志/head 不被修复或追加；仅恢复测试夹具原始日志后可读取并导出真实报告。边界依赖独立保留的 head，不能证明日志与 head 同时被改时仍可检出。
- 验证：`python3 -B -m unittest tests.test_blackboard_chronology` 4 项通过，`python3 -B -m unittest discover -s tests` 123 项通过，退出码 0。
- 下一步：继续核对 S1 现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 预期非零退出码真实复跑边界小步
- 新增 1 项真实子进程测试，交叉覆盖 expect_exit=7 下实际退出 7/0 与批准/拒绝两条复跑路径；成功验收与失败复现均依据谓词，不将非零退出简单等同于失败。
- 证明实际退出 7 且输出匹配时批准门通过、拒绝证据未复现；实际退出 0 时批准门拒绝且审查失败可复现；审查拒绝不会因复跑恢复而自动通过。
- 验证：`python3 -B -m unittest tests.test_gate_review` 11 项通过，`python3 -B -m unittest discover -s tests` 124 项通过，退出码 0。
- 下一步：继续核对 S1 现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 复跑工作目录循环链接拒绝修复小步
- 修复 Python 3.12 中 cwd 为循环符号链接时 Path.resolve 泄漏 RuntimeError 的问题；目录预检现在返回 invalid_cwd，成功证据/拒绝证据两条复跑路径均不启动子进程。
- 新增 1 项 POSIX 真实链接正反例，验证循环链接保留、复跑列表为空，随后正常目录可运行实际 Python 命令；测试目录保留不自动删除，Windows 此项跳过。
- 验证：修复前两条路径复现 RuntimeError；修复后 `python3 -B -m unittest tests.test_gate_review` 12 项通过，`python3 -B -m unittest discover -s tests` 125 项通过，退出码 0。
- 下一步：继续核对 S1 现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 交付审计非法文件路径拒绝修复小步
- 修复示例交付审计在 note 与 artifact 元数据一致时，会放行含 NUL 的不可用文件路径及仅指向当前目录的 . / ./ 路径的问题；路径需无 NUL 且含文件名，不访问文件系统。
- 新增 2 项正反例测试，验证上述非法路径同时触发 artifact 与 note artifact 拒绝、输入不变，普通相对路径及含中文/空格的文件名仍可通过元数据校验。
- 验证：修复前三组非法路径均误通过；修复后 `python3 -B -m unittest tests.test_delivery_audit` 6 项通过，`python3 -B -m unittest discover -s tests` 127 项通过，退出码 0。
- 下一步：继续核对现有 S1 观测/交付边界；审计仍不验证实际文件内容，decision/supersede payload 待主会话裁决，未标记 S1-READY。

## S1 交付 note 重复字段拒绝修复小步
- 修复交付审计默认采用 JSON 最后一个重复字段值，导致冲突来源/路径/字节数被静默覆盖后仍可通过的问题；note 解码现于所有对象层级拒绝重复键，保留原 note is not JSON 拒绝接口。
- 新增 2 项正反例测试，覆盖普通/转义来源字段、嵌套产物路径/字节数重复，单独出现或跟在旧成功 note 后均拒绝且输入不变；唯一字段重排与转义仍通过。
- 验证：修复前四组冲突 note 均误通过；修复后 `python3 -B -m unittest tests.test_delivery_audit` 8 项通过，`python3 -B -m unittest discover -s tests` 129 项通过，退出码 0。
- 下一步：继续核对现有 S1 交付/观测边界；审计仍不认证主体或校验文件内容，decision/supersede payload 待主会话裁决，未标记 S1-READY。

## S1 交付 note 过深嵌套拒绝修复小步
- 修复交付 note 中的过深 JSON 数组/对象导致审计泄漏 RecursionError 的问题；解码失败统一记录 note is not JSON，保持审计拒绝，不回退为旧成功记录。
- 新增 2 项正反例测试，覆盖单独/已有成功 note 后的过深数组与对象、输入不变，以及正常嵌套的无关 note 仍不影响一致性审计；未调整递归上限。
- 验证：修复前四组反例复现 RecursionError；修复后 `python3 -B -m unittest tests.test_delivery_audit` 10 项通过，`python3 -B -m unittest discover -s tests` 131 项通过，退出码 0。
- 下一步：继续核对 S1 交付/观测边界；审计仍不校验实际文件内容，decision/supersede payload 待主会话裁决，未标记 S1-READY。

## S1 交付 note 非标准 JSON 常量拒绝小步
- 修复 JSON 默认解码器接受 NaN/Infinity/-Infinity 扩展常量，导致非标准 note 仍可通过交付审计的问题；使用 parse_constant 在任意嵌套位置拒绝，沿用 note is not JSON 结果。
- 新增 1 项正反例测试，覆盖交付及无关 note 中的数组常量、拒绝后输入不变，及同名带引号文本/正常浮点数/null 不被误拒绝。
- 验证：修复前交付 note 常量反例误通过；修复后 `python3 -B -m unittest tests.test_delivery_audit` 11 项通过，`python3 -B -m unittest discover -s tests` 132 项通过，退出码 0。
- 下一步：继续核对现有 S1 交付/观测边界；实际产物内容审计和 decision/supersede payload 边界仍按已记录限制处理，未标记 S1-READY。

## S1 Markdown 会话名表格边界修复小步
- 修复合法会话域包含竖线时被直接写入 Markdown 表格，导致指标列与任务进度列错位的问题；两张表的会话名统一将竖线及反斜线编码为字符实体，不改变派生数据。
- 新增 1 项正反例测试，覆盖普通竖线、反斜线加竖线，验证两张表列数稳定、指标值与任务状态正确且输入不变；既有普通会话完整报告断言仍通过。
- 验证：修复前两种合法会话名均破坏表格；修复后 `python3 -B -m unittest tests.test_metrics` 10 项通过，`python3 -B -m unittest discover -s tests` 133 项通过，退出码 0。
- 下一步：继续核对 S1 报告/观测现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 Markdown 会话名 HTML 字面显示修复小步
- 修复合法会话域中的 HTML 标签与已有字符实体直接进入 Markdown 报告，导致标签生效或会话名显示变样的问题；会话单元格先转义 &/</>，再处理竖线与反斜线。
- 新增 1 项正反例测试，覆盖 script/b 标签、字面实体及与竖线组合；两张表均不含原始标签，单次实体解码可还原原会话名，原数据不变；既有普通会话与表格列数测试继续通过。
- 验证：修复前三组合法名称显示有误；修复后 `python3 -B -m unittest tests.test_metrics` 11 项通过，`python3 -B -m unittest discover -s tests` 134 项通过，退出码 0。
- 下一步：继续核对 S1 报告/观测边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 Markdown 会话名内联语法字面显示小步
- 修复合法会话域中的链接、反引号代码、强调和删除线语法被 Markdown 当作格式处理的问题；两张表统一将相关标点编码为实体，保留原名显示与报告数据。
- 新增 1 项正反例测试，覆盖链接/代码/星号/下划线/波浪线五组名称，验证指标及任务表均输出字面单元格、实体解码还原原名且输入不变；既有普通会话完整报告断言仍通过。
- 验证：修复前五组名称保留了可生效语法；修复后 `python3 -B -m unittest tests.test_metrics` 12 项通过，`python3 -B -m unittest discover -s tests` 135 项通过，退出码 0。
- 下一步：继续核对 S1 报告/观测边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 跨会话终止事件观测隔离边界小步
- 新增 1 项真实黑板跨模块测试：同任务由审查会话发出 done/handoff 时，原 worker 的停滞与重复失败判定、注意力计数及报告观察状态均保持，避免其他会话事件掩盖待跟进 worker。
- 正向验证原 worker 随后发出 done 才清除其两类判定，报告中 worker 与审查会话状态独立；观测与报告派生不改日志。状态仍为日志观察值，不代替任务卡权威状态。
- 验证：`python3 -B -m unittest tests.test_watchdog_observation` 7 项通过，`python3 -B -m unittest discover -s tests` 136 项通过，退出码 0。
- 下一步：继续核对 S1 报告/观测边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 交付 note 浮点指数溢出拒绝小步
- 修复交付审计仅拒绝 Infinity 等常量、却允许指数数值 1e400/-1e400 解码成无穷大的遗漏；parse_float 要求结果有限，沿用 note is not JSON 拒绝接口，不回退旧成功 note。
- 新增 1 项正反例测试，覆盖交付及无关 note 中嵌套数组的正负指数溢出、输入不变，及大/小有限浮点数和同名字符串仍通过。
- 验证：修复前四组反例均误通过；修复后 `python3 -B -m unittest tests.test_delivery_audit` 12 项通过，`python3 -B -m unittest discover -s tests` 137 项通过，退出码 0。
- 下一步：继续核对 S1 交付/观测边界；审计仍不校验实际文件内容，decision/supersede payload 待主会话裁决，未标记 S1-READY。

## S1 Watchdog 小数微秒阈值判定修复小步
- 修复 timeout_seconds 转为 timedelta 时按微秒取整，导致实际空闲 2 微秒超过配置 1.6 微秒却不报停滞的问题；保留原持续时间范围校验，比较时使用原始秒数阈值。
- 新增 1 项正反例测试，覆盖小于阈值、超过小数微秒阈值、恰好等于与超过整数微秒阈值，确认严格大于时才报告。
- 验证：修复前超过小数阈值的反例漏报；修复后 `python3 -B -m unittest tests.test_watchdog` 6 项通过，`python3 -B -m unittest discover -s tests` 138 项通过，退出码 0。
- 下一步：继续核对 S1 观测/报告现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 Watchdog 长时停滞精度修复小步
- 修复长持续时间转浮点秒数时丢失微秒，导致超过阈值 1 微秒仍漏报的问题；判定使用整数微秒与配置秒数十进制表示对应的 Fraction 比较，保留小数微秒阈值且不改返回结构。
- 新增 1 项正反例测试，对整数/浮点阈值分别覆盖小于、等于、超过 1 微秒的长时差；返回 idle_seconds 仍为浮点展示值，极长时差可能舍入，但不再影响判定。
- 验证：修复前两种阈值均漏报超过边界的情况；修复后 `python3 -B -m unittest tests.test_watchdog` 7 项通过，`python3 -B -m unittest discover -s tests` 139 项通过，退出码 0。
- 下一步：继续核对 S1 观测/报告现有边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 单命令多谓词真实复跑边界小步
- 新增 1 项真实子进程正反例测试，验证一个 cmd 对应多个验收谓词时只启动一次进程，stdout/stderr 合并输出共同参与校验。
- 正例要求两条谓词均匹配才通过；反例只有已记录证据包含第二条所需文本、实际复跑不包含时仍拒绝，避免第一条通过掩盖后续谓词失败；输入快照不变。
- 验证：`python3 -B -m unittest tests.test_gate_review` 13 项通过，`python3 -B -m unittest discover -s tests` 140 项通过，退出码 0。
- 下一步：继续核对 S1 验收/观测边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 复跑有限超大超时预检修复小步
- 修复 timeout_seconds=1e100 虽有限却在已启动子进程后的 poll 等待中抛 OverflowError 的问题；成功/拒绝证据复跑统一预检 (0, 2147483] 秒，低于有符号 32 位毫秒等待上限，超出返回 invalid_timeout 且不启动进程。
- 新增 1 项正反路径测试，修复前用真实 Python 命令复现两类复跑底层等待溢出，修复后确认预检阻断，并用上限值运行短命令验证包含边界。
- 验证：`python3 -B -m unittest tests.test_gate_review` 14 项通过，`python3 -B -m unittest discover -s tests` 141 项通过，退出码 0。
- 下一步：继续核对 S1 验收/观测边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 成功复跑批次预检无部分执行边界小步
- 新增 1 项真实命令批次测试：首条命令会写入项目内 marker，后续命令分别为未闭合引号、空 argv、NUL argv；三种后续解析错误均于启动前预检，marker 不出现且 subprocess 未调用。
- 正向批次证明全部命令预检通过后按序启动两次，marker 与第二条输出均被记录，结果按 evidence_index 对齐。
- 验证：`python3 -B -m unittest tests.test_gate_review` 15 项通过，`python3 -B -m unittest discover -s tests` 142 项通过，退出码 0。
- 下一步：继续核对 S1 验收/观测批次边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 成功复跑运行时失败停止批次边界小步
- 新增 1 项真实多命令批次测试，覆盖首命令退出码不匹配、输出谓词不匹配及两项谓词通过三种情况。
- 失败场景确认仅首命令执行、后续副作用 marker 不存在且 rerun 结果只含失败项；全通过场景确认第二命令按序执行并写入 marker。输入谓词/evidence 不变。
- 验证：`python3 -B -m unittest tests.test_gate_review` 16 项通过，`python3 -B -m unittest discover -s tests` 143 项通过，退出码 0。
- 下一步：继续核对 S1 验收/观测批次边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 成功复跑超时与启动失败停止批次边界小步
- 新增 1 项真实多命令测试，覆盖首命令超时、可执行文件不存在两种中断；均只记录首项结构化失败，后续写入 marker 的命令不启动。
- 确认中断后返回记录不完整的复跑项且 exit_code=null，锁/工作目录未受污染；之后独立正常批次可成功写 marker。
- 验证：`python3 -B -m unittest tests.test_gate_review` 17 项通过，`python3 -B -m unittest discover -s tests` 144 项通过，退出码 0。
- 下一步：继续核对 S1 验收/观测批次边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 报告导出循环路径拒绝修复小步
- 修复 export_report 对输入/输出路径 resolve 遇循环符号链接时泄漏 RuntimeError 的问题；路径预检现在按既有 ValueError 接口拒绝，读取黑板和创建报告均不执行。
- 新增 1 项 POSIX 正反例测试，覆盖循环源路径和循环目标路径，确认原日志/head、链接及正式目标不变；随后正常源/目标仍可导出。测试目录按不删文件约束保留。
- 验证：修复前两种路径复现 RuntimeError；修复后 `python3 -B -m unittest tests.test_metrics_export` 11 项通过，`python3 -B -m unittest discover -s tests` 145 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 报告悬空目标链接拒绝修复小步
- 修复输出路径 resolve 后丢失原路径入口，导致已有悬空链接被视为不存在、向其指向的位置发布报告的问题；发布前同时检查原入口与解析目标的 lexists，保持已有目标拒绝语义。
- 新增 1 项 POSIX 正反例测试，确认悬空目标链接返回 FileExistsError、不创建 referent/pending、黑板/head 与链接保持不变；直接指定不存在的 referent 仍可正常发布。测试目录保留。
- 验证：修复前悬空链接反例未被拒绝；修复后 `python3 -B -m unittest tests.test_metrics_export` 12 项通过，`python3 -B -m unittest discover -s tests` 146 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出边界；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 报告格式类型预检修复小步
- 修复 export_report 对 list/dict/bytearray 等不可哈希 format 使用集合成员判断时泄漏 TypeError，且将 True 等非字符串值与支持格式混淆的风险；现在先要求 format 为字符串再检查 markdown/html。
- 新增 1 项回归测试，覆盖不可哈希/非字符串/未知格式均在读取黑板和创建目标前返回 ValueError，日志/head/目标不变；合法 html 仍可导出。
- 同步整理 provenance 非法参数测试归属，避免重复目标文件造成边界测试误判。
- 验证：修复前三类输入泄漏 TypeError；修复后 `python3 -B -m unittest tests.test_metrics_export` 13 项通过，`python3 -B -m unittest discover -s tests` 147 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出边界；decision/supersede payload 待主会话裁决，未标记 S1-READY。

## S1 交付审计目录后缀路径拒绝修复小步
- 修复 valid_artifact 使用 Path(path).name 时将 `reports/`、`reports/.`、`run.html/` 等目录后缀规范化为文件名，导致目录产物元数据误通过的问题；现按原始路径 basename 要求非空且非 `.`。
- 新增 1 项正反例测试，覆盖单/双斜线、点目录和文件名后斜线，确认 artifact 与 note artifact 同时拒绝且输入不变；普通隐藏文件及含空格/中文文件名仍可通过。
- 验证：修复前五组目录后缀反例均误通过；修复后 `python3 -B -m unittest tests.test_delivery_audit` 13 项通过，`python3 -B -m unittest discover -s tests` 148 项通过，退出码 0。
- 下一步：继续核对 S1 交付导出边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 报告目录同步边界测试小步
- 为 `export_report(sync_directory=True)` 增加 POSIX 边界测试：确认报告文件 fsync 先于链接发布、目录 fsync 在发布后执行；目录 fsync 失败时函数报错，已发布报告与 pending 保留，符合接口文档。
- 验证：`python3 -B -m unittest tests.test_metrics_export` 14 项通过；`python3 -B -m unittest discover -s tests` 149 项通过，退出码 0。
- 下一步：继续核对 S1 交付导出边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 交付审计跨平台路径边界小步
- 修复交付审计在 POSIX 上接受 Windows 驱动器、UNC 与反斜线穿越路径的问题；利用 PureWindowsPath 检查驱动器并拒绝反斜线，保持导出器生成的 POSIX 相对路径形式。
- 扩展路径反例覆盖 `..\outside.html`、`C:\outside.html`、`C:/outside.html` 与 UNC 路径；既有相对路径正例继续通过。
- 验证：`python3 -B -m unittest tests.test_delivery_audit` 13 项通过；`python3 -B -m unittest discover -s tests` 149 项通过，退出码 0。
- 下一步：继续核对 S1 交付路径与报告导出边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 报告流创建失败资源清理小步
- 修复 export_report 在 pending 文件成功打开、os.fdopen 创建流失败时遗留未关闭文件描述符的问题；流创建异常时关闭原描述符并保留原异常，pending 仍保留供诊断。
- 新增回归测试复现 fdopen 失败并验证描述符已关闭、正式报告未创建、后续重试成功。
- 验证：python3 -B -m unittest tests.test_metrics_export 15 项通过；python3 -B -m unittest discover -s tests 150 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出与交付审计边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 交付审计核对产物存在性与大小小步
- 扩展 `verify_delivery_audit` 的本地交付校验：产物路径须严格解析到项目内的普通文件，且实际字节数须与元数据一致；不验证作者身份或内容真实性。
- 更新集成测试使用真实项目内文件，新增缺失产物和字节数不匹配反例；相对路径、空格及 Unicode 文件名正例仍通过。
- 验证：`python3 -B -m unittest tests.test_delivery_audit` 14 项通过；`python3 -B -m unittest discover -s tests` 155 项通过，退出码 0。
- 下一步：继续核对 S1 交付审计边界；内容真实性与 decision/supersede payload 仍未定义，未标记 S1-READY。

## S1 报告测试结果适配器失败边界小步
- 新增导出集成边界测试，覆盖 test_result_of 回调抛异常及返回非法类型；确认异常原样传播或非法值被拒绝，均不会渲染、创建 pending 或发布报告，黑板/head 不变。
- 随后使用有效适配器重试成功并确认通过率，验证失败不会污染后续交付。
- 验证：python3 -B -m unittest tests.test_metrics_export.ReportExportTests.test_result_adapter_failure_prevents_publication_and_allows_retry 1 项通过；python3 -B -m unittest discover -s tests 154 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出与交付审计边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 Markdown 来源字面文本转义小步
- 修复报告来源字段可注入 Markdown 链接、HTML 字面标签及换行伪造标题的问题；沿用会话单元格的标点转义并编码 CR/LF，来源显示可还原而不改变报告结构。
- 新增实体、链接与 CRLF/标题/标签反例，验证来源维持单行且结构不受影响。
- 验证：python3 -B -m unittest tests.test_metrics_export.ReportExportTests.test_markdown_source_cannot_inject_markup_or_report_sections tests.test_metrics 13 项通过；python3 -B -m unittest discover -s tests 153 项通过，退出码 0。

## S1 报告输出路径尾分隔符拒绝小步
- 修复 export_report 将显式以路径分隔符结尾的输出参数规范化成文件名并创建文件的问题；在读取黑板和打开输出前拒绝尾分隔符路径。
- 新增反例确认返回既有路径 ValueError，黑板/head 不变且读取与文件创建均未发生。
- 验证：python3 -B -m unittest tests.test_metrics_export.ReportExportTests.test_trailing_separator_cannot_turn_requested_file_into_normalized_path 1 项通过；python3 -B -m unittest discover -s tests 153 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出与交付审计边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 报告来源参数前置校验小步
- 将 provenance 非空字符串校验移到读取黑板之前，避免无效来源参数触发不必要的日志 I/O 与锁等待；输出仍在所有校验和渲染完成后创建。
- 扩展无效来源反例，确认 `read_events`、文件打开均未调用，目标未创建；修正由反例发现的原校验顺序遗漏。
- 验证：相关定向测试 2 项通过；`python3 -B -m unittest discover -s tests` 153 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出与交付审计边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 报告写入失败批次边界测试小步
- 补充短写与 flush 异常两种真实写入边界：两类失败均不执行 fsync/link、不暴露正式报告，保留 pending 诊断内容且后续独立导出成功；黑板与 head 保持不变。
- 验证：python3 -B -m unittest tests.test_metrics_export.ReportExportTests.test_short_write_or_flush_failure_never_links_report_and_allows_retry 1 项通过；python3 -B -m unittest discover -s tests 151 项通过，退出码 0。
- 下一步：继续核对 S1 报告导出与交付审计边界；实际文件内容审计与 decision/supersede payload 仍按已记录限制，未标记 S1-READY。

## S1 Markdown 来源字面文本转义小步
- 修复报告来源字段可注入 Markdown 链接、HTML 字面标签及换行伪造标题的问题；沿用会话单元格的标点转义并编码 CR/LF，来源显示可还原而不改变报告结构。
- 调整 HTML 实体输入断言，新增实体、链接与 CRLF/标题/标签反例，验证来源维持单行且结构不受影响。
- 验证：`python3 -B -m unittest tests.test_metrics_export.ReportExportTests.test_markdown_source_cannot_inject_markup_or_report_sections tests.test_metrics` 13 项通过；`python3 -B -m unittest discover -s tests` 152 项通过，退出码 0。

## S1 交付审计格式内容边界测试小步
- 更新交付审计正例及集成夹具，使用真实格式内容并按实际字节数记录；新增同长度错误 doctype 与错误闭合标记反例，并确认 Markdown 报告标题正例通过。
- 对照 `render_html` 收紧 HTML 闭合检查，要求文档以 `</body></html>` 结束；夹具使用含 body 的完整文档，匹配实际导出结构。
- 验证：`python3 -B -m unittest tests.test_delivery_audit tests.test_integration_example` 20 项通过；`python3 -B -m unittest discover -s tests` 156 项通过，退出码 0。
- 下一步：检查 Markdown 内容边界与导出器输出并补相应反例；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 Markdown 交付标题行边界修复小步
- 修复仅检查标题前缀导致 `# Agent run reportX` 等非导出标题误通过的问题；现在要求标题后的两个 LF 与导出器一致，并同步审计函数说明。
- 新增同字节数的标题续字符、单个 CRLF 替代空行、空行被内容替换三组反例，修复前三组均误通过；恢复合法标题与空行后审计通过。
- 验证：`python3 -B -m unittest tests.test_delivery_audit tests.test_integration_example` 21 项通过；`python3 -B -m unittest discover -s tests` 157 项通过，退出码 0。
- 下一步：补实际 Markdown 导出产物进入交付审计的集成正例；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 实际 Markdown 导出交付审计集成小步
- 新增真实集成测试：复用实际执行与验收通过的黑板，经 `export_report` 导出 Markdown 并追加交付 note，确认实际字节数、测试通过率及交付审计成功。
- 同长度替换标题换行后，元数据不变仍被审计拒绝；恢复原产物后再次通过，审计期间黑板字节及被检查的损坏文件保持不变。
- 验证：`python3 -B -m unittest tests.test_integration_example` 6 项通过；`python3 -B -m unittest discover -s tests` 158 项通过，退出码 0。
- 下一步：补产物声明格式与实际导出格式互换的集成反例；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 实际导出产物格式互换审计集成小步
- 新增 HTML 声明为 Markdown、Markdown 声明为 HTML 两方向集成反例，均使用真实执行验收后的黑板与无扩展名的实际导出文件，确认审计依据内容标记拒绝。
- 同步伪造返回元数据及末条 note 的格式，使二者相等且路径、字节数不变，仍返回两项格式产物拒绝；原始元数据正例通过，输入对象、黑板与报告字节均未被审计修改。
- 验证：`python3 -B -m unittest tests.test_integration_example` 7 项通过；`python3 -B -m unittest discover -s tests` 159 项通过，退出码 0。
- 下一步：补过短及空产物的内容审计边界，确认返回结构化拒绝并允许后续正常审计；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 空及过短交付产物审计边界小步
- 新增空文件、5 字节短文件与恰好满足 HTML 尾部 seek 长度但不满足内容标记的反例，均以匹配实际长度的伪造元数据验证结构化拒绝且不修改输入。
- 将产物恢复为有效 HTML 后立即复审通过，确认短内容拒绝不会污染后续审计。
- 验证：定向边界测试 1 项通过；`python3 -B -m unittest discover -s tests` 160 项通过，退出码 0。
- 下一步：检查 Markdown 实际导出结果中标题边界的编码与换行约束是否适用于标准输出；decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 实际 Markdown 导出编码与换行边界小步
- 扩展真实 Markdown 交付集成测试，使用中文来源并确认 UTF-8 字节、无 BOM、LF 标题空行及实际字节数均与审计约束一致。
- 增加 BOM 前缀和标题换行变为 CRLF 的反例，同步匹配产物与末条 note 的新字节数后仍被拒绝，恢复原输出后继续通过。
- 验证：定向集成测试 1 项通过；`python3 -B -m unittest discover -s tests` 160 项通过，退出码 0。
- 下一步：补产物读取失败的审计拒绝与恢复边界；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 交付产物读取失败与资源关闭边界小步
- 新增打开产物被拒绝、读取失败、尾部定位失败三组故障注入，确认 artifact 与 note artifact 均返回结构化拒绝，不向无人值守调用方泄漏 I/O 异常。
- 读取及定位故障使用真实文件流，确认异常后均关闭；解除故障后立即复审通过，产物字节与输入事件、元数据保持不变。
- 验证：定向边界测试 1 项通过；`python3 -B -m unittest discover -s tests` 161 项通过，退出码 0。
- 下一步：补产物路径解析失败的结构化拒绝与恢复测试；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 交付审计项目根路径解析异常修复小步
- 修复项目根目录解析位于异常处理之外、解析失败会中断无人值守审计的问题；将根目录解析纳入既有产物路径异常处理，保持结构化拒绝接口。
- 新增根目录与产物路径的 PermissionError、RuntimeError、ValueError 六组注入；修复前根目录三组泄漏异常，修复后均在打开文件前拒绝，解除故障后复审通过且输入与产物不变。
- 验证：`python3 -B -m unittest tests.test_delivery_audit` 19 项通过；`python3 -B -m unittest discover -s tests` 162 项通过，退出码 0。
- 下一步：补真实循环符号链接产物的解析拒绝测试；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 真实循环符号链接产物审计边界小步
- 新增 POSIX 真实自循环、双链接互循环及路径中间目录循环反例，确认匹配 note 的产物仍在打开文件前被结构化拒绝，输入对象不变。
- 同批检查指向项目内有效报告的符号链接仍可通过，原报告字节及全部链接目标保持不变；循环链接测试目录按不删文件约束保留。
- 验证：定向边界测试 1 项通过；`python3 -B -m unittest discover -s tests` 163 项通过，退出码 0。
- 下一步：补悬空符号链接产物及其目标后续生成的审计恢复边界；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 悬空符号链接产物审计恢复边界小步
- 新增 POSIX 文件入口及中间目录入口两种悬空链接反例，确认目标缺失时审计在打开文件前结构化拒绝且不创建目标。
- 后续生成项目内有效目标后，相同事件与元数据复审通过；链接 inode、链接目标、输入对象及产物内容保持不变，测试目录按不删文件约束保留。
- 验证：定向边界测试 1 项通过；`python3 -B -m unittest discover -s tests` 164 项通过，退出码 0。
- 下一步：补符号链接目标为目录时的产物拒绝边界；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 符号链接目录目标产物拒绝边界小步
- 新增 POSIX 符号链接直接指向项目内目录的反例；即使伪造元数据字节数与目录 stat 大小一致，审计仍按普通文件要求结构化拒绝且不打开路径。
- 验证链接目标目录中独立的 HTML 文件路径仍可通过；链接目标、目录内文件、note 与元数据保持不变，测试目录按不删文件约束保留。
- 验证：`python3 -B -m unittest tests.test_delivery_audit` 22 项通过；`python3 -B -m unittest discover -s tests` 165 项通过，退出码 0。
- 下一步：检查相对链接链最终解析出项目外文件时的拒绝与项目内恢复边界；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 相对符号链接链解析边界小步
- 新增三段相对符号链接最终指向项目内报告的正例，确认审计解析完整链后通过且链接目标、产物及输入保持不变。
- 为遵守仅在项目目录内活动的约束，不创建、读取或写入项目外目标；通过将链入口解析结果模拟为项目外路径验证拒绝发生在文件打开前，恢复真实项目内解析后审计通过。
- 验证：`python3 -B -m unittest tests.test_delivery_audit` 24 项通过；`python3 -B -m unittest discover -s tests` 167 项通过，退出码 0。
- 下一步：继续核对路径解析与文件打开之间的竞态替换边界，设计项目内可复现且不修改目录外状态的测试；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 交付审计 stat/open 大小竞态修复小步
- 故障注入发现产物在路径 stat 后、文件打开前变大时，首轮校验仍接受其内容标记；同一 note 的第二次审计才发现大小不符，造成结果只包含 note 拒绝原因。
- 打开文件后增加 `fstat` 字节数复核，确保同一次校验针对实际读取的文件描述符；补 HTML 与 Markdown 两类竞态反例，恢复原内容后均可重试通过。
- 验证：定向竞态与 I/O 失败测试 2 项通过；`python3 -B -m unittest discover -s tests` 168 项通过，退出码 0。
- 下一步：检查路径 stat/open 间同字节数文件替换的文件身份竞态；内容真实性与 decision/supersede payload 仍待主会话裁决，未标记 S1-READY。

## S1 交付审计同字节数文件身份竞态修复小步
- 故障注入发现路径 `stat` 后、打开前若切换到另一同大小且格式标记有效的文件，现有大小复核仍会误收；新增测试以项目内另一文件描述符模拟切换，不替换或删除原文件。
- 打开后用 `fstat` 同时核对设备号、inode 与字节数；两次产物审计均拒绝替代文件并关闭描述符，原产物和替代文件均保持不变，取消注入后通过。
- 验证：定向身份竞态与 I/O 边界测试 2 项通过；`python3 -B -m unittest discover -s tests` 169 项通过，退出码 0。
- 下一步：补项目内硬链接产物的有效性边界；内容签名目前仅用于格式筛查，不证明产物来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 项目内硬链接交付产物正例小步
- 新增项目内报告的硬链接正例，确认解析后的文件描述符设备号/inode 与硬链接路径一致，格式和大小校验通过。
- 校验前后原路径、硬链接路径、inode、报告字节及输入对象均保持不变。
- 验证：定向硬链接测试 1 项通过；`python3 -B -m unittest discover -s tests` 170 项通过，退出码 0。
- 下一步：验证同一 inode 的不同硬链接路径仍须与交付 note 路径元数据精确一致；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 硬链接 note 路径一致性边界小步
- 新增交付路径与 note 路径指向同一 inode 的不同硬链接名反例；两份产物均能独立通过文件内容检查，但由于 note 元数据路径与实际交付元数据不同，审计准确返回 `artifact mismatch`。
- 同一硬链接路径正例已由 `test_project_local_hard_link_is_valid_and_preserves_both_names` 覆盖；本轮将反例扩展为先有正确 note、后有同 inode 不同路径 note，确认审计不回退采用旧成功记录。
- 确认事件、两份元数据及硬链接内容保持不变。
- 验证：定向硬链接一致性测试 1 项通过；`python3 -B -m unittest discover -s tests` 171 项通过，退出码 0。
- 下一步：核对多条完全一致的硬链接交付 note 是否稳定通过且不改变末条 note；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 多条一致硬链接交付 note 正例小步
- 扩展项目内硬链接正例，使黑板连续包含两条相同的有效交付 note；审计仍通过并按末条一致记录完成比对。
- 确认两条 note、元数据、原路径与硬链接内容及 inode 均未变化；同一 inode 不同路径的后续 note 拒绝回退行为仍由配套反例覆盖。
- 验证：相关硬链接及 Markdown 边界定向测试 2 项通过；`python3 -B -m unittest discover -s tests` 171 项通过，退出码 0。
- 下一步：检查重复交付 note 中较早成功 note 后出现无法解析的 note 时是否拒绝回退，保持无人值守交付记录语义；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 重复成功 note 后无效 note 拒绝回退小步
- 扩展无效 note 测试，先写入两条完全一致的成功 note，再追加非法 JSON/非对象 payload；最新 note 无效时审计仍拒绝，不回退采用旧成功记录。
- 正向多条一致硬链接交付 note 仍由现有用例覆盖；本步未修改接口或实现。
- 验证：定向无效 note 测试 1 项通过；`python3 -B -m unittest discover -s tests` 171 项通过，退出码 0。
- 下一步：检查无效 note 后追加一条有效 note 时是否能恢复交付审计；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 无效 note 后追加有效 note 不抹除审计失败小步
- 新增非法 JSON 与非对象 payload 两种顺序测试：成功 note 后出现坏 note，再追加相同有效 note，审计仍明确拒绝并保留对应错误原因。
- 确认校验不修改事件序列；明确追加式审计记录中后续成功不能抹除历史格式错误，本步未修改接口或实现。
- 验证：定向顺序测试 1 项通过；`python3 -B -m unittest discover -s tests` 172 项通过，退出码 0。
- 下一步：检查有效交付 note 之后追加无关 note 与非 note 事件的排序不会改变最终交付判定；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 有效 note 后无关事件排序稳定性小步
- 扩展有效交付 note 正例：其后追加两条无关 note 与一条非 note 状态事件，审计仍通过，且迭代输入事件序列保持不变。
- 无关 note 使用不含交付字段的 payload，避免被误当成交付声明；未修改实现或接口。
- 验证：定向排序测试 1 项通过；`python3 -B -m unittest discover -s tests` 172 项通过，退出码 0。
- 下一步：验证缺少 `msg` 或携带非 JSON `msg` 的非 note 事件不会影响有效交付判定；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 无关事件前后排序稳定性小步
- 将无关 note 与非 note 状态事件分布到有效交付 note 前后，并与仅含有效 note 的基线结果比较；审计结果一致通过。
- 确认传入事件列表未被修改；未修改实现或接口。
- 验证：定向排序测试 1 项通过；`python3 -B -m unittest discover -s tests` 172 项通过，退出码 0。
- 下一步：验证无关 note 携带额外非交付字段时仍能忽略，并继续检查审计边界；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 非 note 事件畸形 msg 忽略边界小步
- 在有效交付 note 前后加入缺少 `msg` 与携带非 JSON `msg` 的非 note 事件；审计仍与仅含有效 note 的基线一致通过。
- 确认事件列表保持不变；畸形 `msg` 仅在非 note 事件中，未改变 note 校验语义或接口。
- 验证：定向边界测试 1 项通过；`python3 -B -m unittest discover -s tests` 172 项通过，退出码 0。
- 下一步：检查交付 note 对额外元数据字段的兼容边界，避免误把交付字段缺失的 note 当成声明；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 无关 note 附加元数据兼容小步
- 为无关 note 添加 `metadata` 与 `trace_id` 字段，并与缺少 `msg`、畸形 `msg` 的非 note 事件一起置于有效交付 note 前后；审计仍与单条有效 note 基线一致通过。
- 确认事件输入不变；试加 `artifact` 字段曾触发交付声明校验，故本用例限定在不含交付字段的无关 note，未修改契约或实现。
- 验证：定向元数据兼容测试 1 项通过；`python3 -B -m unittest discover -s tests` 172 项通过，退出码 0。
- 下一步：检查重复有效 note 的未知元数据变化不会改变最终验收；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 有效交付 note 未知元数据兼容小步
- 扩展未知元数据正例为连续两条有效交付 note，分别携带不同 `trace_id` 与 `metadata`；均不影响来源和产物验收。
- 校验前后事件序列及对象内容一致；未修改实现或接口。
- 验证：定向兼容测试 1 项通过；`python3 -B -m unittest discover -s tests` 173 项通过，退出码 0。
- 下一步：检查重复有效 note 的来源变化不能沿用先前 `auto` 声明；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 连续有效 note 产物声明匹配边界小步
- 新增两条格式均有效的交付 note，但后一条指向项目内另一份同内容 HTML；审计因末条产物路径与交付元数据不符而拒绝。
- 验证事件序列不变；表明后一条有效声明不能被较早匹配的 note 覆盖，未修改实现或接口。
- 验证：定向产物声明边界测试 1 项通过；`python3 -B -m unittest discover -s tests` 174 项通过，退出码 0。
- 下一步：检查重复有效 note 的来源变化不能沿用先前 `auto` 声明；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 连续交付 note 来源变化边界小步
- 新增 `auto` 后追加 `reviewer` 来源的有效交付 note 正反例：按 `auto` 审计仅报 `source mismatch`，按末条来源 `reviewer` 审计通过，不能回退采用早期来源。
- 两次审计后事件序列不变；未修改实现或接口。
- 验证：定向来源测试 1 项通过；完善正反例后 `python3 -B -m unittest discover -s tests` 175 项通过，退出码 0。
- 下一步：检查来源不匹配的有效 note 后追加匹配 note 时是否按末条来源恢复验收；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 来源不匹配后追加匹配声明恢复验收小步
- 扩展来源变化正反例：在 `auto → reviewer` 序列后追加有效 `auto` note，使用迭代输入审计恢复通过；按 `reviewer` 审计则仅报 `source mismatch`，确认采用末条有效来源。
- 确认原事件序列、新序列及产物元数据均不变；未修改实现或接口。
- 验证：`python3 -B -m unittest discover -s tests` 175 项通过，退出码 0。
- 下一步：验证产物声明不匹配后追加匹配声明可恢复，但历史格式错误仍会拒绝；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 产物声明不匹配后追加匹配 note 恢复验收小步

- 扩展产物路径边界用例：末条有效 note 指向其他同内容文件时因 `artifact mismatch` 拒绝；再追加与审计元数据一致的有效 note 后恢复通过。
- 确认恢复前后输入事件均保持不变；未修改实现或接口。

## S1 产物声明恢复后保留历史格式错误小步
- 扩展产物路径恢复测试，分别插入非法 JSON 与非对象 note，再追加匹配声明；正常恢复正例仍通过，两类历史格式错误均导致拒绝且仅保留对应原因。
- 确认反例的事件序列和产物元数据均不变；未修改实现或接口。
- 验证：`python3 -B -m unittest discover -s tests` 175 项通过，退出码 0。
- 下一步：检查事件迭代器中途异常时的失败封闭边界；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 事件迭代中断失败封闭小步
- 新增黑板事件迭代器在有效 note 后抛出 `RuntimeError` 的反例；审计捕获中途读取失败并返回 `invalid events`，不回退采用已读成功 note。
- 实现将事件遍历包裹在异常边界内，保留既有 JSON、来源和产物错误原因；未修改共享契约接口。
- 验证：新增定向迭代中断测试通过；`python3 -B -m unittest discover -s tests` 176 项通过，退出码 0。
- 下一步：检查迭代失败前已读到非字典事件时是否同时保留结构错误与迭代错误；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。
- 验证：`python3 -B -m unittest discover -s tests` 175 项通过，退出码 0。

## S1 迭代中断与历史 note 错误顺序小步
- 对非法 JSON 与非对象 note 分别验证：迭代正常结束仅返回原格式错误；在这些事件后中断则按顺序追加 `invalid events`，后续成功 note 不参与回退。
- 确认输入事件与元数据不变；未修改实现或接口。
- 验证：`python3 -B -m unittest discover -s tests` 177 项通过，退出码 0。
- 下一步：检查迭代失败前已读到非字典事件时是否同时保留结构错误与迭代错误；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 非字典事件与迭代中断错误顺序小步
- 新增有效 note 后出现字符串事件、随后迭代器抛出 `OSError` 的反例；审计按顺序返回 `invalid event` 与 `invalid events`，不回退采用已读成功 note。
- 确认事件前缀及产物元数据保持不变；未修改共享契约接口。
- 验证：定向顺序测试通过；`python3 -B -m unittest discover -s tests` 178 项通过，退出码 0。
- 下一步：检查事件迭代器在异常后再次被消费时的封闭性，避免审计隐式重试；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 None 事件与迭代中断组合小步
- 新增有效 note 后返回 `None` 事件并在下一次迭代抛出 `StopIteration` 的边界；审计返回有序的 `invalid event` 与 `invalid events`，不接受已读成功 note。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 179 项通过，退出码 0。
- 下一步：检查事件迭代器在异常后再次被消费时的封闭性，避免审计隐式重试；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 事件迭代失败不隐式重试小步
- 新增一次性失败迭代器：首次遍历直接抛出，若被隐式重试本可返回有效 note；审计仅返回 `invalid events` 与 `missing delivery note`，并确认 `__iter__` 只调用一次。
- 验证：定向重试边界测试通过；`python3 -B -m unittest discover -s tests` 180 项通过，退出码 0。
- 下一步：检查 note payload 在 `get`/索引操作异常时是否返回结构化拒绝，不暴露实现异常；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 异常字典事件失败封闭小步
- 新增自定义字典子类在读取事件类型时抛出 `RuntimeError` 的反例；审计捕获并返回 `invalid events` 与 `missing delivery note`，未向调用端泄漏异常。
- 未修改共享接口；定向测试通过，`python3 -B -m unittest discover -s tests` 181 项通过，退出码 0。
- 下一步：检查 note 事件索引操作异常时是否返回结构化拒绝，不暴露实现异常；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 异常 note 索引失败封闭小步
- 新增 note 字典子类在读取 `msg` 时抛出 `RuntimeError` 的反例；审计返回 `invalid events` 与 `missing delivery note`，不泄漏索引异常。
- 未修改共享接口；验证：定向索引异常测试通过，`python3 -B -m unittest discover -s tests` 182 项通过，退出码 0。
- 下一步：检查事件迭代过程中对象属性访问异常仍统一失败封闭；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 事件迭代器创建失败封闭小步
- 为 `__iter__` 自身抛出 `TypeError`、`ValueError`、`OSError`、`RuntimeError` 分别增加正反例：均返回结构化 `invalid events`，保留先验 `invalid provenance` 原因且只调用一次；普通迭代器仍正常通过。
- 扩大迭代器创建边界的异常捕获，不改变函数签名或共享契约；定向测试通过，`python3 -B -m unittest discover -s tests` 183 项通过，退出码 0。
- 下一步：检查事件迭代过程中对象属性访问异常仍统一失败封闭；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 事件对象访问异常矩阵小步
- 扩展自定义事件字典 `get` 异常覆盖为 `TypeError`、`ValueError`、`OSError`、`RuntimeError`，均返回 `invalid events` 与 `missing delivery note`，不泄漏底层异常。
- 未修改实现或共享契约；验证：定向异常矩阵测试通过，`python3 -B -m unittest discover -s tests` 183 项通过，退出码 0。
- 下一步：检查 note 事件索引异常矩阵与既有 JSON 解析错误原因顺序；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 note 索引异常矩阵与历史 JSON 错误顺序小步
- 扩展 note 索引异常矩阵：`TypeError`、`ValueError` 返回 `note is not JSON`，`OSError`、`RuntimeError` 返回 `invalid events`，均保留 `missing delivery note` 并拒绝验收。
- 新增先有 JSON 解析错误、后有索引 `OSError` 的反例，确认原因按 `note is not JSON`、`invalid events`、`missing delivery note` 排序。
- 未修改实现或接口；验证：`python3 -B -m unittest discover -s tests` 184 项通过，退出码 0。
- 下一步：检查普通字典 note 的缺失 `msg` 与索引异常分类是否一致，并补输入不变断言；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 缺失 msg 与索引异常分类一致性小步
- 新增缺失 `msg` 的普通字典与抛出 `KeyError` 的 note 子类组合；两者均返回 `note is not JSON`，原因顺序稳定并保留 `missing delivery note`。
- 审计前后事件对象完全一致；未修改实现或共享接口。
- 验证：定向分类测试通过；`python3 -B -m unittest discover -s tests` 185 项通过，退出码 0。
- 下一步：检查 note 事件 `type` 字段缺失、非字符串值与索引异常组合的结构化拒绝；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 note type 缺失与非字符串组合边界小步
- 新增缺失 `type`、数值 `type` 与索引抛出 `OSError` 的事件组合；前两者按非 note 忽略，后者返回 `invalid events`，最终统一追加 `missing delivery note`。
- 事件输入保持不变；未修改实现或共享接口。
- 验证：定向结构边界测试通过；`python3 -B -m unittest discover -s tests` 186 项通过，退出码 0。
- 下一步：检查布尔 `type`、空字符串 `type` 与合法 note 的排序是否影响末条声明选择；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 布尔与空 type 环绕合法 note 小步
- 在两条有效交付 note 前后插入布尔 `type=True` 与空字符串 `type` 事件；审计仍通过并采用末条合法 note，迭代输入保持不变。
- 未修改实现或共享接口；验证：定向排序测试通过，`python3 -B -m unittest discover -s tests` 187 项通过，退出码 0。
- 下一步：检查大小写或带空白的 `type` 值是否按非 note 忽略，并确认不误触发 JSON 解析；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 大小写与空白 type 忽略小步
- 在有效 note 前后加入 `NOTE` 与带前后空白的 ` note ` 事件；均按非 note 忽略，不触发其非法 `msg` 解析，末条合法 note 仍通过。
- 事件列表保持不变；未修改实现或共享接口。
- 验证：定向 type 边界测试通过；`python3 -B -m unittest discover -s tests` 188 项通过，退出码 0。
- 下一步：检查 `type` 为自定义字符串子类且比较操作抛异常时的失败封闭行为；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 自定义字符串 type 比较异常失败封闭小步
- 新增自定义 `str` 子类在 `type` 比较时分别抛出 `TypeError`、`ValueError`、`OSError`、`RuntimeError` 的反例；审计将比较异常收敛为 `invalid events` 与 `missing delivery note`，不向调用端泄漏底层异常。
- 修正测试输入不变断言，直接保存原始 `type` 对象身份，避免 `deepcopy` 生成不同子类实例造成误报；未修改实现或共享接口。
- 验证：定向比较异常测试通过；`python3 -B -m unittest discover -s tests` 189 项通过，退出码 0。
- 下一步：检查 note payload 来源比较异常的失败封闭与历史错误顺序；内容签名只筛查格式，不证明来源或全部内容真实性，decision/supersede payload 仍待主会话裁决。

## S1 交付来源比较异常失败封闭小步
- `verify_delivery_audit` 现在将来源或产物元数据比较期间的异常收敛为 `invalid events`，保留此前 JSON/事件错误顺序，不向调用端泄漏比较实现异常。
- 新增 `TypeError`、`ValueError`、`OSError`、`RuntimeError` 来源比较反例，确认输入事件与 artifact 不变；未修改共享事件或报告接口。
- 验证：定向来源比较异常测试通过；`python3 -B -m unittest discover -s tests` 190 项通过，退出码 0。
- 下一步：补产物元数据比较异常的对称边界，继续保持失败封闭与输入不变；decision/supersede payload 仍待主会话裁决。

## S1 交付产物比较异常对称边界小步
- 新增自定义产物字典在相等/不等比较时抛出四类异常的反例；审计统一返回 `invalid events`，不泄漏比较异常并保持事件与产物元数据不变。
- 来源比较与产物比较共用失败封闭边界；未修改共享事件、报告或导出接口。
- 验证：定向产物比较异常测试通过；`python3 -B -m unittest discover -s tests` 191 项通过，退出码 0。
- 下一步：检查比较异常与既有来源/产物不匹配原因的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 交付审计错误顺序边界小步
- 新增来源与产物同时不匹配且此前存在非法 JSON 的反例，确认审计按历史解析错误、来源不匹配、产物不匹配顺序返回结构化原因。
- 输入事件及 artifact 元数据保持不变；未修改实现或共享接口。
- 验证：定向错误顺序测试通过；`python3 -B -m unittest discover -s tests` 192 项通过，退出码 0。
- 下一步：继续检查交付审计中 note payload 比较及重复字段边界；decision/supersede payload 仍待主会话裁决。

## S1 重复字段与比较异常组合小步
- 扩展既有产物比较异常测试：四类异常分别组合重复 source 字段、来源不匹配，确认原因按 `note is not JSON`、`source mismatch`、`invalid events` 排序，后续合法 note 不抹去重复字段错误。
- 对照普通产物字典验证正常比较仍通过或保留既有错误，事件与元数据保持不变；未修改实现或共享接口。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 192 项通过，退出码 0。
- 下一步：检查未知 metadata 内嵌重复字段的拒绝与唯一字段正例，避免未知字段成为歧义入口；decision/supersede payload 仍待主会话裁决。

## S1 未知 metadata 重复字段拒绝小步
- 新增未知 metadata 对象、Unicode 转义后同名键及数组嵌套对象内重复键的反例；严格 JSON hook 拒绝所有重复字段，后续合法 note 不会掩盖错误。
- 对应唯一字段 payload 正例及输入不变断言通过；未修改事件契约或审计接口。
- 验证：定向 metadata 测试通过；`python3 -B -m unittest discover -s tests` 193 项通过，退出码 0。
- 下一步：检查重复字段与迭代中断的原因顺序，确保解析拒绝和读取失败均可见；decision/supersede payload 仍待主会话裁决。

## S1 metadata 重复字段与迭代中断组合小步
- 扩展既有 metadata 正反例，迭代器在全部事件后抛出 OSError 时，重复字段错误后追加 `invalid events`；唯一字段流中断同样拒绝，已有合法 note 不掩盖读取失败，输入保持不变。
- 修正 Unicode 同名键用例为 raw 字符串，使 JSON 解码器实际接收转义序列，避免 Python 预先解码导致用例重复；未修改实现或共享接口。
- 验证：定向 metadata 组合测试通过；`python3 -B -m unittest discover -s tests` 193 项通过，退出码 0。
- 下一步：检查产物元数据校验前的字段读取异常是否仍会泄漏，补失败封闭正反例；decision/supersede payload 仍待主会话裁决。

## S1 产物字段读取异常失败封闭修复小步
- 将产物 path/format/bytes_written 的元数据读取纳入校验异常边界；自定义字典字段访问异常现在返回 `invalid artifact`，避免无人值守审计直接中断，未改共享接口。
- 新增 get/索引与五类异常共 20 组反例，确认事件、元数据不变，恢复普通字典后同一有效交付正常通过。
- 验证：修复前定向反例复现 TypeError 泄漏；修复后定向测试通过，`python3 -B -m unittest discover -s tests` 194 项通过，退出码 0。
- 下一步：检查 provenance.strip 异常的结构化拒绝及输入不变边界；decision/supersede payload 仍待主会话裁决。

## S1 provenance 校验异常失败封闭小步
- 将 `provenance` 类型/空白校验纳入异常边界；自定义字符串 `strip()` 抛出异常时返回 `invalid provenance`，不泄漏底层错误，正常字符串比较仍按原规则执行。
- 新增四类校验异常正反例并确认事件、来源对象保持不变；未修改共享事件或报告接口。
- 验证：定向 provenance 测试通过；`python3 -B -m unittest discover -s tests` 195 项通过，退出码 0。
- 下一步：检查 provenance 比较与校验异常同时发生时的原因顺序，继续保持失败封闭；decision/supersede payload 仍待主会话裁决。

## S1 provenance 校验与比较异常组合小步
- 新增来源对象同时在 `strip()` 校验和不等比较中抛错、且事件流含非法 JSON 的组合反例；结果稳定按 `invalid provenance`、`note is not JSON`、`invalid events` 排序。
- 确认失败封闭且事件、来源及 artifact 均不变；无需进一步实现改动或接口调整。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 196 项通过，退出码 0。
- 下一步：检查 note source 类型子类字段读取及空白校验异常；decision/supersede payload 仍待主会话裁决。

## S1 note source 空白校验异常失败封闭小步
- 新增解析后 source 字符串子类 `strip()` 对四类异常的反例；审计把 payload 验证异常收敛为 `invalid events` 与 `missing delivery note`，不泄漏内部异常或回退早先成功 note。
- 测试使用标准库 mock 替换 JSON 解析结果，以覆盖普通 JSON 无法构造的字符串子类；事件输入保持不变，未修改接口。
- 验证：定向 source 校验测试通过；`python3 -B -m unittest discover -s tests` 197 项通过，退出码 0。
- 下一步：检查 note source 比较异常与旧 note 错误的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 note source 比较异常顺序小步
- 新增旧 note JSON 解析失败后，后续 source 字符串子类在相等比较时抛错的组合反例；审计依次返回 `note is not JSON`、`invalid events`，不丢失原失败原因。
- 通过 mock 注入不可由 JSON 文本构造的子类值，并确认事件输入不变；未修改共享接口。
- 验证：定向比较顺序测试通过；`python3 -B -m unittest discover -s tests` 198 项通过，退出码 0。
- 下一步：检查 note source 可迭代对象/非字符串值边界及拒绝原因稳定性；decision/supersede payload 仍待主会话裁决。

## S1 note source 非字符串值拒绝小步
- 新增 `null`、整数、布尔、数组及对象作为 source 的反例；均返回稳定的 `invalid note source` 与 `source mismatch`，不能被前置有效交付 note 覆盖。
- 逐例验证事件输入不变；既有字符串来源正例保持有效，未修改实现或共享接口。
- 验证：定向 source 类型测试通过；`python3 -B -m unittest discover -s tests` 199 项通过，退出码 0。
- 下一步：检查 note source 空白字符串及缺失 source 的原因组合，确保交付声明不能降级或回退；decision/supersede payload 仍待主会话裁决。

## S1 note source 空白与缺失回退边界小步
- 新增缺失 source、空串、ASCII 空白及 Unicode 空白 payload 的反例；均返回 `invalid note source` 与 `source mismatch`，追加后续合法 note 仍保留最新非法声明错误，不回退旧成功记录。
- 输入迭代器和 artifact 元数据保持不变，并确认单独合法 note 继续通过；未修改共享接口。
- 验证：定向空白/缺失测试通过；`python3 -B -m unittest discover -s tests` 200 项通过，退出码 0。
- 下一步：检查 source 字符串子类返回非字符串 strip 结果的边界；decision/supersede payload 仍待主会话裁决。

## S1 source.strip 返回值类型约束小步
- 修复 source 字符串子类 `strip()` 返回真值非字符串仍可通过的问题；现在必须返回非空字符串，否则记录 `invalid note source`。
- 增加 None/数值/布尔/容器/普通对象/空串反例与合法字符串正例，通过 mock 注入 JSON 无法直接构造的子类值；事件输入不变，未修改共享接口。
- 验证：定向 strip 返回值测试通过；`python3 -B -m unittest discover -s tests` 201 项通过，退出码 0。
- 下一步：检查 provenance.strip 返回值类型是否与 source 校验一致；decision/supersede payload 仍待主会话裁决。

## S1 provenance.strip 返回值类型约束小步
- 修复 provenance 字符串子类 `strip()` 返回真值非字符串仍可通过的问题；现在必须返回非空字符串，否则记录 `invalid provenance`。
- 增加 None/数值/布尔/容器/普通对象/空串反例与合法字符串正例，确认事件、来源对象保持不变；未修改共享接口。
- 验证：定向 provenance strip 返回值测试通过；`python3 -B -m unittest discover -s tests` 202 项通过，退出码 0。
- 下一步：继续检查 source/provenance 校验与比较异常的组合边界；decision/supersede payload 仍待主会话裁决。

## S1 source 校验与比较异常顺序小步
- 新增 source 字符串子类 `strip()` 返回非字符串且不等比较抛错的组合反例；审计稳定按 `note is not JSON`、`invalid note source`、`invalid events` 顺序返回，不泄漏底层异常或回退旧记录。
- 确认事件输入保持不变，未修改共享接口。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 203 项通过，退出码 0。
- 下一步：继续检查 provenance/source 双方异常与 artifact 比较异常的组合边界；decision/supersede payload 仍待主会话裁决。

## S1 provenance/source 与 artifact 异常顺序小步
- 新增 provenance、note source 同时校验失败并叠加 artifact 比较异常的反例；审计稳定按 `invalid provenance`、`invalid note source`、`invalid events` 顺序返回，失败封闭且不泄漏底层异常。
- 确认事件、artifact 与 provenance 输入保持不变，未修改共享接口。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 204 项通过，退出码 0。
- 下一步：继续检查多条 note 中最新声明的异常组合与原因顺序；decision/supersede payload 仍待主会话裁决。

## S1 多条 note 异常历史与最新声明小步
- 新增多条 note 同时包含非法 source、非法 artifact、非法 JSON 及后续合法 note 的组合反例；审计保留历史错误并按事件顺序返回，不被最新合法声明覆盖。
- 确认迭代输入保持不变，未修改共享接口。
- 验证：定向多 note 测试通过；`python3 -B -m unittest discover -s tests` 205 项通过，退出码 0。
- 下一步：继续检查多条 note 中来源与产物不匹配和解析错误的稳定排序；decision/supersede payload 仍待主会话裁决。

## S1 多条 note 解析错误与最新不匹配排序小步
- 新增两次非法 JSON 与最新 source/artifact 不匹配 note 的组合反例；审计按历史解析错误、来源不匹配、产物不匹配顺序稳定返回，未被中间合法 note 覆盖。
- 确认事件输入保持不变，未修改共享接口。
- 验证：定向排序测试通过；`python3 -B -m unittest discover -s tests` 206 项通过，退出码 0。
- 下一步：继续检查 note 解析成功但 payload 类型异常与后续不匹配声明的组合；decision/supersede payload 仍待主会话裁决。

## S1 多条 note 非对象 payload 与最新不匹配排序小步
- 新增多条 note 中 list/number payload 错误与最新 source/artifact 不匹配的组合反例；审计按历史 payload 错误、来源不匹配、产物不匹配顺序返回，不被中间合法 note 覆盖。
- 确认迭代输入保持不变，未修改共享接口。
- 验证：定向排序测试通过；`python3 -B -m unittest discover -s tests` 207 项通过，退出码 0。
- 下一步：检查 note 类型字段异常与 payload 校验错误的跨事件排序；decision/supersede payload 仍待主会话裁决。

## S1 note 类型比较异常与 payload 错误顺序小步
- 新增 payload 非对象错误先于 note `type` 字符串子类比较异常的跨事件反例；审计按 `note payload must be an object`、`invalid events`、`missing delivery note` 顺序返回并保持事件字段不变。
- 修正自定义 type 子类输入断言，避免比较钩子在测试断言阶段泄漏异常；未修改共享接口。
- 验证：定向类型排序测试通过；`python3 -B -m unittest discover -s tests` 208 项通过，退出码 0。
- 下一步：继续检查 note type 异常与既有合法 note 的恢复/不覆盖边界；decision/supersede payload 仍待主会话裁决。

## S1 note type 异常与合法 note 保留小步
- 新增合法 note 后发生 type 字符串子类比较异常的反例；审计保留既有 note 但仍按 `invalid events` 拒绝，不因先前成功记录而放行中断流。
- 确认事件字段保持不变，未修改共享接口。
- 验证：定向恢复边界测试通过；`python3 -B -m unittest discover -s tests` 209 项通过，退出码 0。
- 下一步：继续检查 note type 异常与迭代器中断、既有 payload 错误的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 note type 异常与迭代中断组合顺序小步
- 新增 payload 非对象错误后，note type 字符串子类比较异常并伴随迭代器抛出 OSError 的反例；审计按 `note payload must be an object`、`invalid events`、`missing delivery note` 稳定拒绝。
- 确认事件字段保持不变，未修改共享接口。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 210 项通过，退出码 0。
- 下一步：继续检查跨多条 note 的 type 异常排序与旧成功记录保留；decision/supersede payload 仍待主会话裁决。

## S1 跨 note type 异常与既有解析错误小步
- 新增非法 JSON、合法交付 note、type 比较异常跨多条 note 的组合反例；审计按 `note is not JSON`、`invalid events` 拒绝，保留既有成功记录但不因其放行异常流。
- 确认各事件字段保持不变，未修改共享接口。
- 验证：定向跨 note 测试通过；`python3 -B -m unittest discover -s tests` 211 项通过，退出码 0。
- 下一步：继续检查多条 note 中 type 异常与来源/产物不匹配原因的交错排序；decision/supersede payload 仍待主会话裁决。

## S1 type 异常与 source/artifact 不匹配排序小步
- 新增非法 JSON、source/artifact 不匹配 note、type 比较异常交错的跨 note 反例；审计稳定按 `note is not JSON`、`invalid events`、`source mismatch`、`artifact mismatch` 返回。
- 确认事件内容与自定义 type 对象保持不变，未修改共享接口。
- 验证：定向交错排序测试通过；`python3 -B -m unittest discover -s tests` 212 项通过，退出码 0。
- 下一步：继续检查未知事件、note type 比较异常与 note 字段读取异常之间的顺序；decision/supersede payload 仍待主会话裁决。

## S1 未知事件与 note 字段缺失、type 异常顺序小步
- 新增未知事件、缺失 `msg` 的 note、type 字符串子类比较异常交错反例；审计按 `note is not JSON`、`invalid events`、`missing delivery note` 稳定拒绝。
- 确认未知事件与自定义 type 字段保持不变，未修改共享接口。
- 验证：定向字段顺序测试通过；`python3 -B -m unittest discover -s tests` 213 项通过，退出码 0。
- 下一步：继续检查 note 字段索引异常与 type 比较异常的跨事件顺序；decision/supersede payload 仍待主会话裁决。

## S1 note 字段索引与 type 异常跨事件顺序小步
- 新增缺失 `msg` 字段索引错误先于 type 字符串子类比较异常的跨事件反例；审计稳定按 `note is not JSON`、`invalid events`、`missing delivery note` 返回。
- 确认事件字段及自定义 type 对象保持不变，未修改共享接口。
- 验证：定向索引顺序测试通过；`python3 -B -m unittest discover -s tests` 214 项通过，退出码 0。
- 下一步：继续检查 note 字段访问异常与既有合法 note 的保留/拒绝边界；decision/supersede payload 仍待主会话裁决。

## S1 note 字段访问异常与合法 note 保留小步
- 新增合法 note 后，后续 note 字段索引抛出 RuntimeError 的反例；审计保留既有 note 但仍按 `invalid events` 拒绝，不回退放行。
- 确认事件字段保持不变，未修改共享接口。
- 验证：定向字段访问测试通过；`python3 -B -m unittest discover -s tests` 215 项通过，退出码 0。
- 下一步：继续检查 note 字段访问异常与来源/产物比较错误的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 note 字段异常与最新来源/产物不匹配顺序小步
- 新增最新不匹配 note 后发生字段索引异常的组合反例；审计按 `invalid events`、`source mismatch`、`artifact mismatch` 顺序返回，保留此前声明且不泄漏底层异常。
- 确认事件字段保持不变，未修改共享接口。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 216 项通过，退出码 0。
- 下一步：继续检查 note 字段异常与历史解析错误、未知事件交错顺序；decision/supersede payload 仍待主会话裁决。

## S1 note 字段异常与历史解析、未知事件顺序小步
- 新增非法 JSON、未知 status 事件、来源/产物不匹配 note 与字段索引异常交错的反例；审计按 `note is not JSON`、`invalid events`、`source mismatch`、`artifact mismatch` 稳定返回。
- 确认未知事件及 note 字段保持不变，未修改共享接口。
- 验证：定向交错测试通过；`python3 -B -m unittest discover -s tests` 217 项通过，退出码 0。
- 下一步：继续检查 note 字段异常与 provenance/source 校验失败的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 note 字段异常与 provenance/source 校验顺序小步
- 新增 provenance `strip()` 返回非法类型、note source `strip()` 返回非法类型及后续字段索引异常的组合反例；审计按 `invalid provenance`、`invalid note source`、`invalid events`、`source mismatch` 顺序稳定拒绝。
- 确认事件与来源对象保持不变，未修改共享接口。
- 验证：定向校验顺序测试通过；`python3 -B -m unittest discover -s tests` 218 项通过，退出码 0。
- 下一步：继续检查上述校验异常与 artifact 比较/字段异常的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 artifact 字段异常与 provenance/source 校验顺序小步
- 新增 provenance/source `strip()` 类型无效与 artifact path 字段访问异常的组合反例；审计按 `invalid provenance`、`invalid artifact`、`invalid note source`、`invalid events` 稳定拒绝，不泄漏内部异常。
- 确认事件、artifact 与 provenance 输入保持不变，未修改共享接口。
- 验证：定向组合测试通过；`python3 -B -m unittest discover -s tests` 219 项通过，退出码 0。
- 下一步：继续检查 source 比较异常与 artifact 字段读取异常的交错顺序；decision/supersede payload 仍待主会话裁决。

## S1 source 比较异常与 artifact 字段读取异常顺序小步
- 新增 source 不等比较抛错与 artifact path 字段读取抛错的组合反例；审计按 `invalid artifact`、`invalid events` 稳定返回，不泄漏底层比较异常。
- 确认事件与 artifact 输入保持不变，未修改共享接口。
- 验证：定向交错测试通过；`python3 -B -m unittest discover -s tests` 220 项通过，退出码 0。
- 下一步：继续检查 source 比较异常与 artifact 结构非法、note 解析错误的联合顺序；decision/supersede payload 仍待主会话裁决。

## S1 source 比较异常与 artifact 非法、解析错误联合顺序小步
- 新增 source 不等比较异常、非法 artifact 路径与历史非法 JSON 的组合反例；审计稳定按 `invalid artifact`、`note is not JSON`、`invalid events` 返回，不泄漏异常。
- 确认事件与 artifact 输入保持不变，未修改共享接口。
- 验证：定向联合顺序测试通过；`python3 -B -m unittest discover -s tests` 221 项通过，退出码 0。
- 下一步：继续检查 source/artifact 比较错误与迭代器中断组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 source/artifact 比较异常与迭代中断顺序小步
- 新增 source 比较异常或 artifact 比较异常发生在事件迭代器中断后的组合反例；审计保留迭代失败并按 `invalid events`、比较相关原因稳定返回，不泄漏底层异常。
- 确认事件与 artifact 输入保持不变，未修改共享接口。
- 验证：定向中断组合测试通过；`python3 -B -m unittest discover -s tests` 222 项通过，退出码 0。
- 下一步：继续检查 source/artifact 比较异常与多次迭代中断、历史解析错误的重复原因边界；decision/supersede payload 仍待主会话裁决。

## S1 迭代中断与历史解析、最新不匹配顺序小步
- 新增非法 JSON、最新 source/artifact 不匹配 note 后迭代器抛出 OSError 的组合反例；审计按 `note is not JSON`、`invalid events`、`source mismatch`、`artifact mismatch` 顺序稳定返回。
- 确认事件前缀保持不变，未修改共享接口。
- 验证：定向中断排序测试通过；`python3 -B -m unittest discover -s tests` 223 项通过，退出码 0。
- 下一步：继续检查迭代中断与多次 source/artifact 比较异常的重复错误边界；decision/supersede payload 仍待主会话裁决。

## S1 解析/迭代错误与重复比较异常小步
- 新增历史非法 JSON、迭代器中断与 source 或 artifact 比较异常的组合反例；审计保留重复 `invalid events` 原因并按历史错误、比较错误顺序返回，不泄漏底层异常。
- 确认事件、artifact 输入保持不变，未修改共享接口。
- 验证：定向重复错误测试通过；`python3 -B -m unittest discover -s tests` 224 项通过，退出码 0。
- 下一步：继续检查重复比较异常与后续合法 note、未知事件的封闭边界；decision/supersede payload 仍待主会话裁决。

## S1 重复比较异常与未知/合法 note 封闭边界小步
- 新增 source 比较异常在未知事件环绕下重复调用仍稳定返回 `invalid events`，并确认后续合法 note 可覆盖此前普通不匹配声明；未泄漏比较异常。
- 确认事件输入保持不变，未修改共享接口。
- 验证：定向封闭边界测试通过；`python3 -B -m unittest discover -s tests` 225 项通过，退出码 0。
- 下一步：继续检查重复比较异常与非法 artifact、provenance 校验失败的组合收敛；decision/supersede payload 仍待主会话裁决。

## S1 重复比较异常与非法 artifact/provenance 组合收敛小步
- 新增 source/artifact 比较重复异常与非法 artifact、provenance 同时出现的反例；审计稳定优先返回 `invalid artifact`、`invalid provenance`、`invalid events`，不泄漏底层比较异常。
- 确认 artifact、provenance 与事件输入保持不变，未修改共享接口。
- 验证：定向 `test_repeated_comparison_error_with_invalid_artifact_and_provenance` 通过；`python3 -B -m unittest discover -s tests` 226 项通过，退出码 0。
- 下一步：继续检查重复比较异常与多次非法 artifact/provenance 的原因去重及保序边界；decision/supersede payload 仍待主会话裁决。

## S1 重复比较异常与重复原因保序边界小步
- 新增双重非法 JSON、非法 note source/artifact 与 provenance/artifact 校验失败交错反例；审计保留重复 `note is not JSON` 原因并按校验、解析、字段、比较顺序稳定返回。
- 确认重复调用结果一致，事件与 artifact 输入保持不变，未修改共享接口。
- 验证：定向 `test_repeated_comparison_error_keeps_duplicate_reason_order` 通过；`python3 -B -m unittest discover -s tests` 227 项通过，退出码 0。
- 下一步：继续检查重复比较异常与迭代中断同时发生时的重复原因保序；decision/supersede payload 仍待主会话裁决。

## S1 重复比较异常与迭代中断重复保序小步
- 新增非法 provenance、非法 artifact、历史解析错误、迭代器中断与 source 比较异常交错的重复调用反例；审计保留两次 `invalid events` 并按校验、解析、迭代、比较顺序稳定返回。
- 确认每次重建迭代器结果一致，事件前缀与 artifact 输入保持不变，未修改共享接口。
- 验证：定向 `test_repeated_comparison_error_with_iterator_interruptions_keeps_order` 通过；`python3 -B -m unittest discover -s tests` 228 项通过，退出码 0。
- 下一步：继续检查重复比较异常与多次迭代中断、缺失 delivery note 的收敛边界；decision/supersede payload 仍待主会话裁决。

## S1 重复中断与缺失 note 收敛边界小步
- 新增空迭代器中断导致缺失 delivery note、以及合法 note 后中断并触发 source 比较异常的重复调用反例；审计分别稳定返回 `missing delivery note` 或双重 `invalid events`，保留校验与字段错误顺序。
- 确认每次重建迭代器结果一致，未修改输入对象与共享接口。
- 验证：定向 `test_repeated_interruptions_converge_with_missing_note_and_comparison_error` 通过；`python3 -B -m unittest discover -s tests` 229 项通过，退出码 0。
- 下一步：继续检查重复中断与未知事件、note payload 错误叠加时的原因收敛；decision/supersede payload 仍待主会话裁决。

## S1 重复中断与未知/payload 错误收敛小步
- 新增未知事件、非法 JSON、非法 note source、迭代器中断与 source 比较异常交错的重复调用反例；审计忽略未知事件并按 provenance、解析、字段、迭代、比较顺序稳定保留错误。
- 确认重建迭代器与重复调用结果一致，事件前缀保持不变，未修改共享接口。
- 验证：定向 `test_repeated_interruptions_with_unknown_and_payload_errors_keep_order` 通过；`python3 -B -m unittest discover -s tests` 230 项通过，退出码 0。
- 下一步：继续检查重复中断与多条非法 note payload、artifact mismatch 的组合边界；decision/supersede payload 仍待主会话裁决。

## S1 重复中断与多条 payload 错误、mismatch 保序小步
- 新增多条非法 note payload、迭代器中断及最新 source/artifact mismatch 的重复调用反例；审计按解析、payload、迭代、来源、产物顺序稳定返回，未被中断覆盖。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_repeated_interruptions_with_multiple_payload_errors_keep_mismatch_order` 通过；`python3 -B -m unittest discover -s tests` 231 项通过，退出码 0。
- 下一步：继续检查多条非法 payload 与后续合法 note 恢复、再次中断的边界；decision/supersede payload 仍待主会话裁决。

## S1 多条 payload 错误恢复后中断拒绝小步
- 新增非法 JSON、非对象 payload、来源/产物不匹配 note 后追加合法 note 再中断的重复调用反例；审计允许最新合法 note 覆盖 mismatch，但保留历史错误与 `invalid events` 拒绝。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_multiple_payload_errors_then_valid_recovery_still_reject_interrupt` 通过；`python3 -B -m unittest discover -s tests` 232 项通过，退出码 0。
- 下一步：继续检查合法 note 恢复后再次出现非法 payload、未知事件与中断的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 合法恢复后晚到 payload 错误与未知事件保序小步
- 新增非法 JSON、来源/产物不匹配 note、合法恢复 note、未知事件、晚到非法 JSON 与再次中断的重复调用反例；审计保留两次解析错误和 `invalid events`，不被恢复 note 或未知事件覆盖。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_valid_recovery_then_late_payload_error_and_unknown_keep_order` 通过；`python3 -B -m unittest discover -s tests` 233 项通过，退出码 0。
- 下一步：继续检查晚到非对象 payload、非法字段与恢复 note 后中断的组合顺序；decision/supersede payload 仍待主会话裁决。

## S1 恢复后晚到非对象与非法字段保序小步
- 新增来源/产物 mismatch 后合法恢复、晚到非对象 payload、空 source、非法 artifact、未知事件与再次中断的重复调用反例；审计保留晚到字段错误及 `invalid events`，并按字段、迭代、来源、产物顺序返回。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_late_nonobject_and_invalid_fields_after_recovery_keep_order` 通过；`python3 -B -m unittest discover -s tests` 234 项通过，退出码 0。
- 下一步：继续检查晚到非法字段后再次合法恢复、再中断时历史错误保留边界；decision/supersede payload 仍待主会话裁决。

## S1 晚到非法字段后恢复与中断拒绝小步
- 新增非法 note source/artifact 后追加合法 note、未知事件与迭代中断的重复调用反例；审计保留字段错误，即使最新 note 合法也按 `invalid events` 拒绝。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_late_invalid_fields_then_valid_recovery_still_reject_interrupt` 通过；`python3 -B -m unittest discover -s tests` 235 项通过，退出码 0。
- 下一步：继续检查多次晚到非法字段、合法恢复与来源/产物 mismatch 的原因累积边界；decision/supersede payload 仍待主会话裁决。

## S1 多次晚到非法字段与 mismatch 原因累积小步
- 新增两组非法 note source/artifact、合法恢复 note、再次非法字段、再次恢复后 mismatch 与迭代中断的重复调用反例；审计按字段错误累积、迭代、来源、产物顺序稳定返回。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_multiple_late_invalid_fields_recovery_and_mismatch_accumulate` 通过；`python3 -B -m unittest discover -s tests` 236 项通过，退出码 0。
- 下一步：继续检查重复字段错误在合法恢复后再次中断且无 mismatch 时的原因截断边界；decision/supersede payload 仍待主会话裁决。

## S1 重复字段错误恢复后无 mismatch 中断小步
- 新增两组非法 note source/artifact、合法恢复 note、未知事件与迭代中断的重复调用反例；审计保留全部字段错误并仅追加 `invalid events`，不产生多余 mismatch。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_repeated_field_errors_then_recovery_interrupt_without_mismatch` 通过；`python3 -B -m unittest discover -s tests` 237 项通过，退出码 0。
- 下一步：继续检查重复字段错误与后续 mismatch 交错、无合法恢复时的原因排序；decision/supersede payload 仍待主会话裁决。

## S1 重复字段错误与 mismatch 无恢复保序小步
- 新增两组非法 note source/artifact 后直接追加来源/产物 mismatch note 与迭代中断的重复调用反例；审计保留字段错误、迭代错误及最新 mismatch，顺序稳定。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_repeated_field_errors_then_mismatch_without_recovery_keep_order` 通过；`python3 -B -m unittest discover -s tests` 238 项通过，退出码 0。
- 下一步：继续检查重复字段错误、mismatch 与合法恢复交错后再次中断的覆盖边界；decision/supersede payload 仍待主会话裁决。

## S1 字段错误与 mismatch 交错恢复后中断小步
- 新增非法字段、来源/产物 mismatch、再次非法字段、合法恢复 note、未知事件与迭代中断的重复调用反例；审计保留字段错误并由合法恢复清除 mismatch，最终按 `invalid events` 拒绝。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_field_errors_mismatch_then_recovery_reject_interrupt_without_mismatch` 通过；`python3 -B -m unittest discover -s tests` 239 项通过，退出码 0。
- 下一步：继续检查恢复后再次 mismatch、字段错误和中断的最新 note 覆盖边界；decision/supersede payload 仍待主会话裁决。

## S1 恢复后再次 mismatch 与字段错误覆盖小步
- 新增合法恢复、来源/产物 mismatch、非法字段、再次合法恢复、再次 mismatch 与迭代中断的重复调用反例；审计保留字段错误和迭代错误，并按最新 mismatch 返回来源/产物原因。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_recovery_then_mismatch_and_fields_keep_latest_mismatch_on_interrupt` 通过；`python3 -B -m unittest discover -s tests` 240 项通过，退出码 0。
- 下一步：继续检查连续 mismatch 与合法恢复交错、字段错误历史保留的重复调用边界；decision/supersede payload 仍待主会话裁决。

## S1 连续 mismatch 恢复与晚到字段错误保序小步
- 新增连续两次 mismatch、合法恢复、晚到非法字段、再次 mismatch 与迭代中断的重复调用反例；审计保留字段错误和迭代错误，并仅比较最新 mismatch。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_consecutive_mismatch_recovery_and_late_field_keep_latest_order` 通过；`python3 -B -m unittest discover -s tests` 241 项通过，退出码 0。
- 下一步：继续检查连续 mismatch 后多次合法恢复、晚到 payload 错误与中断的原因覆盖边界；decision/supersede payload 仍待主会话裁决。

## S1 连续 mismatch 多次恢复后 payload 错误中断小步
- 新增 mismatch、合法恢复、再次 mismatch、再次恢复、晚到非对象 payload 与迭代中断的重复调用反例；审计清除已恢复 mismatch，仅保留 payload 错误与 `invalid events`。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_repeated_mismatch_and_recovery_then_payload_error_rejects_interrupt` 通过；`python3 -B -m unittest discover -s tests` 242 项通过，退出码 0。
- 下一步：继续检查恢复后晚到非法 source/artifact 与再次 mismatch 的混合顺序；decision/supersede payload 仍待主会话裁决。

## S1 恢复后晚到非法字段与再次 mismatch 混合顺序小步
- 新增合法恢复、晚到非法 source/artifact、再次来源/产物 mismatch 与迭代中断的重复调用反例；审计保留字段、迭代及最新 mismatch 原因顺序。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_recovery_then_late_invalid_fields_and_mismatch_keep_order` 通过；`python3 -B -m unittest discover -s tests` 243 项通过，退出码 0。
- 下一步：继续检查晚到非法字段后多次合法恢复、再次 mismatch 与未知事件叠加边界；decision/supersede payload 仍待主会话裁决。

## S1 晚到字段多次恢复与 mismatch、未知事件保序小步
- 新增晚到非法 source/artifact、多次合法恢复、两次 mismatch、未知事件与迭代中断的重复调用反例；审计保留字段和迭代错误，并按最新 mismatch 返回来源/产物原因。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_late_fields_multiple_recoveries_and_mismatch_with_unknown_keep_order` 通过；`python3 -B -m unittest discover -s tests` 244 项通过，退出码 0。
- 下一步：继续检查多次恢复后无 mismatch、晚到字段错误重复累积与未知事件中断边界；decision/supersede payload 仍待主会话裁决。

## S1 多次恢复无 mismatch 与晚到字段错误累积小步
- 新增多次合法恢复、两组非法 source/artifact、未知事件与迭代中断的重复调用反例；审计不产生 mismatch，保留全部字段错误并追加 `invalid events`。
- 确认重建迭代器与重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_multiple_recoveries_without_mismatch_keep_late_field_errors_on_interrupt` 通过；`python3 -B -m unittest discover -s tests` 245 项通过，退出码 0。
- 下一步：继续检查恢复后再次 mismatch、字段错误和未知事件在无中断时的 missing note/覆盖边界；decision/supersede payload 仍待主会话裁决。

## S1 无中断恢复、未知事件与非法 note 覆盖小步
- 新增 mismatch、合法恢复、未知事件、晚到非法 source/artifact note 且无迭代中断的重复调用反例；审计保留最新非法 note 的字段和 mismatch 原因，未知事件不改变顺序。
- 确认重复调用结果一致，事件输入保持不变，未修改共享接口。
- 验证：定向 `test_recovery_mismatch_unknown_and_invalid_note_without_interrupt_keep_order` 通过；`python3 -B -m unittest discover -s tests` 246 项通过，退出码 0。
- 下一步：继续检查无中断场景下多条非法 note、合法恢复与 missing delivery note 的边界；decision/supersede payload 仍待主会话裁决。

## S1 多条非法 note 缺失 delivery note 原因保序小步
- 新增多条非法 note source/artifact 且无 delivery note 的重复调用反例；审计按字段错误顺序返回，并在末尾追加 `missing delivery note`。
- 确认重复调用结果一致、输入事件保持不变，未修改共享接口。
- 验证：定向 `test_multiple_invalid_notes_without_delivery_note_keep_missing_reason_order` 通过；`python3 -B -m unittest discover -s tests` 247 项通过，退出码 0。
- 下一步：继续检查多条非法 note、合法恢复与 missing delivery note 交错后的覆盖边界；decision/supersede payload 仍待主会话裁决。

## S1 非法 note 中间恢复清除 missing 原因小步
- 新增多条非对象/损坏 JSON note 在合法 delivery note 前后交错的反例；无恢复时保留并追加 `missing delivery note`，插入恢复后仅保留原错误顺序。
- 确认重复调用结果一致、迭代输入保持不变，未修改共享接口。
- 验证：定向 `test_recovery_between_invalid_notes_removes_missing_reason_preserving_order` 通过；`python3 -B -m unittest discover -s tests` 248 项通过，退出码 0。
- 下一步：继续检查合法恢复后再次缺失 note、未知事件与 payload 错误的组合边界；decision/supersede payload 仍待主会话裁决。

## S1 恢复后未知事件与 payload 错误省略 missing 原因小步
- 新增合法恢复后仅有未知事件、非对象 note 与损坏 JSON 的组合反例；无恢复基线追加 `missing delivery note`，恢复后保留 payload 错误顺序且不重复缺失原因。
- 确认重复迭代结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_recovery_then_unknown_events_and_payload_errors_omit_missing_reason` 通过；`python3 -B -m unittest discover -s tests` 249 项通过，退出码 0。
- 下一步：继续检查恢复后再次合法 note、字段 mismatch 与未知事件交错时的最新 note 覆盖边界；decision/supersede payload 仍待主会话裁决。

## S1 再次合法恢复覆盖 mismatch 与未知 payload 小步
- 新增两次合法 recovery 与来源/产物 mismatch、未知事件及末尾非对象 payload 交错反例；末尾合法 note 覆盖 mismatch，但保留 payload 错误。
- 确认重复迭代结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_second_valid_recovery_overrides_mismatch_around_unknown_payload` 通过；`python3 -B -m unittest discover -s tests` 250 项通过，退出码 0。
- 下一步：继续检查合法恢复覆盖 mismatch 后再次非法字段、重复未知事件与迭代中断的原因顺序；decision/supersede payload 仍待主会话裁决。

## S1 恢复后字段错误、重复未知事件与中断保序小步
- 新增 mismatch 后合法恢复、重复未知事件、晚到非法字段与迭代中断的交错反例；审计仅比较最新非法 note，并按字段、迭代、来源、产物顺序返回。
- 确认重复调用结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_recovery_then_late_fields_unknowns_and_interrupt_keep_latest_order` 通过；`python3 -B -m unittest discover -s tests` 251 项通过，退出码 0。
- 下一步：继续检查字段错误恢复后再次 mismatch、未知事件和 payload 错误交错时的原因覆盖；decision/supersede payload 仍待主会话裁决。

## S1 字段错误恢复后 mismatch、payload 与中断保序小步
- 新增字段错误后合法恢复、再次来源/产物 mismatch、未知事件、损坏 JSON 与迭代中断交错反例；审计保留历史字段和 payload 错误，并仅比较最新 mismatch。
- 确认重复调用结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_field_errors_recovery_then_mismatch_payload_and_interrupt_keep_order` 通过；`python3 -B -m unittest discover -s tests` 252 项通过，退出码 0。
- 下一步：继续检查 mismatch 后合法恢复、重复字段错误与多次 payload 失败的原因覆盖；decision/supersede payload 仍待主会话裁决。

## S1 mismatch 恢复后重复字段与 payload 失败保序小步
- 新增 mismatch 后合法恢复、两组非法字段、两次损坏 JSON、未知事件与迭代中断交错反例；审计保留全部历史错误并比较最后非法 note。
- 确认重复调用结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_mismatch_recovery_repeated_fields_and_payload_failures_keep_order` 通过；`python3 -B -m unittest discover -s tests` 253 项通过，退出码 0。
- 下一步：继续检查多次 mismatch 恢复后字段错误与 payload 错误交错、无中断时的最新 note 覆盖；decision/supersede payload 仍待主会话裁决。

## S1 多次 mismatch 恢复无中断最新 note 覆盖小步
- 新增两次 mismatch、合法恢复、非法字段、损坏 JSON、未知事件与再次合法恢复的无中断反例；验证最新 mismatch 与最终合法 note 分别覆盖来源/产物错误。
- 确认重复迭代结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_multiple_mismatch_recoveries_latest_note_overrides_without_interrupt` 通过；`python3 -B -m unittest discover -s tests` 254 项通过，退出码 0。
- 下一步：继续检查最终合法 note 后再次非法字段、未知事件与 iterator 失败的历史错误保留；decision/supersede payload 仍待主会话裁决。

## S1 最终恢复后晚到字段、未知事件与中断保留历史小步
- 新增初始字段错误与 payload 错误经 mismatch、两次合法恢复后再次非法字段、未知事件和迭代中断的交错反例；审计保留历史错误并比较最后非法 note。
- 确认重复调用结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_final_recovery_then_late_fields_unknowns_interrupt_preserve_history` 通过；`python3 -B -m unittest discover -s tests` 255 项通过，退出码 0。
- 下一步：继续检查晚到字段错误后合法恢复、再次 malformed payload 与 iterator 失败的原因清除边界；decision/supersede payload 仍待主会话裁决。

## S1 晚到字段恢复后 payload 失败与中断清除 mismatch 小步
- 新增晚到非法字段后合法恢复、未知事件、损坏 JSON 与迭代中断反例；审计保留字段和 payload 错误，并确认恢复后的合法 note 清除来源/产物 mismatch。
- 确认重复调用结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_late_fields_recovery_then_payload_failure_interrupt_clears_mismatch` 通过；`python3 -B -m unittest discover -s tests` 256 项通过，退出码 0。
- 下一步：继续检查 payload 失败后再次合法恢复、字段错误与重复 iterator 失败的原因覆盖；decision/supersede payload 仍待主会话裁决。

## S1 payload 失败恢复后字段错误与重复中断保序小步
- 新增损坏 JSON 后合法恢复、晚到非法字段、再次合法恢复、未知事件与重复 iterator 失败反例；审计保留 payload/字段历史错误并清除 mismatch。
- 确认两次中断调用结果一致、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_payload_failure_recovery_late_fields_and_repeated_interrupt_keep_order` 通过；`python3 -B -m unittest discover -s tests` 257 项通过，退出码 0。
- 下一步：继续检查重复 payload 失败后多次合法恢复、未知事件与字段错误在无中断场景的覆盖；decision/supersede payload 仍待主会话裁决。

## S1 重复 payload 失败、多次恢复与字段 mismatch 无中断保序小步
- 新增两次损坏 JSON、非对象 payload、两次合法恢复、非法 source/artifact 与未知事件交错的无中断反例；审计保留全部解析/payload/字段历史错误并比较最新非法 note。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_repeated_payload_failures_and_recoveries_keep_history_without_interrupt` 通过；`python3 -B -m unittest discover -s tests` 258 项通过，退出码 0。
- 下一步：继续检查重复 payload 错误后字段修复与再次 mismatch 的收敛边界；decision/supersede payload 仍待主会话裁决。

## S1 payload 错误后字段修复与晚到 mismatch 保序小步
- 新增非法 JSON、非对象 payload、非法字段经合法 note 修复后再遇来源/产物 mismatch 与晚到 JSON 错误的无中断反例；验证修复仅清除当前 mismatch，历史错误仍按顺序保留。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_payload_failures_then_field_repair_and_late_mismatch_keep_order` 通过；`python3 -B -m unittest discover -s tests` 259 项通过，退出码 0。
- 下一步：继续检查晚到 mismatch 后再次合法字段修复与重复 payload 错误的收敛边界；decision/supersede payload 仍待主会话裁决。

## S1 晚到 mismatch 后字段修复与重复 payload 错误收敛小步
- 新增 mismatch 经合法恢复、重复 payload 与非法字段经再次合法恢复后再遇 mismatch、重复 payload 的交错反例；验证仅保留最终 mismatch 比较，历史解析/字段错误稳定累积。
- 确认两次调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_late_mismatch_field_repair_and_repeated_payload_errors_converge` 通过；`python3 -B -m unittest discover -s tests` 260 项通过，退出码 0。
- 下一步：继续检查最终合法 note 对晚到 mismatch 的清除及 payload 历史保留边界；decision/supersede payload 仍待主会话裁决。

## S1 最终合法 note 清除晚到 mismatch 并保留 payload 历史小步
- 新增损坏 JSON、非对象 payload、未知事件、晚到来源/产物 mismatch 与最终合法 note 的恢复反例；验证最终 note 清除 mismatch，仅保留历史解析与 payload 错误。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_final_valid_note_clears_late_mismatch_and_keeps_payload_history` 通过；`python3 -B -m unittest discover -s tests` 261 项通过，退出码 0。
- 下一步：继续检查最终合法 note 后再次非法字段与 payload 错误的原因顺序；decision/supersede payload 仍待主会话裁决。

## S1 最终恢复后晚到字段与 payload 错误重建 mismatch 小步
- 新增 mismatch 经最终合法 note 恢复后再次非法字段、损坏 JSON 与非对象 payload 的交错反例；验证最新非法 note 重新产生来源/产物 mismatch，历史错误按字段、解析、payload 顺序保留。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_final_recovery_then_late_fields_and_payload_reject_latest_note` 通过；`python3 -B -m unittest discover -s tests` 262 项通过，退出码 0。
- 下一步：继续检查字段错误重建 mismatch 后最终合法 note 再次清除及重复 payload 历史保留；decision/supersede payload 仍待主会话裁决。

## S1 字段 mismatch 最终恢复与重复 payload 历史保留小步
- 新增非法字段导致 mismatch 后损坏 JSON、非对象 payload、未知事件与最终合法 note 的恢复反例；验证最终 note 清除 mismatch，仅保留字段与重复 payload 历史错误。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_field_mismatch_then_final_recovery_keeps_repeated_payload_history` 通过；`python3 -B -m unittest discover -s tests` 263 项通过，退出码 0。
- 下一步：继续检查最终恢复后重复字段错误、payload 错误及未知事件的稳定排序；decision/supersede payload 仍待主会话裁决。

## S1 最终恢复后重复字段、payload 与未知事件稳定排序小步
- 新增首轮字段错误与 payload 错误经合法恢复后，再次字段错误、重复 payload 与未知事件交错反例；验证历史原因按字段、解析、payload 顺序累积，最终非法 note 的 mismatch 保持在末尾。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_final_recovery_then_repeated_fields_payloads_unknowns_keep_order` 通过；`python3 -B -m unittest discover -s tests` 264 项通过，退出码 0。
- 下一步：继续检查重复字段错误后最终合法 note 再次恢复并保留全部历史原因；decision/supersede payload 仍待主会话裁决。

## S1 重复字段错误后最终合法恢复保留完整历史小步
- 新增两轮非法字段、两轮损坏 JSON/非对象 payload、未知事件与末尾合法 note 的恢复反例；验证最终恢复清除 mismatch，但完整字段、解析与 payload 历史按出现顺序保留。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_repeated_field_errors_then_final_valid_note_preserves_all_history` 通过；`python3 -B -m unittest discover -s tests` 265 项通过，退出码 0。
- 下一步：继续检查完整历史保留后再次 mismatch、最终合法恢复与重复 payload 的组合收敛；decision/supersede payload 仍待主会话裁决。

## S1 完整历史后 mismatch 恢复与重复 payload 收敛小步
- 新增完整字段/解析/payload 历史后再次来源/产物 mismatch、未知事件、重复 payload 与最终合法 note 的组合反例；验证最终恢复清除 mismatch，仅保留全部历史原因及稳定顺序。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_complete_history_then_mismatch_recovery_and_payload_errors_converge` 通过；`python3 -B -m unittest discover -s tests` 266 项通过，退出码 0。
- 下一步：继续检查完整历史后再次非法字段、最终恢复与 iterator 中断的拒绝排序；decision/supersede payload 仍待主会话裁决。

## S1 完整历史后字段修复与 iterator 中断排序小步
- 新增两轮字段/解析/payload 历史、未知事件、末尾合法恢复及 iterator 中断反例；验证最终恢复清除 mismatch，`invalid events` 在全部历史原因之后稳定追加。
- 确认两次中断调用结果一致、事件前缀保持不变，未修改共享接口。
- 验证：定向 `test_complete_history_late_fields_final_recovery_and_interrupt_keep_order` 通过；`python3 -B -m unittest discover -s tests` 267 项通过，退出码 0。
- 下一步：继续检查中断前后再次 mismatch 与最终恢复的原因排序；decision/supersede payload 仍待主会话裁决。

## S1 中断前后 mismatch 恢复原因排序小步
- 新增完整历史后 mismatch 在 iterator 中断前未恢复、以及追加合法 note 后恢复再中断的双场景反例；验证 `invalid events` 先于未恢复 mismatch，恢复场景仅保留历史错误与中断原因。
- 确认两种场景各重复调用结果一致、事件前缀保持不变，未修改共享接口。
- 验证：定向 `test_interrupt_before_and_after_mismatch_recovery_keep_reason_order` 通过；`python3 -B -m unittest discover -s tests` 268 项通过，退出码 0。
- 下一步：继续检查中断后再次合法恢复与多次 mismatch 的原因收敛；decision/supersede payload 仍待主会话裁决。

## S1 中断后恢复与多次 mismatch 调用无状态收敛小步
- 新增 iterator 中断后重复调用、两次不同产物 mismatch 与最终合法 note 恢复组合反例；验证中断错误不泄漏到后续调用，最新 mismatch 可由合法 note 清除并通过验收。
- 确认中断与恢复调用均保持输入不变、结果可重复，未修改共享接口。
- 验证：定向 `test_interrupt_then_recovery_and_multiple_mismatch_calls_are_stateless` 通过；`python3 -B -m unittest discover -s tests` 269 项通过，退出码 0。
- 下一步：继续检查无状态恢复后再次 payload/字段错误与中断交错的原因排序；decision/supersede payload 仍待主会话裁决。

## S1 无状态恢复后 payload/字段错误与中断排序小步
- 新增已恢复通过调用后再次非法字段、损坏 JSON、非对象 payload 与 iterator 中断的独立调用反例；验证前次恢复状态不泄漏，当前调用按字段、解析、payload、迭代、mismatch 顺序返回。
- 确认恢复与中断调用结果可重复、事件输入保持不变，未修改共享接口。
- 验证：定向 `test_recovered_call_then_late_payload_fields_interrupt_order_isolated` 通过；`python3 -B -m unittest discover -s tests` 270 项通过，退出码 0。
- 下一步：继续检查多次独立恢复/中断调用与最新 note 覆盖的边界；decision/supersede payload 仍待主会话裁决。

## S1 多次独立恢复与中断调用最新 note 隔离小步
- 新增两次独立 mismatch 恢复、重复中断与第三次合法恢复调用反例；验证中断原因和旧 mismatch 不泄漏到后续调用，最新 note 恢复后可稳定通过。
- 确认各次调用及事件输入均保持不变，未修改共享接口。
- 验证：定向 `test_multiple_independent_recoveries_and_interrupts_keep_latest_note_isolated` 通过；`python3 -B -m unittest discover -s tests` 271 项通过，退出码 0。
- 下一步：继续检查多次独立调用与字段/payload 历史错误的隔离及最终原因排序；decision/supersede payload 仍待主会话裁决。

## S1 独立调用字段/payload 历史隔离与排序小步
- 新增失败调用、干净通过调用及再次 mismatch/payload 失败调用的连续反例；验证前次字段/解析/payload 原因不泄漏，后续调用按自身历史与 mismatch 顺序稳定返回。
- 确认三组事件输入与 artifact 均保持不变，重复调用结果一致，未修改共享接口。
- 验证：定向 `test_independent_error_histories_do_not_leak_and_order_stays_stable` 通过；`python3 -B -m unittest discover -s tests` 272 项通过，退出码 0。
- 下一步：继续检查独立调用中未知事件、iterator 中断与最终恢复的组合隔离；decision/supersede payload 仍待主会话裁决。

## S1 独立调用未知事件、中断与最终恢复隔离小步
- 新增未知 status/claim 与来源/产物 mismatch、iterator 中断及追加合法 note 恢复的独立调用反例；验证未知事件不产原因，中断原因不泄漏，最终恢复可稳定通过。
- 确认中断与恢复输入保持不变、重复调用结果一致，未修改共享接口。
- 验证：定向 `test_independent_unknown_interrupt_and_final_recovery_isolation` 通过；`python3 -B -m unittest discover -s tests` 273 项通过，退出码 0。
- 下一步：继续检查未知事件与 payload/字段错误叠加的独立调用排序；decision/supersede payload 仍待主会话裁决。

## S1 未知事件叠加 payload/字段错误独立排序小步
- 新增未知 status/claim 与非法字段、损坏 JSON、非对象 payload 的两组独立调用；验证未知事件不产原因，历史错误顺序及最新 note mismatch 比较稳定。
- 确认两组事件输入保持不变、重复调用结果一致，未修改共享接口。
- 验证：定向 `test_unknown_events_with_payload_fields_keep_independent_order` 通过；`python3 -B -m unittest discover -s tests` 274 项通过，退出码 0。
- 下一步：继续检查未知事件、payload/字段错误与中断后恢复的综合隔离；decision/supersede payload 仍待主会话裁决。

## S1 未知事件、payload/字段错误与中断恢复综合隔离小步
- 新增 status/claim、非法字段、损坏 JSON、非对象 payload、来源/产物 mismatch 交错后中断及追加合法 note 恢复的综合反例；验证中断先于 mismatch，恢复仅清除 mismatch，历史错误保留。
- 确认中断与恢复输入保持不变、重复调用结果一致，未修改共享接口。
- 验证：定向 `test_unknown_payload_fields_interrupt_then_recovery_keep_combined_order` 通过；`python3 -B -m unittest discover -s tests` 275 项通过，退出码 0。
- 下一步：继续检查综合错误后再次独立调用、最终 note 覆盖及原因收敛；decision/supersede payload 仍待主会话裁决。

## S1 综合错误后最终 note 覆盖与干净调用收敛小步
- 新增综合字段/解析/payload/mismatch 错误调用、追加合法 note 恢复调用及独立干净调用；验证最终 note 仅清除 mismatch，历史错误保留，且后续干净调用不受污染。
- 确认三组事件输入与 artifact 保持不变、重复调用结果一致，未修改共享接口。
- 验证：定向 `test_combined_errors_then_final_note_and_clean_call_converge` 通过；`python3 -B -m unittest discover -s tests` 276 项通过，退出码 0。
- 下一步：继续检查综合错误恢复后再次 payload/字段失败与 iterator 中断的原因稳定性；decision/supersede payload 仍待主会话裁决。

## S1 综合恢复后晚到失败与中断原因稳定小步
- 新增首轮字段/解析/payload 与 mismatch 经两次合法恢复后，再次非法字段、payload、未知事件及 iterator 中断的综合反例；验证历史与晚到错误按固定顺序累积，最新非法 note mismatch 位于中断原因之后。
- 确认两次中断调用结果一致、事件前缀保持不变，未修改共享接口。
- 验证：定向 `test_recovered_combined_errors_then_late_failure_and_interrupt_stable` 通过；`python3 -B -m unittest discover -s tests` 277 项通过，退出码 0。
- 下一步：继续检查综合历史后末尾合法 note 清除晚到 mismatch、保留全部错误并重复调用；decision/supersede payload 仍待主会话裁决。

## S1 综合历史晚到失败后最终 note 清除 mismatch 小步
- 新增首轮综合错误与 mismatch、再次字段/解析/payload 错误、未知事件及末尾合法 note 的无中断反例；验证最终 note 清除最新 mismatch，全部历史错误按出现顺序保留。
- 确认重复调用结果一致、事件输入与 artifact 保持不变，未修改共享接口。
- 验证：定向 `test_combined_history_late_failure_then_final_note_clears_mismatch` 通过；`python3 -B -m unittest discover -s tests` 278 项通过，退出码 0。
- 下一步：继续检查最终恢复后再次独立调用、iterator 中断与 mismatch 原因隔离；decision/supersede payload 仍待主会话裁决。

## S1 最终恢复后独立中断与 mismatch 隔离小步
- 新增首次 mismatch 经合法恢复后再次独立调用、晚到非法字段与 iterator 中断、以及后续干净调用的组合反例；验证恢复状态不泄漏，当前 mismatch 位于 `invalid events` 之后，后续调用稳定通过。
- 确认三次调用及事件输入保持不变、重复中断结果一致，未修改共享接口。
- 验证：定向 `test_final_recovery_then_independent_interrupt_mismatch_isolation` 通过；`python3 -B -m unittest discover -s tests` 279 项通过，退出码 0。
- 下一步：继续检查独立调用中重复 mismatch、最终恢复与 payload 历史的隔离收敛；decision/supersede payload 仍待主会话裁决。

## S1 独立重复 mismatch、最终恢复与 payload 隔离收敛小步
- 新增两次不同产物 mismatch、重复 payload 错误、末尾合法 note 恢复及独立干净调用反例；验证最终 note 仅清除最新 mismatch，解析/payload 历史保留且不泄漏到后续调用。
- 确认三组调用及事件输入保持不变、重复结果一致，未修改共享接口。
- 验证：定向 `test_independent_repeated_mismatch_final_recovery_payload_isolation` 通过；`python3 -B -m unittest discover -s tests` 280 项通过，退出码 0。
- 下一步：继续检查独立重复 mismatch 与字段错误、iterator 中断的组合排序；decision/supersede payload 仍待主会话裁决。

## S1 独立重复 mismatch、字段错误、中断与恢复排序小步
- 新增两个不同产物重复 mismatch、非法 source/artifact 与未知 status、iterator 中断、末尾合法 note 恢复及后续独立调用组合反例；验证原因顺序、恢复边界与 mismatch 隔离。
- 确认重复调用结果一致、事件输入不可变、iterator 中断不泄漏状态，未修改共享接口。
- 验证：定向 `test_independent_repeated_mismatch_fields_interrupt_and_recovery_order` 通过；`python3 -B -m unittest discover -s tests` 281 项通过，退出码 0。
- 下一步：继续检查最终恢复后再次独立调用与更深层 payload 历史组合；decision/supersede payload 仍待主会话裁决。

## S1 晚到 malformed payload 恢复与独立重置小步
- 新增合法恢复后晚到非法 JSON、再次 mismatch、iterator 中断与末尾独立干净调用组合反例；验证 invalid events 先于最新 note mismatch 排序，恢复不抹除解析错误。
- 确认重复调用与事件输入保持一致，独立调用状态隔离，未修改共享接口。
- 验证：定向 `test_late_malformed_payload_survives_recovery_and_independent_reset` 通过；`python3 -B -m unittest discover -s tests` 282 项通过，退出码 0。
- 下一步：继续检查多次合法恢复与 malformed payload 交错时的历史收敛；decision/supersede payload 仍待主会话裁决。

## S1 交错恢复与多重解析历史收敛小步
- 新增 malformed JSON 与非对象 payload 在多次合法恢复之间交错、晚到 mismatch、iterator 中断及独立干净调用组合反例；验证解析原因历史持续保留且 invalid events 排序稳定。
- 确认重复调用、输入不可变与跨调用状态隔离，未修改共享接口。
- 验证：定向 `test_interleaved_recoveries_retain_parse_history_across_late_mismatch` 通过；`python3 -B -m unittest discover -s tests` 283 项通过，退出码 0。
- 下一步：继续检查多重字段非法 note 与解析错误交错后的最新 note 选择；decision/supersede payload 仍待主会话裁决。

## S1 字段错误与解析历史交错后的最新 note 选择小步
- 新增 malformed JSON、多重字段非法 note、合法恢复、晚到 mismatch、iterator 中断与独立干净调用组合反例；验证历史错误保留、最新合法恢复清除 mismatch，晚到 mismatch 与 invalid events 原因排序稳定。
- 确认事件输入保持不变与跨调用状态隔离，未修改共享接口。
- 验证：定向 `test_interleaved_field_and_parse_errors_keep_latest_valid_note_selection` 通过；`python3 -B -m unittest discover -s tests` 284 项通过，退出码 0。
- 下一步：继续检查合法恢复后仅含未知事件及 unrelated note 的尾部不会覆盖最新交付 note；decision/supersede payload 仍待主会话裁决。

## S1 无关尾部事件与最新交付 note 稳定性小步
- 新增 mismatch 前后合法恢复、带伪装字段的未知 status、unrelated metadata note、progress 非法 msg 及 iterator 中断组合反例；验证未知事件不会替换最新交付 note，恢复状态与原因顺序稳定。
- 确认重复调用、输入及 artifact 不可变，独立干净调用通过，未修改共享接口。
- 验证：定向 `test_unrelated_tail_cannot_replace_latest_delivery_before_or_after_recovery` 通过；`python3 -B -m unittest discover -s tests` 285 项通过，退出码 0。
- 下一步：继续检查未知事件携带恶意字段与真正 note 的交错边界；decision/supersede payload 仍待主会话裁决。

## S1 未知恶意字段与真实 note 交错隔离小步
- 新增未知 status/claim 携带恶意 source、artifact、malformed msg 与真实 mismatch/合法 note 交错组合；验证未知事件完全忽略，不改变最新 note 选择及 mismatch 判断。
- 覆盖重复调用、输入不可变、iterator 中断及独立干净调用，未修改共享接口。
- 验证：定向 `test_unknown_malicious_fields_between_real_notes_are_ignored` 通过；`python3 -B -m unittest discover -s tests` 286 项通过，退出码 0。
- 下一步：继续检查未知事件与重复合法 note 交错时的最终收敛；decision/supersede payload 仍待主会话裁决。

## S1 未知事件与重复合法 note 收敛小步
- 新增多个不同 mismatch、重复合法 note、未知 status/claim 事件交错及末尾恢复组合；验证未知事件不改变最终 note 选择，恢复后结果稳定。
- 覆盖重复调用、输入不可变、iterator 中断与跨调用状态隔离，未修改共享接口。
- 验证：定向 `test_unknown_events_do_not_break_repeated_valid_note_convergence` 通过；`python3 -B -m unittest discover -s tests` 287 项通过，退出码 0。
- 下一步：继续检查未知事件尾部与 malformed note 同时出现时的原因排序；decision/supersede payload 仍待主会话裁决。

## S1 未知尾部与 malformed note 原因排序小步
- 新增合法恢复后 malformed note、未知事件尾部、晚到 mismatch 与 iterator 中断组合反例；验证未知事件不产生错误，malformed 原因保留并按 invalid events、mismatch 顺序收敛。
- 覆盖重复调用、输入不可变与独立未知尾部调用，未修改共享接口。
- 验证：定向 `test_unknown_tail_with_malformed_note_preserves_reason_order` 通过；`python3 -B -m unittest discover -s tests` 288 项通过，退出码 0。
- 下一步：继续检查多个 malformed note 与未知尾部交错后的原因计数及最终恢复；decision/supersede payload 仍待主会话裁决。

## S1 多重 malformed note 与未知尾部计数收敛小步
- 新增多个 malformed JSON/非对象 note 与未知事件尾部、晚到 mismatch、iterator 中断及最终合法恢复组合反例；验证解析原因逐项计数，未知事件不插入原因，恢复仅清除 mismatch。
- 确认重复调用、输入不可变及跨调用状态隔离，未修改共享接口。
- 验证：定向 `test_multiple_malformed_notes_count_through_unknown_tail_and_recovery` 通过；`python3 -B -m unittest discover -s tests` 289 项通过，退出码 0。
- 下一步：继续检查 malformed note 重复引用与恢复 note 的 payload 不可变性；decision/supersede payload 仍待主会话裁决。

## S1 重复引用 malformed/recovery note 对象不可变小步
- 新增同一 malformed note 与同一合法 recovery note 对象重复引用、晚到 mismatch 与再次恢复组合；验证重复解析原因计数、最新 note 选择及对象身份/内容均保持不变。
- 覆盖重复调用、输入不可变与跨调用状态隔离，未修改共享接口。
- 验证：定向 `test_reused_malformed_and_recovery_note_objects_remain_immutable` 通过；`python3 -B -m unittest discover -s tests` 290 项通过，退出码 0。
- 下一步：继续检查重复引用对象与 iterator 中断、未知事件组合时的原因排序；decision/supersede payload 仍待主会话裁决。

## S1 重复引用对象与未知事件中断排序小步
- 新增重复引用 malformed/recovery note 对象与未知 status、晚到 mismatch、iterator 中断及独立调用组合；验证重复解析原因计数、invalid events 与 mismatch 顺序稳定。
- 确认对象身份、输入内容与跨调用状态均不被修改，未修改共享接口。
- 验证：定向 `test_reused_objects_with_unknown_events_keep_interrupt_reason_order` 通过；`python3 -B -m unittest discover -s tests` 291 项通过，退出码 0。
- 下一步：继续检查重复引用对象在空事件、缺 note 与独立恢复调用下的边界；decision/supersede payload 仍待主会话裁决。

## S1 重复 malformed 对象缺 note 与空事件边界小步
- 新增同一 malformed note 对象重复引用、未知事件、iterator 中断、缺 delivery note 与空事件组合；验证解析错误计数、invalid events、missing delivery note 排序及干净调用恢复。
- 确认对象身份、事件输入与跨调用状态保持不变，未修改共享接口。
- 验证：定向 `test_reused_malformed_objects_without_recovery_keep_missing_note_reason` 通过；`python3 -B -m unittest discover -s tests` 292 项通过，退出码 0。
- 下一步：继续检查重复引用对象在非法 artifact/provenance 与缺 note 组合下的原因隔离；decision/supersede payload 仍待主会话裁决。

## S1 重复 malformed 对象与非法 artifact/provenance 隔离小步
- 新增重复 malformed note 对象在非法 artifact、空/缺失 provenance、iterator 中断及缺 delivery note 场景的组合反例；验证前置校验原因、解析计数、invalid events 与 missing note 顺序稳定。
- 确认事件及 artifact 输入不可变、重复调用隔离，独立合法调用通过，未修改共享接口。
- 验证：定向 `test_reused_malformed_objects_isolate_invalid_artifact_and_provenance` 通过；`python3 -B -m unittest discover -s tests` 293 项通过，退出码 0。
- 下一步：继续检查重复引用对象在合法 artifact、非法 provenance 与最终恢复 note 组合下的 mismatch 隔离；decision/supersede payload 仍待主会话裁决。

## S1 非法 provenance 下重复 payload 与恢复 mismatch 隔离小步
- 新增合法 artifact、非法 provenance、重复 malformed/recovery payload、晚到 artifact mismatch、iterator 中断及最终 recovery 组合；验证 invalid provenance 持续保留，recovery 仅清除最新 artifact mismatch。
- 确认事件与 artifact 输入不可变、重复调用及独立合法调用隔离，未修改共享接口。
- 验证：定向 `test_reused_payloads_with_invalid_provenance_keep_recovery_mismatch_isolated` 通过；`python3 -B -m unittest discover -s tests` 294 项通过，退出码 0。
- 下一步：继续检查非法 provenance 与非法 note source 同时出现时的原因排序及最终状态；decision/supersede payload 仍待主会话裁决。

## S1 非法 provenance 与重复非法 note source 排序小步
- 新增非法 provenance、同一非法 source/artifact note 对象重复引用、合法 recovery、晚到 mismatch 与 iterator 中断组合；验证前置 provenance、字段错误、invalid events 与 mismatch 原因顺序及最终恢复状态。
- 确认对象身份、事件输入与跨调用状态不变，未修改共享接口。
- 验证：定向 `test_invalid_provenance_and_reused_invalid_source_keep_reason_order` 通过；`python3 -B -m unittest discover -s tests` 295 项通过，退出码 0。
- 下一步：继续检查非法 provenance 与重复 source mismatch 在未知事件尾部下的隔离；decision/supersede payload 仍待主会话裁决。

## S1 非法 provenance 与重复 mismatch 未知尾部隔离小步
- 新增同一 mismatch/recovery note 重复引用、非法 provenance、未知 status 尾部、晚到 mismatch、iterator 中断与最终 recovery 组合；验证未知事件不覆盖最新 note，artifact mismatch 可恢复而 source mismatch 持续。
- 确认对象身份、事件输入与跨调用状态不变，独立合法调用通过，未修改共享接口。
- 验证：定向 `test_invalid_provenance_repeated_mismatch_ignores_unknown_tail` 通过；`python3 -B -m unittest discover -s tests` 296 项通过，退出码 0。
- 下一步：继续检查非法 provenance、重复 mismatch 与 malformed note 同时交错时的完整原因排序；decision/supersede payload 仍待主会话裁决。

## S1 非法 provenance、malformed note 与重复 mismatch 全序小步
- 新增非法 provenance 下重复 malformed note、重复 mismatch、未知尾部、最终 recovery 与 iterator 中断组合；验证解析错误、invalid events、source/artifact mismatch 的完整原因顺序及 recovery 清除范围。
- 确认重复对象身份、事件输入与跨调用状态不变，未修改共享接口。
- 验证：定向 `test_invalid_provenance_malformed_and_repeated_mismatch_keep_full_order` 通过；`python3 -B -m unittest discover -s tests` 297 项通过，退出码 0。
- 下一步：继续检查非法 provenance 场景下空事件、缺 note 与最终 recovery 的统一收敛；decision/supersede payload 仍待主会话裁决。

## S1 非法 provenance 空事件、缺 note 与 recovery 收敛小步
- 新增非法 provenance 下空事件、未知事件、空 iterator 中断、`None` events 与最终合法 recovery 组合；验证 invalid provenance、invalid events、missing note 与 source mismatch 的统一原因顺序。
- 确认事件输入不可变、重复调用隔离，独立合法 provenance 调用通过，未修改共享接口。
- 验证：定向 `test_invalid_provenance_empty_missing_note_and_recovery_converge` 通过；`python3 -B -m unittest discover -s tests` 298 项通过，退出码 0。
- 下一步：继续检查非法 provenance 与非法 artifact 同时出现时空事件/恢复的前置原因排序；decision/supersede payload 仍待主会话裁决。

## S1 非法 provenance/artifact 空事件与 recovery mismatch 排序小步
- 新增非法 provenance 与非法 artifact 同时出现时空事件、未知事件、空 iterator 中断、`None` events 及合法 recovery 组合；验证前置校验、invalid events、missing note 与 source/artifact mismatch 顺序稳定。
- 确认事件、artifact 输入不可变及跨调用状态隔离，独立合法调用通过，未修改共享接口。
- 验证：定向 `test_invalid_provenance_and_artifact_empty_events_precede_recovery_mismatch` 通过；`python3 -B -m unittest discover -s tests` 299 项通过，退出码 0。
- 下一步：继续检查非法 provenance/artifact 与 malformed note 历史交错时的最终 note 选择；decision/supersede payload 仍待主会话裁决。

## S1 非法 provenance/artifact 与 malformed 历史最新 note 选择小步
- 新增非法 provenance/artifact 下重复 malformed note、未知尾部、合法 recovery、iterator 中断及再次 recovery 组合；验证解析历史保留，最新 note 仍按目标 artifact/source 产生 mismatch。
- 修正恢复断言以覆盖非法 artifact 持续导致的 artifact mismatch；确认事件与 artifact 输入不可变，未修改共享接口。
- 验证：定向 `test_invalid_provenance_artifact_malformed_history_keeps_latest_note` 通过；`python3 -B -m unittest discover -s tests` 300 项通过，退出码 0。
- 下一步：继续检查非法 provenance/artifact 与多种 malformed payload 类型交错时的原因计数；decision/supersede payload 仍待主会话裁决。

## S1 非法输入下多种 malformed payload 计数小步
- 新增非法 provenance/artifact 下 malformed JSON、非对象 payload、未知事件、合法 recovery 与 iterator 中断交错组合；验证各类解析原因逐项计数，前置校验与 mismatch 顺序稳定。
- 确认重复调用、事件/artifact 输入不可变及最终 recovery 不会抹除解析历史，未修改共享接口。
- 验证：定向 `test_invalid_inputs_count_mixed_malformed_payload_types` 通过；`python3 -B -m unittest discover -s tests` 301 项通过，退出码 0。
- 下一步：继续检查多种 malformed payload 重复对象引用与非法输入组合的身份隔离；decision/supersede payload 仍待主会话裁决。

## S1 多种 malformed payload 重复引用身份隔离小步
- 新增非法 provenance/artifact 下 malformed JSON、非对象 payload、未知事件及合法 recovery 的重复对象引用测试；验证解析计数、对象身份、输入内容与最终状态均稳定。
- 确认重复调用与独立干净调用隔离，未修改共享接口。
- 验证：定向 `test_mixed_malformed_payload_references_preserve_identity_and_state` 通过；`python3 -B -m unittest discover -s tests` 302 项通过，退出码 0。
- 下一步：继续检查多种 malformed payload 重复引用叠加 iterator 中断后的原因排序；decision/supersede payload 仍待主会话裁决。

## S1 多种 malformed 重复引用与 iterator 中断排序小步
- 新增混合 malformed JSON/非对象 payload 重复引用、未知事件、非法 provenance/artifact 与 iterator 中断组合；验证重复解析原因、invalid events 与 source/artifact mismatch 顺序稳定。
- 确认对象身份、事件/artifact 输入不变、重复中断结果一致及独立干净调用通过，未修改共享接口。
- 验证：定向 `test_mixed_malformed_references_interrupt_in_stable_order` 通过；`python3 -B -m unittest discover -s tests` 303 项通过，退出码 0。
- 下一步：继续检查中断后追加合法 recovery 对混合 malformed 历史的影响；decision/supersede payload 仍待主会话裁决。

## S1 中断后追加 recovery 的 malformed 历史保持小步
- 新增混合 malformed payload 重复引用在 iterator 中断后追加合法 recovery 的组合反例；验证中断原因仅在中断调用出现，追加 recovery 不抹除解析历史或前置/mismatch 原因。
- 确认事件与 artifact 输入不可变、跨调用状态隔离及独立干净调用通过，未修改共享接口。
- 验证：定向 `test_recovery_after_interruption_preserves_malformed_history_only` 通过；`python3 -B -m unittest discover -s tests` 304 项通过，退出码 0。
- 下一步：继续检查中断后多次追加 recovery 与未知事件尾部的最终收敛；decision/supersede payload 仍待主会话裁决。

## S1 中断后多次 recovery 与未知尾部收敛小步
- 新增中断后重复追加同一 recovery note、未知事件尾部与混合 malformed 历史组合；验证多次 recovery 不清除解析历史，未知事件不改变最新 note，invalid/mismatch 原因稳定。
- 确认重复 note 对象身份、事件/artifact 输入不可变及跨调用状态隔离，未修改共享接口。
- 验证：定向 `test_multiple_recoveries_after_interrupt_ignore_unknown_tail` 通过；`python3 -B -m unittest discover -s tests` 305 项通过，退出码 0。
- 下一步：继续检查中断后 recovery note 对象变更与新对象替换时的状态隔离；decision/supersede payload 仍待主会话裁决。

## S1 中断后 recovery 对象变更与新对象替换隔离小步
- 新增 iterator 中断后原 recovery note payload 外部变更为 mismatch，再追加新 recovery note 的组合反例；验证每次调用按当前输入重新求值，最新 replacement 清除 mismatch，历史 malformed 原因保留。
- 确认调用不修改传入对象、原对象与 replacement 身份独立、后续干净调用通过，未修改共享接口。
- 验证：定向 `test_mutated_recovery_then_replacement_note_is_isolated_after_interrupt` 通过；`python3 -B -m unittest discover -s tests` 306 项通过，退出码 0。
- 下一步：继续检查同一事件列表原地追加、删除 recovery 与独立调用状态重算；decision/supersede payload 仍待主会话裁决。

## S1 原地变更 recovery 列表后的调用状态重算小步
- 新增同一事件列表原地追加合法 recovery、变更其 payload、移除后再追加 recovery 的边界测试；验证每次调用依据当前列表与内容重新计算，malformed 历史持续保留且独立干净调用通过。
- 定向 `test_delivery_audit.py` 164 项通过；`python3 -B -m unittest discover -s tests` 307 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查原地替换多个 recovery 顺序及删除全部 note 后的最终原因顺序；decision/supersede payload 仍待主会话裁决。

## S1 原地调整 recovery 顺序及清空 note 后原因重算小步
- 新增同一列表中 matching/mismatch recovery 原地换序、再移除全部 recovery 的测试；验证最新 note 决定 source mismatch，malformed 历史保留，缺少 delivery note 的原因顺序稳定，独立调用无状态残留。
- 定向 `test_delivery_audit.py` 165 项通过；`python3 -B -m unittest discover -s tests` 308 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查原地重复/删除 malformed note 对解析原因计数和顺序的影响；decision/supersede payload 仍待主会话裁决。

## S1 原地重复与删除 malformed note 后原因重算小步
- 新增同一事件列表原地插入、删除重复 malformed JSON 与非对象 payload，再清理 malformed/all-note 输入的测试；验证解析原因按现存事件顺序逐项重算，合法 recovery 及空列表结果稳定。
- 定向 `test_delivery_audit.py` 166 项通过；`python3 -B -m unittest discover -s tests` 309 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查原地替换 malformed 事件类型、改变 payload 后解析原因是否随当前对象更新；decision/supersede payload 仍待主会话裁决。

## S1 原地替换 malformed 事件及 payload 后原因重算小步
- 新增 malformed note 原地替换为未知事件，再恢复并修改为非对象、来源不匹配及合法 payload 的测试；验证解析/缺 note/来源原因随当前事件变化，输入恢复后可重新通过。
- 定向 `test_delivery_audit.py` 167 项通过；`python3 -B -m unittest discover -s tests` 310 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查原地改写同一 note 的 artifact 内容与非法值后 mismatch 原因是否按新 payload 收敛；decision/supersede payload 仍待主会话裁决。

## S1 原地改写 note artifact 后 mismatch 原因重算小步
- 新增同一合法 note 的 artifact 路径原地改为不同合法值、越界值再恢复的测试；验证 artifact mismatch 与 invalid note artifact 按当前 payload 更新，恢复后调用通过。
- 定向 `test_delivery_audit.py` 168 项通过；`python3 -B -m unittest discover -s tests` 311 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查原地改变 note source 与 artifact 字段类型时原因稳定性；decision/supersede payload 仍待主会话裁决。

## S1 原地改变 note source 与 artifact 类型后原因重算小步
- 新增同一 note 的 source 置空、改为不匹配值，以及 artifact 字段类型非法再恢复的测试；验证 invalid 与 mismatch 原因可并存且按输入更新，恢复后重新通过。
- 定向 `test_delivery_audit.py` 169 项通过；`python3 -B -m unittest discover -s tests` 312 项通过，退出码 0；未修改共享接口。
- 下一步：检查输入对象重复引用时原地修改 source/artifact 对所有引用的可见性与调用隔离；decision/supersede payload 仍待主会话裁决。

## S1 重复事件对象引用变更与调用隔离小步
- 新增同一 note 对象在事件列表中重复引用、原地修改 source 后再次恢复的测试；验证别名引用读取当前 payload，mismatch 按最新 note 产生一次，恢复与独立干净调用均通过。
- 定向 `test_delivery_audit.py` 170 项通过；`python3 -B -m unittest discover -s tests` 313 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查重复引用的 artifact 原地变更及列表中移除一个/全部别名后的结果；decision/supersede payload 仍待主会话裁决。

## S1 重复 note 别名的 artifact 变更与移除小步
- 新增同一 note 两次引用后改为另一份本地合法 artifact、移除一个引用及清空列表的测试；验证 mismatch 对剩余别名稳定、无 note 时报告缺 note，替换为合法 note 后通过。
- 定向 `test_delivery_audit.py` 171 项通过；`python3 -B -m unittest discover -s tests` 314 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查事件列表与 note 对象内容均原地变化时 malformed 历史及恢复顺序；decision/supersede payload 仍待主会话裁决。

## S1 历史列表与 note 原地变更后的 recovery 顺序小步
- 新增同一列表追加 recovery、将历史 malformed note 改为 status/非对象 payload、再追加 mismatch 并恢复合法 note 的组合测试；验证当前历史解析原因和最新 note 原因每次重算，移除 malformed 事件后恢复通过。
- 定向 `test_delivery_audit.py` 172 项通过；`python3 -B -m unittest discover -s tests` 315 项通过，退出码 0；未修改共享接口。
- 下一步：继续检查同一列表内原地交换 malformed/recovery 顺序及重复调用的原因稳定性；decision/supersede payload 仍待主会话裁决。

## S1 原地交换 recovery 顺序与重复调用稳定性小步
- 新增 malformed 历史保持不变时 matching/mismatch note 原地交换、重复调用并再次换回的测试；验证最新 note 决定 source mismatch，解析历史原因与顺序跨调用稳定。
- 定向 `test_delivery_audit.py` 173 项通过；`python3 -B -m unittest discover -s tests` 316 项通过，退出码 0；未修改共享接口。
- 下一步：检查同一事件输入在调用期间由 iterator 改写列表或 note 后，当前调用与后续调用的快照/状态隔离；decision/supersede payload 仍待主会话裁决。

## S1 iterator 内修改 note 与后续审计可见性小步
- 新增 iterator 在 yield 后原地改写 note 的测试：当前调用按已处理的旧内容报告 mismatch，下一次调用读取更新后的 note 并通过；未引入跨调用缓存。
- 验证：`python3 -B -m unittest discover -s tests`，317 项通过，退出码 0。
- 下一步：检查 iterator 修改列表后再中断时错误与部分结果的顺序稳定性；decision/supersede payload 仍待主会话裁决。

## S1 iterator 期间追加与移除事件列表元素小步
- 新增 iterator 消费期间追加 mismatch 事件及移除 malformed 事件的测试；追加项会影响当前及后续审计，已处理 malformed 项的原因保留在当前调用，后续调用按更新后的列表通过。
- 验证：`python3 -B -m unittest discover -s tests`，318 项通过，退出码 0。
- 下一步：检查 iterator 在追加/移除后连续中断时重复调用的原因稳定性；decision/supersede payload 仍待主会话裁决。

## S1 iterator 追加列表事件后中断的原因顺序小步
- 新增 iterator 先 yield malformed note、追加并 yield mismatch note、再抛出异常的测试；当前调用按解析错误、迭代中断、最终 note mismatch 排序，后续直接审计更新后的列表时保留解析错误与 mismatch。
- 验证：`python3 -B -m unittest discover -s tests`，319 项通过，退出码 0。
- 下一步：检查 iterator 删除未处理事件后中断时当前与后续调用的错误顺序；decision/supersede payload 仍待主会话裁决。

## S1 iterator 追加后重复中断原因稳定性小步
- 新增 iterator 首次调用追加 mismatch 事件后中断、再次调用保持列表不变并重复中断的测试；两次错误顺序一致，后续直接审计体现持久列表状态。
- 验证：`python3 -B -m unittest discover -s tests`，320 项通过，退出码 0。
- 下一步：检查 iterator 在列表变化后再次正常迭代时结果是否稳定；decision/supersede payload 仍待主会话裁决。

## S1 iterator 删除未处理事件后中断的小步
- 新增 iterator 已 yield malformed note 后删除未处理的合法 note 并抛错的测试；当前调用保留解析错误、迭代错误与缺 note，后续调用按更新后的列表保留解析错误与缺 note。
- 验证：`python3 -B -m unittest discover -s tests`，321 项通过，退出码 0。
- 下一步：检查 iterator 在替换未处理事件后再次正常迭代时结果是否稳定；decision/supersede payload 仍待主会话裁决。

## S1 iterator 删除当前项后正常继续迭代小步
- 新增 iterator yield malformed note 后删除该项并继续消费列表的测试；当前调用保留已处理项的解析错误，后续重复审计更新后的列表稳定通过。
- 验证：`python3 -B -m unittest discover -s tests`，322 项通过，退出码 0。
- 下一步：检查 iterator 在替换未处理事件后中断时当前与后续错误顺序；decision/supersede payload 仍待主会话裁决。

## S1 iterator 替换未处理事件后正常迭代小步
- 新增 iterator 已处理首事件后替换未处理 mismatch 为合法 note 并继续消费的测试；当前调用与后续直接审计均稳定通过，确认读取替换后的事件内容。
- 验证：`python3 -B -m unittest discover -s tests`，323 项通过，退出码 0。
- 下一步：检查替换事件在多次中断调用中的错误顺序稳定性；decision/supersede payload 仍待主会话裁决。

## S1 iterator 替换未处理事件后中断小步
- 新增 iterator 已处理合法 note 后替换未处理 malformed note 为 mismatch，再抛出异常的测试；当前调用保留迭代中断并按替换后的 note 产生 source mismatch，后续审计读取更新列表。
- 验证：`python3 -B -m unittest discover -s tests`，324 项通过，退出码 0。
- 下一步：检查 iterator 替换事件后再次正常遍历时，列表迭代器是否跳过或重复后续项；decision/supersede payload 仍待主会话裁决。

## S1 iterator 替换事件后重复中断原因稳定性小步
- 新增两次重复执行“替换未处理 malformed note 为 mismatch 后中断”的测试；每次均按 invalid events、source mismatch 顺序返回，后续直接审计体现更新后的列表状态。
- 验证：`python3 -B -m unittest discover -s tests`，325 项通过，退出码 0。
- 下一步：检查 iterator 遍历期间连续替换多个尚未处理事件时的原因顺序；decision/supersede payload 仍待主会话裁决。

## S1 iterator 替换事件后正常遍历保留后续项小步
- 新增 iterator 消费首事件后替换第二项并继续遍历到第三项 malformed note 的测试；当前调用与后续直接审计均只报告一次 note JSON 错误，确认替换不跳过或重复后续项。
- 验证：`python3 -B -m unittest discover -s tests`，326 项通过，退出码 0。
- 下一步：检查 iterator 替换后续事件时再追加元素的遍历顺序；decision/supersede payload 仍待主会话裁决。

## S1 iterator 连续替换多个未处理事件小步
- 新增 iterator 消费首项后将未处理 mismatch 换为合法 note、将 malformed note 换为 mismatch 的测试；当前调用与后续审计均按最新事件状态报告 source mismatch。
- 验证：`python3 -B -m unittest discover -s tests`，327 项通过，退出码 0。
- 下一步：检查 iterator 替换事件并追加后再移除尾项时的原因顺序；decision/supersede payload 仍待主会话裁决。

## S1 iterator 替换后追加事件的遍历顺序小步
- 新增 iterator 消费首项后替换待处理 mismatch 为合法 note、追加 mismatch，再完成遍历的测试；当前调用与后续直接审计均只由追加项产生 source mismatch。
- 验证：`python3 -B -m unittest discover -s tests`，328 项通过，退出码 0。
- 下一步：检查 iterator 替换事件、追加并移除尾项后再中断时的原因顺序；decision/supersede payload 仍待主会话裁决。

## S1 iterator 替换、追加再移除尾项小步
- 新增 iterator 遍历期间替换待处理 mismatch、追加后立即移除尾项并继续的测试；当前调用与后续审计都只报告原有 malformed note 的 JSON 错误。
- 验证：`python3 -B -m unittest discover -s tests`，329 项通过，退出码 0。
- 下一步：检查同一迭代器先后执行 mutation 后重复审计时状态隔离；decision/supersede payload 仍待主会话裁决。

## S1 iterator 替换并移除已处理尾项后中断小步
- 新增 iterator 先处理合法 note、再替换并处理 mismatch note、移除该尾项后中断的测试；当前调用保留已处理 mismatch，后续审计按已变更列表通过。
- 验证：`python3 -B -m unittest discover -s tests`，330 项通过，退出码 0。
- 下一步：检查同一迭代器先后执行 mutation 后重复审计时状态隔离；decision/supersede payload 仍待主会话裁决。

## S1 同一可恢复 iterator 重复审计状态隔离小步
- 新增真实产物审计回归测试：同一 iterator 首次消费合法 note 后替换待处理事件、追加坏 JSON 并中断；再次审计仅消费剩余事件，原因顺序为 JSON 错误后 source mismatch，不继承首次 invalid events。
- 验证耗尽后重复调用只报告 missing delivery note；底层列表改为合法记录后，耗尽 iterator 仍为空，新列表审计可通过，审计不额外修改变更后的输入。
- 验证：定向新增测试 1 项通过；`python3 -B -m unittest discover -s tests` 331 项通过，退出码 0。
- 下一步：核对审计输入 iterator 中断后的调用方恢复约定与文档；decision/supersede payload 仍待主会话裁决。

## S1 审计中断后完整快照重试约定小步
- 新增真实产物回归测试：坏 note 已被消费后迭代器中断，继续使用原游标只验证剩余合法后缀；重新遍历完整快照仍拒绝历史坏 note，输入保持不变。
- 在函数文档及 INTEGRATION.md 明确调用方须重新 read_events 加载完整已验证快照后重试，不能用后缀成功覆盖前次失败；同步修正审计能力说明为真实文件大小/格式标记检查，不宣称全文真实性。
- 验证：定向新增测试 1 项通过；`python3 -B -m unittest discover -s tests` 332 项通过，退出码 0。
- 下一步：继续核对完整快照审计与实际产物验证边界；decision/supersede payload 仍待主会话裁决。

## S1 产物标记读取期间大小变化拒绝小步
- 修复产物只在打开前后检查大小、读取标记后未复查的遗漏；同一打开描述符读取结束后再次 fstat，大小与声明不一致时拒绝该 artifact。
- 新增 HTML/Markdown 真实文件变化回归测试，注入标记读取完成后的追加写入，验证顶层 artifact 与 note artifact 均拒绝、流关闭、输入元数据不变，恢复文件后可重新审计通过。
- 验证：修复前两种格式均漏报顶层 artifact 变化；定向修复测试通过，`python3 -B -m unittest discover -s tests` 333 项通过，退出码 0。
- 限制：仅增加读取结束时的大小一致性检查，不保证同大小内容变动、检查后变动或全文真实性。
- 下一步：继续核对实际产物读取稳定性边界；decision/supersede payload 仍待主会话裁决。

## S1 产物读取结束状态检查失败边界小步
- 新增 HTML/Markdown 真实文件加故障注入测试：打开后的首次 fstat 正常，读取格式标记后的第二次 fstat 抛 OSError；顶层 artifact 与 note artifact 均拒绝，不回退为成功。
- 验证失败确实发生于标记读取后、两次打开的流均关闭、文件及输入元数据不变；移除故障并重新提交完整事件快照后审计通过。
- 验证：定向新增测试 1 项通过；`python3 -B -m unittest discover -s tests` 334 项通过，退出码 0。
- 下一步：继续核对实际产物读取稳定性与故障恢复边界；decision/supersede payload 仍待主会话裁决。

## S1 产物流关闭失败恢复边界小步
- 新增 HTML/Markdown 两格式关闭故障注入测试：open/read/marker/fstat 均完成后关闭阶段抛错，审计将 artifact 与 note artifact 均判无效。
- 验证失败流仍关闭，输入 note/metadata 与产物字节不变；再次用完整事件快照及新打开流审计可通过，不继承前次错误。
- 验证：定向新增测试 1 项通过；`python3 -B -m unittest discover -s tests` 335 项通过，退出码 0。
- 下一步：继续核对真实产物失败恢复边界；decision/supersede payload 仍待主会话裁决。

## S1 iterator 消费期间产物变更终态复验小步
- 新增 HTML/Markdown 两格式测试：初次产物校验有效，但 events iterator 消费末尾修改文件大小或格式标记；审计返回前重新验证最终 artifact，按 invalid artifact 拒绝。
- 验证文件变化已发生、note 与输入元数据保持不变；恢复产物后新完整快照重试通过。末尾复验只在此前无其他错误时执行。
- 验证：定向新增测试 1 项通过；`python3 -B -m unittest discover -s tests` 336 项通过，退出码 0。
- 限制：终态复验仍存在检查返回后的竞态，不构成文件内容真实性或不可变性的保证。
- 下一步：继续核对交付审计末尾文件校验边界；decision/supersede payload 仍待主会话裁决。

## S1 产物标记读取期间同尺寸改写拒绝小步
- 修复读取 prefix 与 suffix 期间同 inode、同大小内容被原位改写仍通过的问题；读取前后比较同一描述符的 device/inode/size/mtime_ns/ctime_ns，变化即拒绝 artifact。
- 新增 HTML/Markdown 故障注入测试，在读取 prefix 后原位改写中部字节但保留大小和首尾格式标记；确认审计拒绝、流关闭、输入不变，恢复文件后完整快照重试通过。
- 验证：修复前两种格式均误通过同尺寸改写；修复后定向测试 1 项通过，`python3 -B -m unittest discover -s tests` 337 项通过，退出码 0。
- 限制：基于文件系统时间戳和身份检测读取期间变更；不能保证检查返回后文件不变或证明全文语义/真实性。
- 下一步：继续核对产物审计读取快照与已知限制；decision/supersede payload 仍待主会话裁决。

## S1 产物打开前同尺寸改写边界小步
- 新增 HTML/Markdown 故障注入：路径 stat 后、文件打开前原位改写相同长度正文并推进 mtime；修复前两格式均误通过。
- 打开描述符的 device/inode/size/mtime_ns 现须与路径 stat 一致；ctime 不参与比较。测试确认拒绝、流关闭、输入不变，恢复原文后完整快照重试通过。
- 验证：`python3 -B -m unittest discover -s tests`，339 项通过，退出码 0。
- 限制：mtime/文件身份检查只检测可见的快照变化，不能证明内容真实性或防止检查返回后的改写。
- 下一步：继续核对交付摘要与产物快照验证边界；decision/supersede payload 仍待主会话裁决。

## S1 同尺寸同时间戳产物正文快照比较小步
- 跨事件审计前后对 artifact 流式计算 SHA-256 并比较，捕获正文被改写后恢复原 mtime 的情形；每次哈希读取后仍复查文件身份、大小和 mtime。
- 新增 HTML/Markdown 测试：events 遍历时同 inode/size 改写正文并恢复 mtime，审计拒绝；恢复原文后完整快照重试通过。INTEGRATION.md 说明摘要用途及读取成本/真实性限制。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，340 项通过，退出码 0。
- 限制：SHA-256 只用于比较两次观察到的字节快照，不认证来源或全文语义，也不能防止检查返回后的改写。
- 下一步：继续核对交付摘要与产物快照限制；decision/supersede payload 仍待主会话裁决。

## S1 交付摘要跨块读取边界小步
- 新增超过 64 KiB 的 HTML/Markdown 产物测试，修改第二块中的正文且恢复 mtime；交付前后摘要比较仍拒绝，恢复原文后完整快照重试通过。
- 验证输入事件/产物声明未被修改，尺寸和 mtime 与初始值一致，覆盖分块摘要读取的后续块。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，341 项通过，退出码 0。
- 限制：测试验证摘要读取跨块，不改变 SHA-256 只比较已观察内容且不防止检查返回后改写的边界。
- 下一步：继续核对交付摘要计算的失败恢复与资源限制；decision/supersede payload 仍待主会话裁决。

## S1 跨事件遍历产物同尺寸替换拒绝小步
- 修复产物最初校验与 events 遍历之间发生同尺寸、仍保留首尾格式标记的内容替换后，终态重新校验会接受新文件的问题；记录首次校验的 device/inode/size/mtime_ns 快照，结束时须匹配。
- 新增 HTML/Markdown 测试，在 iterator 消费事件后以同尺寸、合法标记的新内容替换文件；确认终态拒绝、文件及输入变化可见，恢复原始字节后重新审计通过。
- 不比较 ctime_ns：当前文件系统读取会更新 ctime，纳入会误拒合法产物；限制为文件 identity、size、mtime 与标记一致性，无法防止文件系统时间戳被刻意保留或检查返回后的变化。
- 验证：定向新增测试 1 项通过；`python3 -B -m unittest discover -s tests` 338 项通过，退出码 0。
- 下一步：继续核对真实产物审计的文件系统限制与交付摘要；decision/supersede payload 仍待主会话裁决。

## S1 交付摘要读取失败恢复小步
- 新增 HTML/Markdown 故障注入：首轮格式标记读取完成后，SHA-256 正文读取抛 OSError，审计返回 invalid artifact；note 文件验证仍执行但不能覆盖失败。
- 验证故障确实发生、两次打开的流均关闭、产物字节与输入事件/声明未变；移除故障后重新提交完整事件快照可通过。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，342 项通过，退出码 0。
- 下一步：继续核对终态摘要读取失败与失败恢复边界；decision/supersede payload 仍待主会话裁决。

## S1 终态交付摘要读取失败恢复小步
- 新增 HTML/Markdown 故障注入：首次摘要与 note 校验成功后，第三次打开文件进行终态摘要读取时抛 OSError；已有成功检查不能覆盖该失败，审计返回 invalid artifact。
- 验证故障确实发生于终态摘要读取、三条流均关闭、产物字节与输入事件/声明未变；移除故障后完整事件快照重试通过。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，343 项通过，退出码 0。
- 下一步：继续核对摘要计算完成后的文件状态检查失败边界；decision/supersede payload 仍待主会话裁决。

## S1 终态交付摘要文件状态失败恢复小步
- 新增 HTML/Markdown 故障注入：终态 SHA-256 已读取至 EOF 后，`fstat` 获取摘要对应的文件状态抛 OSError；审计拒绝并保留 invalid artifact。
- 验证失败发生于终态摘要后的状态检查，三次打开的流均关闭、产物与事件输入不变；移除故障后完整快照重试通过。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，344 项通过，退出码 0。
- 下一步：继续核对 SHA-256 计算期间文件变更与资源边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要读取的声明长度上界小步
- 发现 SHA-256 循环会一直读到 EOF，若文件在摘要读取时增长则可能无界消耗；改为最多摘要 `bytes_written` 字节并探测一个字节拒绝超长。
- 新增 HTML/Markdown 故障注入，在摘要读取时追加文件内容，确认及时拒绝、note 验证不能掩盖错误、流关闭且恢复后完整快照可重试；INTEGRATION.md 记录两遍完整读取及长度边界。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，345 项通过，退出码 0。
- 下一步：继续核对声明字节数不匹配/截断的摘要读取边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要读取中的截断拒绝小步
- 新增 HTML/Markdown 故障注入：格式标记读完后、摘要正文读取前将同一文件截断；读取不到声明字节数时拒绝 artifact，note 校验不会掩盖错误。
- 验证故障发生、流关闭、截断文件与输入元数据状态明确，恢复原文后完整快照重试通过。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，346 项通过，退出码 0。
- 下一步：继续核对摘要读取中的短读/分块边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要正数短读继续读取小步
- 新增 HTML/Markdown 大产物短读注入：摘要读取每次只返回 4093 字节，尽管小于请求长度仍继续读，累计精确覆盖声明长度后审计通过。
- 验证多个短读请求均发生、事件/产物声明和文件字节未被审计修改、所有流关闭。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，347 项通过，退出码 0。
- 下一步：继续核对短读后 EOF、零进展与报告摘要边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要短读后提前 EOF 拒绝小步
- 新增 HTML/Markdown 大产物流代理测试：首次及终态摘要读取先返回 4093 字节，再返回空字节；未达到声明长度即拒绝，既有 note 校验不能覆盖失败。
- 验证空读后立即停止、全部流关闭，真实文件和输入事件/声明未变；移除注入后完整事件快照重试通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，348 项通过，退出码 0。
- 下一步：继续核对摘要末尾 EOF 探测失败与恢复边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要 EOF 探测结果类型拒绝小步
- EOF 探测原先把 `None` 当空字节而接受，尽管无法确认已到 EOF；改为只接受精确的 `b""`，探测异常或非字节 EOF 结果均拒绝 artifact。
- 新增 HTML/Markdown 测试覆盖初始/终态探测抛 OSError 与返回 None；确认拒绝、流关闭、输入/产物不变，去除注入后完整快照可重试。
- 验证：定向测试 1 项（8 个子场景）通过；`python3 -B -m unittest discover -s tests`，349 项通过，退出码 0。
- 下一步：继续核对摘要 EOF 结果异常类型与产物长度边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要 EOF 探测严格字节类型小步
- 补测发现空 `bytearray` 与空 `memoryview` 也会和 `b""` 相等；终止探测现要求精确 bytes 类型及空值，其他空值类型均拒绝。
- HTML/Markdown 初始及终态探测覆盖 OSError、None、空 bytearray、空 memoryview；确认拒绝、关闭流、输入/产物不变，恢复后完整快照重试通过。
- 验证：定向测试 1 项（16 个子场景）通过；`python3 -B -m unittest discover -s tests`，349 项通过，退出码 0。
- 下一步：继续核对长度边界及终止探测后的文件状态一致性；decision/supersede payload 仍待主会话裁决。

## S1 终止探测后文件状态复核小步
- 新增 HTML/Markdown 测试，在终态摘要 EOF 探测成功后、最终 `fstat` 前分别增长文件或同尺寸改写正文并推进 mtime；两种状态变化均被终态校验拒绝。
- 验证变更发生在探测返回 EOF 之后、inode/事件输入未变、流全部关闭；恢复原文后完整快照重试通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，350 项通过，退出码 0。
- 下一步：继续核对报告格式标记、摘要状态检查的相互作用；decision/supersede payload 仍待主会话裁决。

## S1 格式标记先于完整摘要读取小步
- 大型无效格式产物此前仍会完整计算 SHA-256 后才拒绝；将 HTML/Markdown 首尾标记校验移到摘要读取之前，避免无效报告触发全文件扫描。
- 新增 70 KiB HTML/Markdown 首尾标记破坏测试，注入 SHA-256 构造即失败以证明无效产物会提前短路；重置为有效报告后审计通过。
- 验证：定向测试 1 项（3 个子场景）通过；`python3 -B -m unittest discover -s tests`，351 项通过，退出码 0。
- 下一步：继续核对标记有效但摘要读取中内容状态变化的失败边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要读取块边界长度小步
- 新增 HTML/Markdown 有效报告长度 65535、65536、65537 与 131072 字节的矩阵，覆盖恰在摘要块边界、跨边界及整倍块后 EOF 探测。
- 全部 8 个子场景审计通过，并确认事件/产物声明与实际字节保持不变。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，352 项通过，退出码 0。
- 下一步：继续核对格式标记与摘要期间读取状态变化交互；decision/supersede payload 仍待主会话裁决。

## S1 摘要读取期间同尺寸正文改写小步
- 新增 HTML/Markdown 故障注入：读取首个 64 KiB 摘要块后原位改写后续正文，保持文件尺寸并推进 mtime；首轮文件状态复核拒绝产物。
- 验证变更发生于标记校验完成后、摘要读取期间；两次流均关闭、输入与产物声明不变，恢复原文后完整快照重试通过。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，353 项通过，退出码 0。
- 下一步：继续核对标记读取与正文摘要读取之间的文件状态边界；decision/supersede payload 仍待主会话裁决。

## S1 描述符打开后首个标记读取前变更检查小步
- 新增 HTML/Markdown 故障注入：描述符已打开并完成首次 `fstat` 后、首个格式标记读取前同尺寸改写正文且推进 mtime；首次格式读取后的状态复核拒绝。
- 验证变更处于打开与标记读取间、流关闭且输入不变；恢复原文后完整快照重试通过。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，354 项通过，退出码 0。
- 下一步：继续核对报告格式读取后摘要扫描前的状态重验；decision/supersede payload 仍待主会话裁决。

## S1 标记校验后摘要扫描前变更拒绝小步
- 新增 HTML/Markdown 故障注入：格式标记和首次状态复核完成后，在摘要扫描的 seek(0) 阶段同尺寸改写正文并推进 mtime；摘要结束后的状态复核拒绝产物。
- 验证变更确实发生、两次打开的流均关闭、事件和产物声明不变；恢复原文后完整事件快照重试通过。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，355 项通过，退出码 0。
- 下一步：继续核对格式校验后摘要扫描定位失败的恢复边界；decision/supersede payload 仍待主会话裁决。

## S1 格式标记有效后的摘要回卷失败边界
- 新增 HTML/Markdown 故障注入：首尾格式标记与文件状态检查通过后，SHA-256 扫描回卷到文件开头时抛 OSError；交付审计拒绝 artifact。
- 验证失败发生、输入与产物字节不变、两条流均关闭；移除注入后完整事件快照重试通过。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，357 项通过，退出码 0。
- 下一步：继续核对报告首尾标记读取与其后状态复核边界；decision/supersede payload 仍待主会话裁决。

## S1 HTML 尾部格式标记读取失败恢复小步
- 新增 HTML 产物故障注入：prefix 标记读取成功、定位到文件尾后 suffix 标记读取抛 OSError；审计报告 invalid artifact。
- 验证失败发生于第二次 marker read，首轮及 note 校验流均关闭、文件和输入不变；移除注入后完整快照重试通过。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，358 项通过，退出码 0。
- 下一步：继续核对首尾标记读取返回长度不足与状态检查交互；decision/supersede payload 仍待主会话裁决。

## S1 格式标记边界短读小步
- 新增 marker 短读测试：HTML 与 Markdown prefix 只返回完整必需签名时可接受；HTML suffix 少一个字节则拒绝。
- 验证所有流关闭、审计不改产物及事件输入；短尾拒绝后恢复正常文件并重新提交完整快照通过。
- 验证：定向测试 1 项（3 个子场景）通过；`python3 -B -m unittest discover -s tests`，359 项通过，退出码 0。
- 下一步：继续核对尾部标记读取之后状态复核和摘要扫描边界；decision/supersede payload 仍待主会话裁决。

## S1 HTML 后缀标记读取后的状态复核小步
- 新增故障注入：完整 HTML suffix marker 已读后、描述符状态复核前，同尺寸改写正文并推进 mtime；首轮 artifact 状态检查拒绝，不能把成功读到的旧 marker 当成稳定内容。
- 验证改写发生在第二次 marker read 后，流关闭且 note/产物声明不变；恢复原文后完整快照重试通过。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，360 项通过，退出码 0。
- 下一步：继续核对状态复核与 SHA-256 回卷之间的文件变化窗口；decision/supersede payload 仍待主会话裁决。

## S1 摘要构造失败闭环拒绝小步
- 新增 HTML/Markdown 故障注入：SHA-256 构造器分别在初始快照或终态快照阶段抛错；审计 fail-closed 返回 invalid artifact。
- 验证失败分别发生于首轮/终态，打开的文件流均关闭、输入与文件不变；移除构造器故障后完整事件快照重试通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，361 项通过，退出码 0。
- 下一步：继续核对 SHA-256 累计更新和最终 digest 返回阶段失败恢复；decision/supersede payload 仍待主会话裁决。

## S1 摘要更新与最终结果失败恢复小步
- 新增 HTML/Markdown 故障注入：初始或终态快照的 SHA-256 update/digest 阶段分别抛 RuntimeError；审计拒绝并返回 invalid artifact。
- 验证错误确实被触发、打开的流均关闭、输入与产物字节不变；移除注入后完整事件快照重试通过。
- 验证：定向测试 1 项（8 个子场景）通过；`python3 -B -m unittest discover -s tests`，362 项通过，退出码 0。
- 下一步：继续核对摘要读取的非字节结果与长度上界；decision/supersede payload 仍待主会话裁决。

## S1 摘要数据严格二进制类型检查小步
- 补测发现摘要流返回 bytearray/memoryview 时可参与哈希并被接受；摘要循环现要求精确 bytes，每块均检查类型，非 bytes 文本结果也拒绝。
- 新增 HTML/Markdown 测试覆盖初始与终态快照返回 bytearray、memoryview、str；验证 fail-closed、全部流关闭、输入/产物不变，完整快照重试通过。
- 验证：定向测试 1 项（12 个子场景）通过；`python3 -B -m unittest discover -s tests`，363 项通过，退出码 0。
- 下一步：继续核对摘要块返回空值、非法类型与长度递减的边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要块不可超出剩余声明长度小步
- 摘要块验证增加长度上界：即使 reader 返回精确 bytes，也不能比当前 remaining 更多；超请求块立即拒绝，不执行 EOF 探测或继续哈希。
- 复用 HTML/Markdown 初始及终态超读故障测试，确认输入/文件不变、流关闭，恢复后完整快照通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，364 项通过，退出码 0。
- 下一步：继续核对摘要循环中零进展、声明长度边界和溢出保护；decision/supersede payload 仍待主会话裁决。

## S1 二进制摘要拒绝 bytes 子类小步
- 扩展摘要块及 EOF 探测类型矩阵，覆盖 bytes 子类返回值；当前二进制审计要求底层 reader 返回精确 bytes，空子类也不作为确认 EOF。
- 定向覆盖 HTML/Markdown 初始与终态快照中块读取和 EOF 探测两个位置；确认拒绝、流关闭、恢复后完整快照可重试。
- 验证：定向测试 2 项通过；`python3 -B -m unittest discover -s tests`，364 项通过，退出码 0。
- 下一步：继续核对读块长度递减、短读后零进展及 EOF 探测上界；decision/supersede payload 仍待主会话裁决。

## S1 正数短读后请求长度递减验证小步
- 扩展已有 HTML/Markdown 正数短读测试，精确检查初始与终态摘要的每次读取请求序列：按已返回 4093 字节递减 remaining，最多请求 64 KiB。
- 覆盖跨块且尾部不足一个块的完整读取，确保短读后的长度计算符合声明上界；审计成功且输入/产物不变。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，364 项通过，退出码 0。
- 下一步：继续核对超出单次请求但未超 remaining 的读块拒绝边界；decision/supersede payload 仍待主会话裁决。

## S1 读块请求长度独立上界小步
- 大文件 remaining 大于单块请求时，原校验仅比较 remaining，允许返回超出本次 64 KiB 请求的数据后继续读取；现保存 requested 并要求每块长度不超过 requested。
- 新增 HTML/Markdown 初始及终态快照测试：首块返回 65537 字节、remaining 为 131073；确认当场拒绝且不再请求下一块，流关闭、原文件/输入不变，恢复后完整快照通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，365 项通过，退出码 0。
- 下一步：继续核对零进展和 EOF 探测的有界失败恢复；decision/supersede payload 仍待主会话裁决。

## S1 EOF 探测发现额外数据时拒绝小步
- 扩展 EOF 探测失败矩阵：模拟底层文件未变化但探测 read 返回一个额外字节，审计仍需直接拒绝，不能依赖后续 fstat 发现增长。
- 覆盖 HTML/Markdown 初始与终态快照，验证文件/输入不变、流关闭，恢复正常探测后完整快照重试通过。
- 验证：定向测试 1 项（24 个子场景）通过；`python3 -B -m unittest discover -s tests`，365 项通过，退出码 0。
- 下一步：继续核对零进展、EOF 探测及摘要状态复核的有界失败处理；decision/supersede payload 仍待主会话裁决。

## S1 摘要读取零进展立即终止小步
- 新增 HTML/Markdown 初始及终态快照测试：格式 marker 读取正常但第一块摘要读取返回空 bytes；循环只尝试一次并在 EOF 探测前 fail-closed。
- 验证底层报告字节与事件/产物声明未变、所有打开流关闭；去除注入后完整快照审计通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，366 项通过，退出码 0。
- 下一步：继续核对短读后零进展、终态探测与文件状态复核的组合边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要块超请求长度拒绝小步
- 新增 HTML/Markdown 初始与终态快照测试：代理 read 返回比请求更多的字节；摘要要求每块精确为 bytes 且循环只消费请求数据，异常块应 fail-closed。
- 验证超长块立即拒绝且不进行 EOF 探测、文件流全部关闭、真实产物/输入未改；恢复正常读后完整快照通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，364 项通过，退出码 0。
- 下一步：继续核对摘要读返回空 bytes/零进展及截断边界；decision/supersede payload 仍待主会话裁决。

## S1 摘要期间已读区改写且恢复 mtime 小步
- 新增 HTML/Markdown 大产物故障注入：摘要读取首个 64 KiB 块后，原位改写已读区字节并恢复原 mtime，使单次读取的文件状态元数据看似稳定。
- 审计通过最终摘要快照比较拒绝混合内容；验证三条流关闭、尺寸/mtime及输入不变，恢复原文后完整快照重试通过。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，356 项通过，退出码 0。
- 下一步：继续核对格式校验后摘要扫描定位失败的恢复边界；decision/supersede payload 仍待主会话裁决。

## S1 短读后 EOF 停止验证补强小步
- 补强 HTML/Markdown 初始及终态快照的短读后 EOF 测试：先记录 read(1)，再处理小尺寸读取，修正原先监测分支被提前返回遮蔽的问题。
- 断言先返回 4093 字节再返回空 bytes 后不再探测 EOF，并验证全部流关闭、输入/产物不变、完整快照重试通过。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，366 项通过，退出码 0。
- 下一步：核对交付组合示例中审计拒绝时的失败证据与交付结果；decision/supersede payload 仍待主会话裁决。

## S1 交付审计失败回传及黑板证据小步
- 新增端到端组合测试：在 run_example 消费完整交付事件期间同尺寸改写报告；审计终态拒绝 artifact，且结果对象分别保留验证成功与交付审计失败状态。
- 验证报告保留、黑板仍记录 claim/test/review/note，note 与返回的 artifact 声明一致且测试 exit 0，失败可跟进追溯。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，367 项通过，退出码 0。
- 下一步：继续核对审计失败时结果摘要与事件证据的一致性；decision/supersede payload 仍待主会话裁决。

## S1 交付失败摘要与观察快照边界小步
- 明确 run_example 的 watchdog observation 记录发布前 claim/test/review 三事件，返回的交付审计则覆盖最终历史（含 note）；补充函数说明及端到端失败场景断言。
- 确认最终黑板含四类事件、报告 note 与返回 artifact 一致，审计失败信息与观察快照均可 JSON 序列化，便于自动化跟进。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，367 项通过，退出码 0。
- 下一步：继续核对审计失败报告中 reason 与持久证据对应关系；decision/supersede payload 仍待主会话裁决。

## S1 审计失败 reasons 持久跟进证据小步
- run_example 在交付审计失败后追加本地 `note`，写入 `delivery_audit` reasons 和 artifact 引用；继续使用已有事件类型及合法二级 session 名称。
- 端到端测试确认最终黑板 note 与返回 audit 逐项一致、报告保留；INTEGRATION.md 说明该消息字段仅属适配层。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，367 项通过，退出码 0。
- 下一步：核对再次审计含失败记录的完整历史时，如何保留失败提示并处理修复后复验；decision/supersede payload 仍待主会话裁决。

## S1 交付审计修复后完整历史复验小步
- 扩展交付失败组合测试：将已改写报告恢复后，重新加载完整黑板（包含 delivery_audit 失败 note）再审计，当前产物通过。
- 验证重试不改写/删除持久失败记录，失败 reasons 仍可供跟进，重新审计结果与当前文件状态一致。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，367 项通过，退出码 0。
- 下一步：核对修复后通过结果是否也能持久追加为跟进证据；decision/supersede payload 仍待主会话裁决。

## S1 修复后审计结果持久追加小步
- 扩展恢复测试：修复报告后用完整黑板重审并追加新的 note，记录 passed=true 与空 reasons；历史失败 note 保持在其前，不被覆盖或删除。
- 验证失败、恢复通过两种审计结果均可从黑板读取，事件数与 watchdog 的原始观察快照关系明确，恢复报告字节匹配原始产物。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，367 项通过，退出码 0。
- 下一步：核对成功交付中的审计通过结果是否也有持久跟进记录；decision/supersede payload 仍待主会话裁决。

## S1 成功交付审计结果持久跟进小步
- run_example 完成审计后无论通过或失败均追加 `note`，本地 `delivery_audit` 字段保存 passed/reasons 与 artifact 引用；拒绝验收仍不导出。
- 扩展正反流程测试：成功交付有 delivery note 与审计结果 note，失败交付保留失败 reasons note，watchdog observation 维持发布前事件快照。
- 验证：定向正反测试 3 项通过；`python3 -B -m unittest discover -s tests`，367 项通过，退出码 0。
- 下一步：继续核对审计结果 note 与交付 note 的字段/事件顺序稳定性；decision/supersede payload 仍待主会话裁决。

## S1 成功结果 note 的完整历史复验小步
- 扩展通过路径集成测试：重新加载含 delivery note 与审计结果 note 的完整历史，复核产物仍通过，且黑板的原始 passed/reasons 结果保持不变。
- 确认成功流与失败/修复流均持久包含交付审计结果，note 顺序及 watchdog 发布前快照边界稳定。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，367 项通过，退出码 0。
- 下一步：核对审计结果 note 的写入失败是否显式暴露而不返回不完整成功结果；decision/supersede payload 仍待主会话裁决。

## S1 审计结果写入失败显式暴露小步
- 新增组合故障注入：delivery_audit note 的黑板追加抛 PermissionError；run_example 将写入错误向调用方传播，不返回包含未持久化审计结果的成功对象。
- 验证已发布报告与 delivery note 保留，claim/test/review/delivery-note 持久证据可读取，缺少 delivery_audit 的 note 不会伪装为完整跟进结果。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，368 项通过，退出码 0。
- 下一步：将审计跟进写入失败语义补入集成文档；decision/supersede payload 仍待主会话裁决。

## S1 审计跟进写入失败语义文档小步
- 在 INTEGRATION.md 说明 delivery_audit note 写入失败会传播异常，不返回不完整成功结果；已发布报告和此前 delivery note 保留，便于调用方重试或检查。
- 验证对应故障注入测试通过；`python3 -B -m unittest discover -s tests`，368 项通过，退出码 0。
- 下一步：继续核对 note 序列化异常发生于持久写入前时的恢复/证据状态；decision/supersede payload 仍待主会话裁决。

## S1 审计跟进 note 序列化失败原子性小步
- 新增故障注入：delivery_audit note JSON 序列化抛 TypeError；run_example 向调用方传播错误，append_event 前失败，不返回审计完成结果。
- 验证黑板仍可完整读取且只包含此前 claim/test/review/delivery-note，报告和交付 artifact 证据保留，没有部分追加的审计结果 note。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，369 项通过，退出码 0。
- 下一步：核对运行重试时已有目录保护与持久审计证据边界；decision/supersede payload 仍待主会话裁决。

## S1 序列化失败后的同目录重跑保护小步
- 扩展序列化失败集成测试：移除故障后同目录重跑仍抛 FileExistsError，既不重跑命令也不追加黑板事件。
- 验证报告与黑板字节、已读取事件均保持原样，失败后的持久证据不会被重跑覆盖。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，369 项通过，退出码 0。
- 下一步：核对失败后改用新目录运行的隔离性；decision/supersede payload 仍待主会话裁决。

## S1 序列化失败后的新目录运行隔离小步
- 扩展故障恢复集成测试：移除序列化故障后在新目录运行，验证真实命令成功、审计通过，新的交付及审计结果 note 引用新报告。
- 验证原失败目录的黑板与报告字节、历史事件均未改变，新的成功结果不会覆盖原有失败证据。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，369 项通过，退出码 0。
- 下一步：核对审计结果写入失败后基于既有黑板重审并追加跟进的恢复路径；decision/supersede payload 仍待主会话裁决。

## S1 审计跟进写入失败后的原目录恢复小步
- 扩展写入失败集成测试：移除故障后重新读取完整黑板、重审当前报告并追加通过结果 note，无需重跑执行命令。
- 验证原有黑板字节前缀及历史事件完整保留，报告字节不变，新增跟进 note 与本次重审结果一致。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，369 项通过，退出码 0。
- 下一步：核对跟进写入失败后产物已变化时，重审拒绝结果的持久记录；decision/supersede payload 仍待主会话裁决。

## S1 跟进写入失败后产物变化的重审拒绝小步
- 新增集成测试：初次通过结果写入失败后破坏报告格式标记，重新读取完整黑板并审计，得到当前产物拒绝结果并追加跟进 note。
- 验证重审无需执行命令，持久 reasons 与本次拒绝一致，原有事件及黑板字节前缀保留，重审和追加均未改写报告。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，370 项通过，退出码 0。
- 下一步：在集成文档中说明原目录恢复步骤与重审当前产物的要求；decision/supersede payload 仍待主会话裁决。

## S1 原目录恢复与当前产物重审文档小步
- INTEGRATION.md 补充完整黑板重载、提取原交付声明、重审当前报告及追加本次 passed/reasons 的恢复步骤，并关联已有通过/拒绝测试。
- 明确恢复无需重跑命令或覆盖证据；报告可能在写入故障后变化，需按重新审计的结果补记跟进。
- 验证：定向正反测试 2 项通过；`python3 -B -m unittest discover -s tests`，370 项通过，退出码 0。
- 下一步：核对 delivery note 写入失败时的报告及执行证据保留、审计是否启动；decision/supersede payload 仍待主会话裁决。

## S1 交付 note 写入失败的执行顺序小步
- 新增集成故障注入：报告导出后 delivery note 写入抛 PermissionError，run_example 传播异常，交付审计未启动。
- 验证黑板保留 claim/test/review 且执行与审查成功，报告字节及格式完整，尝试记录的 artifact 路径和字节数与实际文件一致。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，371 项通过，退出码 0。
- 下一步：核对 delivery note 缺失时完整黑板审计拒绝，以及补齐记录后的复验；decision/supersede payload 仍待主会话裁决。

## S1 交付 note 缺失拒绝及补记复验小步
- 扩展交付写入故障测试：报告存在但完整黑板没有 delivery note 时，审计返回 missing delivery note；补齐原交付记录后重新加载完整历史，复验通过。
- 验证恢复不重跑执行命令，旧事件及黑板字节前缀保留、报告字节不变，新增 note 与原尝试交付声明一致。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，371 项通过，退出码 0。
- 下一步：核对交付声明补记后审计结果跟进记录的持久追加；decision/supersede payload 仍待主会话裁决。

## S1 交付声明补记后的审计结果持久追加小步
- 扩展交付 note 写入失败恢复测试：补记交付声明并重审后，追加本次 passed/reasons 跟进 note，完整读取时可追溯两条记录。
- 验证交付声明先于审计结果，原有事件及黑板字节前缀保留、报告未变，恢复全程未重跑执行命令。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，371 项通过，退出码 0。
- 下一步：在集成文档中区分交付 note 缺失与审计结果 note 缺失的恢复前提；decision/supersede payload 仍待主会话裁决。

## S1 两类交付记录缺失的恢复前提文档小步
- INTEGRATION.md 增加恢复对照表：交付 note 缺失需调用方保留原声明并先补记；审计结果 note 缺失可从已有交付 note 取得声明，再重审当前报告并记录本次结果。
- 关联交付补记、重审通过及产物变化后拒绝的集成测试，明确报告存在本身不能替代交付记录。
- 验证：定向正反测试 3 项通过；`python3 -B -m unittest discover -s tests`，371 项通过，退出码 0。
- 下一步：核对交付 note 补记时再次写入失败的恢复边界；decision/supersede payload 仍待主会话裁决。

## S1 交付 note 补记再次写入失败小步
- 扩展恢复集成测试：真实 append_event 完成历史校验后，以追加模式打开黑板时再次抛 PermissionError；异常传播且仍缺少交付 note。
- 验证黑板字节及事件、报告内容不变；移除故障后同一交付事件可追加、重审并持久记录通过结果，全程不重跑执行命令。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，371 项通过，退出码 0。
- 下一步：核对追加已写入但确认失败时的黑板读取与重复补记边界；decision/supersede payload 仍待主会话裁决。

## S1 交付 note 已提交后确认失败的恢复小步
- 新增集成测试：真实 append_event 完整成功后，调用层模拟确认丢失并抛 OSError；run_example 传播错误且未启动审计。
- 恢复调用方重载完整黑板发现已有交付 note，直接重审并仅追加审计结果；验证没有重复补记交付声明，原事件、报告字节保留且未重跑命令。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，372 项通过，退出码 0。
- 范围：本次覆盖调用层确认失败，不覆盖日志与头文件持久化途中的失败。
- 下一步：在集成文档中说明追加异常后的完整历史检查及避免重复补记；decision/supersede payload 仍待主会话裁决。

## S1 追加确认失败后的历史检查文档小步
- INTEGRATION.md 说明追加抛错后须先重载完整黑板：已有交付声明时直接重审，仅记录缺失且原声明仍可用时补记，避免重复追加。
- 关联已提交后确认失败及未写入故障的现有测试，明确本次确认失败场景不涵盖日志与头文件持久化中途错误。
- 验证：定向测试 2 项通过；`python3 -B -m unittest discover -s tests`，372 项通过，退出码 0。
- 下一步：核对审计结果 note 已提交但确认失败时，如何识别已持久结果并避免重复跟进；decision/supersede payload 仍待主会话裁决。

## S1 审计结果已提交后确认失败的恢复小步
- 新增集成测试：真实 append_event 完整提交审计结果 note 后，调用层抛 OSError；run_example 传播错误，完整黑板仍包含交付声明及已持久通过结果。
- 恢复调用方重载结果并重审确认一致，无需重复追加跟进；验证黑板事件及字节、报告字节不变，未重跑执行命令。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，373 项通过，退出码 0。
- 范围：覆盖完整提交后的调用层确认失败，不覆盖持久化中途错误。
- 下一步：核对审计确认失败后报告变化时，重审拒绝与原通过记录的保留；decision/supersede payload 仍待主会话裁决。

## S1 审计确认失败后产物变化的历史保留小步
- 扩展确认失败恢复测试：已有通过结果持久化后破坏报告格式标记，完整历史重审返回当前拒绝结果，再追加新的跟进 note。
- 验证旧通过记录及原黑板字节前缀保留，新 note 精确记录本次拒绝 reasons，报告未被恢复过程改写且未重跑命令。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，373 项通过，退出码 0。
- 下一步：在集成文档中说明历史通过结果与当前产物重审结果的区别；decision/supersede payload 仍待主会话裁决。

## S1 历史审计记录与当前产物复验文档小步
- INTEGRATION.md 明确历史 delivery_audit 代表当次观察，确认失败后仍需重审当前报告；本次结果已有对应记录时无需重复追加。
- 说明产物变化导致拒绝时应保留原通过记录并追加当前拒绝结果，关联覆盖两种情形的现有集成测试。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，373 项通过，退出码 0。
- 下一步：核对确认失败后黑板无法读取时的错误传播与证据保留；decision/supersede payload 仍待主会话裁决。

## S1 确认失败恢复时黑板读取故障小步
- 扩展审计确认失败集成测试：重载完整黑板时真实 rb 打开抛 PermissionError，调用方收到错误，不把已缓存的通过结果作为重审成功。
- 验证读失败前后的黑板/报告字节不变；移除故障后重新加载并审计通过，未重复追加或重跑执行命令。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，373 项通过，退出码 0。
- 下一步：核对恢复重载时黑板完整性校验失败的拒绝行为；decision/supersede payload 仍待主会话裁决。

## S1 确认失败恢复时黑板不完整记录拒绝小步
- 扩展确认失败恢复测试：重载流缺少最后一行的换行符时，真实 read_events 校验抛 BlackboardError（incomplete line），不返回此前已读取的部分历史。
- 验证故障流关闭、磁盘黑板及报告字节未变；恢复正常读取后完整历史复验通过，未重复追加或重跑命令。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，373 项通过，退出码 0。
- 下一步：在集成文档中明确恢复重载读取错误及不完整记录的停止条件；decision/supersede payload 仍待主会话裁决。

## S1 恢复重载失败停止条件文档小步
- INTEGRATION.md 明确黑板重载出现读取异常或不完整记录时停止并传播错误；完整历史重新读取成功后才判断缺失记录或重审当前报告。
- 关联现有权限错误、不完整末行及正常恢复测试，说明不以缓存通过结果替代重审、不返回部分历史、不改写或补记证据。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，373 项通过，退出码 0。
- 下一步：核对组合示例首次审计前黑板重载失败时的持久证据边界；decision/supersede payload 仍待主会话裁决。

## S1 首次交付审计前黑板重载失败小步
- 新增组合故障测试：真实交付 note 完整追加后，审计前以 rb 模式重载黑板抛 PermissionError；run_example 传播错误，审计函数未启动。
- 验证报告与 claim/test/review/delivery-note 均保留，缺少审计结果 note；恢复读取后完整历史审计通过，复验未改写黑板或报告。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，374 项通过，退出码 0。
- 下一步：核对首次交付审计前重载不完整记录时的停止与证据保留；decision/supersede payload 仍待主会话裁决。

## S1 首次审计前重载不完整记录拒绝小步
- 扩展首次审计前重载故障矩阵：交付 note 已完整写入，但重载流缺少末行换行符；真实 read_events 抛 incomplete line，run_example 传播错误且未调用审计函数。
- 验证故障流关闭，完整交付声明及执行证据仍可从磁盘读取；恢复正常重载后审计通过，复验未改写黑板或报告。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，374 项通过，退出码 0。
- 下一步：在集成说明中补充首次审计前重载故障的执行顺序与恢复前提；decision/supersede payload 仍待主会话裁决。

## S1 首次审计前重载故障执行顺序文档小步
- INTEGRATION.md 说明导出、交付 note、完整历史重载、审计及结果 note 的顺序；重载失败时审计未启动，报告与已写入事件保留。
- 关联权限及不完整末行故障测试，明确恢复前提为成功重载完整历史，再使用交付声明重审当前报告并记录本次结果。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，374 项通过，退出码 0。
- 下一步：核对首次审计前重载故障解除后，重审结果的持久补记；decision/supersede payload 仍待主会话裁决。

## S1 首次审计前重载恢复后的结果补记小步
- 扩展权限及不完整记录两种重载故障测试：解除故障后加载完整黑板、重审当前报告，再追加本次通过结果 note。
- 验证恢复未重跑执行命令，原有事件及黑板字节前缀保留、报告内容不变，新增 note 与重审结果一致。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，374 项通过，退出码 0。
- 下一步：核对首次审计前重载故障解除后报告已变化时，当前拒绝结果的持久补记；decision/supersede payload 仍待主会话裁决。

## S1 首次审计重载恢复后的当前产物拒绝补记小步
- 扩展权限及不完整记录故障恢复测试：恢复重载后先破坏报告格式标记，按当前产物重审并持久追加拒绝 reasons；修复报告后重新加载完整历史，追加通过结果。
- 验证拒绝及通过 note 按顺序保留、原有事件及黑板字节前缀未覆盖，重审未修改当时报告内容且全程未重跑命令。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，374 项通过，退出码 0。
- 下一步：补充首次审计前重载故障恢复中拒绝、修复、通过的跟进记录说明；decision/supersede payload 仍待主会话裁决。

## S1 首次审计恢复的拒绝及修复通过记录文档小步
- INTEGRATION.md 说明恢复后先追加当前拒绝 reasons，报告修复后重载含拒绝记录的完整历史并复验，再追加通过结果。
- 明确交付声明、拒绝及修复后通过记录按顺序保留，审计与结果追加保持各次复验时的报告内容不变；关联现有集成故障测试。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，374 项通过，退出码 0。
- 下一步：核对恢复跟进 note 的任务及会话归属与原交付记录的一致性；decision/supersede payload 仍待主会话裁决。

## S1 恢复跟进记录的任务与会话归属验证小步
- 扩展单 worker 组合恢复测试，直接比较交付声明、拒绝结果及修复后通过结果三条 note 的 task/session，确认跟进仍归属原任务及会话。
- 覆盖权限与不完整记录两种重载故障，保留原有顺序、证据前缀及报告内容验证，不改变共享事件接口。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，374 项通过，退出码 0。
- 下一步：核对组合示例中执行命令失败时的验收拒绝及交付短路覆盖；decision/supersede payload 仍待主会话裁决。

## S1 非零执行结果阻止组合交付小步
- 新增真实 Python 子进程失败测试，注入失败断言且保持实际 argv 与黑板记录命令一致；退出 1 的证据触发 test_failed，即使演示审查批准仍拒绝验收。
- 验证黑板保留 claim/test/review、退出码及失败输出，报告导出和交付审计均未调用，artifact/audit 返回 None。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，375 项通过，退出码 0。
- 下一步：核对组合示例执行命令启动异常时的持久证据与后续阶段短路；decision/supersede payload 仍待主会话裁决。

## S1 真实命令启动异常的证据与交付短路小步
- 新增真实子进程启动失败测试：使用项目内不存在的可执行文件触发 FileNotFoundError/ENOENT，run_example 向调用方传播错误且只尝试启动一次。
- 验证黑板保留 claim；没有生成 test/review/note，验收、报告导出及交付审计均未调用，报告文件不存在。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，376 项通过，退出码 0。
- 下一步：核对组合示例执行超时时的异常传播与持久证据；decision/supersede payload 仍待主会话裁决。

## S1 真实命令超时的证据与交付短路小步
- 新增真实子进程超时测试：确认示例传入 5 秒超时，测试内缩短至 0.05 秒并执行等待命令，触发真实 TimeoutExpired 且只启动一次。
- 验证异常携带实际命令及超时值，黑板仅保留 claim；验收、报告导出和交付审计均未调用，未生成报告。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，377 项通过，退出码 0。
- 下一步：在集成说明中区分非零完成与启动/超时异常的证据语义；decision/supersede payload 仍待主会话裁决。

## S1 组合执行失败证据语义文档小步
- INTEGRATION.md 增加执行结果对照表，区分非零完成的 test 证据/验收拒绝，与启动失败或超时的异常传播及仅 claim 留痕。
- 关联三条真实子进程测试，明确各路径停止导出和交付审计，claim 本身只代表认领；同步将保留说明改为已写入事件与产物。
- 验证：定向测试 3 项通过；`python3 -B -m unittest discover -s tests`，377 项通过，退出码 0。
- 下一步：核对组合示例非零完成时的失败输出截断与解码边界；decision/supersede payload 仍待主会话裁决。

## S1 非零执行输出尾部截断与 UTF-8 解码边界小步
- 新增真实子进程测试：输出超过 8192 字节，尾部截取点落在三字节 UTF-8 字符中间后退出 7；黑板 output_tail 精确保留尾部并以替换字符处理截断字节。
- 验证实际命令与证据一致，验收返回 test_failed，导出和审计未启动，完整黑板可读取且丢弃前缀未进入输出证据。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，378 项通过，退出码 0。
- 下一步：核对非零执行时 stderr 合并到持久输出证据的边界；decision/supersede payload 仍待主会话裁决。

## S1 非零执行合并标准输出与错误流小步
- 新增真实子进程测试，以 os.write 交错输出 stdout/stderr/stdout 后退出 9；持久化 output_tail 按合并管道的写入顺序包含三段输出。
- 验证退出证据触发 test_failed、日志含实际命令和完整尾部文本，报告未导出且交付审计未启动。
- 验证：定向测试 1 项通过；`python3 -B -m unittest discover -s tests`，379 项通过，退出码 0。
- 下一步：核对执行失败证据对空输出尾部及成功退出的区分；decision/supersede payload 仍待主会话裁决。

## S1 空输出执行结果的交付判定小步
- 新增真实子进程正反测试：命令均无 stdout/stderr，分别退出 0 与 7；持久 test 证据保留精确命令、退出码和空 output_tail。
- 验证审查批准时，退出 0 正常导出并完成交付审计，退出 7 返回 test_failed 且不调用导出或审计，空输出不会掩盖执行失败。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，380 项通过，退出码 0。
- 下一步：核对命令完成后 test 证据写入失败时的后续阶段短路；decision/supersede payload 仍待主会话裁决。

## S1 执行完成后 test 证据写入失败短路小步
- 新增真实子进程测试，分别退出 0 与 7 后在 test 事件追加入口注入 PermissionError；验证待写证据含实际命令、退出码与输出，错误向调用方传播。
- 验证命令仅执行一次，黑板只保留 claim，未尝试记录 review，验收、观测、导出及交付审计均未启动，不生成报告。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，381 项通过，退出码 0。
- 下一步：核对 test 证据已提交但确认失败时的原目录重试与防重复执行；decision/supersede payload 仍待主会话裁决。

## S1 test 证据提交后确认失败的防重复执行小步
- 新增真实子进程正反测试，分别退出 0 与 7；test 事件经真实 append_event 完整提交后模拟调用层确认丢失，错误传播且未进入审查、验收或交付。
- 验证完整黑板保留 claim/test 及实际退出证据，同目录重试抛 FileExistsError，命令仍只执行一次且没有新追加，报告未生成。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，382 项通过，退出码 0。
- 范围：完整提交后的调用层确认失败，不覆盖持久化中途错误。
- 下一步：在集成说明中补充 test 证据写入失败及确认失败后的防重复执行边界；decision/supersede payload 仍待主会话裁决。

## S1 test 证据写入及确认失败语义文档小步
- INTEGRATION.md 区分追加入口失败与完整提交后确认丢失的持久事件状态，说明缺少 test 记录不能证明命令未执行，恢复须先重载完整历史。
- 关联退出 0/7 的两条真实命令故障测试，明确错误传播、后续阶段停止及同目录重跑保护，保留确认丢失测试的范围说明。
- 验证：定向测试 2 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，382 项通过，退出码 0。
- 下一步：核对 test 证据已持久化后 review 写入失败时的后续阶段短路；decision/supersede payload 仍待主会话裁决。

## S1 review 写入失败保留执行证据并停止交付小步
- 新增批准/拒绝两种演示审查结果的写入故障测试：真实命令成功且 test 已持久化后，review 追加入口抛 PermissionError，run_example 向调用方传播错误。
- 验证黑板只保留 claim/test 及实际命令退出证据，待写 review 的任务/会话及批准值正确；验收、观测、导出和审计均未启动，报告未生成。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，383 项通过，退出码 0。
- 下一步：核对 review 完整提交后确认失败时的持久状态及防重复执行；decision/supersede payload 仍待主会话裁决。

## S1 review 提交后确认失败的防重复执行小步
- 新增批准/拒绝两种演示审查结果测试：真实 append_event 完整提交 review 后，调用层模拟确认丢失并抛 OSError；黑板保留 claim/test/review 及正确任务、审查会话和批准值。
- 验证验收、观测、导出与审计均未启动，同目录重试抛 FileExistsError，命令仍仅执行一次、无新追加且黑板证据不变，报告未生成。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，384 项通过，退出码 0。
- 范围：完整提交后的调用层确认失败，不覆盖持久化中途错误。
- 下一步：在集成说明中区分 review 写入失败与已提交后确认失败的持久状态；decision/supersede payload 仍待主会话裁决。

## S1 review 写入及确认失败语义文档小步
- INTEGRATION.md 区分 review 追加入口失败与完整提交后确认丢失的持久状态，说明已有 review 不代表验收完成，恢复先重载完整历史。
- 关联批准/拒绝两种结果的现有故障测试，明确异常传播、后续阶段未启动及同目录防重复执行保护，保留确认失败范围说明。
- 验证：定向测试 2 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，384 项通过，退出码 0。
- 下一步：核对 review 已持久化后首次验收前黑板重载失败时的证据保留与执行顺序；decision/supersede payload 仍待主会话裁决。

## S1 首次验收前黑板重载失败的证据保留小步
- 新增批准/拒绝两种审查结果测试：真实命令成功且 review 完整持久化后，首次验收前 rb 重载抛 PermissionError，run_example 传播错误。
- 验证黑板字节与 review 提交时一致，claim/test/review 及命令、任务、审查会话和批准值完整保留；验收、观测、导出及审计均未启动，报告未生成。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，385 项通过，退出码 0。
- 下一步：核对首次验收前黑板重载出现不完整记录时的停止与证据保留；decision/supersede payload 仍待主会话裁决。

## S1 首次验收前重载不完整记录拒绝小步
- 扩展验收前重载故障矩阵：review 完整持久化后，读取流缺少末行换行符，真实 read_events 抛 BlackboardError（incomplete line），run_example 传播错误。
- 覆盖批准/拒绝两种审查结果，验证故障流关闭、磁盘黑板与提交时字节一致；正常重载仍可读取完整 claim/test/review，验收、观测、导出及审计均未启动。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，385 项通过，退出码 0。
- 下一步：核对验收前重载恢复后基于持久 test/review 的静态复验与防重复执行；decision/supersede payload 仍待主会话裁决。

## S1 验收前重载恢复后的持久证据静态复验小步
- 扩展权限及不完整记录故障恢复测试：重新加载完整黑板，从持久 test 提取证据并通过适配器读取 review，直接调用验收门进行静态复验。
- 验证批准样例通过，拒绝样例仍因缺少审查失败证据被拒绝；四种组合均不重跑命令，不改变输入或黑板字节，不生成报告。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，385 项通过，退出码 0。
- 下一步：在集成说明中明确首次验收前重载失败及基于持久证据的静态恢复步骤；decision/supersede payload 仍待主会话裁决。

## S1 首次验收前重载失败与静态恢复文档小步
- INTEGRATION.md 说明首次验收前重载遇到权限或不完整记录错误时异常传播，已持久化的 claim/test/review 保留，验收、观测、导出及审计均未启动。
- 明确恢复需重载完整历史，以持久 test/review、原任务谓词和权威 owner 静态复验，保留默认 rerun=False；批准样例通过，拒绝样例仍因缺少审查失败证据被拒绝，不重跑命令、不追加事件、不生成报告。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，385 项通过，退出码 0。
- 下一步：核对验收返回后 watchdog 观测失败时的停止与证据保留；decision/supersede payload 仍待主会话裁决。

## S1 验收返回后观测读取失败的证据保留小步
- 新增批准/拒绝两种审查结果测试：真实命令执行一次、真实验收返回后，watchdog 的黑板 rb 读取抛 PermissionError，run_example 传播异常。
- 验证批准样例验收通过，拒绝样例仍因缺少审查失败证据被拒绝；观测失败后导出与审计均未启动，未追加交付 note、未生成报告，claim/test/review 及黑板字节与验收时一致。
- 验证：定向测试 1 项（2 个子场景）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对 watchdog 观测读取出现不完整记录时的拒绝与证据保留；decision/supersede payload 仍待主会话裁决。

## S1 观测读取不完整记录拒绝小步
- 扩展观测读取故障矩阵：真实验收返回后，观测读取流缺少末行换行符，真实 read_events 抛 BlackboardError（incomplete line），run_example 传播异常。
- 覆盖批准/拒绝两种审查结果，验证故障流关闭、真实命令仅执行一次；磁盘 claim/test/review 及黑板字节与验收时一致，正常重载仍可读取完整证据，导出和审计均未启动，报告未生成。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对观测读取故障解除后基于完整持久历史的只读恢复；decision/supersede payload 仍待主会话裁决。

## S1 观测读取故障恢复后的只读复验小步
- 扩展权限及不完整记录故障恢复测试：故障解除后重新读取完整持久历史，提取 test/review 证据静态复验，并调用真实 observe_blackboard 恢复观测。
- 验证四种组合均读取完整 3 条事件且无观测告警；批准/拒绝验收结果与故障前一致，不重跑命令，不改变谓词、证据、历史输入或黑板字节，不生成报告。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中明确验收返回后的观测读取失败及只读恢复步骤；decision/supersede payload 仍待主会话裁决。

## S1 验收后观测读取失败与只读恢复文档小步
- INTEGRATION.md 明确验收通过或拒绝均进入观测，权限及不完整记录错误向上传播，已有 claim/test/review 保留，导出、交付 note 与审计均未启动。
- 说明完整历史重载、持久证据静态复验及重新观测步骤，沿用原任务谓词和权威 owner，保留默认 rerun=False；观测无告警不改变验收结果，只读恢复不执行命令、不追加事件、不生成报告。
- 验证：关联定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对观测故障延迟恢复后按新的 now 识别停滞任务；decision/supersede payload 仍待主会话裁决。

## S1 观测故障延迟恢复后的停滞识别小步
- 扩展权限及不完整记录故障恢复测试：即时恢复观测无告警，再以 review 时间之后 301 秒为新的 now 调用真实 observe_blackboard。
- 覆盖批准/拒绝四种故障组合，验证延迟观测返回指向原 owner/task 的 no_progress，observed_at 使用新时间，last_activity_at 仍为 claim 时间，idle_seconds 按新时间计算；不重跑命令、不改变输入及黑板、不生成报告。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对故障恢复时新增 progress 对停滞计时的重置；decision/supersede payload 仍待主会话裁决。

## S1 观测恢复时新增 progress 重置停滞计时小步
- 扩展四种观测故障恢复组合：在原停滞历史后真实追加 progress，以同一 delayed_now 重新观测，读取完整 4 条事件并消除旧告警。
- 验证 progress 后 301 秒再次返回原 owner/task 的 no_progress，last_activity_at 使用 progress 时间、idle_seconds 为 301；保留旧历史前缀，观测不改写追加后的黑板、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对故障恢复时新增 done 终态对停滞告警的消除；decision/supersede payload 仍待主会话裁决。

## S1 观测恢复时新增 done 消除停滞告警小步
- 扩展四种观测故障恢复组合：在 progress 再次超时后真实追加原 owner/task 的 done，以相同时间重新观测，读取完整 5 条事件并消除停滞告警。
- 验证 done 后 301 秒仍无告警，observed_at 使用各次传入时间；保留追加前历史，观测不改写终态历史、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个子场景）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对其他会话或任务的 done 不会清除原 owner/task 的停滞告警；decision/supersede payload 仍待主会话裁决。

## S1 观测恢复时 done 的会话与任务隔离小步
- 扩展四种观测故障恢复组合：真实追加同任务其他会话、同会话其他任务的 done，观测依次读取完整 5/6 条事件，原 owner/task 的 no_progress 及计时证据均保留。
- 原 owner/task 的 done 追加后，完整 7 条历史在完成时及 301 秒后均无告警；各次追加保留历史前缀，观测不改写黑板、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个故障组合，各含 2 种无关 done 反例）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中补充恢复后停滞计时及 done 的会话/任务隔离语义；decision/supersede payload 仍待主会话裁决。

## S1 恢复观测停滞计时与终态隔离文档小步
- INTEGRATION.md 明确恢复按本次 now 和各 session/task 最新 claim/progress 计算停滞，test/review 不刷新计时；新增 progress 重置计时，再次超时使用 progress 时间返回告警。
- 说明 done 仅结束同配对活动，无关会话或任务的 done 保留原告警；跟进事件由调用方追加，观测保持黑板不变、不执行命令、不生成报告，并关联现有正反例测试。
- 验证：关联定向测试 1 项（4 个故障组合，各含 2 种无关 done 反例）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对恢复后 progress 计时在阈值相等及超出一微秒时的边界；decision/supersede payload 仍待主会话裁决。

## S1 恢复后 progress 停滞计时微秒边界小步
- 扩展四种观测故障恢复组合：真实 progress 持久化后，分别在其后 300 秒及 300 秒加一微秒调用真实 observe_blackboard。
- 验证等于阈值无告警，超出一微秒返回原 owner/task 的 no_progress，last_activity_at 指向 progress、idle_seconds 为 300.000001；两次均读取完整 4 条事件，保持输入与黑板不变、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中明确恢复观测的严格超时边界；decision/supersede payload 仍待主会话裁决。

## S1 恢复观测严格超时边界文档小步
- INTEGRATION.md 明确停滞采用严格大于比较：距 progress 恰好 300 秒无告警，超出一微秒返回 no_progress，idle_seconds 为 300.000001，last_activity_at 保持 progress 时间，并关联现有恢复测试的微秒边界覆盖。
- 验证：关联定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对观测故障恢复时新增 note 不会刷新 progress 的停滞计时；decision/supersede payload 仍待主会话裁决。

## S1 观测恢复时 note 不刷新停滞计时小步
- 扩展四种观测故障恢复组合：在 progress 后 301 秒真实追加同 owner/task 的 note，以该时刻重新观测，读取完整 5 条事件，原 no_progress、last_activity_at 及 idle_seconds 均保留。
- 验证追加保留历史前缀，观测不改写 note 历史、不重跑命令、不生成报告；后续无关 done 仍保留告警，同配对 done 后完整 8 条历史仍可消除告警。
- 验证：定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中补充 note 不刷新停滞计时的跟进语义；decision/supersede payload 仍待主会话裁决。

## S1 恢复观测 note 留痕不刷新计时文档小步
- INTEGRATION.md 明确 test/review/note 不刷新停滞计时，并说明 progress 后 301 秒追加同配对 note 的结果：事件数增加，原 no_progress、last_activity_at 及 idle_seconds 保留；扩展现有恢复测试的覆盖说明。
- 验证：关联定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对其他会话或任务的 progress 不会刷新原 owner/task 的停滞计时；decision/supersede payload 仍待主会话裁决。

## S1 观测恢复时 progress 的会话与任务隔离小步
- 扩展四种观测故障恢复组合：真实追加同任务其他会话、同会话其他任务的 progress，观测依次读取完整 6/7 条事件，原 owner/task 的 no_progress、last_activity_at 及 idle_seconds 均保留。
- 复用跟进事件矩阵验证无关 done 继续保留原告警，同配对 done 后完整 10 条历史仍可消除告警；各次追加保留历史前缀，观测不改写黑板、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个故障组合，各含 2 种无关 progress 反例）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中补充 progress 按会话/任务隔离的恢复跟进语义；decision/supersede payload 仍待主会话裁决。

## S1 恢复观测 progress 配对隔离文档小步
- INTEGRATION.md 明确同配对 progress 刷新对应计时，同任务其他会话、同会话其他任务的 progress 保留原 no_progress、last_activity_at 及 idle_seconds，各配对独立计时；覆盖说明关联现有正反例。
- 验证：关联定向测试 1 项（4 个故障组合，各含 2 种无关 progress 反例）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对恢复观测对多个配对独立超时告警的完整返回；decision/supersede payload 仍待主会话裁决。

## S1 恢复观测多个配对独立超时完整返回小步
- 扩展四种观测故障恢复组合：两个其他配对的 progress 持久化后，以其后 301 秒重新观测，读取完整 7 条事件并返回全部 3 个配对的 no_progress；原配对空闲 602 秒，另两个配对各空闲 301 秒。
- 验证 attention 汇总为 3 条停滞告警，两个会话分别为 2/1 条，无升级告警；观测保持完整黑板字节不变、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对多个配对均停滞时单一配对 done 仅消除自身告警；decision/supersede payload 仍待主会话裁决。

## S1 多配对停滞后逐个 done 的局部消警小步
- 扩展四种观测故障恢复组合：3 个配对均超时后，逐个追加其他会话/任务的 done，使用同一延迟时间读取完整 8/9 条历史，告警依次保留 2/1 条，仅移除已完成配对。
- 验证剩余配对的 last_activity_at 和 idle_seconds 不变，attention 仅汇总剩余会话及告警；观测不改写黑板、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中补充多个配对同时停滞与逐个 done 的告警汇总语义；decision/supersede payload 仍待主会话裁决。

## S1 多配对恢复观测及局部消警汇总文档小步
- INTEGRATION.md 明确多个配对同时超时时完整返回各配对告警，attention 汇总当前快照及会话计数；关联 3 个配对、两个会话分别 2/1 条告警的恢复测试。
- 说明逐个 done 在同一 now 下仅消除自身告警，剩余 2/1 条保留计时证据，attention 同步减少并移除已无告警的会话，扩展现有正反例覆盖说明。
- 验证：关联定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对多配对局部消警后重新 claim 的独立计时；decision/supersede payload 仍待主会话裁决。

## S1 多配对局部消警后重新 claim 独立计时小步
- 扩展四种观测故障恢复组合：局部消警后真实追加已完成配对的新 claim，重载完整 10 条事件，在认领当时及 300 秒时不为该配对告警，301 秒时以新 claim 时间返回 no_progress。
- 验证原配对的 progress 计时持续累加，其他已完成配对不恢复告警；各次追加保留历史前缀，观测不改写黑板、不重跑命令、不生成报告，重新完成后完整 12 条历史无告警。
- 验证：定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中补充局部消警后重新 claim 的独立计时语义；decision/supersede payload 仍待主会话裁决。

## S1 局部消警后重新 claim 独立计时文档小步
- INTEGRATION.md 说明已完成配对重新 claim 后从新认领时间独立计时：认领当时及 300 秒不告警，301 秒以新 claim 时间返回 no_progress；其他停滞配对沿用各自 progress 计时，其他完成配对保持无告警。
- 验证：`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对重新 claim 超时后 attention 恢复对应会话的告警计数；decision/supersede payload 仍待主会话裁决。

## S1 重新 claim 超时恢复会话告警计数小步
- 扩展四种观测故障恢复组合的 attention 断言：重新 claim 当时及 300 秒时仅统计原会话 1 条停滞告警，301 秒后总计恢复为 2 条，两个会话各 1 条，无升级告警。
- 验证已消警会话仅在新认领超时后重新进入 by_session，汇总反映当前快照；观测保持持久历史不变、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：核对重新 claim 完成后 attention 清除对应会话且最终归零；decision/supersede payload 仍待主会话裁决。

## S1 重新 claim 完成后的会话消警与汇总归零小步
- 扩展四种观测故障恢复组合：重新认领配对追加 done 后，真实观测读取完整 11 条事件，attention 移除该会话，仅保留原会话 1 条停滞告警及其 903 秒计时证据。
- 原配对随后完成，完整 12 条历史在完成时及 301 秒后均无告警，attention 三项计数归零且 by_session 为空；观测保持持久历史不变、不重跑命令、不生成报告。
- 验证：定向测试 1 项（4 个故障组合）通过；`python3 -B -m unittest discover -s tests`，386 项通过，退出码 0；差异空白检查通过。
- 下一步：在集成说明中补充重新认领至再次完成的 attention 会话计数变化；decision/supersede payload 仍待主会话裁决。

## S1 裁决 9 decision/supersede payload 小步
- `blackboard.validate_event` 对 decision msg 校验固定 JSON 字段、D-#### 标识、字符串文本和可选 evidence_ref；读取及追加均校验 supersedes 只能引用同任务既存 decision，拒绝缺失目标、自指、跨任务及成环，旧 decision 按追加顺序保留。
- 新增裁决 9 正反例测试，覆盖无替代、同任务替代、多个后续记录按黑板顺序保留，以及错误字段、错误类型、无效引用和拒绝时日志/head 不变；decision 事件往返测试更新为裁决格式。
- 验证：定向测试 `test_s1_closure.py` 4 项及 `test_blackboard.py` 26 项通过；全量 `python3 -B -m unittest discover -s tests`，390 项通过，退出码 0；差异空白检查通过。
- 下一步：按裁决 10 校验 error note 与 test exit_code payload，并更新适配示例；decision/supersede 跨任务保持拒绝。
