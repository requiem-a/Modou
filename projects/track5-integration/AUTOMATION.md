# AUTOMATION — 全自动化流程（项目重点，2026-12-16 青木修正）

参考 DeepSeek Super-agent（dsh-superagent-prototype）：
常驻 Router + 隔离 Worker、事件驱动、授权模式、Watchdog、
「尽可能少占用人的注意力，尽可能多交付价值」。

## 重点排序
1. **全自动化流程**（最重要）：从触发到交付无人值守闭环
2. 多级 agent 机制（主会话/一级/二级）：实现自动化的组织方式
3. 通用规范与代码约束：保证流程不跑偏

## 自动化流水线（规范与代码都要覆盖）
触发（消息/issue/CI/定时/文件变化/规则匹配）
→ 评估与授权（off=只接明确指令；observe=只记录 would-accept 不执行；
  auto=评估通过自动开工；默认 observe，规则由人预先写明）
→ 建票（任务卡：目标/验收标准/授权依据）
→ 分派（主会话→一级→二级，会话命名规则见 CONTRACT.md）
→ 执行（隔离目录、每步工具、每小步测试）
→ 验证门（测试 evidence + 审查，不过自动打回重试，超限升级）
→ 交付（报告/PR/产物 + 黑板留痕，标明自动化来源）
→ 跟进直达（后续消息直接路由到原 worker 会话，不经主会话转发）
→ 复盘（指标：耗时/重试/缓存率/工具率/人工介入次数）

## 常驻与自愈
- 主会话是常驻 Router：保持全局上下文，只派活和验收，不亲自执行
- Watchdog 独立于执行层：盯卡死/跑偏/超时，杀单轨接力，不全停
- 状态与执行分离：黑板/任务卡持久化，崩溃重启从断点续，不重做
- 故障分级：鉴权/额度类全停等指令；限流降并发；网关类大面积停机
- 注意力预算：正常静默，只在实际进展/里程碑/异常时打扰人

## 对各轨的要求
在各自模块里把流水线对应环节做成代码：
- track1：规范补自动化流水线章节 + 授权模式/票据 schema 校验
- track2：CLI 补 trigger/assess/ticket/watchdog 相关命令与状态机
- track3：模板补常驻主会话与授权规则写法（observe/auto 配置示例）
- track4：黑板补事件类型（trigger/assess/deliver/followup）与
  Watchdog 判定逻辑（无 progress 超时、重复失败升级）、注意力指标

## pstack 采纳项（2026-12-16，详见 ../PSTACK-ANALYSIS.md §3）
- P0 pause/resume 命令（resume note 字段校验、接管不重做）
- P0 紧急停止 stop/release 零写入标记
- P0 例外登记（理由+过期日+批准人，过期 check 报错）
- P1 correct 辅助：黑板统计错误类别≥2 次列待升层清单
- P1 playbook 步骤生成与打勾，未完成不许 review

项目定名：Modou（墨斗）——规范是线，代码是墨。文档/模板中涉及项目名处用 Modou。

## Orca 借鉴（2026-12-17 主会话指令，详见 ../../ORCA-RESEARCH.md）
- Decision gate：遇契约疑问写 decision 事件并挂起该小步，裁决后注入继续；
  不再把疑问只记在 PROGRESS 里积压
- 任务完成双键：done 须带 taskId+dispatchId（尝试序号），过期尝试的完成报告拒绝
- 嵌套深度硬上限：二级会话不得再派生下级，代码校验拒绝而非规范劝阻
- stage=commit：小阶段完成即在 PROGRESS 标记阶段锚点，重跑跳过已完成阶段

## 团队结构（2026-12-17 青木指令）
两支团队并行：A 队 track1（gpt-6-astra，高思考强度，队长/规范核心）+ track2/3/4（gpt-6.1-sol）；B 队 track5（gpt-6-astra，高思考强度，队长/S2 集成）+ track6/7/8（gpt-6.1-sol）。本轨属 B 队。

## 阶段量化（2026-12-18）
- 每完成一个可验证阶段，在 PROGRESS.md 记录：做了什么、测试命令与结果、对应文件。汇报进度只说已完成的可量化事项，不写"还剩什么"的空洞描述。
- 主会话负责 git commit 与 PR 提交/合并；本轨只需保证阶段产物完整、测试全绿、证据可复现。

## 【主智能体指令 2026-12-21】S2 真实集成收口

主智能体按 PLAN.md 的 S2 定义及本轨 SPEC.md:3 验收：当前 DELIVERY.md:3、22 仅声明本地 fixture READY，package 只装配模块引用，复制分发测试复制的仍是 fixture，不能作为真实四模块集成通过。以下清单替代历史“下一步”，只做这三项：

1. 只读引用仓库内真实公开实现：track1 的 agentspec_core.py/spec.md、track2 的 agentspec.py、track4 的 blackboard.py/gate.py，以及 track3 已有安装入口/模板。将分发装配及必要适配写在本轨，提供明确的复制/构建入口和文件清单；复制后的包包含真实实现与依赖，可在仓库内新项目中运行，不依赖原兄弟目录或 workflow fixture。SPEC.md 已明确允许只读兄弟轨公开接口，不再以访问权限未明确为由停在 fixture。
2. 只补最小真实联调正反例：从复制后的包安装到仓库内新项目，运行真实 CLI init、会话/任务生命周期、真实 core/gate 验收与 blackboard 留痕，再以真实 check/report 核对产物；一个成功任务通过并交付报告，一个验收 evidence 不满足的任务拒绝完成且保留证据。记录可复制命令、退出码及各模块确实参与的证据；既有 fixture 测试可保留，不能代替真实联调。接口不兼容时只列具体公开函数/命令、冲突字段及最小复现交主会话裁决，不自行修改兄弟轨或 CONTRACT.md。
3. 将 DELIVERY.md、INTEGRATION-TESTS.md 与 PROGRESS.md 顶部统一为实际阶段和范围；真实集成缺项完成前标 S2-BLOCKED，清单完成后再运行一次全量测试并记录测试数及耗时，提交主智能体验收。历史 fixture READY 不代表 S2-READY。

