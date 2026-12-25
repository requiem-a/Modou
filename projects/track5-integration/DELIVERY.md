# track5-integration 交付摘要

状态：S2-READY（2026-12-24）；本轮验收范围是四轨真实源码的本地分发、G 主目标事件互操作与最小跨模块闭环。

- 分发入口：`python3 package/build_real.py <已存在的新项目目录>`；构建器只读 track1/2/3/4 源码，在目标内生成独立 `modou/` 包和 `BUILD-MANIFEST.json`。构建器在本轨适配层把 track4 blackboard 的任务 ID 校验扩为 `T-####`/`G-####`，并把源路径及源/适配 SHA-256 写入清单；gate 导入时临时绑定同包 blackboard，复制包不依赖兄弟轨 `sys.path`。
- 真实组件：track1 `agentspec_core.py/spec.md`，track2 `agentspec.py`，track3 `install.py`、distribution 和 templates，track4 `blackboard.py/gate.py`；构建清单在 `real-s2-acceptance-20261224/closed-loop/project/modou/BUILD-MANIFEST.json`。
- 闭环证据：实际 CLI init/assess/session/task lifecycle/check/report；track1 core 与 track4 gate 正反验收；track4 blackboard 保留 trigger→assess→test→done→deliver→followup 留痕。T-0002 成功交付；T-0003 worker exit=5、gate 拒绝、CLI done exit=1、任务留在 review，证据写入新项目 `failed-evidence.json`。
- 缺依赖拒绝：复制真实包时省略 blackboard.py，真实 init exit=1 且未创建 `.agent`，保留完整副本及 stderr，见 `real-s2-acceptance-20261224/closed-loop-missing-blackboard/evidence.json`。
- G 主目标互操作：真实 CLI 领取 `G-0001` 后，同包 `blackboard.read_events` 可读取该事件；非法 `X-0001` 仍拒绝。复现命令见 `python3 -m unittest discover -s tests -p 'test_real_distribution.py' -v`，证据目录为本轮新增 `real-s2-g-goal-interop-20261224/`。
- 复现：`python3 -m unittest discover -s tests -p test_real_distribution.py -v`；增加 `MODOU_REAL_OUTPUT=<尚不存在的本轨目录>` 可保留真实新项目与独立缺依赖副本。本轮完整闭环证据见 `real-s2-acceptance-20261224/closed-loop/evidence.json`。
- 最终复制项目再次 check/report 均 exit=0；三份实现逐字节来自公开源码，blackboard 的 G 互操作适配及源/适配 SHA-256 见 `real-s2-g-goal-interop-20261224/project/modou/BUILD-MANIFEST.json`。
- 全量验证：`python3 -m unittest discover -s tests`，140 项通过，exit=0，12.130 秒；本轮复跑无失败。

本轨未修改共享契约或兄弟轨源码；使用 Python 标准库。`package/__main__.py` 对 symlink loop 使用严格路径解析，保留 Python 3.13 下的循环链接拒绝诊断。
