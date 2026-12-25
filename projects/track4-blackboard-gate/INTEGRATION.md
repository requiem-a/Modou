# track4 适配入口

上游负责触发、授权、任务卡状态和会话登记；本轨提供验证、观测和报告函数。
这里不新增 track2 CLI 命令或修改共享契约。

| 环节 | 调用 | 错误/结果处理 |
| --- | --- | --- |
| 执行留痕 | `blackboard.append_event` | 校验或锁失败不得宣告写入成功 |
| 验收 | `gate.check_verification` | `passed=False` 时按 reasons 打回；重试限额由上游管理 |
| 独立观测 | `watchdog.observe_blackboard` | 返回定点异常；缺失/坏日志抛错，不能当作健康；可传 `lock_timeout` |
| 交付产物 | `metrics.export_report` | 目标必须在当前项目内，已有产物拒绝覆盖；可传 `lock_timeout` |

测试退出码、审查批准结果通过适配器读取，示例的 JSON msg 只是本地格式。
组合示例在交付审计完成后追加 `note`，以本地 `delivery_audit` 字段持久记录通过结果或
reasons，并附 artifact 引用供后续跟进；这是适配层消息内容，不新增共享事件类型或字段契约。
首次交付审计的顺序为：导出报告、写入交付 note、`read_events` 重载完整历史、
调用 `verify_delivery_audit`、写入审计结果 note。重载遇到权限或不完整记录错误时，
异常传播且审计未启动；报告及已写入事件保留，本次尚无审计结果记录。
完整历史可成功重载后，使用其中的交付声明重审当前报告，再记录本次审计结果。
若当前报告被拒绝，先追加本次拒绝结果及 reasons；报告修复后重新用 `read_events`
加载包含拒绝 note 的完整历史并复验，再追加通过结果。交付声明、拒绝记录和修复后通过
记录按顺序保留，审计及结果追加均保持各次复验时的报告内容不变。
对应测试为 `test_pre_audit_history_read_failure_preserves_delivery_evidence`。
若该跟进 note 写入失败，异常向调用方传播，不返回不完整的成功结果；已发布报告和此前
delivery note 仍保留，调用方可依据错误重试追加记录或人工检查。
原目录恢复时，重新调用 `read_events` 加载完整黑板，按缺失记录选择恢复前提：

若重载抛读取异常（如 `PermissionError`）或结构校验错误（如 `BlackboardError: incomplete line`），
停止本次恢复并传播异常；完整历史重新读取成功后，才能判断记录是否缺失或重审当前报告。
读取失败不返回部分历史，不使用缓存的通过结果替代重审，也不追加补记或改写黑板及报告。
此边界由下文确认失败恢复测试中的权限错误、不完整末行及恢复正常读取场景覆盖。

| 缺失记录 | 声明来源 | 恢复步骤 |
| --- | --- | --- |
| 交付 note | 调用方保留的原 source 与导出返回的 artifact | 先用 `append_event` 补记交付声明；只有报告文件时，审计仍返回 `missing delivery note` |
| 审计结果 note | 已持久化交付 note 的 source/artifact | 使用该声明重审当前报告 |

追加抛错后须先检查完整历史：调用层在 `append_event` 完整成功后也可能丢失确认，
此时交付 note 已经存在。该单任务示例重载后确认已有对应交付记录时，直接重审并追加
审计结果；仅在记录缺失且原声明仍可用时补记交付 note，避免重复追加同一声明。
确认丢失用例见 `test_committed_delivery_note_is_not_duplicated_after_confirmation_failure`，
覆盖完整追加后的调用层失败，不覆盖日志与头文件持久化途中的失败。