禁止新增功能、重构、修改共享契约/兄弟轨代码，禁止清单外边界测试；停止序列化/报告写入恢复、NUL、cwd、Unicode 等 fixture 微观矩阵扩面。track1/track7 冻结、track3 等集成，不向这些轨派活；所需集成适配由本轨完成。只在本仓库内活动，不联网、不装依赖、不删文件、不碰密钥。

## 【主智能体指令 2026-12-21】真实 gate/blackboard 导入阻塞

这是对上方 S2 指令第 1 项的唯一补充：按本轨现有加载器导入 track4 的真实 `blackboard.py` 后，模块名是 `package._component_blackboard`，但真实 `gate.py:8` 使用 `from blackboard import ...`，随后加载 gate 会以 `ModuleNotFoundError: No module named 'blackboard'` 退出。只修复分发包内真实 gate 与真实 blackboard 的公开模块名/依赖解析，使复制到新项目的包不依赖兄弟轨源目录的 `sys.path`；加一个最小新项目正例（真实 gate 能导入并使用包内 blackboard）和相应缺依赖拒绝反例。既有 S2 指令第 2、3 项继续有效；禁止扩展 fixture 故障矩阵、重构加载器、修改 track4/其他兄弟轨或 CONTRACT.md，以及任何清单外功能/边界测试。

## 青木指令（2026-12-21）：垃圾测试不要了

禁止新增边界/微观/静态检查类测试，禁止凑测试数；只留新功能关键正反例、验收谓词测试、真实失败回归。精力全部投到功能/集成/交付物。

## 【主智能体指令 2026-12-24】S2 提交可复现性阻塞

本轮真实联调当前工作树通过定向 2 tests 与 READY 前全量 140 tests，但用当前 `build_real.py` 配合 HEAD 中已提交的公开源重建时，因 `projects/track3-adapters/distribution/spec.md`、`distribution/agentspec.py` 尚未进入 HEAD 而在构建前退出 1；`track3-adapters/template_sync.py`、`install.py` 也与 HEAD 不同。只处理这一项：待上游 track3 的真实分发源与依赖先形成可核对的提交，或将本轨构建入口改为只引用已提交且与证据一致的公开源后，再从干净 HEAD 重跑真实成功/缺依赖拒绝正反例并更新可复现证据。禁止修改兄弟轨、以工作树未提交文件充当 S2 证据、扩展 fixture/边界测试或新增功能；既有 S2 三项清单继续有效。

## 【主智能体指令 2026-12-24】G 主目标事件的真实集成兼容性纠偏

主会话在本轨新建的真实分发验收现场亲跑现有 `tests/test_real_distribution.py` 两项，2 tests 通过（unittest 1.004s、墙钟 1.061327s）；但该成功用例只创建 G 主目标而未领取它，不能证明主目标事件可跨模块读取。在同一包的独立验收副本中，原 15 条 T/null 事件可读；真实 CLI 执行 `task claim G-0001 --session 主会话` 返回 0，随后 `check --json` 返回 0（3 sessions / 4 tasks / 16 events），同包 `blackboard.read_events` 却以 `line 16: invalid task id` 返回 1。该行是 CLI 刚生成的合法 G-0001 claim，包内 blackboard 与冻结 track4 原源逐字节相同。证据见 `../../coordinator/TRACK5-GOAL-INTEROP-EVIDENCE.json`；这是一项原有模块对齐缺口，不是新功能或 track6 已解决导入问题的证明。只完成以下清单：

1. 由本轨在自己的集成/分发适配层解决既有 `G-####` 主目标事件与 `T-####` 任务事件的互操作，让复制后的真实 CLI 和同包 blackboard/gate 对合法主目标事件一致接受，保留上游来源可追溯。不得修改任何兄弟轨、CONTRACT.md、track6 的现场或既有交接快照；不得把 G 改写为 T/null、丢弃事件、关闭校验或绕过哈希链/head、时序、decision/supersede 的既有约束。track4 保持冻结，不向它派活。
2. 只复用/调整当前两项真实分发测试与本轮同包命令，覆盖真实 CLI 领取 G 主目标后同一黑板可读、真实 check/report 通过，非法任务 ID 仍拒绝，并保留原失败 evidence/缺 blackboard 拒绝证据；不增加测试数量，不扩展边界矩阵或旧 fixture。分发到新目录后复现并记录真实模块路径、命令、退出码、源码/产物摘要；未通过时记录第一项真实诊断并停止，不重复无变化的失败命令。
3. PROGRESS.md 顶部、DELIVERY.md、INTEGRATION-TESTS.md 将当前补验状态统一为 S2-BLOCKED（G 主目标互操作），保留既有 `ca054c3` 最小闭环通过记录及范围；修复并有真实证据后再交主会话验收。先做上述定向验证，仅在准备重新标 READY 时完整运行一次本轨剩余套件并记录测试数与耗时。交付只包含本轨可重建的兼容入口及清单；主会话验收后再交接 track6，不以修改其工作树代替本轨交付。

禁止新增功能、重构及清单外边界/微观/静态测试；不向 track1/2/4/7/8/13 派新活，不碰 track3 等集成代码；不联网、不装依赖、不删文件、不碰密钥。主会话只验收、指令与 commit，不代改本轨实现或测试。
