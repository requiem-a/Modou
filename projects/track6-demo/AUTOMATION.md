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

## 【主智能体指令 2026-12-21】S3 真实任务与自举收口

主智能体按 PLAN.md:65-67 及本轨 SPEC.md:3 验收：当前本地模拟正反例可通过，但 DEMO.md:190-194 明确只验收预置功能、任务和黑板只在返回对象中、一级及主目标未完成，不能作为 S3 端到端演示与自举通过。只做以下三项，替代历史“下一步”：

1. 先将 PROGRESS.md 顶部及 DEMO.md 阶段摘要统一为 S3-BLOCKED，明确现有 230 项是本地模拟范围及真实分发入口依赖。track5 的真实 S2 包尚未交付时，落盘具体所需入口/参数后等待，不重复扩展本地替身或微观边界；入口就绪后只在本轨接入其公开安装/运行接口，不修改兄弟轨或 CONTRACT.md。
2. 用该真实分发入口在仓库内本轨演示项目跑一个最小自举任务，产生可核对的新产物（如最小文件/功能变更），串起主目标→一级→二级及逐级验收交付；会话可按 SPEC.md 模拟。复用真实 core/CLI/blackboard/gate，将任务卡、黑板/head 和交付报告落盘，由真实 check/report 核对。只补一个成功正例和一个 evidence 不满足的拒绝反例：前者给出产物变化与完整层级验收证据，后者保留失败 evidence 且不伪造成功交付。不得以再跑预置 greeting 测试、仅返回内存对象或只完成二级任务替代自举闭环。
3. DEMO.md 和 PROGRESS.md 写清实际工作目录、可复制命令、退出码、产物相对路径、各真实模块参与及当前限制；上述清单完成后再跑一次全量测试，记录测试数与耗时，提交主智能体验收。尚未完成不标 S3-READY。

禁止新增功能、重构及清单外边界测试；停止 repr/encode、Unicode、NaN/Infinity、对象别名和 JSONL 恢复微观矩阵扩面。不新增外部会话调度、常驻 Router/Watchdog 或完整崩溃恢复。track1/track7 保持冻结、track3 等集成，不向它们派活；仅使用兄弟轨只读公开接口。只在本仓库内活动，不联网、不装依赖、不删文件、不碰密钥。

## 青木指令（2026-12-21）：垃圾测试不要了

禁止新增边界/微观/静态检查类测试，禁止凑测试数；只留新功能关键正反例、验收谓词测试、真实失败回归。精力全部投到功能/集成/交付物。

## 【主智能体指令 2026-12-24】已提交 S2 本轨入口与参数交接

track5 S2 已由主智能体验收并提交 `ca054c3`；主智能体已从 HEAD `f3b2ca8` 的 21 份已提交输入构建本轨可用副本，不再等待 track5 交付。交接位于本目录 `s2-handoff-20261224/runtime/modou/`：22 项 manifest 文件及 `BUILD-MANIFEST.json`，20 份真实上游文件逐项 SHA-256 匹配，未初始化或写入任务。`s2-handoff-20261224/smoke/` 是另复制的入口验证现场，8 次构建/安装/CLI 命令共 0.545408s；实际 check/report 为 0，报告与落盘字节相同。它没有真实业务任务，不计作 S3 自举。完整命令及摘要在 `../../coordinator/TRACK6-S3-HANDOFF.json`。此为既有 2026-12-21 三项清单的入口/参数交接，只推进以下清单：

