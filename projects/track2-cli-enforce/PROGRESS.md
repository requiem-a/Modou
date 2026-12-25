# PROGRESS — S1-READY

- 主会话验收（2026-12-21，青木指令主会话收口）：裁决 10/11/12 逐项核对通过（error note 固定字段+枚举 code+bool retryable、test exit_code 整数校验、watchdog 命令产出 stalled/repeated_failure 判定、report 落盘 .agent/reports/）；全量 `python3 -m unittest discover -s tests` 397 项通过，退出码 0。
- 状态：S1-READY；裁决 10–12 本轨实现与正反例全绿，冻结等待主会话验收，不再推进清单外小步。

## S1 交付摘要（裁决 10–12，2026-12-21）

- 模块：`agentspec.py` 保留初始化、会话登记、任务生命周期、授权门、停止/恢复、例外和全量检查；本次仅补错误/test 事件字段校验、S1 watchdog 判定留痕和报告持久化，`REPORT.md` 同步调用方式与限制。裁决 9 的 decision/supersede 归 track4，本轨不修改该接口。
- 裁决 10 验收：错误仍为 note，JSON 字符串 msg 严格包含 kind/code/message/retryable；code 为小写枚举式标识，拒绝自由文本，retryable 只接受 bool；test 必须含整数 exit_code，缺失及 bool 均拒绝；普通文本 note 仍可用。
- 裁决 11 验收：watchdog 对活动任务生成 stalled/repeated_failure 判定，含 owner session、task、reason、UTC 时刻，追加黑板 note 并写入报告；成功 test 或生命周期进展重置失败计数，非法阈值/非法判定拒绝；不修改任务卡。
- 裁决 12 验收：同一锁快照校验后原子写 `.agent/reports/<task-or-goal>-<yyyymmdd-hhmmss>.json`，文件与 stdout 字节一致；非法输入或落盘失败返回非零且 stdout 为空，不伪报成功。
- 测试：定向 `python3 -B -m unittest tests.test_s1_payloads tests.test_watchdog tests.test_report tests.test_blackboard_chain -q`，33 项通过；全量按 discover 对应的 41 个模块分别执行 `python3 -B -m unittest tests.<module>`，397 项全部通过、各模块退出码均为 0，与 `unittest.defaultTestLoader.discover('tests').countTestCases()` 的 397 项一致；完整结果见 `.s1-unittest-results.json`、`.s1-unittest.log`、`.s1-unittest.exit`（0）。`git diff --check -- .` 通过。
- 已知限制：S1 只判定留痕，owner 路由、父会话升级及自动派发/接力归 S2/S4；报告保留既有 recent_events 最近 20 条窗口，完整判定在黑板；全项目报告取首个主目标/任务作前缀，空项目用 project，同前缀同秒重跑替换同名报告；不做 HTML/索引。watchdog 报告落盘失败时已追加 note 保留，不自动回滚。
- 下一步：冻结等待主会话复验与开 PR；以下历史小步的“下一步/待裁决”不构成新增任务。

## 第 1 小步：初始化

- 实现：新增标准库单文件 `agentspec.py`，支持 `init`，建立
  `.agent/spec.md`、`sessions.json`、`blackboard.jsonl`、`tasks/`、`reports/`
  及引用规范的 `AGENTS.md`、`CLAUDE.md`。已有数据保持原样，入口缺引用时追加；
  初始化可重复执行，已知路径类型冲突在写入前拒绝，错误退出非零且说明原因。
- 写入：新增同目录临时文件 + fsync + os.replace 原子替换工具；并发锁尚未实现，
  本轮不声明支持并发初始化，也尚未实现命名、任务、黑板等约束的校验命令。
- 测试：`python3 -m unittest discover -s tests`，5 项测试全部通过；覆盖完整布局、
  重复初始化逐字节保留、已有入口引用追加、8 类路径冲突及未知命令拒绝。
- 待完成：实现 `session register`，加入并发锁、命名与领域校验、重名拒绝、
  父会话层级校验和登记事件，并补正反例测试；后续再实现任务生命周期等命令。

## 第 2 小步：自动化授权评估基础

- 根据 AUTOMATION.md 优先实现授权评估纯函数：默认 `observe`；未授权时拒绝，
  `observe` 匹配只返回 `would-accept`，`off` 要明确指令，`auto` 要规则匹配。
  无副作用，不执行任务、不写票据。调用方必须提供可信授权事实，不能信任触发载荷自报值。
- 新增测试覆盖 12 种模式与授权事实组合、默认值、非法模式及非布尔输入。
- 测试：`python3 -m unittest discover -s tests`，9 项全部通过。
- 下一步（已由第 3 小步完成）：接入无副作用的 `assess` CLI；规则加载、触发记录和建票门仍待实现。

## 第 3 小步：assess CLI 接入

- 实现 `assess --mode off|observe|auto`，默认 observe；支持 `--explicit-instruction`、
  `--rule-matched` 和 `--json`。输出 decision，JSON 另含 mode 与布尔 execution_allowed。
- 退出码：accept=0，reject/would-accept=3，非法参数=2；observe 无法通过 shell 成功条件打开执行门。
  命令不写文件、不建票、不执行任务，不新增契约事件或配置文件结构。
- 示例：`python3 agentspec.py assess --rule-matched --json` 返回 would-accept，退出 3；
  可信调用方验证规则后运行 `python3 agentspec.py assess --mode auto --rule-matched` 才返回 accept，退出 0。
- 新增 4 项真实子进程测试：默认 observe、各模式接受/拒绝、JSON 类型与退出码、非法参数；
  每次比较目录文件内容并确认未创建 .agent，验证评估无持久化副作用。
- 测试：`python3 -m unittest discover -s tests`，13 项全部通过。
- 限制：参数是可信调用方给出的事实，本命令尚不验证规则来源；不能直接将触发载荷转换为授权参数，
  也不能把输出作为已持久化授权票据。
- 下一步：接入预写授权规则的加载与匹配，拒绝触发载荷自授权限；配置及票据 schema 明确后再接持久化。

## 第 4 小步：授权规则由 CLI 加载匹配

- 新增 `.agent/authorization.json` 默认模板：`{"mode":"observe","rules":[]}`。
  `assess` 接收 `--trigger-kind`，只与预写规则精确匹配；移除可伪造规则命中的
  `--rule-matched`。缺少配置时安全采用 observe。
- 策略 JSON、模式、规则字段严格校验；损坏或格式错误时失败关闭，不输出 accept。
  命令不写票据、不启动执行；显式指令事实仍须由可信调用方提供。
- 测试：`python3 -m unittest discover -s tests`，15 项全部通过；覆盖空/匹配规则、
  off/auto/observe 语义、坏策略拒绝、旧伪造参数拒绝和无状态修改。
- 下一步：制定可信显式指令入口与授权事实来源，再实现 trigger 记录和 ticket 门。

## 第 5 小步：拒绝授权配置重复键

- 修复真实授权缺口：JSON 默认取重复键的最后值，可把 observe 覆盖为 auto；
  现用 object_pairs_hook 对每层对象拒绝重复键，在评估前报明确错误并退出 1。
- 新增两项 CLI 测试：顶层 mode/rules、规则内 trigger_kind、Unicode 转义同名键、
  相同键值重复均拒绝，stdout 为空；不同规则重复值及中文规则仍可正常匹配。
  沿用文件快照检查，验证接受和拒绝均不改写项目状态。
- 测试：`python3 -m unittest discover -s tests`，17 项全部通过。
- 下一步：继续可信显式指令入口与授权事实来源；接口未明确前补配置来源边界测试，
  再接 trigger 记录与 ticket 门。本轮未改 CONTRACT.md 或其他轨接口。

## 第 6 小步：授权配置路径类型防护

- 修复配置源边界问题：加载策略前用 lstat 检查 `.agent` 必须是实际目录，
  `authorization.json` 必须是普通文件；缺少目录/文件仍使用 observe 默认值。
  拒绝符号链接和 FIFO，防止读取项目外内容或因管道等待卡住自动化流程。
- 新增三项子进程边界测试：策略文件符号链接、策略 FIFO、`.agent` 目录符号链接均快速失败，
  stdout 为空且未输出 traceback；原有规则加载、重复键与模式测试继续覆盖合法文件。
- 测试：`python3 -m unittest discover -s tests`，20 项全部通过。
- 范围：本轮防护检查时已存在的异常路径；检查后到读取前的并发替换竞态尚未解决，
  不能宣称防住恶意并发替换，后续需结合并发锁与安全打开处理。
- 下一步：收紧显式指令事实来源并加入可信入口；随后设计 trigger/ticket 门，按共享契约协调事件和票据格式。

## 第 7 小步：授权配置读取竞态防护

- 修复检查路径类型后、打开前路径可被替换的竞态：通过目录文件描述符相对打开策略，
  使用 O_NOFOLLOW/O_NONBLOCK，核对打开的目录和普通文件设备号/inode 与检查结果一致。
  平台缺少所需打开标志或 dir_fd 支持时失败关闭。
- 新增 5 项竞态测试：正常文件、策略替换为链接/FIFO/其他普通文件、目录替换为链接；
  替换内容不得获得授权，FIFO 不进入读取，替换目录仍固定在原目录句柄。
- 测试：`python3 -m unittest discover -s tests`，25 项全部通过。
- 范围：检测路径替换和特殊文件；不处理同一普通文件 inode 上的并发原地改写，
  也不代替对授权配置写入者的访问控制。
- 下一步：设计可信显式指令入口；trigger/ticket 与黑板事件接口待共享契约明确后接入。

## 第 8 小步：移除 CLI 自报显式指令

- 删除 `assess --explicit-instruction` 参数，并让 CLI 只根据策略文件和匹配到的 trigger kind
  决策。命令行调用方无法通过自设布尔开关使 `off` 放行；纯函数仍保留参数，供经过身份验证的
  内部调用方传入明确指令事实。
- 新增/调整 CLI 反例：`--explicit-instruction` 两种写法均以参数错误拒绝且无输出；
  off 模式即使命中 trigger 规则仍拒绝。现有 auto 匹配规则与 observe 决策维持通过。
- 测试：`python3 -m unittest discover -s tests`，26 项全部通过。
- 下一步：需要明确可验证的可信调用接口与 caller 身份；再由主会话确认 trigger/ticket 和黑板事件 schema 后接入闭环。

## 第 9 小步：任务卡 schema 校验

- 新增 `validate_task_card`，按 CONTRACT.md 校验对象、全部必填字段、T-四位 ID、
  level、domain/title/created_at 字符串、会话 owner、父任务 ID/null、deps ID 数组、
  状态枚举和至少一条非空 acceptance。校验不修改任务对象。
- 明确范围：这是任务格式校验函数，尚未实现 `task create`、层级/依赖关系检查、状态转移、
  completion evidence 或 AUTOMATION.md 所需的授权票据/自动建票门。
- 新增 4 项测试：每个合法状态和两种层级正例、每个必填字段缺失、非对象、各字段类型/边界反例，
  并验证失败和成功都不改输入数据。
- 测试：`python3 -m unittest discover -s tests`，30 项全部通过。
- 下一步：基于此校验实现最小 `task create` 命令与正反例；ticket 授权依据字段仍需主会话确认共享 schema。

## 第 10 小步：task create 最小命令

- 新增 `task create <id> <title> --level --domain --owner [--parent] [--dep ...] --acceptance ...`；
  生成 UTC ISO 时间与 pending 任务卡，复用 schema 校验并存入 `.agent/tasks/<id>.json`。
- 更新使用 OS 文件锁串行写入；同目录临时文件 fsync 后用硬链接发布，确保不覆盖已有 ID，
  避免并发同 ID 创建互相覆盖。未 init、非目录 `.agent`、非法卡片、重复 ID 均拒绝。
- 测试：`python3 -m unittest discover -s tests`，36 项全部通过；新增合法卡片、路径穿越/非法 ID、
  CLI 必填参数、重复 ID 保留原文、并发同 ID 仅一个成功及 `.agent` 符号链接拒绝。
- 范围：当前只创建 CONTRACT.md 通用任务卡，不包含自动化授权依据，也不验证父任务/依赖存在或完成；
  因此尚未构成 AUTOMATION.md 完整 ticket/dispatch 门。
- 下一步：补任务父子层级和依赖状态校验；自动 ticket 的授权依据字段与黑板事件仍待共享契约确认。

## 第 11 小步：claim 依赖完成门

- 新增 `task claim <id> --session <name>`：只允许有效会话认领 owner 匹配且状态为 pending 的任务；
  每项依赖卡必须存在、schema 有效并为 done。认领和依赖检查在项目文件锁内执行，状态更新原子替换。
- 收紧 done 卡 schema：每项 acceptance 必须对应一条 evidence，含匹配标准、非空测试命令、
  整数退出码 0 和非空结果；这避免缺失/失败证据的依赖被 claim 门误认为已完成。
- 新增测试覆盖无依赖/已完成依赖放行、依赖缺失或各非 done 状态拒绝、依赖证据/卡格式无效、
  owner/session/当前状态拒绝及并发 claim 仅一个成功；并验证拒绝时目标仍为 pending。
- 测试：`python3 -m unittest discover -s tests`，42 项全部通过。
- 下一步：实现 start/review/block/done 状态转移及完成证据 CLI；ticket 授权依据与黑板事件接口仍待共享契约明确。

## 第 12 小步：task start 状态转移

- 新增 `task start <id> --session <name>`：在项目文件锁内读取并校验卡片，仅 owner 可将 `claimed` 转为 `doing`；
  对 pending、doing、missing、非法 session、错 owner 均明确拒绝，不更改卡片。
- 复用原子替换，两个并发 start 只有一个观察到 claimed 并成功，另一个因已非 claimed 而失败。
- 新增 5 项生命周期 CLI 测试，覆盖正常 claim→start、各拒绝路径、重复 start 和并发 start。
- 测试：`python3 -m unittest discover -s tests`，47 项全部通过。
- 下一步：实现 review、block 与 review 打回转 doing；随后 done 命令须要求逐条通过证据。
  黑板事件及自动票据授权字段仍待主会话协调契约。

## 第 13 小步：task review 提交审查

- 新增 `task review <id> --session <name>`：仅 owner 可在文件锁内将 doing 卡片原子转为 review，
  其他字段保持原样；与 start 共用 owner/状态校验和原子更新逻辑。
- 提交审查不代表审查通过或完成任务，尚未实现审查决定、打回重试、done 或自动交付。
- 新增 5 项真实 CLI 测试：create→claim→start→review、全部其他合法状态拒绝、错 owner/非法 session、
  缺失/非法 ID、并发仅一个成功；拒绝时逐字节验证卡片未变。
- 测试：`python3 -m unittest discover -s tests`，52 项全部通过。
- 下一步：实现 doing→blocked 与 blocked→doing，然后补 review→doing 必须带 reason 的打回门；
  自动票据授权及黑板事件仍按现有契约疑问待协调。本轮未修改 CONTRACT.md。

## 第 14 小步：task block/resume 状态转移

- 新增 `task block <id> --session <name> --reason <text>`：仅 owner 可将 doing 转为 blocked，
  原因必须非空并存入 `block_reason`，供恢复后保留上下文。
- 新增 `task resume <id> --session <name>`：仅 owner 可将 blocked 转回 doing；保留 block_reason。
  两命令共用项目文件锁、状态/owner 校验和原子文件替换。
- 新增 6 项真实 CLI 测试：原因缺失/空白、非法状态、错 owner、缺失任务、成功阻塞恢复、
  并发恢复仅一个成功；拒绝路径校验文件内容未变化。
- 测试：`python3 -m unittest discover -s tests`，58 项全部通过。
- 下一步：实现 review 打回到 doing 且强制 reason；随后完成 done evidence gate 与对应 CLI。
  黑板事件和自动票据授权字段仍待共享契约协调。

## 第 15 小步：review 打回原因门

- 新增 `task reject <id> --session <name> --reason <text>`：沿用 owner 校验、项目锁和原子替换，
  仅 review→doing；缺失、空白或非字符串 reason 拒绝，成功时去除首尾空白并保存到任务卡 reason。
- 新增 5 项测试：打回后可重新提交 review、原因类型/必填门、其他全部状态拒绝、非法 ID/session/owner、
  并发仅一个成功且保存胜者原因；失败时逐字节检查任务卡不变。
- 测试：`python3 -m unittest discover -s tests`，63 项全部通过。
- 范围：当前为 owner 提交的返工状态记录，不代表独立审查员身份验证；不含自动重试上限或升级策略，
  reason 保存最近一次打回原因，完整审查历史待黑板实现。
- 下一步：实现 review→done 命令，复用逐条 evidence 校验；再接审查事件、重试上限与交付门。

## 第 16 小步：done evidence 门

- 新增 `task done <id> --session <name> --evidence <JSON>`；每条 acceptance 需按原顺序各提供一条 evidence，
  包含匹配 acceptance、非空 command、整数退出码 0 和非空 result。完成只允许 owner 将 review 转为 done，
  在项目锁内重新校验整张卡并原子写入。
- 非法/重复键 JSON、缺失/多余/失败证据、错 owner、错误状态或 ID 均拒绝且不写卡片；并发完成仅一个成功。
  CLI 只记录调用者声称的命令与结果，不会执行或独立验证该命令，也不代表审查批准或自动交付。
- 新增 5 项真实 CLI 测试，覆盖双验收标准成功、缺失/失败/类型错/不匹配证据、坏 JSON、重放、
  状态/owner/id gate 和并发 winner。
- 测试：`python3 -m unittest discover -s tests`，68 项全部通过。
- 下一步：按 AUTOMATION.md 新增 P0 优先实现 pause/resume，包含 resume note 校验与接管不重做；
  黑板交付/跟进事件、独立审查及票据授权 schema 仍待共享接口确认。

## 第 17 小步：任务 pause/resume note 门

- `task pause <id> --session <name> --reason <text>` 复用 block 入口与 doing→blocked，
  不新增共享状态；`task resume` 现必须带非空 `--note`，去首尾空白后存为 resume_note。
  Python resume_task 同样强制字符串 note；缺失/空白/类型错误在写入前拒绝。
- 恢复只更改 status/resume_note；原任务 ID、验收证据、checkpoint、已有产物及 block_reason 保留。
  旧 resume 调用需补 --note；更新了原有恢复拒绝和并发测试。
- 新增 4 项 CLI/函数测试：暂停恢复保留 checkpoint/证据/产物、note 必填/类型校验、
  错 owner/空暂停原因拒绝、重复恢复不得覆盖原 note。
- 测试：`python3 -m unittest discover -s tests`，72 项全部通过。
- 范围：这是 owner 任务状态暂停/恢复，不终止运行进程，不实施 worker 身份接管，
  不读取 checkpoint 启动执行器；只保证命令不重置已完成数据。
- 下一步：按 P0 推进项目级 stop/release 写入门，先明确“零写入标记”的持久化语义；
  跨 owner 接管与 worker 执行恢复仍需共享权限及执行器接口。

## 第 18 小步：项目 stop/release 写门

- 初始化新增 `.agent/control.json` 默认 `{stopped:false, reason:null}`；新增 `automation stop --reason`
  与 `automation release`。stop/release 仅原子更新此控制标记，不改任务卡、blackboard 或报告。
- 在共享文件锁内，task create/claim/start/review/block/pause/resume/reject/done 检查控制标记；
  stop 时失败关闭且拒绝前不改卡片。控制文件 schema/重复键/文件类型异常也失败关闭。
- 新增 4 项测试：stop/release 快照对比、九种任务写命令全拒绝、reason 必填、损坏/重复键/链接标记拒绝。
  修复 init 路径冲突测试发现的副作用：init 先只读验证冲突，再检查已有 stop 状态；锁文件由 init 布局固定创建。
- 测试：`python3 -m unittest discover -s tests`，76 项全部通过。
- 下一步：根据 AUTOMATION.md P0 推进例外登记或 stop 身份/权限门；目前任何 CLI 调用者都能 release，
  紧急 stop/release 的审批身份未定义，不可作为可信权限控制。

## 第 19 小步：stop 控制标记安全读取

- 将 control.json 读取改为固定 `.agent` 目录文件描述符、目录相对 `O_NOFOLLOW|O_NONBLOCK` 打开，
  核对目录与普通文件身份，防止校验后被替换成外链、FIFO 或其他文件；不支持安全打开的平台失败关闭。
