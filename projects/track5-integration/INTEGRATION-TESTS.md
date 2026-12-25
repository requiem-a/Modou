# Modou 集成验证记录

状态：S2-READY（2026-12-24）；当前验收范围为 track1/2/3/4 真实源码分发、G 主目标事件互操作与本地最小闭环。

- 复现真实正反例：`python3 -m unittest discover -s tests -p test_real_distribution.py -v`；保留证据时增加 `MODOU_REAL_OUTPUT=<尚不存在的本轨目录>`，缺依赖副本写入同名加 `-missing-blackboard` 的目录。
- 成功与 evidence 拒绝：真实安装、init、assess、三级会话与任务生命周期、core/gate 验收、黑板交付跟进，以及 check/report；成功任务 done，失败任务的 done exit=1 且保留 exit=5 evidence。实际命令见 `real-s2-acceptance-20261224/closed-loop/evidence.json`。
- 缺依赖反例：复制真实包时省略 blackboard.py，执行真实 init，exit=1，未创建 `.agent`，保留原始 stderr 与完整副本，见 `real-s2-acceptance-20261224/closed-loop-missing-blackboard/evidence.json`。
- G 主目标正例/非法 ID 反例：真实 CLI `task claim G-0001 --session 主会话` 后，同一复制包的 `blackboard.read_events` 接受 G 事件；同一校验器拒绝 `X-0001`。构建清单的 `adaptations` 字段保留 track4 源路径及源/适配摘要，未修改兄弟轨源码。
- 最终复制项目的 check/report 均 exit=0；三份实现的源码摘要逐字节一致，blackboard 的 G 互操作适配及源/适配摘要见 `real-s2-g-goal-interop-20261224/project/modou/BUILD-MANIFEST.json`。
- 全量：`python3 -m unittest discover -s tests`，140 项通过，exit=0，12.130 秒；本轮 G 互操作改动后复跑通过。

以下保留历史阶段记录，当前验收以本节真实分发证据为准。

## 2026-12-17：组件装配入口基础

- 命令：`python3 -m unittest discover -s tests`。
- 结果：2 项测试通过，退出码 0。
- 正例：core/cli/blackboard/gate 四个模块按角色装配，保留原始模块引用。
- 反例：传入非模块对象时抛出 TypeError，并指出无效角色。
- 范围：仅验证 package 的装配接口；测试使用标准库 ModuleType 构造模块，尚未验证兄弟轨真实接口，也未形成可执行的自动化流水线。

## 2026-12-17：聚合参数边界

- 命令：`python3 -m unittest discover -s tests`。
- 结果：3 项测试通过，退出码 0。
- 边界例：core 与 blackboard 同时传入无效值时，错误信息同时列出两个角色，避免逐次修复的盲试。


## 2026-12-17：显式 CLI 分发适配

- 命令：`python3 -m unittest discover -s tests`。
- 结果：10 项测试通过（本轮新增 7 项），退出码 0。
- 正例：显式选择公共入口，原样传递参数内容与整数退出码；空列表可用；入口修改收到的列表不影响调用方；含 shell 字符的参数作为普通字符串传递。
- 反例：未装配组件、非法/私有/缺失/不可调用入口、非字符串列表参数及非整数退出码均拒绝；执行前发现无效入口或参数时不调用组件；组件异常保持原对象且只执行一次。
- 用法：`dispatch_cli(components, ["assess", "--mode", "observe"], entrypoint="invoke")`；`invoke` 为调用方显式提供的适配入口，签名为 `(argv: list[str]) -> int`。
- 范围：使用项目内 ModuleType 模拟组件验证分发边界；未读取兄弟目录、未假定其公共函数名称，未实现真实授权、验证门或交付闭环；完整可执行命令行入口待后续接入。


## 2026-12-17：项目内可执行入口

- 命令：`python3 -m unittest discover -s tests`；15 项通过（新增 5 项），退出码 0。
- 正例：子进程加载四个显式组件，传递 observe 参数及 shell 字面量，保留入口返回码 7；空参数与 `--help` 可用。
- 反例：缺少组件选项时退出码 2；任何组件路径缺失、为目录/非 Python 文件或越界时，所有组件均不执行。
- 示例（项目根目录）：`python3 -m package --core tests/fixtures/entry_component.py --cli tests/fixtures/entry_component.py --blackboard tests/fixtures/entry_component.py --gate tests/fixtures/entry_component.py --entrypoint invoke -- assess --mode observe`；打印参数列表并返回 7，仅用于验证分发。
- 路径相对于分发包所在项目根目录，也接受根目录内绝对路径；拒绝含 `..` 的路径，`--` 后参数交给组件入口。
- 范围：使用本项目 fixture 验证可执行装配；没有读取兄弟目录，也没有调用真实授权、建票、验证门或交付接口。


## 2026-12-17：组件导入失败恢复

- 命令：修复前 `python3 -m unittest discover -s tests -p test_component_loader.py` 复现显式 None 登记丢失；修复后 `python3 -m unittest discover -s tests`，20 项通过（新增 5 项），退出码 0。
- 正例：真实项目内 fixture 导入成功后，返回对象就是登记模块，入口可调用。
- 反例：真实 fixture 导入抛出 RuntimeError 后，原模块对象/显式 None 均保留，原先未登记则清除失败登记；注入 SystemExit/KeyboardInterrupt 时原异常对象只传播一次，不自动重试，三种原状态均恢复。
- 范围：只验证单个组件的模块登记恢复，未验证跨组件整体回滚或真实自动化闭环，不声称回滚模块代码的其他副作用。


## 2026-12-17：跨组件导入登记回滚

- 命令：修复前 `python3 -m unittest discover -s tests -p test_component_transaction.py` 复现半装配登记残留；修复后 `python3 -m unittest discover -s tests`，24 项通过（新增 4 项），退出码 0。
- 正例：四个真实 fixture 导入成功后，登记对象与分发收到的 Components 一致，参数正确且只分发一次。
- 反例：四个组件位置分别导入失败，覆盖全部缺失/全部 None/全部旧模块及混合原状态，全部登记恢复，后续组件不加载且不分发；SystemExit/KeyboardInterrupt 保留原异常对象并停止加载。
- 边界：worker 执行失败保留成功导入登记，原异常单次传播，不自动重试；导入回滚只覆盖四个组件登记，不撤销其他模块或外部副作用，未验证真实自动化闭环。


## 2026-12-17：CLI 入口名加载前校验

- 命令：`python3 -m unittest discover -s tests`，27 项通过（新增 3 项），退出码 0。
- 正例：已有真实子进程正常分发测试保持通过；公共名称支持数字/下划线后缀及 Unicode 标识符。
- 反例：空名称、私有名称、双下划线名称、带点名称、含空格名称、数字开头及含换行名称，均在加载组件前退出 2，加载器与分发器均不调用；子进程使用会导入失败的 fixture 时仍优先报告名称配置错误，无 traceback。
- 范围：仅提前校验名称格式，入口存在性与可调用性仍由加载后的 dispatch_cli 校验；不改变兄弟轨接口，未验证真实授权、验证门或交付闭环。


## 2026-12-17：不可调用入口诊断与恢复

- 命令：`python3 -m unittest discover -s tests`，31 项通过（新增 4 项），退出码 0。
- 正例：已有正常入口、整数退出码及参数传递测试持续通过，公开装配/分发接口不变。
- 反例：以 fixture 的 missing（缺失）或 json（不可调用属性）为入口，在缺失/None/旧模块/混合登记状态下均退出 2、恢复全部登记且不分发；真实子进程输出配置诊断，无 traceback、无标准输出。
- 异常边界：真实分发调用的 worker 即使抛出相同文案 ValueError，也保留异常对象、只执行一次且保留成功导入登记；注入导入期 ValueError 则保留原异常并恢复全部登记，不改写成入口配置错误。
- 范围：仅验证项目内 fixture；预检与分发当前分别解析入口，动态模块属性一致性待后续验证，未验证真实自动化闭环。


## 2026-12-17：动态入口单次解析

- 命令：修复前 `python3 -m unittest discover -s tests -p test_dynamic_entrypoint.py` 复现进程内与子进程重复解析报错；修复后 `python3 -m unittest discover -s tests`，34 项通过（新增 3 项），退出码 0。
- 正例：真实动态 fixture 的入口由模块 __getattr__ 返回，统一入口、公开 dispatch_cli 和子进程均只解析一次并执行一次，返回码 7、参数一致；worker 修改收到的参数列表不影响调用方。
- 反例保障：fixture 第二次解析入口会抛出 RuntimeError，避免重复解析悄然选中另一个函数；执行后组件字典没有新增 invoke 属性，不靠改写组件实现缓存。
- 范围：使用本项目 fixture 验证解析与执行一致性；既有配置失败回滚和 worker 异常传播仍通过，未验证兄弟轨真实接口或完整自动化闭环。


## 2026-12-17：四组件最小流程联调

- 命令：`python3 -m unittest discover -s tests`，38 项通过（新增 4 项），退出码 0。
- 正例：四个独立 fixture 经统一入口加载，CLI 调用 core/blackboard/gate；auto 路径按八阶段运行，真实 worker 子进程输出 fixture worker 并退出 0，验收命令与 evidence 命令对应，交付携带 taskId/dispatchId，跟进回到同一 worker；真实子进程入口亦通过。
- 反例：默认 observe 只记录触发/评估，未建票、未调用 subprocess.run、无验证或交付；实际 worker 退出 5 时验证拒绝，任务 blocked，交付与跟进均为空，入口返回 1。
- 示例：`python3 -m package --core tests/fixtures/workflow/core.py --cli tests/fixtures/workflow/cli.py --blackboard tests/fixtures/workflow/blackboard.py --gate tests/fixtures/workflow/gate.py --entrypoint invoke -- --mode auto`；省略 --mode 则为 observe，添加 --worker-exit 5 验证失败分支。
- 范围：fixture 使用私有简化任务结构与内存调用轨迹，不是生产任务卡/黑板实现；未验证真实授权规则、父子任务与会话登记、持久化、重试恢复或兄弟轨公开接口，不能作为真实无人值守闭环验收。


## 2026-12-17：worker 异常联调边界

- 命令：`python3 -m unittest discover -s tests`，40 项通过（新增 2 项），退出码 0。
- 正例基线：原有真实 worker 子进程成功与非零退出码测试保持通过。
- 反例：在 subprocess.run 边界注入 TimeoutExpired（含部分标准输出/错误）与 FileNotFoundError；统一入口原样传播同一异常对象，不自动重试，执行调用携带 timeout=10。
- 停止约束：轨迹只到 trigger/assess/ticket/dispatch，保留唯一 doing 任务且不生成 evidence，gate 检查、交付与跟进记录均为空，无标准输出成功报告，模块登记与任务现场可供调用方查看。
- 范围：异常为确定性故障注入，未实际测试操作系统超时/启动失败，也未实现 Watchdog、持久化或断点恢复；fixture 接口不代表兄弟轨公开接口。


## 2026-12-17：验证门异常联调边界

- 命令：`python3 -m unittest discover -s tests`，42 项通过（新增 2 项、4 类异常子场景），退出码 0。
- 正例基线：已有真实 worker 运行、正常验证交付及非零退出码验证拒绝测试保持通过。
- 反例：在已加载 gate.verify 边界注入 RuntimeError、同入口配置诊断文案的 ValueError、SystemExit 与 KeyboardInterrupt；worker 实际运行且只调用一次，验证门也只调用一次，原异常对象原样传播，不误转配置退出或自动重试。
- 停止约束：轨迹止于 execute，唯一任务保留 review 状态、命令匹配且退出码为 0 的真实 evidence，验证门收到原任务/evidence 对象；无验证通过记录、交付、跟进、标准输出成功报告或标准错误配置诊断，模块登记与现场保留。
- 范围：验证门异常为确定性故障注入，项目内 fixture 不代表兄弟轨真实接口；不作为持久化恢复、Watchdog 或完整无人值守闭环的验收证据。


## 2026-12-17：交付异常联调边界

- 命令：`python3 -m unittest discover -s tests`，44 项通过（新增 2 项），退出码 0。
- 正例基线：既有完整交付与原 worker 跟进流程保持通过。
- 反例：真实 worker 子进程执行成功、真实 fixture 验证通过后，在 core.deliver 边界分别注入副作用前失败、内存交付完成后确认丢失；worker 与交付各调用一次，交付收到原任务，原异常对象原样传播。
- 停止约束：轨迹止于 verify，真实成功 evidence 与验证结果保留，无 deliver 成功事件、followup、标准输出整体成功报告或标准错误配置诊断；副作用前保持 review 且无交付记录，副作用后保持 done 及唯一 taskId/dispatchId 记录，不自动重复交付。
- 范围：副作用仅为 fixture 的任务/交付内存状态；不声称回滚、真实发布幂等、持久化或断点恢复，未调用兄弟轨实际接口。


## 2026-12-17：跟进异常联调边界

