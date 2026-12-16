# PROGRESS

- 状态：进行中，已完成第 17 小步：任务 pause/resume note 门。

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

## 契约疑问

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
