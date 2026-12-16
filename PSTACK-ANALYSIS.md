# pstack 拆解分析（2026-12-16，只读调研，未安装）

## 1. pstack 是什么

一句话：Cursor 官方 plugins 仓库里 poteto（Lauren Tan）的一套个人工程
技能包——一个主入口技能按 playbook 路由任务，靠 24 条原则 + 验证纪律
让并行 agent 产出可信代码，目标是「写得更少、质量更高」而非吞吐量。

结构（已核对原文，与用户概要基本一致，出入见下）：
- 主入口 `/poteto-mode`：读需求 → 匹配 22 个 playbook 之一 → 把 playbook
  步骤原样抄进 todo list → 按步骤路由到其他技能。无匹配或大型无人值守
  任务路由到 `figure-it-out`（现场设计 playbook）。
- 技能表 36 个具名技能 + 24 条原则技能 = 60 个技能目录。
- 24 条原则五组：core **10 条**（用户概要写 9 条，实为 10，含
  build-the-lever）、architecture 6、verification 5、delegation 2、meta 1。
- 2 个 subagent：`poteto-agent`（委托包装器，开工前完整读 poteto-mode，
  用 generalPurpose 替代会漂移）、`comment-sicko`（只读注释审查）。
- 附带 dormant 的 benny automation pack（Slack 工单分诊→复现→修复，
  Cursor automations 专属，不注册为技能）。
- 有 Claude Code 适配：marketplace 安装、命令加 `/pstack:` 前缀、
  `harness/pstack/` 是生成副本，CI 校验生成副本不过期；Cursor 专属步骤
  （bugbot/automations）在 Claude Code 跳过并一行注明。
- 立场原文：「i don't believe in planning. the best spec is code.」
- README 自述 Meta/Netflix/Cursor/react core team，未提其他任职。
- 版本号 v0.15.51 与 fork 的 stars 数未在本次打开的页面上核实；
  verification-skill-example 页面显示 310 stars（概要写 307，量级一致）。

与我们项目的根本差异：pstack 是**单人操作者的技能层**（人敲命令、
agent 在一个会话里路由 playbook、spawn 子 agent），没有常驻 Router、
没有事件触发与授权模式、没有持久化任务卡/黑板状态机；我们是
**全自动化流水线 + 多级会话 + 代码约束工具包**。所以借的是它的
纪律与机制，不是它的形态。

## 2. 元素拆解表