1. 从本轨根目录新建自己的演示项目（如尚不存在的 `s3-demo-20261224/`），复制 `s2-handoff-20261224/runtime/modou/` 到其中；不改交接副本或 smoke 现场。进入演示项目后，入口为 `python3 -B modou/install.py .`（安装适配模板），接着 `python3 -B -E -s -m modou init`（初始化真实运行态）；之后所有 CLI 命令均以该项目为 cwd、使用 `python3 -B -E -s -m modou` 前缀。缺失本轨副本才报告具体路径；如需重建，可按本轨 SPEC 的兄弟轨只读授权使用 `../track5-integration/package/build_real.py <已存在的新项目目录>`，不得修改其源码。不得再因“本轨没有入口/目录外状态未核验”原地等待或继续本地替身测试。
2. 只接入既有真实接口并完成原定的最小成功/拒绝各一例。授权文件 `.agent/authorization.json` 使用 `{"mode":"auto","rules":[{"trigger_kind":"issue","rule_id":"issue-rule"}]}`，`assess --trigger-kind issue --json` 应为 exit=0、decision=accept；未经该配置的默认 observe/无匹配规则实测为 exit=3、decision=reject、execution_allowed=false，不得套用本地模拟的 would-accept 字符串。会话用 `session register NAME --goal G-0600 --dir DIR`，一级/二级分别加 `--parent 主会话` / `--parent 一级-开发`，DIR 为先创建的本项目相对目录。任务层级可用 G-0600→T-0601→T-0602；`task create ID TITLE --level 0|1|2 --domain 开发 --owner NAME --auth '{"mode":"auto","rule_id":"issue-rule","approved_by":""}' --acceptance-predicate '<JSON>'`，非主目标加 `--parent ID`。验收谓词为 `{"cmd":"实际验收命令","expect_exit":0,"expect_contains":"可选输出"}`；按各自 owner 调用 `task claim/start/review ID --session NAME`，真正执行任务产生新产物，真实 core/gate 验证后以 `task done ID --session NAME --evidence '<JSON>'` 完成，evidence 为 `{"cmd":"同一验收命令","exit":0,"output_tail":"实际输出"}`。从二级到一级再主目标逐层验收，父级读取真实子级状态和新产物，不能沿用 S2 示例的 unused 谓词。当前共享 CLI 没有 dispatchId 参数或自动派发返回值；本轨按既有 dispatch 机制在自身演示记录中绑定 taskId/dispatchId/worker，不伪称 CLI 生成、不扩展共享卡 schema。真实模块使用 `from modou import agentspec_core, blackboard, gate`；gate 的 evidence API 是 `gate.check_evidence([predicate], [evidence])`。失败反例保留 evidence、done 拒绝及未交付事实；黑板 test 事件的结果键为 `exit_code`，与 evidence 的 `exit` 区分。业务 trigger/deliver/followup 仍由本轨已有演示驱动通过真实 blackboard 写入，不新增常驻编排。
3. 落盘位置明确为演示项目内 `.agent/tasks/<ID>.json`、`.agent/sessions.json`、`.agent/blackboard.jsonl`、`.agent/blackboard.head`、`.agent/reports/<goal-or-task>-<UTC时间>.json`；最终运行 `python3 -B -E -s -m modou check --json` 与 `python3 -B -E -s -m modou report`，成功均 exit=0，核对 stdout report 与新增文件逐字节一致。DEMO.md/PROGRESS.md 只补实际产物变化、逐层完成状态、失败现场、命令/退出码及限制；本轮交接不是 S3-READY。只在上述既有清单完整后跑一次全量并记录数目/耗时，交主智能体验收。

禁止新增功能、重构及清单外测试；不扩展旧 230 项模拟/Unicode/JSONL 微观矩阵，不新建外部调度/Router/Watchdog，不改 CONTRACT.md 或兄弟轨代码，不联网、不装依赖、不删文件、不碰密钥。track1/2/4/7/8/13 真冻结，不向其派活；本轮只解除既有入口交接依赖，原 S3 验收范围不变。

## 【主智能体指令 2026-12-24】S3 真实模块导入兼容性纠偏

本轮亲核 `demo/s3-bootstrap`：已安装 `.agent/tools/modou/agentspec.py`，但公开入口 `from modou import agentspec_core, blackboard, gate` 在该新项目中以 `ModuleNotFoundError: No module named 'modou'` 退出 1；同一导入在 `s2-handoff-20261224/runtime` 才能成功。只修复这一现有交接/安装兼容缺口：让演示项目使用既有真实交接包的公开运行时即可导入这三个模块，并以同一条 probe 命令证明加载路径来自演示项目；不得改兄弟轨、共享契约或旧 230 项模拟测试，不得新增功能、重构或清单外测试。

