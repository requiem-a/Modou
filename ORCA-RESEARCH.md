# Orca 产品研究报告

> 研究日期：2026-12-17。只读研究，未安装、未注册、未发探针。
> 背景：为 Modou（墨斗）——所有 agent 通用的全自动化开发流程工具包——寻找可借鉴元素。

## 0. 结论先行

名为 Orca 且与「agent 全自动化开发」相关的产品有两个强候选，性质完全不同：

1. **Stably AI 的 Orca（stablyai/orca）**——开源 Agent Development Environment（ADE），
   桌面+移动+远程的**多 agent 舰队指挥台**。2026 年 3 月发布，12 月已是 GitHub 现象级
   项目（189k star）。青木随口说「orca 这个产品」，**最可能指它**：声量最大、中文社区
   讨论密集（掘金、知乎式导航站、微信群二维码都进了 README），且与我们「多 agent 并行
   开发」的日常形态最像。
2. **VirtusLab 的 Orca（VirtusLab/orca）**——「Deterministic, AI-driven development
   flows」，用 **Scala 代码定义确定性开发流程**（plan→implement→review→PR），stage 即
   commit、可断点续跑。star 只有 211，声量小得多，但**设计哲学与 Modou 最接近**：
   「不要哄 agent，把要求写成代码」几乎就是墨斗的「能用代码约束就用代码约束」。

因此本报告双线：以 Stably Orca 为主对象深挖，VirtusLab Orca 作为对照深挖；
借鉴清单从两者合并映射到 Modou。

---

## 1. 消歧：叫 Orca 的主要产品

按与「agent 全自动化开发」相关性排序：

| # | 产品 | 是什么 | 相关性 |
|---|---|---|---|
| 1 | **Stably AI Orca**（stablyai/orca，orca.dev / onorca.dev） | 开源 ADE：并行跑 30+ 种 CLI coding agent 的指挥台 | ★★★★★ 主对象 |
| 2 | **VirtusLab Orca**（VirtusLab/orca，orca.virtuslab.com） | 确定性 AI 开发流程 DSL（Scala）+ CLI + skill | ★★★★★ 对照对象 |
| 3 | Microsoft Orca | 2023 年基于 Llama 微调的推理小模型家族 | 无关（同名模型） |
| 4 | GNOME Orca | 2006 年起的开源屏幕阅读器（无障碍） | 无关；注意它占用了 Linux 上 `orca` 命令名 |
| 5 | OrcaSlicer | 3D 打印切片软件 | 无关 |
| 6 | Plotly Orca | 已停更的图表导出工具，占 Homebrew `orca` cask 名 | 无关；安装陷阱来源 |
| 7 | MacStadium Orka | macOS 虚拟化（拼写 Orka） | 无关 |

同名混淆已被多篇评测专门提醒，包括 brew 陷阱（`brew install --cask orca` 装到 Plotly 的）
和 Linux 上 CLI 改名 `orca-ide`（与 GNOME 屏幕阅读器冲突）[1][2][3]。

**判断依据**：青木的语境是「研究 orca 这个产品」紧接在 Modou 开发与 ziro 循环恢复之后，
此前参考对象（magpie、DeepSeek super_agent、pstack）都是 agent 自动化相关项目；
Stably Orca 是 2026 年下半年该领域声量最大的新产品（12 月单周 +14k star 的报道多篇），
中文社区 11–12 月有大量介绍文。若他指的是 VirtusLab 那个，报告第 3 节同样覆盖。

---

## 2. 主对象：Stably AI Orca（ADE）

### 2.1 定位与目标用户

- 一句话：**「Bots inside your agent IDE. Open source. Bring your own everything.」**
  不卖模型、不卖 token、不托管计算；把你已有的 Claude Code / Codex / Grok 等订阅
  变成可编排的舰队 [4]。
- 自创品类 ADE（Agent Development Environment）：「IDEs were built for you.
  ADEs are built for you and your agents.」「Not a model. Orca runs agents you
  already use.」[1]
- 目标用户：同时跑 10–100 个 coding agent 的工程师 [1]；YC W22 公司 Stably AI
  （Lovecast Inc.，2022 年创立于旧金山）出品 [1][5]。
