import subprocess
import json
import sys
import shlex
import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_FILES = (
    "docs/examples/observe-task.json",
    "docs/adapters.md",
    "docs/automation-faq.md",
    "docs/workflow-reference.md",
    "docs/guide_io.py",
    "docs/verify_adapters.py",
    "docs/verify_faq.py",
    "tests",
)
OUTPUT_LIMIT = 4000


def escape_control_characters(text):
    escaped = []
    for character in text:
        category = unicodedata.category(character)
        if character == "\r":
            escaped.append(chr(92) + "r")
        elif character == "\n":
            escaped.append(chr(92) + "n")
        elif category == "Cc":
            escaped.append(chr(92) + f"x{ord(character):02x}")
        elif category == "Cf":
            codepoint = ord(character)
            escaped.append(chr(92) + (f"u{codepoint:04x}" if codepoint <= 0xFFFF else f"U{codepoint:08x}"))
        elif category == "Zs" and character != " ":
            escaped.append(chr(92) + f"u{ord(character):04x}")
        elif category in {"Zl", "Zp", "Cs"}:
            escaped.append(chr(92) + f"u{ord(character):04x}")
        else:
            escaped.append(character)
    return "".join(escaped)


def validate_assets(root):
    missing = [name for name in REQUIRED_FILES if not (root / name).exists()]
    if missing:
        raise ValueError(f"missing verification assets: {', '.join(missing)}")


def checks():
    return (
        ("task card JSON", [sys.executable, "-m", "json.tool", "docs/examples/observe-task.json"]),
        ("adapter guide", [sys.executable, "docs/verify_adapters.py"]),
        ("automation FAQ", [sys.executable, "docs/verify_faq.py"]),
        ("unit tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests"]),
    )


def validate_shell_commands(text, source="document"):
    allowed = {tuple(["python3", *command[1:]]) for _, command in checks()}
    # The entry point covers itself without launching a recursive subprocess.
    allowed.add(("python3", "docs/verify_all.py"))
    allowed_languages = {"sh", "shell", "bash", "markdown", "json"}
    fence_char = None
    fence_size = 0
    fence_language = None
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        marker = stripped[0] if stripped and stripped[0] in "`~" else None
        marker_size = len(stripped) - len(stripped.lstrip(marker)) if marker else 0
        if fence_char is None:
            if marker and marker_size >= 3:
                language = stripped[marker_size:].strip().split(maxsplit=1)[0].lower() if stripped[marker_size:].strip() else ""
                if language not in allowed_languages:
                    raise ValueError(f"{source}:{number}: unsupported code fence language: {language or 'unspecified'}")
                fence_char, fence_size, fence_language = marker, marker_size, language
            continue
        if marker == fence_char and marker_size >= fence_size and not stripped[marker_size:].strip():
            fence_char, fence_size, fence_language = None, 0, None
            continue
        if marker and marker_size >= 3 and fence_language not in {"sh", "shell", "bash"}:
            raise ValueError(f"{source}:{number}: nested code fence is not supported")
        if fence_language in {"sh", "shell", "bash"} and stripped:
            try:
                command = tuple(shlex.split(stripped, comments=True))
            except ValueError as error:
                raise ValueError(f"{source}:{number}: invalid shell command") from error
            if command and command not in allowed:
                raise ValueError(f"{source}:{number}: command is not covered: {stripped}")
    if fence_char is not None:
        raise ValueError(f"{source}: unclosed code block")


