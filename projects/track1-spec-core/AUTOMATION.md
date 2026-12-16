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
- P0 规则↔执行者对照表入 spec.md + 完整性校验（/correct）
- P0 可逆/不可逆授权矩阵（与 off/observe/auto 组合）
- P0 acceptance 升级为可检查谓词 schema（命令+期望退出码/输出匹配）
- P1 原则条目（encode-lessons/idempotent/prove-it-works 等）配可校验落点
- P1 任务卡 playbook 字段枚举+步骤模板

项目定名：Modou（墨斗）——规范是线，代码是墨。文档/模板中涉及项目名处用 Modou。