- 新增 5 项竞态测试：正常标记、标记替换为链接/FIFO/其他普通文件、`.agent` 路径替换成链接。
  目录替换竞态固定读取已打开的原目录，不误读替代目录；特殊文件不进入读取。
- 测试：`python3 -m unittest discover -s tests`，81 项全部通过。
- 范围：保护控制标记的来源与路径完整性，不解决 stop/release 命令的操作者身份鉴别。
- 下一步：继续 AUTOMATION.md P0 例外登记（需要 approved_by/expiry）或 stop/release 授权门；权限 schema 仍待主会话明确。

## 第 20 小步：例外记录元数据与过期校验

- 新增纯函数 `validate_exception_record`：要求 reason、approved_by、expires_on 非空字符串，
  过期日为严格 YYYY-MM-DD 日历日期；按 UTC 日期校验，当天有效，次日起拒绝。
  支持注入 date 进行确定性校验，不改输入对象、不写文件，也不自动豁免任何规则。
- 新增 5 项测试：当天/未来/闰日正例、次日过期、必填字段与类型、非法日期与非标准格式、
  UTC 默认时钟及错误注入时钟；包括成功和失败时不改输入数据。
- 测试：`python3 -m unittest discover -s tests`，86 项全部通过。
- 下一步：用此校验接入 exception register/check CLI 与原子存储，过期 check 返回非零；
  approved_by 暂为元数据，不作为身份认证或执行授权依据。

## 第 21 小步：exception register/check CLI

- `init` 新增 `.agent/exceptions.json` 空列表。新增 `exception register --reason --approved-by --expires-on`，
  在项目锁内校验并原子追加；新增 `exception check`，遇任意过期记录返回非零及记录摘要。
- 读取拒绝重复 JSON 键、损坏结构、非法日期和非普通文件；多进程登记受锁保护，不覆盖并发记录。
  例外仅作为元数据持久化，不连接规则豁免；approved_by 不是身份验证。
- 新增 5 项 CLI 测试：当天有效登记及非目标文件快照、过期登记/检查、必填输入、异常存储失败关闭、并发登记保留双记录。
- 测试：`python3 -m unittest discover -s tests`，91 项全部通过。
- 下一步：按 P1 correct 探索黑板错误类别统计升层提示，或等待共享 schema 以接入黑板持久化；
  playbook/免检行为不在本步引入。

## 第 22 小步：例外登记遵守 stop 写门

- 修复 stop 门一致性：exception register 在项目文件锁内调用 ensure_project_writable；stop 期间登记失败关闭，
  不追加 exceptions.json，也不更改 stop 标记。exception check 保持只读，因此 stop 时仍可查看过期风险。
- 新增两项 CLI 回归测试分别确认停机期间登记拒绝且快照不变、只读 check 可执行。
- 测试：`python3 -m unittest discover -s tests`，93 项全部通过。
- 下一步：P1 correct 需要黑板错误事件 schema；当前 CONTRACT.md 仅定义通用事件且没有错误类别字段，
  待共享接口确认前先做本地纯函数设计或继续 P0 权限边界。

## 第 23 小步：停止标记原因组合校验

- 修复 `{stopped:true, reason:null}` 被错误接受的问题：此状态原会使写门拼接错误消息时抛 TypeError，
  release 还可能清除损坏标记；现在加载时直接报明确 ValueError，拒绝更改任务或控制文件。
- 新增两项 CLI 回归测试：覆盖 null/空白/错误类型/active 携原因等 7 种非法组合，
  claim/release 皆退出 1、无 traceback、全项目文件内容不变；合法中文原因停机及显式 release 后 claim 正常。
- 测试：`python3 -m unittest discover -s tests`，95 项全部通过。
- 下一步：在共享错误事件 schema 未明确前继续检查 P0 写门一致性；P1 correct 及调用者认证仍需主会话协调接口。

## 第 24 小步：授权评估遵守 stop 门

- 修复 auto 规则命中时忽略项目 stop 状态仍输出 execution_allowed=true 的缺口：
  assess_trigger 在决策前复用控制标记检查，stop 或损坏标记时退出非零、stdout 为空；
  不创建锁文件、不写任务/策略/控制文件，release 后恢复原有规则判断。
- 新增 3 项 CLI 测试覆盖三模式停机、文本/JSON 输出、损坏/重复键标记、stop→release 恢复；
  文件快照验证评估无写入。更新原目录替换竞态测试：后续 stop 检查拒绝已被替换的 .agent 链接。
- 测试：`python3 -m unittest discover -s tests`，98 项全部通过。
- 范围：评估输出只是当前时刻的决策，不能作为长期授权凭据；之后发生 stop 时，
  各任务写入口仍必须在锁内重查控制标记。
- 下一步：继续 P0 控制门边界与例外检查；P1 correct 的错误类别和调用者权限仍待共享接口确认。

## 第 25 小步：例外登记锁内重验过期日

- 修复例外只在等待文件锁前校验有效期的缺口：取得项目锁、通过 stop 门后，重新按当前 UTC 日期校验，
  拒绝等待期间已跨过到期日的登记，避免持久化过期批准记录。
- 新增两项可控时钟测试：锁前到期日深夜、锁后次日时拒绝且全项目文件快照不变；
  锁前后仍在到期日时成功保存，维持“到期日当天有效”语义。
- 测试：`python3 -m unittest discover -s tests`，100 项全部通过。
- 下一步：继续核对例外检查的日期一致性；P1 correct 的错误类别 schema 与批准人身份认证仍待共享接口确认。

## 第 26 小步：例外 check UTC 日期边界

- `check_exceptions` 显式验证注入 today 必须是 date 类型，避免错误输入抛底层 TypeError；
  默认仅在开始时采样一次 UTC 日期，整个存储检查使用同一天快照。
- 新增两项测试：读取存储期间模拟 UTC 午夜推进，仍以检查开始日判断；过期检查/无效 today 不改 exceptions 文件。
- 测试：`python3 -m unittest discover -s tests`，102 项全部通过。
- 下一步：共享 schema 未明确前保持例外为元数据；可继续增强 P0 stop/release 异常处理及竞态覆盖。

## 第 27 小步：拒绝锁 FIFO 并关闭 fd

- 修复 P0 锁文件异常路径：POSIX 下以 O_NOFOLLOW|O_NONBLOCK 打开后，先对原始 fd 执行 fstat，
  仅普通文件进入 fdopen/加锁；特殊文件拒绝前关闭 fd，避免 FIFO 被缓冲流包装时抛底层 seek 错误。
- 新增回归测试将锁路径替换为 FIFO，验证不进入临界区、不调用 fdopen、fd 被关闭；既有 stop/release
  符号链接与 FIFO 文件快照测试继续覆盖 fail-closed 和零业务写入。
- 测试：`python3 -m unittest discover -s tests`，106 项全部通过。
- 下一步：P1 correct 依赖尚未定义的黑板错误类别 schema；继续检查 P0 文件锁路径变化时的错误封装及 fd 生命周期。

## 第 28 小步：锁目录句柄固定与 fd 清理

- POSIX 锁打开先固定 `.agent` 目录 fd，再用 `dir_fd` 相对打开 `.agentspec.lock`，防止目录路径在两次打开间被换为符号链接并让锁落到目标目录。
- 锁文件 fstat 拒绝非普通文件；检查或 fdopen 失败时关闭锁 fd 和目录 fd，fdopen OSError 转为明确 ValueError。
- 新增竞态测试验证目录替换后仅原目录获得锁文件；并测试 fdopen 失败关闭全部 fd、FIFO 类型检查也关闭两个 fd。
- 测试：`python3 -m unittest discover -s tests`，108 项全部通过。
- 下一步：P1 correct 仍缺共享错误类别 schema；继续验证跨平台锁实现以及 stop/release 调用权限边界。

## 第 29 小步：跨平台锁打开失败边界

- Windows 锁文件打开 OSError 现在包装为明确 ValueError；保持后续普通文件检查，非普通流不得进入锁临界区。
- 新增两项模拟 Windows 分支的测试：锁文件权限错误的错误封装、非普通锁流拒绝；不要求在 POSIX CI 上实际启用 Windows API。
- 测试：定向 `python3 -m unittest tests.test_automation_stop -v` 14 项通过；
  全量 `python3 -m unittest discover -s tests` 110 项全部通过。
- 下一步：stop/release 调用者身份与 P1 correct 仍缺共享权限/错误事件 schema，本轨继续只做安全边界，不自创跨轨权限接口。

## 第 30 小步：锁 fd 异常清理边界

- POSIX project_lock 的 fdopen 包装现对所有异常类型先关闭锁 fd 和目录 fd；OSError 转成明确 ValueError，
  其他异常完成资源清理后原样抛出，不吞掉程序异常。
- 新增 fdopen 抛 RuntimeError 的测试，确认两个 fd 都已关闭且临界区未进入；定向 stop 测试 15 项通过。
- 测试：`python3 -m unittest discover -s tests`，111 项全部通过。
- 下一步：共享权限接口未定义前，继续审视 stop/release 的异常原子性和重入边界；不要把本地元数据当 caller 身份认证。

## 第 31 小步：flock 失败清理边界

- 验证 POSIX 锁获取本身失败时的资源清理：注入 flock OSError，确认临界区不执行，锁流与固定目录 fd 均关闭，原错误向上传递。
- 新增 1 项定向锁测试；`python3 -m unittest tests.test_automation_stop -v` 16 项通过。
- 全量测试：`python3 -m unittest discover -s tests`，112 项全部通过。
- 下一步：共享权限与黑板 schema 仍待协调；可继续检查 stop/release 标记写入中断时的原子恢复和目录固定。

## 第 32 小步：S1 验收谓词与 evidence 校验器

- 按 DECISIONS.md #1 新增纯校验器：谓词字段为 cmd、可选 expect_exit（默认 0）、可选 expect_contains；
  evidence 字段为 cmd/exit/output_tail，按 cmd 对应，校验退出码及输出包含条件。
- 校验器拒绝空/重复 cmd、未知字段、bool 冒充整数、缺失/重复/不匹配 evidence；不修改输入，也不执行 cmd。
- 新增 4 项正反例测试，覆盖默认值、重排匹配、退出码/输出谓词及数据保持不变。
- 测试：`python3 -m unittest discover -s tests`，116 项全部通过。
- 范围：本轮只新增契约校验函数；尚未迁移任务卡 acceptance 字段或 task done CLI，避免一次混改生命周期存储格式。
- 下一步：按冻结裁决将校验器接入任务卡 schema/done evidence，再处理主目标 level=0 与 auth 字段；S1-READY 前不增无关功能。

## 第 33 小步：S1 谓词接入任务生命周期

- 新增 `task create --acceptance-predicate <JSON>`，可重复提供 S1 谓词；与旧 --acceptance 互斥。
  task schema 识别谓词对象，done 必须提供 cmd/exit/output_tail 并按 cmd 匹配退出码与输出条件。
- 新增 3 项 CLI 测试覆盖 create→claim→start→review→done、重排 evidence、非零 expect_exit 正例，
  以及非法谓词、缺失/重复/失败/旧格式 evidence 拒绝且卡片不变。
- 测试：`python3 -m unittest discover -s tests`，119 项全部通过；初次发现 JSON 字符串误入旧格式，已在 CLI 显式调用谓词校验修复。
- 兼容范围：旧字符串 acceptance 与其旧 evidence 暂保留，以便逐步迁移现有任务和测试；不是 S1 最终 schema，尚不标 S1-READY。
- 下一步：迁移旧 CLI 测试/卡片到 S1 谓词，移除旧格式写入口，再处理 G-主目标、auth、sessions 与黑板哈希链裁决；不新增无关功能。

## 第 34 小步：create/done 核心测试迁移 S1

- 将 task create 核心测试改用 S1 JSON 验收谓词，含实际 unittest 命令与输出匹配；task done 核心测试改用
  cmd/exit/output_tail 证据，保留并发完成、状态/owner 拒绝及失败不写卡片验证。
- 新增两项回归：倒序证据按 cmd 匹配并保存；旧 evidence 格式不能完成 S1 卡片。
- 测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：迁移剩余 claim/start/review/pause/reject 测试与 schema 单测，再关闭旧字符串验收写入口；
  当前仍为兼容迁移状态，不标 S1-READY，不修改共享契约。

## 第 180 小步：报告任务状态与历史一致性回归

- 新增双任务 CLI 正反例：pending/doing 的合法快照可生成报告；将第二张任务卡改为 schema 合法但缺少对应 review 事件的状态后，报告明确拒绝。
- 先确认黑板链仍有效，再断言非零退出、stdout 为空且无 traceback；项目文件快照保持不变，避免输出部分任务统计或自动修复。
- 定向 `python3 -m unittest tests.test_report -v`，5 项通过；全量 `python3 -m unittest discover -s tests -f`，326 项全部通过。
- 下一步：补 done 任务验收证据与报告状态汇总的生命周期集成回归；报告持久化目标与格式仍待裁决，不标 S1-READY。

## 第 181 小步：报告覆盖 done 任务证据门

- 新增完整目标生命周期回归：通过验收证据完成 G 目标后，报告显示 done 与最终 done 事件；缺失、失败退出或不含预期输出的证据会让报告失败关闭。
- 所有反例均断言无部分报告、无 traceback，且失败检查不修改项目文件。
- 定向 `python3 -m unittest tests.test_report -v`，6 项通过。首次全量运行中 `test_normal_file_loads` 在安全读取元数据比较处失败，单项重跑通过；随后 `python3 -m unittest discover -s tests -f` 全量重跑，327 项全部通过。
- 下一步：验证验收证据 schema 合法但与完成事件 evidence digest 不一致时报告拒绝；报告持久化目标/格式仍待裁决，不标 S1-READY。

## 第 182 小步：报告完成事件证据摘要一致性

- 新增已完成 G 目标的回归：保留结构合法且通过验收 predicate 的 evidence，仅改变 output_tail 后报告仍拒绝，因为黑板 done 事件 evidence digest 与卡片不符。
- 先验证黑板自身四事件哈希链有效，再确认 report 非零退出、stdout 无部分结果、无 traceback 且拒绝路径不写文件。
- 定向 `python3 -m unittest tests.test_report -v`，7 项通过；全量 `python3 -m unittest discover -s tests -f`，328 项全部通过。
- 下一步：检查 report 对含任务作用域但非生命周期类型的合法事件是否呈现完整跟进信息；若字段需扩展，先记契约疑问，不擅自改共享 schema，不标 S1-READY。

## 第 183 小步：报告保留跟进消息内容

- recent_events 现在保留已校验黑板事件原有 msg 字段，跟进消息可直接在报告查看；未增加黑板或交付 schema 字段。
- 新增任务作用域 followup 事件回归，验证原有中文消息、会话和任务引用完整保留，报告仍不写文件。
- 定向 `python3 -m unittest tests.test_report -v`，8 项通过；全量 `python3 -m unittest discover -s tests -f`，329 项全部通过。
- 下一步：验证跟进事件引用缺失任务或非 owner 会话时，report 仍拒绝且不输出部分结果；报告持久化目标/格式仍待裁决，不标 S1-READY。

## 第 184 小步：报告拒绝无效跟进引用

- 新增两种结构有效、哈希链有效的 followup 事件反例：引用不存在任务、由非任务 owner 会话发出；report 均失败关闭。
- 断言错误指向具体任务引用/owner 冲突、无部分 stdout/traceback，且所有拒绝场景都不改项目文件。
- 定向 `python3 -m unittest tests.test_report -v`，9 项通过；全量 `python3 -m unittest discover -s tests -f`，330 项全部通过。
- 下一步：回看 report 对 task=null 的全局 followup/note 与任务事件过滤边界；遵循既定事件类型，不新增 schema，不标 S1-READY。

## 第 185 小步：报告全局 note/followup 边界

- 新增合法哈希链正例：无任务引用的全局 note 和 followup 均出现在报告中，顺序与 msg 原文保留；确认黑板全事件总数和零写入。
- 定向 `python3 -m unittest tests.test_report -v`，10 项通过；全量 `python3 -m unittest discover -s tests -f`，331 项全部通过。
- 下一步：检查报告中的全局触发/评估事件是否保持 msg 内容、顺序与总数；契约未定义额外报告 schema 时不添加新字段，不标 S1-READY。

## 第 186 小步：报告全局 trigger/assess 边界

- 新增合法链上的全局 trigger 与 assess 事件回归，确认 report 保留事件类型、msg 原文、顺序和总数，且不产生任何文件写入。
- 定向 `python3 -m unittest tests.test_report -v`，11 项通过；全量 `python3 -m unittest discover -s tests -f`，332 项全部通过。
- 下一步：覆盖 deliver 事件在报告中的消息保留与任务引用边界；不扩展事件 schema，报告持久化目标/格式仍待裁决，不标 S1-READY。

## 第 187 小步：报告全局与任务交付事件

- 新增一条全局 deliver 和一条任务作用域 deliver 事件正例，确认两者都保留 task 引用、消息及顺序，报告仍由已验证黑板链驱动且不写文件。
- 定向 `python3 -m unittest tests.test_report -v`，12 项通过；全量 `python3 -m unittest discover -s tests -f`，333 项全部通过。
- 下一步：补 deliver 事件的缺失任务及非 owner 会话拒绝回归，继续保障交付阶段无人值守链路安全；不标 S1-READY。

## 第 188 小步：报告拒绝无效交付引用

- 新增两种结构和哈希链均有效的 deliver 反例：引用不存在任务、由非任务 owner 会话发送；报告分别拒绝并说明具体冲突。
- 每个反例断言 stdout 为空、无 traceback、项目文件快照不变，避免交付报告泄漏部分结果或自动修复状态。
- 定向 `python3 -m unittest tests.test_report -v`，13 项通过；全量 `python3 -m unittest discover -s tests -f`，334 项全部通过。
- 下一步：覆盖报告在黑板事件恰好 20 条时的完整窗口边界；不修改共享事件 schema，不标 S1-READY。

## 第 189 小步：报告事件窗口恰好 20 条边界

- 新增 20 条合法事件的精确边界用例，确认全量 20 条进入 recent_events，首尾 msg 顺序未截断且报告不写文件。
- 定向 `python3 -m unittest tests.test_report -v`，14 项通过；全量 `python3 -m unittest discover -s tests -f`，335 项全部通过。
- 下一步：验证报告窗口在 19 条事件时保留全部记录，形成 19/20/25 的边界组；不修改共享事件 schema，不标 S1-READY。

## 第 190 小步：报告事件窗口 19 条边界

- 新增 19 条合法事件正例，确认 recent_events 保留全部 19 条，首尾消息按黑板顺序呈现且文件快照不变。
- 定向 `python3 -m unittest tests.test_report -v`，15 项通过；全量 `python3 -m unittest discover -s tests -f`，336 项全部通过。
- 下一步：补报告在 21 条事件时仅截取最后 20 条的上界回归，完成窗口边界组；不标 S1-READY。

## 第 191 小步：报告 21 条事件窗口边界

- 将既有超窗回归参数化为 21/25 条，确认事件总数不截断、仅保留最后 20 条，并逐条检查消息顺序、首尾时间与文件快照。
- 首次全量发现重复/孤儿 register 夹具的固定日期早于实际登记时间，提前触发时间倒退；改用原登记时间并先验证黑板链有效，消除日期依赖，不改生产接口。
- 报告定向 `python3 -m unittest tests.test_report -v`，15 项通过；会话定向 `python3 -m unittest tests.test_session_check -v`，7 项通过；修正后全量 `python3 -m unittest discover -s tests -f`，336 项全部通过。
- 下一步：验证 recent_events 窗口之外的非法任务事件仍使整份报告失败，避免窗口截断掩盖历史错误；不标 S1-READY。

## 第 192 小步：报告窗口外任务事件校验

- 新增 21 条事件的正反例：首条全局 followup 合法时报告显示后续 20 条消息；首条改为引用不存在任务后，即使不在展示窗口内也拒绝整份报告。
- 两种场景均先确认黑板链有效，再验证报告结果与文件快照；拒绝时无部分 stdout、无 traceback，不修改项目状态。
- 定向 `python3 -m unittest tests.test_report -v`，16 项通过；全量 `python3 -m unittest discover -s tests -f`，337 项全部通过。
- 下一步：验证自动化 stop 状态下 report 仍可只读生成任务与黑板报告，支持故障排查和交付跟进；不标 S1-READY。