def validate_verifier_invocation_context(text, source="docs/quickstart.md"):
    required = (
        "以下命令在项目根目录执行",
        "如果当前目录是 `docs/`，使用 `python3 verify_all.py`",
        "入口按脚本位置定位项目根目录",
        "`--validate-only` 仅检查文档资源、示例命令、链接和导航",
        "不运行任务卡 JSON 校验、指南校验器或单元测试",
        "静态通过不能替代完整验收",
        "本例的交付 evidence 需记录默认完整验证的结果",
        "`acceptance` 中每项为谓词对象",
        "`cmd` 指定验收命令",
        "`expect_exit` 指定预期退出码（默认 `0`）",
        "可选 `expect_contains` 指定输出必须包含的子串",
        "`observe` 不执行谓词中的 `cmd`",
        "统一验证入口对任务卡谓词只做结构校验，不执行卡内 `cmd`",
        "交付物标明自动化来源",
        "黑板记录 `deliver` 事件",
    )
    missing = [phrase for phrase in required if phrase not in text]
    if missing:
        raise ValueError(f"{source}: missing verifier invocation context: {', '.join(missing)}")
    return True


WORKFLOW_REFERENCE = (
    ("触发", "消息、issue、CI、定时、文件变化、规则匹配等触发来源均先评估授权，不直接启动 worker", "[快速开始](quickstart.md)"),
    ("授权", "默认 `observe` 只记录 `would-accept`；`off` 仅处理明确指令；`auto` 仅在预设规则评估通过后执行；不可逆操作在 `auto` 下仍须真人 `approved_by`", "[快速开始](quickstart.md)"),
    ("建票", "目标用 `title` 描述，验收条件写入 `acceptance`，授权依据写入 `auth.mode`、`auth.rule_id`、`auth.approved_by`", "[快速开始](quickstart.md)"),
    ("分派", "主会话→一级→二级；`owner` 为负责会话名；一级 `parent` 指向主目标 id，二级 `parent` 指向一级任务 id；`deps` 全部为 `done` 才可 `claim`；二级不得派生下级", "[Agent 接入](adapters.md)"),
    ("执行", "隔离目录；每步调用工具；每小步测试并记录；从持久化状态只续跑未完成阶段，跳过已完成阶段及其外部副作用；状态缺失或冲突时暂停恢复，确认前不重放外部副作用", "[快速开始](quickstart.md)"),
    ("验证", "`acceptance` 使用 `cmd`、`expect_exit`（默认 0）、可选 `expect_contains`；`evidence` 使用 `cmd`、`exit`、`output_tail`，按 `cmd` 逐条对应验收条件；验证或审查失败重试，超限升级", "[自动化 FAQ](automation-faq.md)"),
    ("交付", "产物与 evidence 留痕；交付物标明自动化来源，黑板记录 `deliver` 事件；主会话验收通过后完成；验收失败关联原任务 `taskId` 并交回原 worker；保留旧 evidence，修复后追加新 evidence", "[快速开始](quickstart.md)"),
    ("跟进", "按 `taskId` 路由原 worker，黑板记录 `followup` 事件；`done` 必须同时匹配 `taskId` 和当前 `dispatchId`，拒绝过期尝试的完成报告", "[自动化 FAQ](automation-faq.md)"),
)


