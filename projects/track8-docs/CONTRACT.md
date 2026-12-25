# CONTRACT — 多级 Agent 通用规范（四轨共享契约，勿擅自改接口）

产品定位：一套所有 coding agent 通用的多级协作规范 + 代码约束工具。
Claude Code、Codex、Pi、Cursor 等任何 agent 把规范文件放进项目即可用，
关键约束由随附的 Python 标准库 CLI 用代码强制校验，不靠自觉。

## 会话命名规则（代码强制）
- 主会话：`主会话`（唯一，负责目标拆解、分派、验收）
- 一级会话：`一级-<领域>`，领域 ∈ {架构, 开发, 测试, 审查, 文档, 运维}，可扩展但须登记
- 二级会话：`二级-<领域>-<两位数序号>`，如 `二级-开发-01`
- 正则：^(主会话|一级-[^\s-]+|二级-[^\s-]+-\d{2})$
- 每个会话启动时必须在黑板登记：名称、父会话、目标、目录；重名拒绝。

## 层级职责
- 主会话：接目标→拆任务 DAG→分派给一级→验收汇总→失败改派。不亲自写业务代码。
- 一级会话：把任务拆成原子步，分给二级，汇总本领域产物，对质量负责。
- 二级会话：只做原子任务，隔离目录，每步调用工具，每小步跑测试并记录。

## 文件布局（目标项目内）
```
.agent/
  spec.md          # 本规范（人+agent 读）
  blackboard.jsonl # 追加式事件黑板（只追加，不改写）
  tasks/<id>.json  # 任务卡
  sessions.json    # 会话登记表
  reports/         # 验收报告
AGENTS.md / CLAUDE.md  # 各 agent 的入口文件，引用 .agent/spec.md
```

## 任务卡 schema（JSON，代码校验）
必填：id（T-四位数字）、title、level（1|2）、domain、owner（会话名）、
parent（父任务 id 或 null）、deps（依赖 id 数组）、status、
acceptance（验收标准字符串数组，至少一条）、created_at。
status 状态机：pending→claimed→doing→review→done；doing→blocked；
review→doing（打回，须带 reason）；blocked→doing。非法转移代码拒绝。
done 前置条件：acceptance 逐条有 evidence（测试命令+结果）记录。

## 黑板事件 schema（JSONL，代码校验）
每行：ts、session（会话名）、type ∈ {register, claim, progress, test,
review, done, blocked, handoff, note}、task（id 或 null）、msg。
只追加；校验器检查会话名合法、type 合法、时间单调不减。

## 代码约束清单（能用代码就不靠提示词）
1. 会话命名正则校验 + 重名拒绝
2. 任务卡 schema + 状态机转移校验
3. done 门：无 evidence 不许 done；evidence 含测试命令与退出码
4. 黑板事件 schema + 只追加（文件哈希链：每行含 prev_hash）
5. 依赖未 done 的任务不许 claim
6. 二级会话任务必须有 parent（一级任务），一级必须有 parent（主目标）
7. 入口文件存在性检查（AGENTS.md/CLAUDE.md 引用 spec）
8. 报告生成：从黑板+任务卡生成进度报告，不许手写数字

## 通用性要求
- 纯 Python 3 标准库，单文件 CLI 可复制到任何项目
- 规范文本与代码分离：spec.md 给人/agent 读，CLI 负责强制
- 适配层只做入口文件模板，不绑定任何 agent 的私有 API
