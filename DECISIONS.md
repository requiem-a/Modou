# DECISIONS — 主会话契约裁决（2026-12-16，S1 冻结前清零疑问）

1. acceptance 谓词：`{"cmd": str, "expect_exit": int=0, "expect_contains": str?}`；
   evidence：`{"cmd": str, "exit": int, "output_tail": str}`，与谓词按 cmd 对应。
2. 黑板哈希：event 去掉 `hash` 字段后 canonical JSON（sort_keys、separators=(",",":")、
   ensure_ascii=False）做 sha256；`prev_hash` 为上一行 hash，首行 genesis = 64 个 0；
   链头摘要存 `.agent/blackboard.head`（每行追加后原子更新），check 校验一致。
3. level=1 任务 parent 填主目标 id `G-` + 4 位数字；主目标登记在 tasks/ 同目录，
   level=0、owner=主会话。
4. 授权依据字段 `auth: {"mode": "off|observe|auto", "rule_id": str, "approved_by": str}`，
   不可逆操作必须 approved_by 为真人标识，auto 模式也不能免。
5. 扩展领域登记表：`.agent/domains.json`，格式 `{"domains": ["架构", ...]}`，
   校验时与内置领域合并。
6. sessions.json：`{"sessions": {name: {"parent","goal","dir","registered_at","spec_hash"}}}`。
7. 黑板事件类型扩展为：register/claim/progress/test/review/done/blocked/handoff/note/
   trigger/assess/decision/deliver/followup。
8. 模板安装路径：VERIFY → `.agent/verify/VERIFY.md`，ROLE-MAP → `.agent/ROLE-MAP.md`。

## S1 冻结清单（每轨）
- 按上裁决补齐本轨实现与正反例测试，全绿
- PROGRESS.md 写 S1 交付摘要：模块清单、验收谓词、测试数、已知限制
- 不再新增功能；完成后在 PROGRESS.md 顶部标 `S1-READY`
- 主会话逐轨审查后开 PR（track<N>/s1 → main），合并打 tag

## 主会话裁决补遗（2026-12-18，track2/track4 S1 收口）

9. decision/supersede（track4 疑问）：decision 事件 payload 固定为
   `{"decision_id": "D-" + 4位数字, "question": str, "ruling": str,
   "supersedes": "D-####" | null, "evidence_ref": str?}`（evidence_ref 为
   commit/PR/文件路径指针，可选）。supersedes 只能指向同任务已存在的
   decision_id；指向不存在/自身/成环一律拒绝；同一 decision 被多次
   supersede 时以黑板顺序最后一条为准，旧条目 append-only 保留不删。
   跨任务 supersede S1 不支持，校验拒绝，列入已知限制（S2 再议）。
10. 错误事件（track2 疑问）：S1 不新增事件类型。错误记为 note 事件，
    payload 固定 `{"kind": "error", "code": str, "message": str,
    "retryable": bool}`；test 事件结果字段固定 `exit_code: int`。
    不得把自由文本塞进 code，code 用稳定枚举式字符串（如 "auth"、
    "rate_limit"、"gateway"、"quota"）。
11. watchdog 路由（track2 疑问）：S1 watchdog 只产出结构化判定
    （stalled / repeated_failure，含 session/task/reason/时刻）并写入
    黑板 note + 报告，不做自动派发/接力；判定路由到任务 owner、再升级
    到父会话的编排归 S2 集成（track5）与 S4 控制面（track7），S1 列
    已知限制即可，不再等裁决。

## S1 收口指令（2026-12-18，主会话验收后）

- 主会话已复跑：track2 全量 293 项、track4 全量 321 项，退出码均为 0。
- track2/track4 停止微观边界扩面（授权竞态、delivery-audit 别名等同类
  小步到此为止）：按上补遗补齐字段校验与正反例测试（每条裁决至少
  1 正 1 反），全绿后写 S1 交付摘要（模块清单、验收谓词、测试数、
  已知限制），在 PROGRESS.md 顶部标 `S1-READY`，等待主会话开 PR。
- 新增功能、重构、跨轨接口变更一律不在 S1 收口范围内。

## 补遗（2026-12-20，青木批准 S1 冻结收口）

12. report 持久化（track2 疑问）：report 落盘到
    `.agent/reports/<task-or-goal>-<yyyymmdd-hhmmss>.json`，内容即现有
    stdout JSON schema，stdout 输出保持不变；S1 不做 HTML/索引。

## S1 冻结收口指令（2026-12-20，青木批准）

- track2/track4 只做收口清单：补齐裁决 9–12 的实现与正反例测试
  （每条至少 1 正 1 反）→ 写 S1 交付摘要 → PROGRESS.md 顶部标
  `S1-READY`。其余小步一律停，不再磨边界。
- track1/track7 已 READY，真冻结：只等集成，不再新增小步。
- 主会话清理测试残留、按轨分小阶段 commit 并开 PR 给青木过目，
  合并等青木批准。