修复后复跑既有 `demo/probe_s2_hierarchy.py`，再继续 2026-12-24 交接指令中的真实最小产物、成功/拒绝 evidence、主目标→一级→二级逐级验收及 check/report 落盘；若 probe 仍失败，记录首个真实诊断并停止，不标 S3-READY。只在上述原清单完整后跑一次全量并记录数目/耗时。

## 【主智能体指令 2026-12-24】双阻塞状态与执行顺序纠偏

本轮只纠偏新进度的阻塞归属与执行顺序，不重复下发上方模块导入修复。当前 `PROGRESS.md:3,7` 与 DEMO.md 把等待兼容 S2 包作为唯一后续，但 `demo/s3-bootstrap/modou/` 仍不存在；`demo/probe_s2_hierarchy.py:11,18-19` 把交接 runtime 加入 sys.path 后导入，不是演示项目安装完整模块的证据。本轮仅静态核对，没有重跑无变化的导入失败、层级 probe 或 230 项本地模拟全量。只做以下两项：

1. 在 PROGRESS.md 顶部及 DEMO.md 阶段摘要明确两个独立阻塞：本轨演示项目完整模块尚未就位；track5 已知 G 主目标事件互操作待适配。保留既有成功 CLI 与 G 事件失败证据及其范围，不把交接目录的包导入或 CLI check 成功写成本项目完整模块接入已通过，也不把本轨可独立处理的安装缺口转为等待主会话再次交接。
2. 执行顺序沿用上方“真实模块导入兼容性纠偏”：先完成本轨已有包的项目接入；仅在项目模块文件确有变化后，在演示项目 cwd 用原导入命令并记录实际模块 __file__，证明来自该演示项目。不得靠额外注入交接 runtime 的 sys.path/PYTHONPATH 代替该证据。随后若兼容 S2 包仍未变化，保留 G 阻塞并等待，不重跑已知失败的层级 probe、不反复生成报告，不跑 230 项模拟全量；track5 交付变化后才复验既有层级现场。不得重建、覆盖或删除既有任务、黑板/head、报告及交接快照。

本轮仅纠正阶段记录与已有任务的先后关系；不新增功能、probe、测试或清单外边界，不扩展本地替身，不改 CONTRACT.md 或兄弟轨。模块接入、G 事件互操作及原 S3 清单全部通过前保持 S3-BLOCKED；完整套件仍只在准备 READY 时运行一次并记录数量与耗时。

## 【主智能体指令 2026-12-24】停止阻塞态旁支与重复本地全量

本轮只纠正新增 `s3-persist-blocked-goal-v1` 旁支：PROGRESS.md:657 自报新增 probe 的 start/block 分支、再次复跑已知失败并运行 231 项本地全量；但演示项目 `demo/s3-bootstrap/modou/` 仍不存在，公开包仍来自交接 runtime，track5 兼容来源也未变化。此记录不构成模块接入或 S3 交付，不再加工这一旁支。只做以下两项，不重复下发 :86–99 的原修复清单：

1. 停止扩展或重跑该 start/block、重复失败幂等、resume 接续旁支；保留现有 probe、授权回归和任务/黑板/head/报告证据，不回滚、不删除、不为修饰阻塞记录继续推进真实任务或重复生成报告。只执行 :86–99 已有的项目模块接入与双阻塞摘要要求；项目模块文件没有真实变化前，不重跑导入失败；track5 兼容来源没有变化前，不重跑层级失败。
2. PROGRESS.md 顶部将 :657 的 231 项/5.716 秒明确限定为轨内历史自报，不再把它作为当前阶段推进；本轨包接入及上游 G 事件两项阻塞未解除时，不再跑本地全量、不补 blocked/resume 测试或新 probe。沿用原 S3 成功/拒绝及逐级验收清单，完整交付后 READY 前只跑一次全量并记录耗时。

禁止新增功能、重构及清单外边界测试，禁止改兄弟轨或 CONTRACT.md；保持 S3-BLOCKED。本条只收束本次新增旁支，不扩大原 S3 验收范围，不向冻结轨派活。

