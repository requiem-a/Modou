# Modou 自动化闭环规范速查

字段和接口以仓库根目录 `CONTRACT.md`、`DECISIONS.md` 为准；流程优先级参见 `AUTOMATION.md`。

| 阶段 | 核心约束 | 详见 |
| --- | --- | --- |
| 触发 | 消息、issue、CI、定时、文件变化、规则匹配等触发来源均先评估授权，不直接启动 worker | [快速开始](quickstart.md) |
| 授权 | 默认 `observe` 只记录 `would-accept`；`off` 仅处理明确指令；`auto` 仅在预设规则评估通过后执行；不可逆操作在 `auto` 下仍须真人 `approved_by` | [快速开始](quickstart.md) |
| 建票 | 目标用 `title` 描述，验收条件写入 `acceptance`，授权依据写入 `auth.mode`、`auth.rule_id`、`auth.approved_by` | [快速开始](quickstart.md) |
| 分派 | 主会话→一级→二级；`owner` 为负责会话名；一级 `parent` 指向主目标 id，二级 `parent` 指向一级任务 id；`deps` 全部为 `done` 才可 `claim`；二级不得派生下级 | [Agent 接入](adapters.md) |
| 执行 | 隔离目录；每步调用工具；每小步测试并记录；从持久化状态只续跑未完成阶段，跳过已完成阶段及其外部副作用；状态缺失或冲突时暂停恢复，确认前不重放外部副作用 | [快速开始](quickstart.md) |
| 验证 | `acceptance` 使用 `cmd`、`expect_exit`（默认 0）、可选 `expect_contains`；`evidence` 使用 `cmd`、`exit`、`output_tail`，按 `cmd` 逐条对应验收条件；验证或审查失败重试，超限升级 | [自动化 FAQ](automation-faq.md) |
| 交付 | 产物与 evidence 留痕；交付物标明自动化来源，黑板记录 `deliver` 事件；主会话验收通过后完成；验收失败关联原任务 `taskId` 并交回原 worker；保留旧 evidence，修复后追加新 evidence | [快速开始](quickstart.md) |
| 跟进 | 按 `taskId` 路由原 worker，黑板记录 `followup` 事件；`done` 必须同时匹配 `taskId` 和当前 `dispatchId`，拒绝过期尝试的完成报告 | [自动化 FAQ](automation-faq.md) |

按[快速开始](quickstart.md)运行[统一验证入口](verify_all.py)，记录完整验证结果作为本例交付证据。
