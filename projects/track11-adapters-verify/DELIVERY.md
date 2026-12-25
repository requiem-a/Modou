# track11 验证器交付说明

S1-READY：主智能体已于 2026-12-24 验收通过（提交 `9142136`）。验收范围为显式 `--install-runtime` 模式下的四入口安装与共享 CLI；不代表私有 agent 运行时加载或整体 S2/S3 已验证，当前等待集成。

## 运行与输入

在本轨目录执行：

```sh
python3 -B verify_adapters.py manifest.json
```

`manifest.json` 顶层恰含 `claude-code`、`codex`、`pi`、`cursor` 四项，每项包含：

| 字段 | 含义 |
| --- | --- |
| `required_files` | 安装后必须存在的非空普通文件，路径相对安装目录 |
| `install` | 安装命令参数数组，首项为本轨内的 Python 脚本路径 |
| `dry_run` | dry-run 命令参数数组，格式同上 |
| `check` | 安装后 check 命令参数数组，格式同上 |

参数内的 `{target}` 替换为该入口独立的临时安装目录。脚本以当前 Python 的 `-B` 模式执行，工作目录为 `{target}`，不经 shell；每条命令超时为 30 秒。真实参数取自 track3 实现，本交付不假定其 CLI 选项。

## 已实现的验收行为

每个入口依次执行空目录 dry-run、安装、重复安装、安装后 dry-run、check；失败即停止该入口，其他入口继续执行。

- 所有命令均须退出 0。
- 安装后 `required_files` 中的文件须存在且非空。
- 两次 dry-run 及重复安装前后的目录、文件内容、权限和符号链接须一致。
- 四入口全部成功时，验证器退出 0；否则退出 1，stdout 给出汇总 JSON。

各入口的安装目录及 `result.json` 保留在 `.adapter-runs/`；结果含阶段、退出码、stdout/stderr 各最后 4000 字符、错误及证据路径。该目录已忽略，不自动清理。

## 验证证据及范围

```sh
python3 -B -m unittest discover -s tests -v
```

全量测试仍为五项：三项 fixture 只验证 harness；两项真实验收验证四入口完整安装成功、已安装 CLI 对未初始化项目 check 退出 1。15 项真实源文件（安装器及四辅助模块、八模板、distribution 两文件）已与兄弟轨逐文件 SHA-256 对照，见 `evidence/source-sync.json`。文件比较仅覆盖 `{target}`，不比较 mtime，也不构成操作系统沙箱。

## 真实实测结果与问题清单

真实实测命令：`python3 -B verify_real_adapters.py`，退出 0。该脚本为每个入口执行真实 `install.py <target> --install-runtime`，dry-run、install、reinstall、安装后 dry-run 和 check-updates 共 20 个阶段均退出 0。之后直接执行安装目录中的 `.agent/tools/modou/agentspec.py check` 和 `report`，四组均退出 0；验证器不再额外 init。汇总的 `installer_ok`、`standalone_ready`、`report_ok` 均为 true。证据见 `evidence/real-manifest.json`、`evidence/real-adapters.json` 和 `.adapter-runs/`。

交主智能体的问题清单：旧 spec/CLI 缺失问题在显式完整安装模式关闭；默认不传 `--install-runtime` 仍只安装模板，本轮四入口缺少 spec/CLI 的真实结果及命令保留在 `evidence/default-install-adapters.json`、`evidence/default-install-manifest.json`。调度集成须使用完整模式；`--check-updates` 只比较文件，运行时验收应调用实际安装的 CLI。旧缺口证据保留在 `evidence/before-runtime-integration.json`。以上仅验证文件安装与共享 CLI，不证明 Claude Code/Codex/Pi/Cursor 私有运行时实际加载了入口。
