# track9-package S2 交付摘要

状态：`S2-READY`，提交主智能体验收。此 READY 指本轨装配阶段已完成，不替代主会话验收。

构建入口 `build_package.py` 按 `PACKAGE-FILES.json` 显式复制快照文件，并输出含路径、来源、长度和 SHA-256 的 `PACKAGE-MANIFEST.json`。`stage_sources.py` 只从授权的 track1/2/3/4 公开源码及本轨文件建立有摘要的快照；兄弟轨未修改。本轮快照含 21 项真实文件，包内清单含 22 项。分发清单额外包含 track3 安装器依赖的真实 `distribution/agentspec.py` 和 `distribution/spec.md`。

分发清单：`spec.md`、`agentspec_core.py`、`agentspec.py`、`blackboard.py`、`gate.py`、`install.py`、`automation_guidance.py`、`role_mapping_template.py`、`verification_template.py`、`template_sync.py`、`templates/{AGENTS.md,CLAUDE.md,GEMINI.md,copilot-instructions.md,cursor-rules.md,README-片段.md,VERIFY.md,ROLE-MAP.md}`、`component_probe.py`、`SOURCE-MANIFEST.json`。复制清单包含三轨实现文件及安装模板/公开依赖，不含兄弟轨 fixture。

在仓库根目录复现构建和真实安装闭环：

```sh
python3 -B stage_sources.py --upstream .. --output sources-rerun2-20261224
python3 -B build_package.py --sources sources-rerun2-20261224 --output package-rerun2-20261224
python3 -B verify_distribution.py --package package-rerun2-20261224 --project acceptance/real-s2-rerun2-20261224
python3 -B -m unittest discover -s tests
```

`verify_distribution.py` 在全新项目内依次运行包内 `install.py`、CLI `init`、主会话注册、`check --json`、模块集成探针、再一次 `check --json` 和 `report`。探针确认 core 校验已安装会话、gate 接受真实 CLI check evidence、gate 使用同一安装目录的 blackboard 校验/追加事件。验证报告要求 stdout JSON 与恰好一份落盘 JSON 完全一致，并核对安装 spec 内容等于真实 core spec。逐步精确 argv、stdout/stderr、退出码、耗时和模块加载路径写入项目内 `S2-EVIDENCE.json`。

已验证成功产物：`acceptance/real-s2-rerun2-20261224/`，证据 `acceptance/real-s2-rerun2-20261224/S2-EVIDENCE.json`。install/init/register/check-before-components/real-components/check/report 均 exit 0；最终 check 为 1 session、0 task、2 blackboard events。真实模块均由 `.agent/tools/modou/` 加载，gate 通过，报告与 stdout 一致。复制 SHA-256 由 package manifest 与 source manifest 交叉核验。

拒绝反例：缺少真实源码时构建入口返回 2、不写 stdout 且不创建输出。正反例均由 `tests/` 覆盖。全量命令 `python3 -B -m unittest discover -s tests`：2 项通过，exit 0，用时 0.461s。无契约疑问或接口变更。

范围限制：此交付验证真实分发、安装及 init/check/report，并证明 core/gate/blackboard 参与；测试项目未创建任务卡，也未在真实组件上自动执行触发到跟进的完整业务编排。track5 既有闭环为 fixture 证据，不作为本轨真实装配证明。主会话可依上述命令接入同一包文件清单和验证入口。
