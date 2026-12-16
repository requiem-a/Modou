# track4 — 黑板、验证门与观测
先读 CONTRACT.md。你负责黑板与验收：
- 写 blackboard.py：事件追加（哈希链 prev_hash）、读取、校验
  （schema/命名/时间单调/哈希链完整）、按会话/任务过滤查询。
- 写 gate.py：验收门检查——任务 done 前核 evidence、测试命令重跑
  验证（可选）、审查记录存在性；输出结构化判定与打回原因。
- 写 metrics.py：从黑板算各会话轮次/工具事件/测试通过率/阻塞时长，
  生成 Markdown 报告。
- unittest：哈希链篡改检出、门拒绝无 evidence、指标计算正确。
深化：报告 HTML、异常模式检测（长时间无 progress）、导出。