| 元素 | 解决什么问题 | 我们现状 | 建议 |
|---|---|---|---|
| /correct：错误类别挖掘（出现两次才算一类）→ 最高层修复（架构→类型/lint/CI→测试→文档最后）→ 规则↔执行者对照表常驻指令文件，规则已存在却无执行者=复发，同变更内升层修复；错误类不可能再发生就删规则 | 同类错误反复靠人纠正 | 有代码约束清单，但无「从历史挖错误类」的回路，也无对照表 | **直接采用**（机制）：对照表进 spec.md + CLI 校验表完整性；复盘环节加 correct 流程 |
| /correct 的证明要求：每个新检查必须在真实历史错误上先失败一次；例外写在违规行上，带理由+过期日+人工批准 | 检查写了但从未证明能拦 | evidence 门只要求测试命令+退出码 | **直接采用**：校验器正反例之外，新增规则须附「历史错误样本」；例外登记格式照抄 |
| /no-prose：逐条 claim 分类（复述代码/可机械强制/不可约判断）→ 可强制的换成代码后删原文不留副本 → 存活文本盲测消融（预注册淘汰规则、3 副本、A/B/C 三条件、查 transcript 实际打开了什么、盲评） | agent-facing 文档膨胀、规则靠自觉 | spec.md 详细规范优先，无瘦身机制 | **改造采用**：分类+转换+删副本直接用；盲测消融成本高，降为里程碑级（如 M3 集成后对 spec.md 做一次），不进日常流水线 |
| encode-lessons-in-structure：同一指令写第二遍时编码成 lint/标志/运行时检查/脚本 | 规则靠重复叮嘱 | 已是我们的核心主张 | **直接采用**为规范总则原文表述，与 correct/no-prose 组成闭环 |
| autonomous run：开工前把退出条件写成可检查谓词；事件 watcher + 长心跳兜底的唤醒机制；每轮最小变更、验证谓词、无帮助的变更回滚；平台期不许停、不许放宽谓词宣布胜利；死胡同才上报 | 无人值守长任务跑偏/假完成/空转 | 有 Watchdog 与验证门，但任务卡 acceptance 是字符串，无「谓词」形式化；无回滚纪律 | **直接采用**：acceptance 升级为可检查谓词（命令+期望）；唤醒机制与我们巡检/事件触发同构，可互补 |
| autopilot-full：授权范围先行（grant 只覆盖队列内，队列外停在 merge-ready）；一 PR 一 owner 全程负责；「假设 VM 会死」——尽早推送、决策日志、记录每个子 agent 的 id/状态/stuck-after 时长供根层探活；验证 swarm 从未写过代码、只认 head SHA、后续变更按重大程度决定复验规模；根层每小时审计 tick：按副作用而非状态文本判断卡死，卡死立即替换不等停止落地；放宽门禁需验证者证明+根层 countersign，owner 不能自批；operator 一声停=全员零写入 | 多 agent 并行交付的信任与失控 | 有分派/验证门/Watchdog 雏形，但无 owner 全程负责、无 stuck-after 探活标准、无 countersign、无紧急停止协议 | **改造采用**（多条 P0，见 §3）：这是与我们自动化流水线最对口的一份 playbook |
| pause safely：安全边界停、wip 提交、resume note 写到上下文外（意图/进度/已验证/下一步/关键文件/gotchas），有决策日志就指向它不复制 | 暂停后冷启动接不上 | 有黑板+PROGRESS，但无标准暂停协议 | **直接采用**：定义暂停事件与 resume note 格式，CLI 可校验字段齐全 |
| session pickup：先读旧 trail 不重做；重构运行状态；done vs pending 对照命名 resume point；继承的结论要在真实产物上复验，自报通过不算证明；长 transcript 交子 agent 压缩 | 接力时重复劳动或盲信前任 | 有同会话接力与黑板，但跨会话接管无协议 | **直接采用**：写成一级/二级接管规范；「不重做+复验结论」与 prove-it-works 配套 |
| hillclimb：指标+方向+停止谓词（目标配最少迭代数防幸运早胜）；测量 harness 先证明灵敏度再冻结；decision.tsv 一行一尝试（假设/前后/裁决）；一次一假设、超噪声且回归门绿才接受、否则全回滚；平台期换类别不降谓词 | 指标优化靠感觉、赢了说不清 | 指标只有复盘类（耗时/缓存率等），无指标驱动任务类型 | **改造采用**：作为一种任务卡类型（metric 字段+冻结 harness 命令+decision 记录进黑板），P1 |
| create-verification-skill：访谈仓库而非用户（surface/run/drive/observe/isolate）；生成项目内 verify 技能（Launch/Doctor/Drive/Evidence/Cleanup/Helpers）；feature map 一功能一文件、四问固定结构；生成后必须真跑一遍才算交付，cleanup 不许吃掉证据 | 项目没有脚本化验证手段，agent 只能自报 | 验证门要求 evidence，但 evidence 怎么产生无标准 | **改造采用**：我们的包应带 verify 模板（.agent/verify/），evidence 标准照抄其 Evidence 一节；feature map 作为可选件 P1 |
| formal verification：测试够不着的竞态/状态机/解析器验一条性质；检查必须能失败（在破坏变体上演示）；发现问题不许弱化性质求过；诚实声明覆盖范围；覆盖记录+sync commit 随代码走 | 状态机类 bug 测试漏检 | 我们自己的任务状态机/黑板哈希链正是这类 | **改造采用**：不引入 TLA+/Lean（违纯标准库），但借「性质清单+破坏变体测试+覆盖记录」：对状态机做穷举转移测试即等价物，P1 |
| show-me-your-work：决策日志 TSV（ts/phase/decision/why/evidence/result），evidence 是指针不是散文；只追加、错了用新行 supersede；run 的 start 行标记接力边界；收尾对照 transcript 审计日志真实性；跨厂商模型复核 trail，回复带 Attention 节 | 无人值守后人无法复盘信任 | 黑板是事件流，无决策语义与审计 | **改造采用**：黑板加 decision 事件类型（字段照抄）；审计与跨模型复核进复盘环节，P0/P1 |
| playbook 路由：任务先分类匹配 playbook，步骤原样进 todo；无匹配→figure-it-out 现场设计可审计 playbook；触发器表（什么情况路由到哪个技能）写死在主入口 | agent 自由发挥、无标准动作序列 | 任务卡状态机管生命周期，但「这类任务该按什么步骤做」无规定 | **改造采用**：任务卡加 playbook 字段（枚举：调查/修 bug/功能/重构/无人值守/接管/暂停…），步骤清单随卡生成、黑板记录步骤完成；不照搬 22 个，取与自动化相关的子集 |
| poteto-agent 包装器：子 agent 开工前必须完整读主规范，kickoff 第一行固定为读 worker 文件；用通用 agent 替代会漂移 | 委托出去的 agent 不守规矩 | 入口文件引用 spec.md，但无强制首读与校验 | **改造采用**：二级会话登记时黑板须有 spec 已读确认（spec 版本号+哈希），CLI 校验——把「读规范」从自觉变代码约束 |
| never-block-on-the-human + Autonomy 节：可逆工作直接做、事后呈现；不可逆写（force-push 共享分支/部署/删数据/对外消息）永远暂停；「别停/去睡觉」类指令=持续授权 | agent 动不动请示打断自动化 | 授权模式 off/observe/auto 已覆盖大半，但可逆/不可逆分界未定义 | **直接采用**：补进授权规范——auto 模式下可逆动作免请示清单、不可逆动作永远升级清单 |
| guard-the-context-window：bulk 交子 agent，主线程只留摘要；文件指针代替内联上下文；fresh subagent 默认（修复轮/重试给新 agent+原 brief+历次指令+前任报告），仅当状态搬不动才 resume | 主会话上下文爆炸、接力状态纠缠 | 主会话常驻 Router 已有此意，但无明文规则；我们 ziro 轨是同会话接力（为缓存），与 fresh 默认相冲突需取舍 | **改造采用**：主会话/一级适用；二级执行层保留同会话接力保缓存，但在规范中写明两种模式的适用条件 |
| make-operations-idempotent / separate-before-serializing-shared-state / boundary-discipline / model-the-domain | 崩溃重试、并发写、校验散落 | 契约已有原子写+文件锁设想，未成原则 | **直接采用**为 spec 原则条目，并各配一条可校验规则（如 CLI 命令重复执行结果一致的测试） |
| sequence-verifiable-units / prove-it-works / test-behavior-not-implementation / explain-the-number / attack-the-premise / fix-root-causes | 验证纪律 | evidence 门部分覆盖 | **直接采用**为验证门规范条文；explain-the-number 对应我们巡检/指标汇报（数字先解释限制因素再报） |
| swarm/arena/interrogate：N 并行分片汇总 / N 并行同题取优 / 多模型挑错只留可证明的发现 | 单 agent 盲区 | 四轨并行是分片型；验证门无独立挑错 | **改造采用**：interrogate 模式进验证门（审查会话与执行会话隔离、发现须附失败运行证据）；arena 不采用（成本高，与额度目标冲突） |
| 角色→模型映射（setup-pstack）：按角色选模型、预算档位、失败两次才升级到贵模型、slug 被拒永不再传 | 模型乱用、成本失控 | 我们是多站轮换（ziro/chat/zuiquan），无角色映射 | **改造采用**：映射表改为角色→站点/模型（主会话决策用强模型、二级执行用 ziro 攒分、验证用另一站交叉），失败升级规则照抄，P1 |
| reflect / automate-me：长任务后把配方沉淀成技能修改；从历史 transcript 挖掘个人 mode | 经验不沉淀 | 复盘环节有指标无沉淀动作 | **改造采用**：复盘输出必须落为规范/模板/校验器的具体修改提案（与 correct 闭环），P2 |
| in-your-own-words / sharpen / reframe / bro / ketchup | 沟通质量 | 非自动化核心 | **不采用**（ketchup 的「等待你的事项可从回复直接决策」可借给巡检汇报格式，P2） |
| benny automations / control-cli / control-ui / deslop | Cursor 生态专属 | 通用性要求冲突 | **不采用**；但 benny 的「工单分诊→复现→带证据修复」流程形状可参考触发→评估环节 |
| 注释审查 comment-sicko、no-comments | 代码注释膨胀 | 非核心 | **不采用**（P2 可选） |

