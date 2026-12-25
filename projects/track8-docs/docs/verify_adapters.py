from pathlib import Path
import sys

if __package__:
    from .guide_io import read_nonempty_text
else:
    from guide_io import read_nonempty_text


def validate_guide(text):
    forbidden_controls = sorted({char for char in text if ord(char) < 0x20 and char not in "\n\r\t"})
    if forbidden_controls:
        raise ValueError("adapter guide contains C0 control characters")
    entries = {
        "Claude Code": "CLAUDE.md",
        "Codex": "AGENTS.md",
        "Pi": "项目指令文件",
        "Cursor": "项目指令文件",
    }
    references = {
        "Claude Code": "@.agent/spec.md",
        "Codex": "Read and follow .agent/spec.md.",
        "Pi": "Read and follow .agent/spec.md.",
        "Cursor": "Read and follow .agent/spec.md.",
    }
    missing = [agent for agent in references if f"| {agent} |" not in text]
    if missing:
        raise ValueError(f"missing agent entries: {', '.join(missing)}")
    if "@.agent/spec.md" not in text:
        raise ValueError("missing Claude Code spec reference")
    if "Read and follow .agent/spec.md." not in text:
        raise ValueError("missing shared project instruction")
    lines = text.splitlines()
    fence = chr(96) * 3
    markdown_blocks = []
    index = 0
    while index < len(lines):
        if lines[index] == fence + "markdown":
            body = []
            index += 1
            while index < len(lines) and lines[index] != fence:
                body.append(lines[index])
                index += 1
            markdown_blocks.append(body)
        index += 1
    claude_example = ["# Project instructions", "", "@.agent/spec.md"]
    claude_candidates = [block for block in markdown_blocks if block and block[0] == "# Project instructions"]
    if claude_candidates != [claude_example]:
        raise ValueError("Claude Code example does not match its table reference")
    shared_example = ["Read and follow .agent/spec.md."]
    shared_candidates = [block for block in markdown_blocks if block and block[0].startswith("Read and follow ")]
    if shared_candidates != [shared_example]:
        raise ValueError("shared agent example does not match its table reference")
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    cells = [[cell.strip().strip(chr(96)) for cell in row.strip("| ").split("|")] for row in rows]
    if not cells or cells[0] != ["Agent", "项目入口示例", "引用内容"]:
        raise ValueError("adapter table header must be Agent | 项目入口示例 | 引用内容")
    table_lines = text.splitlines()
    header_index = next(index for index, line in enumerate(table_lines) if line.startswith("| Agent |"))
    separator = table_lines[header_index + 1].strip() if header_index + 1 < len(table_lines) else ""
    separator_cells = [cell.strip() for cell in separator.strip("|").split("|")]
    valid_separator_cells = all(
        len(cell.strip(":")) >= 3 and set(cell.strip(":")) == {"-"}
        and cell.count(":") == int(cell.startswith(":")) + int(cell.endswith(":"))
        for cell in separator_cells
    )
    if not (separator.startswith("|") and separator.endswith("|") and len(separator_cells) == 3 and valid_separator_cells):
        raise ValueError("adapter table separator must contain three valid columns")
    unterminated = [agent for agent in entries if any(
        row.startswith(f"| {agent} |") and not row.endswith("|") for row in rows
    )]
    if unterminated:
        raise ValueError(f"agent rows must end with |: {', '.join(unterminated)}")
    malformed = [agent for row in cells for agent in entries if row and row[0] == agent and len(row) != 3]
    if malformed:
        raise ValueError(f"agent rows must have exactly 3 columns: {', '.join(malformed)}")
    duplicates = [agent for agent in entries if sum(len(row) > 0 and row[0] == agent for row in cells) != 1]
    if duplicates:
        raise ValueError(f"agent rows must be unique: {', '.join(duplicates)}")
    invalid = [
        agent for agent, reference in references.items()
        if not any(f"| {agent} |" in row and reference in row for row in rows)
    ]
    if invalid:
        raise ValueError(f"agent rows missing root-relative spec reference: {', '.join(invalid)}")
    wrong_reference = [
        agent for agent, reference in references.items()
        if not any(len(row) == 3 and row[0] == agent and row[2] == reference for row in cells)
    ]
    if wrong_reference:
        raise ValueError(f"agent rows have incorrect spec reference: {', '.join(wrong_reference)}")
    wrong_entry = [
        agent for agent, entry in entries.items()
        if not any(len(row) >= 3 and row[0] == agent and row[1] == entry for row in cells)
    ]
    if wrong_entry:
        raise ValueError(f"agent rows have incorrect project entry: {', '.join(wrong_entry)}")
    raw_cells = [[cell.strip() for cell in row.strip("| ").split("|")] for row in rows]
    bad_markup = [
        agent for agent, entry in entries.items()
        if not any(
            len(row) == 3 and row[0] == agent
            and row[1] == (entry if entry == "项目指令文件" else f"{chr(96)}{entry}{chr(96)}")
            and row[2] == f"{chr(96)}{references[agent]}{chr(96)}"
            for row in raw_cells
        )
    ]
    if bad_markup:
        raise ValueError(f"agent rows must use single inline code spans: {', '.join(bad_markup)}")
    if "自动执行仍由项目配置的授权规则决定，不由适配器引用开启。" not in text:
        raise ValueError("missing adapter authorization boundary")
    if "python3 docs/verify_all.py" not in text:
        raise ValueError("missing unified handoff check")
    if "引用路径以仓库根目录为基准，不依赖 agent 启动时的当前工作目录。" not in text:
        raise ValueError("missing stable adapter path base")
    if "目标文件缺失或 agent 无法读取，暂停分派" not in text or "修正引用路径或恢复 `.agent/spec.md` 后重新运行校验" not in text:
        raise ValueError("missing recoverable spec path guidance")
    return True


def main(path=None):
    path = path or Path(__file__).with_name("adapters.md")
    try:
        validate_guide(read_nonempty_text(path, "adapter guide"))
    except ValueError as error:
        print(f"FAIL: adapter guide: {error}", file=sys.stderr)
        return 1
    print("adapter guide OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
