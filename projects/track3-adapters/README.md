# Coding agent 适配层

本目录为 Codex/Pi、Claude Code、Gemini CLI、GitHub Copilot、Cursor 提供同源入口模板和 Python 标准库安装工具。入口说明覆盖常驻 Router、默认 observe、预授权 auto，以及触发→授权→建票→分派→执行→验证→交付→跟进流程。授权示例是说明性文字，运行时配置 schema 由共享规范和 CLI 定义。

## 本地使用

在本目录执行以下命令；示例目标位于项目内 `.test-runs/`，安装不会启动 agent 或执行目标项目任务。实际使用时将目标参数替换为获授权的项目目录。

```sh
python3 -B template_sync.py --check
python3 -B install.py .test-runs/example-project --dry-run
python3 -B install.py .test-runs/example-project --install-runtime --dry-run
python3 -B install.py .test-runs/example-project --install-runtime
python3 -B .test-runs/example-project/.agent/tools/modou/agentspec.py check --json
python3 -B -m unittest discover -s tests
```

无人值守调用方应检查每一步退出码，失败即停止后续步骤。dry-run 只预览，不构成授权，也不自动进入 auto 模式。默认 observe 只记录 would-accept；切换 auto 需要人预先写明触发来源、目录和验收命令等授权规则，由运行时评估后才建票分派。

## 安装产物与合并

| 源模板 | 目标项目文件 |
| --- | --- |
| `templates/AGENTS.md` | `AGENTS.md` |
| `templates/CLAUDE.md` | `CLAUDE.md` |
| `templates/GEMINI.md` | `GEMINI.md` |
| `templates/copilot-instructions.md` | `.github/copilot-instructions.md` |
| `templates/cursor-rules.md` | `.cursor/rules/agent.mdc` |
| `templates/README-片段.md` | `README.md` |
| `templates/VERIFY.md` | `.agent/verify/VERIFY.md` |
| `templates/ROLE-MAP.md` | `.agent/ROLE-MAP.md` |
| `distribution/spec.md` | `.agent/spec.md` |
| `distribution/agentspec.py` | `.agent/tools/modou/agentspec.py` |

新文件写入完整模板，Cursor 规则加上 `alwaysApply: true`。已有 UTF-8 文件只追加规范引用及首读/登记说明，不替换原文，保留原字节及换行；已有文件不会自动加入整段自动化指导正文。已含完整规范路径 token 时保持 unchanged。重复安装不重复追加。

例如，`.agent/spec.md.bak`、`.agent/spec.md~` 和 `.agent/spec.md~~` 都不满足完整规范引用检查；原文只有这类备份路径时，安装仍保留原文并追加 `.agent/spec.md` 引用及首读/登记说明。

追加部分沿用原文件的换行：含 CRLF 时使用 CRLF，否则含 CR 时使用 CR，其余使用 LF（含空文件）。混合换行原文保持原样，追加部分按上述顺序选择一种；原文末尾已有 CR 或 LF 时直接追加引用，否则先补一个所选换行。

已有入口若与其他文件互为硬链接，追加内容会同时出现在所有别名中；安装器保留同一 inode，不拆分硬链接。`--dry-run` 和 `--check-updates` 不写入别名；合法本地合并后的入口仍可能报告 `different`，这不表示需要覆盖本地内容。

若两个受管入口互为硬链接且需要不同追加内容（例如 Cursor 专属规则），正常安装和 `--dry-run` 会在写入前拒绝；相同追加内容只写一次。`--check-updates` 只读比较，不判断追加冲突。

安装器也可将 [验证清单](templates/VERIFY.md) 部署到 `.agent/verify/VERIFY.md`，将 [角色映射表](templates/ROLE-MAP.md) 部署到 `.agent/ROLE-MAP.md`；两者是独立文件，已有内容不覆盖，差异只报告不自动合并。占位映射须由项目授权人员填写，不能作为已配置或可执行路由的证明。

若已有 VERIFY 或 ROLE-MAP 与需要合并的常规入口共用 inode，正常安装和 `--dry-run` 会报告硬链接冲突并保持文件不变；`--check-updates` 仍只读比较。

共享规范和 CLI 从 `distribution/` 真实源码副本安装。已有相同文件保持不变；若 `.agent/spec.md` 或 `.agent/tools/modou/agentspec.py` 已存在但字节不同，安装会在任何模板写入前拒绝并保留原文件，须先人工核对版本。`--dry-run` 预览分发动作；`--check-updates` 只读报告共享文件的 current/different/missing 状态。

每个新模板均要求先读 `.agent/spec.md`、记录版本和原始字节 SHA-256，并通过共享 CLI 登记；登记缺失或不匹配必须拒绝执行。AUTOMATION.md 未提供登记字段、命令和哈希输入规范，本模板仅声明应遵循共享 CLI；若目标环境没有该接口，应停止并上报，禁止自行发明登记格式。授权示例区分 observe、受限 auto 可逆本地编辑/测试，以及发布、部署、删除、外发、权限变更等需明确授权的不可逆操作。

Cursor 新建规则及首次追加引用时还说明规范路径以项目根目录为基准，并附 `[共享规范](../../.agent/spec.md)` 链接；该链接从 `.cursor/rules/agent.mdc` 所在目录指向项目根目录的规范。已有完整引用的文件保持 unchanged，安装器不追补链接或改写本地规则。

安装和预览均先检查源模板同源性，再预检全部入口路径和内容，拒绝模板漂移、非法编码、目录冲突及入口路径中的符号链接。直接指定的目标目录也不能是符号链接（包括悬空链接）；安装、预览及更新检查均拒绝。预检失败不写目标；实际写入阶段若发生磁盘错误，可能已有部分产物，不保证事务回滚。错误诊断标明失败的相对路径，调用方应停止交付并检查已写产物。

