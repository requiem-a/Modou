# PROGRESS — track8-docs

S1-READY

- 主智能体验收通过（2026-12-21）：按 SPEC.md:1-3 核对快速开始、八阶段速查、Claude Code/Codex/Pi/Cursor 接入、FAQ、observe 任务卡及统一验证入口；定向 10 tests 通过（unittest 6.117s，墙钟 6.361s），READY 前唯一一次全量 291 tests 通过且无 loader errors（完整入口墙钟 9.504s）。证据见 coordinator/TRACK8-S1-EVIDENCE.json；本轮未改文档/代码或测试。
- 2026-12-20 stage=commit：主体交付完成，状态 READY；交付摘要及本轮验收证据见文末，等待主会话验收。

- 2026-12-17 新开轨（jarvis 并发扩容），待首轮推进。
- 2026-12-17 完成快速开始首步：新增 observe 任务卡示例、自动化闭环说明及正反例校验；`python3 -m unittest discover -s tests`（3 tests）和 `python3 -m json.tool docs/examples/observe-task.json` 均通过。下一步：基于契约补适配器接入指南，并确保示例命令可复核。
- 2026-12-17 完成适配器接入指南首步：列出 Claude Code/Codex/Pi/Cursor 的规范引用方式，新增标准库校验脚本及正反例；`python3 -m unittest discover -s tests`（6 tests）和 `python3 docs/verify_adapters.py` 均通过。下一步：补充自动化流程 FAQ，优先覆盖授权模式与验证失败重试。
- 2026-12-17 完成自动化 FAQ 首步：说明 observe/auto 授权、不可逆操作真人批准、验证重试升级及暂停恢复，配套校验脚本和反例；`python3 -m unittest discover -s tests`（8 tests）和 `python3 docs/verify_faq.py` 均通过。下一步：深化 FAQ 的跟进路由与任务尝试号边界示例。
- 2026-12-17 深化 FAQ：补充跟进消息直达原 worker、done 同时匹配 taskId/dispatchId 并拒绝过期尝试，校验脚本覆盖这些约束；`python3 -m unittest discover -s tests`（10 tests）和 `python3 docs/verify_faq.py` 均通过。下一步：为示例命令增加统一本地验证入口，便于一次检查文档交付物。
- 2026-12-17 增加统一验证入口 `docs/verify_all.py`，串行检查任务卡 JSON、适配器指南、自动化 FAQ 和单元测试，并更新快速开始命令；调整过时的命令断言后，`python3 -m unittest discover -s tests`（12 tests）及 `python3 docs/verify_all.py` 全部通过。下一步：校验所有文档中展示的 shell 命令均被统一入口覆盖。
- 2026-12-17 统一入口现扫描文档 shell 代码块并拒绝未纳入验证的命令，同时校验 sh/shell/bash 块闭合及命令语法；新增未覆盖命令、参数/管道/分号、语法错误和未闭合块的反例测试。`python3 -m unittest discover -s tests`（16 tests）及 `python3 docs/verify_all.py` 均通过。下一步：补入口校验对空/忽略注释行及相对目录执行的边界覆盖。
- 2026-12-17 补齐命令校验边界：空行和整行/行尾注释可忽略；统一入口支持仅校验模式，验证从 docs 子目录启动仍解析项目根目录，未知参数明确报错。`python3 -m unittest discover -s tests`（19 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖代码块语言标签/嵌套 fence 边界，防止文档命令绕过扫描。
- 2026-12-17 扩展文档代码围栏校验：支持反引号/波浪线围栏及长围栏闭合，拒绝未知语言、嵌套围栏和未闭合块；新增相应正反例。`python3 -m unittest discover -s tests`（21 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查验证脚本可执行结果失败时是否清楚显示失败输出与命令标签。
- 2026-12-17 统一验证入口失败时会输出检查标签、可复制命令，并分开展示 stdout/stderr；增加模拟失败结果的测试。`python3 -m unittest discover -s tests`（22 tests）及 `python3 docs/verify_all.py` 均通过。下一步：为入口增加子进程启动异常（如解释器/命令不可启动）的清晰错误报告与测试。
- 2026-12-17 统一验证入口现捕获子进程启动类 `OSError`，输出失败检查、命令和启动错误并返回 127；新增模拟 `FileNotFoundError` 的反例。`python3 -m unittest discover -s tests`（23 tests）及 `python3 docs/verify_all.py` 均通过。下一步：为各检查命令校验失败码传播与成功检查停止/继续行为补边界测试。
- 2026-12-17 为 `run_checks` 增加失败退出码原样传播、遇失败即停止后续检查、全成功时完整继续的测试；`python3 -m unittest discover -s tests`（25 tests）及 `python3 docs/verify_all.py` 均通过。下一步：校验失败时输出内容截断/空输出边界，保持故障摘要可读。
- 2026-12-17 失败输出现每个流保留尾部最多 4000 字符，并报告省略数量；空 stdout/stderr 不打印空段。补充截断与空输出边界测试；首次测试暴露预期省略数计算错误并已修正。`python3 -m unittest discover -s tests`（27 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖多字节 Unicode 和恰好达到截断上限时的输出边界。
- 2026-12-17 验证错误输出边界：恰好 4000 个字符不截断，超限 Unicode 按字符数计省略且保留尾部；`python3 -m unittest discover -s tests`（29 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查各指南校验器对缺失/空文档和读取错误的诊断是否一致。
- 2026-12-17 统一适配器/FAQ 入口通过共享 `read_nonempty_text` 处理缺失、空白、非法 UTF-8；两者均输出一致的 `FAIL` 诊断和失败码，统一入口也检查文档/helper 文件是否存在。集成时发现脚本直跑的 sibling import 路径差异并修正。`python3 -m unittest discover -s tests`（33 tests）及 `python3 docs/verify_all.py` 均通过。下一步：补统一入口缺失核心文档/验证辅助文件时的明确报错测试。
- 2026-12-17 统一入口 `main` 现捕获资源和文档校验错误并给出单行 `FAIL: documentation validation`；新增缺失核心文档/辅助文件的两组诊断测试。`python3 -m unittest discover -s tests`（34 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖文档树扫描遇到不可读 Markdown 时的具体路径诊断。
- 2026-12-17 文档树扫描现将读取失败包装为带项目相对路径的校验错误；模拟 adapters.md 不可读，确认入口返回失败并包含路径。`python3 -m unittest discover -s tests`（35 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确保文档树中的空白 Markdown 也被统一入口拒绝并报告路径。
- 2026-12-17 文档树扫描现拒绝空白 Markdown 并在诊断中标出相对路径；补充入口反例测试。`python3 -m unittest discover -s tests`（36 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查项目指南是否链接到新增统一验证入口和 FAQ，补齐文档间导航。
- 2026-12-17 补齐快速开始、Agent 接入和自动化 FAQ 之间的导航；统一入口现解析并验证文档内相对链接，拒绝断链与越出项目目录的路径。`python3 -m unittest discover -s tests`（38 tests）及 `python3 docs/verify_all.py` 均通过。下一步：增加导航目标完整性检查，确保三份指南互相可达且快速开始链接统一验证命令。
- 2026-12-17 统一入口增加导航完整性校验：快速开始需链接接入指南、FAQ 和统一验证入口，接入指南与 FAQ 互链并可返回快速开始；补缺失导航反例。`python3 -m unittest discover -s tests`（39 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖导航链接带查询/片段以及 URL 编码路径的规范化边界。
- 2026-12-17 补导航规范化边界测试：带 query/fragment 且路径对点号做 URL 编码的目标仍可解析并满足导航完整性。`python3 -m unittest discover -s tests`（40 tests）及 `python3 docs/verify_all.py` 均通过。下一步：补导航校验对缺失或不可读必需文档的路径诊断覆盖。
- 2026-12-17 导航校验读取必需指南失败时现统一给出项目相对路径和原因；补缺失文件与非法 UTF-8 的反例。`python3 -m unittest discover -s tests`（41 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查统一验证入口对导航校验异常的最终 CLI 诊断及退出码。
- 2026-12-17 覆盖统一入口的导航失败诊断：导航校验抛出错误时 `main` 返回 1、stderr 包含文档路径与原因且不输出成功信息。`python3 -m unittest discover -s tests`（42 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认 `__main__` 命令行包装器会把导航校验失败传播为进程退出码 1。
- 2026-12-17 通过实际运行脚本的 `__main__` 路径验证导航不完整会输出路径诊断并以退出码 1 结束；增加缺少统一验证链接的命令行反例。`python3 -m unittest discover -s tests`（43 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖命令行校验模式 `--validate-only` 下导航失败的相同诊断与退出码。
- 2026-12-17 覆盖真实 `--validate-only` 命令行路径：导航不完整时输出同一相对路径诊断并以退出码 1 结束。`python3 -m unittest discover -s tests`（44 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认 `--validate-only` 在导航有效时只执行静态校验并跳过子进程检查。
- 2026-12-17 验证静态校验成功时 `main(validate_only=True)` 返回 0、仅输出静态校验通过信息且不调用子进程检查。`python3 -m unittest discover -s tests`（45 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认真实 `--validate-only` 命令行成功路径的输出和退出码。
- 2026-12-17 加强真实 `--validate-only` 子目录启动测试，断言成功输出仅含静态校验通过行、stderr 为空且退出码为 0。`python3 -m unittest discover -s tests`（45 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖默认命令行成功路径的全部检查顺序与最终退出码。
- 2026-12-17 增加默认 `__main__` 成功路径测试，验证入口静态校验后依次执行四项检查、输出标签顺序正确且退出码为 0。`python3 -m unittest discover -s tests`（46 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖默认命令行在各检查失败时的进程退出码传播。
- 2026-12-17 覆盖默认命令行四项检查逐项失败：失败标签和 stdout/stderr 被报告，后续检查停止，子进程退出码 7 原样传播。`python3 -m unittest discover -s tests`（47 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖默认命令行遇到子进程启动错误时的退出码 127 和诊断。
- 2026-12-17 默认命令行遇到首个检查启动错误时现有回归覆盖：报告检查标签、命令和启动错误，输出静态校验通过信息并以 127 结束。`python3 -m unittest discover -s tests`（48 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖后续检查启动错误时保留前序通过项并停止执行。
- 2026-12-17 覆盖中途检查（FAQ）启动失败：保留静态校验和前序两项 PASS，报告失败标签与启动原因，停止后续检查并返回 127。`python3 -m unittest discover -s tests`（49 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖最后一项测试检查启动失败时此前检查通过信息完整保留。
- 2026-12-17 覆盖最后一项单元测试检查启动失败：此前所有 PASS 完整保留，错误标签及启动原因写入 stderr，入口停止并返回 127。`python3 -m unittest discover -s tests`（50 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查统一入口运行器对负退出码和大于 255 的退出码传播边界。
- 2026-12-17 为检查运行器补充异常返回码边界：负值和大于 255 的模拟状态均原样返回，且失败后不启动后续检查。`python3 -m unittest discover -s tests`（51 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认 CLI `SystemExit` 层保留运行器传回的异常状态值。
- 2026-12-17 覆盖 CLI `SystemExit` 层对运行器异常状态的透传：负值与 255 以上模拟值均作为异常 code 保留，并报告对应检查失败。`python3 -m unittest discover -s tests`（52 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证 `SystemExit` 状态经真实操作系统进程边界转换后的可观察行为。
- 2026-12-17 在 POSIX 环境以子进程验证 `SystemExit` 的操作系统状态转换：-9 和 300 分别可观察为模 256 后的进程退出码，失败诊断仍输出。`python3 -m unittest discover -s tests`（53 tests）及 `python3 docs/verify_all.py` 均通过。下一步：审视统一入口启动失败和验证失败两条交付路径的诊断是否一致且无误报成功。
- 2026-12-17 补充失败路径无误报成功断言：静态验证失败时 stdout 为空，子进程检查失败时失败项不会同时标记 PASS。`python3 -m unittest discover -s tests`（53 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查验证失败诊断中的命令标签与退出码是否都能从 CLI 输出复核。
- 2026-12-17 统一入口的失败诊断现显式包含命令启动失败的 127 或检查返回码；CLI 反例确认标签、退出码、启动原因及无误报 PASS。`python3 -m unittest discover -s tests`（53 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认负值和超 255 的检查状态也在诊断文本中原样显示。
- 2026-12-17 验证负值和超 255 检查状态在 CLI 诊断中原样显示为退出码字段，同时由 `SystemExit` 保留状态值。`python3 -m unittest discover -s tests`（53 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认长 stdout/stderr 截断时失败标签、命令和退出码仍完整可见。
- 2026-12-17 扩展长输出边界覆盖：stdout/stderr 分别截断时仍保留失败标签、命令、退出码及各自尾部；修正 stderr 省略字符数的测试预期。`python3 -m unittest discover -s tests`（53 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证默认 CLI 路径在长失败输出下也保留摘要字段。
- 2026-12-18 增加默认 CLI 长输出失败路径测试，确认标签、精确命令、退出码和两个 4000 字符尾部完整，摘要截断计数准确。`python3 -m unittest discover -s tests`（54 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查子进程输出包含非法 UTF-8 时的诊断与退出行为。
- 2026-12-18 真实子进程复现非法 UTF-8 输出导致解码异常；运行器改为 UTF-8 解码并替换非法字节，失败诊断可读且保留原退出码，成功检查继续执行。正反例覆盖双流非法字节及 0/7 退出码；`python3 -m unittest discover -s tests`（55 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖有效中文与非法字节混合输出，确认中文诊断完整保留。
- 2026-12-18 增加双流混合中文和非法 UTF-8 字节的子进程测试，确认替换字符不破坏前后中文内容且失败退出码保留。`python3 -m unittest discover -s tests`（56 tests）及 `python3 docs/verify_all.py` 均通过。下一步：补充验证指南的标准输出/标准错误语义说明与示例。
- 2026-12-18 FAQ 新增统一验证入口结果说明，记录 PASS 输出流、失败诊断字段、启动失败码及两路输出截断规则，并增加文档约束测试。`python3 -m unittest discover -s tests`（57 tests）及 `python3 docs/verify_all.py` 均通过。下一步：为 FAQ 增加一段成功/失败输出示例并以测试锁定关键格式。
- 2026-12-18 FAQ 增加统一验证入口的完整成功清单及 FAQ 检查失败输出示例；文档校验器和单元测试锁定 PASS 顺序、失败标签/命令/退出码与输出流格式。`python3 -m unittest discover -s tests`（58 tests）和 `python3 docs/verify_all.py` 均通过。下一步：把 FAQ 失败示例与统一入口的真实失败诊断格式建立回归对应。
- 2026-12-18 为 FAQ 失败示例增加运行器集成回归：模拟 FAQ 检查实际失败，核对动态解释器命令、标签、退出码及 stdout 格式，并将示例命令改为解释器路径占位；`python3 -m unittest discover -s tests`（59 tests）和 `python3 docs/verify_all.py` 均通过。下一步：覆盖 FAQ 失败时 stdout 与 stderr 同时有内容的示例诊断。
- 2026-12-18 FAQ 失败示例现展示 stdout 与 stderr 均有内容的真实诊断形态；回归测试核对两路内容分开显示及既有 PASS/失败格式。`python3 -m unittest discover -s tests`（59 tests）和 `python3 docs/verify_all.py` 均通过。下一步：覆盖 FAQ 失败诊断中空 stdout、非空 stderr 的情况。
- 2026-12-18 补充 FAQ 失败诊断空 stdout/非空 stderr 边界回归，确认空流不输出且 stderr 仍保留；`python3 -m unittest discover -s tests`（59 tests）和 `python3 docs/verify_all.py` 均通过。下一步：覆盖两路输出均为空时只显示检查标签、命令和退出码。
- 2026-12-18 FAQ 失败示例的回归集成增加双路均空分支，确认诊断仅保留失败标签、命令与退出码，不打印空流段。`python3 -m unittest discover -s tests`（59 tests）和 `python3 docs/verify_all.py` 均通过。下一步：核对 FAQ 所述统一入口成功、检查失败和启动失败三类路径都由对应回归覆盖。
- 2026-12-18 为 FAQ 检查项新增启动失败集成回归，验证标签、动态命令、退出码 127、启动原因及此前 PASS 顺序；成功、检查失败、启动失败三类路径均有覆盖。`python3 -m unittest discover -s tests`（60 tests）和 `python3 docs/verify_all.py` 均通过。下一步：将启动失败的 127 语义加入 FAQ 静态校验器必备项。
- 2026-12-18 FAQ 静态校验器将启动失败退出码 127 列为必备说明，并增加删除该说明即失败的反例测试；`python3 -m unittest discover -s tests`（61 tests）和 `python3 docs/verify_all.py` 均通过。下一步：确保 FAQ 说明启动失败诊断会保留具体启动错误原因。
- 2026-12-18 FAQ 新增启动失败原因说明，静态校验器要求包含 `startup error` 与底层原因，并补缺失说明反例；`python3 -m unittest discover -s tests`（62 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证启动错误消息含中文字符时诊断仍完整可读。
- 2026-12-18 新增 FAQ 启动失败中文原因回归，确认 `startup error` 诊断保留中文路径/原因文本且退出码仍为 127；`python3 -m unittest discover -s tests`（63 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查多行启动异常消息是否会干扰诊断字段边界。
- 2026-12-18 启动异常的 CR/LF 现转义为单行 `\r`/`\n` 字段；新增多行异常测试验证标签、命令、退出码边界稳定，并在 FAQ/校验器强制记录该语义与反例。`python3 -m unittest discover -s tests`（65 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查异常消息含终端控制字符时诊断输出是否安全可读。
- 2026-12-18 启动异常诊断现转义 ESC、BEL、NEL 等终端控制字符为可见 `\xNN`，CR/LF 保持 `\r`/`\n`；加入控制字符正例回归和 FAQ 必备说明/反例。`python3 -m unittest discover -s tests`（67 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 Unicode 行分隔符 U+2028/U+2029 是否也应视作多行异常边界。
- 2026-12-18 启动异常安全转义现覆盖 Unicode 行/段分隔符 U+2028/U+2029，编码为可见 `\u2028`/`\u2029`；FAQ 校验必备语义并有删除说明反例。`python3 -m unittest discover -s tests`（68 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查孤立代理码点是否会影响启动诊断写入 UTF-8 标准错误流。
- 2026-12-18 启动异常转义现覆盖 Unicode 孤立代理码点（Cs），避免其进入 UTF-8 诊断流时报编码错误；增加 helper/诊断输出与 FAQ 必备语义/反例测试。`python3 -m unittest discover -s tests`（69 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认安全转义不会改写 emoji 等普通非 BMP 文本。
- 2026-12-18 控制字符转义回归加入 emoji 正例，确认安全格式化保留普通非 BMP 文本；`python3 -m unittest discover -s tests`（69 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证重复处理已转义的启动错误文本不会二次改变内容。
- 2026-12-18 增加转义幂等边界回归，覆盖空串、可见反斜杠转义、Windows 路径、Unicode 分隔符/孤立代理和 emoji；重复格式化保持输入不变。`python3 -m unittest discover -s tests`（70 tests）及 `python3 docs/verify_all.py` 均通过。下一步：通过严格 UTF-8 标准错误流验证孤立代理的启动诊断可实际写出。
- 2026-12-18 通过 `errors=strict` 的 UTF-8 stderr 流端到端验证孤立代理启动错误已安全转义并可解码，退出码保持 127。`python3 -m unittest discover -s tests`（71 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 stderr 写入失败时 CLI 的诊断/退出行为边界。
- 2026-12-18 增加 stderr 写入抛出 `OSError` 的启动诊断边界测试，确认报告流不可写时错误向调用方传播且不会伪报成功。`python3 -m unittest discover -s tests`（72 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证普通检查失败的诊断写入遇到同类 stderr 故障时也不会吞错。
- 2026-12-18 增加普通检查非零退出时 stderr 写入故障回归，确认诊断 `OSError` 向调用方传播且运行器只调用一次。`python3 -m unittest discover -s tests`（73 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查失败输出正文写入（标签成功、捕获输出阶段失败）的异常边界。
- 2026-12-18 增加失败检查 stdout 捕获正文写入 stderr 失败的边界测试，确认异常传播，并验证标签已写后不会吞掉输出错误。`python3 -m unittest discover -s tests`（74 tests）及 `python3 docs/verify_all.py` 均通过。下一步：对称验证 stderr 捕获正文写入失败的行为。
- 2026-12-18 补齐 stderr 捕获正文写入故障的对称回归，确认写入异常传播、运行器只执行一次。`python3 -m unittest discover -s tests`（75 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查诊断流的部分写入（短写返回值）是否会静默截断错误信息。
- 2026-12-18 修复诊断输出对短写返回值的处理：新增 `write_all` 循环补足写入，遇到零进展则抛出 `OSError`；短写完整性与零写入反例均通过。`python3 -m unittest discover -s tests`（77 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖诊断流返回非法写入长度（None、负数或超剩余长度）的拒绝行为。
- 2026-12-18 增加诊断流非法写入长度反例，确认 `None`、负数和大于剩余文本长度的返回值都会触发 `OSError`，不会静默截断或越界推进。`python3 -m unittest discover -s tests`（78 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认布尔值不会被误当成有效整数写入长度。
- 2026-12-18 `write_all` 现仅接受精确 `int` 写入计数，新增 `True` 反例，避免 Python 中布尔子类语义被误认作一次字符短写。`python3 -m unittest discover -s tests`（78 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认 Unicode 诊断文本在逐字符短写重试后保持完整。
- 2026-12-18 将短写回归扩为逐字符写入，并覆盖中文、emoji 及 stdout/stderr 两路诊断，确认 Unicode 内容逐字保留。`python3 -m unittest discover -s tests`（78 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证截断后的 Unicode 诊断在短写重试下仍保留尾部和省略计数。
- 2026-12-18 Unicode 截断回归现通过逐字符短写流检查，确认省略字符计数与中文尾部在反复写入后仍完整。`python3 -m unittest discover -s tests`（78 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证超长 emoji 输出截断按 Unicode 码点计数且不会拆开字符。
- 2026-12-18 将超长诊断尾部改为 emoji，确认截断计数按 Python Unicode 字符数计算、保留完整非 BMP 码点且短写重试不产生代理残片。`python3 -m unittest discover -s tests`（78 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证刚好达到输出上限的 emoji 诊断不会被截断。
- 2026-12-18 精确达到输出上限的 emoji 诊断现经逐字符短写流验证，确认不产生省略标记且全部码点保留。`python3 -m unittest discover -s tests`（78 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认超限截断后尾部首字符也位于完整 Unicode 码点边界。
- 2026-12-18 确认超限 emoji 尾部从完整码点开始后，将统一短写写入器用于 stdout 的 PASS 行，避免成功诊断也被短写静默截断；新增逐字符 stdout 正例。`python3 -m unittest discover -s tests`（79 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证 stdout 写入器对非法写入计数也按相同规则失败。
- 2026-12-18 为 stdout PASS 行补齐非法写入长度反例（None、布尔、零、负数、超长），确认统一写入器拒绝并停止后续检查。`python3 -m unittest discover -s tests`（80 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 stdout 写入抛出 `OSError` 时也不会继续执行余下检查。
- 2026-12-18 增加 stdout PASS 行写入抛出 `OSError` 的回归，确认异常传播且后续检查不运行。`python3 -m unittest discover -s tests`（81 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 stderr 失败诊断的短写在补写过程中出错时不会继续写正文或返回状态码。
- 2026-12-18 增加 stderr 诊断先短写再抛错的测试，确认错误传播、正文写入及退出状态返回均被中止，检查运行器只调用一次。`python3 -m unittest discover -s tests`（82 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 stdout PASS 行短写后再失败时同样停止检查且不返回成功状态。
- 2026-12-18 增加 stdout PASS 行短写后再抛 `OSError` 的回归，确认异常传播且第二项检查不会运行。`python3 -m unittest discover -s tests`（83 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖启动失败诊断短写后 stderr 故障的同类边界。
- 2026-12-18 补充启动失败诊断短写后 stderr 再故障的回归，确认异常传播且不返回 127 或继续写后续字段。`python3 -m unittest discover -s tests`（84 tests）及 `python3 docs/verify_all.py` 均通过。下一步：验证启动失败诊断在正常短写重试时完整保留命令、原因与 127 状态。
- 2026-12-18 增加启动失败诊断正常短写回归，确认命令、中文/emoji 原因和 127 退出码全部保留。`python3 -m unittest discover -s tests`（85 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认启动错误含 CR/LF 转义时，经短写输出仍保持单行字段边界。
- 2026-12-18 增加启动错误含 CR/LF 时的逐字符短写回归，确认控制字符显示为可见转义且诊断仍恰为四行。`python3 -m unittest discover -s tests`（86 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认 Unicode 行/段分隔符在短写诊断中也保持单行字段边界。
- 2026-12-18 增加 U+2028/U+2029 启动原因短写回归，确认其转义后诊断仍恰为四行且命令、原因和 127 状态完整。`python3 -m unittest discover -s tests`（87 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认短写下代理码点启动原因可经严格 UTF-8 流完整输出。
- 2026-12-18 增加严格 UTF-8 流上的短写启动诊断测试，确认代理码点可见转义、emoji 保留且最终字节可严格解码。`python3 -m unittest discover -s tests`（88 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查多字节 Unicode 字符在编码层发生真实字节短写时仍能完整写出。
- 2026-12-18 增加真实字节层短写回归：原始流每次仅接收一字节，经 BufferedWriter/TextIOWrapper 输出的中文与 emoji 诊断完整且可严格 UTF-8 解码。`python3 -m unittest discover -s tests`（89 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查缓冲流 flush 失败时调用方能否观察到异常，避免误认诊断已送达。
- 2026-12-18 统一诊断写入完成后显式 flush，并增加缓冲 stderr flush 失败回归，确认错误传播且不会报告检查结果；`python3 -m unittest discover -s tests`（90 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖 stdout PASS 行 flush 失败，确认成功路径也不会把未送达的诊断视为完成。
- 2026-12-18 增加缓冲 stdout PASS 行 flush 失败回归，确认异常传播且后续检查不运行；`python3 -m unittest discover -s tests`（91 tests）及 `python3 docs/verify_all.py` 均通过。下一步：用真实 TextIOWrapper/字节缓冲确认 PASS 输出在检查器返回前已刷新至底层流。
- 2026-12-18 增加真实 TextIOWrapper/BytesIO 成功路径回归，确认所有 PASS 行在检查器返回前已到达底层字节流；`python3 -m unittest discover -s tests`（92 tests）及 `python3 docs/verify_all.py` 均通过。下一步：用真实 TextIOWrapper 底层写入故障确认 flush 的 OSError 能阻止成功返回及后续检查。
- 2026-12-18 增加真实 TextIOWrapper 底层 RawIO 写入失败回归，确认 flush 传播 OSError 并停止成功路径后续检查；`python3 -m unittest discover -s tests`（93 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖 stderr 诊断写入器面对真实底层字节流故障时的异常传播。
- 2026-12-18 增加真实 TextIOWrapper stderr 底层 RawIO 故障回归，确认启动诊断刷新时传播 OSError，避免返回启动失败码掩盖未送达诊断；`python3 -m unittest discover -s tests`（94 tests）及 `python3 docs/verify_all.py` 均通过。下一步：以真实缓冲流验证失败检查包含多段诊断时，在首段刷新故障后不会写出后续内容。
- 2026-12-18 增加真实 TextIOWrapper/BufferedWriter stderr 故障回归，失败诊断首段 flush 即传播底层 OSError，后续 stdout/stderr 段不再写入；`python3 -m unittest discover -s tests`（95 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 TextIOWrapper 关闭或失效后 flush 的异常类型和调用方行为是否保持清晰。
- 2026-12-18 增加已关闭 TextIOWrapper stdout 回归，确认成功检查后的写入显式传播 ValueError 且不会继续执行检查；`python3 -m unittest discover -s tests`（96 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖已关闭 stderr 在失败诊断写入时的异常传播，确认失败状态不会伪装为正常返回。
- 2026-12-18 增加已关闭 TextIOWrapper stderr 失败诊断回归，确认关闭流的 ValueError 向调用方传播且运行器仅执行一次；`python3 -m unittest discover -s tests`（97 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查零长度 write_all 内容时是否仍需刷新，以及这一边界是否参与现有调用路径。
- 2026-12-18 检查确认现有调用点均传入非空诊断；`write_all` 对空内容现直接返回，避免无诊断时刷新无关缓冲数据，并由单测锁定不写不刷；`python3 -m unittest discover -s tests`（98 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖无检查项时运行器不调用且不产生 PASS/FAIL 输出的空流程边界。
- 2026-12-18 增加无检查项流程测试，确认返回 0、不执行命令且 stdout/stderr 均无写入或刷新；`python3 -m unittest discover -s tests`（99 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖检查序列生成过程中抛错时不执行部分检查，确认失败边界不会被吞掉。
- 2026-12-18 增加检查列表构造异常回归，确认 RuntimeError 传播，且运行器、stdout/stderr 写入与刷新均未发生；`python3 -m unittest discover -s tests`（100 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖检查运行器抛出非启动类异常时的传播及后续检查停止行为。
- 2026-12-18 增加检查运行器抛出 RuntimeError 的回归，确认非启动类异常原样传播、只调用一次运行器且无 PASS/FAIL 诊断；`python3 -m unittest discover -s tests`（101 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖运行器返回对象缺少 returncode 时的契约错误传播，确认不伪造 PASS 或失败码。
- 2026-12-18 覆盖运行器结果缺少 `returncode` 时的异常传播，并修复 `None`/布尔/字符串/浮点退出码被误判为成功的问题：现在只接受精确整数退出码；`python3 -m unittest discover -s tests`（103 tests）及 `python3 docs/verify_all.py` 均通过。下一步：通过 CLI 主入口验证无效退出码不能产生成功状态或误导性 PASS。
- 2026-12-18 通过 `main()` 集成回归确认运行器返回 `None` 时 TypeError 向上传播，入口不会输出检查项 PASS 或失败码；`python3 -m unittest discover -s tests`（104 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认整数非零退出码经 `main()` 返回并保留原值，避免新增类型校验改变正常失败语义。
- 2026-12-18 复核并运行既有 CLI 回归 `test_cli_system_exit_preserves_unusual_runner_statuses`，确认新增退出码类型校验仍保留整数 `-9`/`300` 的精确 SystemExit 状态；全套 `python3 -m unittest discover -s tests`（104 tests）及 `python3 docs/verify_all.py` 均通过。下一步：用 runpy 实际入口覆盖无效 returncode，确认 TypeError 形成进程失败而非 SystemExit(0)。
- 2026-12-18 增加 runpy 实际 CLI 入口的无效 returncode 回归，确认 `None` 产生非零异常路径而非 `SystemExit(0)`，且没有检查项 PASS/FAIL 误报；`python3 -m unittest discover -s tests`（105 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖前置检查成功后后续运行器返回无效退出码时只保留已完成 PASS、不标记当前检查成功。
- 2026-12-18 增加 runpy CLI 后续检查无效退出码回归：第一项成功 PASS 保留，第二项无效结果抛错且不输出其 PASS/FAIL，后续检查不运行；`python3 -m unittest discover -s tests`（106 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查成功项之后发生启动异常时，既有 PASS 顺序、127 状态与无后续执行是否仍一致。
- 2026-12-18 复核确认既有 `test_default_cli_stops_after_later_check_startup_error` 与 `test_default_cli_last_check_startup_error_preserves_all_prior_passes` 已覆盖计划中的启动异常顺序、127 状态和停止行为，避免重复加测；`python3 -m unittest discover -s tests`（106 tests）及 `python3 docs/verify_all.py` 均通过。下一步：从进度中识别本轨尚未完成的非重复深化项。
- 2026-12-18 完成 CLI 无效退出码后续检查回归后，复核确认本轮计划的启动异常顺序/127/停止路径已有专测覆盖；全量 `python3 -m unittest discover -s tests`（106 tests）及 `python3 docs/verify_all.py` 均通过。下一步：暂停在退出码/诊断边界重复加测，按本轨 SPEC 盘点尚未完成的闭环文档或示例深化项。
- 2026-12-18 按 SPEC 盘点后在快速开始补充统一验证入口的成功码、首个失败码、启动失败 127 和 stderr 诊断语义，并用文档测试锁定；`python3 -m unittest discover -s tests`（106 tests）及 `python3 docs/verify_all.py` 均通过。下一步：复核 observe 任务卡示例中的授权、验收及后续交付说明是否足以支持闭环首次演练。
- 2026-12-18 快速开始补充交付路径、验收条件、evidence 回写及按 `taskId`/`dispatchId` 跟进的闭环说明，并加文档正例校验；`python3 -m unittest discover -s tests`（107 tests）和 `python3 docs/verify_all.py` 均通过。下一步：复核 observe 示例授权与验收字段是否无需改动即可用于首次演练。
- 2026-12-18 observe 示例验收项明确交付 `docs/quickstart.md` 并附统一验证成功 evidence；测试锁定 `observe`/`manual-review`/空审批者字段和验收内容，并覆盖缺少交付与验证信息的反例。`python3 -m unittest discover -s tests`（108 tests）和 `python3 docs/verify_all.py` 均通过。下一步：补充 observe 示例中空 `approved_by` 的含义说明与边界校验，避免误解为已批准执行。
- 2026-12-18 快速开始明确 observe 示例的空 `auth.approved_by` 表示没有真人批准，`manual-review` 是规则标识而非批准记录；新增文档与示例字段回归。`python3 -m unittest discover -s tests`（109 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查文档导航/统一验证入口是否覆盖新增说明，若覆盖完整则转向 SPEC 中未完成的接入指南深化项。
- 2026-12-18 确认新增授权说明由快速开始校验覆盖、导航和统一入口扫描全体文档；深化接入指南交接步骤，要求确认规范路径可读、先用 observe 检查评估记录，并声明适配器引用不授予 auto 权限；接入校验器与反例测试锁定该授权边界及统一校验命令。`python3 -m unittest discover -s tests`（110 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查适配器接入示例在路径缺失或错误时是否给出可恢复的具体处理步骤。
- 2026-12-18 接入指南补充规范路径缺失或不可读时暂停分派、修正路径/恢复规范并重校验的恢复步骤；校验器和反例覆盖缺失恢复指引。`python3 -m unittest discover -s tests`（111 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查快速开始与 FAQ 对 observe 失败后恢复流程是否一致且有可操作的重试边界。
- 2026-12-18 对齐快速开始与 FAQ 的失败恢复说明：快速开始现指明按状态机退回执行、每次重试保留新验证记录并在上限后升级，文档测试锁定三项边界。`python3 -m unittest discover -s tests`（112 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 FAQ 是否区分 observe 的评估记录与 auto 执行失败的重试流程，避免把 observe 误写成可重试执行。
- 2026-12-18 FAQ 明确修复/重试仅适用于已获授权并进入执行阶段的任务，observe 评估不创建任务且没有执行失败可重试；FAQ 校验和反例测试锁定该区分。`python3 -m unittest discover -s tests`（113 tests）及 `python3 docs/verify_all.py` 均通过。下一步：复核快速开始的 observe 与重试段落是否保持同一边界，若一致则转向 SPEC 其他未完成文档项。
- 2026-12-18 快速开始同步 FAQ 的重试边界，明确只有已授权且进入执行阶段的任务可重试，observe 评估不创建可重试任务；原有回归现同时锁定两种模式表述。`python3 -m unittest discover -s tests`（113 tests）及 `python3 docs/verify_all.py` 均通过。下一步：盘点本轨尚未覆盖的交付/跟进文档断言，优先补充非重复的闭环边界。
- 2026-12-18 快速开始交付/跟进正例校验抽出完整性断言，要求交付产物、验收 evidence、交付状态、主会话验收及当前尝试路由齐全；新增缺失交付状态反例。`python3 -m unittest discover -s tests`（114 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查文档是否说明 worker 交付后等待主会话验收的状态边界，避免把交付误记为最终完成。
- 2026-12-18 快速开始明确交付只是提交主会话验收，只有验收通过任务才算完成；交付完整性正例/反例同时防止提前标记完成。`python3 -m unittest discover -s tests`（115 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查验收未通过时如何把任务退回原 worker 并保留原交付证据，补齐交付后跟进闭环。
- 2026-12-18 快速开始补充验收拒绝路径：未满足条件和审查说明回到原任务/负责 worker，本次交付与验证 evidence 保留，修复后追加记录；测试正例/反例锁定回派与证据保留。`python3 -m unittest discover -s tests`（116 tests）及 `python3 docs/verify_all.py` 均通过。下一步：核对 FAQ 的交付后 followup 与快速开始的验收拒绝路径是否一致，并锁定关联原 task 的边界。
- 2026-12-18 FAQ 与快速开始对齐验收拒绝流程：问题回到关联原任务和负责 worker，旧交付/验证 evidence 保留且修复后追加；校验器和反例覆盖回派要求。`python3 -m unittest discover -s tests`（117 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查验收拒绝和交付后 followup 是否都明确保留原 task 关联并路由给负责 worker。
- 2026-12-18 快速开始与 FAQ 的验收拒绝和 followup 路由都显式关联原 `taskId` 并指向负责 worker；FAQ 校验器/反例及快速开始闭环断言同步更新。`python3 -m unittest discover -s tests`（117 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查当前 `dispatchId` 的尝试约束是否仅用于完成报告，避免跟进消息误受旧尝试拒绝规则影响。
- 2026-12-18 快速开始区分路由键：跟进仅按原任务 `taskId` 返回负责 worker，完成报告另校验当前 `dispatchId`，过期尝试的 `done` 被拒；新增错误地将 dispatchId 用于 followup 的反例。`python3 -m unittest discover -s tests`（118 tests）及 `python3 docs/verify_all.py` 均通过。下一步：继续盘点 SPEC 闭环文档中未有正反例约束的恢复/交付要点，避免重复覆盖已锁定的路由规则。
- 2026-12-18 FAQ 增加恢复边界约束：恢复必须提供非空交接 `note`，并跳过已完成阶段；校验器为两条规则设必需短语，反例测试分别拒绝缺少非空要求和从头重跑的说明。`python3 -m unittest discover -s tests`（119 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查暂停恢复流程对未完成阶段如何续跑及避免重复 side effect 是否有足够说明。
- 2026-12-18 FAQ 恢复说明补充只续跑状态标为未完成的阶段，并跳过已完成阶段的外部副作用以避免重复建票、分派或交付；校验器和反例覆盖副作用重放风险。调整措辞后 `python3 -m unittest discover -s tests`（119 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查恢复指引在持久化状态缺失/不一致时是否要求先核对状态再恢复，避免盲目重放。
- 2026-12-18 FAQ 补充恢复前状态核对：任务卡/黑板状态缺失或矛盾时暂停并核对事件记录，未确认前不重放建票、分派或交付；FAQ 校验器和反例覆盖暂停要求。`python3 -m unittest discover -s tests`（120 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查“最近有效阶段”判定是否需要在文档中说明冲突解决的权威依据；若契约未定义则将疑问记入进度，不自行扩展接口。
- 2026-12-18 复核文档现有恢复指引后，冲突时要求核对事件记录，但未定义任务卡与黑板冲突时哪项记录具有权威性或如何确定“最近有效阶段”；不擅自新增判定规则。待主会话裁决后再细化此处文档。此契约疑问不影响现有 FAQ 校验。下一步：继续检查 SPEC 范围内不依赖该未决契约的文档闭环项。
- 2026-12-18 FAQ 补充恢复 `note` 的最小交接内容：已完成阶段、待续阶段和未解决阻塞；FAQ 校验器和反例测试锁定这些恢复信息。`python3 -m unittest discover -s tests`（121 tests）及 `python3 docs/verify_all.py` 均通过。下一步：待主会话裁决“最近有效阶段”的权威依据；期间继续检查不依赖该裁决的文档完整性。
- 2026-12-18 接入指南明确 `.agent/spec.md` 引用以仓库根目录为基准、不依赖 agent 启动目录；适配器校验器及反例锁定稳定路径基准。`python3 -m unittest discover -s tests`（122 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查各 agent 入口示例是否都遵循该根目录相对路径，补充模板覆盖或修正遗漏。