def validate_workflow_reference(text, source="docs/workflow-reference.md"):
    lines = text.splitlines()
    header_index = next((index for index, line in enumerate(lines) if line.startswith("| ")), None)
    header = lines[header_index].rstrip(" \t") if header_index is not None else ""
    if not header.endswith("|") or tuple(cell.strip() for cell in header.split("|")[1:-1]) != (
            "阶段", "核心约束", "详见"):
        raise ValueError(f"{source}: workflow table header must be 阶段 | 核心约束 | 详见")
    separator = lines[header_index + 1].strip(" \t") if header_index + 1 < len(lines) else ""
    separator_cells = separator.split("|")[1:-1]
    if not (separator.startswith("|") and separator.endswith("|") and len(separator_cells) == 3
            and all(re.fullmatch(r"[ \t]*:?-{3,}:?[ \t]*", cell) for cell in separator_cells)):
        raise ValueError(f"{source}: workflow table separator must contain three valid columns")
    stages = [row[0] for row in WORKFLOW_REFERENCE]
    stage_rows = []
    for index, line in enumerate(lines):
        cells = line.split("|")
        stage = cells[1].strip() if line.startswith("|") and len(cells) > 1 else cells[0].strip()
        if len(cells) < 2 or stage not in stages:
            continue
        if not line.startswith("|") or not line.rstrip(" \t").endswith("|"):
            raise ValueError(f"{source}: workflow stage row must have boundary pipes: {stage}")
        if len(cells) != 5:
            raise ValueError(f"{source}: workflow stage row must contain exactly three columns: {stage}")
        if line.startswith("| "):
            stage_rows.append((index, tuple(cell.strip() for cell in cells[1:-1])))
    rows = [row for _, row in stage_rows]
    if [row[0] for row in rows] != stages:
        raise ValueError(f"{source}: workflow stages must appear exactly once in order")
    if [index for index, _ in stage_rows] != list(range(header_index + 2, header_index + 2 + len(stages))):
        raise ValueError(f"{source}: workflow stage rows must be contiguous after the table separator")
    table_end = header_index + 2 + len(stages)
    if table_end < len(lines) and lines[table_end].lstrip(" \t").startswith("|"):
        raise ValueError(f"{source}: workflow table must end after the eight registered stages")
    for row, expected in zip(rows, WORKFLOW_REFERENCE):
        if row != expected:
            raise ValueError(f"{source}: workflow reference rule mismatch: {expected[0]}")
    return True


def validate_document_commands(root):
    for path in sorted((root / "docs").rglob("*.md")):
        source = str(path.relative_to(root))
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise ValueError(f"{source}: could not be read: {error}") from error
        if not text.strip():
            raise ValueError(f"{source}: document is empty")
        validate_shell_commands(text, source)
        if path == root / "docs/quickstart.md":
            validate_verifier_invocation_context(text, source)
        if path == root / "docs/workflow-reference.md":
            validate_workflow_reference(text, source)


def validate_document_links(root):
    root = Path(root).resolve()
    for source_path in sorted((root / "docs").rglob("*.md")):
        source = str(source_path.relative_to(root))
        text = source_path.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            destination = (source_path.parent / unquote(parsed.path)).resolve()
            try:
                destination.relative_to(root)
            except ValueError as error:
                raise ValueError(f"{source}: link escapes project: {target}") from error
            if not destination.exists():
                raise ValueError(f"{source}: broken link target: {target}")


def validate_navigation(root):
    root = Path(root).resolve()
    required = {
        "docs/quickstart.md": {"docs/adapters.md", "docs/automation-faq.md", "docs/verify_all.py", "docs/workflow-reference.md"},
        "docs/adapters.md": {"docs/quickstart.md", "docs/automation-faq.md"},
        "docs/automation-faq.md": {"docs/quickstart.md", "docs/adapters.md"},
        "docs/workflow-reference.md": {"docs/quickstart.md"},
    }
    for source, expected in required.items():
        path = root / source
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise ValueError(f"{source}: could not be read: {error}") from error
        found = set()
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            destination = (path.parent / unquote(parsed.path)).resolve()
            try:
                found.add(destination.relative_to(root).as_posix())
            except ValueError:
                continue
        missing = sorted(expected - found)
        if missing:
            raise ValueError(f"{source}: missing navigation links: {', '.join(missing)}")


def write_all(stream, content):
    if not content:
        return
    offset = 0
    while offset < len(content):
        written = stream.write(content[offset:])
        if type(written) is not int or not 0 < written <= len(content) - offset:
            raise OSError("diagnostic stream made no progress")
        offset += written
    flush = getattr(stream, "flush", None)
    if flush is not None:
        flush()


def escaped_sequence_end(content, start):
    if start >= len(content) or content[start] != "\\" or start + 1 >= len(content):
        return None
    marker = content[start + 1]
    if marker in {"r", "n"}:
        return start + 2
    digits = {"x": 2, "u": 4, "U": 8}.get(marker)
    if digits is None:
        return None
    end = start + 2 + digits
    if end > len(content) or not all(character in "0123456789abcdefABCDEF" for character in content[start + 2:end]):
        return None
    return end