交付声明齐备后，以完整黑板调用 `verify_delivery_audit` 重审当前报告；本次结果尚未记录时，
将 passed/reasons 连同 source/artifact 通过 `append_event` 追加为审计结果 note，通过或拒绝均记录。
历史 `delivery_audit` 只记录当次观察。审计结果 note 确认失败后，恢复调用方仍重审当前报告；
本次结果与已有对应记录一致时，可读取已有结果完成确认，无需重复追加。
若报告变化使重审拒绝，则保留原通过记录，另行追加当前拒绝结果及 reasons。
两种情形由 `test_committed_audit_note_is_readable_after_confirmation_failure` 覆盖。
首次验收前重载失败会在 `check_verification` 调用前传播错误，claim/test/review 保留，
观测、导出及审计均未启动。恢复先用 `read_events` 重载完整历史，从持久 test 提取
evidence，通过适配器读取 review，并使用原任务谓词与权威 owner 调用 `check_verification`；
保留默认 `rerun=False`，静态复验不重跑命令、不写事件或报告。
批准样例可通过；拒绝样例缺少审查失败证据时仍拒绝，验收通过后才可衔接导出与交付。
权限及不完整记录恢复用例为 `test_pre_verification_reload_failure_preserves_review_evidence`。
恢复过程不重跑执行命令，也不覆盖原事件或报告；原目录再次调用 `run_example` 会因目录
已存在而拒绝。报告在故障后可能变化，应持久记录重审结果，不能直接补记旧的内存审计结果。
该恢复路径的通过与拒绝用例见 `tests/test_integration_example.py` 中
`test_audit_result_write_failure_is_not_returned_as_complete_success` 和
`test_write_failure_recovery_persists_current_artifact_rejection`。
交付 note 补记与复验用例为 `test_delivery_note_write_failure_preserves_evidence_without_starting_audit`。
验收谓词使用裁决格式 `{cmd, expect_exit=0, expect_contains?}`，测试证据使用
`{cmd, exit, output_tail}`；按精确 cmd 关联，同一命令可满足多个谓词，证据命令不能多余或重复。
exit 必须等于 expect_exit，若设置 expect_contains，文本须出现在 output_tail。
Modou 验收调用须传 `owner=任务卡的 owner`；省略或非法 owner 返回 invalid_owner，
最新有效 review 的 session 与 owner 相同时返回 self_review，不调用批准适配器或重跑命令。
此比较依赖上游提供真实任务卡及已认证会话，不能证明同一人没有使用不同会话名。
拒绝 review 必须提供 `review_failure_evidence(event)` 适配器，返回至少一条
`{cmd, exit, output_tail}`，每条均须关联实际验收命令并违反至少一个谓词；
命令不能重复，旧索引格式、无关命令及满足全部谓词的记录均拒绝。
输出缺少 expect_contains 时，即使 exit=0 也可作为失败；反之预期非零退出码
得到满足时不构成失败。适配器从持久测试记录解析，默认不执行该命令。
上游确认授权后可显式传 `rerun_review_failures=True` 和现存 `cwd`；
命令用 shlex argv、`shell=False`、合并捕获输出（只返回末尾 8192 字节解码文本）
并受 `timeout_seconds` 限制。
结果含 `review_failure_reruns`：本次仍违反命令对应的至少一个谓词时标为 reproduced，
并另报是否匹配记录退出码；本次全部谓词通过返回 review_failure_not_reproduced。
解析、启动、超时错误表示无法判定。
复跑结果只验证失败证据，不改变 review 拒绝，门仍然失败。普通成功 evidence
复跑仍由独立的 `rerun=True` 控制。
测试命令重跑默认关闭；`rerun=True` 仅用于上游已授权的命令，且显式传 cwd。
审查后的同任务执行会让旧审查失效；完整黑板应通过 read_events 读取。
任务层级、依赖、状态转移仍需上游校验；门通过本身不写 done。
事件数是事件数，当前没有工具/会话轮次字段，不能当作工具率或轮次。

在项目目录运行可执行组合示例：
`python3 -B -m examples.verification_flow`。
它独占创建 `example-artifacts/`，运行真实 Python 断言，记录测试和演示审查，
组合验收与观测，成功后导出 HTML 并以 note 留下 source/产物信息。
目录已存在则拒绝重跑，失败/驳回时保留已写入事件与产物；这不是自动批准生产任务的规则。
正式交付来源标记的共享结构仍待统一，示例不使用尚未纳入契约的 deliver 类型。

本例要求命令退出码为 0，执行失败的证据与返回行为如下：

| 执行结果 | 黑板已写入事件 | 调用方收到的结果 |
| --- | --- | --- |
| 命令完成但非零退出 | claim/test/review，test 含实际 cmd、exit、output_tail | verification 拒绝并含 test_failed，artifact/audit 为 None |
| 可执行文件不存在 | claim | FileNotFoundError 向调用方传播 |
| 命令超过执行时限 | claim | TimeoutExpired 向调用方传播，本例时限为 5 秒 |

以上路径均停止报告导出和交付审计。启动或超时异常尚无完成退出码及 test 记录，
claim 仅表示任务已认领；调用方依据异常跟进。对应集成测试为
`test_nonzero_execution_preserves_failure_evidence_and_blocks_delivery`、
`test_command_start_failure_preserves_claim_and_stops_delivery` 和
`test_command_timeout_preserves_claim_and_stops_delivery`。

命令完成后，test 证据写入或确认失败也会传播异常，并停止后续 review、验收、观测、
导出和交付审计。追加入口即失败时黑板仅有 claim；完整提交后调用层确认丢失时，
claim/test 已持久保留。因此缺少 test 记录不能证明命令未执行，恢复前应重载完整历史。
同目录再次调用 `run_example` 会抛 FileExistsError，避免重复执行或覆盖已有证据。
对应测试为 `test_test_evidence_write_failure_stops_review_and_delivery` 和
`test_committed_test_confirmation_failure_prevents_command_retry`，均覆盖真实命令退出 0/7；
确认丢失场景限于完整追加后的调用层异常，不覆盖持久化中途错误。

test 证据已持久化后，review 追加入口失败会保留 claim/test；review 完整提交后确认丢失，
则保留 claim/test/review，含原任务、审查会话及批准或拒绝值。两类异常均向调用方传播，
验收、观测、导出和交付审计尚未启动，已有 review 不代表验收完成。
恢复先重载完整历史；同目录重跑 `run_example` 会拒绝，避免重复执行命令或追加记录。
对应测试为 `test_review_write_failure_preserves_test_evidence_and_stops_delivery` 和
`test_committed_review_confirmation_failure_prevents_command_retry`，均覆盖演示审查批准/拒绝；
确认丢失测试同样限于完整提交后的调用层异常。

