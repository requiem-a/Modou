# Modou：本地自动化演示

在项目根目录执行以下命令；需要 Python 3.12 或更新版本，仅使用标准库。

## 复现

先运行本地测试：

```bash
python3 -m unittest discover -s tests
python3 -m unittest discover -s demo/sample_tests
```

下面的入口先验证默认 observe 不建票，再以 auto 模式运行真实示例验收、生成交付报告并路由跟进消息，最后输出完整 JSON 产物：

```bash
python3 - <<'PY'
import json
from demo.blackboard import verify_chain
from demo.delivery import validate_report
from demo.workflow import run_demo

observed = run_demo()
assert observed["tasks"] == []
assert observed["assessment"]["decision"] == "would-accept"
result = run_demo("auto", approved_by="demo-owner",
                  followup_message="复查空白名称\u2028边界")
assert result["tasks"][2]["status"] == "done"
assert validate_report(result["delivery"])
assert verify_chain(result["blackboard"])
assert result["followup"]["session"] == "二级-开发-01"
assert result["blackboard_jsonl"].isascii()
assert r"\u2028" in result["blackboard_jsonl"]
assert "\u2028" not in result["blackboard_jsonl"]
records = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
assert records == result["blackboard"]
assert verify_chain(records)
assert json.loads(records[-1]["msg"])["message"] == "复查空白名称\u2028边界"
print(json.dumps(result, ensure_ascii=False, indent=2))
PY
```

## 从 JSONL 恢复跟进

下面先运行一次演示，再从内存中序列化的任务与黑板快照恢复上下文；跟进只路由并追加事件。示例复用末条事件时间，符合时间单调不减规则。

```bash
python3 - <<'PY'
import json
from demo.blackboard import chain_events, verify_chain
from demo.followup import route_followup
from demo.workflow import run_demo

completed = run_demo("auto")
snapshot = json.dumps({"task": completed["tasks"][2],
                       "jsonl": completed["blackboard_jsonl"]}, ensure_ascii=True)
restored = json.loads(snapshot)
task, original_jsonl = restored["task"], restored["jsonl"]
records = [json.loads(line) for line in original_jsonl.splitlines()]
assert verify_chain(records)
delivery_event = next((row for row in reversed(records)
                       if row["type"] == "deliver" and row["task"] == task["id"]), None)
if delivery_event is None:
    raise ValueError("recovery requires a recorded delivery")
report = json.loads(delivery_event["msg"])
followup = route_followup(report, "恢复后复核交付", task=task, blackboard=records)
continued = chain_events([*records, {"ts": records[-1]["ts"], **followup}])
assert continued is not None
assert continued[:-1] == records
jsonl = "\n".join(json.dumps(row, ensure_ascii=True) for row in continued)
assert jsonl.isascii() and jsonl.startswith(original_jsonl + "\n")
reloaded = [json.loads(line) for line in jsonl.splitlines()]
assert verify_chain(reloaded) and reloaded == continued
assert followup["session"] == report["worker"] == task["owner"]
assert json.loads(reloaded[-1]["msg"])["dispatchId"] == task["dispatchId"]
print(json.dumps({"task": task, "delivery": report, "followup": followup,
                  "original_jsonl": original_jsonl, "blackboard_jsonl": jsonl},
                 ensure_ascii=True))
PY
```