- 形态：Electron 桌面（macOS/Windows/Linux）+ iOS/Android 伴随 App + 远程运行时
  （Remote Orca Server / SSH 主机 / 每 worktree 一个云 VM，Vercel Sandbox、Fly、
  Modal）[4][6]。

### 2.2 核心机制与架构

**（a）一任务一 worktree 的隔离原语。** 每个 agent 在独立 git worktree 里工作，
自带终端与浏览器标签；官方六步：add → worktree → agent → watch → diff → ship。
同一 prompt 可扇出给 3–5 个 agent 各自解题，并排比 diff、合并赢家（「agent 赛马」）
[1][7]。隔离靠原生 git，不发明新协议，脱离 Orca 仓库照常可用 [7]。

**（b）「能在终端跑就能在 Orca 跑」。** 不做私有 agent 协议，逐个启动 CLI 进程并
跟踪其终端输出、diff、分支与状态；支持名单 30+（Claude Code、Codex、Cursor、
Copilot、OpenCode、Pi、Gemini、Kimi、Qwen 等）[4]。Chat UI 与原始 PTY 终端可
无损互切 [4][5]。

**（c）Orchestration 编排层（实验性，Settings → Experimental 后开启）。** 这是与
Modou 关系最紧的部分，核心模型五件套 [8][9]：

- **Run**：持久命名空间 + 协调者收件箱；本身不调度、不放置 worker。
- **Task**：带 spec、依赖（DAG）、状态枚举
  `pending/ready/dispatched/completed/failed/blocked` 的工作项。
- **Dispatch**：任务在某个终端上的一次尝试，是 `worker_done` 的生命周期权威；
  完成消息必须同时带 `taskId`+`dispatchId`，防止过期重试误关新派发。
- **Message**：类型化收件箱邮件（status/dispatch/worker_done/escalation/
  question/heartbeat/merge_ready/handoff/decision_gate），`check --wait` 阻塞等待、
  必须 `--ack` 确认，FIFO 重放直到 ack。
- **Decision gate**：协调者所有的阻塞式提问，任务挂起直到裁决；裁决结果注入下一次
  dispatch 的前导词，任务回到 `ready`。

协调者**被唤醒而非轮询**：worker 汇报/提问/停下时 Orca 唤醒协调者 [8][10]。
Worker 可再起 helper worker，嵌套深度默认 4（协调者 depth 0），超限拒绝
`nested_worker_depth_exceeded`；停父停子 [10]。权限提示默认只有真人能批；
可开「Let coordinators approve worker permission prompts」，此时协调者可带理由
批准，真人仍可见、先答者胜；拒绝必须附理由，worker 换路继续 [8]。
编排命令全走 `orca orchestration …` CLI，是对运行中 Orca runtime 的 RPC；
配套有给 agent 用的 orchestration skill（协调者纪律：只路由/汇总/提问，
不亲自改文件；review-only 的 worker_done 不授权协调者动手修）[9]。

**（d）Orca Bots（2026-11-19 上线，README 现以此为头条）。** 常驻 bot 住在某台
机器的一个文件夹里，有名字、目的，记忆是纯 Markdown（`SOUL.md`/`MEMORY.md`）；
从 Slack/Linear/GitHub/Gmail/日历/定时/webhook 接活，产出经测试的 PR [4][6]。
安全文档开篇明说：bot 以你的身份、你的权限工作，能读文件、跑命令、在 GitHub 上
以你名义评论/审查/推送；建议给频道用的 bot 开审批、收紧权限 [6]。

**（e）收口闭环。** 状态看板、diff 行级批注批量发回 agent、CI 失败检查与 PR
review 评论一键回喂 agent 修复、worktree 一键清理 [4][7]。另有 Design Mode
（点选浏览器元素抓 HTML/CSS/截图进 prompt）、用量/账号切换、Automations 定时
prompt、插件系统、Computer Use [4]。

### 2.3 开源、定价、成熟度

- **MIT 开源，免费，无付费层、无登录、无按席收费**；成本在你自己的 agent 订阅，
  且并行会成倍放大账单 [4][6][11]。官网无 pricing 页 [12]。