- 2026-12-18 适配器校验器逐行确认 Claude Code、Codex、Pi、Cursor 的表格入口都引用仓库根目录下的 .agent/spec.md；新增单个 agent 行错误引用的反例。单元测试（123 tests）与 python3 docs/verify_all.py 均通过。下一步：核对四个入口的独立代码块是否与表格模板一致，并由校验器防止示例漂移。


- 2026-12-18 适配器校验器现逐行验证四种 agent 表格入口的规范引用，并确认独立入口代码块与表格模板一致；新增示例路径漂移反例。`python3 -m unittest discover -s tests`（124 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查 Pi/Cursor/Codex 共用模板是否在四行表格中均保持一致，避免某个入口被单独改写。


- 2026-12-18 接入指南回归测试现逐一破坏 Codex、Pi、Cursor 表格引用，确认共用模板三行各自必须保持仓库根目录规范路径；124 项单元测试及统一验证入口通过。下一步：继续检查接入表格中入口文件名和 agent 映射是否也被逐行校验，避免 agent 与入口文件错配。


- 2026-12-18 适配器表格校验器补充逐行 agent→项目入口文件映射检查（Claude Code/CLAUDE.md、Codex/AGENTS.md、Pi 与 Cursor/项目指令文件），并为 Codex 入口错配增加反例。`python3 -m unittest discover -s tests`（125 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认三个共用模板的表格引用内容与“其他 agent”代码块一致性已逐项覆盖，并补齐对应负例。