验收返回后，通过和拒绝两种结果均进入 `observe_blackboard`。若观测重载遇到
`PermissionError` 或 `BlackboardError: incomplete line`，异常传播，`run_example`
不返回完整结果；已提交的 claim/test/review 保留，导出、交付 note 和审计尚未启动。
恢复先用 `read_events` 重载完整历史，从持久 test 提取证据、通过适配器读取 review，
使用原任务谓词及权威 owner 调用 `check_verification`，保留默认 `rerun=False`。
随后以明确的 now、timeout_seconds 及 test 退出码适配器调用 `observe_blackboard`，
由它重新读取完整黑板；这条只读恢复路径不执行命令、不追加事件、不生成报告。
批准样例仍通过，缺少审查失败证据的拒绝样例仍返回 `missing_review_failure_evidence`；
观测恢复后 `decisions=[]` 不改变验收结果，后续交付仍须依据验收结果。

恢复观测须使用本次 now，按各 `(session, task)` 最新 claim/progress 时间重新计算停滞，
test/review/note 不刷新计时；恢复延迟超过 timeout_seconds 时返回原配对的 no_progress。
调用方追加同配对 progress 后，观测重新加载完整历史，新 progress 未超时则消除旧告警，
再次超时仍返回 no_progress，并以 progress 时间作为 last_activity_at。
同任务其他会话、同会话其他任务追加 progress 后，原配对的 no_progress、
last_activity_at 及 idle_seconds 保持不变，各配对独立计时。
停滞判定采用严格大于：timeout_seconds 为 300 时，距 progress 恰好 300 秒无告警，
到 300 秒加一微秒即返回 no_progress，idle_seconds 为 300.000001，
last_activity_at 仍为该 progress 的时间。
在 progress 后 301 秒追加同配对 note，重新观测时事件数增加，
原 no_progress、last_activity_at 及 idle_seconds 保持不变。
done 仅结束同一 `(session, task)` 的停滞计时；同任务其他会话、同会话其他任务的 done
不会清除原配对告警。同配对 done 后，没有新 claim/progress 时，时间推移不会重启告警。
多个配对同时超时时，decisions 返回全部配对告警，attention 汇总当前快照及各会话计数。
恢复测试中 3 个停滞配对分属两个会话，会话告警数分别为 2/1；逐个追加其他配对的 done 后，
在同一 now 下仅消除其自身告警，剩余告警数依次为 2/1，保留各自的 last_activity_at 和 idle_seconds。
attention 同步减少，并从 by_session 移除已无告警的会话。
调用方为已完成配对追加新 claim 后，该配对从新 claim 独立计时：认领当时及 300 秒时
不为其告警，301 秒时以新 claim 时间为 last_activity_at 返回 no_progress。
其他仍停滞配对沿用各自的 progress 时间累计 idle_seconds，其他已完成配对保持无告警。
该恢复样例中，重新认领当时及 300 秒时，attention 仅含原会话 1 条停滞告警；
301 秒时新认领会话重新进入 by_session，两个会话各有 1 条告警。
重新认领配对再次 done 后，该会话从汇总移除，保留原会话 1 条告警；原配对也完成后，
unique_decisions、no_progress_decisions、escalation_decisions 均为 0，by_session 为空，
完成时及 301 秒后均保持这一结果，汇总反映本次观测的告警。
跟进事件由调用方追加，各次观测保持黑板字节不变，不重跑命令、不生成报告。

对应测试为 `test_observation_read_failure_preserves_verified_evidence_and_stops_delivery`，
覆盖批准/拒绝与权限错误/不完整记录四种组合，含只读恢复、延迟告警、
计时重置、微秒边界、note 留痕、progress/done 配对隔离、多配对完整返回、
局部消警、重新认领计时及会话计数归零。

正反流程测试：`tests/test_integration_example.py`；锁约束见 `LOCKING.md`，
报告导出重试/暂存文件语义见 `EXPORTING.md`。

示例审计拒绝畸形 JSON、非对象 note、缺失/null 的交付字段及无效产物元数据；
还检查项目内真实普通文件、字节数及报告格式的首尾标记；不认证审计作者，
并比较交付遍历前后产物的 SHA-256 快照以发现正文改写。摘要分块读取至声明字节数，
再探测一个字节以拒绝增长，完整内容需读取两次；审计不验证全文语义或来源真实性，
也无法保证检查返回后的文件状态。

审计只遍历 events 当前游标一次，不缓存、回退或自动重试。迭代中断会返回
invalid events，并保留本次已发现的错误；调用方不得用同一游标的剩余后缀
作为完整交付验收依据，后缀通过也不能覆盖前次失败。
重试应重新调用 read_events 取得完整、已校验的黑板快照，再重新审计；
历史坏 note 不会因后续合法 note 或重新加载而被忽略。此约定由
tests/test_delivery_audit.py 的完整快照重试测试覆盖。
