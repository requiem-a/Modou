# PROGRESS

- S1-READY
- 状态：本轨 S1 适用项完成，主会话证据审查通过，待集成；继续冻结新增功能。
- 已完成：按 DECISIONS.md 实现主目标、领域及任务关系校验，授权依据与验收谓词/evidence schema、黑板哈希链和规则映射纯函数。
- 最近实现：修复既有省略秒时间戳接受路径中的亚微秒精度丢失，保留原始小数后再进行单调性比较；保持标准库当前秒小数解释及既有语法接受范围，未改共享契约或接口。
- 本轮完成：修复证据复核示例对 JSON 结构错误的延迟拒绝，在源码扫描前校验非空数组、首项对象及 source_sha256 对象类型，结构错误统一抛出 ValueError 并保留证据路径。正反例覆盖损坏 JSON、错误顶层、空数组、错误首项及缺失/类型错误摘要字段，确认拒绝时不扫描或读取源码，合法证据继续通过；仅用内存替身，核心实现与接口未改。两模块定向 33 项及全套 343 项测试通过，S1-EVIDENCE.json 已刷新且 30 个源码摘要匹配。
- 历史复核（2026-12-18）：52 次记录均为 297 项测试通过、保持 S1 冻结且等待集成；期间证据验收及 29 个源文件摘要复核通过，未出现新的实现任务或缺陷反馈。
- 测试（2026-12-20）：`python3 -B -m unittest discover -s tests` 全部 343 项通过，退出码 0；`python3 -B -m unittest tests.test_source_integrity tests.test_documentation_examples` 定向 33 项通过，S1-EVIDENCE.json 验收和 30 个源码摘要匹配；新增回归修复前暴露异常类型不统一及错误结构仍触发扫描，修复后全部通过。
- 下一步：等待集成接入当前核心，继续复核摘要映射值格式错误的拒绝与诊断；省略秒语法和冲突快照权威来源继续待主会话裁决。保持核心实现冻结，仅处理集成反馈、契约裁决或新的可复现缺陷。
- 契约疑问：1) evidence 重试历史选择策略仍未裁决，当前要求调用方提供无重复 cmd 的结果快照。2) 旧字符串验收项无法自动推导 cmd，须显式迁移为裁决对象。3) prev_hash/head 存储及 sessions/domains 文件读取归属适配层。4) 真人标识格式及身份认证未定义；核心仅精确比对调用方提供的可信真人集合，适配层负责可信来源，不凭字符串声称身份真实。5) ISO 本地时间小数出现在小时或分钟后时是否拒绝仍待裁决；当前继续沿用标准库的秒小数解释，已修复该既有接受路径的精度损失，未裁定语法保留策略。6) 领取时 task 参数与任务索引同 ID 记录冲突的权威来源未裁决；现实现按 task 参数状态检查、索引用于依赖及父关系，pending 参数配 claimed/done 索引仍通过，改传索引记录则拒绝；是否增加一致性约束及领取原子更新归属待主会话裁决。均不自行改 CONTRACT.md。

## S1 交付摘要
- 模块：agentspec_core.py 提供命名/领域/主目标、任务 schema/父子关系/依赖/状态机、S1 验收谓词/evidence/done 门、授权依据/真人审批/模式矩阵组合门、14 种黑板事件/任务引用/canonical SHA256 链/genesis/head 及规则执行者完整性纯函数；spec.md 为 Modou 规范与执行者表。
- 裁决覆盖：DECISIONS 1/2/3/4/7 的纯函数部分已实现；5 的扩展领域与内置领域并集已实现。2 的文件追加/head 原子更新、5/6 的文件读取登记及 8 的模板安装归其他轨，不以本轨 S1-READY 声称已完成。当前测试基线为 343 项。
- 验收谓词：`{"cmd":"python3 -B -m unittest discover -s tests","expect_exit":0,"expect_contains":"OK"}`；S1-EVIDENCE.json 保存本轮 stdout/stderr 合并输出、命令及退出码，可直接传入 validate_acceptance_evidence；本轮 343 项测试通过，source_sha256 记录本次运行的源文件集合与内容摘要，须另行按下述代码复核；快照不认证来源，核心 evidence 门只校验验收结果，不自动校验此扩展字段。
- 已知限制：库不执行命令/规则、不写文件、不编排运行器；任务 schema 不隐式授权，执行方须调用组合授权门。真人身份依赖调用方可信集合；旧字符串 acceptance 只读兼容，done 须迁移；evidence 为无重复 cmd 快照。哈希链完整性依赖可信 head，不能替代身份认证或阻止被完整重算的历史；正则 helper 无硬超时。交付留痕不证明外部产物存在，session 登记、路由、Watchdog、重试上限与报告/PR 由其他轨处理。