- 2026-12-18 为“其他 agent”独立入口代码块增加引用漂移负例，保持表格引用不变并确认校验器拒绝示例偏移；`python3 -m unittest discover -s tests`（126 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查适配器指南中各 agent 的最小入口示例是否都有独立校验覆盖。

- 2026-12-18 适配器校验器现要求 Claude Code 与其他 agent 的最小入口示例均为完整 Markdown 围栏代码块；新增共享示例缺少开围栏的负例。`python3 -m unittest discover -s tests`（127 tests）及 `python3 docs/verify_all.py` 均通过。下一步：为 Claude Code 最小示例补齐围栏损坏负例，锁定两类入口模板的边界行为。

- 2026-12-18 为 Claude Code 最小入口示例增加缺失开围栏的负例，验证围栏损坏会被拒绝；`python3 -m unittest discover -s tests`（128 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查两类示例对闭围栏缺失的拒绝行为，并补对应边界测试。

- 2026-12-18 为 Claude Code 与其他 agent 的入口示例分别增加缺失闭围栏的负例，确认两个代码块均要求完整闭合；`python3 -m unittest discover -s tests`（130 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查入口示例围栏语言标签是否固定为 markdown，并补充漂移负例。

- 2026-12-18 为 Claude Code 与其他 agent 两类入口示例增加围栏语言标签漂移负例，确认 `markdown` 标签要求被校验；`python3 -m unittest discover -s tests`（131 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查重复 agent 表格行是否会造成入口映射歧义，并补对应反例。