- 命令：`python3 -m unittest discover -s tests`，46 项通过（新增 2 项），退出码 0。
- 正例基线：既有完整流程到原 worker 的成功跟进保持通过。
- 反例：真实 worker 子进程成功、fixture 验证与内存交付完成后，在 core.followup 边界注入路由前失败及路由后确认丢失；worker、交付和跟进各调用一次，原异常对象原样传播，不自动重复执行、交付或跟进。
- 保留与停止约束：轨迹止于 deliver，任务 done、命令匹配且退出码为 0 的 evidence、验证通过及唯一 taskId/dispatchId 交付记录均保留；跟进收到原任务，路由前无跟进记录、路由后保留原 owner 的唯一记录；两分支均无 followup 成功事件、整体成功输出或配置错误诊断。
- 范围：跟进路由和交付副作用仅为本项目 fixture 内存状态，不涉及外部消息、真实发布、持久化或恢复，未调用兄弟轨实际接口。


## 2026-12-17：连续调用状态隔离

- 命令：`python3 -m unittest discover -s tests`，48 项通过（新增 2 项），退出码 0。
- 正例：在同一进程内连续运行 auto→observe、observe→auto，两轮之间不恢复 sys.modules；auto 真实 worker 只调用一次，验证通过且唯一交付/跟进，observe 无 worker 调用且只记录触发/评估。
- 污染反例保障：第二轮四个组件对象均区别于第一轮，任务、验证、交付、跟进和轨迹输出均对应本轮组件；observe 没有继承 auto 的完成记录，auto 没有复用 observe 的轨迹，第一轮模块内容与深拷贝快照一致。
- 范围：使用本项目独立 fixture 运行验证模块状态隔离，不要求生产持久化状态清空，未验证同一任务重试幂等、并发或真实兄弟轨接口。


## 2026-12-17：重装失败保留交付现场

- 命令：`python3 -m unittest discover -s tests`，49 项通过（新增 1 项、4 个失败位置子场景），退出码 0。
- 正例基线：同一进程先完成一次 auto，真实 worker 只运行一次，完成验证、唯一交付及原 owner 跟进，保存四模块引用与内存状态深拷贝。
- 反例：不恢复模块表，依次在第二轮 core/cli/blackboard/gate 路径使用实际抛出 RuntimeError 的失败 fixture；加载顺序只到失败位置，后续组件与 worker 不执行，无成功输出或配置诊断。
- 保留约束：每次失败后四模块登记均为第一次成功运行的原对象，任务/evidence、验证结果、交付、跟进及完整轨迹与原快照一致，未重做已完成 worker 或追加交付记录。
- 范围：仅证明进程内模块登记与 fixture 内存现场保留，不声称回滚导入代码其他副作用，也不代表持久化、重试幂等或跨进程恢复能力。

## 2026-12-17：入口配置失败保留交付现场

- 命令：`python3 -m unittest discover -s tests`，50 项通过（新增 1 项、2 个入口错误子场景），退出码 0。
- 正例基线：同进程先实际完成 auto，真实 worker 仅执行一次，保存完整八阶段轨迹、四模块引用与任务/evidence、验证、唯一交付及原 owner 跟进的深拷贝。
- 反例：第二轮分别使用合法标识符 missing（不存在）与 json（已导入模块，不可调用）；四组件按序各加载一次，exit=2，错误输出包含对应入口诊断且无 traceback，标准输出为空，worker 未调用。
- 保留约束：两次调用之间不恢复模块表，每个错误场景后四模块登记恢复为成功轮原对象，全部保存状态与快照一致，无重复交付或跟进。
- 范围：仅证明进程内四模块登记及 fixture 内存现场保留，未验证持久化、外部副作用回滚或真实兄弟轨接口。

## 2026-12-17：预校验失败保留交付现场

- 命令：`python3 -m unittest discover -s tests`，51 项通过（新增 1 项、7 个预校验错误子场景），退出码 0。
- 正例基线：同进程先完成 auto，真实 worker 仅执行一次，保存四模块引用与任务/evidence、验证、唯一交付、原 owner 跟进及完整八阶段轨迹的深拷贝。
- 反例：第二轮分别缺失必填入口、使用私有或带点入口名，以及将最后一个 gate 路径设为缺失文件、现有非 Python 文件、目录或含 .. 的项目内路径；每次 exit=2 并给出对应诊断，无 traceback 或成功输出，组件加载与 worker 均未调用。
- 保留约束：各次入口调用之间不恢复模块表，错误后四模块登记仍为成功轮原对象，全部保存状态与快照一致；路径用例均在项目内，不访问外部文件。
- 范围：仅验证进程内预校验与 fixture 内存保留，不代表持久化、外部副作用回滚或真实兄弟轨接口。

## 2026-12-17：修正预校验配置后恢复调用

- 命令：`python3 -m unittest discover -s tests`，52 项通过（新增 1 项、2 个配置修正子场景），退出码 0。
- 调用序列：同进程先实际完成 auto，再分别将入口名改为 _invoke 或 gate 路径改为缺失文件，确认预校验拒绝后恢复原参数并再次 auto；每个序列全程保留模块表。
- 反例约束：错误调用 exit=2，输出对应诊断且无 traceback 或成功报告，组件加载与 worker 均未调用，旧四模块引用和任务/evidence、验证、交付、跟进及轨迹快照保持一致。
- 恢复正例：修正后的四组件按序各加载一次、均区别于旧模块，真实 worker 恰执行一次；唯一 done 任务携带真实成功 evidence，验证通过、唯一关联交付与原 owner 跟进，八阶段输出与新模块状态一致，旧交付现场仍与快照一致。
- 范围：证明显式修正配置后的独立 fixture 调用可继续执行，不验证自动修复配置、同任务重试幂等、持久化或真实兄弟轨接口。

## 2026-12-17：修正装配配置后恢复调用

- 命令：`python3 -m unittest discover -s tests`，53 项通过（新增 1 项、3 个装配配置修正子场景），退出码 0。
- 调用序列：每个子场景先以真实 worker 完成 auto，再分别让 gate 导入失败 fixture、指定 missing 或 json 入口，最后恢复原参数再次 auto；三次调用之间不恢复模块表。
- 失败约束：四组件按序各尝试一次，worker 未调用且无成功输出；gate 导入保留 RuntimeError 及原文案，入口错误 exit=2 并给出对应诊断，无 traceback。四模块登记恢复为成功轮原对象，任务/evidence、验证、交付、跟进及轨迹与原快照一致。
- 恢复正例：通过真实模块创建函数捕获失败轮四个临时对象（包括导入失败的 gate），修正后四组件既未复用旧模块也未复用这些临时模块；worker 恰执行一次，生成唯一 done 任务及真实成功 evidence、验证、关联交付和原 owner 跟进，八阶段输出与新模块状态一致，旧现场保持完整。
- 范围：仅验证显式修正后的独立 fixture 调用及模块隔离，不保证自动配置修复、导入代码其他副作用回滚、同任务重试幂等、持久化或真实兄弟轨接口。

## 2026-12-17：worker 异常后观察调用隔离

- 命令：`python3 -m unittest discover -s tests`，54 项通过（新增 1 项、2 个异常后观察子场景），退出码 0。
- 失败基线：在 subprocess.run 边界分别注入含部分输出的 TimeoutExpired 与 FileNotFoundError，四组件实际加载；原异常对象原样传播，worker 仅调用一次且 timeout=10，标准输出/错误为空，唯一任务 doing 且无 evidence，轨迹停在分派，无验证/交付/跟进。
- 观察正例：不恢复模块表，直接再次调用默认 observe；四组件按序各加载一次且均为新对象，worker 未调用，输出 would-accept、worker=null，只有触发/评估轨迹，无历史任务、验证、交付或跟进，输出与新模块状态一致。
- 保留约束：观察调用结束后，已持有旧四模块引用中的任务与全部状态仍与失败后深拷贝快照一致；未隐式重试 worker、伪造 evidence 或宣布交付成功。
- 范围：故障为确定性注入，未验证操作系统超时/启动失败；只验证进程内独立 fixture 的隔离与引用保留，不保证持久化、别名替换后的现场恢复或真实兄弟轨接口。

## 2026-12-17：验证门异常后观察调用隔离

- 命令：`python3 -m unittest discover -s tests`，55 项通过（新增 1 项、4 个异常后观察子场景），退出码 0。
- 失败基线：实际加载四组件并执行真实 worker，仅验证门注入 RuntimeError、与入口诊断同文案的 ValueError、SystemExit 或 KeyboardInterrupt；worker 与验证门各调用一次，原异常对象原样传播，标准输出/错误为空。
- 现场约束：旧唯一任务 review，保留命令匹配验收、退出码 0 且含真实输出的唯一 evidence，轨迹止于执行，无验证通过记录、交付或跟进。
- 观察正例：不恢复模块表直接调用默认 observe，四个新组件按序各加载一次，worker、验证、交付、跟进均未调用；输出 would-accept、worker=null，只有触发/评估轨迹，任务/验证/交付/跟进为空且与本轮模块状态一致。
- 保留约束：旧验证门仍仅调用一次、旧交付未调用；已持有旧模块引用中的 review/evidence 及全部现场与快照一致，未隐式重试或宣布交付成功；共同观察断言亦用于既有 worker 异常测试。
- 范围：验证门故障为注入、worker 子进程为真实执行；仅证明独立 fixture 的进程内隔离与引用保留，不保证持久化恢复、自动接力或真实兄弟轨接口。

## 2026-12-17：交付异常后观察调用隔离

- 命令：`python3 -m unittest discover -s tests`，56 项通过（新增 1 项、2 个交付异常后观察子场景），退出码 0。
- 失败基线：实际加载四组件、执行真实 worker 与实际验证门，交付分别在副作用前失败或完成内存副作用后丢失确认；worker、验证门、交付各调用一次，原 RuntimeError 对象原样传播，标准输出/错误为空。
- 现场约束：旧唯一任务分别为 review/无交付或 done/唯一 taskId、dispatchId 交付记录，保留匹配验收命令的真实成功 evidence 与 [True] 验证记录，轨迹止于验证且无跟进；确认丢失未被当作已回滚或交付成功事件。
- 观察正例：两次调用间不恢复模块表，默认 observe 按序加载四个新模块，输出 would-accept、worker=null，只有触发/评估轨迹，任务/验证/交付/跟进为空且与新模块状态一致，worker、验证、交付、跟进均未调用。
- 保留约束：已持有旧模块引用中的全部状态与失败后深拷贝快照一致，旧验证门与交付仍各只调用一次，旧跟进未调用，未隐式重投或伪造成功报告。
- 范围：交付故障为注入，副作用仅为 fixture 内存记录；不验证外部交付幂等、持久化恢复或真实兄弟轨接口。

## 2026-12-17：跟进异常后观察调用隔离

- 命令：`python3 -m unittest discover -s tests`，57 项通过（新增 1 项、2 个跟进异常后观察子场景），退出码 0。
- 失败基线：实际加载四组件、执行真实 worker、实际验证门与内存交付，跟进分别在路由前失败或完成内存路由后丢失确认；worker、验证门、交付、跟进各调用一次，原 RuntimeError 对象原样传播，标准输出/错误为空。
- 现场约束：旧唯一任务 done，保留匹配验收命令的真实成功 evidence、[True] 验证记录及唯一 taskId/dispatchId 交付记录，轨迹止于交付；跟进分别为空或原 owner 唯一记录，确认丢失未被当作已回滚或整体成功。
- 观察正例：两次调用间不恢复模块表，默认 observe 按序加载四个新模块，输出 would-accept、worker=null，只有触发/评估轨迹，任务/验证/交付/跟进为空且与新模块状态一致，worker、验证、交付、跟进均未调用。
- 保留约束：已持有旧模块引用中的全部状态与失败后深拷贝快照一致，旧验证门、交付与跟进仍各只调用一次，未隐式重投或伪造整体成功报告。
- 范围：跟进故障为注入，交付与路由副作用仅为 fixture 内存记录；不验证外部消息幂等、持久化恢复或真实兄弟轨接口。

## 2026-12-17：验证拒绝后观察调用隔离

- 命令：`python3 -m unittest discover -s tests`，58 项通过（新增 1 项），退出码 0。
- 拒绝基线：四组件实际加载，真实 worker 恰执行一次且 timeout=10，实际退出 5，验证门恰执行一次并拒绝，入口返回 1、标准错误为空，输出 blocked 及本轮状态。
- 现场约束：旧唯一任务 blocked，保留匹配验收命令、退出码 5 且含真实输出的唯一 evidence，验证记录 [False]，轨迹止于验证，无交付或跟进；拒绝未被当作成功。
- 观察正例：不恢复模块表直接调用默认 observe，四个新模块按序各加载一次，worker、验证、交付、跟进均未调用；输出 would-accept、worker=null，仅触发/评估轨迹，任务/验证/交付/跟进为空且与新模块状态一致。
- 保留约束：已持有旧模块引用中的全部状态与拒绝后深拷贝快照一致，旧验证门仍只调用一次，旧交付/跟进始终未调用，未隐式重试或生成伪造成功 evidence。
- 范围：非零退出及验证拒绝为实际执行结果，未注入 worker 故障；仅证明独立 fixture 的进程内隔离与引用保留，不保证持久化恢复、自动重试或真实兄弟轨接口。

