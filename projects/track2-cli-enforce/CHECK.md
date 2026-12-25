# check 自动化接入

在已初始化项目的根目录运行文本检查，或取得机器可读结果：

```sh
python3 agentspec.py check
python3 agentspec.py check --json
```

两种输出使用同一聚合校验：在一个只读项目锁内加载会话、任务与黑板，全部检查通过后才输出结果。

| 校验对象 | 当前范围 |
| --- | --- |
| 会话 | 名称、登记表 schema、父会话层级及 register 事件对应关系 |
| 任务 | schema、领域、父任务存在与层级、生命周期状态及事件一致性 |
| 依赖 | deps 引用的任务存在，且无自依赖或循环依赖；pending 任务可引用未完成任务，claimed/doing/review/blocked/done 任务的依赖须为 done；认领另受依赖完成门约束 |
| 验收 | done 任务的 evidence 满足每条 acceptance predicate，并与完成事件记录一致 |
| 黑板 | 全部事件的 schema、时间顺序、哈希链及持久化链头 |
| 入口 | AGENTS.md/CLAUDE.md 是可安全读取的 UTF-8 普通文件，包含 .agent/spec.md 引用；规范文件也可安全读取 |

检查使用已有证据，验收命令由执行方运行。执行授权、全部任务完成及独立审查仍由调用方按各自验证门确认。

## 平台能力自检

在自动化调用前可运行 `python3 agentspec.py doctor`，检查安全读取所需的 O_NOFOLLOW/O_DIRECTORY/O_NONBLOCK、os.open 的 dir_fd 支持，以及当前平台的 fcntl.flock 或 msvcrt.locking 锁接口及常量。

POSIX 必需常量为 `fcntl.LOCK_EX`/`fcntl.LOCK_UN`，Windows 必需常量为 `msvcrt.LK_LOCK`/`msvcrt.LK_UNLCK`。例如 POSIX 两个常量都缺失时，退出码为 1，stdout 为空，stderr 一次列出两项：

```text
error: unavailable platform prerequisites: fcntl.LOCK_EX, fcntl.LOCK_UN
```

所需接口可用时退出 0 并输出成功说明；缺失时退出 1，stderr 列出缺失能力，stdout 为空。命令可在未初始化目录运行，只查询平台接口，不打开项目文件、获取项目锁或创建布局。

安全打开标志与锁常量须为整数，可使用整数枚举；布尔值、None、字符串、浮点数等无效值也会被列为不可用能力。Windows 的合法零值常量 `LK_UNLCK=0` 可正常通过。

`os.supports_dir_fd` 缺失、为空、无法进行成员查询或未包含 `os.open` 时，统一诊断为 `os.open(dir_fd)` 不可用；正常的 set/frozenset 能力表均可识别。

`os.open` 本身还须为可调用接口；属性缺失或被不可调用对象替换时，即使能力表包含该对象也会诊断为 `os.open(dir_fd)` 不可用，并跳过能力表查询。

追加 `--json` 可取得成功结果，字段为 `platform`（os.name 字符串）和 `prerequisites_available`（布尔值 true）；仅在退出码为 0 后解析 stdout，缺失能力时仍无部分 JSON 输出。

```sh
python3 agentspec.py doctor --json
```

例如所需能力齐全的 POSIX 环境返回：

```json
{"platform": "posix", "prerequisites_available": true}
```

以下标准库函数接收 CLI 的绝对路径，先判断退出码再解析 JSON；诊断失败时保留 stderr 原因，供调用方的环境修复或升级流程使用：

```python
import json
from pathlib import Path
import subprocess
import sys


def doctor_platform(cli):
    result = subprocess.run(
        [sys.executable, "-B", str(cli), "doctor", "--json"],
        text=True, encoding="utf-8", capture_output=True, timeout=30, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)
```

在 CLI 所在目录调用 `doctor_platform(Path("agentspec.py").resolve())`，可取得平台能力结果；函数沿用当前目录，不创建项目文件。

成功表示接口先决条件满足；项目内容、文件权限和实际读取及加锁由后续 check 或任务命令验证。

## 完成前的候选证据预检

对任务卡中已经保存的验收谓词，可在提交 done 前运行只读预检，每条证据使用一次 `--evidence`；例如验收命令为下列 cmd 的任务：

```sh
python3 agentspec.py task evidence-check G-0001 --evidence '{"cmd":"python3 -m unittest discover -s tests","exit":0,"output_tail":"OK"}'
```

命令在只读项目锁内校验任务与黑板快照，再按 cmd 匹配各条证据，比较 expect_exit（默认 0）和 expect_contains。证据格式与 done 相同，重复 cmd、缺证据或不符谓词时退出 1，stderr 说明原因，stdout 为空。

追加 `--json` 可取得机器可读成功结果，字段为 `task_id`（任务 ID 字符串）和 `command_count`（已通过预检的验收命令数，整数）；仅在退出码为 0 后解析 stdout，失败时仍无部分 JSON 输出，默认文本输出保持原样。

预检可在停止自动化期间运行，使用调用方提供的已记录输出，不执行验收命令或持久化 evidence；成功仅表示候选证据满足当前任务的验收谓词，完成操作与独立审查仍由各自验证门处理。

## JSON 与退出码

成功时 stdout 是一个 JSON 对象，字段值均为整数，计数来自已校验快照：

| 字段 | 含义 |
| --- | --- |
| `session_count` | 登记会话数 |
| `task_count` | 任务卡数，包含 G 目标 |
| `blackboard_event_count` | 黑板全部事件数 |

退出码 0 表示本命令校验通过，stderr 为空；读取或一致性校验失败时返回 1，原因写入 stderr，stdout 为空；参数使用错误返回 2。自动化调用方应先判断退出码，再解析结果。

从 CLI 所在目录加载下面的函数，向 `project` 传入待检查项目路径：

```python
import json
from pathlib import Path
import subprocess
import sys

CLI = Path("agentspec.py").resolve()


def check_project(project):
    result = subprocess.run(
        [sys.executable, "-B", str(CLI), "check", "--json"],
        cwd=project, text=True, encoding="utf-8", capture_output=True,
        timeout=30, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout)
```

调用 `counts = check_project(Path.cwd())` 后，可将已校验计数用于验证记录；失败异常应交由原任务的重试或升级流程处理。

## 只读与交付

停止自动化期间仍可运行 check，停止标记及原因保持不变；未初始化项目会检查失败，命令不会创建布局、修复任务或发布黑板链头。遇到中断提交时，由执行方按原请求恢复，再重新检查，具体认领恢复示例见 [REPORT.md](REPORT.md)。

`check` 提供聚合校验与数量；[report](REPORT.md) 提供任务明细和最近事件。check 还校验会话/register、依赖存在性和入口文件；report 的字段与校验范围见报告文档。两次命令分别取得锁与快照，期间有写入时其计数可能不同，交付调用方应按各自快照记录结果。

[聚合检查测试](tests/test_project_check.py) 覆盖同锁读取、JSON/文本模式、停止状态、无写入及损坏数据拒绝路径。
