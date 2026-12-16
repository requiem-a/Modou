# track3 — 各 Agent 适配层
先读 CONTRACT.md。你负责让规范在所有 agent 里开箱可用：
- 写 templates/：AGENTS.md（Codex/Pi 等）、CLAUDE.md（Claude Code）、
  .cursor/rules 模板、通用 README 片段；每个入口都引用 .agent/spec.md
  并写明会话命名与黑板登记要求，内容同源不漂移。
- 写 install.py：把模板+spec+CLI 装进目标项目，已有文件不覆盖只合并
  引用行，--dry-run 预览，装完跑 check 自检。
- unittest：临时项目安装、重复安装幂等、已有 AGENTS.md 合并。
深化：更多 agent 模板、模板同源生成器、版本升级提示。