## 2026-12-17：验证拒绝后新 auto 调用隔离

- 命令：`python3 -m unittest discover -s tests`，59 项通过（新增 1 项），退出码 0。
- 拒绝基线：复用实际四组件与真实 worker 的拒绝流程断言，worker 退出 5，实际验证门拒绝，入口返回 1、输出 blocked，保留失败 evidence 与 [False] 验证记录，无交付/跟进。
- 新调用正例：保持模块表，调用方显式发起退出 0 的新 auto；四组件按序各加载一次，真实 worker 恰执行一次，入口返回 0、输出 done，完整八阶段与唯一成功 evidence、验证、关联交付及原 owner 跟进均与新模块状态一致。
- 隔离约束：新旧四模块及任务/交付/跟进/轨迹/验证列表、任务对象、evidence 对象互不复用；evidence 命令不同且退出码分别 0/5，旧 blocked 现场与快照一致，旧验证门仍仅调用一次，旧交付/跟进始终未调用。
- 范围：验证的是显式发起的独立 fixture 调用，不是同任务重试；不保证持久化恢复、自动重试幂等或真实兄弟轨接口。

## 2026-12-17：成功后新 auto 验证拒绝隔离

- 命令：`python3 -m unittest discover -s tests`，60 项通过（新增 1 项），退出码 0。
- 成功基线：实际加载四组件与真实 worker，退出 0 后实际验证通过，入口返回 0、输出 done，完整八阶段、成功 evidence、唯一关联交付及原 owner 跟进成立。
- 拒绝反例：保持模块表，显式发起退出 5 的新 auto；四组件按序各加载一次，真实 worker 恰执行一次，验证门恰执行一次并拒绝，入口返回 1、输出 blocked，新任务唯一失败 evidence 与 [False] 验证对应本轮状态，无交付/跟进调用。
- 隔离约束：新旧四模块、全部状态列表、任务及 evidence 对象互不复用，执行命令不同且退出码分别 5/0；旧成功任务、evidence、验证、交付、跟进及轨迹与快照一致，新失败不继承历史成功记录。
- 范围：仅验证显式发起的独立 fixture 调用及已持有引用保留，不保证同任务重试、持久化恢复或真实兄弟轨接口。

## 2026-12-17：组件 CLI 参数错误保留交付现场

- 命令：`python3 -m unittest discover -s tests`，61 项通过（新增 1 项、5 个参数错误子场景），退出码 0。
- 成功基线：先以真实 worker 完成 auto，保存四模块引用及完整任务/evidence、验证、唯一交付、原 owner 跟进与八阶段轨迹快照。
- 反例：保持模块表，分别传入非法模式、缺失模式值、非整数 worker 退出码、选项外退出码和未知参数；四组件实际按序各加载一次，组件解析器 exit=2，标准错误包含对应诊断且无 traceback，标准输出为空。
- 停止约束：授权、建票、分派、执行、阶段记录、验证、交付及跟进均以禁调用监视确认未执行，worker 未调用，本轮全部状态列表为空。
- 保留约束：参数错误发生于已装配组件的执行阶段，本轮四模块仍登记为新对象；已持有旧引用中的成功现场与深拷贝快照一致，无重复交付或跟进。
- 范围：验证本项目 fixture 的实际参数解析与进程内保留行为，不保证持久化恢复、自动配置修复或真实兄弟轨接口。

## 2026-12-17：组件 CLI 帮助退出保留交付现场

- 命令：`python3 -m unittest discover -s tests`，62 项通过（新增 1 项、2 个帮助子场景），退出码 0。
- 成功基线：实际运行 auto 的真实 worker、验证门与内存交付/跟进，保存四模块引用及完整现场深拷贝。
- 帮助正例：不恢复模块表，经统一入口 -- 转交 --help 或 --mode auto --help，四组件实际按序各加载一次，组件解析器抛出 SystemExit(0)；标准输出包含 usage、--mode {observe,auto} 与 --worker-exit {0,5}，无状态报告，标准错误为空。
- 停止约束：授权、建票、分派、执行、阶段记录、验证、交付、跟进均经禁调用监视确认未执行，worker 未调用；本轮任务/验证/交付/跟进/轨迹为空，帮助退出不构成已交付证据。
- 保留约束：本轮四个新模块保持登记，已持有旧模块引用中的全部成功现场与快照一致；共用提前退出断言亦用于原有 5 类参数错误测试。
- 范围：验证 fixture 组件帮助的实际解析与进程内引用保留，不新增生产结果协议，也不保证持久化恢复或真实兄弟轨接口。

## 2026-12-17：修正组件 CLI 参数后恢复调用

- 命令：`python3 -m unittest discover -s tests`，63 项通过（新增 1 项、2 个参数修正子场景），退出码 0。
- 调用序列：各场景先以真实 worker 完成 auto，再将模式或 worker 退出码改为 invalid，确认组件解析 exit=2 并输出对应诊断后，恢复同一参数列表中的原值再次 auto；全程不恢复模块表。
- 停止约束：错误轮无标准输出，授权、建票、分派、执行、阶段记录、验证、交付、跟进和 worker 均未调用，四个失败轮模块的状态列表为空。
- 恢复正例：修正后四组件按序各加载一次，真实 worker 恰执行一次，完整八阶段、唯一任务/成功 evidence、[True] 验证及唯一关联交付/原 owner 跟进与新模块状态一致。
- 隔离约束：恢复轮模块及全部状态列表均区别于旧成功模块和解析失败模块，任务/evidence 对象亦未复用旧成功现场；旧成功现场与失败空现场均保持快照原值，失败模块的 8 个受监视操作始终未调用。
- 范围：仅验证显式修正参数后的独立 fixture 调用，不保证自动修复、同任务重试幂等、持久化恢复或真实兄弟轨接口。

## 2026-12-17：成功报告输出失败保留交付现场

- 命令：`python3 -m unittest discover -s tests`，64 项通过（新增 1 项、2 个输出失败子场景），退出码 0。
- 执行基线：实际加载四组件并运行真实 worker、实际验证门及内存交付/跟进，完整八阶段成立；待写成功报告的状态字段与本轮模块现场一致。
- 输出反例：在实际 print 调用的标准输出 write 边界分别注入写入前 BrokenPipeError 或写出半份 JSON 后相同异常；原异常对象原样传播，标准错误为空，write 只尝试一次，实际输出为空或精确的半份报告，均无法解析为完整 JSON。
- 保留约束：四组件登记保持本轮原对象，唯一 done 任务保留匹配验收命令、退出码 0 与真实输出的 evidence、[True] 验证、唯一关联交付及原 owner 跟进；worker、验证门、交付、跟进各仅执行一次，未重投、伪称回滚或清除已完成现场。
- 范围：输出故障为确定性注入，未验证真实操作系统断管；交付与跟进仅为 fixture 内存记录，不保证报告可靠投递、外部幂等、持久化恢复或真实兄弟轨接口。

## 2026-12-18：拒绝报告输出失败保留失败现场

- 命令：`python3 -m unittest discover -s tests`，65 项通过（新增 1 项、2 个拒绝报告输出失败子场景），退出码 0。
- 拒绝基线：实际加载四组件，真实 worker 退出 5 并被实际验证门拒绝，任务 blocked，唯一 evidence 匹配验收命令且包含退出码 5 和真实输出，验证记录 [False]，轨迹止于验证。
- 输出反例：在实际 print 的标准输出 write 边界注入写入前 BrokenPipeError 或写出半份 JSON 后相同异常；原异常对象原样传播，标准错误为空，write 只尝试一次，输出为空或精确半份报告，均无法解析为完整 JSON。
- 保留约束：四模块登记仍为本轮对象，待写报告状态为 blocked 且与全部模块现场一致，失败 evidence 与验证记录保留；worker、验证门各仅调用一次，交付/跟进经禁调用监视确认未执行，无隐式重试或成功记录。
- 范围：输出故障为注入，未验证真实操作系统断管；共用断言保持成功报告失败场景覆盖，不保证报告可靠投递、持久化恢复或真实兄弟轨接口。

### JSON 正文完整但换行写入失败

成功及拒绝报告共用 `assert_report_write_failure_preserves_state`，现另覆盖 print 已写完 JSON 正文、写入换行时抛出 BrokenPipeError：write 恰调用两次，第二次参数为换行，保留的正文与待写报告逐字一致且可解析，但同一异常仍原样传播。真实 worker 与验证各执行一次；成功轮保留唯一交付/跟进，拒绝轮保留 blocked evidence 且交付/跟进零调用，四组件登记与报告状态保持一致。完整正文不能作为入口正常返回或可靠报告投递的证据；故障仍由测试注入。

### 报告输出失败后默认 observe 隔离

同一辅助断言在成功/拒绝各三种输出故障后继续调用 `assert_observe_isolated_from`，复用实际入口在同进程重新装配四组件；observe 返回 0、would-accept、stderr 空，只有 trigger/assess，任务/检查/交付/跟进为空，worker 与新组件 verify/deliver/followup 经禁止调用监视确认零调用。旧 done/blocked 快照不变，旧 task/evidence 对象保留，原验证与交付/跟进调用次数仍符合故障前结果。该回归验证报告失败后只评估不隐式重放，不提供持久化恢复或外部交付幂等证明。

### 报告输出失败后显式 auto 隔离

上述六个故障场景在 observe 后继续显式 auto，复用 `assert_auto_workflow_complete` 核验真实 worker 单次执行、返回 0、done、完整八阶段与单份交付/跟进；四组件均区别于故障轮和 observe 轮，新 task/evidence 为不同对象。旧 done/blocked 现场与 observe 快照保持不变，旧 task/evidence 对象及原验证、交付/跟进次数保留。fixture 仍使用固定 taskId/dispatchId，该结果只证明显式独立执行和内存隔离，不证明原票续跑或外部交付幂等。

恢复 evidence 来源另由测试包装器核验：建票前给真实 worker 命令加入包含旧 worker 退出码及写入故障位置的专属输出标记，捕获唯一 CompletedProcess，逐项比对 evidence 的 cmd/exit/output_tail 与实际命令、返回码、stdout+stderr；新旧命令必须不同，旧输出不得包含恢复标记。包装器返回真实子进程结果，不改源 fixture 或伪造 evidence。

六种故障后的恢复轮另包装真实 verify/deliver/followup，核验 gate 只验证一次，task/evidence 参数分别与本轮对象同一；验证返回 True 后才交付，交付返回后才跟进，三者各一次且绑定同一已验证 task。操作记录仅在真实操作返回后追加，避免用开始调用的顺序代替完成顺序；旧现场及原操作次数继续保持。

恢复验收拒绝反例由 `test_report_write_failure_recovery_rejects_successful_worker` 覆盖：旧 done/blocked 报告各三种写入故障后，依次 observe、显式 auto，仅在测试建票时预设 expect_exit=5，真实恢复 worker 仍退出 0；真实 gate 验证一次并返回 False，入口返回 1、blocked，保留本轮完整 evidence，轨迹止于 verify，交付/跟进经禁止调用监视确认零调用。旧现场、observe 快照及旧操作次数保持；与默认 expect_exit=0 的六个成功恢复场景配对，不伪造 worker 或 gate 结果。

## 2026-12-18：observe 报告输出失败保留评估现场

- 命令：`python3 -m unittest discover -s tests`，66 项通过（新增 1 项、2 个输出失败子场景），退出码 0。
- 执行基线：默认 observe 实际加载四组件并调用授权评估，状态为 would-accept，轨迹仅含 trigger/assess，任务、验证、交付及跟进为空。
- 输出反例：在实际 print 使用的标准输出 write 边界分别注入写入前 BrokenPipeError 或写出半份 JSON 后同一异常；原异常对象原样传播，标准错误为空，write 仅一次，输出为空或不可解析的精确半份报告。
- 停止约束：worker、建票、分派、执行、验证、交付、跟进均通过禁调用监视确认未发生；四模块登记保留本轮对象，待写报告与模块状态一致，没有隐式重试。
- 范围：输出故障为确定性注入，未验证真实断管；仅证明 fixture observe 的评估及进程内现场保留，不代表授权执行、工作流交付、可靠报告投递或持久化恢复。

## 2026-12-18：CLI JSON 序列化失败现场保留