- 2026-12-18 适配器校验器要求四种 agent 在入口表中各自恰有一行，并新增带冲突入口文件的 Codex 重复行负例；python3 -m unittest discover -s tests（132 tests）及 python3 docs/verify_all.py 均通过。下一步：检查已知 agent 表格行的列数是否必须与三列表头一致，并补 malformed-row 反例。

- 2026-12-18 适配器校验器现要求已知 agent 表格行固定为三列，并新增缺失列的 Codex 反例；python3 -m unittest discover -s tests（133 tests）及 python3 docs/verify_all.py 均通过。下一步：为额外列的 malformed row 补充反例，确认列数上界同样受约束。

- 2026-12-18 为适配器表格增加额外列的 Codex malformed-row 负例；134 项单元测试与 python3 docs/verify_all.py 均通过，确认三列上界也受约束。下一步：校验表头列名和顺序与 agent、项目入口示例、引用内容映射一致，并补表头漂移反例。

- 2026-12-18 适配器指南校验器固定表头为 Agent、项目入口示例、引用内容并检查列顺序；新增表头名称和顺序漂移负例。python3 -m unittest discover -s tests（135 tests）及 python3 docs/verify_all.py 均通过。下一步：检查 agent 数据行是否都以完整的 Markdown 表格竖线边界包裹，并补边界格式反例。