- 仓库 2026-03-17 创建；2026-12-17 实查：**189,351 star、12,211 fork、
  33,740 commit、1,072 个 release**，MIT [4]。增长轨迹：8 月约 42.8k star
  [12]，10 月中约 94.8k [11]，12 月初 155k+（单周 +14k）[6][11]——增速本身
  值得存疑（见第 5 节）。
- 「ship daily」，changelog 即功能清单；版本 v1.4.x 高频迭代（12-09 已 v1.4.301）
  [4][7]。原生 Chat 仍标 experimental，编排层亦 experimental、命令面「够稳可
  建 skill，但 flag 名还可能变」[9][10]。

### 2.4 与同类差异

- vs Cursor/Windsurf/Copilot：它们是捆绑模型订阅的一体化 IDE；Orca 无模型、
  无补全，只是多 agent 指挥台，Cursor CLI 在里面只是一个 worker [1][7]。
- vs Devin：Devin 是封闭的一体化 AI 程序员；Orca 是开放编排外壳，自由组合
  agent [7]。
- vs Conductor/cmux 等多 agent 管理器：Orca 的差异点在编排层原语（Run/Task/
  Dispatch/Gate）+ Bots + 移动端人工闸口 + 远程运行时的一体化 [1]。
- 本质评价（中文指南）：价值在「收口」不在「并行」——开几个终端谁都会，
  状态看板+批量批注+一键清理的闭环才是省事处 [7]。

---

## 3. 对照对象：VirtusLab Orca（确定性流程）

### 3.1 定位

「Deterministic, AI-driven development flows」：用普通代码（Scala 3 脚本，
scala-cli 运行）**编程式定义**开发工作流，agent 只负责写代码。README 的纲领句：
「想让 AI 生成的代码永远被另一个 agent 审查，不要哄 agent，把要求写进代码；
不要在格式化、提交、开 PR 上浪费 token——普通脚本就能干。」[13]
单人开发者工作流定位；团队版是其商业平台 Visdom [13]。

### 3.2 核心机制

- **flow 即脚本**：循环、条件、辅助函数由代码决定流程，不靠 agent 判断 [14]。
  角色（planning/coding/review）与所用 harness（Claude/Codex/OpenCode/Pi/
  Gemini）在 settings 里配，flow 不写死厂商 [14]；可交互跑，也可无头跑，
  还提供 skill 让 coding agent 把活委托给 Orca（Claude Code 插件 / Pi 包）[13]。
- **stage = 提交单元 = 恢复单元**：每个 `stage(name)` 完成即 commit，进度日志
  `.orca/runs/` 与代码同 commit 入库，两者不可能漂移；同 prompt 重跑自动跳过
  已完成 stage 并复用记录结果，从第一个未完成 stage 续跑。结束时删日志、开 PR。
  副作用（push/写文件/发 GitHub/跑 agent）只能发生在 stage 内 [14]。
- **agent 只编辑文件**：被明确告知不许 commit/push/切分支，流程决定编辑的去向
  [14]。
- **审查是代码**：内置 `implement.sc` = 规划成任务 → 每任务实现 +
  `reviewThenFix`（一轮审查+一轮修复，返回未关闭 findings）→ 全量
  `reviewAndFixLoop`（看整个 run 的 diff，`maxFixTurns` 上限，未关闭项进
  PR 正文）→ `openPrIfGitHub`。审查者集合、lint/format 命令按项目配置；
  session 以「名字+所在 stage」为键，崩溃/续跑后存活 [14][15]。
- **授权姿态**：默认工具全开、自动批准（`ToolSet.Full`/`AutoApprove.All`），
  README 醒目警告必须在沙箱/VPS 里跑，或在 flow 里收窄工具 [13]。

### 3.3 开源与成熟度

Apache-2.0；仓库 2026-05-03 创建，2026-12-17 实查 **211 star、20 fork、
755 commit、29 release**，文档站 orca.virtuslab.com + ADR 目录 [13]。
小而新，但工程完整度（文档、ADR、内置 flows、skill 分发）高于其声量。

### 3.4 两者对照