## S1 证据新鲜度复核
在本轨目录运行以下标准库代码，内容变化或文件集合增删均应停止使用旧证据并重新运行测试；这不是身份认证，PROGRESS.md 与证据文件自身不进入摘要以避免循环。

```python
import hashlib, json
from pathlib import Path
from tests.test_source_integrity import _read_source_bytes, _require_source_path, _test_source_paths
evidence_path = Path("S1-EVIDENCE.json")
_require_source_path(evidence_path, filename=str(evidence_path), test_root=Path("."))
records = json.loads(evidence_path.read_text(encoding="utf-8"))
if not isinstance(records, list) or not records or not isinstance(records[0], dict):
    raise ValueError(f"{evidence_path}: 证据须为非空数组且首项为对象")
record = records[0]
if not isinstance(record.get("source_sha256"), dict):
    raise ValueError(f"{evidence_path}: 测试证据与当前源码不匹配：source_sha256 须为对象")
paths = [Path("agentspec_core.py"), Path("spec.md"), *_test_source_paths(Path("tests"))]
current = {
    str(p): hashlib.sha256(_read_source_bytes(p, filename=str(p), test_root=Path("."))).hexdigest()
    for p in sorted(paths)
}
if record.get("source_sha256") != current:
    raise ValueError("测试证据与当前源码不匹配")
```

## 契约疑问 5：省略秒小数语法复现
以下代码展示当前接受行为与标准库解析结果，供主会话裁决语法保留策略；25 点写法作为非法时钟对照。当前标准库把小时/分钟后的 `.5` 或 `,5` 解释为秒的小数。

```python
from datetime import datetime
from agentspec_core import validate_blackboard_event

base = dict(session="主会话", type="note", task=None,
            msg="时间语法对照", prev_hash="0" * 64)
for clock in ("12", "1230", "12:30", "25"):
    for mark in (".", ","):
        ts = f"2026-12-16T{clock}{mark}5Z"
        event = dict(base, ts=ts)
        before = event.copy()
        try:
            validate_blackboard_event(event)
        except ValueError as error:
            print(ts, "rejected:", error)
        else:
            print(ts, "accepted:", datetime.fromisoformat(ts[:-1] + "+00:00").isoformat())
        assert event == before
```

## 契约疑问 6：领取快照冲突复现
以下代码在本轨目录运行，仅输出当前实现行为供主会话裁决，不定义新的权威来源规则。pending/pending 为一致基线；索引已 claimed/done 时，对比调用方旧参数与索引记录，且检查输入未被修改。

```python
import copy
from agentspec_core import validate_task_claim

pending = dict(id="T-0002", title="领取快照复核", level=2, domain="开发",
               owner="二级-开发-01", parent="T-0001", deps=[], status="pending",
               acceptance=[{"cmd": "local-check"}], created_at="2026-12-16T00:00:00Z")
for status in ("pending", "claimed", "done"):
    index = {"T-0001": {"id": "T-0001", "level": 1},
             pending["id"]: dict(pending, status=status)}
    for source, task in (("task", pending), ("index", index[pending["id"]])):
        before = copy.deepcopy((pending, index))
        try:
            validate_task_claim(task, index)
        except ValueError as error:
            print(status, source, "rejected:", error)
        else:
            print(status, source, "accepted")
        assert (pending, index) == before
```