缺少该任务的交付记录或任务 dispatchId 与报告不一致时，恢复示例报错停止，不追加 followup、不重新执行验收。
黑板可含多个任务及同任务的历史交付；恢复只选择当前任务最新的 deliver。其他 worker 的交付排在末尾也不会改变路由，仅有其他任务交付时仍报错。
当前任务最新 deliver 的 dispatchId 不匹配时，即使历史交付与任务快照匹配，恢复仍报错停止，不回退旧报告。
最新 deliver 的 msg 无法解析为 JSON 时同样终止；即使历史报告合法且匹配当前任务，也不回退、不路由跟进或追加事件。
最新 msg 虽是合法 JSON，但报告容器、必填字段、done 状态或 evidence 不符合 schema 时，跟进验证同样拒绝，不回退历史报告或追加事件。
报告字段类型完整时仍逐条复核 acceptance：命令不匹配、退出码错误或缺少要求的输出片段均会拒绝恢复，不回退历史交付。
多条 acceptance 必须全部有合格 evidence；仅保留第一条或最后一条证据都会拒绝恢复，完整证据才允许追加跟进，恢复过程不重新执行验收。
报告与任务快照一致时，验收按 cmd 匹配证据：完整 evidence 即使与 acceptance 顺序相反也可恢复，输出保留原证据顺序及对应命令的输出片段。
倒序证据齐备时，首条或末条任一退出码失败仍拒绝恢复；另一条证据成功不会放行，也不会追加跟进。
expect_contains 只核对同一 cmd 的 output_tail；两条命令都成功、但所需片段仅出现在另一条命令的输出中时，仍拒绝恢复。
同一 cmd 的重复 evidence 一律拒绝：先失败后成功、先成功后失败或两条都成功均不会通过恢复验证，记录不会相互覆盖。
重复记录退出码均成功、仅一条输出满足 expect_contains 时，无论合格输出位于前后均拒绝恢复，不挑选其中一条放行。
拒绝重复证据后，可更新任务为完整且无重复的证据并追加修正的 deliver，再次恢复即可跟进；原先的重复证据交付仍保留在历史黑板中，恢复不重跑验收。
仅更新任务证据和返回对象 delivery、未追加修正 deliver 时，恢复仍读取黑板中最新的无效报告并拒绝，不追加跟进或输出产物。
已追加修正 deliver、但 done 任务仍保留旧重复证据时也拒绝恢复；任务证据与最新交付一致后才允许跟进。
任务证据即使与修正交付完全一致，pending、claimed、doing、review 或 blocked 状态仍不能跟进；必须为 done。
done 任务的 owner 必须与最新交付报告的 worker 一致；仅把 owner 改为其他合法二级会话也会拒绝恢复，不向其他会话分派跟进。
最新 deliver 事件的 session 也必须与任务 owner 一致；即使报告内容完全匹配、黑板链有效，由其他会话记录的交付仍不能用于恢复跟进。
交付归属错误被拒绝后，原 worker 追加合法 deliver 即可恢复跟进；错误事件及历史 JSONL 前缀保留，恢复不重新执行验收。
同任务同尝试已有合法交付时，随后由错误 session 记录的相同报告仍会使恢复被拒绝；不能借用前条交付的正确归属放行。
deliver 事件 task 指向当前任务、但报告 taskId 属于其他任务时，即使 worker、尝试号和证据一致且报告 schema 合法，也拒绝恢复跟进。
报告 taskId 即使匹配当前任务，也不能借用 task 指向其他任务的 deliver 事件；缺少当前任务交付时仍报错，不进入跟进路由。
合法报告只记录在当前任务的 note 或 handoff 中也不算交付；没有当前任务 deliver 时，恢复报错且不追加跟进、不重新执行验收。
合法 deliver 之后即使追加含不同尝试报告的 note/handoff，也不会遮蔽交付；恢复仍使用当前任务最新 deliver，并保留普通记录及历史前缀。
后续 note/handoff 的 msg 可以是非 JSON 文本（含换行、Unicode 行分隔符）；恢复只解析选中的 deliver，普通消息仍完整保留在 ASCII JSONL 中。
合法交付后已有当前任务 followup 时，再次恢复仍选择最新 deliver，完整保留历史跟进且只追加一条新跟进；任务与报告不变，验收不重新执行。
其他任务的 followup 排在末尾也不会改变当前任务的跟进路由，历史事件完整保留；若没有当前任务 deliver，仍报缺少交付，不借用其他任务的跟进恢复。
当前任务曾有合法交付与跟进，随后最新 deliver 的尝试号失配时，恢复仍拒绝，不回退旧交付、不追加跟进、不重跑验收，原快照保持不变。
尝试号失配被拒绝后，原 worker 可追加匹配当前任务尝试号的合法 deliver 再恢复；历史跟进与错误交付保留，本次只追加一条新跟进且不重跑验收。
将修正后的恢复结果再次作为快照输入时，两条或三条历史 followup 均按原顺序保留，每次调用只追加一条新跟进，继续使用最新合法交付且不重新执行验收。
多次恢复后，任务快照的 dispatchId 推进但尚无对应交付时拒绝恢复；追加匹配新尝试号的合法 deliver 后，跟进使用新尝试号，旧跟进与历史前缀完整保留，恢复不重跑验收。
新尝试改由新 worker 接管时，交付报告与事件会话须匹配新 owner；旧 worker 提交的新尝试报告仍会被拒绝，合法交付后跟进直达新 owner，旧 worker 的历史交付与跟进按原顺序保留。
接管后的恢复产物可继续恢复：快照沿用最新任务 owner 与尝试号，新旧 worker 的跟进混合记录保持原序，每次仅向新 owner 追加一条跟进，不重新执行验收。
混合会话历史下，任务快照若仅将 owner 错误还原为旧 worker，即使最新报告、尝试号与验收证据均有效，恢复仍拒绝，不回退旧 worker 的历史交付、不追加跟进且保持输入快照不变；使用正确 owner 的同一历史快照可正常恢复。