| 维度 | Stably Orca | VirtusLab Orca |
|---|---|---|
| 本体 | 桌面 ADE + 移动 + 远程运行时 | CLI + Scala DSL + skill |
| 流程由谁决定 | 协调者 agent（LLM）+ 人工闸口 | 确定性代码，agent 只填肉 |
| 隔离 | 一任务一 git worktree | 一 run 一 feature branch，stage commit |
| 多级 | 协调者→worker→helper（深度≤4） | 角色分工（plan/code/review），无层级树 |
| 状态 | runtime 内 Run/Task/Dispatch + 收件箱 | 进度日志与代码同 commit |
| 授权 | 真人批权限，可下放协调者 | 默认全自动批准，靠沙箱兜底 |
| 审查 | diff 批注回喂、CI/PR 评论回喂 | review-then-fix 循环写死在 flow |
| 商业 | MIT 免费，YC 公司，无付费层（暂） | Apache-2.0，咨询公司，团队版 Visdom 商业化 |

---

## 4. 对 Modou 的可借鉴点（逐条映射）

标注：**借鉴**=建议吸收机制（非照搬实现）；**不借鉴**=明确舍弃及理由。

### 4.1 全自动化流程（第一优先级）

1. **借鉴（VirtusLab）：stage=commit=恢复单元，进度日志与代码同 commit。**
   我们复盘的痛点正是运行时重启带停、状态与代码漂移。Modou 的黑板/任务卡若能
   锚定到 git commit（每阶段完成即提交，日志随代码入库），断点续跑就从「靠
   supervisor 记忆」变成「读日志跳过已完成阶段」。这是两个 Orca 里对我们
   价值最高的一条。
2. **借鉴（VirtusLab）：副作用只能发生在 stage 内；agent 只编辑、不提交。**
   把 commit/push/PR 从 agent 手里收归流程代码，直接对应我们的验证门与
   「审查者≠owner」：写代码的人无权把代码送进主干。
3. **借鉴（Stably）：协调者被唤醒而非轮询。** 我们的巡检是 15 分钟轮询 +
   静默规则；事件驱动唤醒（worker_done/escalation/question 三类）能同时解决
   「指标劣化靠人问」与「无变化汇报打扰」——只在有事时出声。
4. **借鉴（Stably）：Bots 的触发面清单**（Slack/Linear/GitHub/Gmail/定时/
   webhook → 建票），与我们 AUTOMATION.md 的「触发→评估授权→建票」一一对应，
   可作为触发器枚举的现成参照；但 bot 记忆用纯 Markdown（SOUL/MEMORY）与我们
   黑板哈希链的防篡改取向不同，记忆层可借、审计层不借。
5. **不借鉴（Stably）：桌面 GUI + 移动 App 形态。** Modou 是拷进任何项目的
   规范+代码包，不做客户端；人工闸口我们用审批卡/PR 过目实现即可。

### 4.2 多级会话（主会话/一级/二级）

6. **借鉴（Stably）：嵌套深度硬上限 + 停父停子。** 我们三级命名是规范约束，
   Orca 把深度做成 runtime 拒绝（`nested_worker_depth_exceeded`）——正是
   「规范→代码」的一例：二级会话再派生应在注册时被代码拒绝，而非靠自觉。
7. **借鉴（Stably）：协调者纪律成文**（只路由/汇总/提问、不亲自改文件；
   review-only 完成不授权协调者动手）。与我们「主会话不写业务代码」同构，
   其 skill 文本的边界表述可作 spec.md 措辞参照。
8. **不借鉴：任意深度 worker 树。** 我们固定三级是有意的（可审计、可命名），
   Orca 的深度 4 泛化树会稀释会话命名与责任归属。

### 4.3 代码约束 / 任务卡 / 状态机

9. **借鉴（Stably）：Dispatch 作为一次尝试的权威，`taskId+dispatchId` 双键
   完成。** 我们的任务卡状态机缺「尝试」这一层：重试、过期 worker 误报完成
   正是复盘里竞态类问题的温床。给 claim 加 attempt id、done 必须带 attempt，
   是低成本高收益的补强。
