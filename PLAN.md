# Modou（墨斗）开发计划与目标（青木 2026-12-16 下达）

> 墨斗：木匠弹线定规矩。规范是线，代码是墨，弹下去谁都得照线走。

## 目标
**重点是全自动化流程**（2026-12-16 青木修正，参考 DeepSeek Super-agent：
常驻 Router + 隔离 Worker、事件驱动、授权模式 off/observe/auto、Watchdog、
注意力预算）。多级 agent 机制是实现自动化的组织方式，规范与代码约束保证不跑偏。
流水线：触发→评估授权→建票→分派→执行→验证门→交付→跟进直达→复盘。

交付一套**所有 coding agent 通用**的多级协作规范 + 代码约束工具：
能直接在 Claude Code、Codex、Pi、Cursor 等 agent 里使用；
会话命名用 主会话 / 一级-<领域> / 二级-<领域>-<序号>；
详细规范优先，能用代码约束的就用代码约束，不靠提示词自觉。
开发过程本身用 ziro 四轨 Codex 循环全自动推进（攒信任分/质量分），
Muse 任主会话：拆解、分派、验收、集成、汇报。

## 阶段与里程碑
- [x] M0 调研：magpie（网关路由/故障切换）、MetaGPT（SOP+消息池）、
      LangGraph（状态机+检查点）、CrewAI（层级分派）、AutoGen/ChatDev
      （评审/原子任务）、OpenHands（worker+测试门）优点汇总
- [x] M1 契约：CONTRACT.md 共享接口（命名/布局/schema/状态机/约束清单）
- [ ] M2 四模块成型（并行四轨，各自测试全绿）
  - track1 规范核心：spec.md 全文 + agentspec_core.py 校验库
  - track2 CLI 约束：agentspec.py init/任务生命周期/check/report
  - track3 适配层：AGENTS.md/CLAUDE.md/Cursor 模板 + install.py
  - track4 黑板门：blackboard.py 哈希链 + gate.py 验收门 + metrics
- [ ] M3 集成：四模块合并为一个可分发包，契约疑问统一裁决，
      端到端演示（装进一个新项目，主会话→一级→二级跑通一个真实任务）
- [ ] M4 自举：用这套规范管理后续开发本身（任务卡+黑板+验证门全程留痕）
- [ ] M5 深化：网关路由（多站额度感知/故障切换）、指标看板、规范版本化

## 验收标准
1. 任一 agent 把入口文件放进项目即可按规范工作，无需私有 API。
2. 命名/schema/状态机/依赖/evidence/黑板完整性全部有代码校验与正反例测试。
3. check 命令能检出所有契约违规，退出码非 0 并给出明确原因。
4. 端到端演示通过：从 init 到任务 done 全程有黑板记录与验收 evidence。
5. 纯 Python 标准库，单文件 CLI 可复制分发。

## 运行规则（ziro 循环）
- gpt-6.1-sol、Responses 流式、reasoning high、并发按等级上限（现 L1=4）
- 每轨隔离目录、同会话接力保缓存、每轮小步+测试+PROGRESS.md
- 401/402/403 全停不重试；429 降并发；502/503 大面积全停等指令
- 绝不跑探针类请求；只做真实编程任务；敏感内容不发 ziro
- 巡检每 15 分钟，正常静默，实际上升或异常才汇报

参考 pstack（Cursor plugins，Lauren Tan）：借执行与验证纪律
（/correct 规则↔执行者、autopilot owner/stuck-after/countersign、
退出谓词、pause/resume、验证独立性），不借 Cursor 绑定形态；
拆解见 PSTACK-ANALYSIS.md，P0/P1 已分发四轨 AUTOMATION.md。

## 当前状态（2026-12-16 13:28）
四轨已切换并各完成 1–2 轮：spec.md 与校验库起步（10 测试）、
CLI 骨架、适配模板（1 测试）、黑板哈希链起步。契约疑问 2 条待 M3 裁决
（sessions.json 结构、哈希链锚点存放）。

## 分阶段 + PR 流程（2026-12-16 青木定）
开发分阶段推进，能拆 PR 的拆 PR，不再四轨无限轮转堆代码：
- 阶段闸门：每阶段有明确交付物与验收谓词，过闸才进下一阶段
- PR 粒度：一轨一模块一阶段 = 一个 PR（分支 track<N>/<stage>），
  PR 描述含：目标、验收谓词、测试 evidence、契约疑问裁决
- 审查独立性：PR 由主会话审查（审查者≠owner），打回附可复现证据
- 合并后打 tag（v0.x-stage），再开下一阶段分支
- 阶段划分：
  S1 四模块各自成型（当前）→ 4 个 PR 分别合入
  S2 集成：合并为可分发包 + 契约疑问清零 → 1 个集成 PR
  S3 端到端演示 + 自举（用 Modou 管理 Modou 开发）→ 1 个 PR
  S4 控制面硬化（复盘 P0：健康检查/自动恢复/指标告警/并发自适应）
     → 按项拆 PR
- PR 内部小阶段提交（2026-12-17 青木定）：一个 PR 不一次提交一大段，
  按小阶段拆成多个 commit 依次推送（如 骨架→核心→测试→文档→证据），
  每 commit 自洽可审查；PR 描述列 commit 清单与各自验收。

## Orca（Stably AI）借鉴落地（2026-12-17 青木确认对象）
研究报告 ORCA-RESEARCH.md。采纳三点进 S2/S4：
1. stage=commit=恢复单元：阶段完成即提交，进度与代码同 commit，
   重跑跳过已完成阶段（治重启带停/状态漂移）
2. Decision gate + 类型化消息 ack：疑问阻塞挂起、裁决注入下次派发、
   未 ack 强制出声（治契约疑问积压）
3. Dispatch 双键完成（taskId+dispatchId）+ 嵌套深度硬上限代码拒绝

## 阶段量化规则（2026-12-18 青木定）
- 每个阶段以 git commit 为量化单位：阶段完成即提交，commit message 写明阶段内容与测试证据；进度汇报以已提交的 commit / 已合并的 PR 为准，不以"还剩什么没做"的口头描述为准。
- 主会话定期将各轨已完成阶段整理为 PR 提交（内部小阶段 commit 依次提交），审查通过后合并；合并记录即阶段完成证据。
- PROGRESS.md 只记录已完成并可验证的事项（commit、测试数、PR 号），未完成项以任务卡形式存在，不写空洞的剩余描述。
