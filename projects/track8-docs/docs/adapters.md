# Agent 接入指南

从[快速开始](quickstart.md)了解任务卡与闭环；常见授权和恢复问题见[自动化流程 FAQ](automation-faq.md)。

所有适配器共用 `.agent/spec.md` 和项目级任务/事件状态；适配器只负责把规范接入 agent 的项目指令入口，不改变授权、分派或验收规则。先将规范文件放到 `.agent/spec.md`，再在 agent 已支持的项目指令文件中加入对应引用。

| Agent | 项目入口示例 | 引用内容 |
|---|---|---|
| Claude Code | `CLAUDE.md` | `@.agent/spec.md` |
| Codex | `AGENTS.md` | `Read and follow .agent/spec.md.` |
| Pi | 项目指令文件 | `Read and follow .agent/spec.md.` |
| Cursor | 项目指令文件 | `Read and follow .agent/spec.md.` |

Claude Code 入口文件最小示例：

```markdown
# Project instructions

@.agent/spec.md
```

其他 agent 的项目入口使用同一条规范引用：

```markdown
Read and follow .agent/spec.md.
```

## 接入交接

接入后确认 `.agent/spec.md` 文件存在，且 agent 的项目入口能读取该路径；引用路径以仓库根目录为基准，不依赖 agent 启动时的当前工作目录。先用 `observe` 检查触发和授权评估记录。自动执行仍由项目配置的授权规则决定，不由适配器引用开启。文档交付前运行统一校验：

若目标文件缺失或 agent 无法读取，暂停分派，修正引用路径或恢复 `.agent/spec.md` 后重新运行校验并复核 observe 记录；不要继续使用不完整的接入。

```sh
python3 docs/verify_all.py
```

适配器指南的单项校验可确认四种 agent 和两种引用模板：

```sh
python3 docs/verify_adapters.py
```