- 2026-12-18 适配器指南校验器检查已知 agent 行保留两侧边界竖线，并新增缺少左、右边界的反例；136 项单元测试与 python3 docs/verify_all.py 均通过。下一步：校验表头下方的 Markdown 分隔行恰有三列且只含合法分隔符，补格式错误反例。

- 2026-12-18 适配器校验器验证表头下的分隔行具有三列合法横线分隔符，负例覆盖列数不足、非法字符及缺少左边界；137 项单元测试与 python3 docs/verify_all.py 均通过。下一步：检查三列分隔符的对齐冒号边界是否合法，补支持与拒绝的反例。

- 2026-12-18 分隔行校验现支持标准对齐冒号，拒绝单侧重复冒号等非法位置；新增合法混合对齐正例和重复冒号负例，138 项单元测试与 python3 docs/verify_all.py 均通过。下一步：单独覆盖每列至少三个连字符的下限，确认两字符分隔符被拒绝且三字符边界通过。

- 2026-12-18 增加分隔行连字符下限测试：每列三条及以上为正例，两条为负例；139 项单元测试及 python3 docs/verify_all.py 均通过。下一步：检查表格引用列是否要求与各 agent 的规范引用完全相等，避免带额外内容的错误值被子串校验放行。

- 2026-12-18 适配器校验器要求表格引用单元格与各 agent 规范引用完全相等，并补充保留正确引用但附加额外文本的 Codex 负例；140 项单元测试与 python3 docs/verify_all.py 均通过。下一步：补充项目入口单元格附加文本的精确匹配负例，覆盖入口与引用两列的一致性边界。

- 2026-12-18 为项目入口单元格增加附加文本负例，确认入口值精确匹配映射；141 项单元测试与 python3 docs/verify_all.py 均通过。下一步：检查入口和引用单元格的 Markdown 行内代码标记是否要求成对且单层，补格式漂移反例。

- 2026-12-18 适配器表格校验器现要求需代码化展示的入口和引用值使用单层成对行内代码标记；新增项目入口与引用双反引号负例，142 项单元测试和 python3 docs/verify_all.py 均通过。下一步：补单侧缺失行内代码标记的负例，确认开闭标记不匹配也会被拒绝。

- 2026-12-18 为项目入口与引用单元格补充单侧缺失反引号负例，确认开闭标记不成对时校验失败；143 项单元测试与 python3 docs/verify_all.py 均通过。下一步：为 Claude Code、Codex、Pi、Cursor 四种 agent 分别覆盖引用单元格精确映射漂移。

- 2026-12-18 为 Claude Code、Codex、Pi、Cursor 四行分别增加引用映射附加文本反例，确认每个 agent 的引用都独立精确校验；144 项单元测试与 python3 docs/verify_all.py 均通过。下一步：为四种 agent 的项目入口映射逐行补漂移负例，覆盖每个入口配置。

- 2026-12-18 为 Claude Code、Codex、Pi、Cursor 四行分别增加项目入口映射附加文本负例，确认每个入口配置均独立精确校验；145 项单元测试与 python3 docs/verify_all.py 均通过。下一步：覆盖四种 agent 的项目入口展示形式（文件名需代码标记、通用指令描述保持纯文本）格式漂移。

- 2026-12-18 为 Claude Code、Codex、Pi、Cursor 的入口单元格分别增加展示格式漂移负例，验证文件名必须使用单层代码标记而通用指令描述保持纯文本；146 项单元测试与 python3 docs/verify_all.py 均通过。下一步：逐行检查四种 agent 的引用代码标记格式，补齐引用列的格式反例覆盖。

- 2026-12-18 为 Claude Code、Codex、Pi、Cursor 四种 agent 分别增加引用值双反引号格式漂移负例，确认各行引用都必须为单层行内代码；147 项单元测试与 python3 docs/verify_all.py 均通过。下一步：逐行覆盖四种 agent 引用单元格单侧反引号缺失的格式错误。

- 2026-12-18 为四种 agent 的引用单元格分别覆盖开、闭反引号缺失负例，确认每行引用均要求成对单层标记；148 项单元测试与 python3 docs/verify_all.py 均通过。下一步：检查适配器指南的两类独立入口示例是否重复出现，避免重复模板产生歧义。

- 2026-12-18 适配器指南校验器要求 Claude Code 与共用入口模板各只出现一次，并为重复添加两类完整代码块补负例；149 项单元测试与 python3 docs/verify_all.py 均通过。下一步：检查示例重复时仅靠精确模板计数是否能拒绝同类但内容漂移的重复代码块，并补反例。

## 契约疑问

- 恢复时任务卡与黑板事件状态不一致，哪一方是权威来源？如何确定“最近有效阶段”，以避免恢复时重复执行外部副作用？