## 第 193 小步：停止自动化期间的只读报告

- 新增真实 CLI 集成回归：目标进入 doing 后执行 automation stop，任务 review 被拒绝，但 report 仍返回停止前相同的任务与黑板数据。
- 校验 doing 计数、两条生命周期事件与完整文件快照，确认报告不释放 stop、不改变停止原因，也不改写任务或黑板。
- 定向 `python3 -m unittest tests.test_report -v`，17 项通过；全量 `python3 -m unittest discover -s tests -f`，338 项全部通过。
- 下一步：验证报告遇到完整尾事件超前持久化链头的待恢复状态时拒绝，不隐式发布链头或修复事务；不标 S1-READY。

## 第 194 小步：报告拒绝待恢复尾事件

- 注入 claim 链头发布失败，真实生成完整 claim 尾事件、旧链头及 pending 任务；report 明确拒绝，无部分输出、无 traceback 且文件快照不变。
- 通过显式 claim 重试完成恢复，再确认 report 显示一项 claimed 与一条事件，黑板原文保持不变，没有重复认领事件。
- 定向 `python3 -m unittest tests.test_report -v`，18 项通过；全量 `python3 -m unittest discover -s tests -f`，339 项全部通过。
- 下一步：验证链头已发布但任务卡写入失败时，报告也拒绝任务/历史不一致，并可经显式原操作重试后恢复；不标 S1-READY。

## 第 195 小步：报告拒绝任务卡未完成提交

- 注入 claim 任务卡发布失败，确认黑板一条认领事件和链头均已提交，原 pending 卡片保留；report 因任务状态与事件不一致而拒绝，无部分输出或自动修复。
- 显式重试 claim 后报告恢复，显示一项 claimed 与一条事件；黑板和链头原文不变，恢复前后报告检查均不写项目文件。
- 定向 `python3 -m unittest tests.test_report -v`，19 项通过；全量 `python3 -m unittest discover -s tests -f`，340 项全部通过。
- 下一步：补充 report 使用示例，说明 JSON 输出、只读行为及故障后的显式原操作重试边界，便于自动化调用方接入；不标 S1-READY。

## 第 196 小步：报告接入示例与恢复说明

- 新增 [REPORT.md](REPORT.md)，说明 JSON 字段、全历史校验与最近 20 条展示、退出码、停止期间只读行为，以及两种 claim 提交中断的显式重试方式。
- 提供仅在命令成功后解析 JSON 的标准库 Python 调用示例；实际提取文档代码，在项目内临时目录验证正常返回与损坏链头报错，两条路径均保持文件快照不变。
- 示例验证通过；全量 `python3 -m unittest discover -s tests -f`，340 项全部通过。
- 下一步：推进 SPEC 中顶层 check 的只读聚合，先抽取既有会话/register 一致性校验供单锁入口复用，不改共享 schema；不标 S1-READY。

## 第 197 小步：会话与登记事件纯快照校验

- 抽取 `validate_session_event_consistency(sessions, events)`，只比较已通过 schema 校验的内存快照；`session check` 在原只读项目锁内加载后调用，保留返回值、拒绝原因与冻结格式。
- 新增持锁调用正反例：一致快照通过，目标字段不符时拒绝；断言无文件打开、无重复加锁、两种输入及事件均不被修改，供后续聚合检查复用。
- 定向 `python3 -m unittest tests.test_session_check -v`，8 项通过；全量 `python3 -m unittest discover -s tests -f`，341 项全部通过。
- 下一步：实现同一项目锁内聚合会话、任务与黑板校验的内部函数，为顶层 check CLI 准备入口，不新增共享字段；不标 S1-READY。

## 第 198 小步：同锁聚合项目快照校验

- 新增内部 `check_project_snapshot(root)`，在一个只读项目锁内加载会话和任务，共用一次黑板读取，复用现有一致性校验并返回三类数量；顶层 check CLI、依赖及入口文件检查尚待接入。
- 新增四项正反例，覆盖空项目、停止状态、无会话登记的合法任务事件，以及会话记录/任务状态/链头损坏拒绝；锁与读取拦截确认无嵌套锁、读取都在锁内，文件快照保持不变。
- 定向 `python3 -m unittest tests.test_project_check -v`，4 项通过；全量 `python3 -m unittest discover -s tests -f`，345 项全部通过。
- 下一步：为聚合快照补任务依赖引用存在性校验及正反例，保留 pending 任务可依赖未完成任务的语义；不标 S1-READY。

## 第 199 小步：聚合检查的依赖引用存在性

- 聚合检查直接复用已加载任务快照验证 deps 引用，缺失时给出来源任务与依赖 ID；不新增读取、锁或共享字段。
- 新增正反例覆盖缺失引用拒绝、显式补齐依赖后通过，以及 pending 任务依赖 pending/claimed/doing 任务时静态检查通过、认领仍受依赖未完成门约束；检查与拒绝认领均保持文件快照不变。
- 定向 `python3 -m unittest tests.test_project_check -v`，6 项通过；全量 `python3 -m unittest discover -s tests -f`，347 项全部通过。
- 下一步：聚合检查补 AGENTS.md/CLAUDE.md 对 .agent/spec.md 的入口引用验证，复用安全读取并覆盖拒绝路径零写入；顶层 check CLI 后续接入，不标 S1-READY。

## 第 200 小步：入口文件安全读取与规范引用

- 新增持锁入口校验，使用既有目录句柄安全读取器读取 AGENTS.md/CLAUDE.md，要求为实际普通文件并包含 .agent/spec.md 引用；聚合检查复用该校验，不改共享字段。
- 新增自定义中文入口正例，以及缺引用、空内容、非法 UTF-8、缺文件、目录、符号链接和 FIFO 反例；验证拒绝不修复文件，原有内容与特殊路径类型均保留。
- 定向 `python3 -m unittest tests.test_project_check -v`，9 项通过；全量 `python3 -m unittest discover -s tests -f`，350 项全部通过。
- 下一步：校验被引用的 .agent/spec.md 本身可安全读取，补缺失及特殊文件类型反例；顶层 check CLI 后续接入，不标 S1-READY。

## 第 201 小步：被引用规范文件安全读取

- 入口检查现在同时验证 .agent/spec.md 为实际普通文件，并在原项目锁内通过既有安全读取器读取 UTF-8 正文；目标不存在或不可安全读取时明确拒绝，不改共享格式。
- 新增自定义中文规范正文保留与非法 UTF-8 正反例；将既有缺文件/目录/符号链接/FIFO 拒绝矩阵扩展到规范文件，确认内容和路径类型均不被修复或替换。
- 定向 `python3 -m unittest tests.test_project_check -v`，10 项通过；全量 `python3 -m unittest discover -s tests -f`，351 项全部通过。
- 下一步：接入顶层 check CLI，调用现有聚合函数，以真实命令验证成功/失败退出及拒绝时无 stdout，供自动化流程使用；不标 S1-READY。

## 第 202 小步：顶层 check CLI

- 新增顶层 `check` 命令，复用同锁聚合函数检查会话、任务、依赖引用、事件与入口文件，成功输出快照中的三类数量，校验错误退出 1 并只写 stderr。
- 新增 CLI 正反例覆盖空项目、停止状态、未初始化目录、缺入口与缺依赖；既有会话/任务/链头损坏矩阵也改为同时检查真实命令，无成功 stdout/traceback，不创建布局或修复文件。
- 定向 `python3 -m unittest tests.test_project_check -v`，13 项通过；全量 `python3 -m unittest discover -s tests -f`，354 项全部通过。
- 下一步：为顶层 check 补 `--json` 输出供自动化消费，保持失败关闭与零写入，不改变既有文本输出；不标 S1-READY。

## 第 203 小步：顶层 check JSON 输出

- 新增 `check --json`，成功时直接输出已校验快照的 session_count/task_count/blackboard_event_count 整数计数；默认文本输出保持原样，校验失败仍退出 1、stderr 说明原因、stdout 为空。
- 新增空项目与停止状态 JSON 正例；缺入口、缺依赖、未初始化目录及会话/任务/链头损坏反例同时覆盖 JSON 模式，确认无部分输出或文件写入。
- 定向 `python3 -m unittest tests.test_project_check -v`，14 项通过；全量 `python3 -m unittest discover -s tests -f`，355 项全部通过。
- 下一步：补顶层 check 的调用示例、退出码与校验范围说明，帮助自动化交付门消费 JSON 结果；不标 S1-READY。

## 第 204 小步：顶层 check 自动化接入说明

- 新增 [CHECK.md](CHECK.md)，说明文本/JSON 调用、计数字段、退出码、现有校验范围、停止期间只读及恢复边界；与 REPORT.md 互相链接，明确两次命令分别取得快照。
- 提供仅在命令成功后解析 JSON 的标准库 Python 示例；实际提取文档代码，在项目内临时目录验证空项目与停止状态成功、损坏链头拒绝及参数错误退出 2，所有路径文件快照均不变。
- 示例验证通过；全量 `python3 -m unittest discover -s tests -f`，355 项全部通过。
- 下一步：检查自依赖与循环依赖导致无人值守队列阻塞的边界，补聚合校验与回归，不改共享 schema；不标 S1-READY。

## 第 205 小步：聚合检查的依赖环校验

- 先复现自依赖、双任务环、三任务环及独立分支环被错误接受，再新增纯快照依赖校验，使用非递归遍历拒绝环并报告具体路径；保留缺依赖错误及合法未完成依赖语义，同步更新 CHECK.md。
- 新增共享依赖的合法图正例与四类环反例，覆盖文本/JSON CLI、错误无 stdout/traceback 及文件快照不变。
- 定向 `python3 -m unittest tests.test_project_check -v`，16 项通过；首次全量与 `test_normal_marker_loads` 单项复验均在控制标记元数据稳定性校验处报错，原因未定；随后全量 `python3 -m unittest discover -s tests -f` 重跑，357 项全部通过。
- 下一步：定位正常控制标记读取的元数据稳定性间歇失败，在保持安全读取失败关闭的前提下补确定性回归；不标 S1-READY。

## 第 206 小步：控制标记读取夹具与 ctime 漂移回归

- 项目内对照探测捕获直接 write_text 写入的控制标记在 lstat/fstat 间 st_ctime_ns 变化：150 次读取中 18 次失败；使用既有 atomic_write 的对照 150 次均通过，底层元数据变动来源尚未确定。
- 控制标记测试夹具改用正式原子写入器；新增确定性反例，仅在打开后或读取后注入 1ns ctime 漂移，确认继续失败关闭、关闭文件描述符并保留原文件，生产读取器的全部比对保持有效。
- 定向 `python3 -m unittest tests.test_control_races -v`，6 项通过；修正后的正常读取用例连续 150 次通过；全量 `python3 -m unittest discover -s tests -f`，358 项全部通过。
- 下一步：核对授权策略正常读取用例的同类直接写入夹具，确认持久化夹具与原地修改拒绝回归兼容；不标 S1-READY。

## 第 207 小步：授权策略读取夹具与规则替换回归

- 授权策略基础夹具、等长修改/恢复 mtime 反例的初始策略及打开前修改矩阵的准备值改用既有 atomic_write；注入函数中的原地写入和 mtime 恢复逻辑保留，继续检验真实修改被拒绝。
- 正常读取增加原文不变断言；新增持久化替换策略正反例，确认评估采用当前规则，匹配时 accept、不匹配时 reject，读取不改写策略。
- 定向 `python3 -m unittest tests.test_authorization_races -v`，20 项通过；正常读取用例连续 150 次通过；全量 `python3 -m unittest discover -s tests -f`，359 项全部通过。
- 下一步：为依赖环校验补超长链及链尾回路回归，验证非递归实现和只读性；不标 S1-READY。

## 第 208 小步：超长依赖链与链尾回路回归

- 新增超过当前解释器递归上限的完整任务快照正反例：无环长链通过，末节点指回前一节点时明确拒绝，诊断只包含实际环路径。
- 每张构造任务卡先通过既有 schema 校验；拦截文件打开和项目锁，确认校验只使用内存快照，正反路径均不修改输入或项目文件。
- 定向 `python3 -m unittest tests.test_project_check -v`，17 项通过；全量 `python3 -m unittest discover -s tests -f`，360 项全部通过。
- 下一步：核对聚合 check 对已认领任务的依赖完成状态是否与认领门一致，并补正反例；不标 S1-READY。

## 第 209 小步：聚合检查复核依赖完成门

- 复现聚合 check 接受已 claimed 任务仍依赖 pending 任务的错误状态；`validate_task_dependencies` 现在保留 pending 引用未完成依赖语义，同时要求 claimed/doing/review/blocked/done 卡片的所有依赖为 done。
- 正例完成依赖任务后，原 claimed 子任务与黑板历史检查通过；反例覆盖所有五种非 pending 当前状态及六种依赖状态，文本/JSON CLI 明确拒绝，输入与项目文件保持不变；同步 CHECK.md。
- 定向 `python3 -m unittest tests.test_project_check -v`，19 项通过；全量 `python3 -m unittest discover -s tests -f`，362 项全部通过。
- 下一步：完成 SPEC 的 check 深化，新增 acceptance predicate 证据规范检查命令与成功/失败 CLI 测试，区分已记录证据检查和独立审查；不标 S1-READY。

## 第 210 小步：任务 acceptance evidence 预检

- 新增 `task evidence-check`，在只读项目锁内校验任务及黑板快照，并用候选 S1 evidence 检查持久化 acceptance predicates；只读比对，不运行 cmd、不修改 task/status/evidence 或黑板。
- 正例覆盖多谓词按 cmd 无序匹配、非零 expect_exit 与输出约束，且断言不会触发验收命令；停止状态下仍成功。反例覆盖缺失/重复/非法 evidence、退出码或输出不符、重复 JSON 键/坏 JSON、坏任务 ID/不存在任务、损坏黑板及未初始化目录，均检查无 stdout/无写入。
- 文档 CHECK.md 记录用途、调用方式、失败边界与非独立审查语义；定向 `python3 -m unittest tests.test_evidence_check -v`，4 项通过；全量 `python3 -m unittest discover -s tests -f`，366 项全部通过。
- 下一步：为 acceptance evidence 预检增加 `--json` 机器可读成功输出，保持拒绝时无部分输出；不标 S1-READY。

## 第 211 小步：证据预检 JSON 输出

- 新增 `task evidence-check --json`，成功输出 task_id 字符串与 command_count 整数；保留默认文本输出，校验失败仍非零退出、只向 stderr 输出原因，不修改任务、证据或黑板。
- 新增停止状态下 JSON 正例，验证无序证据匹配、计数类型、review 状态保留且不执行验收命令；既有非法证据、坏 ID、缺失任务、损坏链头及未初始化目录反例同时覆盖 JSON 模式，确认无部分输出与写入；同步 CHECK.md。
- 定向 `python3 -m unittest tests.test_evidence_check -v`，5 项通过；全量 `python3 -m unittest discover -s tests -f`，367 项全部通过。
- 下一步：验证证据预检使用同一项目锁内的任务及黑板快照，补快照读取与证据校验期间持锁的回归；不标 S1-READY。

## 第 212 小步：证据预检的跨进程锁验证

- 新增 POSIX 非阻塞 flock 竞争回归，在任务快照读取、黑板读取和候选证据校验阶段分别启动独立进程，确认竞争进程均无法获得项目锁；断言预检仅获取一次只读锁并读取一次任务快照及黑板。
- 正确与不满足谓词的证据分别覆盖成功及异常退出，返回后竞争进程均能获得锁；证据输入和项目文件快照保持不变，生产接口未改动。
- 定向 `python3 -m unittest tests.test_evidence_check -v`，6 项通过；全量 `python3 -m unittest discover -s tests -f`，368 项全部通过。
- 下一步：补候选证据预检、显式 done 与聚合 check 的完整 CLI 闭环回归，验证预检成功后仍由完成门持久化证据；不标 S1-READY。

## 第 213 小步：预检到完成的 CLI 闭环

- 新增 review 任务的 `evidence-check --json` → `task done` → `check --json` 集成回归：预检保持 review 且不保存证据，显式 done 后持久化原候选证据，聚合检查返回一张任务卡与四条事件。
- 预检成功后，再提交错误证据或使用非 owner 会话仍被完成门拒绝，无部分 stdout/traceback 且文件快照不变；成功完成仅修改任务卡、黑板和链头，旧事件完整保留，验收命令不被隐式执行。
- 定向 `python3 -m unittest tests.test_evidence_check -v`，7 项通过；全量 `python3 -m unittest discover -s tests -f`，369 项全部通过。
- 下一步：验证预检通过后验收谓词或任务状态变化时，done 仍基于当前任务重新校验，避免调用方复用过期预检结果；不标 S1-READY。

## 第 214 小步：预检后任务条件变化回归

- 新增预检成功后分别修改持久化 acceptance 的 cmd、expect_exit、expect_contains 的反例，卡片 schema 仍合法；done 按最新谓词拒绝旧候选证据，无部分输出或文件写入。
- 新增真实 CLI 打回回归：预检后的 review 任务转为 doing 时，done 仍因当前状态拒绝；重新提交 review 并预检后可完成，聚合检查通过且保留六条生命周期事件，验收命令不被隐式执行。
- 定向 `python3 -m unittest tests.test_evidence_check -v`，9 项通过；全量 `python3 -m unittest discover -s tests -f`，371 项全部通过。
- 下一步：推进 SPEC 中的 doctor 自检，先检查项目锁与安全读取所需平台能力，覆盖可用和缺失能力的正反例，帮助无人值守流程定位环境故障；不标 S1-READY。

## 第 215 小步：doctor 平台能力自检

- 新增 `doctor`，无文件与项目锁副作用地检查安全打开标志、dir_fd 支持及当前平台 flock/msvcrt 锁接口和必需常量；缺少能力时列明先决条件、退出 1 且 stdout 为空。
- 新增成功模拟 POSIX/Windows 后端，以及缺失 flag、dir_fd、模块、锁函数、Windows 锁常量的反例；拦截确认不访问项目或获取锁，原生 CLI 可在未初始化目录成功且不创建布局。同步 CHECK.md。
- 定向 `python3 -m unittest tests.test_doctor -v`，6 项通过；全量 `python3 -m unittest discover -s tests -f`，377 项全部通过。
- 下一步：为 doctor 增加 `--json` 机器可读平台能力结果，保持缺失能力时无部分输出；不标 S1-READY。

## 第 216 小步：doctor JSON 输出

- 新增 `doctor --json`，仅在平台先决条件全部满足后输出 platform 字符串与 prerequisites_available 布尔值；默认文本输出及缺失能力时退出 1、stderr 诊断、stdout 为空的行为保持。
- 新增 POSIX/Windows 后端模拟的 JSON 正例，全部缺失能力矩阵同时覆盖文本/JSON 拒绝；原生 CLI 两种模式均可在未初始化目录运行且不创建文件，拦截确认不访问项目或获取锁；同步 CHECK.md。
- 定向 `python3 -m unittest tests.test_doctor -v`，7 项通过；全量 `python3 -m unittest discover -s tests -f`，378 项全部通过。
- 下一步：验证 doctor→check 两级验证门的 CLI 集成，覆盖平台自检成功而项目未初始化或元数据损坏时的拒绝路径；不标 S1-READY。

## 第 217 小步：doctor 与 check 验证门集成

- 新增原生 POSIX CLI 集成回归：doctor 成功后，未初始化项目仍由 check 拒绝；显式 init 后检查通过，再分别注入会话表损坏、链头错误及入口缺引用，check 均明确拒绝。
- 各次诊断与检查都比较文件及目录快照，确认缺失/损坏状态保留到显式初始化或修复，修复后检查恢复；生产接口未改动。
- 定向 `python3 -m unittest tests.test_doctor -v`，8 项通过；前次全量会话失效未能取回结果，补跑 `python3 -m unittest discover -s tests -f`，379 项全部通过，[本地日志](.unittest-last.log) 记录 exit_code=0。
- 下一步：验证多项平台能力同时缺失时 doctor 一次报告完整缺失项，便于无人值守环境诊断与修复；不标 S1-READY。