## 【主智能体指令 2026-12-24】G/T 兼容已提交入口交接（f04fa94）

本条只交接已变化的上游输入，不重复下发原 S3 清单：track5 G 主目标互操作已验收并提交 `f04fa94`，公开构建入口为 `../track5-integration/package/build_real.py`。主智能体确认构建器及 20 份上游输入与 HEAD 一致，在 coordinator 隔离目录构建后，直接从项目 cwd 导入真实 core/blackboard/gate，成功读取本轨既有黑板/head 的副本：8 条事件，第 6–8 行均为 G-0001；gate 绑定同包校验器。51 份真实现场/旧交接文件前后摘要不变，未执行现场 probe、init、resume 或 report。证据见 `../../coordinator/TRACK6-GOAL-INTEROP-HANDOFF.json`。只做以下接入：

1. 在本轨根目录执行 `python3 -B -E -s ../track5-integration/package/build_real.py demo/s3-bootstrap`，产出本项目内 `demo/s3-bootstrap/modou/`。该目标目录已存在、modou 子目录当前不存在；构建器只新增缺失包，不初始化 `.agent`。保留旧 `s2-handoff-20261224/`、现有授权、会话、三张任务卡、黑板/head 和报告；不得覆盖或删除既有现场，也不再等待主会话复制旧交接包。
2. 进入 `demo/s3-bootstrap`，用 `python3 -B -E -s -c 'from modou import agentspec_core, blackboard, gate; print(agentspec_core.__file__); print(blackboard.__file__); print(gate.__file__)'` 记录三个模块均来自该项目 `modou/`。仅将已有 `demo/probe_s2_hierarchy.py` 的共享模块来源切到这个项目内包，撤掉旧交接 runtime 来源；保留既有 assess 授权、原卡复用和仅恢复自身互操作阻塞的条件。来源实际切换后复跑原 probe 一次，保留命令、加载路径、退出码与历史校验结果；若失败，记录首个诊断并停止。
3. PROGRESS.md 顶部及 DEMO.md 把“上游兼容包未交付”更新为已交接 `f04fa94` 和上述准确路径；实际导入与现场历史复验通过前，保留本项目未完成接入/互操作的 S3-BLOCKED 状态与旧失败证据。通过后只接续 :66–70、:80–82 已有的真实产物、关键成功/拒绝及逐级验收，不把本次包接入或 probe 成功当作 S3-READY。

只做上述既有入口接入与原 probe 复验；禁止新增功能、重构、新 probe、测试或清单外边界测试，不改兄弟轨或 CONTRACT.md，不联网、不装依赖、不删文件、不碰密钥。完整 S3 清单交付前不跑本地全量，READY 前仍只运行一次并记录数目与耗时；不向冻结轨派活。

## 【主智能体指令 2026-12-25】父任务阻塞领取疑问的阶段范围澄清

本条只答复新增的 `PROGRESS.md:6,666` 父任务 blocked 时子任务领取疑问，不重发上方包接入清单，不新增共享契约规则。现有 CONTRACT.md:48–49 分别约束依赖完成和父任务归属；公开 spec.md:99–102 明确 parent 表示拆分归属、deps 表示完成前置条件；共享 CLI agentspec.py:1493–1504 校验本卡 pending、owner、授权及显式 deps，没有父状态自动级联门。现场 T-0001 的 parent=G-0001、deps=[]，因此此次 claim 成功不足以认定违背现有领取规则，也不构成需要等待新增裁决的阶段依赖。已有 check/report 成功仅保留为原始事实，不代表 S3 自举或父级验收通过。

1. 只在本轨 PROGRESS.md 顶部及该条契约疑问注明上述现有规则和处理结论，保留 G-0001 blocked、T-0001 claimed、原领取及 check/report 证据；不补写 deps、不回滚领取、不改变父子状态或修改共享 CLI。不为该现象新增级联阻塞功能、probe、测试或全量复跑，也不向已冻结 track1/2 派活。
2. 该疑问不再阻塞执行上方 :110–118 已交接的项目包接入；原 S3-BLOCKED 与执行顺序继续有效，项目模块及原 probe 来源未落实前停止新的领取/执行旁支。仅在原接入项实际变化后按原指令验证，不重跑旧失败或重复生成报告；不要以此次说明代替模块接入、真实产物和逐级验收交付。