- 2026-12-18 为四种 agent 的入口与引用增加 NUL 控制字符注入负例，确认表格值中的 NUL 会被校验拒绝；`python3 -m unittest discover -s tests`（208 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖入口与引用值中的其他 C0 控制字符。
- 2026-12-18 适配器校验器新增 C0 控制字符门禁（保留 CR/LF/TAB 行格式兼容），补充四种 agent 入口与引用注入 `\x01/\x07/\x0e/\x1f` 的反例；`python3 -m unittest discover -s tests`（209 tests）及 `python3 docs/verify_all.py` 均通过。下一步：继续检查控制字符诊断在统一入口中的传播一致性。
- 2026-12-18 补充统一入口对适配器 C0 控制字符校验失败的传播测试，确认失败诊断、退出码 1 和后续检查停止；`python3 -m unittest discover -s tests`（210 tests）及 `python3 docs/verify_all.py` 均通过。下一步：继续覆盖统一入口对该诊断的真实子进程路径。
- 2026-12-19 强化真实子进程反例：从项目内临时副本运行统一入口，注入 C0 字符后确认 FAQ/测试检查未执行、报告包含安全诊断和退出码；`python3 -m unittest discover -s tests`（211 tests）通过。下一步：检查控制字符报告路径对 CR/LF/TAB 等保留字符的诊断边界。
- 2026-12-19 补控制字符诊断边界正例：启动错误含 TAB/CR/LF 时统一转义为单行可读文本；`python3 -m unittest discover -s tests`（212 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查同一诊断在异常消息包含 C1/Unicode 行分隔符时的单行输出覆盖。
- 2026-12-19 增加 C1 与 Unicode 行分隔符诊断边界测试，确认异常文本中的 U+0085/U+2028/U+2029 均转义且不拆分输出行；`python3 -m unittest discover -s tests`（213 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查启动异常中代理对（surrogate pair）的诊断是否稳定保留。
- 2026-12-19 覆盖异常消息中的 UTF-16 代理对：两码元被稳定转义，严格 UTF-8 诊断可正常输出；`python3 -m unittest discover -s tests`（214 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖异常消息在 UTF-8 编码失败边界下的真实子进程诊断结果。
- 2026-12-19 增加真实子进程严格 UTF-8 验证：注入代理对启动异常后进程返回 127，诊断保留转义文本且无编码异常；`python3 -m unittest discover -s tests`（215 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查终端诊断中的 Unicode 双向格式控制符是否会造成文本视觉误导。
- 2026-12-19 启动错误诊断现转义 Unicode 格式控制符，覆盖双向覆盖/隔离符及补充平面 tag 符；`python3 -m unittest discover -s tests`（216 tests）及 `python3 docs/verify_all.py` 均通过。下一步：确认双向控制符附近的自然 RTL 文本仍可读，且控制码不会影响诊断顺序。
- 2026-12-19 增加阿拉伯语诊断混合双向覆盖/结束符正例，确认自然 RTL 文本保留、格式码转义后顺序稳定；`python3 -m unittest discover -s tests`（217 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查错误文本中的双向括号配对标点在转义后仍可辨认。
- 2026-12-19 补充 RTL 诊断中的圆括号/方括号配对标点反例，确认转义双向控制符后正文标点仍保持完整可读；`python3 -m unittest discover -s tests`（218 tests）及 `python3 docs/verify_all.py` 均通过。下一步：补 Unicode 格式字符 BOM/软连字符的诊断转义覆盖。
- 2026-12-19 补 Unicode 格式字符边界：错误诊断中的 BOM 与软连字符现由既有格式字符转义门禁覆盖，确认输出无隐形码点；`python3 -m unittest discover -s tests`（219 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖其他常见零宽格式符并检查相邻可见字符保留。
- 2026-12-19 为零宽空格、连接符、联结符与词连接符补诊断测试，确认不可见字符被转义且相邻可见内容顺序保留；`python3 -m unittest discover -s tests`（220 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查格式字符转义的幂等性及已转义文本重入行为。
- 2026-12-19 覆盖多种 Unicode 格式字符的转义幂等性与已转义文本重入，原始格式码只转义一次且显式反斜杠序列保持稳定；`python3 -m unittest discover -s tests`（221 tests）及 `python3 docs/verify_all.py` 均通过。下一步：检查异常诊断中 NBSP/窄空格等非 ASCII 分隔符是否容易与普通空格混淆。
- 2026-12-19 启动异常诊断现转义非 ASCII Zs 分隔符，覆盖 NBSP、EN/THIN/NARROW 空格及全角空格，并确认普通 ASCII 空格保留；`python3 -m unittest discover -s tests`（222 tests）及 `python3 docs/verify_all.py` 均通过。下一步：覆盖其他 Unicode 空白类别（如行分隔符已覆盖项及水平空白）并核对单行诊断。
- 2026-12-19 stage=commit：`tests/test_verify_all.py` 新增 17 种未覆盖空白字符矩阵（VT/FF、C0 分隔符及其余 Unicode 空格），逐项验证启动诊断转义为单行、退出码 127 且停止后续检查；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（223 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过，临时目录限定项目内。下一步：核对静态文档校验错误的控制字符转义与启动错误诊断是否一致。
- 2026-12-19 stage=commit：静态文档校验失败诊断现复用统一字符转义；测试覆盖 CR/LF、TAB、ANSI ESC、双向控制、NBSP 和孤立代理码元，确认 UTF-8 错误流安全、stdout 无误报且验证失败时不启动后续检查；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（224 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：补静态校验异常在 message 属性缺失或字符串化失败时的诊断兜底。
- 2026-12-19 stage=commit：静态诊断现为异常字符串化失败、返回非法值或内容为空提供类型名兜底；覆盖默认/仅静态模式且确认后续校验与运行器均停止。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（225 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖诊断兜底的动态异常类型名含控制字符时的安全转义。
- 2026-12-19 stage=commit：异常消息不可用时的兜底类型名注入 ESC/换行，输出保持安全转义的单行诊断；默认及仅静态模式均验证后续校验停止。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（225 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖异常类型名含孤立代理码元时兜底诊断的严格 UTF-8 输出。
- 2026-12-19 stage=commit：使用自定义元类模拟含孤立代理码元的动态异常类型名，严格 UTF-8 stderr 下兜底诊断成功转义且无编码异常；默认/仅静态两模式均覆盖。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（225 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查兜底类型名本身为空或非字符串时的确定性处理。
- 2026-12-19 stage=commit：兜底类型名为空或非字符串时统一采用 `unknown exception`，并保留控制字符/代理码元类型名的安全转义；严格 UTF-8、默认/仅静态模式均通过。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（225 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查异常类型对象访问 `__name__` 抛错时是否仍能返回稳定兜底。
- 2026-12-19 stage=commit：模拟异常类型 `__name__` 属性访问抛错，确认静态失败诊断退回 `unknown exception` 且不泄漏内部异常；两种入口模式和严格 UTF-8 输出均通过。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（225 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查异常对象类型本身不是标准 class 时的兜底行为。
- 2026-12-19 stage=commit：静态错误字符串化失败且类型查找本身抛错时，诊断稳定退回 `unknown exception: message unavailable`，不打印 traceback、不进入后续校验；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（226 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查静态异常消息特别长时 CLI 诊断是否有长度上限。
- 2026-12-19 stage=commit：静态失败诊断复用 4000 字符尾部截断策略，长消息报告省略数量并保留尾部；新增恰好上限与超限测试。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（227 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖静态诊断 Unicode 多字节字符在截断上限附近的字符数边界。
- 2026-12-19 stage=commit：静态诊断新增 Unicode 多字节字符恰好上限/超限测试，按字符而非 UTF-8 字节截断，严格输出无代理残留并保留尾部；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（228 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖静态诊断截断消息中的控制字符转义后长度变化。
- 2026-12-19 stage=commit：增加控制字符转义扩展后截断的回归测试，原始消息恰好 4000 字符时按转义后 4003 字符计省略量并保留安全尾部；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（229 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查截断边界落在转义序列内部时是否会切断反斜杠编码。
- 2026-12-19 stage=commit：尾部截断现会跨过边界处的完整 `\\r/\\n/\\xHH/\\uHHHH/\\UHHHHHHHH` 序列，省略量按实际截去文本计算；五类格式均有边界测试。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（230 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查转义序列邻接、连续排列时截断点仍不会进入任何一段。
- 2026-12-19 stage=commit：补相邻转义序列边界测试，截断点位于第二个 `\\u` 或 `\\U` 内时一次跨过完整相邻序列并精确报告省略量；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（231 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：验证截断点恰好位于转义序列起点时会保留整个编码。
- 2026-12-20 stage=commit：验证五种转义序列起点恰好成为截断边界时均完整保留编码，尾部仍严格达到 4000 字符；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（232 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖序列末端恰好与截断边界相接的保留行为。
- 2026-12-20 stage=commit：验证 `\\r/\\n/\\x/\\u/\\U` 序列末端恰好在保留尾部起点之前时，整个序列计入省略区且尾部完整；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（233 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查截断器对非转义普通反斜杠文本的边界行为。
- 2026-12-20 stage=commit：捕获子进程输出截断改为保留普通反斜杠文本原样，仅静态诊断的已转义字符启用序列边界保护；新增 Windows 路径类反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（234 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查捕获输出中真实控制字符不会被误当作已转义序列。
- 2026-12-20 stage=commit：捕获输出仅按原文尾截断，普通 `C:\\new` 字面路径及截断边界处的真实 LF 保持不变；静态诊断分支继续保护生成的反斜杠转义；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（235 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖捕获输出中 ESC/NUL 等真实控制码的截断边界和内容保留。
- 2026-12-20 stage=commit：捕获输出截断边界新增真实 ESC/NUL 正例，确认控制码不被转义、不触发序列保护且严格 UTF-8 输出保持原始内容；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（236 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查捕获输出中 C1/Unicode 行分隔符是否同样保持原文。
- 2026-12-20 stage=commit：捕获输出截断边界新增 C1 NEL 与 Unicode 行/段分隔符正例，验证严格 UTF-8 下的原始内容及尾部截断保持不变；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（237 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查 captured output 行尾裁剪与真实分隔符相邻时的行为。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增 LF/NEL/Unicode 行与段分隔符的行尾裁剪矩阵，覆盖 stdout/stderr 恰好上限与超限情形，确认先裁剪末尾空白、保留内部真实分隔符并精确计数；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（238 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖捕获输出全部由空白分隔符组成时不显示空流段。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 补纯空白输出正反例，覆盖混合 Unicode 空白及超限空白、双流均空和单流有内容；空白流不显示段落或截断提示，零宽空格仍保留，失败码与停止行为稳定。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（239 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖捕获输出末尾空白紧邻 NUL/ESC 时的裁剪边界。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 补末尾空白紧邻 NUL/ESC 的裁剪测试，覆盖 stdout/stderr 恰好上限与超限情形；控制码及其前方空格均保留，末尾 Unicode 空白裁去且省略量准确。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（240 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对 FAQ 是否说明捕获输出末尾空白裁剪及空白流省略规则，并补文档校验。
- 2026-12-20 stage=commit：`docs/automation-faq.md` 明确捕获流先裁剪末尾空白再截断、纯空白流省略标题及截断提示；`docs/verify_faq.py` 加入两项必需说明，`tests/test_automation_faq.py` 覆盖完整文档正例和逐项删除反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（241 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：澄清 FAQ 中控制字符转义说明仅针对错误原因诊断，避免误读为捕获输出也会转义。
- 2026-12-20 stage=commit：FAQ 明确区分未经转义的捕获流与转义后的 verifier 自身错误原因；Unicode 行分隔符及代理码点说明也限定于错误原因，校验器和反例锁定该界限。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（241 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对 FAQ 示例是否与捕获流原文展示规则一致并补验证。
- 2026-12-20 stage=commit：FAQ 的失败 transcript 明示 stdout/stderr 捕获内容按原文保留；统一入口 transcript 测试注入 ESC/NUL 和 NEL，按原字符精确比对，FAQ 必需项校验也锁定注释。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（241 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：复核文档对内部空白保留、尾部空白裁剪和输出转义范围的整体表述是否一致。
- 2026-12-20 stage=commit：FAQ 现明确尾部裁剪不影响流内空白，捕获内容在裁剪/截断后按原样显示且不转义控制字符；入口自身的启动/校验错误原因仍明确转义。`docs/verify_faq.py` 和正反例测试锁定范围及措辞；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（241 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对 FAQ 中失败输出与成功 PASS 示例的标准输出/错误归属描述。
- 2026-12-20 stage=commit：FAQ 静态校验与正反例测试现锁定 PASS 写标准输出、失败摘要写标准错误；现有成功/失败 transcript 示例顺序检查保持通过。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（242 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：确认 transcript 示例的 stdout/stderr 正文与流归属说明相互一致并加入校验。
- 2026-12-20 stage=commit：新增 FAQ transcript 正反例测试，分别移除 stdout 的校验器诊断来源或 stderr 的外部错误来源即拒绝；现有统一入口回归用原始 ESC/NUL/NEL 捕获内容验证正文输出。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（243 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对成功 transcript 的每个 PASS 标签顺序与统一入口实际运行顺序一致并加端到端断言。
- 2026-12-20 stage=commit：FAQ 校验器现要求成功 transcript 与统一入口五项 PASS 清单完全同序；测试交换两项验证拒绝，端到端入口测试比较文档清单与真实 stdout。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（244 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对 FAQ 失败示例的退出码、stdout/stderr 段落顺序与真实失败路径一致并补端到端断言。
- 2026-12-20 stage=commit：FAQ 校验器新增失败 transcript 完整有序约束（FAIL、命令、退出码、stdout、stderr）；反例交换两流即失败，现有真实 runner 测试逐行比对实际失败输出。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（245 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：验证失败 transcript 缺少或重复流段时也会被拒绝。
- 2026-12-20 stage=commit：失败 transcript 校验现要求成功清单之后的引用行与五行失败示例完全相等，拒绝缺失、乱序及额外重复流段；新增重复 stdout 负例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（246 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查 FAQ 成功/失败 transcript 验证遇到额外 PASS 引用行时是否也拒绝。
- 2026-12-20 stage=commit：成功和失败 transcript 现分别与精确的五行清单分段比较；新增成功区未知 PASS 与失败区额外 PASS 反例，均被拒绝。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（247 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：确认 transcript 验证对列表前后无关引用文本只约束指定 block，不误伤相邻说明。
- 2026-12-20 stage=commit：transcript 校验改为按各自引导语后的连续引用块解析，不再把整篇 FAQ 的引用行混为一体；补相邻旁注、页尾引用正例，并继续拒绝块内额外 PASS/流段。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（248 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查 transcript 引导语缺失或重复时的明确失败诊断。
- 2026-12-20 stage=commit：成功/失败 transcript 引导语现在必须各出现且仅出现一次；缺失和重复均输出明确 introduction 诊断，四个边界反例及整套验证通过。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（249 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖 transcript 引导语后缺少引用内容或紧跟非引用文本的情况。
- 2026-12-20 stage=commit：transcript 解析现拒绝引导语后无引用、首行普通说明或引用块中途被非引用文本打断；新增三组缺失/中断反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（250 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查 transcript 引用行的缩进、尾随空白和 Markdown 引号格式边界。
- 2026-12-20 stage=commit：transcript Markdown 引用解析现接受合法 0–3 空格缩进和行尾空格，拒绝四空格、tab 缩进及 `>` 后缺少空格；正反例测试与统一验证入口通过。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（252 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖引用行尾空白中的 CRLF 换行与混合行结束符边界。
- 2026-12-20 stage=commit：FAQ transcript 正例新增纯 CRLF 与 CRLF/LF/CR 混合行结束符输入，验证解析器按行拆分并保持引用校验正确；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（253 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖 Unicode NEL、U+2028/U+2029 作为 transcript 行结束符时的解析行为。
- 2026-12-20 stage=commit：FAQ transcript 正例新增 NEL、U+2028、U+2029 独立及混合行结束符输入，确认 `splitlines` 路径一致保留示例校验；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（254 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：检查 transcript 行解析对空行与连续空白行分隔边界的处理。
- 2026-12-20 stage=commit：`tests/test_automation_faq.py` 新增成功/失败 transcript 空行边界矩阵，示例前后允许空行、空格/tab 空白行及连续空白行，块内插入同类分隔必须失败；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（255 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖 FAQ transcript 校验失败经统一入口返回失败码并停止后续检查的真实子进程路径。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增项目内临时副本真实 CLI 回归，成功 transcript 乱序时返回 1 且不执行后续测试，修复后复验返回 0 并执行真实 FAQ 验证测试；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：扩展真实 CLI 反例到失败示例 stdout/stderr 对调，验证同样阻断后续检查。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 扩展真实 CLI 矩阵，FAQ 失败示例 stdout/stderr 对调时返回 1、输出对应顺序诊断且后续测试未启动；恢复原文后入口及测试均执行成功。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：补真实 CLI 对 transcript 引导语缺失/重复的失败传播覆盖。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 增加成功/失败 transcript 引导语分别缺失、重复的四项真实 CLI 反例，逐项确认退出码 1、对应引导语诊断及后续测试未启动，恢复原文后完整通过；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：补真实 CLI 对失败 transcript 缺失或重复输出流段的阻断验证。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 增加失败示例 stdout/stderr 分别缺失、重复的四项真实 CLI 反例，确认退出码 1、对应缺失/顺序诊断及后续测试未启动；恢复原文后完整通过。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：验证 CRLF 与混合换行 FAQ 在真实 CLI 下完整通过。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 扩展真实 CLI 成功矩阵至 LF、CRLF、CRLF/LF/CR 混合换行，逐项确认退出码 0、完整五项 PASS 及空 stderr；后续真实测试写回 FAQ 原始字节，避免复用旧执行标记。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：验证换行格式变化后损坏的 FAQ 示例仍会被真实 CLI 拒绝。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增四项真实 CLI 反例，成功清单乱序和失败示例流段对调在 CRLF/混合换行下均返回 1、保留具体诊断且不启动后续测试；按原始字节写入避免平台换行转换。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：覆盖默认入口从 docs 子目录启动时对同一损坏示例的阻断行为。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增 docs 子目录启动默认入口的两项真实 CLI 反例，成功示例乱序和失败流段对调均返回 1、仅前三项检查通过且后续测试标记不存在；`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：验证从 docs 子目录启动时修复后的 FAQ 可完整交付验证结果。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 扩展真实 CLI 修复正例，从 docs 子目录运行默认入口返回 0、五项 PASS 同序且 stderr 为空；重置执行标记后由真实测试写回 FAQ 原始字节，确认后续测试执行。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（256 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对指南中从 docs 子目录运行入口的路径说明与已验证行为是否一致。
- 2026-12-20 stage=commit：`docs/quickstart.md` 明确根目录与 docs 子目录的入口写法，以及按脚本位置定位项目根目录；`tests/test_quickstart.py` 增加说明完整性校验及三项路径/定位漂移反例，与既有真实 CLI 验证配套。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（258 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：将调用路径说明校验接入统一入口静态模式，避免仅静态验证时漏检文档漂移。
- 2026-12-20 stage=commit：调用路径校验移入 `docs/verify_all.py` 并接入文档扫描，默认及仅静态模式均能拒绝快速开始路径漂移；`tests/test_quickstart.py` 复用生产校验器，`tests/test_verify_all.py` 验证退出码 1、路径诊断及运行器未启动，并修正导航反例以仅移除目标链接。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（259 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 和统一验证入口均通过。下一步：补调用路径漂移在真实 `--validate-only` 子进程中的失败传播验证。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增真实 `--validate-only` 修复回归，在项目内临时副本的 docs 子目录运行；调用路径说明错误时退出 1、stdout 为空且包含文档路径诊断，修复后退出 0 并仅输出静态通过行。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（260 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：补静态模式只做文档校验、不能替代完整验收的指南说明与校验。
- 2026-12-20 stage=commit：`docs/quickstart.md` 明确 `--validate-only` 的文档校验范围、不运行的检查及本例交付 evidence 应使用完整验证结果；`docs/verify_all.py` 锁定四项说明，`tests/test_quickstart.py` 增加完整文档正例和四项范围/验收误导反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（261 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：同步 FAQ 对仅静态模式输出和验收范围的说明与校验。
- 2026-12-20 stage=commit：`docs/automation-faq.md` 同步静态模式校验范围、单行成功输出、跳过的检查及完整验收/evidence 要求，并明确示例对应默认完整验证；`docs/verify_faq.py` 锁定六项说明，`tests/test_automation_faq.py` 增加完整文档正例和逐项删除反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（262 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：补 FAQ 验收范围说明缺失经默认入口传播的真实 CLI 反例。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增 FAQ 静态验收边界及完整 evidence 要求分别缺失的两项真实 CLI 反例，确认退出码 1、对应缺失条目诊断、仅前三项检查通过且后续测试未执行；恢复原文后的完整验证继续通过。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（262 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：汇总本段静态/完整验证的交付证据和已知限制，便于主会话验收。

## 静态/完整验证阶段交付摘要（2026-12-20，stage=commit）

- 产物：`docs/quickstart.md` 与 `docs/automation-faq.md` 对齐调用路径、静态范围和完整验收要求；`docs/verify_all.py`、`docs/verify_faq.py` 执行文档门禁，三个对应测试模块覆盖正反例。
- 闭环证据：真实 CLI 覆盖说明缺失、重复、示例乱序和不同换行；失败返回 1 并阻断后续测试，修复后按完整 PASS 清单执行，执行标记与当前 FAQ 原始字节一致。

| 验收命令（项目根目录） | expect_exit | 本轮实测 |
| --- | --- | --- |
| `TMPDIR="$PWD" python3 -m unittest discover -s tests` | 0 | 262 tests，OK |
| `TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` | 0 | 1 行 PASS，仅静态校验 |
| `TMPDIR="$PWD" python3 docs/verify_all.py` | 0 | 5 行 PASS，包含任务卡 JSON、指南校验器和单元测试 |

- 已知限制：文档门禁依赖固定短语和本轨引用块解析；静态通过不替代完整验收；本轮证据覆盖本轨文档工具链，跨轨 Router/Worker/Watchdog 集成验收由主会话负责，恢复权威来源仍见「契约疑问」。
- 下一步：核对本轨规范速查与自动化闭环阶段索引是否齐全，并确定最小补齐项。

## 规范速查进展

- 2026-12-20 stage=commit：新增 `docs/workflow-reference.md`，按触发→授权→建票→分派→执行→验证→交付→跟进索引核心约束与指南，快速开始增加入口；`docs/verify_all.py` 将速查列为必需资源并静态校验阶段顺序、唯一性及规则内容，`tests/test_verify_all.py` 补逐阶段缺失/漂移、乱序与重复反例并更新真实 CLI 副本。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（265 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：锁定快速开始与规范速查的导航关系，并补缺失导航反例。
- 2026-12-20 stage=commit：`docs/verify_all.py` 将快速开始与规范速查的双向链接纳入导航门禁；`tests/test_verify_all.py` 覆盖现有互链正例、分别缺少两个方向的反例及 URL 编码路径规范化。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（266 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补规范速查阶段规则漂移在真实 CLI 下失败并停止后续检查的验证。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增规范速查授权规则漂移的真实 CLI 回归，默认及仅静态模式均返回 1、stdout 为空且报告具体阶段，后续测试未启动；修复后完整五项检查通过，真实测试写回速查原始字节确认执行。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（267 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对规范速查对 off/auto 授权模式的覆盖，并补最小规则与反例。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 授权行补齐 off 仅处理明确指令、auto 经预设规则评估后执行及不可逆操作仍需真人批准；`docs/verify_all.py` 同步门禁，`tests/test_verify_all.py` 增加完整说明正例和四项模式/批准边界反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（268 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：核对建票速查对目标、验收条件和授权依据的字段映射，并补可校验说明。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 建票行明确目标 `title`、验收条件 `acceptance` 与授权依据 `auth.mode/rule_id/approved_by` 的字段映射；`docs/verify_all.py` 同步门禁，`tests/test_verify_all.py` 增加完整文档正例与五项字段错配反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（269 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补分派速查的 owner、parent 和依赖完成约束映射。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 分派行明确 owner 会话名、两级 parent 指向及 deps 全部 done 才可 claim，保留逐级分派与二级禁止再派生约束；`docs/verify_all.py` 同步文档门禁，`tests/test_verify_all.py` 增加完整说明正例和七项映射/层级/依赖反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（270 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补验证速查中 acceptance 谓词与 evidence 按 cmd 对应的字段说明及反例。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 验证行明确 acceptance 的 cmd/expect_exit/可选 expect_contains、evidence 的 cmd/exit/output_tail 及按 cmd 逐条对应，保留失败重试与超限升级；`docs/verify_all.py` 同步文档门禁，`tests/test_verify_all.py` 新增完整说明正例和八项字段/默认值/匹配/重试反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（271 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：核对 observe 任务卡示例的 acceptance 格式与冻结验收谓词约定是否一致。
- 2026-12-20 stage=commit：修复 `docs/examples/observe-task.json` 仍用自由文本 acceptance 的遗留问题，按冻结裁决改为 cmd/expect_exit/expect_contains 谓词；`docs/verify_all.py` 在完整模式校验本例谓词，静态范围保持一致；`tests/test_quickstart.py`、`tests/test_verify_all.py` 覆盖旧格式、空谓词、类型错误、可选字段及两模式边界。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（273 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补旧格式 acceptance 经真实 CLI 拒绝、修复后恢复通过的回归。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增旧格式 acceptance 的真实 CLI 拒绝/修复回归：完整模式返回 1、报告谓词路径且不执行后续测试；静态模式仍只输出单行通过；修复后五项检查通过，真实测试写回当前示例原始字节。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（274 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：同步快速开始的 cmd/expect_exit/expect_contains 说明，并明确 observe 不执行谓词命令。
- 2026-12-20 stage=commit：`docs/quickstart.md` 补验收谓词字段、默认退出码及可选输出子串说明，明确 observe 不执行谓词命令、统一入口仅校验其结构；`docs/verify_all.py` 静态门禁锁定六项说明，`tests/test_quickstart.py` 增加完整文档正例及六项字段/执行边界反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（275 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补 observe 示例谓词结构校验不执行卡内命令的调用边界测试。
- 2026-12-20 stage=commit：`tests/test_quickstart.py` 新增 observe 谓词不执行的调用边界测试：验收命令若运行会返回 71，但合法结构仍通过；空命令仍被拒绝，两路径均断言未启动子进程或 shell。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（276 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：以项目内探针文件验证真实 CLI 完整检查通过时也不执行卡内谓词命令。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增真实 CLI 不执行 observe 卡内命令的探针回归：五项检查通过、真实测试写回当前任务卡字节，谓词执行标记仍不存在；随后直接运行同一命令确实生成标记，验证探针有效。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（277 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对交付速查对验收失败交回原 worker、保留旧 evidence 并追加新记录的覆盖。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 交付行补齐验收失败关联原 taskId 并交回原 worker、保留旧 evidence 及修复后追加记录；`docs/verify_all.py` 同步文档门禁，`tests/test_verify_all.py` 增加完整说明正例与六项完成条件/路由/证据历史反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（278 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补跟进速查的 followup 留痕与过期 dispatchId 完成报告拒绝说明及反例。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 跟进行明确原 worker 路由、黑板 followup 留痕、done 同时匹配 taskId 与当前 dispatchId 及拒绝过期报告；`docs/verify_all.py` 同步文档门禁，`tests/test_verify_all.py` 新增完整说明正例与七项路由/事件/尝试号反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（279 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：核对执行速查对持久化恢复、跳过已完成阶段及状态冲突暂停的覆盖。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 执行行补齐从持久化状态续跑、跳过已完成阶段及外部副作用、状态缺失或冲突时暂停且确认前不重放；`docs/verify_all.py` 同步文档门禁，`tests/test_verify_all.py` 新增完整说明正例与七项执行/恢复边界反例，未指定尚待裁决的状态权威来源。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（280 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：汇总规范速查八阶段文档门禁、CLI 证据及跨轨验收限制。

## 规范速查阶段交付摘要（2026-12-20，stage=commit）

- 产物：`docs/workflow-reference.md`；文档门禁与导航校验位于 `docs/verify_all.py`，正反例和真实 CLI 回归位于 `tests/test_verify_all.py`。
- 覆盖：触发→授权→建票→分派→执行→验证→交付→跟进，共 8 阶段；阶段顺序、唯一性和规则内容均受校验，快速开始与速查互链受导航门禁约束。
- 验收证据：规则漂移时默认/静态 CLI 返回 1，后续测试未启动；修复后完整检查通过，执行标记包含当前文档字节。observe 谓词探针证实完整验证不执行卡内命令，直接运行同一探针可生成标记。

| 验收命令（项目根目录） | expect_exit | 本轮实测 |
| --- | --- | --- |
| `TMPDIR="$PWD" python3 -m unittest discover -s tests` | 0 | 280 tests，OK |
| `TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` | 0 | 1 行 PASS |
| `TMPDIR="$PWD" python3 docs/verify_all.py` | 0 | 5 行 PASS |

- 已知限制：门禁校验本轨文档与示例格式，不能替代 Router/Worker/Watchdog 的运行时约束及跨轨验收；静态模式不执行任务卡谓词校验或测试。恢复权威来源仍待「契约疑问」裁决，未擅自选择来源；阶段行采用固定文本比较，尚未覆盖完整 Markdown 表格语法。
- 下一步：补规范速查表头与三列分隔行校验，覆盖格式漂移正反例。

- 2026-12-20 stage=commit：`docs/verify_all.py` 新增规范速查表头名称/顺序与紧邻三列 Markdown 分隔行门禁，支持列对齐冒号及单元格空白；`tests/test_verify_all.py` 补格式正例及表头缺失/错序/列数错误、分隔符缺失/非法/不足三横线等反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（283 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：检查速查阶段行与表头的连续性，避免分散行被拼接成有效表格。
- 2026-12-20 stage=commit：`docs/verify_all.py` 保留阶段行位置并要求八行紧随分隔行连续出现，修复跨空行、说明或额外行拼接放行的问题；`tests/test_verify_all.py` 覆盖八阶段各三种中断的 24 项反例及表外说明正例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（285 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：检查速查阶段行缺失左右竖线或列数错误时的格式诊断。
- 2026-12-20 stage=commit：`docs/verify_all.py` 为速查阶段行新增边界竖线和三列格式诊断，错误包含文档路径与具体阶段；`tests/test_verify_all.py` 覆盖完整表格正例及八阶段分别缺少左/右竖线、缺列/多列的 32 项反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（286 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：检查表格末尾额外未登记阶段行是否会被忽略并误放行。
- 2026-12-20 stage=commit：修复速查八阶段之后紧接未知表格行被忽略的问题，`docs/verify_all.py` 现明确拒绝额外阶段；`tests/test_verify_all.py` 覆盖普通行、无空格竖线、缩进行三项反例及空行分隔的独立说明表正例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（288 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补表格末尾额外阶段在真实 CLI 中返回失败并阻断后续测试的回归。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 扩展规范速查真实 CLI 回归，表尾追加未登记阶段时默认/仅静态模式均返回 1、stdout 为空并报告具体文档诊断，后续测试标记不存在；恢复原文后五项检查通过，真实测试写回当前文档字节。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（288 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对触发速查对消息、issue、CI、定时、文件变化和规则匹配来源的覆盖。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 触发行补齐消息、issue、CI、定时、文件变化及规则匹配来源，明确先评估授权、不直接启动 worker；`docs/verify_all.py` 同步文档门禁，`tests/test_verify_all.py` 增加完整说明正例与六项来源缺失、两项授权绕过反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（289 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：核对交付速查对自动化来源标注及黑板留痕的覆盖。
- 2026-12-20 stage=commit：`docs/workflow-reference.md` 交付行补充交付物标明自动化来源、黑板记录 deliver 事件；`docs/verify_all.py` 同步文档门禁，`tests/test_verify_all.py` 在完整说明正例基础上新增来源省略、不写黑板、将 deliver 错换为 done 的三项反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（289 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：同步快速开始的自动化来源及 deliver 留痕说明，并接入文档校验。
- 2026-12-20 stage=commit：`docs/quickstart.md` 同步交付物标明自动化来源、黑板记录 deliver 事件的说明；`docs/verify_all.py` 将两项说明纳入默认/静态文档门禁，`tests/test_quickstart.py` 补完整文档正例与来源缺失、留痕缺失、事件误写为 done 的三项反例，验证路径及缺失项诊断。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（290 tests）、`TMPDIR="$PWD" python3 docs/verify_all.py --validate-only` 及统一验证入口均通过。下一步：补自动化来源或 deliver 说明缺失在真实 CLI 下的失败传播回归。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 扩展快速开始真实 CLI 回归，自动化来源或 deliver 说明分别缺失时，默认/仅静态模式均返回 1、stdout 为空且准确报告文档路径和缺失项；恢复原文后静态模式返回 0。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（290 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：核对 FAQ 对自动化交付来源和 deliver 留痕的一致说明与校验。
- 2026-12-20 stage=commit：`docs/automation-faq.md` 补交付物自动化来源与黑板 deliver 事件说明，与快速开始、规范速查对齐；`docs/verify_faq.py` 增加两项必需说明，`tests/test_automation_faq.py` 覆盖完整文档正例及来源缺失、留痕缺失、deliver 误写为 done 的三项反例。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（291 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：补 FAQ 自动化来源或 deliver 留痕说明缺失经默认 CLI 传播并阻断后续测试的回归。
- 2026-12-20 stage=commit：`tests/test_verify_all.py` 新增 FAQ 自动化来源、deliver 留痕说明分别缺失的两项真实 CLI 反例；默认入口均返回 1、输出对应缺失项且只有前三项检查通过，后续测试标记不存在；恢复原文后五项检查通过并核对真实测试写回的当前文档字节。`TMPDIR="$PWD" python3 -m unittest discover -s tests`（291 tests）及 `TMPDIR="$PWD" python3 docs/verify_all.py` 均通过。下一步：汇总自动化交付来源与留痕在三份指南中的校验证据及运行时验收限制。

## S1 交付摘要（2026-12-20，stage=commit，READY）

- 文档产物：`docs/quickstart.md`、`docs/workflow-reference.md`、`docs/adapters.md`、`docs/automation-faq.md` 及 `docs/examples/observe-task.json`；覆盖触发→授权→建票→分派→执行→验证→交付→跟进，适配 Claude Code/Codex/Pi/Cursor。
- 校验产物：`docs/verify_all.py` 为统一入口，结合 `docs/guide_io.py`、`docs/verify_adapters.py`、`docs/verify_faq.py` 校验资源、示例、命令、导航及指南；`tests/` 五个模块共 291 项测试，含正反例和真实 CLI 回归。

| 自动化交付说明 | 校验与证据 |
| --- | --- |
| 快速开始、规范速查均要求来源标注和黑板 `deliver` 留痕 | `docs/verify_all.py` 门禁；对应测试覆盖完整文档、来源缺失、留痕缺失及误写 `done`；真实 CLI 回归验证文档失效时默认/静态入口返回 1、阻断后续测试 |
| FAQ 与上述两份指南保持一致 | `docs/verify_faq.py` 门禁，`tests/test_automation_faq.py` 覆盖同类正反例；`tests/test_verify_all.py` 真实 CLI 回归验证两项说明分别缺失时默认入口返回 1、报告缺失项、仅前三项检查通过且测试标记不存在；修复后五项通过，标记字节等于当前文档 |

| 本轮验收谓词（项目根目录执行） | expect_exit | 实测 |
| --- | --- | --- |
| `TMPDIR="$PWD" PYTHONDONTWRITEBYTECODE=1 python3 docs/verify_all.py` | 0 | 5 行 PASS，包含执行 291 项单元测试；测试数经 unittest discovery 核对 |
| `TMPDIR="$PWD" PYTHONDONTWRITEBYTECODE=1 python3 docs/verify_all.py --validate-only` | 0 | 1 行 PASS，仅静态文档检查 |

- 已知限制：以上证据验证本轨文档与示例，不能证明实际交付物已标注来源或运行时已写入 `deliver`；Router/Worker/Watchdog 的行为与跨轨闭环由主会话集成验收。静态模式不运行 FAQ/适配器校验器、任务卡 JSON 校验或单元测试，不能替代完整验收；文档规则仍依赖固定短语和本轨 Markdown 解析范围。
- 未决契约：恢复时任务卡与黑板冲突的权威来源仍见「契约疑问」；未选择来源或修改共享契约。
- 下一步：等待主会话验收；本轨停止扩展功能和边界测试，后续仅按验收反馈修复。