- 命令：`python3 -m unittest discover -s tests`，67 项通过（新增 1 项、3 个状态子场景），退出码 0。
- 场景：在 fixture CLI 实际 `json.dumps` 调用点注入同一 TypeError，分别覆盖默认 observe、worker 退出 0 的 auto 成功、worker 退出 5 的验证拒绝；每个分支序列化仅调用一次，原异常对象原样传播，stdout/stderr 均为空。
- 现场约束：observe 仅有 trigger/assess；成功 auto 保留真实 worker evidence、[True]、唯一交付/跟进及完整八阶段；拒绝 auto 保留真实退出码 5 evidence、[False]、blocked 与止于验证轨迹，无交付/跟进。四组件各加载一次，各阶段操作按路径仅调用一次，无隐式重试。
- 异常后默认 observe：三种状态均复用 `assert_observe_isolated_from`，在同进程重新装配四组件，返回 0、would-accept、stderr 空，仅有 trigger/assess，任务/检查/交付/跟进为空；worker 及新组件 verify/deliver/followup 零调用。旧评估/done/blocked 快照保持不变，旧组件各阶段操作次数及原故障序列化调用次数均不增加，确认只评估不会重放旧执行或交付。
- 异常后显式 auto：`assert_serialization_failure_recovery` 复用三状态异常→observe→auto 流程，覆盖成功恢复与成功 worker 被验收拒绝；正反例及复现入口见下方矩阵。
- 恢复 evidence 来源：仅在测试装配的恢复 core 建票前为真实 worker 加入三状态专属输出标记，捕获唯一 CompletedProcess，将 evidence 的 cmd/exit/output_tail 分别与实际命令、返回码及 stdout+stderr 精确比对；旧任务存在时要求新旧命令不同、旧输出不含恢复标记。包装器返回真实子进程结果，未伪造 evidence 或修改源 fixture。
- 恢复验证与交付绑定：成功恢复轮包装真实 verify/deliver/followup，验证门只调用一次，接收的 task/evidence 分别与本轮对象同一；只有 verify 返回 True 才允许 deliver，deliver 返回后才允许 followup，三者各一次且交付/跟进接收同一已验证 task。顺序记录在操作返回后追加，避免只凭调用开始顺序误判验证已通过或交付已完成。
- 状态隔离：两种恢复结果的四组件均区别于异常轮与 observe 轮；旧现场及 observe 快照保持不变，旧组件操作与故障序列化次数不增加。旧任务存在时，新 task/evidence 均为不同对象。
- 范围：序列化故障为确定性注入，worker、验证及成功交付现场按场景真实执行；未验证真实非序列化对象、外部副作用恢复、持久化或报告可靠投递，也未接入兄弟轨实现。

### 三状态序列化恢复矩阵与复现

以下只索引既有断言。每个组合均先注入序列化 TypeError，再默认 observe，最后显式 auto；恢复 worker 均真实退出 0，expect_exit 在测试建票时预设。

| 故障轮模式 / worker exit | 故障时保留现场 | 恢复 expect_exit=0 | 恢复 expect_exit=5 |
| --- | --- | --- | --- |
| observe / 未启动 | would-accept、trigger/assess、无任务 | done、返回 0、完整八阶段 | blocked、返回 1、止于 verify |
| auto / 0 | done、成功 evidence、单份交付/跟进 | done、返回 0、完整八阶段 | blocked、返回 1、止于 verify |
| auto / 5 | blocked、失败 evidence、无交付/跟进 | done、返回 0、完整八阶段 | blocked、返回 1、止于 verify |

两列恢复结果均核验 stderr 空、真实 worker 及验证各一次，保留本轮完整 evidence；成功列验证返回 True，交付/跟进各一次，拒绝列返回 False，交付/跟进经禁止调用监视确认零调用。故障轮状态与新恢复结果分别核验，不能用故障轮是否已交付推断恢复轮结果。

成功列对应 `test_cli_json_serialization_failure_preserves_workflow_without_retry`，拒绝列对应 `test_cli_json_serialization_failure_recovery_rejects_successful_worker`；两方法共享 `assert_serialization_failure_recovery`。从当前项目根目录复跑：

```bash
python3 -m unittest discover -s tests -p test_workflow_integration.py \
  -k cli_json_serialization_failure -v
```

通过时输出 `Ran 2 tests` 与 `OK`，内部为三状态 × 两种恢复结果共六个子用例；全量命令为 `python3 -m unittest discover -s tests`。`recovery_results` 对照真实 CompletedProcess，`recovery_operations` 记录实际操作返回后的顺序及验证结果；`snapshot`、`observed_snapshot` 与旧操作次数核验现场保持。fixture 的固定 taskId/dispatchId 仅支持内存对象隔离证据，不证明唯一尝试、原票持久化续跑或外部交付幂等；恢复结果未伪造 worker 或 gate 返回值。

## 2026-12-18：工作流完成后 CLI 返回码类型校验

- 命令：`python3 -m unittest discover -s tests`，68 项通过（新增 1 项、4 个返回类型子场景），退出码 0。
- 场景：四组件按序加载，CLI 实际运行 observe 以外的完整 auto，真实 worker、验证门、内存交付/跟进均完成并生成完整 JSON done 报告；包装 CLI 在其返回处分别提供 True、0.0、None、"0"。
- 校验：统一入口在 CLI 返回后抛出 `CLI entrypoint must return an integer exit code` TypeError；CLI、worker、每阶段操作均仅调用一次，无 traceback 或 stderr 输出。
- 保留约束：报告与模块状态一致，唯一任务 done，保留真实退出码 0 evidence、[True] 验证、taskId/dispatchId 交付、原 owner 跟进与完整八阶段；返回码类型错误没有重放执行或伪称回滚。
- 范围：非严格整数由测试包装注入，未改生产接口、共享契约或真实兄弟轨组件。

## 2026-12-18：合法非零 CLI 返回码透传

- 命令：`python3 -m unittest discover -s tests`，69 项通过（新增 1 项），退出码 0。
- 场景：四组件按序加载，CLI 包装真实 fixture invoke，在完整 auto 流程返回后给统一入口严格整数 7；入口正常返回 `int(7)`，未改写为 0 或抛出类型错误。
- 执行证据：真实 worker 执行一次，CLI、授权、建票、分派、执行、八阶段记录、验证、交付与跟进均各执行一次；stdout 为完整 done 报告，唯一任务保留真实成功 evidence、[True] 验证、唯一 taskId/dispatchId 交付和原 owner 跟进，stderr 为空。
- 范围：非零码由测试包装 CLI 注入，只验证统一入口的严格整数透传与已完成现场，不说明外部调用方对非零码的策略，也未接入真实兄弟轨组件。

## 2026-12-18：blocked 报告的合法非零 CLI 返回码透传

- 命令：`python3 -m unittest discover -s tests`，70 项通过（新增 1 项），退出码 0。
- 场景：CLI 执行 auto，真实 worker 退出 5 且实际验证拒绝，报告为 blocked；包装 CLI 返回严格整数 7，统一入口原样返回 `int(7)`。
- 失败证据：四组件按序各加载一次，worker、CLI、授权、建票、分派、执行、验证各调用一次；唯一任务为 blocked，保留验收命令匹配的退出码 5 evidence、`[False]`，轨迹止于六阶段验证。
- 停止约束：标准错误为空；交付与跟进未调用，状态列表为空，未因非零返回码重放失败工作流。
- 范围：返回码由包装 CLI 注入，只验证入口透传与 fixture 进程内现场，不说明外部调用方如何处理该码，也不保证持久化或真实兄弟轨集成。

## 2026-12-18：blocked 工作流的 CLI 返回码类型校验

- 命令：`python3 -m unittest discover -s tests`，71 项通过（新增 1 项、4 个返回类型子场景），退出码 0。
- 场景：四组件执行 auto，真实 worker 退出 5 且验证门拒绝，CLI 输出 blocked 报告；包装层依次返回 True、1.0、None、"1"，统一入口每次抛出 `CLI entrypoint must return an integer exit code` TypeError。
- 保留约束：每个子场景 CLI/worker 各一次，报告与模块一致，唯一任务仍为 blocked，保留匹配验收命令的退出码 5 evidence、`[False]` 和止于六阶段验证的轨迹；交付/跟进未调用，标准错误为空。
- 范围：返回类型由测试包装注入，证明校验异常不会抹除失败现场或重跑流程，不保证持久化恢复或真实兄弟轨集成。

## 2026-12-18：observe 下合法非零 CLI 返回码透传

- 命令：`python3 -m unittest discover -s tests`，72 项通过（新增 1 项），退出码 0。
- 场景：默认 observe 经四组件实际完成授权评估后，包装 CLI 返回严格整数 7；统一入口返回 `int(7)`，标准错误为空。
- 停止约束：CLI 与 authorize("observe") 各一次，轨迹仅含 trigger/assess；无任务、验证记录、worker、交付或跟进，建票、分派、执行、验证、交付和跟进均未调用。
- 范围：返回码由测试包装注入，仅证明 observe 状态下透传与阶段隔离，不代表工作流执行或真实兄弟轨集成。

## 2026-12-18：observe 下 CLI 返回码类型校验

- 命令：`python3 -m unittest discover -s tests`，73 项通过（新增 1 项、4 个返回类型子场景），退出码 0。
- 场景：默认 observe 完成授权评估并输出 would-accept JSON 后，包装 CLI 依次返回 True、0.0、None、"0"；统一入口均抛出 `CLI entrypoint must return an integer exit code` TypeError。
- 保留约束：四组件按序加载，CLI 和 authorize("observe") 每场景各一次；报告与模块现场一致，轨迹仅含 trigger/assess，无任务、验证记录、worker、交付或跟进，stderr 为空。
- 范围：非法返回值由测试包装注入，只验证入口类型检查不导致额外阶段执行或清除 observe 现场。

## 2026-12-18：observe 下负整数 CLI 返回码透传

- 命令：`python3 -m unittest discover -s tests`，74 项通过（新增 1 项），退出码 0。
- 场景：默认 observe 完成授权评估后，包装 CLI 返回严格整数 -7；统一入口原样返回 `int(-7)`，标准错误为空。
- 隔离证据：四组件按序加载，CLI 与 authorize("observe") 各调用一次；JSON 报告状态为 would-accept，轨迹仅含 trigger/assess，任务、验证、worker、交付与跟进均为空或未调用。
- 范围：负返回码由测试包装注入，只证明入口透传及 observe 不执行约束，不说明外部调用方对负码的处理。

## 2026-12-18：observe 拒绝 int 子类返回码

- 命令：`python3 -m unittest discover -s tests`，74 项通过（observe 返回类型测试增加 int 子类子场景），退出码 0。
- 场景：默认 observe 已输出 would-accept 报告后，包装 CLI 依次返回 bool、float、None、str 和 `int` 子类实例；统一入口均抛出 `CLI entrypoint must return an integer exit code` TypeError。
- 保留约束：子类场景的报告与模块状态一致，轨迹仅 trigger/assess；无任务、worker、验证、交付或跟进，标准错误为空。
- 范围：仅验证入口接受精确内建 int 的类型边界，不涉及执行阶段。

## 2026-12-18：done 工作流拒绝 int 子类返回码

- 命令：`python3 -m unittest discover -s tests`，74 项通过（成功路径返回类型测试新增 int 子类子场景），退出码 0。
- 场景：真实 auto 完成 worker、验证、内存交付/跟进并输出 done 报告后，CLI 包装返回 bool、float、None、str 或 `int` 子类实例；统一入口均抛出 `CLI entrypoint must return an integer exit code` TypeError。
- 保留约束：报告和模块状态一致，唯一任务仍 done，真实成功 evidence、[True]、关联交付、owner 跟进及八阶段轨迹均保留；worker、验证和交付操作未重放，stderr 为空。
- 范围：仅验证严格内建 int 检查在成功现场后的错误行为，不保证外部副作用回滚或真实兄弟轨集成。

## 2026-12-18：blocked 工作流拒绝 int 子类返回码

- 命令：`python3 -m unittest discover -s tests`，74 项通过（blocked 路径返回类型测试新增 int 子类子场景），退出码 0。
- 场景：真实 worker 退出 5、验证拒绝并生成 blocked 报告后，包装 CLI 返回 bool、float、None、str 或 `int` 子类实例；统一入口均抛出 `CLI entrypoint must return an integer exit code` TypeError。
- 保留约束：blocked 任务及退出码 5 evidence、[False] 验证和六阶段轨迹与报告一致；交付/跟进为空，worker 与验证各一次，无重放，标准错误为空。
- 范围：仅验证严格内建 int 类型检查不清除失败现场，不保证持久化或真实兄弟轨集成。

## 2026-12-18：blocked 工作流负整数 CLI 返回码透传

- 命令：`python3 -m unittest discover -s tests`，75 项通过（新增 1 项），退出码 0。
- 场景：auto 工作流真实 worker 退出 5 并经验证门拒绝，报告为 blocked；包装 CLI 返回严格整数 -7，统一入口返回 `int(-7)`。
- 保留约束：唯一任务保留退出码 5 evidence 和 `[False]`，轨迹止于验证；worker/验证各一次，CLI 一次，交付/跟进为空且未调用，stderr 为空。
- 范围：返回码由测试包装注入，仅验证入口透传与拒绝证据保留，不说明外部执行器策略或真实兄弟轨集成。

## 2026-12-18：blocked 工作流拒绝负值 int 子类

- 命令：`python3 -m unittest discover -s tests`，75 项通过（blocked 返回类型测试新增负值 int 子类场景），退出码 0。
- 场景：worker 退出 5、验证拒绝并输出 blocked 报告后，CLI 包装分别返回正值和负值 int 子类实例；两者均抛出 `CLI entrypoint must return an integer exit code` TypeError。
- 保留约束：blocked/evidence/[False]/验证终止轨迹与报告一致；交付、跟进未执行，worker 与验证没有重跑，stderr 为空。
- 范围：仅验证 int 子类无论符号均不满足精确内建 int 检查。