## 产物与验证门

blackboard_jsonl 每个事件占一行，使用 ASCII 转义表示中文和 Unicode 行分隔符；逐行 json.loads 后恢复原文。此输出转义不改变黑板哈希所使用的 UTF-8 canonical JSON：解码得到的记录仍可直接用 verify_chain 验证。

- `tasks`：G-0001 主目标、T-0001 一级任务、T-0002 二级任务；每张票保留授权依据与验收谓词。
- `delivery`：已完成二级任务的 `taskId`、`dispatchId`、`worker`、命令退出码与输出、交付时间和规则来源 `demo-local-greeting`。报告还包含 `acceptance`、`evidence`、`delivered_at`、`source` 字段。
- `blackboard` / `blackboard_jsonl`：trigger → assess → progress（建票）→ claim/progress（领取执行）→ test → review → done → deliver → followup；事件含时间、会话和任务引用。
- `followup`：路由目标直接为原二级 worker，消息内保留 `taskId`/`dispatchId`；这里返回路由事件，字段为 `session`、`type`、`task`、`msg`，不连接外部消息服务。

执行器实际运行 `python3 -m unittest discover -s demo/sample_tests`，验证现有 `demo/greeting.py` 的正常问候、名称去空白与非法输入；独立测试目录避免递归运行演示集成测试。