## 第 218 小步：doctor 多项能力缺失与恢复回归

- 新增 POSIX/Windows 组合反例，同时移除安全打开标志、dir_fd 支持及锁后端模块或函数/常量；文本与 JSON 模式均一次完整列出缺失项，退出 1 且 stdout 为空。
- 恢复全部能力后再次检查成功；复用既有拦截确认不访问项目、不获取锁、不调用锁后端，生产接口未改动。
- 定向 `python3 -m unittest discover -s tests -p test_doctor.py -v`，9 项全部通过；此前全量被新输入中断，未计为通过，本轮已补齐 `python3 -m unittest discover -s tests -f`，380 项全部通过。
- [本地日志](.unittest-last.log) 保存完整结束结果及 exit_code=0，本轮未重复修改已完成实现。
- 下一步：核对 doctor 对 POSIX 锁常量 LOCK_EX/LOCK_UN 的检查是否与实际项目锁一致，并补缺失能力正反例；不标 S1-READY。

## 第 219 小步：doctor POSIX 锁常量校验

- doctor 现同时检查 POSIX fcntl.LOCK_EX/LOCK_UN 与 Windows msvcrt LK_LOCK/LK_UNLCK；补充模拟后端常量正反例后定向 `python3 -m unittest discover -s tests -p test_doctor.py -v`，9 项全部通过。
- 全量 `python3 -m unittest discover -s tests -f`，380 项全部通过，[本地日志](.unittest-last.log) exit_code=0。
- 下一步：为 doctor 文档示例补机器可读输出及缺失项诊断，保持命令无项目副作用；不标 S1-READY。

## 第 220 小步：doctor JSON 调用与诊断示例

- CHECK.md 补齐 POSIX/Windows 必需锁常量、doctor --json 命令及成功输出、同时缺失两个常量时的 stderr 示例；提供先判断退出码再解析 JSON 的标准库 Python 函数。
- 实际提取文档函数，在项目内临时目录运行真实 CLI，覆盖成功与子进程中移除 LOCK_EX/LOCK_UN 后的拒绝；确认 RuntimeError 保留完整诊断、失败 stdout 为空且文件与目录快照不变，同时补齐第 219 小步归档标题。
- 示例正反路径验证通过；全量 `python3 -m unittest discover -s tests -f`，380 项全部通过，[本地日志](.unittest-last.log) 保存 exit_code=0。
- 下一步：核对 doctor 对数值型安全打开标志和锁常量的类型验证，补属性存在但不可用的反例；不标 S1-READY。

## 第 221 小步：doctor 平台数值常量类型校验

- 先复现 O_NOFOLLOW=None 仍被 doctor 接受，再将安全打开标志与 POSIX/Windows 锁常量改为整数类型校验，拒绝布尔值并保留整数枚举及合法 LK_UNLCK=0；同步 CHECK.md，不改共享格式。
- 新增两平台多属性的六类无效值反例，覆盖文本/JSON 非零退出、stdout 为空及无项目访问/加锁；恢复常量后成功，整数枚举与零值正例均通过。
- 定向 `python3 -m unittest tests.test_doctor -v`，11 项通过；全量 `python3 -m unittest discover -s tests -f`，382 项全部通过，[本地日志](.unittest-last.log) 保存 exit_code=0。
- 下一步：核对 os.supports_dir_fd 属性异常时 doctor 是否仍返回明确诊断，补缺失、空值与非法类型回归，避免无人值守流程遭遇 traceback；不标 S1-READY。

## 第 222 小步：doctor supports_dir_fd 异常能力表

- 先复现 supports_dir_fd=None 导致 TypeError，再将能力查询包裹为失败关闭：属性缺失、None、False、数字、字符串、列表、元组、字典、对象等均诊断为 `os.open(dir_fd)` 不可用，正常 set/frozenset 保留成员识别。
- 复用文本/JSON 和 POSIX/Windows 模拟，确认所有异常值无 traceback、stdout 为空、不访问项目或锁；恢复能力后成功，CHECK.md 同步说明。
- 定向 `python3 -m unittest tests.test_doctor -v`，13 项通过；全量 `python3 -m unittest discover -s tests -f`，384 项全部通过，[本地日志](.unittest-last.log) exit_code=0。
- 下一步：核对 doctor 对 os.open 本身不可调用或被错误对象替换时的诊断，补接口类型与 side-effect 回归；不标 S1-READY。

## 第 223 小步：doctor 检查 os.open 可调用性

- 先复现 os.open=None 且能力表包含该值时自检错误成功；现在安全取得接口并先检查可调用性，缺失或无效接口统一报告 `os.open(dir_fd)` 不可用，跳过能力表查询；同步 CHECK.md。
- 新增两平台八类不可调用值及属性缺失反例，能力表即使声称支持也拒绝；查询陷阱确认不会触发能力表副作用。测试拦截器保留无效接口原值，恢复接口后的正例通过，文本/JSON 路径均无项目访问或加锁。
- 定向 `python3 -m unittest tests.test_doctor -v`，14 项通过；全量 `python3 -m unittest discover -s tests -f`，385 项全部通过，[本地日志](.unittest-last.log) exit_code=0。
- 下一步：核对直接调用 check 时 POSIX 锁后端缺失或不可用的错误封装及文件描述符释放，与 doctor 的明确诊断保持一致；不标 S1-READY。

## 契约疑问

- 新增：auth 冻结字段没有可信触发记录引用；尚未约定如何将真实 trigger_kind 与 rule_id 绑定、验证事件来源。当前只验证预写规则引用，不自行添加跨轨事件身份字段；这不阻塞已裁决的领域与 sessions 实现。

- 更新：以下为历史疑问；DECISIONS.md #1–7 已裁决验收/evidence、哈希链、G-目标与层级、auth、扩展领域、sessions 和事件类型，
  后续按裁决逐项实现，不再将这些条目视为阻塞；独立审查权限及 stop/release 身份鉴别仍未完全约定。

- `sessions.json` 结构尚未在契约中定义；本轮延续已有空对象约定，未改 CONTRACT.md。
- AUTOMATION.md 要求的 trigger/assess/deliver/followup 黑板事件未包含于 CONTRACT.md 事件枚举；
  授权规则与票据 schema 也未定义，需主会话协调接口后再接入持久化。本地授权配置 schema 尚未成为共享契约；
  `off` 模式可信显式指令的调用方身份/传递机制也未在契约定义。任务卡当前 schema 没有授权依据字段，
  自动票据的字段/状态与通用任务卡的关系需确认后扩展。claim 已按依赖 ID 读取任务卡；
  create 时是否必须立即验证父任务存在性尚未约定。
- 独立审查员对 review 打回/验收的会话权限未规定；目前 reject 沿用已有 owner 状态操作权限，
  需主会话明确审查员角色与授权后接入独立审查。
- AUTOMATION.md 新增 P0 pause/resume、紧急 stop/release、例外登记、correct 辅助和 playbook 要求；
  CONTRACT.md/SPEC.md 未定义这些命令的状态字段、权限及事件接口，需按主会话拆分与共享 schema 推进。
- 当前 stop/release 无 caller 身份认证，release 可由任意本地 CLI 调用；需定义批准人/权限及紧急停止授权来源。
- 例外记录的共享字段名、存储路径和到期边界未规定；本轨暂用 reason/approved_by/expires_on，
  到期日按 UTC 当天有效。register/check 已本地持久化，但尚未纳入共享接口，且不会豁免任何校验。

## 第 35 小步：claim/start 测试迁移 S1

- 将 claim 与 start CLI 测试创建的任务卡改用 `--acceptance-predicate`；依赖完成场景也改用冻结的 cmd/exit/output_tail evidence。
- 全量测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：迁移 review/pause/reject CLI 测试及 task schema 单测；随后关闭旧字符串验收写入口，继续遵循 DECISIONS.md。


## 第 36 小步：review 测试迁移 S1

- 将 review 生命周期测试创建的任务卡改用 `--acceptance-predicate`；构造 done 状态的拒绝用例同步采用 cmd/exit/output_tail evidence。
- 全量测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：迁移 pause/reject 测试与 task schema 单测，再关闭旧字符串 acceptance 写入口；保持兼容迁移前不标 S1-READY。


## 第 37 小步：pause 测试迁移 S1

- 将 pause/resume 生命周期测试任务卡改用 `--acceptance-predicate`，并把暂停前保留的 evidence 改为冻结的 cmd/exit/output_tail 格式。
- 全量测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：迁移 reject 测试及 task schema 单测，再关闭旧字符串 acceptance 写入口；兼容迁移完成前不标 S1-READY。


## 第 38 小步：reject 测试迁移 S1

- 将 reject 生命周期测试任务卡改用 `--acceptance-predicate`；构造 done 状态的拒绝用例同步采用冻结的 cmd/exit/output_tail evidence。
- 全量测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：迁移 task schema 单测，使有效卡与 done evidence 统一采用 S1 格式，然后评估关闭旧字符串 acceptance 写入口。


## 第 39 小步：task schema 单测迁移 S1

- task schema 有效卡及 done evidence 单测统一改用 S1 predicate 与 cmd/exit/output_tail；失败 evidence 加入 expect_contains 条件，验证输出不匹配会拒绝。
- 全量测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：盘点旧字符串 acceptance 的生产写入口与测试依赖；移除旧写入口并保留迁移前可读性的处理需符合 DECISIONS.md，完成后再扩展 S1 其余字段。


## 第 40 小步：block/resume 测试迁移 S1

- 将 block/resume 生命周期测试创建的卡片改为 `--acceptance-predicate`，移除该套测试中最后一个旧字符串 acceptance 创建用例。
- 全量测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：迁移 automation stop 测试中的旧 acceptance 创建/evidence fixture；然后移除 CLI 旧字符串写入口并测试明确拒绝。


## 第 41 小步：stop 测试迁移 S1

- automation stop 测试所用任务卡改用 `--acceptance-predicate`，stop 状态下拒绝 done 的请求也提供 S1 cmd/exit/output_tail evidence。
- 全量测试：`python3 -m unittest discover -s tests`，121 项全部通过。
- 下一步：移除 CLI 对旧 `--acceptance` 字符串格式的创建入口并添加拒绝测试；检查剩余测试是否还依赖旧格式，再评估 schema 兼容读取。


## 第 42 小步：关闭旧 acceptance CLI 写入口

- task create 仅接受必填的 `--acceptance-predicate` JSON，移除旧字符串 `--acceptance` 参数及其 fallback 写入分支。
- 新增 CLI 回归覆盖旧参数单独使用及与谓词混用的两种顺序；都在解析阶段失败，并比较项目文件快照确认无写入。
- 全量测试：`python3 -m unittest discover -s tests`，122 项全部通过。
- 下一步：检查 schema 是否仍接受历史字符串卡片；确认无实际兼容需求后拒绝旧格式并补只读校验回归，保持失败不改数据。


## 第 43 小步：任务 schema 统一 S1 验收格式

- 移除 task schema 的旧字符串 acceptance 与旧 done evidence 兼容分支，所有任务卡均通过 S1 谓词校验，done 按 cmd 验证 evidence。
- 新增两项回归：所有状态下拒绝旧字符串及混合 acceptance 且不修改输入；读取历史卡失败时保持原文件字节不变。旧格式卡需显式迁移，不自动改写。
- 全量测试：`python3 -m unittest discover -s tests`，124 项全部通过；本轮完成上轮中断后未记录的验证。
- 下一步：按 DECISIONS.md #3 接入 G-主目标 level=0 及分层 parent 校验与正反例；其余 S1 裁决尚未全部接入，不标 S1-READY。


## 第 44 小步：G-主目标创建与读取

- 按 DECISIONS.md #3，task create 支持 level=0；该层 ID 必须为 G-四位 ASCII 数字，owner 必须为主会话，parent 必须为 null，卡片仍写入 tasks/ 同目录并使用 S1 验收谓词。
- 新增三项测试覆盖主目标创建/读取不改数据、非法 ID/层级/owner/parent 拒绝及 CLI 失败零写入。
- 全量测试：`python3 -m unittest discover -s tests`，127 项全部通过；修正新增 CLI 用例误改参数名的索引后全绿。
- 下一步：接入 level=1 的 G-parent 与 level=2 的 T-parent 必填校验并迁移测试 fixture；本轮未扩展 G 卡的 claim/状态转移命令，不标 S1-READY。


## 第 45 小步：一级任务 G-parent 必填校验

- 按 DECISIONS.md #3，level=1 的 parent 必须为 G-四位 ASCII 数字；拒绝 null、T-parent、类型错误、非标准编号与路径输入，不修改原卡。
- 迁移一级卡各状态正例到 G-parent；新增 schema 与 CLI 正反例，验证创建失败时项目文件快照不变。
- 全量测试：`python3 -m unittest discover -s tests`，129 项全部通过。
- 下一步：迁移二级任务 fixture 后收紧 level=2 的 T-parent 必填校验；本轮仅校验一级 parent 格式，尚不验证父卡存在或层级，不标 S1-READY。


## 第 46 小步：二级任务 T-parent 必填校验

- level=2 的 parent 必须为 T-四位 ASCII 数字；拒绝 null、G-parent、错误类型及非标准编号，二级生命周期和 stop 测试 fixture 同步补齐 parent。
- 新增 schema 与 CLI 反例验证错误 parent 拒绝且不改输入/项目文件；已有完整生命周期继续覆盖合法 T-parent。
- 全量测试：`python3 -m unittest discover -s tests`，131 项全部通过。
- 下一步：检查 parent 对应卡片的实际层级及存在性约束，按共享规范推进完整层级关系校验；G 卡状态命令与 auth 等 S1 裁决仍待接入，不标 S1-READY。


## 第 47 小步：task check 层级关系校验

- 新增只读 `task check`：读取 tasks/ 全部 JSON 并验证 schema、文件名一致性，要求每个非主目标卡的 parent 存在且实际 level 比子卡小 1。
- 新增四项 CLI 测试覆盖完整三级关系、缺失父卡、错误父层级/自引用、父卡 schema 损坏；检查前后文件快照一致。
- 全量测试：`python3 -m unittest discover -s tests`，135 项全部通过。
- 范围：创建时仍允许先建子卡，层级完整性由 task check 检查；检查尚无并发一致快照保证，也不是包含 sessions/黑板/入口文件的全量 check。
- 下一步：使层级检查在项目锁内读取一致快照并覆盖并发修改；继续推进 G 卡状态命令和 auth 等 S1 裁决，不标 S1-READY。


## 第 48 小步：层级检查与任务写入互斥

- task check 在项目锁内枚举、读取与验证全部任务卡，和遵守同一锁的任务写入互斥；停止状态仍允许检查。
- 新增两项测试：POSIX 子进程 writer 在逐卡读取期间无法获取锁、检查完成后获锁；失败检查释放锁后可修复并在 stopped 状态检查通过。
- 全量测试：`python3 -m unittest discover -s tests`，137 项全部通过。
- 边界：一致性依赖写入者遵守项目锁；外部直接改文件不受互斥保护，跨进程管道竞态测试在 Windows 跳过。
- 下一步：补 task check 对任务目录异常及锁获取失败的拒绝与零业务写入测试，随后推进 G 卡状态命令及 auth 裁决；不标 S1-READY。


## 第 49 小步：task check 异常目录与锁失败边界

- 新增三项回归：任务目录缺失/普通文件/符号链接拒绝；注入锁获取失败时不读取卡片；POSIX CLI 拒绝符号链接锁。
- 上述失败均比较项目文件字节快照，确认任务卡与其他文件不被改写；已有完整层级正例继续通过。
- 全量测试：`python3 -m unittest discover -s tests`，140 项全部通过。
- 下一步：按 DECISIONS.md #3 扩展 G 卡 claim/状态转移的 ID 校验与生命周期测试；auth 等其余 S1 裁决尚待接入，不标 S1-READY。


## 第 50 小步：G 主目标生命周期

- claim 与共享状态转移入口接受 G-四位 ASCII 数字 ID；读取卡片后沿用 schema、owner、源状态、stop 与 S1 evidence 门。
- 新增三项 CLI 测试覆盖主目标 claim/start/pause/resume/review/reject/done 全流程及 task check、错误 owner/重复转移/失败 evidence 不改卡片、非法与缺失 G ID 拒绝。
- 全量测试：`python3 -m unittest discover -s tests`，143 项全部通过。
- 下一步：接入 DECISIONS.md #4 auth 字段的纯校验与正反例，随后迁移创建入口和任务 fixture；本轮不改变依赖 ID 的 T-格式，不标 S1-READY。


## 第 51 小步：auth 授权依据结构校验器

- 新增纯函数 validate_task_auth，按 DECISIONS.md #4 验证精确字段 mode/rule_id/approved_by、三种模式及字符串类型，不修改输入或执行操作。
- 新增三项正反例测试覆盖全部模式、字段缺失/多余、非对象、错误类型与非法模式。
- 全量测试：`python3 -m unittest discover -s tests`，146 项全部通过。
- 范围：仅校验元数据结构，字符串允许为空；不将 approved_by 当作身份认证，也未实现不可逆操作的人类批准验证，尚未接入任务 schema/创建入口。
- 下一步：把 auth 校验接入任务 schema 与 CLI 创建入口并迁移 fixture；真人标识与不可逆操作分类须由可信调用方提供，不自创身份认证协议，不标 S1-READY。


## 第 52 小步：auth 接入任务卡与创建入口

- auth 纳入任务卡必填字段并调用结构校验器；task create 必须提供 --auth JSON，重复 JSON 键拒绝，生命周期与层级检查均验证持久化 auth。
- 迁移现有任务 fixture 到显式授权依据；创建正例断言 auth 持久化，新增 CLI 反例覆盖缺失、非对象、缺字段、重复键、非法模式及批准人类型，拒绝时文件快照不变。
- 全量测试：`python3 -m unittest discover -s tests`，147 项全部通过。
- 限制：auth 仍是调用方提供的元数据，不替代 assess 授权评估或真人身份验证；历史缺 auth 卡片拒绝且不自动迁移。
- 下一步：接入执行入口的 observe 模式禁执行门并覆盖零业务写入；可信批准人验证与不可逆操作分类仍需调用方协议，不标 S1-READY。


## 第 53 小步：observe 任务执行拒绝门

- claim 及共享状态转移在项目锁内检查持久化 auth；observe 卡不能 claim/start/resume/reject/review/done，仍允许 block/pause 停止已有工作。
- 新增三项 CLI 测试覆盖 T/G 卡各执行入口拒绝且文件快照不变、observe 暂停正例、off/auto 原有 owner claim/start 正例。
- 全量测试：`python3 -m unittest discover -s tests`，150 项全部通过。
- 限制：该门仅按卡片元数据拒绝 observe，不表示 off/auto 已获得可信授权，也未接入真人批准或不可逆分类。
- 下一步：校验 auto 卡 rule_id 对预写授权规则的对应关系，确保卡片声明不能绕过规则评估；可信身份仍需调用方协议，不标 S1-READY。


## 第 54 小步：auto 任务预写规则引用校验

- 本地 authorization.json 规则支持可选 rule_id，存在时必须为非空字符串且唯一；原 trigger_kind 规则保持可用于 assess。
- auto 卡在项目锁内重新读取当前策略，要求策略模式为 auto 且卡片 rule_id 显式匹配预写规则；仅 trigger_kind 同名不能当作匹配。所有已有执行门调用此校验。
- 新增两项测试覆盖具名规则正例、重复/非法 ID、策略禁用/降为 observe/off、未知或无 ID 的规则拒绝且业务文件快照不变；更新 auto claim/start 正例。
- 全量测试：`python3 -m unittest discover -s tests`，152 项全部通过。
- 限制：仅验证规则引用及当前策略模式，尚未证明触发事件来源或匹配规则的 trigger_kind，不能视作完整可信授权。
- 下一步：补授权配置撤销后 resume/review/done 的回归及缺失/损坏策略拒绝；后续需接入可信触发事实。不标 S1-READY。


## 第 55 小步：auto 规则撤销与恢复回归