## 2026-12-18：done 工作流负整数 CLI 返回码透传

- 命令：`python3 -m unittest discover -s tests`，76 项通过（新增 1 个负码用例），退出码 0。
- 场景：真实 auto 完成 worker、验证、内存交付和跟进后，CLI 包装分别返回严格整数 7 与 -7；统一入口原样透传，类型和值均匹配。
- 保留约束：完整 JSON done 报告和八阶段状态一致，唯一成功 evidence、[True]、关联交付及 owner 跟进保留；worker 与阶段操作各一次，无重放，stderr 为空。
- 范围：返回码由测试包装注入，仅验证入口透传和进程内现场，不说明外部执行器如何处理负退出码。

## 2026-12-18：done 工作流拒绝负值 int 子类返回码

- 命令：`python3 -m unittest discover -s tests`，76 项通过（成功路径返回类型测试新增负值 int 子类场景），退出码 0。
- 场景：真实 auto 完成 worker、验证、内存交付/跟进并输出 done 后，包装 CLI 返回 bool、float、None、str、正值 int 子类或负值 int 子类；入口均抛出 `CLI entrypoint must return an integer exit code` TypeError。
- 保留约束：真实成功 evidence、[True]、唯一关联交付、owner 跟进及完整八阶段状态保持；stderr 为空，无执行或交付重放。
- 范围：仅验证精确内建 int 返回类型拒绝边界，不保证外部副作用回滚。

## 2026-12-18：observe 下零 CLI 返回码透传

- 命令：`python3 -m unittest discover -s tests`，77 项通过（新增 1 项），退出码 0。
- 场景：默认 observe 完成授权评估后，包装 CLI 显式返回严格整数 0；入口返回 `int(0)`，标准输出为完整 would-accept JSON，stderr 为空。
- 隔离约束：四组件按序加载，CLI/authorize("observe") 各一次；轨迹仅 trigger/assess，任务、验证、worker、交付和跟进均不存在或未调用。
- 范围：只验证返回 0 的透传和 observe 不执行约束，不表示工作流已授权或交付。

## 2026-12-18：blocked CLI 原生返回码透传

- 命令：`python3 -m unittest discover -s tests`，78 项通过（新增 1 项），退出码 0。
- 场景：fixture auto worker 真实退出 5 并被验证拒绝，CLI 原生返回 1；包装器不替换返回值，统一入口仍返回 `int(1)`。同一参数化断言也保留返回码被包装为 7 的既有边界。
- 失败现场：报告和模块状态一致，唯一任务 blocked，保留真实退出码 5 evidence、`[False]` 和六阶段轨迹；worker、CLI、验证各一次，交付/跟进为空，stderr 为空。
- 范围：仅验证 fixture CLI 原生返回和入口透传，不涉及真实兄弟轨接口。

## 2026-12-18：done CLI 原生返回码透传

- 命令：`python3 -m unittest discover -s tests`，79 项通过（新增 1 项），退出码 0。
- 场景：成功 auto fixture CLI 原生返回严格整数 0，包装层保留该值；统一入口透传 `int(0)`。
- 成功证据：worker、验证、交付和跟进各一次，JSON done 报告与完整八阶段一致；唯一任务有真实成功 evidence、`[True]` 验证、关联交付及 owner 跟进，无 stderr 或重放。
- 范围：仅验证 fixture 原生返回码的入口传递和本地成功现场，不涉及真实兄弟轨接口。

## 2026-12-18：observe CLI 原生返回码透传

- 命令：`python3 -m unittest discover -s tests`，80 项通过（新增 1 项），退出码 0。
- 场景：默认 observe fixture CLI 原生返回严格整数 0；统一入口透传 `int(0)`，输出完整 would-accept JSON，标准错误为空。
- 隔离约束：authorize("observe") 一次，四组件按序加载；轨迹仅 trigger/assess，无任务、worker、验证、交付或跟进，相关阶段操作均未调用。
- 范围：本项调用 Python 入口函数，进程级 `python -m package` 退出行为留待后续验证。

## 2026-12-18：observe 模块进程级入口验证

- 命令：`python3 -m unittest discover -s tests`，81 项通过（新增 1 项），退出码 0。
- 场景：直接运行 `python3 -m package`，通过本地 fixture 参数执行默认 observe；子进程以 OS 退出码 0 结束，stderr 为空。
- 报告：stdout 可解析为 would-accept JSON，轨迹仅 trigger/assess，worker 为 null，tasks/checks/deliveries/followups 均为空。
- 范围：验证本地真实模块入口的 observe 进程行为，不涉及 auto 执行或真实兄弟轨集成。

## 2026-12-18：blocked 模块进程级入口验证

- 命令：`python3 -m unittest discover -s tests`，82 项通过（新增 1 项），退出码 0。
- 场景：直接执行 `python3 -m package --mode auto --worker-exit 5`（fixture 参数通过 `--` 传入）；内部 worker 真实退出 5，验证门拒绝，模块进程返回 OS 码 1。
- 失败证据：stderr 为空，stdout 是可解析 blocked 报告；唯一任务保留退出码 5 evidence 与真实 worker 输出，checks 为 `[False]`，轨迹止于验证，deliveries/followups 为空。
- 范围：仅覆盖本地 fixture 的进程执行和报告，不涉及真实兄弟轨组件。

## 2026-12-18：成功模块进程级入口验证

- 命令：`python3 -m unittest discover -s tests`，83 项通过（新增 1 项），退出码 0。
- 场景：直接执行 `python3 -m package --mode auto`，fixture worker 正常退出；模块进程返回 OS 码 0，stderr 为空。
- 成功证据：stdout 可解析 done 报告，轨迹包含完整八阶段；唯一任务 done，evidence 匹配验收命令且退出码 0、含 fixture worker 输出，checks 为 `[True]`，deliveries/followups 各一条并关联任务。
- 范围：仅验证本地 fixture 进程入口与内存交付/跟进报告，不涉及外部系统投递。

## 2026-12-18：模块进程级 CLI 参数拒绝

- 命令：`python3 -m unittest discover -s tests`，84 项通过（新增 1 项），退出码 0。
- 场景：真实运行模块入口并把 `--mode invalid` 传给 fixture CLI；进程以码 2 退出，stdout 为空，stderr 包含 usage 和 invalid choice 诊断且无 traceback。
- 边界：无工作流 JSON 报告输出，避免调用方把解析失败误读为 observe/done/blocked 结果；既有 blocked 进程测试已断言退出码 1、空 stderr 且 stdout 整体是可解析的单个 JSON。
- 范围：仅验证本地 fixture 参数拒绝发生在工作流副作用之前，不涉及兄弟轨组件。

## 2026-12-18：模块进程级必需组件参数拒绝

- 命令：`python3 -m unittest discover -s tests`，85 项通过（新增 1 项），退出码 0。
- 场景：真实模块进程命令从完整参数中移除 `--core FILE.py`；主 parser 在组件装载前拒绝请求，进程码 2。
- 输出约束：stdout 为空；stderr 含主入口 usage 和 `the following arguments are required: --core`，不含组件 `--mode` parser 文案或 traceback，无工作流 JSON。
- 范围：验证主入口所需组件参数检查顺序，不涉及 fixture CLI 或工作流执行。

## 2026-12-18：模块进程级缺少 entrypoint 参数拒绝

- 命令：`python3 -m unittest discover -s tests`，86 项通过（新增 1 项），退出码 0。
- 场景：真实模块入口收到完整组件路径但省略 `--entrypoint`；主 parser 在组件加载/CLI 前退出 2。
- 输出约束：stdout 为空，stderr 含 usage 和 `the following arguments are required: --entrypoint`，不含 fixture CLI `--mode` 解析信息或 traceback，不产生 JSON 报告。
- 范围：验证主 parser 缺参分支，不执行工作流。

## 2026-12-18：模块进程级不可调用 entrypoint 拒绝

- 命令：`python3 -m unittest discover -s tests`，87 项通过（新增 1 项），退出码 0。
- 场景：直接运行模块入口，提供全部有效 fixture 组件路径，但将 entrypoint 设为不存在的公开名称 `missing`；进程退出 2。
- 输出约束：stdout 为空；stderr 含 usage 和 `CLI entrypoint is not callable: missing`，无工作流 JSON 或 traceback，工作流没有运行。
- 范围：覆盖 callable 不存在的解析分支，不覆盖 entrypoint 名称语法校验分支。

## 2026-12-18：模块进程级私有 entrypoint 名称拒绝

- 命令：`python3 -m unittest discover -s tests`，88 项通过（新增 1 项），退出码 0。
- 场景：真实模块入口收到完整组件参数，但 entrypoint 指向 `_private`；入口拒绝私有 callable 名称，进程退出 2。
- 输出约束：stdout 为空，stderr 包含 usage 和 `entrypoint must name a public CLI callable`，不进入 `CLI entrypoint is not callable` 分支，无 traceback 或工作流 JSON。
- 范围：验证公开名称策略在 callable 查找和执行前生效。

## 2026-12-18：模块进程级非标识符 entrypoint 拒绝

- 命令：`python3 -m unittest discover -s tests`，89 项通过（新增 1 项），退出码 0。
- 场景：真实模块入口使用有效组件文件，但 entrypoint 为 `run-now`；名称含连字符，不满足公开 Python 标识符规则，进程退出 2。
- 输出约束：stdout 为空，stderr 含 usage 与 `entrypoint must name a public CLI callable`；不进入 callable 查找错误分支，无 JSON 或 traceback。
- 范围：验证 entrypoint 名称语法拒绝路径，不运行 CLI 工作流。

## 2026-12-18：模块进程级缺失组件文件拒绝

- 命令：`python3 -m unittest discover -s tests`，90 项通过（新增 1 项），退出码 0。
- 场景：真实模块进程参数指向项目内不存在的 `tests/fixtures/workflow/missing.py` 作为 core；主入口返回码 2。
- 输出约束：stdout 为空，stderr 包含 usage 且末行精确为 `modou: error: core component is not an existing .py file`，不含组件 CLI 参数文案或 traceback，无 JSON 工作流结果。
- 范围：覆盖文件存在性拒绝分支，不导入组件或运行 CLI。

## 2026-12-18：模块进程级项目外组件路径拒绝

- 命令：`python3 -m unittest discover -s tests`，91 项通过（新增 1 项），退出码 0。
- 场景：真实模块进程参数中将 core 路径设为 `../outside.py`；主入口返回码 2，先于组件导入和 fixture CLI 执行拒绝。
- 输出约束：stdout 为空；stderr 含 usage，末行精确为 `modou: error: core component must be inside the project`，无 fixture `--mode` 诊断、JSON 报告或 traceback。
- 范围：路径仅作为字符串输入进行边界拒绝，不打开或探测项目外目标。

## 2026-12-18：统一入口组件路径预校验证据