## 3. 落地映射（按 track）

### track1 规范核心 + 校验库
- P0 spec.md 新增「规则↔执行者对照表」章节：每条规范标注执行者
  （校验器函数/CLI 命令/测试/仅判断），无执行者的规则显式标记；
  agentspec_core 加对照表完整性校验（规则 id 唯一、执行者引用存在）。
- P0 授权规范补可逆/不可逆分界清单（never-block-on-the-human +
  Autonomy 节），与 off/observe/auto 组合成授权矩阵。
- P0 acceptance 从字符串升级为可检查谓词 schema（命令+期望退出码/
  输出匹配），校验库加谓词格式校验（autonomous run 退出条件）。
- P1 原则条目入 spec：encode-lessons-in-structure、idempotent、
  separate-before-serializing、boundary-discipline、
  sequence-verifiable-units、prove-it-works、explain-the-number，
  每条配「触发条件+可校验落点」，不写散文。
- P1 任务卡加 playbook 字段枚举与步骤模板定义（取子集：调查/修 bug/
  功能/重构/无人值守/接管/暂停/指标爬山）。
- P2 hillclimb 任务类型 schema（metric/harness 命令/停止谓词/最少迭代）。

### track2 CLI 约束
- P0 `pause` / `resume` 命令：暂停写 resume note（字段校验：意图/
  进度/已验证/下一步/关键文件/gotchas），resume 读 note+黑板重构状态
  并输出 resume point（pause safely + session pickup）。
