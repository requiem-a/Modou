# track2 — CLI 代码约束工具
先读 CONTRACT.md。你负责可执行约束：
- 写 agentspec.py 单文件 CLI（标准库）：init（建 .agent/ 布局）、
  session register、task create/claim/start/review/done/block、
  check（全量校验：命名/schema/状态机/依赖/evidence/入口文件）、
  report（从黑板生成报告）。非法操作退出码非 0 并给出明确原因。
- 任务卡与 sessions.json 原子写；并发文件锁。
- unittest 用临时目录跑完整生命周期 + 每种非法操作被拒。
深化：--json 输出、doctor 自检、迁移工具、补全脚本。