- 正例：真实 python3 -m package 子进程接受项目内普通相对、点前缀相对及绝对 .py 路径；四种角色混用这些路径形式也可装配并分发参数。
- 正例：四个角色分别通过单层和双层项目内符号链接路径指向同目录 entry_component.py，入口解析链接并完成参数分发。
- 拒绝：四个角色分别覆盖项目内缺失 .py、非 .py 文件、目录、空值和纯空白值；含父目录片段且净路径仍在项目内的输入、绝对项目外路径也在装配前拒绝。目录拒绝覆盖点路径、点加分隔符路径及解析至 `.py` 后缀目录的符号链接。
- 链接边界：断链的项目内 `.py` 符号链接由四个角色槽位分别触发拒绝；诊断与普通缺失文件一致。链接目标未存在，不访问项目外路径。
- 断链链接输出：四个角色分别传入项目内断链 `.py` 符号链接；各子进程均断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component is not an existing .py file`，且失败 fixture 未被导入。
- 多段断链链接输出：四个角色分别传入项目内多段 `.py` 符号链接链；各子进程均断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component is not an existing .py file`，且失败 fixture 未被导入。
- 循环链接输出：四个角色分别传入相互指向的项目内 `.py` 符号链接；各子进程均断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component path cannot be resolved`，且失败 fixture 未被导入、无 traceback。
- 观察：拒绝用例检查退出码 2、stdout 为空、角色诊断匹配，且其他角色指向导入即失败 fixture；stderr 不出现 fixture 导入错误或 traceback，验证全路径预检先于组件加载。
- 缺失 `.py` 输出：四个角色分别指定项目内不存在的 `tests/fixtures/missing.py`；子进程均断言退出码 2、stdout 为空，stderr 末行精确为 `modou: error: <role> component is not an existing .py file`，替换角色名后完整 stderr 相同，且失败 fixture 未被导入。
- 非 Python 文件与目录输出：四个角色分别传入 `PROGRESS.md` 和 `tests`；各子进程均断言退出码 2、stdout 为空，stderr 末行精确匹配该角色的 `component is not an existing .py file` 诊断、无失败 fixture 导入错误或 traceback；替换角色名后，八个子场景的完整 stderr 一致。
- 项目根目录输出：四个角色分别传入 `.` 和 `./`；各子进程均断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component is not an existing .py file`，替换角色名后每种路径形式的四角色完整 stderr 一致，且同一角色的 `.` 与 `./` 完整 stderr 相同；失败 fixture 未被导入。
- `.py` 后缀目录链接输出：四个角色分别传入指向项目内目录的 `.py` 符号链接；链接、普通 `tests`、`.`、`./` 子进程均断言退出码 2、stdout 为空、stderr 末行精确匹配角色诊断，无失败 fixture 导入错误或 traceback；替换角色名后四角色完整 stderr 一致，且逐角色四种目录形式的完整 stderr 相同。
- 空值与空白输出：四个角色分别以空字符串和纯空白值作为组件路径；各子进程均断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component is not an existing .py file`，替换角色名后每组四角色的完整 stderr 一致，且失败 fixture 未被导入。
- 边界：相对项目外路径 `../outside.py`、绝对项目外路径和本地父目录片段形式均覆盖四个角色；测试不读取项目外目标。
- 本地父片段输出：四个角色分别传入 `tests/../tests/fixtures/failing_component.py`；每项均断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component must be inside the project`，且无 fixture 导入错误或 traceback。
- 相对项目外输出：`../outside.py` 对 cli、blackboard、gate 三个剩余角色也分别断言退出码 2、stdout 为空和 stderr 末行精确角色诊断；其余组件使用失败 fixture，拒绝结果证明组件加载前已停止。
- 绝对项目外输出：四个角色分别指向锚点目录下的 `outside.py`；每项断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component must be inside the project`，且失败 fixture 未被导入。
- 解析边界：单元测试将项目内路径的 resolve 结果替换为纯内存的项目外路径对象，验证入口在 is_file 与组件加载前拒绝；不对项目外目标执行 stat 或文件读取。
- 解析顺序：本地有效单层/双层链接通过解析后文件检查；断链链接与指向目录的链接在文件检查阶段拒绝，其他配置为失败导入的组件均未执行，说明全部组件预校验先于加载。
- 解析异常矩阵：对四个角色逐一在 resolve 阶段注入 OSError 与 RuntimeError；此前角色完成本地路径解析和文件检查，失败后不再检查，四组件未加载且预存登记保持。断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component path cannot be resolved`；8 个注入子场景逐角色与真实循环链接子进程的完整 stderr 直接比较，校验 usage 与错误行均一致。
- 文件探测异常：对四个角色逐一让 `Path.is_file()` 抛出 OSError；使用角色唯一的本地路径名断言 resolve/is_file 按 core、cli、blackboard、gate 顺序仅执行至失败角色（调用数为失败位置加一），后续角色短路，组件加载器零调用。断言退出码 2、stdout 为空、stderr 末行精确匹配角色诊断、无 fixture 导入错误或 traceback；将角色名归一化后，四角色完整 stderr 完全相同。
- 成功顺序：事件测试确认四个路径全部完成 resolve 与 is_file 后，才按 core、cli、blackboard、gate 顺序加载，并最后调用 CLI。
- 末位失败：前三个路径通过文件检查、gate 检查失败时，入口退出 2 且组件加载器零调用，验证晚期配置错误不会留下部分导入。
- 登记保持：对四个失败位置分别注入文件探测 OSError 或正常返回 False，同时预置模块对象与 None 登记；错误后四个 `sys.modules` 槽位的对象身份和值均不变，组件加载器未调用。
- 解析登记保持：四角色分别注入 resolve OSError 与 RuntimeError；预存的四个 `sys.modules` 槽位（含模块对象及 None）均维持原身份，且未调用组件加载器。
- 外部解析登记保持：四角色分别将 resolve 结果替换为项目外路径；错误发生于 is_file 前，预存的四个模块槽位身份保持，组件加载器零调用。断言退出码 2、stdout 为空，stderr 末行精确匹配角色越界诊断。路径由 mock 提供，不读取项目外目标。
- 项目内解析路径传递：单元测试令 resolve 返回仍含 `..` 片段且 basename 为隐藏文件 `.entry_component.py`、但词法上位于项目内的路径对象；断言隐藏 basename 仍保留 `.py` 后缀，四次文件检查及四角色加载都接收该解析结果，随后 CLI 正常调用。该边界由 mock 控制，不表示真实 resolve 会返回未规范化路径。
- 非 Python 符号链接目标：四角色分别使用项目内 `.py` 链接指向 `PROGRESS.md`；入口按解析目标的 `.md` 后缀拒绝，其他失败导入组件均未执行且没有 traceback。
- 非 Python 符号链接输出：上述四角色子进程均断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component is not an existing .py file`，无失败 fixture 导入错误或 traceback；逐角色与普通 `PROGRESS.md` 文件输入比较后，完整 stderr 一致。
- 解析后缀预检顺序：四角色分别使用角色唯一的输入 `.py` 与解析后 `.PY`、`.py.txt`、末尾点号、无后缀及隐藏无后缀路径，令每个失败角色 resolve 为其专属项目内 `<role>_component<suffix>` 目标，明确断言 Path.suffix 对 .PY 为 .PY、.py.txt 为 .txt、末尾点号与无后缀均为空，且两种目标路径不同；验证后缀大小写敏感并拒绝复合、空后缀；逐失败位置断言 resolve 实参严格按 core、cli、blackboard、gate 顺序且在失败处短路，并将每个成功解析实参与后续 `is_file` 实参成对核对，确认无效后缀返回值对应失败角色诊断、完整错误输出不泄漏目标路径且角色名归一化后二十份 stderr 一致；目标本身不执行 `is_file`，`Path.open()` 与 `builtins.open()` 均零调用，`_load_component` 保持零调用，四个登记槽位（含失败角色槽位及预存 `None`）均保持原身份。目标文件未读取或 stat。
- 隐藏无后缀目标隔离：在上述矩阵中直接断言隐藏无后缀的解析结果不会再次作为 `Path.resolve()` 入参，也不会出现在错误诊断文本中；该拒绝保持在文件探测、读取和组件加载之前。
- 隐藏无后缀槽位绑定：逐失败位置直接核对拒绝前各角色的 `resolve()` 与 `is_file()` 参数配对仍按角色顺序对应，隐藏无后缀目标不会占用或串改既有文件探测槽位。
- 隐藏无后缀短路：逐失败位置确认 `is_file()` 调用列表在失败角色处结束，失败位置之后的角色保持零文件探测调用。
- 隐藏无后缀登记保持：逐失败位置比较四个组件登记槽位的对象序列，确认隐藏无后缀拒绝后模块对象和预存 `None` 均保持原身份和值。
- 隐藏无后缀加载隔离：逐失败位置直接核对组件加载器调用列表为空，确认隐藏无后缀配置错误不会触发任何组件导入。
- 隐藏无后缀读取隔离：逐失败位置直接核对 `Path.open()` 与 `builtins.open()` 调用列表均为空，确认隐藏无后缀配置错误不会读取目标内容。
- 隐藏无后缀诊断一致：四个失败角色的隐藏无后缀错误输出在角色名归一化后完全一致，保持稳定的 usage 与配置错误格式。
- 隐藏无后缀原始错误行：逐角色核对 stderr 末行精确为 `modou: error: <role> component is not an existing .py file` 的角色具体形式，确保归一化比较不掩盖角色替换错误。
- 隐藏无后缀 usage 一致：单独收集四个隐藏无后缀拒绝场景的 stderr 首行，确认 usage 头部完全一致。
- 隐藏无后缀中间诊断一致：逐角色比较 usage 与末行之间的 stderr 行序列，确认中间诊断内容和顺序保持一致。
- 隐藏无后缀换行结尾一致：逐角色比较 stderr 最后一个字符，确认错误输出的换行结尾形式保持一致。
- 隐藏与普通无后缀输出对照：逐角色直接比较隐藏无后缀与普通无后缀拒绝的完整 stderr，确认等价输入形式产生相同诊断。
- 隐藏与普通无后缀状态对照：逐角色比较两种拒绝形式的退出码与 stdout，确认均为退出码 2 且 stdout 为空。
- 隐藏与普通无后缀探测对照：逐角色比较两种拒绝形式的 `resolve()` 与 `is_file()` 参数序列，确认路径预检顺序和短路位置一致。
- 隐藏与普通无后缀登记对照：逐角色比较两种拒绝形式后的四个组件登记槽位序列，确认模块对象和 `None` 值保持一致。
- 隐藏与普通无后缀副作用对照：逐角色比较组件加载器、`Path.open()` 与 `builtins.open()` 调用列表，确认两种拒绝形式均不触发加载或读取。
- 隐藏与普通无后缀零副作用：逐角色直接锁定两种拒绝形式的三类调用序列均为空，再进行跨形式对照。
- 隐藏与普通无后缀隐私对照：逐角色比较两种拒绝诊断的目标路径不泄漏判定，确认路径隐私约束一致。
- 隐藏与普通无后缀隐私锁定：逐角色直接断言隐藏及普通目标路径均不出现在 stderr 中，再进行跨形式判定对照。
- 隐藏与普通无后缀错误隔离：逐角色直接断言两种拒绝 stderr 均无 traceback 和 fixture 导入错误。
- 隐藏与普通无后缀角色诊断对照：逐角色比较两种拒绝 stderr 末行，确认角色名和 `.py` 文件诊断精确一致。
- 隐藏与普通无后缀行数对照：逐角色比较两种拒绝 stderr 的行数，确认完整诊断结构保持一致。
- 隐藏与普通无后缀首尾对照：逐角色比较两种拒绝 stderr 的首尾字符，确认换行边界结构保持一致。
- 隐藏与普通无后缀空行对照：逐角色比较两种拒绝 stderr 的空行位置序列，确认完整诊断没有结构差异。
- 隐藏与普通无后缀登记身份对照：逐角色比较四个登记槽位的对象 `id` 序列，确认两种拒绝形式保持相同对象身份和值。
- 配置失败输出：解析后缀拒绝矩阵同时断言退出码 2、stdout 为空，stderr 末行精确匹配 `modou: error: <role> component is not an existing .py file`；无成功输出或组件导入。
- 普通非文件输出：四角色 `is_file() == False` 矩阵以角色唯一的本地路径断言 resolve/is_file 按角色顺序只执行至失败位置，后续路径短路；同时断言退出码 2、stdout 为空、stderr 末行精确匹配角色对应的 `component is not an existing .py file` 诊断、无导入错误或 traceback，将角色名归一化后完整 stderr 相同，组件未加载且登记保持；另与真实 missing.py 子进程逐角色比较完整 stderr。
- NUL 路径拒绝：四角色分别传入含空字节的组件路径；入口将 `Path.resolve()` 的 `ValueError` 转换为退出码 2 的 `component path cannot be resolved` 配置诊断，stdout 为空，组件加载器与 worker 均零调用，既有登记保持。
- NUL 修正恢复：同一进程对四角色分别执行 NUL 路径拒绝，再由调用方修正该参数并重新调用；拒绝阶段零加载、零分发，修正后通过真实加载器按 core、cli、blackboard、gate 顺序各加载一次，真实 fixture CLI 分发一次并输出 `["assess"]` JSON、返回退出码 7；加载角色及解析路径逐项核对，四个登记对象必须与本轮加载器返回对象相同，分发 callable 必须是本轮 CLI 组件的 `invoke`。
- Workflow NUL 修正恢复：core、cli、blackboard、gate 四角色分别覆盖成功 auto→NUL 路径拒绝→调用方修正→成功 auto；拒绝不加载组件、不启动 worker、不改变旧交付快照，stderr 末行精确匹配角色诊断且归一化后的完整 stderr 跨角色一致；修正后真实 worker 完成完整闭环，新旧 task 分别关联对应 delivery 的 taskId/dispatchId 与 followup owner，旧快照保持不变。
- Workflow NUL 拒绝状态：四角色每次拒绝均显式断言退出码 2、stdout 为空，并在拒绝后直接比较先前 workflow snapshot，确保该预检故障没有执行闭环动作或改变已交付状态。
- Workflow NUL 阶段短路：拒绝时加载器与 worker 均未调用；旧轨迹仍只有此前一轮完整的八阶段且只保留一张任务、一条交付和原 worker 跟进，证明没有追加新的 trigger/assess 或后续阶段。
- Workflow NUL 跟进绑定：包装恢复阶段真实 fixture 的 `followup()` 与 `record()`，四角色均验证两者仅接收一次恢复后的同一个 task 对象，且末条事件的 task 字段对应该对象的 ID；旧 task 对象与快照保持独立。此证据不包含跨尝试唯一 ID 或真实会话路由。
- Workflow NUL 后默认 observe：四角色 NUL 预检拒绝后，将已修正参数切换为默认 observe 并重新装配；确认仅 trigger/assess、状态为 `would-accept`、无 worker/task/check/delivery/followup，之前已完成的 auto 快照不变；之后再显式 auto 才完成新闭环。
- Workflow NUL observe 状态隔离：显式比较 observe 输出与新装配组件的状态快照，确认四组件均为新对象；后续显式 auto 再装配新的四组件，且 observe 快照仍保持不变。
- Workflow NUL observe 后阶段顺序：恢复 auto 的 blackboard `record()` 调用序列精确等于八阶段顺序，trigger 与 assess 各出现一次；此前 observe 快照仅含 trigger/assess 且无票据或执行结果，两个调用间组件实例不同。
- Workflow NUL 三段 worker 计数：在初始 auto 与恢复 auto 的 worker 调用上汇总实际 `subprocess.run` 记录，恰好两次；预检拒绝和默认 observe 分支各自 mock 断言 worker 零调用。
- Workflow NUL 全局阶段顺序：组合记录初始 auto 的完整轨迹、NUL 拒绝标记、observe 的 trigger/assess 与返回点、恢复 auto 的完整轨迹，断言调用顺序严格一致，拒绝和 observe 阶段先于恢复 auto 的 trigger。
- Workflow NUL 历史保持：在 NUL 拒绝后及默认 observe 后分别核对旧 task 与 evidence 对象身份和内容，以及 deliveries/followups 列表身份和内容均与初始成功快照一致。
- Workflow NUL 诊断隔离：逐角色断言 NUL 配置错误 stderr 不包含旧 task ID、worker acceptance 命令/output evidence、dispatchId 或 owner，避免预检错误输出串入先前交付内容。
- Workflow NUL 恢复报告隔离：仅在测试中给初始成功轮的 task/evidence 注入历史标记；四角色恢复 JSON 均须与新组件状态一致、worker 对应新 task owner，且不含历史标记。新旧 task/evidence 和状态列表保持独立；fixture 的固定 ID 限制仍适用。
- Workflow NUL 后 worker 拒绝：四角色分别先完成成功 auto，再以 NUL 预检失败；修正路径后运行 worker exit=5，实际验证门将新任务设为 blocked，evidence exit=5，且 delivery/followup 为空；旧成功轮 delivery 与 evidence 保持原快照、不参与新轮验收。
- Workflow NUL 后 worker 启动失败：四角色先成功 auto、NUL 预检拒绝，再修正路径并注入 worker `FileNotFoundError`；新轨迹停在 execute 前的四阶段，task 保持 doing 且无 evidence/check/delivery/followup，旧成功交付快照不变。
- Workflow NUL 启动失败关联：逐角色断言新旧 task 为不同对象但固定 taskId 相同；旧 task 保持 done、原 evidence 与 delivery 对象身份不变且 delivery 仍指向旧 task，新 task 保持 doing 且无 evidence；恢复组件对象均与旧组件不同，worker 原异常对象原样传播。
- Workflow NUL 启动失败事件边界：启动异常仅保留 trigger/assess/ticket/dispatch 四阶段和一张 doing task，不写 error 事件、不产生 evidence 或验证结果；该执行前失败不会被误报为 blocked 验证失败。
- Workflow NUL 启动失败后 observe：启动异常后的默认 observe 重新装配四组件，只输出 trigger/assess 且不启动 worker；原 doing task、无 evidence 状态和旧成功快照均保持不变，确认不会隐式重试 worker。
- Workflow NUL 启动失败后 auto 恢复：后续显式 auto 创建另一个 task 对象并将其完成，产生对应 delivery/followup；断言恢复 task 与失败 task 对象不同但 taskId 相同，仅证明内存隔离。此前 doing task 仍无 evidence，失败快照保持不变，不构成唯一尝试标识或过期完成拒绝证据。
- Workflow NUL 后 worker 超时：文本、字节、None 与空输出共 17 类组合复用四角色异常恢复断言；原异常与输出保持不变，新 task=doing 且无 evidence/check/delivery/followup，observe 不重试，显式 auto 才由真实 worker 完成新闭环。组合及复跑入口见下方「NUL 超时输出矩阵与复现」；超时仍由 mock 注入。
- Workflow NUL worker 异常操作隔离：在异常轮组件中为 `gate.verify`、`core.deliver`、`core.followup` 安装调用即失败的 mock；启动异常和超时的四角色场景均确认三者从未调用，后续 observe 和显式 auto 也未调用异常轮的这些操作。
- Workflow NUL 超时恢复 evidence 来源：测试给恢复轮真实 worker 命令加入角色标记，捕获唯一 `CompletedProcess` 并逐项对照 evidence 的 cmd/exit/output_tail；新 evidence 含恢复标记、不同于旧 evidence，且不含超时异常中的部分 stdout/stderr。仅包装真实子进程调用，不伪造成功结果。
- Workflow NUL 恢复验证门绑定：包装恢复组件真实 `gate.verify()`，四角色启动失败及超时恢复均断言它只调用一次，两个参数分别是本轮 task 与真实 worker evidence 的同一对象，CHECKS 为 `[True]`。
- Workflow NUL 恢复交付顺序：在真实操作包装器中记录验证返回值；调用 deliver 前必须已得到 verify=True，followup 前必须已完成 deliver，三者顺序精确且各一次，交付和跟进参数必须与已验证的本轮 task 为同一对象。
- Workflow NUL 恢复验收拒绝：四角色纠错后运行真实 worker exit=0，在测试票据中预置 expect_exit=5；真实验证门返回 False，新 task=blocked 且保留 exit=0 evidence，verify 仅一次、deliver/followup 零调用，旧成功快照不变。验收条件只在测试装配中设置，未伪造 worker 结果或验证门返回值。
- Workflow NUL 非零退出验收正例：四角色纠错后真实 worker exit=5 与预置 expect_exit=5 匹配；真实 gate 通过，新任务完成，交付和跟进各一次，旧成功快照不变。与 exit=0/expect_exit=5 拒绝用例共用纠错断言，验收值在测试建票时设置，不修改 worker 结果。
- Workflow NUL 验收命令不匹配：四角色分别覆盖 exit/expect_exit 同为 0 或同为 5，但建票时预设另一条验收命令；evidence.cmd 须来自实际子进程调用，真实 gate 因命令不符拒绝，新任务 blocked、交付与跟进零调用，旧成功快照不变，与命令匹配正例配对。
- Workflow NUL 失败尝试关联：逐角色直接断言旧 delivery 的 taskId 仍关联旧 task、旧成功 evidence 保持 exit=0；新 blocked task 是不同对象且只持有 exit=5 evidence，新轮无 delivery/followup。Fixture 的 taskId 固定，尝试对象隔离以对象身份/evidence 内容证明。
- 尝试标识限制：workflow fixture 的 `ticket()` 固定使用 `T-0002` 和 owner `二级-开发-01`，`deliver()` 固定使用 dispatchId `fixture-01`；重新装配仍复用这些值。纠错测试证明组件与任务对象的内存隔离及旧快照保持，尚未验证跨尝试唯一标识、过期完成拒绝或真实会话路由。
- 固定标识正例：NUL 后成功恢复断言新旧 task 对象不同但 taskId 和 dispatchId 均相同；NUL 后失败恢复断言新旧 task 对象不同但 taskId/owner 固定值相同。该项是 fixture 限制回归，不代表唯一尝试标识。
- 范围：证据只描述本轨统一入口的路径预检和 fixture 行为，不表示真实兄弟轨集成，也不修改其接口。

## 2026-12-20：NUL 超时输出矩阵与复现

`tests/test_workflow_integration.py` 的 `test_nul_correction_worker_timeout_keeps_partial_output_without_evidence` 通过 `assert_nul_correction_worker_exception_isolated` 复用以下组合，每类均覆盖 core/cli/blackboard/gate：

| stdout / stderr 类别 | 组合 | 数量 |
| --- | --- | --- |
| 双侧非空 | 文本/文本、字节/字节 | 2 |
| 双侧缺失 | None/None | 1 |
| 单侧缺失 | None 与非空文本/字节双向配对 | 4 |
| 双侧空 | 空文本/空文本、空字节/空字节 | 2 |
| 空与缺失 | 空文本/空字节分别与 None 双向配对 | 4 |
| 空与非空 | 同类型文本或字节的空/非空双向配对 | 4 |

在当前项目根目录定向复跑：

```bash
python3 -m unittest discover -s tests -p test_workflow_integration.py \
  -k nul_correction_worker_timeout -v
