# PROGRESS

- 状态：黑板、Watchdog 判定与文件观测入口、注意力指标、验收门、任务进度汇总及原子发布 Markdown/HTML 报告已完成；导出残留清理策略待上游决定。

## 首步完成
- 新增 `blackboard.py`：`append_event`、`read_events`、`validate_event`；追加前校验已有日志与新事件，失败不写入。
- 校验必填字段、会话命名、事件类型、任务 ID、消息类型、带时区 ISO 时间及时间单调不减；同一时刻允许追加。
- 哈希约定：首行 `prev_hash` 为 64 个零，后续为上一行原始 UTF-8 字节（含换行）的 SHA-256；拒绝损坏 JSON、未结束行与断链。读写通过持久 sibling 锁串行化。
- 新增 5 个 unittest，覆盖读写正例、命名与字段反例、跨时区顺序、历史行篡改检出、坏日志禁止追加及拒绝后内容保持。

## 首步验证
- `python3 -m unittest discover -s tests`：5 项测试通过，退出码 0。

## 下一步
- 下一小步补 pending 文件重试与保留策略文档；之后评估锁等待超时边界，CLI 归属 track2，不越轨实现命令。
- 后续补边界：统一锁等待超时、导出失败路径及报告来源标记。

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
- 契约未指定哈希序列化和首行锚点，当前采用上述局部约定，未改 `CONTRACT.md`，待上级统一。
- 只有 `prev_hash` 无法独立检出末行内容被改或完整尾行被删除；可信链头摘要应存放何处尚未规定。当前仅保证 schema、时间与内部链连续性，不宣称可检测所有篡改。
- `AUTOMATION.md` 要求 `trigger/assess/deliver/followup` 事件，而 `CONTRACT.md` 事件枚举未包含它们；待上级统一后再实现，未自行改共享接口。
- Watchdog 直接消费调用方提供的完整、有序黑板事件；黑板无任务 owner/status 字段，异常提醒和单 worker 接力动作仍需上游编排定义。
- test 事件尚未约定结果字段：重复失败判定通过必传的 `exit_code_of(event)` 适配调用方格式，要求结果为整数；未向共享 schema 添加字段，待上级统一持久化格式。
- evidence 存储结构未在契约中定义；`check_evidence` 仅采用本轨局部适配格式 `acceptance_index`（从 0 开始）、`command`、`exit_code`，不改任务卡 schema；输入为当前证据快照，历史失败如何被新结果替代交由调用方选取。
- review 的批准/拒绝格式未在事件契约中定义；`check_verification` 要求调用方传 `review_approved(event) -> bool` 适配器，不猜测 `msg` 文本；审查后同任务的 claim/progress/test 会使该审查失效。审查人身份/权限由上游保证。
- 交付来源未在共享事件/报告 schema 中定义；导出 API 增加本地参数 `provenance`，默认为 `unspecified`，HTML 会转义，Markdown 标记明文来源；上游仍需统一自动化来源的受控枚举或黑板事件字段。
- 证据命令是可执行输入；仅 `rerun=True` 时重跑，使用 shlex argv + `shell=False`、丢弃输出、要求调用方传已存在 cwd 且设置超时。调用方须在执行前授权命令；超时目前仅限制直接子进程。
- 黑板事件没有明确的工具调用类型或测试结果字段；报告统计事件数/类型而不虚构工具次数，测试通过率只有调用方提供 `test_result_of(event) -> bool | None` 时可计算。
- 阻塞时长采用局部口径：blocked 开始，同任务后续 claim/progress/done/handoff 结束；重复 blocked 不重置，未结束区间累计到报告传入的 now。若实际执行层的恢复事件不同，需上游统一映射。
- 并发追加通过黑板同名 sibling `.lock` 文件串行化：线程用 RLock，POSIX 用 flock，Windows 用 msvcrt；锁文件在首次写入时产生，缺失日志的 read 不创建父目录/锁文件。多个进程必须共享同一绝对路径规范。
- POSIX 锁等待当前阻塞，Windows LK_LOCK 使用系统有限重试；统一超时策略待后续小步，Windows 原生行为尚未实测，不能据 mock 宣称跨平台验收通过。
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