- P0 紧急停止：`stop` 写零写入标记，CLI 所有写命令检查标记并拒绝，
  `release` 解除（autopilot-full 第 7 步）；与现有 STOPPED 机制合并。
- P0 例外登记：校验豁免必须带理由+过期日+批准人，过期例外 check 报错
  （/correct 例外格式）。
- P1 `correct` 辅助命令：从黑板 blocked/review 打回事件统计错误类别
  （出现≥2 次列出），输出待升层修复清单。
- P1 playbook 步骤生成：建卡时按 playbook 展开步骤清单，步骤完成
  逐项打勾进黑板，未完成步骤不许 review。
- P2 `no-prose` 盘点命令：列 agent-facing 文件字节数与 claim 分类
  占位，供里程碑瘦身用。

### track3 适配模板 + 安装器
- P0 入口模板加「首读确认」：会话启动先读 spec.md 并登记版本号+哈希
  到黑板，未登记者 CLI 拒绝其任务操作（poteto-agent 包装器代码化）。
- P0 模板补授权规则示例：observe/auto 配置、可逆免请示清单、
  不可逆升级清单的写法。
- P1 verify 模板：.agent/verify/（Launch/Doctor/Drive/Evidence/
  Cleanup 骨架 + feature map 目录与四问模板），install.py 可选安装。