```

通过时输出 `Ran 1 test` 与 `OK`，内部为 17 × 4 = 68 个子用例；全量命令为 `python3 -m unittest discover -s tests`。所有组合保留原异常对象和 stdout/stderr 值及类型，异常轮验证/交付/跟进均零调用，旧成功快照及失败现场保持不变。恢复 evidence 精确匹配本轮真实 CompletedProcess；非空字节片段与编码后的恢复输出比较，空片段和 None 不做包含比较，均不改写异常字段。

故障轮仅在 `subprocess.run` 注入 TimeoutExpired 并核对 timeout=10，未运行实际超时进程或验证回收策略；后续 observe 不启动 worker，只有显式 auto 的恢复轮运行真实子进程，并验证 verify→deliver→followup 的顺序与任务绑定。fixture 固定 taskId/dispatchId，证据限于内存隔离与真实恢复执行，不提供尝试唯一性或持久化续跑证明。本节只索引既有断言，不新增规范或接口。

## 2026-12-20：NUL 纠错验收矩阵索引

以下方法均位于 `tests/test_workflow_integration.py`，覆盖四角色 NUL 拒绝后显式修正、真实 worker 执行、旧成功快照保持；复跑：`python3 -m unittest discover -s tests`。

| worker exit / expect_exit | 命令匹配 | 恢复结果 | 测试方法 |
| --- | --- | --- | --- |
| 0 / 0 | 是 | done、交付与跟进各一次 | `test_corrected_preflight_configuration_runs_fresh_workflow_preserving_history` |
| 5 / 5 | 是 | done、交付与跟进各一次 | `test_nul_correction_expected_nonzero_worker_exit_allows_delivery` |
| 0 / 5 | 是 | blocked、无交付或跟进 | `test_nul_correction_successful_worker_must_satisfy_acceptance` |
| 5 / 0 | 是 | blocked、无交付或跟进 | `test_nul_correction_with_failed_worker_does_not_reuse_previous_success` |
| 0 / 0、5 / 5 | 否 | blocked、无交付或跟进 | `test_nul_correction_matching_exit_rejects_mismatched_acceptance_command` |

拒绝场景保留实际 evidence，命令来源与真实 subprocess 调用核对；验收条件在测试建票时预设，gate 使用真实 fixture 谓词。此表是既有正反例索引，不增加接口或规范；固定标识、内存状态和未接入兄弟轨的限制仍适用。

## 2026-12-20：复制分发入口冒烟

- 用例：`tests/test_distribution_copy.py` 将 package 的三个 Python 文件和四个 workflow fixture 复制到项目内独立 `.distribution-copy-*` 目录，子进程从该目录执行 `python -E -s -B -m package`，忽略 PYTHONPATH 与用户 site 配置。
- 正例：默认 observe 仅记录 trigger/assess，显式 auto 经真实 worker 完成验证、交付与原 owner 跟进；报告与 evidence 均由复制组件生成。
- 路径可移植性：保留普通目录正例，并增加复制根目录前缀 `.distribution-copy-墨斗 空格-`、组件目录 `组件 目录`、文件名 `<role> 组件.py` 的真实子进程用例；两种布局均执行 observe、auto 成功、worker 失败与越界拒绝，路径参数以列表传递。
- entrypoint 配置错误：两种布局均覆盖缺失属性 `missing_entrypoint` 与复制 CLI 中显式设置为整数的 `noncallable_entrypoint`；组件齐备时均退出 2、stdout 为空、末行精确报告不可调用且无 traceback。仅在复制 CLI 的真实 invoke 前写入调用标记，两个拒绝场景标记不存在，后续合法 observe/auto 产生标记，验证错误配置未进入工作流且观察手段有效；源 fixture 不变。
- entrypoint 名称预检：普通及中文空格布局将四组件均指向导入即失败的 guard；`_invoke`、`cli.invoke`、`invoke-now` 均在导入前退出 2，stdout 为空、末行精确报告公共 callable 名称约束，且无 guard 错误或 traceback。合法名称 `invoke` 的对照调用会触发 guard 的 RuntimeError，区别于组件装配后的缺失/不可调用属性诊断。
- 帮助路由：两种布局在 `--` 前请求帮助时展示 modou 的 entrypoint 选项，且不调用组件 CLI；经 `--` 转交 `--help` 或 `--mode auto --help` 时展示组件的 mode/worker-exit 选项，退出 0、stderr 为空、无状态报告。复制 blackboard 的阶段标记在全部帮助调用后仍不存在，后续 observe/auto 分别写入 assess/followup 作为有效对照，确认帮助未进入工作流；源 fixture 不变。
- 非法模式拒绝：两种布局经 `--` 向组件传递 `--mode invalid`，退出 2、stdout 为空，stderr 含 usage 与组件的 invalid choice 诊断且无 traceback；阶段标记仍不存在。后续合法 observe/auto 产生阶段标记并完成对应流程，作为未启动工作流断言的正例对照。
- 同名选项转交：两种布局在 `--` 后分别传入 core/cli/blackboard/gate/entrypoint 同名选项及不同于入口配置的值；复制 CLI 在解析前记录完整 argv，逐项确认参数原样收到，组件报 unrecognized arguments、退出 2、stdout 为空且无阶段标记。后续合法 observe/auto 的 argv 也分别核对为空列表及 `--mode auto`，确认分隔符本身未传入组件；仅复制 CLI 增加 argv 观察文件。
- worker 拒绝：复制目录运行真实 worker exit=5，入口退出 1，stderr 为空；JSON 报告保留 exit=5 与实际输出 evidence、task=blocked、checks=[False]，轨迹止于 verify，交付和跟进均为空。
- 反例：普通与中文空格布局均逐角色传入原项目组件绝对路径，退出 2、stdout 为空且末行精确匹配对应角色的越界诊断；其他角色指向导入即报错的本地 guard，无 guard 错误或 traceback，证明包括 gate 末位在内的配置失败均早于组件执行。全路径合法的对照调用确认 guard 确实在导入时抛出 RuntimeError。
- 复跑：`python3 -m unittest discover -s tests`。为遵守不删文件约束，项目内复制目录保留，每次测试使用新目录；仅验证本轨 package 与 fixture 的可复制运行，不代表兄弟轨集成或发布包验收。

### 最小复制清单与运行证据

当前集成入口的代码清单经复制测试实际运行；运行依赖均为 Python 标准库，四个组件由调用方显式提供。

| 原项目文件 | 复制项目路径 | 用途 |
| --- | --- | --- |
| `package/__init__.py` | `package/__init__.py` | 导出装配与分发函数 |
| `package/__main__.py` | `package/__main__.py` | `python -m package` 入口与项目路径预检 |
| `package/agentspec.py` | `package/agentspec.py` | 组件装配、callable 解析与分发 |
| `tests/fixtures/workflow/core.py` | `components/core.py` | 示例授权、任务、worker、交付与跟进 |
| `tests/fixtures/workflow/cli.py` | `components/cli.py` | 示例流程编排 |
| `tests/fixtures/workflow/blackboard.py` | `components/blackboard.py` | 示例内存轨迹 |
| `tests/fixtures/workflow/gate.py` | `components/gate.py` | 示例 evidence 验证 |

在复制项目根目录运行普通布局示例：

```bash
python3 -E -s -B -m package \
  --core components/core.py --cli components/cli.py \
  --blackboard components/blackboard.py --gate components/gate.py \
  --entrypoint invoke -- --mode auto