- 新增真实 CLI 生命周期回归：auto 任务已开始后撤销规则，review/resume/done 均拒绝且不改文件；仍可 pause，规则恢复后从原状态继续完成并保留授权依据及暂停/恢复记录。
- 新增缺失、损坏 JSON、非法规则结构及重复模式键策略的 auto claim 拒绝回归，确认无 stdout 成功信号、无 Traceback、无文件改写。
- 全量测试：`python3 -m unittest discover -s tests`，154 项全部通过。
- 下一步：核对可信触发事实与 rule_id 的绑定接口并记录未决契约；继续 S1 sessions/domain 等尚未接入的裁决，不把规则引用当作来源认证，不标 S1-READY。


## 第 56 小步：扩展领域登记表读取校验

- init 新增 domains.json 空扩展列表；新增 validate_domains_store/load_domains，读取后与六个内置领域合并，领域名称遵守会话命名边界；缺失登记表时只读回退内置领域。
- 新增四项测试覆盖扩展合并/去重、缺失回退、非法名称与结构、损坏 JSON/重复键/链接文件拒绝；初始化正例、重复 init 保留登记内容及路径冲突测试同步更新。
- 全量测试：`python3 -m unittest discover -s tests`，158 项全部通过。
- 范围：尚未将领域集合接入任务与会话入口；下一步将其接入 task create/task check，补未登记领域拒绝和已登记领域正例，不标 S1-READY。


## 第 57 小步：任务创建与检查领域登记门

- task create 在项目锁内验证领域属于内置或已登记扩展集合；task check 读取同一集合并逐卡验证，空任务目录也不跳过登记表格式校验。
- 新增三项 CLI 测试覆盖六个内置领域直接创建、扩展领域登记后创建/检查、撤销登记后检查拒绝，以及损坏登记表阻止内置领域创建与空目录检查；失败均不改写文件。
- 全量测试：`python3 -m unittest discover -s tests`，161 项全部通过。
- 下一步：将会话名的领域段校验接入 owner/调用会话检查，并推进 sessions 登记；本轮只约束任务 domain，不校验 domain 与 owner 的对应关系，不标 S1-READY。


## 第 58 小步：owner 与调用会话领域校验

- 新增 validate_session_domain 校验会话名称及领域登记；任务创建/检查校验 owner，claim 与共享状态转移在项目锁内重查 owner 和调用会话的领域登记。
- 新增三项测试覆盖内置/扩展会话正例及非法名称、扩展 owner 未登记拒绝/登记后执行/撤销后拒绝/恢复后继续、未知调用领域拒绝，CLI 失败均比较文件快照。
- 全量测试：`python3 -m unittest discover -s tests`，164 项全部通过。
- 范围：领域登记不代表会话身份认证，也未要求任务 domain 与 owner 领域相同。
- 下一步：按 DECISIONS.md #6 实现 sessions.json 结构校验与只读加载，随后接入 session register 的父会话/重名/目录约束，不标 S1-READY。


## 第 59 小步：sessions 结构与只读加载

- 按 DECISIONS.md #6 新增 validate_sessions_store/load_sessions_store：校验精确字段、会话名称/领域、非空元数据、父会话存在与层级关系；读取拒绝重复键、损坏结构及非普通文件。
- 新增四项测试覆盖空表/乱序完整层级正例、缺字段/错误类型、非法会话/父层级/缺父会话、损坏/缺失/链接存储拒绝；验证输入和文件不被改写。
- 全量测试：`python3 -m unittest discover -s tests`，168 项全部通过。
- 范围：registered_at/spec_hash 目前仅校验非空字符串，dir 未验证实际路径；尚无 session register 写入口。
- 下一步：接入 session register，锁内检查重名/父会话/目录并原子写入，生成注册时间与 spec 摘要；不标 S1-READY。


## 第 60 小步：session register 原子登记

- 新增 session register name --goal --dir [--parent]，项目锁内检查停止状态、领域、重名、父层级与已存在父会话；目录须为项目内已有相对路径，拒绝 ..、绝对路径和链接组件，二级目录不得复用已登记目录。
- 记录 UTC registered_at 与规范文本 UTF-8 SHA256 摘要，sessions.json 原子写入并保留其他登记记录；规范使用固定目录句柄安全读取。
- 新增四项 CLI 测试覆盖三级登记、非法输入不写入、并发重名单赢家、二级目录复用及停止状态拒绝。
- 全量测试：`python3 -m unittest discover -s tests`，172 项全部通过。
- 限制：未写 register 黑板事件；目录校验尚未固定目录句柄，spec_hash 基于读取后的规范文本，registered_at/spec_hash 的读取校验仍仅要求非空。
- 下一步：补注册元数据时间/摘要格式校验与目录隔离边界，再接入黑板 register 事件，避免跨文件一致性问题；不标 S1-READY。


## 第 61 小步：会话时间与摘要格式校验

- sessions 读取与登记校验 registered_at 为含时区、秒精度的 ISO 时间，允许 1–6 位小数秒并验证真实日历/时间；spec_hash 必须为 64 位小写 ASCII SHA256 十六进制摘要。
- 新增两项测试覆盖 UTC/时区偏移/闰日/小数秒正例，日期错误/无时区/越界时间/错误摘要拒绝；非法元数据不修改输入或存储文件。
- 全量测试：`python3 -m unittest discover -s tests`，174 项全部通过；现有 session register 生命周期继续通过。
- 下一步：收紧二级目录隔离的嵌套路径边界并补正反例；登记黑板事件与跨文件一致性仍待实现，不标 S1-READY。


## 第 62 小步：二级会话目录嵌套隔离

- 二级目录校验改为规范化 Path 后拒绝与已登记会话同目录；对其他二级会话也拒绝祖先/后代嵌套，一级/主会话的共享目录仍可作为容器。
- 新增两项测试覆盖先登记深路径后的祖先/后代/点路径别名拒绝、相似前缀兄弟目录正例，以及并发嵌套注册最多一个成功。
- 全量测试：`python3 -m unittest discover -s tests`，176 项全部通过。
- 下一步：补安全目录句柄固定以防注册时目录替换竞态，然后推进会话 register 黑板事件与 sessions/黑板一致性；不标 S1-READY。


## 第 63 小步：登记目录句柄固定与替换检查

- session register 用 O_DIRECTORY/O_NOFOLLOW 与目录相对打开逐层固定目录句柄，持有至登记写入完成；保存前逐层比对路径与句柄的设备/inode，拒绝目录替换或链接替换。不支持安全打开的平台失败关闭。
- 新增两项测试：规范读取期间将登记目录替换成普通目录或链接，验证不调用写入且 sessions 原字节不变；中途打开失败关闭此前所有目录 fd。
- 全量测试：`python3 -m unittest discover -s tests`，178 项全部通过。
- 边界：末次身份检查与写入之间仍有外部文件系统变更窗口；项目锁只约束遵守该锁的写入者，未提供对任意外部路径改名的原子保证。
- 下一步：补祖先目录替换及成功/校验失败时的 fd 释放覆盖；随后推进 register 黑板事件和跨文件一致性，不标 S1-READY。


## 第 64 小步：祖先替换与目录句柄释放回归

- 新增祖先 dev 目录替换测试：原 worker 目录仍存在于移走的祖先下，原路径也重建同名 worker，登记仍拒绝；验证不调用写入且替换后所有项目文件字节不变。
- 新增目录 fd 生命周期测试：成功检查、目录身份验证失败、上下文主体异常三条路径均释放所有已打开句柄，异常保持原类型/信息。
- 全量测试：`python3 -m unittest discover -s tests`，180 项全部通过。
- 下一步：按 DECISIONS.md #2/#7 补黑板事件/哈希链纯校验，再接入 register 留痕与跨文件一致性；末次检查后的外部改名窗口仍存在，不标 S1-READY。


## 第 65 小步：黑板事件与哈希链纯校验

- 按 DECISIONS.md #2/#7 新增 canonical JSON 事件哈希及链校验：十四种事件、会话领域、T/G 任务引用、含时区时间的实际顺序、prev_hash、事件 hash 与链头一致性；首事件使用 64 个 0。
- 新增五项测试覆盖空链、全部事件类型、Unicode 与键顺序、时区等时/逆序、重算哈希仍非法的字段、篡改/重排/截断及错误链头；校验不改输入。
- 全量测试：`python3 -m unittest discover -s tests`，185 项全部通过。
- 范围：纯函数尚未读取 JSONL 或持久化 blackboard.head；有可信链头时可发现截断，不提供对链与链头同时重写的外部认证。
- 下一步：锁内读取 JSONL 与 blackboard.head 并接入只读检查，拒绝重复键与文件类型异常；再推进 register 事件留痕及跨文件恢复，不标 S1-READY。


## 第 66 小步：持久化黑板检查

- init 新增 `.agent/blackboard.head` genesis；新增只读 `blackboard check`，项目锁内安全读取 JSONL/head、拒绝非普通文件/重复键/损坏或不完整行，并运行事件链与 head 校验。
- 新增四项 CLI 测试覆盖空链、合法链与 stopped 状态检查、损坏/重复/空/无换行记录、错误/缺失 head、缺失/目录/链接文件；失败不修复或改写任何文件。
- 全量测试：`python3 -m unittest discover -s tests`，189 项全部通过。
- 范围：黑板检查依赖项目锁约束并发写入；head 缺失时失败关闭，不自动重建；跨文件的手工同步篡改无法通过无外部可信根的本地哈希检测。
- 下一步：接入 session register 事件 append 与 head 原子更新，设计失败恢复/跨文件原子性测试；事件格式遵循 DECISIONS，不改共享契约。


## 第 67 小步：会话登记前校验黑板链

- 提取要求调用方持有项目锁的黑板读取/校验函数；blackboard check 与 session register 共用，登记会先验证完整事件 JSONL 与持久化 head，损坏/重复键/不完整记录/head 缺失或格式错误均拒绝。
- 新增两项 session register CLI 回归：无效黑板下登记失败且项目文件快照不变；已有有效历史链可登记且 JSONL/head 字节保持不变。
- 全量测试：`python3 -m unittest discover -s tests`，191 项全部通过。
- 范围：登记事件本身与 sessions.json 仍未形成原子事务；本步仅防止在已有损坏历史上继续登记，不自动修复或回滚文件。
- 下一步：实现 register 事件追加、head 更新及 sessions 写入顺序/恢复语义，加入注入写失败测试，优先保证不会发布无有效登记留痕的会话状态；若无法原子提交需显式记录恢复限制。


## 第 68 小步：会话 register 事件留痕与重放

- session register 锁内先追加并 fsync register 事件，再原子更新 head，最后原子保存 sessions；事件 msg 保存 registration 记录，沿用冻结事件字段。追加验证链与文件身份并处理短写，历史字节不重写。
- sessions 写失败后，同请求重试复用已有 register 事件及原注册时间，避免重复留痕；请求元数据不同则拒绝重放。
- 新增三项注入失败测试覆盖 append 失败无元数据改写、head 写失败不发布会话且后续失败关闭、sessions 写失败可重放；更新已有历史链正例验证前缀保留与新链头。
- 全量测试：`python3 -m unittest discover -s tests`，194 项全部通过。
- 限制：三个文件不具备单次原子提交。事件可先于 sessions 存在；head 写失败或部分 append 会留下不一致链，当前拒绝后续登记，不自动修复；不把 register 事件单独当成 sessions 已提交的证明。
- 下一步：为完整尾事件已 fsync 但 head 未更新的中断定义受限恢复，补重放请求冲突与部分写失败测试；保持损坏历史拒绝、不回滚追加日志，不标 S1-READY。


## 第 69 小步：完整登记尾事件受限恢复

- 同名 session register 重试可识别 head 恰好落后一个完整 register 尾事件：分别验证持久化前缀与整链，复核登记请求及会话 schema/目录后更新 head 并重放 sessions，不重复追加事件。
- 普通 blackboard check 保持只读严格拒绝 head 不一致；不同请求、残缺日志与篡改尾事件不触发修复。
- 新增三项测试覆盖重放请求冲突、真实短写后失败、完整尾事件被篡改；更新 head 写失败用例验证同请求重试恢复及原始登记记录保持不变。
- 全量测试：`python3 -m unittest discover -s tests`，197 项全部通过。
- 限制：不恢复多个未确认尾事件、不截断残缺日志，仍非跨文件原子事务；本地哈希链不鉴别恶意同步重写。
- 下一步：恢复更新 head 前再次 fsync 已校验日志，覆盖 fsync 故障与多尾事件拒绝，避免将未确认持久化的日志发布为 head；不标 S1-READY。


## 第 70 小步：恢复链头前同步日志

- 受限恢复更新 head 前，重新通过固定目录/文件句柄读取日志，核对普通文件身份/大小及完整事件内容与已校验链一致，再 fsync；同步失败不更新 head 或 sessions。
- 新增三项测试：初次 append fsync 失败后的重试先同步再发布 head/sessions、恢复 fsync 失败不改文件、多个未确认尾事件拒绝恢复。
- 全量测试：`python3 -m unittest discover -s tests`，200 项全部通过。
- 下一步：补恢复同步时文件替换/内容变化与 fd 清理回归；跨文件恢复仍只处理单个完整 register 尾事件，残缺日志失败关闭，不标 S1-READY。


## 第 71 小步：恢复同步替换竞态与句柄释放回归

- 新增三项测试：恢复打开日志期间替换为同内容普通文件/链接，保持 inode 不变的等长内容改写，以及同步成功/失败时文件与目录 fd 释放。
- 替换与改写均在同步/发布 head/sessions 之前拒绝，保持原元数据字节不变；断言所有捕获 fd 返回 EBADF，验证异常路径无资源泄漏。
- 全量测试：`python3 -m unittest discover -s tests`，203 项全部通过。
- 下一步：核对 append 与恢复时 `.agent` 目录路径替换的句柄身份，补目录整体替换拒绝测试；随后继续任务生命周期黑板留痕与全量 check，不标 S1-READY。


## 第 72 小步：黑板目录整体替换拒绝

- append/recovery sync 打开目录前采样 .agent 身份，打开后与 fsync 后同时比较固定句柄和当前路径；即使替换目录用硬链接保留原日志 inode，也拒绝发布 head。
- 新增两项竞态测试，分别覆盖 append/sync 在目录打开前、fsync 期间被整体替换；拒绝后不额外改写文件、不调用 head 写入，全部已打开 fd 释放。
- 全量测试：`python3 -m unittest discover -s tests`，205 项全部通过。
- 边界：fsync 时已追加的事件保留，可能需要受限恢复；末次目录检查与路径写入之间仍有外部改名窗口，非任意外部写入者下的原子保证。
- 下一步：将 head 与 sessions 的发布改为固定目录句柄下的相对替换，减少末次检查后的路径重定向；随后继续任务事件与全量 check，不标 S1-READY。


## 第 73 小步：黑板 head 固定目录句柄发布

- append 与单尾 register 恢复在已验证的 `.agent` 目录 fd 下用 `atomic_write_at` 发布 `blackboard.head`，避免目录路径替换后把 head 写到新目录；sessions.json 仍待迁移。
- 更新登记写入故障/顺序测试，保留直接黑板同步函数的只同步语义；既有原子相对写测试覆盖路径替换时写入仍指向 pinned 目录。
- 全量测试：`python3 -m unittest discover -s tests`，208 项全部通过。首次运行暴露 helper 将恢复发布混入一般同步语义及旧故障注入点失效，已调整后复跑通过。
- 下一步：将 sessions.json 发布也迁移到固定目录句柄，并覆盖路径替换时会话元数据不会重定向；随后继续任务事件与全量 check，不标 S1-READY。


## 第 74 小步：sessions 固定目录句柄发布

- `session register` 锁内固定并验证 `.agent` 目录句柄，使用 `atomic_write_at` 发布 `sessions.json`，写前后复核目录路径身份；替换目录期间的元数据发布不会重定向到新目录。
- 新增两项竞态测试，覆盖 sessions 原子替换期间目录被换走以及 head 发布后目录被替换；替换后的目录保持哨兵/原有 sessions 状态，fd 清理正常。
- 全量测试：`python3 -m unittest discover -s tests`，210 项全部通过。
- 限制：目录可能在跨文件提交阶段被外部换走，已发布到旧固定目录的事件/head/session 元数据可能需人工恢复；路径身份复核只缩小窗口，不能保证抵御任意外部并发改名。
- 下一步：检查 register 的事件/head/sessions 提交边界及重复恢复语义，再按轨职责推进任务生命周期事件与全量 check；不标 S1-READY。


## 第 75 小步：head 目录同步失败重放验证

- 注入 `blackboard.head` 原子替换后的目录 fsync 失败，验证调用报错时 sessions 未发布但 head 与事件链一致；相同 register 重试复用该登记事件，不重复追加并成功发布 sessions。
- 新增故障边界回归；定向 `python3 -m unittest tests.test_registration_writes` 15 项通过。
- 全量测试：`python3 -m unittest discover -s tests`，211 项全部通过。
- 限制：目录同步失败发生在 rename 后，文件系统可见状态已更新而调用方收到错误；当前依靠同请求重放消除不确定性，仍不构成多文件事务。
- 下一步：覆盖 sessions 替换后的目录 fsync 故障与重试可观测性，再继续任务生命周期黑板留痕及全量 check；不标 S1-READY。


## 第 76 小步：sessions 目录同步失败边界验证

- 注入 sessions 原子替换后的目录 fsync 故障，验证调用返回错误时 sessions 文件实际上已完整可见、黑板事件/head 一致；同名重试按重复登记拒绝，不会误追加事件。
- 定向 `python3 -m unittest tests.test_registration_writes` 16 项通过；全量 `python3 -m unittest discover -s tests`，212 项全部通过。
- 限制：rename 后目录 fsync 报错时提交结果已可见但调用方获失败；按契约重名拒绝，无法用相同 register 请求重放此已提交状态，调用方需先读取登记表判断结果。
- 下一步：检查任务生命周期命令与黑板事件是否闭环，优先补任务操作留痕/全量 check 缺口；不标 S1-READY。


## 第 77 小步：任务状态变更前校验黑板链

- `task claim` 与共用任务状态转移入口在写任务卡前校验黑板 JSONL、事件 schema/hash 链及持久化 head；损坏历史下失败关闭，不改变任务卡或其他项目文件。
- 新增损坏黑板 claim/start 负例与有效登记历史 claim 正例；定向 13 项测试通过。
- 全量测试：`python3 -m unittest discover -s tests`，215 项全部通过。
- 范围：本步阻止状态变更建立在损坏日志上，尚未为每个任务状态转移追加黑板事件；任务状态与事件的跨文件事务及事件重放仍待处理。
- 下一步：为 task claim 增加可恢复的黑板留痕/提交边界测试，再覆盖其余状态转换；随后补全量 check，不标 S1-READY。


## 第 78 小步：claim 黑板留痕与单事件恢复

- `task claim` 在任务卡更新前追加并发布 claim 事件；卡片写失败时，同一 owner 重试复用末尾事件，避免重复追加。head 发布失败后，重试可验证并恢复单条完整尾 claim 事件，再更新卡片。
- 新增卡片写失败重放、head 发布失败恢复及有效 register→claim 链测试；定向 `python3 -m unittest tests.test_task_claim` 9 项通过。
- 全量测试：`python3 -m unittest discover -s tests`，217 项全部通过。
- 范围：恢复只接受精确匹配当前任务和 owner 的单条完整尾 claim；多条未确认尾事件及任意损坏仍失败关闭。
- 下一步：将同样的黑板追加与卡片失败恢复用于 start 转换，覆盖事件先于卡片提交的重试语义；随后继续其他状态并补全量 check，不标 S1-READY。


## 第 79 小步：start 进展留痕与单事件恢复

- `task start` 追加 `progress`/`started` 事件后再更新任务卡；卡片写失败及 head 发布失败均可通过精确匹配的末尾事件重试，不重复追加。
- 同时修复 claim/start 在较早同任务事件后再次执行时误把历史事件当作待恢复事件的问题：仅当匹配事件位于链尾才恢复，否则追加新的有效操作事件。
- 定向 `python3 -m unittest tests.test_task_observe tests.test_task_claim tests.test_task_start` 23 项通过；全量测试 219 项通过。
- 限制：只为 claim/start 建立事件留痕；其他生命周期转换仍仅校验黑板完整性，尚未追加事件。
- 下一步：为 review、block、resume、reject、done 的状态转换补事件留痕和可恢复提交，再完善任务生命周期黑板一致性检查；不标 S1-READY。


