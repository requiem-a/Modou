# PROGRESS

- 状态：S1-READY（2026-12-24，stage=commit；主智能体验收通过，四入口适配器实测阶段冻结）。
- 主智能体验收通过（2026-12-24）：15/15 项真实源码快照与 track3 当前公开源 SHA-256 一致；亲跑定向真实正反例 2 tests（1.969s，进程 2.018093s），自包含候选目录 READY 前唯一一次全量 5 tests（2.412s，进程 2.457049s），均 exit=0。四入口 20/20 安装阶段、四个 check/四个 report 成功，报告与唯一落盘 JSON 一致，未初始化项目四入口 check 均被拒绝；源码摘要前后一致。证据见 `coordinator/TRACK11-S1-EVIDENCE.json`；结论限入口文件与共享 CLI，不代表私有 agent 运行时加载或 S2/S3 整体完成。
- 本轮交付：发现真实 install.py 已变更，同步本轨真实源码、模板及 distribution 两文件；15 项源文件 SHA-256 对照见 `evidence/source-sync.json`。未修改兄弟轨，未新增测试数。
- 验收谓词：Claude Code/Codex/Pi/Cursor 四项目均使用真实 `install.py <target> --install-runtime`；空目录 dry-run、安装、重装、安装后 dry-run、check-updates 共 20/20 阶段退出 0，重装和 dry-run 目录快照不变，必需入口、spec、CLI 非空。
- runtime 验收：`verify_real_adapters.py` 直接调用目标内 `.agent/tools/modou/agentspec.py`，不额外 init；四个 check 及四个 report 均退出 0，汇总 installer_ok/standalone_ready/report_ok 均为 true。
- 正反例：现有两项真实验收测试更新为完整安装成功、已安装 CLI 对未初始化项目 check 退出 1；沿用三项 harness 测试。初次负例断言依赖旧锁文件诊断而失败，改为核对实际拒绝退出码后全绿。
- 验证：`python3 -B verify_real_adapters.py` 退出 0；`python3 -B -m unittest discover -s tests`，5 项通过，退出码 0（4.691s）。
- 问题清单（交主智能体）：旧 spec/CLI 缺失问题在显式 --install-runtime 模式关闭；默认无该参数仍仅装模板，四项目缺少 spec/CLI 的实测保存在 `evidence/default-install-adapters.json`。check-updates 仅比较文件，不能替代运行时 check；调度集成须使用完整模式并运行实际 CLI。
- 证据：`evidence/real-manifest.json`、`evidence/real-adapters.json`、逐入口 `.adapter-runs/*/result.json`；原缺口证据保留在 `evidence/before-runtime-integration.json`，默认模式命令见 `evidence/default-install-manifest.json`。
- 契约疑问：无；限制为本地 Python 标准库进程实测，未验证 agent 私有运行时加载行为。
- 下一步：主智能体验收本轮真实证据及默认模式限制；本轨停止扩展，等待验收。