```

示例 auto 返回 0，报告为 done 并有交付/跟进；省略 `-- --mode auto` 使用默认 observe，仅记录 trigger/assess；auto 后追加 `--worker-exit 5` 返回 1，报告 blocked 且无交付/跟进。

证据方法：`CopiedDistributionTests.test_copied_package_runs_workflow_with_its_own_project_boundary` 与 `test_copied_package_supports_spaces_and_unicode_in_component_paths`；定向复跑 `python3 -m unittest discover -s tests -p test_distribution_copy.py`。

四个 workflow 文件是本轨测试 fixture，使用简化授权、固定标识和内存状态；此清单不包含真实兄弟轨模块的依赖或安装步骤。`preflight guard.py` 仅用于测试导入隔离，无需用于示例闭环；当前无安装器或发布产物。

### 引导与组件齐备状态索引

以下证据来自 `tests/test_distribution_copy.py`，均在项目内 `.distribution-bootstrap-*` 目录以真实子进程执行，忽略 PYTHONPATH/用户 site。

| 复制目录状态 | 输入 | 退出及报告 | 执行证据 |
| --- | --- | --- | --- |
| 只有三个 package 文件 | `--help` | 0，帮助列出四角色及 entrypoint；stderr 为空 | 无组件也能查看入口用法 |
| 同上 | 无参数 | 2，精确列出必填参数；stdout 为空 | 无 traceback |
| 四角色组件均缺失 | 完整组件参数与 auto | 2，精确报告 core 文件缺失；stdout 为空 | 与缺参诊断区分，无 traceback |
| 逐步补齐，尚缺 cli、blackboard 或 gate | 原 auto 命令 | 2，精确报告对应缺失角色；stdout 为空 | core 导入标记始终不存在，无 traceback |
| 四组件全齐 | 原 auto 命令 | 0，done、完整八阶段、成功 evidence、单份交付与 owner 跟进 | 真实 worker 完成，core 导入标记产生 |

前两行对应 `test_copied_package_help_and_missing_arguments_without_components`；其余行对应 `test_copied_package_reports_missing_component_file_with_complete_options`。定向复跑命令同上，全量复跑为 `python3 -m unittest discover -s tests`。

补文件期间 package 不重新复制，auto 命令与 cwd 均不变；每次重试启动新进程，验证的是配置补齐后的启动恢复，未验证持久化任务续跑。导入标记只附加在复制的 core 中，源 fixture 未改动；复制目录保留，fixture 固定标识与简化授权的限制仍适用。

### 复制包诊断与执行边界索引

以下仅索引现有断言，不新增错误协议。测试文件为 `tests/test_distribution_copy.py`。

| 场景 | 退出码与输出 | 已核验的执行边界 |
| --- | --- | --- |
| 缺必填入口参数 | 2；stdout 空，stderr 列出必填参数 | 无组件也能诊断 |
| 缺组件文件 | 2；stdout 空，stderr 精确报告缺失角色 | 部分齐备时 core 导入标记不存在 |
| 非法 entrypoint 名称、越界组件路径 | 2；stdout 空，stderr 为精确配置诊断，无 traceback | guard 未导入；合法配置对照会触发 guard |
| entrypoint 属性缺失或不可调用 | 2；stdout 空，stderr 为不可调用诊断，无 traceback | 组件路径已通过预检，CLI 调用标记不存在 |
| 组件非法模式或 `--` 后未知参数 | 2；stdout 空，stderr 为组件解析诊断，无 traceback | argv 已转交组件，工作流阶段标记不存在 |
| worker exit=5 未通过验收 | 1；stdout 为 blocked JSON，stderr 空 | evidence 保留，轨迹止于 verify，无交付/跟进 |
| guard 导入抛出 RuntimeError（观察对照） | 1；stderr 含原 RuntimeError | 说明发生了组件代码执行，不是 blocked 验收报告 |

前两类对应引导状态索引中的两个方法，其余场景由普通及中文空格布局的两个冒烟方法复用覆盖。正例为默认 observe 仅评估、显式 auto 完整交付；因此不能只凭退出码区分故障阶段，也不能把空 stdout 的配置拒绝计作 blocked 任务。该索引不代表真实兄弟轨的错误分类或持久化恢复策略。

### 子进程运行前提与证据范围

- 本轮测试使用 Python 3.12.3。从当前项目根目录执行上述 unittest 命令；此版本是已验证环境记录，未进行多版本或跨系统验证。
- 复制包常规子进程通过测试解释器的 `sys.executable` 启动，参数为 `-E -s -B -m package`，不依赖 PATH 中另一个 Python；fixture worker 也使用同一解释器的 `sys.executable -c`，外层启动选项不会自动成为 worker 参数。
- 常规子进程 `cwd` 显式设为复制项目根目录，使 `-m package` 能找到复制包；入口根据自身 `__file__` 确定项目边界，组件相对路径基于该边界解析。worker 未指定独立 cwd，沿用调用时的 cwd。
- worker 观察代码仅加入复制 core 的建票包装器，由真实 worker 用相对路径写入 `worker-runtime.json` 并追加 `worker-starts.log`；原退出码与标准输出保持不变，验收仍使用真实 evidence，源 fixture 未改动。
- 测试需要当前项目可创建目录/文件并允许启动本地 Python 子进程；中文与空格布局已覆盖。启动器与 worker 的超时参数各为 10 秒，stdout/stderr 由 subprocess 捕获；这些用例未验证超时回收策略。
- 新建的复制目录与观察文件均保留在当前项目内，`-B` 用于复制入口进程；本轮没有安装依赖、下载组件或发布产物。这里记录既有测试运行条件，不增加入口参数或模块接口。

### cwd 边界证据索引

以下仅索引 `tests/test_distribution_copy.py` 中 `assert_copied_workflow` 的既有正反例，普通及中文空格布局均复用，不新增规范或断言。

| 执行边界与代码定位 | 正例或有效对照 | 拒绝或隔离证据 |
| --- | --- | --- |
| 组件路径锚定：`mode_cases`、`shadow_control` | 切换到 `运行 子目录` 后，原相对路径的 observe/auto 仍使用复制根目录组件；显式加子目录前缀可逐角色触发 guard | cwd 内同名 guard 不影响正常调用；guard 对照退出 1、stdout 空，stderr 含对应 RuntimeError |
| 缺件预检：`cwd_only_role` | 组件只在 cwd 存在时，显式带子目录前缀可触发对应 guard | 省略前缀退出 2、stdout 空、精确角色缺件诊断且无 traceback；其余角色的有效导入 guard 也未执行，证明全部路径预检先于导入，不回退 cwd |
| worker 运行位置：`mode_cases`、`worker_exit=5` | 根目录与子目录的 auto 均由 worker 写回实际 cwd 与同一 sys.executable；组件收到的参数也逐项核对 | 初次 observe 后无观察文件；失败执行前覆写待执行标记，必须写回 JSON，避免旧成功观察结果误通过 |
| 验证与交付：`mode_cases`、`worker_exit=5` | worker 成功时 done、完整阶段轨迹、交付和跟进均通过核验 | worker 退出 5 时入口退出 1、stderr 空、blocked JSON 保留命令/退出码/输出证据，轨迹与阶段标记止于 verify，无交付/跟进 |
| 失败后只评估：`observed_after_failure` | 两种 cwd 的失败 auto 均使 worker 启动记录新增一行，证明观察有效 | 保留 worker-exit=5 再显式 observe，退出 0、stderr 空、参数转交正确，轨迹与阶段标记止于 assess，任务/检查/交付/跟进为空；旧运行 JSON 与启动记录逐字节不变，排除相同 JSON 被新 worker 重写造成的误通过 |
| 纠错再执行：`retried_after_observe` | 同一复制包依次失败 auto→observe→将原 auto 命令的 worker-exit 从 5 改为 0；两种 cwd 均退出 0、stderr 空、done，完整轨迹止于 followup，且交付/跟进正确 | 启动记录恰新增一行，待执行运行标记被真实 cwd/解释器 JSON 覆盖；新验收命令区别于失败命令，evidence 精确为新命令/exit=0/worker 输出，不复用旧 blocked 结果；每次调用仍是新进程 |
| 非当前 cwd 观察隔离：`inactive_observations` | 两个 cwd 均已有真实成功 worker 的运行 JSON 与启动记录；当前 cwd 的失败及纠错 auto 各新增一行启动记录 | 序列开始前快照另一 cwd 的两个观察文件，在失败 auto、observe、纠错 auto 后分别核验逐字节不变；根目录与子目录互换验证，不将历史记录更新误计为当前执行 |

切换 cwd 的启动方式为 `-E -s -B -c`：先在复制根目录导入 `package.__main__.main`，再 chdir 后调用；未验证从任意目录直接执行 `-m package` 的包发现能力。上述证据仍使用固定标识的内存 fixture，不代表真实兄弟轨集成、持久化续跑或唯一尝试标识。

### 失败、只评估与纠错重跑的复现入口

在当前项目根目录运行，只选择普通与中文空格布局的两个冒烟方法；各方法内部同时覆盖根目录与 `运行 子目录`：

```bash
python3 -m unittest discover -s tests -p test_distribution_copy.py \
  -k runs_workflow -k supports_spaces_and_unicode -v
```

通过时输出 `Ran 2 tests` 与 `OK`；workflow JSON 在测试内捕获并断言，不逐条打印。`assert_copied_workflow` 中每种 cwd 的末段顺序如下，参数均位于入口的 `--` 之后：

| 顺序与定位 | 组件参数 | 入口结果与阶段 | 本步 worker 启动记录增量 | 交付/跟进 |
| --- | --- | --- | --- | --- |
| 1：`worker_exit=5` | `--mode auto --worker-exit 5` | 1、blocked、止于 verify；evidence 保留 exit=5 | +1 行 | 均为空 |
| 2：`observed_after_failure` | `--mode observe --worker-exit 5` | 0、would-accept、止于 assess；任务与检查为空 | 0；旧运行 JSON 也逐字节不变 | 均为空 |
| 3：`retried_after_observe` | `--mode auto --worker-exit 0` | 0、done、完整八阶段至 followup；新命令 evidence 为 exit=0 | +1 行；待执行标记被实际 cwd/解释器 JSON 覆盖 | 单份交付与 owner 跟进 |

复制目录以 `.distribution-copy-` 开头并保留，中文空格布局的前缀为 `.distribution-copy-墨斗 空格-`。各 worker cwd 下的 `worker-starts.log` 记录启动，`worker-runtime.json` 记录实际运行位置与解释器；复制组件目录中的 `cli-argv.json` 与 `workflow-started.txt` 分别观察参数与阶段。运行 JSON、参数和阶段标记会被后续调用覆盖，每步变化由断言即时核验；方法内还有较早的成功 auto 对照，启动总行数不能当作上述序列的步数。

每次入口调用均启动新进程，步骤 3 只修正原 auto 命令的 worker-exit 后重跑；固定 taskId/dispatchId 与内存 fixture 不提供原票持久化续跑或唯一尝试标识。此入口复用既有正反例，不新增协议或断言。