## 第 80 小步：review 留痕与单事件恢复

- `task review` 在更新任务卡前追加 review 事件，msg 保存操作及原任务卡 canonical JSON 的 SHA-256；相同请求遇卡片写失败或单条尾事件 head 发布失败，可复用事件完成提交。
- 新增卡片失败重放、head 失败恢复/修改请求拒绝、打回后再次 review 追加新事件测试；完整 claim→start→review 链有断言。
- 定向 `python3 -m unittest tests.test_task_review` 8 项通过；全量 `python3 -m unittest discover -s tests`，222 项全部通过。
- 范围：恢复仍仅处理匹配请求的单条完整尾事件；未改共享 schema，操作数据放在既有 msg 字符串内。block/resume/reject/done 尚未追加事件。
- 下一步：为 block 加入含理由的黑板留痕与失败重试测试，确保无效请求不产生事件，再继续其他转换及全量 check；不标 S1-READY。


## 第 81 小步：block 留痕与含理由恢复

- `task block/pause` 将 reason 和源任务卡摘要写入 `blocked` 事件，再更新卡片；卡片写失败可原请求重试，head 发布失败只允许相同原卡片摘要及理由恢复，冲突理由拒绝。
- 新增理由事件正例、无效请求零事件、卡片写失败重放、head 失败冲突/恢复及 resume 后再次 block 追加新事件测试。
- 定向 block/resume/pause/review 测试 20 项通过；全量 `python3 -m unittest discover -s tests`，225 项通过。
- 限制：跨文件仍为事件先行；单条精确尾事件恢复，不恢复多个尾事件。resume/reject/done 尚待接入留痕。
- 下一步：为 resume 写入 progress 事件并验证接管说明及恢复语义，再继续 reject/done 和全量 check；不标 S1-READY。


## 第 82 小步：resume 进展留痕与接管说明恢复

- `task resume` 在更新任务卡前追加 progress 事件，msg 保存 resumed 操作、规范化接管说明及源任务卡摘要；保留 checkpoint、evidence 和已有产物。
- 卡片写失败后相同请求复用尾事件，冲突说明拒绝；head 发布失败仅允许相同说明恢复单条完整尾事件，无效说明不改变日志。
- 定向 `python3 -m unittest tests.test_task_pause tests.test_task_block_resume`，15 项通过；全量 `python3 -m unittest discover -s tests`，227 项全部通过。
- 限制：沿用事件先行及单条精确尾事件恢复，不构成跨文件事务；reject/done 尚未追加事件。
- 下一步：为 reject 加入含理由的事件留痕与失败恢复测试，再继续 done 和全量一致性 check；不标 S1-READY。


## 第 83 小步：reject 复审打回留痕与理由恢复

- `task reject` 在 review 任务退回 doing 前追加 review 事件，msg 保存 rejected 操作、规范化打回理由及源任务卡摘要；再次 review 会追加新的 reviewed 事件。
- 卡片写失败后相同请求复用尾事件，head 发布失败仅允许相同理由恢复单条完整尾事件，冲突理由拒绝且不产生新事件。
- 定向 `python3 -m unittest tests.test_task_review tests.test_task_pause tests.test_task_block_resume`，25 项通过；全量 `python3 -m unittest discover -s tests`，229 项全部通过。
- 限制：沿用事件先行及单条精确尾事件恢复，不构成跨文件事务；done 尚未追加事件。
- 下一步：为 done 写入完成事件并验证 evidence 失败时零副作用，再做任务生命周期全量一致性 check；不标 S1-READY。


## 第 84 小步：done 完成留痕与证据恢复

- `task done` 先验证候选任务卡及全部 S1 evidence，再追加 done 事件；msg 保存 completed 操作、源卡片摘要和 evidence 摘要，随后提交完成状态。
- 卡片写失败后相同 evidence 请求复用尾事件；head 发布失败仅允许相同 evidence 恢复，变更证据拒绝且不推进任务卡。
- 新增完成事件正例、卡片/head 失败恢复测试；定向 `python3 -m unittest tests.test_task_done`，9 项通过；全量 `python3 -m unittest discover -s tests`，231 项全部通过。
- 限制：事件先行与单条精确尾事件恢复仍不构成跨文件事务；下一步做任务生命周期全量一致性 check 和边界回归，不标 S1-READY。


## 第 85 小步：任务层级检查纳入生命周期事件一致性

- `task check` 在校验父子层级和卡片 schema 后读取并验证黑板链，要求任务事件引用现存任务、由任务 owner 发出，且 claim/start/review/reject/block/resume/done 的消息动作与事件类型一致。
- 新增缺失任务事件负例；检查保持只读并在异常时失败关闭。
- 定向 `python3 -m unittest tests.test_task_hierarchy tests.test_task_done tests.test_task_review`，29 项通过；全量 `python3 -m unittest discover -s tests`，232 项全部通过。
- 限制：事件历史与当前卡片的完整时序关系仍只做基础一致性检查；下一步补充状态转移顺序和摘要哈希校验，不标 S1-READY。


## 第 86 小步：任务事件状态转移顺序校验

- `task check` 现在按每个任务的黑板事件重放 pending→claimed→doing→review/blocked→doing 或 done 的合法路径，并要求最终任务卡状态与事件状态一致；重复 claim、越级 review、blocked 后直接 done 等序列失败关闭。
- 保留任务 owner、动作类型和理由/说明字段校验；新增逻辑不写入任何项目文件。
- 定向生命周期与层级测试 44 项通过；全量 `python3 -m unittest discover -s tests`，232 项全部通过。
- 限制：摘要哈希尚未与事件源卡片逐项重算；下一步补摘要校验与更多伪造事件边界测试，不标 S1-READY。


## 第 87 小步：完成事件摘要哈希校验

- `task check` 对生命周期消息要求合法 `source_hash`；对 completed 事件重算当前任务卡 evidence 摘要并比对 `evidence_hash`，篡改完成事件会失败关闭。
- 新增伪造 completed 摘要负例，验证事件链可重算但任务一致性仍拒绝；全程只读。
- 定向 `python3 -m unittest tests.test_task_done tests.test_task_hierarchy`，20 项通过；全量 `python3 -m unittest discover -s tests`，233 项全部通过。
- 限制：历史 source_hash 尚按当前卡片摘要校验，尚未保存逐事件卡片快照；下一步补 source_hash 语义边界和更多伪造动作测试，不标 S1-READY。


## 第 88 小步：生命周期消息字段严格校验

- `task check` 对 reviewed/rejected/blocked/resumed/completed 消息强制精确字段集合，拒绝额外字段、缺失字段及伪造动作；source/evidence 摘要仍执行格式与值校验。
- 新增额外字段伪造事件负例，确保重算 hash 后仍被一致性检查拒绝，检查保持只读。
- 定向 `python3 -m unittest tests.test_task_done tests.test_task_hierarchy`，21 项通过；全量 `python3 -m unittest discover -s tests`，234 项全部通过。
- 限制：source_hash 仍代表当前卡片摘要，未保存逐事件快照；下一步补摘要来源语义校验和事件伪造边界，不标 S1-READY。


## 第 89 小步：逐事件 source_hash 语义校验

- `task check` 从当前任务卡逆向回放生命周期状态与 block_reason、resume_note、evidence 字段，在每个 resumed/rejected/blocked/reviewed/completed 事件处重算其操作前卡片摘要并比对 `source_hash`。
- 新校验覆盖事件顺序和可恢复状态内容，不接受仅格式正确但不对应当时卡片的摘要；无需修改共享事件 schema。
- 定向生命周期与 claim/start 测试共 53 项通过；全量 `python3 -m unittest discover -s tests`，234 项全部通过。
- 限制：该逆向校验依赖当前卡片及生命周期操作字段；下一步增加摘要篡改负例和重复/缺字段历史回归，不标 S1-READY。


## 第 90 小步：摘要篡改与重复 claim 边界回归

- 新增真实 review 历史正例及 source_hash 篡改负例：重算外层事件 hash 后链校验通过，任务一致性仍拒绝伪造摘要，文件快照验证检查无写入。
- 新增 CLI 重复 claim 历史负例：保持时间单调并重算事件 hash/head，验证 task check 拒绝非法状态转移，而非仅被事件链校验拦截。
- 定向 `python3 -m unittest tests.test_task_done`，13 项通过；全量 `python3 -m unittest discover -s tests`，236 项全部通过。
- 下一步：补重复 block/resume/reject 及预存 evidence 的合法历史回归，检查逆向删除操作字段对旧值恢复的影响；不标 S1-READY。


## 第 91 小步：重复阻塞/恢复/打回历史摘要回归

- 修复逆向 source_hash 回放：重复 block/resume/reject 时保存并恢复每次操作前的历史字段值，支持同值重写及保留既有 block_reason、resume_note、reason。
- 新增合法重复 block/resume 历史只读检查、重复 review/reject 摘要正例，以及篡改历史 reason 后重算外层 hash 的拒绝测试。
- 定向 block/resume/review/done 测试 34 项通过；全量 `python3 -m unittest discover -s tests`，238 项全部通过。
- 限制：首次操作前已存在且没有事件记录的旧字段值仍无法可靠逆推；下一步补预存 evidence 的 done 历史和字段删除边界，不标 S1-READY。


## 第 92 小步：预存 evidence 完成历史摘要回归

- `done` 事件新增 `previous_evidence` 元数据，记录完成前 evidence 字段是否存在及其值；`task check` 逆向回放时恢复该字段，再校验完成事件 source_hash，支持预存 evidence、空数组与无字段三种历史。
- 对 previous_evidence 结构、布尔 present 标记及 evidence 摘要继续严格校验，伪造或缺字段会失败关闭。
- 新增预存 evidence 完成历史只读一致性测试；定向 done/block/review 测试 35 项通过；全量 `python3 -m unittest discover -s tests`，239 项全部通过。
- 限制：此前已写入的旧 done 事件没有 previous_evidence 元数据，无法 retroactively 证明其完成前 evidence；新事件从本步起完整记录，不标 S1-READY。


## 第 93 小步：previous_evidence 字段删除边界校验

- 新增 malformed `previous_evidence` 历史负例：将完成事件元数据伪造成 `present=false` 但仍携带数组值，重算事件 hash/head 后运行 `task check`，一致性校验仍拒绝该历史。
- 覆盖 `previous_evidence` 的结构、键集合、布尔标记与删除语义边界，确保外层哈希重算不能绕过 done 摘要恢复约束；检查过程保持只读。
- 定向 `python3 -m unittest tests.test_task_done tests.test_task_block_resume`，26 项通过；全量 `python3 -m unittest discover -s tests`，240 项全部通过。
- 限制：旧 done 事件缺失 `previous_evidence` 时仍无法 retroactively 证明完成前 evidence；下一步继续补 done 历史字段值与摘要恢复边界，不标 S1-READY。


## 第 94 小步：previous_evidence 元数据结构边界回归

- 扩展既有 completed 历史负例为 5 组子用例：覆盖 present=false 携值、缺 value、字符串冒充布尔、额外键及 present=true 缺 value；逐次从原始黑板恢复后独立篡改并重算事件 hash/head，均由一致性校验拒绝。
- 沿用预存 evidence 合法历史正例，确认结构收紧不影响正常完成；本轮只补边界测试，不改变共享接口。
- 定向 `python3 -m unittest tests.test_task_done tests.test_task_block_resume`，26 项通过；全量 `python3 -m unittest discover -s tests`，240 项全部通过（子用例不增加测试方法数）。
- 下一步：补结构合法但历史 evidence 值被篡改、缺字段与显式 null 互换时的 source_hash 回归；旧事件兼容限制不变，不标 S1-READY。


## 第 95 小步：previous_evidence 历史值摘要篡改回归

- 新增 3 组 completed 历史回归：缺失 evidence 与显式 `null` 互换、预存 `null` 与删除标记互换、预存 evidence 值被替换；这些结构合法但不对应操作前卡片的元数据，在重算事件外层 hash 后仍被 source_hash 校验拒绝。
- 先验证原始历史通过，再仅在内存事件副本中篡改并重算黑板链，确认一致性检查只读且不会被伪造链头绕过。
- 定向 `python3 -m unittest tests.test_task_done`，16 项通过；全量 `python3 -m unittest discover -s tests`，241 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续检查 evidence_hash 与 previous_evidence 交叉边界，不标 S1-READY。


## 第 96 小步：evidence_hash 与 previous_evidence 交叉恢复回归

- 新增完成失败后重试回归：任务预存一组 evidence，第一次写卡失败时保留 pending done 事件；断言事件同时保存原 evidence 与新 evidence 的独立摘要，错误 evidence 重试不改文件，原 evidence 重试成功且不追加重复事件。
- 完成后验证恢复卡片与事件历史的一致性，确保 `evidence_hash` 始终绑定本次完成 evidence，而 `previous_evidence` 只用于 source_hash 的逆向恢复。
- 定向 `python3 -m unittest tests.test_task_done`，17 项通过；全量 `python3 -m unittest discover -s tests`，242 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续补 pending done 事件的哈希字段缺失与篡改边界，不标 S1-READY。


## 第 97 小步：pending done 摘要字段缺失恢复防护

- 新增 pending completed 事件缺失 source_hash、evidence_hash 或 previous_evidence 的三类重试负例，重算外层黑板 hash 后确保重试报冲突且不改任何文件。
- 修复重试判断缺口：completed 事件尾部对同一任务不可被当作新请求追加；即使其 source_hash 被删除，也必须与当前请求逐字匹配，否则失败关闭。review/block/resume 仍保留原有同源恢复语义。
- 定向 `python3 -m unittest tests.test_task_done tests.test_task_review`，28 项通过；全量 `python3 -m unittest discover -s tests`，243 项全部通过。
- 下一步：补 pending done 事件摘要值格式错误与合法格式错值的恢复负例，再检查 stop 门和重试行为；不标 S1-READY。


## 第 98 小步：pending done 摘要值冲突恢复防护

- 新增 pending completed 事件三类摘要错值负例：source_hash/evidence_hash 改为格式合法但错误的摘要，以及 previous_evidence 改为结构合法但不对应原卡片的值；重算外层事件 hash 后重试均报冲突且保持项目文件不变。
- 覆盖格式校验已绕过时的重试路径，固定 completed 尾事件不可被追加为新事件；缺字段与错值均安全失败。
- 定向 `python3 -m unittest tests.test_task_done tests.test_task_review`，29 项通过；全量 `python3 -m unittest discover -s tests`，244 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步检查 stop 门和 pending done 重试组合，不标 S1-READY。


## 第 99 小步：stop 门与 pending done 重试组合回归

- 新增 pending completed 事件在项目 stop 状态下的重试回归：stop 后重试被写门拒绝且全项目快照不变，release 后原事件被恢复使用，完成卡片写入且黑板不追加重复事件。
- 覆盖自动化停机与可恢复提交的组合边界，确认 stop 检查先于 pending 事件恢复；不改变 stop/release 权限语义。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，36 项通过；全量 `python3 -m unittest discover -s tests`，245 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续检查 stop/release 期间摘要异常与恢复失败边界，不标 S1-READY。


## 第 100 小步：release 失败与 pending done 恢复边界

- 新增 release 原子写失败回归：pending done 事件存在时 release 写入失败，control 标记与黑板均保持原样，任务继续被 stop 门拒绝；成功 release 后原事件恢复完成且不追加重复记录。
- 覆盖 stop/release 控制标记异常与可恢复提交的交叉边界，确认恢复失败不会误开放写门或丢失待提交事件。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，37 项通过；全量 `python3 -m unittest discover -s tests`，246 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续检查 release 后黑板异常与恢复失败边界，不标 S1-READY。


## 第 101 小步：release 后损坏 pending done 历史拒绝

- 新增 stop→release 与损坏 pending done 事件组合负例：修改 evidence_hash 并重算外层事件 hash/head 后，release 仍只开放控制门；done 重试拒绝冲突且任务卡保持原样。
- 验证控制门解除不会将摘要损坏的黑板记录误认为可恢复提交，黑板链可重算也不能绕过 pending transition 的逐字段匹配。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，38 项通过；全量 `python3 -m unittest discover -s tests`，247 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步补发布 control 后目录/存储异常及重试失败边界，不标 S1-READY。


## 第 102 小步：release 后 blackboard head 异常恢复回归

- 新增 pending done 事件在 stop→release 后遇到 `blackboard.head` 被目录替代的恢复负例：任务重试明确失败且不改卡片/其他文件；恢复正常 head 文件后成功提交既有事件，不重复追加黑板记录。
- 验证持久化存储路径异常不会被 release 吞掉或造成不完整提交，重试成功后黑板链与任务生命周期一致。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，39 项通过；全量 `python3 -m unittest discover -s tests`，248 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步检查 head 写入失败与 release/恢复交错，不标 S1-READY。


## 第 103 小步：head 写入失败与 release/恢复交错回归

- 新增 pending done 事件在首次完成写入 `blackboard.head` 失败后执行 stop→release 的恢复回归；再次恢复提交时模拟 head republish 失败，确认 blackboard、head 与任务卡均保持原样。
- 修复后重试继续复用原 pending 事件，head 恢复正常后完成提交且不追加重复 done 事件，覆盖无人值守流程中控制门解除与持久化发布失败交错的边界。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，40 项通过；全量 `python3 -m unittest discover -s tests`，249 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续补持久化发布异常的边界测试，不标 S1-READY。


## 第 104 小步：done 追加 fsync 失败恢复回归

- 新增完成事件追加后的 `fsync` 失败回归：任务卡与 `blackboard.head` 保持原值，JSONL 保留唯一完整 pending done 事件；后续重试复用该事件并完成任务，不追加重复记录。
- 验证追加持久化尚未发布时，恢复路径仍能先校验并同步历史，再安全发布 head 与任务卡，覆盖无人值守闭环中的落盘异常边界。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，41 项通过；全量 `python3 -m unittest discover -s tests`，250 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续补 blackboard JSONL 部分写入与恢复失败边界，不标 S1-READY。


## 第 105 小步：done JSONL 部分写入失败关闭回归

- 新增完成事件 JSONL 部分写入后抛错的回归：仅留下未换行的 pending 前缀，`blackboard.head` 与任务卡保持原值；后续重试因历史不完整而失败关闭，且不修复或发布任何元数据。
- 覆盖无人值守闭环中追加写入短写/中断边界，确认损坏历史不会被误识别为可恢复 done 事件。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，42 项通过；全量 `python3 -m unittest discover -s tests`，251 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续补部分写入后的显式恢复修复边界，不标 S1-READY。


## 第 106 小步：done 部分写入后的人工修复重试回归

- 新增部分写入留下未换行 JSONL 前缀后的显式恢复回归：系统在修复前持续失败关闭；将黑板恢复到此前验证过的完整前缀后，同一 done 请求可安全重试并完成，生成唯一完成事件。
- 验证恢复路径不会自动猜测或截断损坏历史；只有存储被显式恢复为已知有效状态后，自动化重试才会继续并保持事件链、任务卡一致。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，43 项通过；全量 `python3 -m unittest discover -s tests`，252 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步检查显式修复后 head 不一致时的拒绝与恢复边界，不标 S1-READY。


## 第 107 小步：部分写入修复后的 head 不一致拒绝回归

- 新增 JSONL 部分写入后仅恢复黑板前缀、head 仍错误的回归：done 重试明确拒绝且保持黑板、head 与任务卡字节不变；恢复匹配的原 head 后，同一任务可成功完成且事件链一致。
- 覆盖人工修复不完整时自动化必须保持失败关闭，避免从不一致的持久化状态继续发布完成事件。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，44 项通过；全量 `python3 -m unittest discover -s tests`，253 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步可继续检查显式修复至重试之间外部改写的竞争边界，不标 S1-READY。


## 第 108 小步：显式修复后追加前外部改写竞争回归

- 新增 done 恢复竞争测试：部分 JSONL 写入经人工恢复后，在追加阶段黑板被外部改写时，追加 inode/size 校验拒绝提交；head、任务卡和损坏日志均保持原样。
- 恢复黑板到已验证前缀后，同一 done 请求可成功完成且不重复追加事件；覆盖显式修复与无人值守重试之间的竞态边界。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，45 项通过；全量 `python3 -m unittest discover -s tests`，254 项全部通过。
- 限制：旧 done 事件缺少 previous_evidence 时仍无法恢复完成前 evidence；下一步继续检查恢复阶段 head 发布前的外部改写竞争，不标 S1-READY。


