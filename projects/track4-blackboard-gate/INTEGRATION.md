# track4 适配入口

上游负责触发、授权、任务卡状态和会话登记；本轨提供验证、观测和报告函数。
这里不新增 track2 CLI 命令或修改共享契约。

| 环节 | 调用 | 错误/结果处理 |
| --- | --- | --- |
| 执行留痕 | `blackboard.append_event` | 校验或锁失败不得宣告写入成功 |
| 验收 | `gate.check_verification` | `passed=False` 时按 reasons 打回；重试限额由上游管理 |
| 独立观测 | `watchdog.observe_blackboard` | 返回定点异常；缺失/坏日志抛错，不能当作健康 |
| 交付产物 | `metrics.export_report` | 目标必须在当前项目内，已有产物拒绝覆盖 |

测试退出码、审查批准结果通过适配器读取，示例的 JSON msg 只是本地格式。
测试命令重跑默认关闭；`rerun=True` 仅用于上游已授权的命令，且显式传 cwd。
审查后的同任务执行会让旧审查失效；完整黑板应通过 read_events 读取。
任务层级、依赖、状态转移仍需上游校验；门通过本身不写 done。
事件数是事件数，当前没有工具/会话轮次字段，不能当作工具率或轮次。

在项目目录运行可执行组合示例：
`python3 -B -m examples.verification_flow`。
它独占创建 `example-artifacts/`，运行真实 Python 断言，记录测试和演示审查，
组合验收与观测，成功后导出 HTML 并以 note 留下 source/产物信息。
目录已存在则拒绝重跑，失败/驳回时保留审计记录；这不是自动批准生产任务的规则。
正式交付来源标记的共享结构仍待统一，示例不使用尚未纳入契约的 deliver 类型。

正反流程测试：`tests/test_integration_example.py`；锁约束见 `LOCKING.md`，
报告导出重试/暂存文件语义见 `EXPORTING.md`。