observe 仅留下触发/评估记录，off 需要 `explicit=True`，auto 需要规则匹配；`matched=False` 拒绝自动执行。领取门拒绝未完成依赖，验证门按 cmd 匹配每条验收谓词；done 门重新核验证据并拒绝过期尝试。验收失败保留 doing 状态和证据，不生成交付报告。
验收命令超时记录退出码 124，命令启动失败记录退出码 127；两种情况都保留可验证的 evidence，并由验证门拒绝未达成的验收。
异常类型名或 note 内容含 Unicode 行分隔符时仍可 ASCII JSONL 往返并验证哈希链，保持单条记录。
异常类型名含 U+0085/U+2029 时也保持 JSONL 往返稳定。
note 同时含多个 Unicode 行分隔符时仍保持单条 JSONL 记录与消息完整。
note 含孤立代理码点时仍安全序列化并验证哈希链。
嵌套 evidence 的孤立代理码点在值、字符串键和复合键审计中均安全转义。
碰撞的孤立代理转义键仍按审计键记录保留全部映射项。
复合键可区分含孤立代理码点与字面转义文本，并保持重复审计消息稳定。
frozenset 复合键区分孤立代理成员与字面转义成员并保持顺序稳定。
同类型同转义值的成员再按原代理码点排序，跨插入顺序与 Python 哈希种子保持审计消息一致。
frozenset 字符串成员同时记录代理码点的原字符位置，区分代理码点序列相同但位置不同的成员，并以位置消除排序歧义。
普通字符串映射键发生转义碰撞时也记录代理码点原字符位置（按 Unicode 字符计数），保留全部键及原插入顺序。
多层碰撞映射中的共享值仍分别审计，回指活动映射的循环值标为 CircularReference，黑板链保持有效。
tuple 映射键保留原有 repr 字段并递归记录成员类型/代理位置；frozenset 成员复用同一记录，便于检查嵌套复合键。
frozenset 项在类型、repr 与代理元数据相同时，再按完整规范化成员记录排序，确保嵌套 tuple 元数据差异不会随哈希种子换序。
该排序记录将 float NaN/Infinity 转为稳定标记，Decimal NaN 保持文本值；tuple repr 中默认对象地址统一标为 `<address>`，同名自定义类型按已审计成员文本决胜。
同一地址规范化也用于 frozenset 自定义成员、tuple 递归成员及自定义 evidence 值，避免默认 repr 的进程地址进入黑板消息；用户提供的普通字符串原样保留。
对象自定义 `__str__` 返回的地址样式文本也原样保留；只有默认对象 repr 中的进程地址会被替换。
默认对象 repr 只替换尾部地址；tuple 按实际成员的完整默认 repr 定位，保留类型名中的地址样式文本、尖括号和换行。
tuple repr 由递归成员 repr 拼装，地址替换只作用于成员自己的尾部地址，成员 repr 出现在其他类型名中的相同子串不会被误改。
递归格式保留空 tuple `()`、单元素 tuple 的尾逗号及空 frozenset `frozenset()`；repr 成员失败时 tuple 字段仍降级为类型标记。
tuple/frozenset 子类键保留实际子类名；子类 frozenset 额外保留显式 repr 字段，成员列表仍按稳定键排序。
容器子类 repr 抛错时，key_record 使用 `<unserializable TypeName>` 作为 value，仍保留递归成员 items，不中断整条 evidence 审计。
容器子类 repr 返回非字符串时也使用同一类型标记降级，tuple/frozenset 的成员 items 仍完整保留。
容器子类 repr 返回 str 子类时按普通文本安全化：控制字符与代理转义，value 保留文本内容，成员 items 仍独立审计。
repr 文本使用内建 str.encode 安全编码，str 子类重写 encode 时即使抛错或改写结果，也不影响原文及嵌套成员审计。
编码结果含 NUL、U+0085/U+2028/U+2029 及孤立代理时，canonical 消息仍往返保真，ASCII JSONL 通过转义保持单事件单行。
encode 覆写隔离与上述分隔符内容跨 4 个 Python 哈希种子、3 种集合构造顺序复跑时，repr value、成员 items 和 test 消息逐字稳定。
默认对象地址规范化与 repr 的 encode 覆写隔离组合时，地址标记只作用于默认 repr；自定义 repr 的地址样式文本、控制字符及孤立代理仍原样安全化。
该组合经 4 个哈希种子、3 种集合构造顺序共 12 次工作流验证，嵌套 value/items 和 test 消息逐字一致。
组合中类型名含地址样式文本、尖括号或行分隔符时仍完整保留；成员 repr 失败时 tuple value 降级，items 继续分别保留类型标记与安全文本。
这组正常/异常 repr 与两种类型名组合在 4 个哈希种子下共运行 16 次，逐项复用 value/items、encode 隔离及失败门断言，并比较各组 test 消息逐字一致。
repr 失败留下的 test 黑板消息在后续重试成功、交付和 followup 后仍保持原快照；新报告只包含成功尝试 evidence。
失败与后续成功运行的 evidence 即使共享可变嵌套 metadata，两份 test 消息仍分别保留当时状态；交付报告深拷贝成功状态，之后修改共享对象不会改写报告、deliver 或 followup。
该恢复路径在 4 个 Python 哈希种子下复跑，失败与成功审计快照、去除动态 delivered_at 的交付内容及 followup 字段逐项一致。
成功 evidence 的两个 metadata 分支若引用同一嵌套对象，test 审计保留两份分支值，内存交付报告保留别名；报告别名与输入对象隔离，调用方后续修改不改变报告快照。
deliver JSON 与后续读取的报告保留相等的两个分支值；JSON 不保存 Python 对象身份，followup 校验按报告结构内容匹配并独立记录路由 payload。
4 个哈希种子恢复回归分别断言内存报告保留并隔离别名，以及 deliver JSON 解析后的分支值相等但 identity 不同。
恢复时 acceptance 与 evidence 共享同一子对象的场景也覆盖这 4 个哈希种子：交付快照保留跨字段别名并与输入隔离，JSON 往返保留相等的字段值。
从 deliver JSON 重载报告后，即使跨字段别名断开，内容相同仍可直达原 worker 跟进；分别修改 acceptance 或 evidence 的 metadata 会被拒绝，原报告和黑板保持不变。
报告与 done 任务的 metadata 同时变更且相互匹配时，跟进仍须匹配最新 deliver 记录；不一致会被拒绝，原报告仍可继续跟进。
合法恢复跟进可追加到重载黑板，历史 JSONL 前缀逐字不变；新增事件连接原链尾，ASCII JSONL 再次读取后链有效，交付快照保持不变。
该路径也不接受重写 encode 返回的 str、bytes 子类或长度异常对象，避免结果类型及自定义长度逻辑改变审计输出。
str 子类 repr 与代理成员在 4 个 Python 哈希种子、3 种构造顺序下，完整 value、items 与黑板 test 消息逐字一致。
str 子类 repr 的空文本、超过 2000 字符的长文本及非 ASCII 文本在 value 中完整保留；2000 字符限制只用于命令 output_tail，JSONL 仅做 ASCII 转义不截断 repr。
容器子类成员含换行、Unicode 行分隔符或孤立代理时，审计值先安全转义；blackboard_jsonl 仍保持 ASCII 且每个事件单行。
重复运行同一组控制字符/代理成员时，测试事件消息逐字一致，哈希链每次都从同一规范化记录重建。
该失败审计在 4 个 Python 哈希种子与 3 种 frozenset 构造顺序下，成员排序及 test 消息逐字一致，每次黑板链均有效。
repr 成功返回含换行、U+2028/U+2029 或孤立代理时，value 采用安全转义文本保留原内容，成员排序与失败标记路径一致，仍输出 ASCII 单行 JSONL。
成功 repr 的 frozenset 子类也在多种 Python 哈希种子和构造顺序下保持 value 文本、成员排序及 test 消息稳定。
tuple 中重复引用同一对象或相同代理/control 字符串时，repr value 保留每次出现，items 保留原顺序与重复项；frozenset repr 可按其显式实现重复展示成员，items 仍反映集合的唯一成员数。
重复成员的成功 repr 在 4 个 Python 哈希种子下复跑时，items 类型/值和黑板 test 消息保持稳定，集合成员排序不受对象哈希变化影响。
哈希种子回归逐项比较 tuple/frozenset 的完整 repr value 与 items（含 surrogate_codes/positions），不只依赖整体消息相等。
同一对象重复出现在 tuple 与 frozenset 的嵌套路径时，每处默认地址均规范化一次，已生成的标记和原对象共享关系保持不变。
字符串键即使进入碰撞映射审计也不套用对象地址规则；地址样式文本和孤立代理的安全转义均按原字符记录。
每条验收 evidence 合并 stdout/stderr，`output_tail` 只保留末尾最多 2000 个字符，避免黑板记录无限增长。
执行器将缺失、bytes 或其他类型的 stdout/stderr 安全转换为文本后再截断，异常输出不会中断后续验收。
多条验收命令逐条执行；其中一条超时或启动失败不会跳过后续命令，各命令 evidence 独立记录。
命令引号或语法解析失败记录退出码 2，也不会阻止后续验收命令执行。
空或格式错误的 evidence 会进入 review 拒绝，保留 test/review 事件并抑制 done、delivery、followup。
test 事件对不可 JSON 序列化的 evidence 值仅使用字符串副本，保证黑板 JSONL 仍可解析；若对象字符串化本身失败或出现循环引用，则写入类型标记。含非字符串键的映射转为有序键值对，保留多组复合非有限键的插入顺序并避免键转文字后碰撞；同类型同标记键保持原插入顺序，bool/int/float/Decimal/Fraction 等 Python 等价键遵循原生字典覆盖语义，正负零也按相等规则覆盖；Decimal NaN 与 float NaN 保留独立键，Decimal 正负 Infinity 与对应 float Infinity 按相等规则覆盖，NaN payload 按字符串保留；signaling NaN 作为值也安全转为字符串；Decimal/float 键与同名字符串键按类型隔离，避免审计碰撞。复合键也按类型与字符串值记录，frozenset 元素会先排序；frozenset 元素会先按类型和值排序，键字符串化失败时以类型标记表示，非有限值与字符串化失败标记混合时仍保持类型隔离；复合键嵌套 Decimal payload、Infinity 与循环引用时继续保留类型标记，多组映射条目的循环引用标记保持稳定，循环引用标记与同名字符串键按类型隔离，深层列表/元组嵌套中的非有限标记保持确定，重复值与同名字符串标记计数完整，更深层嵌套中同名标记与循环引用顺序稳定，重复对象引用保持完整而真实循环才写入标记，跨多个映射键的共享引用按插入顺序审计，共享引用与循环引用交叉时仍保留各自标记，Decimal payload 与正负 Infinity 混合排序稳定，共享/循环映射中的 signaling NaN 始终安全字符串化，和同名字符串键及共享引用保持类型与计数隔离，重复共享对象中的 signaling NaN 与循环标记顺序稳定，跨映射键的共享容器 JSON 转义与哈希链保持稳定，容器内循环标记与 Unicode 转义同时可验证，共享容器中的重复 NaN/Infinity 条目计数完整，JSON 转义后哈希链仍可验证；多层复合键的失败标记在重复运行中保持确定，重复标记与同名字符串成员均保留并按类型排序；等价 Infinity 成员遵循 frozenset 去重，NaN 成员保持独立，正负 Infinity 各自按首成员类型保留，构造顺序决定首类型且重复运行消息稳定；共享容器在不同首类型 Infinity 顺序下仍保持重复 NaN/Infinity 条目计数、循环标记与审计消息稳定；共享容器在多组复合映射键插入顺序变化时保持审计条目顺序与哈希链稳定；共享容器在复合键首成员类型切换时保持 Infinity 去重类型与审计排序稳定；共享容器复合键中的重复 NaN payload 按类型隔离并保持计数稳定；共享容器复合键映射值中的 signaling NaN payload 与普通 NaN 重复计数及排序稳定；共享容器复合键映射值中 signaling NaN 与 Infinity 混合时条目顺序和类型隔离稳定；共享容器中正负 Infinity 首类型切换与 signaling NaN 审计一致；共享容器重复 signaling NaN payload 与 Infinity 首类型切换组合时计数稳定；共享容器多组复合键重复引用下 signaling NaN/Infinity 审计一致；共享容器多组复合键引用下 signaling NaN/Infinity 与 Unicode 转义组合稳定；共享容器多组复合键 Unicode 转义与重复非有限条目联合计数稳定；共享容器 Unicode 转义、重复 signaling NaN payload 与 Infinity 首类型切换综合稳定；共享容器综合边界下多组复合键审计插入顺序与首类型切换联合稳定；共享容器综合边界多组复合键重复引用与真实循环标记顺序稳定；共享容器综合边界重复对象引用与真实循环嵌套顺序稳定；共享容器综合边界重复对象、真实循环与多层列表元组嵌套顺序稳定；共享容器综合边界深层嵌套重复非有限计数与首类型切换稳定；共享容器综合边界深层嵌套重复 signaling NaN payload 与 Unicode 转义联合稳定；共享容器综合边界深层嵌套 signaling NaN、Infinity 与真实循环联合计数稳定；共享容器综合边界深层嵌套首类型切换、重复引用与 Unicode 转义长期哈希稳定，混合成员条目按类型和值完整排序，正负 Infinity 与重复 NaN 的原始成员计数与审计条目数一致；NaN/Infinity 等非有限浮点数也转为可解析标记。共享容器综合边界深层多组复合键审计消息与原始 evidence 身份保持一致，审计消息使用稳定副本而任务票继续保留原始共享/循环对象；共享容器综合边界中审计副本与原始 evidence 在失败重试/跟进前后的身份与消息一致性保持可验证；共享容器审计副本在多次失败重试后仍保持每次原始 evidence 身份隔离与消息稳定；共享容器多次失败重试后追加 followup 时，历史失败审计消息与最终交付消息互不污染；失败重试历史中相同共享对象被不同复合键引用时，审计消息与最终 followup 的键顺序保持稳定；相同共享对象的复合键顺序在失败重试中改变时，审计消息明确反映插入顺序且最终 followup 不携带历史消息；复合键顺序变化后重复失败再成功时，审计消息历史顺序与最终交付字段保持长期一致；重复运行相同失败/成功尝试序列时，审计消息与交付字段（忽略交付时间）及 followup 消息保持稳定；失败 evidence 后续被调用方修改时，已记录审计消息与最终交付快照保持隔离；交付 evidence 的嵌套可变数据被后续修改时，交付和 followup 序列化快照保持不变；build_report 复制含共享子对象的嵌套 evidence 时，交付快照保留共享关系且与输入隔离；acceptance 与 evidence 交叉共享子对象时，交付快照保留跨字段别名并隔离输入；验收拒绝或快照复制异常时不生成部分交付产物；复制异常由 run_demo 记录 note 并完成黑板序列化，不生成部分交付或 followup；delivery rejected note 对控制字符进行 JSON 转义，并为 str/repr 均失败的异常保留类型标记；任务票中的原始 evidence 保持不变，验证门仍按原始值拒绝，避免审计记录掩盖失败。

## 当前边界

这是单进程内模拟的三级协作：会话登记、隔离工作目录、常驻 Router、自动重试与 Watchdog 尚未实现；示例功能已随仓库提供，本次运行执行其验收，不动态修改代码。

任务与黑板保存在返回对象中；JSONL 尚未追加到文件，也没有 `.agent/blackboard.head` 持久化锚点或崩溃恢复。哈希链用于检查事件内容和顺序，单凭该链不能证明未截尾。

一级任务与主目标尚未汇总验收完成，交付报告仅代表二级任务；每次运行创建固定编号、dispatchId=1 的新演示。授权模式和规则匹配由本地调用参数模拟，不是对外部身份的鉴权。