若失败发生在打开文件之前，排除故障后可重复安装：完整入口保持 unchanged，其余入口继续创建或合并。若失败发生在写入或关闭期间，文件可能为空、被截断或含不完整 UTF-8；须先审查并修复受影响文件。安装器只检查完整引用是否存在，不能证明此前写入的整段模板完整，dry-run 和重试也不能替代完整性审查；不要把退出码 0 作为磁盘故障后自动修复完成的依据。

安装结果在文件处理结束后输出并刷新。三种模式遇到输出写入、编码或刷新故障时，均退出 1 并在 stderr 报告“安装结果输出失败”；持续管道或缓冲故障也保持该退出码。stdout 可能为空、部分输出或已有完整动作清单，实际安装此时可能已完成全部入口写入，两种只读模式则保持目标原状。应先恢复输出通道，再运行 `python3 -B install.py <目标目录> --check-updates` 核对实际状态，保留本地定制后决定是否重试；缺少动作输出不代表入口未部署。

| 故障后的文件状态 | 已验证的恢复行为 |
| --- | --- |
| 打开失败，文件未变 | 重试跳过已完成入口，继续创建或合并剩余入口 |
| 部分写入含不完整 UTF-8 | 重试在预检阶段退出 1，不继续写入其他入口 |
| 文件被截断但 UTF-8 合法且已有规范引用 | 重试仍可能显示 unchanged；须审查完整模板，不能据此交付 |
| 完整写入后关闭报错 | 本轮退出 1 并停止后续入口；审查确认完整后重试可继续 |

上述情形由 `tests/test_install.py` 的打开、部分写入、截断引用及关闭故障回归覆盖；关闭错误并不保证文件完整，表中最后一行仅对应完整写入的测试情形。

## 模板维护与退出码

运行 `python3 -B install.py <目标目录> --check-updates` 可只读比较已部署入口与当前模板，输出 `current/different/missing: 相对路径`；全一致退出 0，存在差异或缺失退出 1，参数错误退出 2。该模式与 `--dry-run` 互斥，沿用源模板和目标路径预检。different 也可能来自合法本地定制，并不证明版本过旧；检查不会覆盖文件，升级须保留本地规则后自行审查合并。这不是共享运行时的安装后 check。

修改 `automation_guidance.py` 的指导正文或 `template_sync.py` 的公共介绍后，运行 `python3 -B template_sync.py --write`，再执行检查和测试。`--write` 重建本轨维护的源模板，会覆盖模板自定义内容；若源模板与备份互为硬链接，覆盖也会同步更新全部别名。目标项目应使用安装器合并。源模板检查与目标安装均不自动修复源模板。

两个不同的受管模板若意外互为硬链接，其规范内容互不相同；检查和同步会在写入前报出冲突，避免顺序写入相互覆盖并留下仍漂移的模板。

源模板预检时缺失的文件使用 `xb` 排他创建；若写入前出现同名文件或符号链接，`--write` 退出 1，不覆盖该路径或写入链接目标，也不输出成功动作，但此前已写出的模板仍会保留。遇到此类冲突，应停止并发写入，审查冲突路径及部分产物，再运行 `python3 -B template_sync.py --check` 只读核对。若冲突路径是内容漂移的普通文件，再次执行 `--write` 会覆盖它，须先确认其内容可以重建；已有符号链接仍会在预检阶段被拒绝，不能用自动重试代替审查。

同步结果在文件处理完成后输出。若输出编码无法表示中文模板名，CLI 退出 1 并在 stderr 报告“模板同步结果输出失败”，stdout 可能已有部分动作；`--check` 仍不写文件，`--write` 则可能已完成全部写入，不能根据缺少输出认定模板未写入。应将调用方输出编码配置为 UTF-8（例如设置 `PYTHONIOENCODING=utf-8`），再运行 `python3 -B template_sync.py --check` 核对；已与规范内容一致的模板在再次执行 `--write` 时保持字节、inode 和 mtime 不变。

结果输出包含缓冲刷新；下游管道关闭（EPIPE）或输出存储已满（ENOSPC）时，同样报告“模板同步结果输出失败”，持续故障下脚本进程仍以 1 退出。stdout 可能为空、只有部分动作或已有完整清单，清单完整也不代表输出已成功送达；已完成的模板写入会保留。调用方应检查进程退出码，修复管道或输出存储后先运行 `python3 -B template_sync.py --check` 核对，再决定是否重试写入或继续安装。

| 命令 | 0 | 1 | 2 |
| --- | --- | --- | --- |
| `template_sync.py --check` | 同源一致 | 漂移/缺失、文件或输出错误 | 参数错误 |
| `template_sync.py --write` | 同步完成或无需更改 | 文件或输出错误 | 参数错误 |
| `install.py`（含 `--dry-run`） | 安装/预览完成 | 预检、读写或输出错误 | 参数错误 |

两个 CLI 均拒绝参数缩写。安装输出为 `create/merge/unchanged: 相对路径`，检查发现漂移输出 `drift: 模板名`；错误诊断写入 stderr。测试临时项目保留在项目内 `.test-runs/`。

## 当前交付边界

默认安装只布置入口模板。完整安装使用 `--install-runtime`，在复制入口、共享规范和 CLI 后调用目标项目内的共享 CLI `init`，再运行 `check --json`；任一步失败都会以非零退出报告，禁止上层自动化继续派发。初始化创建 `.agent` 状态文件、任务和报告目录；dry-run 与更新检查不初始化、不写入。已存在且字节相同的共享文件可重复安装，重复初始化和检查保持通过。Router、授权评估、任务卡、黑板及 Watchdog 的运行实现归属共享 CLI，本适配层仅调用其既有 `init` / `check` 接口。