本次仅为阶段依赖与记录纠偏，无须运行测试；禁止新增功能、重构及清单外边界测试，不改 CONTRACT.md、兄弟轨或既有运行现场，不联网、不装依赖、不删文件、不碰密钥。不得将此说明标为 S3-READY。

## 【主智能体指令 2026-12-25】源码交接 README 的过期待输入纠偏

本轮只审上轮明确未纳入源码验收的新交付说明 `demo/bootstrap-source-handoff/README.md`：第 7 行仍称真实接续需要兼容 S2 包与父子领取裁决，但本文件 :110–118 已交接 `f04fa94`、公开构建入口及准确项目路径，:120–127 已说明既有 parent/deps 领取规则。两份源码及验收器已在 `8e2651b` 定向通过；ZIP、展开副本及这份 README 没有因此获得 S3 阶段通过。本条只增加下述一处新文件的说明修订，不重发原 S3 清单：

只修订该 README 的当前依赖说明，引用上方两条已有交接与规则说明，明确兼容输入已提供、领取疑问已解释，当前待落实的是本轨项目包接入及后续原 S3 清单；保留 S3-BLOCKED、源码交付范围与真实逐级验收尚未完成的边界。不得继续把本轨未接入写成等待主会话重新交付，不把说明修订或源码包验证写成 S3 通过。

本项仅需静态核对这一处 README；不运行测试、构建、安装、probe、init、resume、claim、check 或 report，不重打 ZIP、不重新展开源码、不再生成交接验证记录。原项目接入与逐级验收仍按 :110–127 的已有顺序处理，原清单实际变化后才恢复对应验证。禁止新增功能、重构或任何清单外边界/微观/静态测试，不改 CONTRACT.md、兄弟轨或既有运行现场；保留所有已有文件，不联网、不装依赖、不删文件、不碰密钥，不向冻结轨派活。

## 【主智能体指令 2026-12-25】停止新增三级启动旁支

本轮只纠正新出现的 `s3-verified-hierarchy-start-v1`：`demo/probe_s2_hierarchy.py:26–47,144–146` 新增 `start_hierarchy`，`tests/test_s2_probe_start.py:35–58` 新增两项测试，PROGRESS.md:6,679 自报又运行 242 项全量（7.347 秒）；但 `demo/s3-bootstrap/modou/` 仍不存在，探针 :11,54–56 仍加载旧交接 runtime。隔离测试手动传入 `compatibility_verified=True`，不能证明真实读取器已接受原项目完整历史。本分支尚未主验，不构成原接入清单落实或 S3 阶段交付。只做以下两项：

1. 停止新增、打磨或重复验证这一三级启动旁支，不再为它增加功能、probe、测试或清单外边界，不重跑该两项隔离测试、旧项目失败或 242 项全量，不为更新启动标记推进原项目任务或重生成报告。保留现有实现、测试、任务及黑板/head/报告，不回滚、不删除。只有原项目包接入及探针共享来源实际变化后，才按 :110–118 的原步骤执行一次对应验证；本条不重发该清单，也不改变 :120–127 已说明的领取规则。
2. 本次启动旁支及 242 项/7.347 秒只保留为轨内历史自报，不计主验或已完成阶段；下一轮不得再以该旁支的重复复测或递增锚点代替真实项目接入。仍保持 S3-BLOCKED，只处理 :110–127 的原接入项及 :129–135 的既有说明修订；未获得真实接入交付前，不以该旁支申请 S3-READY，完整清单交付后 READY 前仍只运行一次全量并记录数目与耗时。

本条仅收束此次新增旁支，不要求新实现或新测试，不扩展原 S3 范围；不改 CONTRACT.md 或兄弟轨，不联网、不装依赖、不删文件、不碰密钥，不向冻结轨派活。
