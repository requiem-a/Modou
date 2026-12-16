# PROGRESS

- S1-READY
- 状态：本轨 S1 适用项完成，等待主会话审查；冻结新增功能。
- 已完成：按 DECISIONS.md 实现主目标、领域及任务关系校验，授权依据与验收谓词/evidence schema、黑板哈希链和规则映射纯函数。
- 本轮完成：精简文档示例测试，合并 6 处章节定位/代码提取/编译重复逻辑，统一要求章节唯一且含一个示例；保留现有测试方法及授权、完成、领取、哈希、新鲜度全部正反例断言，完整测试通过并刷新验证 S1-EVIDENCE.json，未修改核心接口或 CONTRACT.md。
- 测试：`python3 -B -m unittest discover -s tests`，234 项全部通过，退出码 0。
- 下一步：保持 S1-READY 与功能冻结，由主会话读取 S1-EVIDENCE.json 按验收谓词审查并集成；实现或测试变更后须重新运行并刷新证据，仅推进审查反馈或已证实的边界缺陷修复。
- 契约疑问：1) evidence 重试历史选择策略仍未裁决，当前要求调用方提供无重复 cmd 的结果快照。2) 旧字符串验收项无法自动推导 cmd，须显式迁移为裁决对象。3) prev_hash/head 存储及 sessions/domains 文件读取归属适配层。4) 真人标识格式及身份认证未定义；核心仅精确比对调用方提供的可信真人集合，适配层负责可信来源，不凭字符串声称身份真实。均不自行改 CONTRACT.md。

## S1 交付摘要
- 模块：agentspec_core.py 提供命名/领域/主目标、任务 schema/父子关系/依赖/状态机、S1 验收谓词/evidence/done 门、授权依据/真人审批/模式矩阵组合门、14 种黑板事件/任务引用/canonical SHA256 链/genesis/head 及规则执行者完整性纯函数；spec.md 为 Modou 规范与执行者表。
- 裁决覆盖：DECISIONS 1/2/3/4/7 的纯函数部分已实现；5 的扩展领域与内置领域并集已实现。2 的文件追加/head 原子更新、5/6 的文件读取登记及 8 的模板安装归其他轨，不以本轨 S1-READY 声称已完成。
- 验收谓词：`{"cmd":"python3 -B -m unittest discover -s tests","expect_exit":0,"expect_contains":"OK"}`；S1-EVIDENCE.json 保存本轮 stdout/stderr 合并输出、命令及退出码，可直接传入 validate_acceptance_evidence；本轮 234 项测试通过，source_sha256 记录本次运行的源文件集合与内容摘要，须另行按下述代码复核；快照不认证来源，核心 evidence 门只校验验收结果，不自动校验此扩展字段。
- 已知限制：库不执行命令/规则、不写文件、不编排运行器；任务 schema 不隐式授权，执行方须调用组合授权门。真人身份依赖调用方可信集合；旧字符串 acceptance 只读兼容，done 须迁移；evidence 为无重复 cmd 快照。哈希链完整性依赖可信 head，不能替代身份认证或阻止被完整重算的历史；正则 helper 无硬超时。交付留痕不证明外部产物存在，session 登记、路由、Watchdog、重试上限与报告/PR 由其他轨处理。

## S1 证据新鲜度复核
在本轨目录运行以下标准库代码，内容变化或文件集合增删均应停止使用旧证据并重新运行测试；这不是身份认证，PROGRESS.md 与证据文件自身不进入摘要以避免循环。

```python
import hashlib, json
from pathlib import Path
record = json.loads(Path("S1-EVIDENCE.json").read_text(encoding="utf-8"))[0]
paths = [Path("agentspec_core.py"), Path("spec.md"), *Path("tests").rglob("*.py")]
current = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}
if record.get("source_sha256") != current:
    raise ValueError("测试证据与当前源码不匹配")
```