## 第 109 小步：恢复阶段 head 发布前黑板替换竞争防护

- `sync_blackboard_locked` 在 fsync 后重新核对打开文件的设备号、inode 和大小，并核对路径仍指向同一普通文件；外部替换时拒绝发布 head 与任务卡。
- 新增回归：待提交 done 事件经 stop/release 后，黑板在 fsync 期间被等内容文件替换，恢复失败且 head、任务卡不变；稳定后同一请求成功且事件不重复。
- 定向新增测试通过；全量 `python3 -m unittest discover -s tests`，255 项全部通过（132.483 秒）。
- 限制：仍存在最后检查后的竞争窗口，未覆盖同 inode 同大小原地改写；下一步补恢复期间同 inode 大小变化及路径消失的拒绝回归，不标 S1-READY。


## 第 110 小步：恢复阶段黑板大小变化与路径消失回归

- 新增两个 done 恢复负例：fsync 后同 inode 黑板追加字节导致大小变化，及黑板路径被删除；两者均在发布 head 前失败关闭，head、任务卡不变。
- 修复黑板到原始待提交前缀后，同一请求可成功完成；验证恢复失败不会自动截断、猜测或发布不一致历史。
- 定向 `python3 -m unittest tests.test_task_done.TaskDoneTests.test_recovery_rejects_same_inode_size_change_before_head_publish tests.test_task_done.TaskDoneTests.test_recovery_rejects_blackboard_path_disappearance_before_head_publish`，2 项通过；全量 `python3 -m unittest discover -s tests`，257 项全部通过。
- 限制：仍未覆盖最后路径校验后的同 inode 原地内容改写；下一步继续补发布窗口边界，不标 S1-READY。


## 第 111 小步：恢复发布后黑板变更回滚保护

- `sync_blackboard_locked` 在恢复发布 head 后重新核对黑板路径、inode、大小及原始内容；若发布窗口内黑板被替换或改写，立即用原 head 原子回滚并拒绝任务提交。
- 新增回归：head 发布调用期间黑板被等内容新 inode 替换，验证异常返回、head 恢复旧值、任务卡不变；稳定恢复后同一 done 请求成功且事件不重复。
- 调整内部调用显式传递旧 head，避免恢复路径额外读取元数据破坏受控文件描述符竞态测试。
- 定向 `python3 -m unittest tests.test_task_done.TaskDoneTests.test_recovery_rolls_back_head_when_blackboard_changes_after_publish tests.test_registration_writes tests.test_blackboard_directory_races`，19 项通过；全量 `python3 -m unittest discover -s tests`，258 项全部通过。
- 限制：回滚后仍存在极窄的再次替换窗口；同 inode 同大小内容改写由最终内容比对覆盖，下一步继续检查回滚失败时的停机语义，不标 S1-READY。


## 第 112 小步：恢复 head 回滚失败的失败关闭回归

- 新增恢复发布后回滚失败测试：黑板在 head 发布窗口被篡改且旧 head 回写失败时，错误向上传递，任务卡保持 review，后续重试因黑板链校验失败而拒绝，避免继续无人值守提交。
- 证明回滚失败不会被吞掉或误标完成；损坏黑板与不匹配 head 保留为待人工修复状态。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，50 项通过；全量 `python3 -m unittest discover -s tests`，259 项全部通过。
- 限制：失败关闭依赖后续黑板校验，尚未自动写入 stop 控制标记；下一步评估回滚失败时是否需要显式停机事件，不标 S1-READY。


## 第 113 小步：回滚失败时控制门保持原状回归

- 扩展回滚失败测试，断言 `control.json` 在黑板损坏与 head 回写失败期间保持 release 前字节内容；系统不在锁内隐式改写 stop/release 控制门。
- 失败历史继续由黑板链校验拒绝，任务卡保持 review，后续自动重试不能绕过人工修复；明确当前契约下停机由显式 automation stop 负责。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，50 项通过；全量 `python3 -m unittest discover -s tests`，259 项全部通过。
- 限制：尚未追加专用 `decision`/`blocked` 事件记录回滚失败；下一步继续检查错误留痕与 watchdog 路由是否有既定接口，不标 S1-READY。


## 第 114 小步：回滚失败无新增事件的留痕边界回归

- 扩展回滚失败测试，断言黑板行数不增加、控制门保持 release 状态；损坏内容只保留原有待提交事件，不伪造新的 `decision`/`blocked` 事件。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，50 项通过；全量 `python3 -m unittest discover -s tests`，259 项全部通过。
- 契约疑问：CONTRACT/AUTOMATION 只规定 `decision`/`blocked` 事件类型，未定义存储回滚失败的消息字段、watchdog 路由或是否必须自动 stop；本轨暂不新增事件或隐式改写 control marker，等待主会话裁决。
- 限制：错误留痕仍依赖调用方 stderr 与后续 `check` 失败；下一步在裁决前继续做只读一致性边界，不标 S1-READY。


## 第 116 小步：`blackboard check` 输出与退出码边界回归

- 扩展回滚失败测试：损坏黑板保持原行数，CLI `blackboard check` 非零失败、stderr 无 traceback 且 stdout 保持空；校验过程不写入任何项目文件，后续 done 重试继续被校验门拒绝。
- 覆盖无人值守闭环中“发布失败→校验发现→禁止继续提交”的只读验证路径，确认错误输出与退出码边界，不新增未裁决的错误事件接口。
- 定向 `python3 -m unittest tests.test_task_done tests.test_automation_stop`，50 项通过；全量 `python3 -m unittest discover -s tests`，259 项全部通过。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决；本步不标 S1-READY。


## 第 117 小步：失败校验的空 stdout 边界回归

- 增加回滚失败后的 CLI 断言：`blackboard check` 失败返回码为 1 且 stdout 为空，错误仅经 stderr 暴露，避免失败路径伪造成功输出。
- 定向 `python3 -m unittest tests.test_task_done.TaskDoneTests.test_recovery_rollback_failure_leaves_fail_closed_history tests.test_blackboard_check`，5 项通过。
- 下一步：继续补黑板校验失败时的其他输出与文件类型边界；错误事件字段与 watchdog 路由契约疑问保持不变，不标 S1-READY。


## 第 118 小步：未初始化项目的黑板校验失败关闭回归

- 新增未初始化项目调用 `blackboard check` 的反例：返回码为 1、stdout 为空、stderr 无 traceback，且校验不会创建 `.agent` 或其他项目文件。
- 记录实际锁目录错误边界（`cannot open project lock directory`），保持失败关闭语义，不擅自改变 CLI 错误接口。
- 定向 `python3 -m unittest tests.test_blackboard_check`，5 项通过；下一步运行全量测试并继续补文件类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 119 小步：`.agent` 符号链接的黑板校验拒绝回归

- 新增 `.agent` 指向项目内目标目录时的 `blackboard check` 反例：锁目录使用 `O_NOFOLLOW` 拒绝，返回码为 1、stdout 为空且 stderr 无 traceback。
- 断言校验不会跟随链接或在目标目录创建锁文件，项目文件快照保持不变。
- 定向 `python3 -m unittest tests.test_blackboard_check`，6 项通过；下一步运行全量测试并继续补黑板路径类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 120 小步：`.agent` 普通文件的黑板校验拒绝回归

- 新增 `.agent` 被替换为普通文件时的 `blackboard check` 反例：返回码为 1、stdout 为空、stderr 无 traceback，且保留原文件内容。
- 断言失败路径不会替换普通文件或创建额外状态，继续保障无人值守校验的失败关闭行为。
- 定向 `python3 -m unittest tests.test_blackboard_check`，7 项通过；下一步运行全量测试并继续补黑板路径类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 121 小步：`blackboard.head` FIFO 的快速拒绝回归

- 新增黑板 head 被替换为 FIFO 时的 `blackboard check` 反例：非阻塞打开立即拒绝普通文件类型错误，返回码为 1、stdout 为空且 stderr 无 traceback。
- 子进程设置 10 秒超时，验证损坏路径不会因 FIFO 读取阻塞无人值守流程。
- 定向 `python3 -m unittest tests.test_blackboard_check`，8 项通过；下一步运行全量测试并继续补黑板路径类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 122 小步：`blackboard.jsonl` FIFO 的快速拒绝回归

- 新增黑板事件文件被替换为 FIFO 时的 `blackboard check` 反例：安全打开立即拒绝普通文件类型错误，返回码为 1、stdout 为空且 stderr 无 traceback。
- 子进程设置 10 秒超时，验证事件流损坏路径不会阻塞无人值守校验；原始文件移出后不发生自动修复。
- 定向 `python3 -m unittest tests.test_blackboard_check`，9 项通过；下一步运行全量测试并继续补黑板路径类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 123 小步：黑板校验 CLI 错误前缀边界回归

- 收紧 `blackboard check` 测试输出断言：失败必须以统一 `error: ` 前缀写入 stderr，成功 stderr 必须为空，同时继续禁止 traceback。
- 覆盖损坏 JSONL、head 不匹配、缺失/特殊文件、未初始化及 `.agent` 路径异常，确保无人值守调用可稳定区分错误输出与成功结果。
- 定向 `python3 -m unittest tests.test_blackboard_check`，9 项通过；下一步运行全量测试并继续补黑板路径类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 124 小步：`.agent` FIFO 的锁目录快速拒绝回归

- 新增 `.agent` 被替换为 FIFO 时的 `blackboard check` 反例：项目锁目录使用目录专用安全打开立即拒绝，返回码为 1、stdout 为空且 stderr 无 traceback。
- 子进程设置 10 秒超时，验证锁路径异常不会阻塞无人值守校验或创建额外状态。
- 定向 `python3 -m unittest tests.test_blackboard_check`，10 项通过；下一步运行全量测试并继续补黑板路径类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 125 小步：项目锁符号链接的黑板校验拒绝回归

- 新增 `.agent/.agentspec.lock` 被替换为符号链接时的 `blackboard check` 反例：`O_NOFOLLOW` 拒绝跟随目标，返回码为 1、stdout 为空且 stderr 无 traceback。
- 断言链接目标内容保持不变，校验不会通过锁路径改写项目外或项目内目标文件。
- 定向 `python3 -m unittest tests.test_blackboard_check`，11 项通过；下一步运行全量测试并继续补锁文件类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 126 小步：项目锁 FIFO 的快速拒绝回归

- 新增 `.agent/.agentspec.lock` 被替换为 FIFO 时的 `blackboard check` 反例：非阻塞锁打开后按类型拒绝，返回码为 1、stdout 为空且 stderr 无 traceback。
- 子进程设置 10 秒超时，验证 FIFO 锁不会阻塞或被误当作可用锁文件。
- 定向 `python3 -m unittest tests.test_blackboard_check`，12 项通过；下一步运行全量测试并继续补锁文件类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 127 小步：项目锁目录的快速拒绝回归

- 新增 `.agent/.agentspec.lock` 被替换为目录时的 `blackboard check` 反例：锁打开拒绝目录类型，返回码为 1、stdout 为空且 stderr 无 traceback。
- 断言目录保持原状，失败路径不会将目录替换为锁文件或创建额外状态。
- 定向 `python3 -m unittest tests.test_blackboard_check`，13 项通过；下一步运行全量测试并继续补锁文件类型边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 128 小步：成功校验保留既有锁文件内容回归

- 新增已有 `.agent/.agentspec.lock` 含元数据内容时的成功 `blackboard check` 反例：校验返回 0、stdout 报告事件数且 stderr 为空。
- 断言锁文件字节内容保持不变，确认黑板只读校验不会借项目锁路径清空或改写既有内容。
- 定向 `python3 -m unittest tests.test_blackboard_check`，14 项通过；下一步运行全量测试并继续补锁文件边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 129 小步：只读黑板校验不创建缺失项目锁回归

- 修复 `blackboard check` 通过锁上下文触发 `O_CREAT` 的只读副作用：项目锁支持 `create=False`，校验缺失锁时失败关闭且不创建新文件。
- 新增回归断言：移走 `.agent/.agentspec.lock` 后 CLI 返回 1、stdout 为空、stderr 无 traceback，锁仍缺失而备份保持存在。
- 定向 `python3 -m unittest tests.test_blackboard_check`，15 项通过；下一步运行全量测试并检查其他只读命令的锁创建边界。
- 契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 130 小步：只读任务校验不创建缺失项目锁回归

- 将 `task check` 接入 `project_lock(create=False)`，避免缺失锁时因 `O_CREAT` 改写项目状态。
- 新增回归断言：移走锁文件后 task 校验返回 1、stdout 为空、stderr 无 traceback，锁仍缺失而备份保持存在；黑板与任务定向共 26 项通过。
- 下一步运行全量测试并检查其他只读命令的锁创建边界。契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 131 小步：只读例外校验不创建缺失项目锁回归

- 将 `exception check` 纳入 `project_lock(create=False)`，在一致性读取的同时禁止缺失锁触发 `O_CREAT` 副作用。
- 新增回归断言：移走锁文件后例外校验返回 1、stdout 为空、stderr 无 traceback，锁仍缺失而备份保持存在；例外、任务、黑板定向共 36 项通过。
- 下一步运行全量测试并检查其他只读命令的锁创建边界。契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 132 小步：授权评估不创建缺失项目锁回归

- 新增 `assess --json` 只读路径断言：项目缺失 `.agent/.agentspec.lock` 时仍按 observe 策略返回 reject，stdout/stderr 保持稳定，锁文件不会被创建。
- 定向 `python3 -m unittest tests.test_assess_cli`，17 项通过；全量 `python3 -m unittest discover -s tests`，273 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 133 小步：未初始化项目授权评估失败关闭回归

- 新增空项目执行 `assess --json` 的反例：返回 observe/reject 与 `execution_allowed=false`，stdout/stderr 稳定且不会创建 `.agent`、锁或其他状态文件。
- 定向 `python3 -m unittest tests.test_assess_cli`，18 项通过；全量 `python3 -m unittest discover -s tests`，274 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 134 小步：授权评估拒绝 FIFO 项目目录回归

- 新增 `assess --json` 的 FIFO `.agent` 反例：安全路径检查立即返回错误，不阻塞、不输出 stdout 或 traceback，也不创建或替换项目状态。
- 定向 `python3 -m unittest tests.test_assess_cli`，19 项通过；全量 `python3 -m unittest discover -s tests`，275 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 135 小步：授权评估拒绝 FIFO 控制标记回归

- 新增 `assess --json` 的 FIFO `control.json` 反例：读取路径使用非阻塞安全打开并快速拒绝特殊文件，返回码为 1、stdout 为空且 stderr 无 traceback。
- 定向 `python3 -m unittest tests.test_assess_cli`，20 项通过；全量 `python3 -m unittest discover -s tests`，276 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 136 小步：授权评估拒绝符号链接控制标记回归

- 新增 `assess --json` 的符号链接 `control.json` 反例：安全读取拒绝跟随链接目标，返回码为 1、stdout 为空且 stderr 无 traceback，目标授权文件保持不变。
- 定向 `python3 -m unittest tests.test_assess_cli`，21 项通过；全量 `python3 -m unittest discover -s tests`，277 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 137 小步：授权评估拒绝目录控制标记回归

- 新增 `assess --json` 的目录 `control.json` 反例：控制标记类型校验立即失败，返回码为 1、stdout 为空且 stderr 无 traceback，目录保持原状。
- 定向 `python3 -m unittest tests.test_assess_cli`，22 项通过；全量 `python3 -m unittest discover -s tests`，278 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 138 小步：授权评估拒绝目录授权配置回归

- 新增 `assess --json` 的目录 `authorization.json` 反例：授权配置必须是普通文件，目录路径立即失败且不会阻塞、替换或产生 traceback。
- 定向 `python3 -m unittest tests.test_assess_cli`，23 项通过；全量 `python3 -m unittest discover -s tests`，279 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 139 小步：授权评估拒绝 FIFO 授权配置回归

- 新增 `assess --json` 的 FIFO `authorization.json` 反例：非阻塞安全读取立即拒绝非普通文件，避免授权评估卡住无人值守触发处理。
- 定向 `python3 -m unittest tests.test_assess_cli`，25 项通过；全量 `python3 -m unittest discover -s tests`，281 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 140 小步：授权评估拒绝符号链接授权配置回归

- 新增 `assess --json` 的符号链接 `authorization.json` 反例：校验拒绝跟随目标文件，返回码为 1、stdout 为空且 stderr 无 traceback，目标配置内容保持不变。
- 定向 `python3 -m unittest tests.test_assess_cli`，26 项通过；全量 `python3 -m unittest discover -s tests`，282 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 141 小步：授权评估拒绝普通文件项目目录回归

- 新增 `assess --json` 的 `.agent` 普通文件反例：返回码为 1、stdout 为空且 stderr 无 traceback，原文件 sentinel 内容保持不变。
- 定向 `python3 -m unittest tests.test_assess_cli`，27 项通过；全量 `python3 -m unittest discover -s tests`，283 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 142 小步：无效 UTF-8 授权配置失败关闭回归

- 新增 `assess --json` 读取非法 UTF-8 `authorization.json` 的反例：返回码为 1、stdout 为空且 stderr 无 traceback，原始字节保持不变。
- 定向 `python3 -m unittest tests.test_assess_cli`，28 项通过；全量 `python3 -m unittest discover -s tests`，284 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 143 小步：无效 UTF-8 控制标记阻止自动授权回归

- 新增自动模式下非法 UTF-8 `control.json` 的反例：匹配触发规则仍被拒绝，返回码为 1、stdout 为空且 stderr 无 traceback，控制标记原始字节保持不变。
- 定向 `python3 -m unittest tests.test_assess_cli`，29 项通过；全量 `python3 -m unittest discover -s tests`，285 项全部通过；`git diff --check` 通过。
- 下一步：继续检查自动化闭环中的其他只读验证边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 144 小步：控制标记读取竞态拒绝符号链接替换

- 新增目录相对打开竞态回归：在 `control.json` 检查后、打开前替换为指向 stopped 状态的符号链接，读取必须拒绝该替换且不能读取链接目标。
- 定向 `python3 -m unittest tests.test_authorization_races`，6 项通过；全量 `python3 -m unittest discover -s tests`，286 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖授权输入安全读取的剩余竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 145 小步：控制标记读取竞态拒绝普通文件替换

- 新增目录相对打开竞态回归：`control.json` 检查后替换成另一份有效普通文件时，inode 身份校验拒绝新文件，避免读取检查时未见过的状态。
- 定向 `python3 -m unittest tests.test_authorization_races`，7 项通过；全量 `python3 -m unittest discover -s tests`，287 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖授权输入安全读取的剩余竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 146 小步：控制标记读取竞态拒绝 FIFO 替换

- 新增 `control.json` 在类型检查后被 FIFO 替换的竞态回归：非阻塞打开后拒绝非普通文件，且不会交给文本读取层，避免阻塞自动授权检查。
- 定向 `python3 -m unittest tests.test_authorization_races`，8 项通过；全量 `python3 -m unittest discover -s tests`，288 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖授权输入安全读取的剩余竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 147 小步：授权目录打开前被 FIFO 替换时拒绝评估

- 新增目录身份检查与安全打开之间的竞态回归：将 `.agent` 替换为 FIFO 后，授权评估以 `cannot read authorization config` 失败关闭，不跟随或读取替换路径。
- 定向 `python3 -m unittest tests.test_authorization_races`，9 项通过；全量 `python3 -m unittest discover -s tests`，289 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖授权输入安全读取的剩余竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 148 小步：授权目录打开前被另一真实目录替换时拒绝评估

- 新增竞态回归：`.agent` 身份检查后被替换为含有匹配 auto 规则的另一真实目录，必须通过 inode 身份校验拒绝，不能采纳替换目录中的授权规则。
- 定向 `python3 -m unittest tests.test_authorization_races`，10 项通过；全量 `python3 -m unittest discover -s tests`，290 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖授权输入安全读取的剩余竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 149 小步：控制标记打开前被目录替换时拒绝读取