- P1 角色→站点/模型映射表模板（主会话/一级/二级/验证四角色，
  含失败两次升级规则）。
- P2 巡检/汇报模板借 ketchup：等待决策事项逐条可直接回复决策。

### track4 黑板 / 验证门 / 指标
- P0 黑板加 decision 事件（decision/why/evidence 指针/result，
  show-me-your-work 字段），只追加、supersede 用新事件引用旧事件。
- P0 Watchdog 探活标准：每会话登记 stuck-after 时长，判定看副作用
  （黑板新事件/文件变更）不看状态文本；卡死替换不等旧会话停止确认
  （autopilot-full 根层 tick）。
- P0 验证门独立性：审查者不得是任务 owner 本人（会话名校验），
  打回必须附可复现失败证据（命令+输出），无证据打回无效
  （swarm/interrogate「只留可证明的发现」）。
- P1 门禁放宽 countersign：放宽验收/加白名单须验证会话证明+主会话
  countersign 事件，owner 自批无效，gate.py 校验。
- P1 复盘审计：对照黑板与任务卡检查 decision 事件证据指针可解析、
  谓词状态与 evidence 一致，输出 Attention 清单。
- P2 指标加 explain-the-number 字段：每个汇报数字附限制因素说明；
  hillclimb decision 记录并入黑板事件。

## 4. 冲突与取舍

1. **「best spec is code」vs 详细规范优先**：pstack 作者不信 planning、
   规范即代码；青木明确要求详细规范。取舍：规范照写，但用 no-prose 的
   claim 分类约束它——每条规范必须标注执行者或标明是判断类，
   可强制的迟早换成代码并删原文。详细规范是过渡形态与判断类规则的
   载体，不是终点。这与「能用代码约束就用代码约束」一致。
2. **Cursor 绑定 vs 通用**：pstack 的 playbook 依赖 Cursor 的 /loop、
   cloud agent、Task 工具、模型 slug、automations。我们只借机制
   （谓词、owner、探活、countersign），实现全部落到纯标准库 CLI +
   文件状态，唤醒机制抽象为「事件 watcher 或心跳」由各 agent 适配层
   映射（cron/loop/hook）。
3. **playbook 路由 vs 任务卡状态机**：pstack 是会话内 todo 列表，
   无持久状态；我们是持久任务卡。取舍：playbook 降为任务卡的一个
   字段+步骤模板，状态机仍是骨架；步骤完成情况进黑板，
   不另建 todo 系统。
4. **fresh subagent 默认 vs 同会话接力保缓存**：pstack 修复轮给新
   agent；我们 ziro 轨同会话接力是为缓存命中与攒分。取舍：执行层
   保留接力，验证/审查层用 fresh 会话（独立性优先），规范写明。
5. **never-block-on-the-human vs 授权模式**：pstack 默认激进自治，
   我们默认 observe。取舍：激进程度由授权模式控制，auto 模式内
   采用 never-block，observe/off 不受影响；不可逆清单两边一致。
6. **单操作者技能 vs 常驻多级系统**：pstack 无触发/授权/票据概念，
   这部分继续以 DeepSeek Super-agent 为准，pstack 只补执行与验证纪律。

## 5. 来源链接

- https://github.com/cursor/plugins/tree/main/pstack （README 全文）
- https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/SKILL.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/correct/SKILL.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/no-prose/SKILL.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/autonomous-run.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/autopilot-full.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/session-pickup.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/pause-safely.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/hillclimb.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/create-verification-skill/SKILL.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/create-formal-verification-skill/SKILL.md
- https://github.com/cursor/plugins/blob/main/pstack/skills/show-me-your-work/SKILL.md
- https://github.com/poteto/verification-skill-example
- 未逐页打开：poteto/plugins fork（与主仓同源，概要已给）、
  autopilot-stack（README 摘要足够：autopilot-full 去合并版）、
  其余 playbook/技能（README 表格已核对）。