def truncate_output(content, preserve_escapes=False):
    if len(content) > OUTPUT_LIMIT:
        start = len(content) - OUTPUT_LIMIT
        if preserve_escapes:
            for token_start in range(max(0, start - 9), start):
                token_end = escaped_sequence_end(content, token_start)
                if token_end is not None and token_start < start < token_end:
                    start = token_end
                    break
        omitted = start
        return f"[... {omitted} earlier characters omitted ...]\n{content[start:]}"
    return content


def write_captured_output(label, content):
    content = content.rstrip()
    if not content:
        return
    content = truncate_output(content)
    write_all(sys.stderr, f"  {label}:\n{content}\n")


def run_checks(root, runner=subprocess.run):
    for label, command in checks():
        try:
            result = runner(command, cwd=root, text=True, capture_output=True,
                            encoding="utf-8", errors="replace")
        except OSError as error:
            startup_error = escape_control_characters(str(error))
            write_all(sys.stderr, f"FAIL: {label}\n  command: {shlex.join(command)}\n  exit code: 127\n  startup error: {startup_error}\n")
            return 127
        returncode = result.returncode
        if type(returncode) is not int:
            raise TypeError("check runner returned a non-integer exit code")
        if returncode:
            write_all(sys.stderr, f"FAIL: {label}\n  command: {shlex.join(command)}\n  exit code: {returncode}\n")
            write_captured_output("stdout", result.stdout or "")
            write_captured_output("stderr", result.stderr or "")
            return returncode
        write_all(sys.stdout, f"PASS: {label}\n")
    return 0


def validate_example_acceptance(card):
    source = "docs/examples/observe-task.json"
    criteria = card.get("acceptance") if isinstance(card, dict) else None
    if not isinstance(criteria, list) or not criteria:
        raise ValueError(f"{source}: acceptance must be a nonempty predicate list")
    for index, predicate in enumerate(criteria):
        label = f"{source}: acceptance[{index}]"
        if not isinstance(predicate, dict):
            raise ValueError(f"{label} must be a predicate object")
        command = predicate.get("cmd")
        if not isinstance(command, str) or not command.strip():
            raise ValueError(f"{label}.cmd must be a nonempty string")
        if type(predicate.get("expect_exit", 0)) is not int:
            raise ValueError(f"{label}.expect_exit must be an integer")
        if "expect_contains" in predicate and not isinstance(predicate["expect_contains"], str):
            raise ValueError(f"{label}.expect_contains must be a string")
    return True


def main(validate_only=False):
    try:
        validate_assets(ROOT)
        validate_document_commands(ROOT)
        validate_document_links(ROOT)
        validate_navigation(ROOT)
        if not validate_only:
            validate_example_acceptance(json.loads(
                (ROOT / "docs/examples/observe-task.json").read_text(encoding="utf-8")))
    except (OSError, UnicodeError, ValueError) as error:
        try:
            message = str(error)
        except Exception:
            message = ""
        if not message:
            try:
                error_name = type(error).__name__
            except Exception:
                error_name = ""
            if not isinstance(error_name, str) or not error_name:
                error_name = "unknown exception"
            message = f"{error_name}: message unavailable"
        diagnostic = truncate_output(escape_control_characters(message), preserve_escapes=True)
        print(f"FAIL: documentation validation: {diagnostic}", file=sys.stderr)
        return 1
    print("PASS: documented command coverage")
    if validate_only:
        return 0
    return run_checks(ROOT)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--validate-only"]):
        raise SystemExit("usage: python3 docs/verify_all.py [--validate-only]")
    raise SystemExit(main(validate_only=sys.argv[1:] == ["--validate-only"]))