10. **借鉴（Stably）：Task 状态枚举含 `ready`（依赖已满足）与 `blocked`
    （等裁决）分离。** 我们 pending→claimed 之间其实混了「等依赖」与「可领」
    两态；拆出 ready 让调度器可纯代码判定可派发集合。
11. **借鉴（VirtusLab）：类型化 flow 脚本的反馈速度**——流程写错在编译/校验期
    报错而非运行期。对应我们：任务卡/黑板 schema 校验前置到 create/claim，
    已在做；可再加「流程定义文件」的静态校验（阶段图无环、每阶段有验收谓词）。
12. **不借鉴（VirtusLab）：Scala DSL 本体。** Modou 坚持纯 Python stdlib
    单文件可拷；借的是「流程即代码」的思想，落地形态应是我们的 JSON 任务卡+
    Python 校验，而非引入 JVM/scala-cli 依赖链。

### 4.4 授权

13. **借鉴（Stably）：权限批准的下放开关 + 先答者胜 + 拒绝必附理由。**
    对应我们 off/observe/auto 三档：auto 档可细化为「一级会话可批二级的
    常规权限、真人仍可见可抢答」；拒绝附理由且 worker 换路继续，避免一拒
    全停。不可逆操作仍须真人 approved_by（DECISIONS.md 已定，不动）。
14. **不借鉴（VirtusLab）：默认全自动批准+沙箱兜底。** 与我们 observe 默认、
    不可逆必真人批的取向相反；其警告文案倒是提醒：auto 档必须与沙箱强度
    绑定声明，写进 spec。

### 4.5 验证门 / 审查

15. **借鉴（VirtusLab）：reviewThenFix 与 final review 分工**——每任务一轮
    审查+修复（便宜、快），全量再跑 reviewAndFixLoop 直到审查者满意或
    maxFixTurns 耗尽，未关闭 findings 必须写进 PR 正文。对应我们 S 阶段 PR：
    「未关闭问题清单进 PR 描述」应成硬规则，gate.py 可校验 PR 描述含该节。
16. **借鉴（Stably）：CI 失败/PR 评论自动回喂 owner agent 修复**，而非
    协调者或真人转述。与我们「打回附可复现证据」合并：证据自动附、回喂
    自动达，真人只看最终闸口。
17. **借鉴（Stably）：扇出赛马作为验证手段**——同一任务多 agent 并行、比
    diff 择优。适合高不确定任务（方案探索），不适合常规流水线（成本成倍）；
    可作为任务卡上的可选策略字段，而非默认。

### 4.6 黑板 / 消息

18. **借鉴（Stably）：类型化消息 + 阻塞等待 + ack 重放。** 我们黑板是
    append-only 事件流，缺「消费确认」语义；给 decision/escalation 类事件加
    ack 机制（未 ack 的裁决请求在巡检时强制出声），正好补复盘第 5 条
    「静默规则缺阈值强制出声的对偶」。
19. **借鉴（Stably）：Decision gate 的完整语义**——提问即挂起任务、裁决
    注入下一次派发前导、任务回 ready。我们的契约疑问积压 11 条无人裁决，
    本质就是缺 gate 原语：疑问应是阻塞式一等公民，而非 PROGRESS.md 里的
    一行字。
20. **不借鉴：runtime 内存态收件箱。** 我们的黑板落盘+哈希链在可审计性上
    更强；借消息类型学，不借存储形态。

### 4.7 网关路由 / 多站点

21. **借鉴（Stably）：「能在终端跑就能跑」的 harness 无关层 + 用量/账号
    面板。** 我们三站（chat/zuiquan/ziro）轮换靠 runner 硬编码；Orca 的
    「agent 清单+用量可见+账号切换」提示网关层应把站点做成注册表（能力、
    额度、并发、健康度），调度按注册表选站——与 M5 网关路由方向一致。
22. **不借鉴：BYO 订阅的凭据透传形态。** 我们 key 只存安全连接器、运行时
    注入的红线不变；Orca 把订阅凭据交给各 CLI 直连的做法在我们的多站点
    第三方 key 场景下风险更高。

### 4.8 隔离与执行环境

