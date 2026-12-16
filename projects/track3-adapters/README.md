# Coding agent 适配层

本目录为 Codex/Pi、Claude Code、Cursor 提供同源入口模板和 Python 标准库安装工具。入口说明覆盖常驻 Router、默认 observe、预授权 auto，以及触发→授权→建票→分派→执行→验证→交付→跟进流程。授权示例是说明性文字，运行时配置 schema 由共享规范和 CLI 定义。

## 本地使用

在本目录执行以下命令；示例目标位于项目内 `.test-runs/`，安装不会启动 agent 或执行目标项目任务。实际使用时将目标参数替换为获授权的项目目录。

```sh
python3 -B template_sync.py --check
python3 -B install.py .test-runs/example-project --dry-run
python3 -B install.py .test-runs/example-project
python3 -B -m unittest discover -s tests
```

无人值守调用方应检查每一步退出码，失败即停止后续步骤。dry-run 只预览，不构成授权，也不自动进入 auto 模式。默认 observe 只记录 would-accept；切换 auto 需要人预先写明触发来源、目录和验收命令等授权规则，由运行时评估后才建票分派。

## 安装产物与合并

| 源模板 | 目标项目文件 |
| --- | --- |
| `templates/AGENTS.md` | `AGENTS.md` |
| `templates/CLAUDE.md` | `CLAUDE.md` |
| `templates/cursor-rules.md` | `.cursor/rules/agent.mdc` |
| `templates/README-片段.md` | `README.md` |

新文件写入完整模板，Cursor 规则加上 `alwaysApply: true`。已有 UTF-8 文件只追加规范引用及首读/登记说明，不替换原文，保留原字节及换行；已有文件不会自动加入整段自动化指导正文。已含完整规范路径 token 时保持 unchanged。重复安装不重复追加。

每个新模板均要求先读 `.agent/spec.md`、记录版本和原始字节 SHA-256，并通过共享 CLI 登记；登记缺失或不匹配必须拒绝执行。AUTOMATION.md 未提供登记字段、命令和哈希输入规范，本模板仅声明应遵循共享 CLI；若目标环境没有该接口，应停止并上报，禁止自行发明登记格式。授权示例区分 observe、受限 auto 可逆本地编辑/测试，以及发布、部署、删除、外发、权限变更等需明确授权的不可逆操作。

Cursor 新建规则及首次追加引用时还说明规范路径以项目根目录为基准，并附 `[共享规范](../../.agent/spec.md)` 链接；该链接从 `.cursor/rules/agent.mdc` 所在目录指向项目根目录的规范。已有完整引用的文件保持 unchanged，安装器不追补链接或改写本地规则。

安装和预览均先检查源模板同源性，再预检全部入口路径和内容，拒绝模板漂移、非法编码、目录冲突及入口路径中的符号链接。预检失败不写目标；实际写入阶段若发生磁盘错误，可能已有部分产物，不保证事务回滚。错误诊断标明失败的相对路径，调用方应停止交付并检查已写产物。

若失败发生在打开文件之前，排除故障后可重复安装：完整入口保持 unchanged，其余入口继续创建或合并。若失败发生在写入或关闭期间，文件可能为空、被截断或含不完整 UTF-8；须先审查并修复受影响文件。安装器只检查完整引用是否存在，不能证明此前写入的整段模板完整，dry-run 和重试也不能替代完整性审查；不要把退出码 0 作为磁盘故障后自动修复完成的依据。

| 故障后的文件状态 | 已验证的恢复行为 |
| --- | --- |
| 打开失败，文件未变 | 重试跳过已完成入口，继续创建或合并剩余入口 |
| 部分写入含不完整 UTF-8 | 重试在预检阶段退出 1，不继续写入其他入口 |
| 文件被截断但 UTF-8 合法且已有规范引用 | 重试仍可能显示 unchanged；须审查完整模板，不能据此交付 |
| 完整写入后关闭报错 | 本轮退出 1 并停止后续入口；审查确认完整后重试可继续 |

上述情形由 `tests/test_install.py` 的打开、部分写入、截断引用及关闭故障回归覆盖；关闭错误并不保证文件完整，表中最后一行仅对应完整写入的测试情形。

## 模板维护与退出码

运行 `python3 -B install.py <目标目录> --check-updates` 可只读比较已部署入口与当前模板，输出 `current/different/missing: 相对路径`；全一致退出 0，存在差异或缺失退出 1，参数错误退出 2。该模式与 `--dry-run` 互斥，沿用源模板和目标路径预检。different 也可能来自合法本地定制，并不证明版本过旧；检查不会覆盖文件，升级须保留本地规则后自行审查合并。这不是共享运行时的安装后 check。

修改 `automation_guidance.py` 的指导正文或 `template_sync.py` 的公共介绍后，运行 `python3 -B template_sync.py --write`，再执行检查和测试。`--write` 重建本轨维护的源模板，会覆盖模板自定义内容；目标项目应使用安装器合并。源模板检查与目标安装均不自动修复源模板。

| 命令 | 0 | 1 | 2 |
| --- | --- | --- | --- |
| `template_sync.py --check` | 同源一致 | 漂移/缺失或文件错误 | 参数错误 |
| `template_sync.py --write` | 同步完成或无需更改 | 文件错误 | 参数错误 |
| `install.py`（含 `--dry-run`） | 安装/预览完成 | 预检或读写错误 | 参数错误 |

两个 CLI 均拒绝参数缩写。安装输出为 `create/merge/unchanged: 相对路径`，检查发现漂移输出 `drift: 模板名`；错误诊断写入 stderr。测试临时项目保留在项目内 `.test-runs/`。

## 当前交付边界

当前安装器仅部署入口文件，尚不安装 `.agent/spec.md`、共享 CLI，也不执行安装后共享 `check`；安装成功仅表示入口部署成功。共享文件来源路径与 check 参数待上级明确（见 `PROGRESS.md` 的契约疑问），目标项目补齐规范正文和运行时自检后才能作为完整无人值守流程入口。Router、授权评估、任务卡、黑板及 Watchdog 的运行实现归属其他轨，本适配层不定义其私有接口。