- 新增 `control.json` 检查后被目录替换的竞态反例：安全读取必须失败关闭、不调用文本读取层，且目录内 sentinel 保持不变。
- 定向 `python3 -m unittest tests.test_authorization_races`，11 项通过；全量 `python3 -m unittest discover -s tests`，291 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖授权输入安全读取的剩余竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 150 小步：控制标记读取时拒绝 `.agent` 真实目录替换

- 新增竞态回归：读取 `control.json` 前将 `.agent` 换成另一真实目录，替换目录内即使含 stopped 标记也必须因目录 inode 不匹配而失败关闭。
- 定向 `python3 -m unittest tests.test_authorization_races`，12 项通过；全量 `python3 -m unittest discover -s tests`，292 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖授权输入安全读取的剩余竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 151 小步：授权文件读取期间检测原地修改

- 安全读取授权配置与控制标记后再次 `fstat`，若文件身份、大小或修改/状态变更时间在读取期间改变，则失败关闭。
- 新增竞态反例：同一 inode 在打开后、读取前被原地改写成匹配 auto 规则，评估必须拒绝，不能接受新规则。
- 定向 `python3 -m unittest tests.test_authorization_races`，13 项通过；全量 `python3 -m unittest discover -s tests`，293 项全部通过；`git diff --check` 通过。
- 下一步：继续检查授权输入安全读取尚未覆盖的并发修改边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 152 小步：同长度授权文件原地修改竞态回归

- 补充同长度内容变更测试，确保检测依赖 mtime/ctime，而不只是文件大小；将不匹配的 `trigger_kind` 原地改成匹配值时必须失败关闭。
- 定向 `python3 -m unittest tests.test_authorization_races`，14 项通过；`git diff --check` 通过。全量测试启动两次，均被新输入中断，未取得全量结果。
- 下一步：在可连续运行的窗口补跑全量测试，再继续覆盖其他授权输入竞态边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 153 小步：同长度控制标记原地修改竞态回归

- 新增控制标记读取期间原地替换为同长度、仍合法的另一停止原因，验证共享安全读取器通过变更时间检测并失败关闭。
- 定向 `python3 -m unittest tests.test_authorization_races`，15 项通过；`git diff --check` 通过。全量测试仍被连续新输入中断，未取得完整结果。
- 本轮复核：定向测试仍为 15 项通过；再次启动全量测试后运行约 30 秒遭新输入中断，不能记录全量通过。
- 下一步：补跑全量测试后继续检查授权输入安全读取边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 154 小步：恢复 mtime 后仍拒绝授权文件原地修改

- 新增同长度授权策略变更回归：读取前将规则改为匹配值并恢复原 mtime，验证 ctime 检测仍能使评估失败关闭。
- 定向 `python3 -m unittest tests.test_authorization_races`，16 项通过；`git diff --check` 通过。全量测试曾运行约 30 秒并输出错误标记，随后被新输入中断，未取得失败详情或完整结果。
- 下一步：对新增竞态回归后的代码补跑全量测试；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 155 小步：恢复 mtime 后仍拒绝控制标记原地修改

- 新增同长度控制标记变更回归：读取前将停止原因改为另一合法值并恢复原 mtime，验证 ctime 检测仍使读取失败关闭。
- 定向 `python3 -m unittest tests.test_authorization_races`，17 项通过；`git diff --check` 通过。全量测试因执行窗口反复被新输入中断，仍未取得完整结果。
- 下一步：在稳定窗口补跑全量测试并记录具体失败（如有），再继续覆盖授权输入安全读取边界；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。


## 第 156 小步：读取结束前原地修改授权策略仍被拒绝

- 新增回归：授权内容读取返回后、读取器执行末尾 `fstat` 前，将策略原地改成匹配规则；必须检测 ctime 变化并失败关闭。
- 全量 `python3 -m unittest discover -s tests -f`，297 项通过（新增测试之前）；随后定向 `python3 -m unittest tests.test_authorization_races`，18 项通过；`git diff --check` 通过。
- 下一步：对新增竞态回归后的代码补跑全量测试；契约疑问：错误事件字段与 watchdog 路由仍未定义，继续等待主会话裁决，不标 S1-READY。

## 第 157 小步：新增授权竞态回归后的全量验证

- 完成第 156 小步遗留的全量验证，包含读取结束前原地修改授权策略的新增竞态回归；未重复修改已完成实现。
- 测试：`python3 -m unittest discover -s tests -f`，298 项全部通过。
- 下一步：继续覆盖授权输入安全读取的未测边界；错误事件字段与 watchdog 路由仍待主会话裁决，不自行新增跨轨接口，不标 S1-READY。

## 第 158 小步：打开前原地改写授权文件被拒绝

- 安全读取现在在目录相对打开目标文件后，先比较文件描述符与调用方初始 lstat 的 device/inode/size/mtime/ctime；拒绝打开窗口内同 inode 原地改写，即使同长度且恢复 mtime。
- 新增一项参数化竞态测试覆盖 authorization.json 与 control.json；确认替换后的内容未被读取或作为授权/控制决定使用，fdopen 不会执行。
- 定向 `python3 -m unittest tests.test_authorization_races -v`，19 项通过；全量 `python3 -m unittest discover -s tests -f`，299 项全部通过。
- 下一步：对同一固定目录/文件读取器的调用者覆盖相同打开窗口（domains、sessions、blackboard、spec）；契约疑问：错误事件字段与 watchdog 路由仍待主会话裁决，不标 S1-READY。

## 第 159 小步：扩展登记表读取打开窗口竞态覆盖

- 对复用安全授权文件读取器的 domains.json 与 sessions.json 增加同 inode、同长度、恢复 mtime 后在目录相对 open 前原地变更的回归；读取器比较打开后 fstat 与初始 lstat，失败关闭。
- domains 与 sessions 共两项测试；定向测试通过。
- 全量 `python3 -m unittest discover -s tests -f`，301 项全部通过；`git diff --check` 通过。
- 下一步：继续覆盖 blackboard JSONL/head 与 spec 读取窗口；检查不同平台不支持 dir_fd/NOFOLLOW 时失败关闭行为；契约疑问：错误事件字段与 watchdog 路由仍待主会话裁决，不标 S1-READY。

## 第 160 小步：黑板日志与链头打开窗口竞态覆盖

- `blackboard check` 对 JSONL/head 各新增同 inode、等字节长度、恢复 mtime 后在目录相对 open 前原地改写回归；打开后 fstat 与初始 lstat 不一致即失败关闭，不读取被替换内容。
- 定向新测试通过；全量 `python3 -m unittest discover -s tests -f`，302 项全部通过。
- 下一步：补 session register 读取 spec.md 时的同类打开窗口竞态，并核实平台能力缺失时各调用路径失败关闭；契约疑问：错误事件字段与 watchdog 路由仍待主会话裁决，不标 S1-READY。

## 第 161 小步：session spec 打开窗口竞态覆盖

- 为 session register 读取 `.agent/spec.md` 增加同 inode、等字节长度、恢复 mtime 后在目录相对 open 前原地变更回归；安全读取器拒绝更新元数据与规范摘要，注册写入不执行。
- 定向测试通过；全量 `python3 -m unittest discover -s tests -f`，303 项全部通过；`git diff --check` 通过。
- 下一步：补共享安全读取器在不支持 dir_fd/NOFOLLOW 平台下的失败关闭覆盖，确认 domains/sessions/blackboard/spec 均不写入；契约疑问：错误事件字段与 watchdog 路由仍待主会话裁决，不标 S1-READY。

## 第 162 小步：安全读取器缺少 dir_fd 能力时失败关闭

- 新增共享读取器平台能力回归，模拟 os.supports_dir_fd 不支持 os.open；覆盖 authorization/control/domains/sessions/blackboard JSONL/head/spec 七种文件，验证拒绝发生在打开前且文件不改写。
- 定向 `python3 -m unittest tests.test_safe_reader_platform -v`，1 项通过；全量 `python3 -m unittest discover -s tests -f`，304 项全部通过。
- 下一步：补缺少 O_NOFOLLOW/O_DIRECTORY/O_NONBLOCK 时的同类拒绝路径；本步只验证共享读取器入口，未覆盖各 CLI 调用路径的平台降级；错误事件字段与 watchdog 路由仍待裁决，不标 S1-READY。

## 第 163 小步：安全读取器缺少必需 open flag 时失败关闭

- 新增平台能力反例，分别模拟缺少 O_NOFOLLOW、O_DIRECTORY、O_NONBLOCK；共享读取器都在调用 open 前失败关闭，未读取或修改授权元数据。
- 与第 162 小步的 dir_fd 能力测试合并覆盖七类共享元数据文件入口。
- 定向 `python3 -m unittest tests.test_safe_reader_platform -v`，2 项通过；全量 `python3 -m unittest discover -s tests -f`，305 项全部通过。
- 下一步：检查 task check/session register 等外围 API 在平台能力不足时的错误封装与零写入；契约疑问：错误事件字段与 watchdog 路由仍待裁决，不标 S1-READY。

## 第 164 小步：外围检查与登记的平台锁能力失败关闭

- 在 POSIX 分支模拟缺少项目锁所需 dir_fd 能力，task check 与 session register 均明确失败关闭；逐文件快照确认任务、会话、黑板及项目元数据无写入。
- 定向平台测试 3 项通过；全量 `python3 -m unittest discover -s tests -f`，306 项全部通过。
- 下一步：覆盖缺少锁所需 O_NOFOLLOW/O_DIRECTORY 时相同外围命令的拒绝路径，并检查跨平台错误信息边界；S1 契约疑问仍是错误事件字段与 watchdog 路由，不标 S1-READY。

## 第 165 小步：项目锁 flag 缺失时检查与登记失败关闭

- task check/session register 在 POSIX 项目锁能力缺失 O_NOFOLLOW 或 O_DIRECTORY 时均失败关闭；快照断言确认无项目文件写入。
- 定向平台能力测试 4 项通过；全量 `python3 -m unittest discover -s tests -f`，307 项全部通过。
- 下一步：补锁文件自身打开失败、被链接/FIFO 替换时外围 CLI 的一致拒绝与 fd 清理覆盖；错误事件字段与 watchdog 路由仍待主会话裁决，不标 S1-READY。

## 第 166 小步：外围锁文件异常路径拒绝与资源清理

- task check/session register 对 `.agentspec.lock` 为符号链接或 FIFO 时失败关闭；逐文件快照确认锁文件及业务状态不被替换/改写。
- 注入 POSIX 锁文件打开 PermissionError，验证两个外围 API 均包装错误且此前打开的目录 fd 关闭。
- 定向平台测试 6 项通过；全量 `python3 -m unittest discover -s tests -f`，309 项全部通过。
- 下一步：验证 Windows 锁打开/锁 API 不可用时外围 CLI 的错误退出与无业务写入；错误事件字段和 watchdog 路由仍待主会话裁决，不标 S1-READY。

## 第 167 小步：Windows 锁 API 失败在 CLI 失败关闭

- 模拟 Windows msvcrt 锁 API 抛出 OSError，通过真实 CLI main 路径验证 task check 与 session register 均返回非零、无 traceback/成功 stdout，且项目文件快照不变。
- 定向测试通过；全量 `python3 -m unittest discover -s tests -f`，310 项全部通过。
- 下一步：核对 Windows lock open 错误路径的 CLI 封装和目录/锁文件异常；现有实现仅包装 open 错误，持续确认无业务写入；契约疑问仍待主会话裁决，不标 S1-READY。

## 第 168 小步：Windows 锁文件打开失败在 CLI 失败关闭

- 模拟 Windows `Path.open` 权限错误，通过真实 CLI main 路径验证 task check 与 session register 均返回非零、输出明确锁错误、无 traceback/成功 stdout，且项目文件快照不变。
- 定向平台测试 8 项通过；全量 `python3 -m unittest discover -s tests -f`，311 项全部通过。
- 下一步：补 POSIX 锁目录自身 symlink/FIFO 替换路径的外围 CLI 拒绝覆盖；现有锁文件 symlink/FIFO 已覆盖，不标 S1-READY。

## 第 169 小步：POSIX 锁目录被 symlink/FIFO 替换时外围 CLI 失败关闭

- 将 `.agent` 锁目录替换为符号链接或 FIFO 后，通过 task check/session register CLI 路径验证非零退出、无成功输出/traceback，文件快照不变且替代路径未被跟随或覆盖。
- 定向平台测试 9 项通过；全量 `python3 -m unittest discover -s tests -f`，312 项全部通过。
- 下一步：补 POSIX 锁目录普通文件替换的相同外围拒绝测试，并检查替换前目录句柄清理；契约疑问仍待主会话裁决，不标 S1-READY。

## 第 170 小步：POSIX 锁目录普通文件替换被拒绝

- `.agent` 被普通文件占用时，task check/session register CLI 均失败关闭；返回明确锁目录错误、无成功 stdout/traceback，项目内文件快照保持不变。
- 定向平台测试 9 项通过；全量 `python3 -m unittest discover -s tests -f`，313 项全部通过。
- 全量测试第一次运行中 `test_normal_marker_loads` 因读取期间元数据比较失败；该用例定向重跑通过，随后全量重跑通过，未发现可重复失败。
- 下一步：补锁目录替换后预先打开目录 fd 的清理回归，覆盖被替换目录与错误路径；契约疑问仍待主会话裁决，不标 S1-READY。

## 第 171 小步：锁目录替换后打开失败的句柄清理

- 新增一项参数化 CLI 回归：原目录 fd 已打开后，将 `.agent` 换为链接/FIFO/普通文件，再注入锁文件打开 PermissionError；task check/session register 都返回明确非零错误且无成功输出或 traceback。
- 断言锁打开仍使用原目录 fd，替换后文件快照不变，退出后原 fd 为 EBADF；不改共享接口或生产代码。
- 定向新增测试通过；全量 `python3 -m unittest discover -s tests -f`，314 项全部通过；`git diff --check` 通过。
- 下一步：核对已实现 CLI 与无人值守流程的剩余缺口，优先推进已裁决接口的集成，避免重复已覆盖的锁边界；错误事件字段与 watchdog 路由仍待裁决，不标 S1-READY。

## 第 172 小步：session check 只读校验命令

- 新增 `session check` CLI，复用 sessions schema/父会话层级校验，并在只读项目锁内返回已登记会话数；停止状态可检查，未初始化/缺锁与损坏存储均失败关闭。
- 新增三项 CLI 测试覆盖空表与三级层级、停止状态下成功检查、损坏 JSON/重复键/孤儿父会话拒绝，以及未初始化/缺锁不创建布局或修复存储；全程比较文件快照。
- 定向 `python3 -m unittest tests.test_session_check -v`，3 项通过；全量 `python3 -m unittest discover -s tests -f`，317 项全部通过。
- 下一步：为 session check 补黑板 register 事件与 sessions 记录的跨存储一致性验证，明确待恢复尾事件的状态语义；不修改共享接口，不标 S1-READY。

## 第 173 小步：session check 会话与 register 事件一致性校验

- `session check` 在同一只读项目锁快照内读取已校验黑板链，要求每条 sessions 记录都有唯一 register 事件，且 parent/goal/dir/spec_hash 与事件 registration 一致；孤儿事件、缺失或重复登记事件拒绝。
- 新增 CLI 回归覆盖 register payload 被重算哈希篡改及用 note 事件替代登记事件；拒绝时黑板、链头、sessions 与其他文件字节均不自动修复。
- 定向 `python3 -m unittest tests.test_session_check -v`，4 项通过；全量 `python3 -m unittest discover -s tests -f`，318 项全部通过。
- 下一步：补重复 register 事件与孤儿 register 事件回归；厘清事件生成记录中 timestamp 与 sessions 来源字段边界，不改共享契约，不标 S1-READY。

## 第 174 小步：重复与孤儿 register 事件拒绝回归

- 新增 session check 反例：同一会话有两条链上 register 事件时拒绝；登记事件引用未登记会话时拒绝。
- 两种损坏链仍经重新计算哈希保持结构有效，确认拒绝来自跨存储语义校验；check 通过文件快照证明不自动修复。
- 定向 `python3 -m unittest tests.test_session_check -v`，5 项通过；全量 `python3 -m unittest discover -s tests -f`，319 项全部通过。
- 下一步：固定 register 事件 registration 字段及时间戳与 sessions 记录的对应规则，避免宽松接受未知事件内容；需遵循现有事件与裁决格式，不擅自扩展共享契约，不标 S1-READY。

## 第 175 小步：register payload 与时间戳契约格式收紧

- session check 现在要求 register msg 精确为单字段 registration 对象，registration 精确包含 parent/goal/dir/registered_at/spec_hash；register event ts 必须与 registration.registered_at 字符串完全一致。
- sessions 比较改为整条记录相等，纳入 registered_at；新增正反例覆盖未知/缺失字段与时间戳不符，并调整既有篡改/孤儿事件 fixture 保持满足事件 schema 后验证跨存储错误。
- 定向 `python3 -m unittest tests.test_session_check -v`，6 项通过；全量 `python3 -m unittest discover -s tests -f`，320 项全部通过。
- 下一步：为无 session register 事件的空 sessions 表确认允许存在其他合法 note/task 事件，并检查普通 register 事件的附加 message 拒绝行为已由精确 schema 覆盖；继续推进交付/跟进闭环中已裁决部分，不标 S1-READY。

## 第 176 小步：空会话表允许非登记黑板事件

- 新增 session check 正例：sessions.json 为空时，合法 note 及任务生命周期事件仍可存在并通过检查；同时确认对应任务层级检查通过。
- 追加未换行的残缺黑板记录后检查失败关闭，sessions 元数据保持不变，未尝试修复。
- 定向 `python3 -m unittest tests.test_session_check -v`，7 项通过；补跑被上次输入中断的全量测试，`python3 -m unittest discover -s tests -f`，321 项全部通过。
- 下一步：继续审视任务生命周期事件与 sessions 注册关联在报告/交付路径的边界；遵循既定事件类型，不自行新增交付字段，不标 S1-READY。

## 第 177 小步：生成只读任务进度报告

- 新增 `report` CLI，在同一只读项目锁快照内校验任务卡层级、生命周期与黑板链，再从任务卡状态和黑板最近 20 条事件生成 JSON stdout 报告；复用任务快照校验，保持 `task check` 行为不变。
- 新增 CLI 正例验证状态汇总、任务明细与黑板事件来自已校验数据且报告不写文件；反例验证黑板链损坏时无报告输出、不修复状态。
- 定向 `python3 -m unittest tests.test_report -v`，2 项通过；全量 `python3 -m unittest discover -s tests -f`，323 项全部通过。
- 下一步：等待报告持久化目标/格式裁决后接入 `.agent/reports`，继续验证交付报告与黑板事件的一致性，不标 S1-READY。

## 第 178 小步：报告黑板事件窗口边界

- 新增 25 条合法黑板事件的报告边界用例，确认总数仍为 25，recent_events 只保留时间顺序最新的 20 条（第 6 至第 25 条）。
- 报告 CLI 对历史链只读，测试以文件快照确认不会改写黑板、链头或其他项目文件。
- 定向 `python3 -m unittest tests.test_report -v`，3 项通过；全量 `python3 -m unittest discover -s tests -f`，324 项全部通过。
- 下一步：补初始化空项目的零任务/零事件报告边界；报告持久化目标与格式仍待裁决，不标 S1-READY。

## 第 179 小步：报告空项目零计数边界

- 新增初始化后空项目的 CLI 正例，确认任务总数、各状态计数、黑板事件总数与最近事件均为空/为零，且报告不创建文件。
- 定向 `python3 -m unittest tests.test_report -v`，4 项通过。首次全量测试中 `test_normal_marker_loads` 因安全读取元数据比较失败；该用例单独重跑通过，随后 `python3 -m unittest discover -s tests -f` 全量重跑，325 项全部通过。
- 下一步：验证任务卡状态与生命周期历史不一致时报告拒绝且不输出部分结果；报告输出目标/格式仍待裁决，不标 S1-READY。

## 契约疑问

- 已关闭：DECISIONS.md 12 已裁决报告路径与格式，本次实现文件与 stdout 一致的原子持久化，不再等待裁决。
- 已关闭：DECISIONS.md 10/11 已裁决错误字段与 watchdog 范围，本次补校验与判定留痕；owner 路由及父会话升级明确归 S2/S4，不作为 S1 阻塞。