23. **借鉴（Stably）：一任务一 worktree 替代一轨一目录。** 我们四轨各占
    目录、共用同一工作树提交，曾出现 git add 撞临时文件的竞态；worktree
    隔离让每轨有独立分支与索引，PR 拆分也天然成立。S2 集成时值得评估
    把 track 目录迁到 worktree。
24. **借鉴（Stably）：远程运行时保活**（笔记本合盖任务不死）——对应我们
    运行时重启带停 supervisor 的老问题；机制上我们靠巡检恢复，长期应靠
    「状态落盘+自恢复」而非换机器。

---

## 5. 风险与存疑

1. **star 增速异常**：Stably Orca 2026-03 创建，8 月 42.8k、10 月 94.8k、
   12 月初 155k、12-17 实查 189k [4][6][11][12]。半年 189k 超过绝大多数
   十年老项目；多篇「评测」实为 SEO/导航站内容（中文导航站文案明显营销化，
   如「4 小时变 45 分钟」无出处实测 [16]）。star 不能当成熟度证据。
2. **编排层仍 experimental**：命令面可能变、面板开关曾临时不可用 [8][10]；
   Bots 2026-11 才上线，安全模型是「以你的身份全权限」，官方自己警告
   频道 bot 须收紧 [6]。把 Modou 的授权设计对标一个实验层要留余地。
3. **无商业模式**：MIT 免费、YC 公司、无付费层 [11][12]——可持续性靠融资，
   未来加付费/改协议的历史先例在同类产品里不少；我们只借机制不依赖其
   服务，此风险可控。
4. **成本放大被低估**：并行扇出+协调者+审查多轮，token 账单成倍 [6][11]；
   与我们 ziro 额度/并发的现实约束冲突，赛马只能是可选策略。
5. **VirtusLab Orca 体量小**：211 star、单人工作流定位、团队能力在其
   商业版 Visdom [13]；Scala 生态对多数团队是门槛。其 stage/commit 机制
   经文档与代码结构互证，可信度高于其声量，但长期维护看 VirtusLab 意愿。
6. **信息来源分层**：仓库元数据（star/license/创建时间）为 2026-12-17
   直接实查，可信；机制描述以官方 README/文档/skill 为据 [4][8][9][13][14]；
   第三方评测（indie-machine、pyshine、中文导航站）多未实跑或带营销，
   本报告只用其转述的官方信息并已标注。未安装实测，两者实际手感、稳定性、
   编排层真实完成率均为未知项。
7. **同名风险**：若青木指的其实是 VirtusLab Orca，则第 2 节为背景、
   第 3 节为主对象，借鉴清单结论不变（已合并映射）。

---

## 6. 来源

[1] https://blog.funq.kr/en/blogs/orca-ade-20260729-v01
[2] https://agentpedia.codes/blog/multiple-coding-agents-same-repo-worktrees-context
[3] https://theaileaderboard.org/posts/orca-guide
[4] https://github.com/stablyai/orca （2026-12-17 实查仓库页与 README）
[5] https://indie-machine.com/posts/orca-agentic-ide-parallel-worktrees-review
[6] https://corei10.com/tag/ai-coding-agent/
[7] https://kevinalliswell.github.io/posts/orca-agent-ide-guide/
[8] https://github.com/stablyai/orca/blob/b0b896622307b3bbd74ffdbb8e6f9133f76a214f/docs/site/content/docs/cli/orchestration.mdx
[9] https://pluginbench.com/skills/stablyai/orca/orchestration
[10] https://www.mcgrinsey.com/magazin/orca-agents-orchestrate-the-editor/
[11] https://explainx.ai/blog/orca-stablyai-open-source-agent-orchestrator-worktrees-mobile-guide-2026
[12] https://github.com/ciferateam/awesome-agents-team/blob/HEAD/products/orca.md
[13] https://github.com/VirtusLab/orca （2026-12-17 实查仓库页与 README）
[14] https://orca.virtuslab.com/latest/getting-started/how-it-works.html
[15] https://orca.virtuslab.com/latest/authoring/tutorial.html
[16] https://yourwayai.github.io/tools/wx_20261130234311.html
[17] https://juejin.cn/post/7718062430715445288
[18] https://en.wikipedia.org/wiki/Orca_%28assistive_technology%29
