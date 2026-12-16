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
