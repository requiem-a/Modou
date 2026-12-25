"""P1 validation workflow template content."""
import re

VERIFY_TEMPLATE = """# Modou 自动化任务验证清单

每张任务卡按 Launch → Doctor → Drive → Evidence → Cleanup 执行；每个门记录结果和证据位置。失败即停止交付并按授权规则重试或升级，不把未执行步骤标记为通过。

## Launch

- 从持久化任务卡恢复当前状态、依赖和授权依据；已有进展从断点续跑。
- 检查触发来源、授权模式及目标范围；observe 只记录 would-accept，未授权不得执行。
- 确认 worker、隔离目录和验收命令已登记。

## Doctor

- 检查入口、共享规范版本/哈希登记状态、依赖和工作目录。
- 检查工具可用、预算/限流状态及 Watchdog 心跳；鉴权或额度故障按规则停止。
- 将阻塞原因写回任务状态和黑板，再决定重试或升级。

## Drive

- 按任务 DAG 分派并执行最小可验收步骤；每步记录工具调用与测试命令。
- 后续消息路由至原 worker；验证失败自动打回，达到重试上限升级。
- 仅在已授权范围内操作；不可逆动作先取得明确授权。

## Evidence

- 对每条 acceptance 保存测试命令、退出码、结果和审查结论。
- `feature map` 将需求逐项映射到实现、测试和证据；无证据不得报告完成。
- 生成交付报告，列出授权来源、产物、剩余风险及黑板事件引用。

| Feature / acceptance | Implementation | Test command | Exit code / result | Evidence |
| --- | --- | --- | --- | --- |
| 示例：入口引用规范 | `install.py` | `python3 -m unittest discover -s tests` | 0 / pass | 测试输出与文件路径 |

## Cleanup

- 确认未授权产物和临时状态已按项目规则处理；保留审计所需证据。
- 更新持久化状态、交付和跟进路由；记录耗时、重试、缓存、工具及人工介入指标。
- 汇总完成项与未完成项；未完成或证据缺失时不得发出成功交付。
"""


REQUIRED_SECTIONS = ("Launch", "Doctor", "Drive", "Evidence", "Cleanup")
REQUIRED_FEATURE_MAP = (
    "| Feature / acceptance | Implementation | Test command | Exit code / result | Evidence |",
    "无证据不得报告完成",
    "observe 只记录 would-accept",
    "不可逆动作先取得明确授权",
)


def _split_table_row(row, *, trim=" \t"):
    r"""Split a pipe-delimited row, preserving Markdown-escaped ``\|``."""
    if not row.startswith("|") or not row.endswith("|"):
        return []
    trailing = len(row[:-1]) - len(row[:-1].rstrip("\\"))
    if trailing % 2:
        return []  # 转义的末尾竖线属于单元格，不能作为表格闭合符。
    cells, cell = [], []
    index = 1
    end = len(row) - 1
    while index < end:
        char = row[index]
        if char == "\\" and index + 1 < end and row[index + 1] == "|":
            cell.append("|")
            index += 2
        elif char == "\\" and index + 1 < end and row[index + 1] == "\\":
            cell.append("\\")
            index += 2
        elif char == "|":
            cells.append("".join(cell).strip(trim))
            cell = []
            index += 1
        else:
            cell.append(char)
            index += 1
    cells.append("".join(cell).strip(trim))
    return cells


def validate_verify_template(text):
    """校验五门模板结构；不验证任务已执行或证据内容真实。"""
    lines = []
    fence = None
    for line in re.split(r"\r\n|\r|\n", text):
        if fence is not None:
            closing = r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*"
            if re.fullmatch(closing, line):
                fence = None
            continue
        opening = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", line)
        if opening and not (opening[1][0] == "`" and "`" in opening[2]):
            fence = opening[1]
            lines.append("")  # 保留块边界，防止代码块两侧被拼成连续表格。
            continue
        lines.append(line)
    gate_lines = [(index, match[1].rstrip(" \t")) for index, line in enumerate(lines)
                  if (match := re.fullmatch(
                      r" {0,3}##[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*", line))]
    headings = tuple(name for _, name in gate_lines)
    if headings != REQUIRED_SECTIONS:
        raise ValueError("验证模板必须按顺序且各一次包含 Launch/Doctor/Drive/Evidence/Cleanup")
    map_header = REQUIRED_FEATURE_MAP[0]
    positions = [i for i, line in enumerate(lines)
                 if re.fullmatch(r" {0,3}" + re.escape(map_header) + r"[ \t]*", line)]
    if len(positions) != 1:
        raise ValueError("feature map 必须包含唯一的 Markdown 表头")
    # 在 strip 丢失缩进信息前提取顶层规则正文；代码示例不能补齐规则。
    visible_text = "\n".join(line for line in lines
                             if not line.expandtabs(4).startswith("    "))
    raw_lines = lines
    lines = [line.strip() for line in lines]
    index = positions[0]
    gate_positions = {name: index for index, name in gate_lines}
    evidence_start = gate_positions["Evidence"]
    evidence_end = gate_positions["Cleanup"]
    if not evidence_start < index < evidence_end:
        raise ValueError("feature map 必须位于 Evidence 验证门内")
    if index + 2 >= len(lines):
        raise ValueError("feature map 缺少分隔行或数据行")
    raw_separator = raw_lines[index + 1]
    separator_indent = len(raw_separator) - len(raw_separator.lstrip(" "))
    if separator_indent > 3 or raw_separator[separator_indent:separator_indent + 1] == "\t":
        raise ValueError("feature map Markdown 分隔行无效")
    separator = raw_separator[separator_indent:].strip(" \t")
    cells = [cell.strip(" \t") for cell in
             separator.removeprefix("|").removesuffix("|").split("|")]
    if len(cells) != 5 or any(not re.fullmatch(r":?-+:?", cell) for cell in cells):
        raise ValueError("feature map Markdown 分隔行无效")
    rows = []
    for raw_row in raw_lines[index + 2:]:
        if not re.match(r" {0,3}\|", raw_row):
            break
        row = raw_row.strip()
        row_cells = _split_table_row(row)
        if len(row_cells) != 5 or not all(row_cells):
            raise ValueError("feature map 每行必须有五列非空数据")
        if all(re.fullmatch(r":?-+:?", cell) for cell in row_cells):
            raise ValueError("feature map 数据行不能重复分隔行")
        rows.append(row)
    if not rows:
        raise ValueError("feature map 至少需要一行五列非空数据")
    missing = [item for item in REQUIRED_FEATURE_MAP[1:] if item not in visible_text]
    if missing:
        raise ValueError("验证模板缺少必需流程或 feature map 内容: " + ", ".join(missing))
