# report 接入示例

在已初始化的项目根目录运行：

```sh
python3 agentspec.py report
```

命令从同一项目锁内读取任务卡与黑板，校验任务 schema、父任务层级、现有生命周期事件、黑板链和持久化链头，将相同 JSON 写入 `.agent/reports/<task-or-goal>-<yyyymmdd-hhmmss>.json` 与 stdout；文件写入成功后才输出。数字由实际数据生成，任务总数包含 G 目标。

时间使用 UTC；全项目快照使用按 ID 排序的首个主目标作为文件名前缀，无主目标时使用首个任务，空项目使用 `project`。同一前缀同秒重跑会原子替换同名报告；不生成 HTML 或索引。

需要聚合校验会话、依赖引用和入口文件时，使用 [check 或 check --json](CHECK.md)。两次命令各自读取项目快照。

| 字段 | 内容 |
| --- | --- |
| `task_count` | 任务卡总数，包含目标 |
| `task_status_counts` | 各状态计数，包含零值 |
| `tasks` | 按 ID 排序的 id/title/level/domain/owner/parent/status |
| `blackboard_event_count` | 全部已校验事件数 |
| `recent_events` | 按黑板顺序保留最近最多 20 条的 ts/session/type/task/msg |

黑板完整历史都参与校验，展示窗口之外的非法任务引用也会让整份报告失败；`task=null` 的全局事件可正常显示，`msg` 保留字符串原文。

## 自动化调用

从 CLI 所在项目根目录加载以下函数，向 `project` 传入待检查项目目录：

```python
import json
from pathlib import Path
import subprocess
import sys

CLI = Path("agentspec.py").resolve()


def read_report(project):
    result = subprocess.run(
        [sys.executable, "-B", str(CLI), "report"],
        cwd=project, text=True, encoding="utf-8", capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)
```

调用方可用 `snapshot = read_report(Path.cwd())` 取得字典，再将校验通过的数据交给交付流程。退出码 0 表示报告已落盘；读取、一致性校验或落盘失败时退出码为 1，原因写入 stderr，stdout 为空。

## S1 watchdog 与结构化事件

```sh
python3 agentspec.py watchdog --stalled-after 300 --failure-limit 3
```

Watchdog 检查 claimed/doing/review/blocked 任务：最近一次 claim/progress/review/blocked/done 至今达到指定秒数，判为 `stalled`；连续失败 test 或 error note 达到阈值，判为 `repeated_failure`，成功 test 或生命周期进展重置失败计数。阈值必须为正整数，pending/done 不参与判定。

每项判定以 note 的 JSON 字符串 msg 追加到黑板，字段为 `kind="watchdog"`、`decision`、`session`、`task`、`reason`、`ts`；session 使用任务 owner，时间为 UTC。命令按现有报告 schema 落盘并输出 JSON，判定可在 `recent_events` 的最近 20 条窗口中读取。任务卡保持原样；S1 不自动派发、接力或路由升级，owner 路由及父会话升级由 S2/S4 集成负责。

错误沿用 note，其 msg 必须是包含 `kind="error"`、`code`、`message`、`retryable` 的 JSON 对象字符串；code 为小写枚举式字符串（如 auth/rate_limit/gateway/quota），message 为非空文本，retryable 必须为 bool。test 的 msg 为 JSON 对象字符串，必须包含整数 `exit_code`，bool 不算整数；普通文本 note 保持可用。

## 停止与中断恢复

`report` 保留任务、黑板与停止标记，仅写 reports；停止自动化期间也可运行，命令不创建缺失布局或追加 deliver/followup 事件。watchdog 会追加 note，受停止门约束。

例如认领中断可能留下两种状态：

- 完整 claim 尾事件已经追加，链头尚未发布：报告因链头不匹配失败。
- claim 事件和链头已经提交，任务卡仍为 pending：报告因任务状态与事件不一致失败。

报告不会恢复上述事务。对于需要恢复的原认领请求，由执行调用方使用原任务和原会话重试，例如 `python3 agentspec.py task claim G-0001 --session 主会话`；现有 claim 恢复逻辑提交卡片且不重复追加该事件。重试仍受停止状态、授权依据、owner 和任务状态门约束；恢复后再调用 report。watchdog 写完 note 后若报告落盘失败，命令返回非零，已追加 note 保留用于审计。

现有 [报告回归测试](tests/test_report.py) 覆盖文件与 stdout 一致、落盘失败、任务与黑板不变、停止状态、窗口边界、完整历史校验及上述两种中断恢复路径；[watchdog 测试](tests/test_watchdog.py) 和[事件字段测试](tests/test_s1_payloads.py) 覆盖裁决 10/11 的正反例。
