"""检查或重新生成本轨维护的入口模板；不用于合并目标项目文件。"""
import argparse
from pathlib import Path

from automation_guidance import CURSOR_SPEC_LINK, GUIDANCE, SPEC_ADMISSION, validate_entry

TEMPLATES = Path(__file__).resolve().parent / "templates"
HEADINGS = {
    "AGENTS.md": "# Agent 协作入口",
    "CLAUDE.md": "# Claude Code 协作入口",
    "cursor-rules.md": "# Cursor Agent 协作入口",
    "README-片段.md": "## Coding agent 协作规范",
}
INTRO = (
    "开始工作前阅读 `.agent/spec.md`。会话必须按规范命名，并在黑板登记名称、"
    "父会话、目标和目录；未登记不得开始任务。遵守对应层级职责及每步测试、进度记录要求。"
)


def synchronize(directory, *, write=False):
    """预检所有入口；默认只报告不同项，write=True 同步源模板。"""
    directory = Path(directory)
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("模板目录必须是普通目录")
    plan = []
    for name, heading in HEADINGS.items():
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"模板必须是普通文件: {name}")
        text = f"{heading}\n\n{INTRO}\n\n{SPEC_ADMISSION}\n\n{GUIDANCE}"
        if name == "cursor-rules.md":
            text += f"\n{CURSOR_SPEC_LINK}\n"
        validate_entry(text)
        expected = text.encode("utf-8")
        if not path.exists() or path.read_bytes() != expected:
            plan.append((path, expected))
    if write and plan:
        directory.mkdir(parents=True, exist_ok=True)
        for path, expected in plan:
            path.write_bytes(expected)
    return [path.name for path, _ in plan]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="只读检查；漂移时退出 1")
    mode.add_argument("--write", action="store_true", help="从同源正文重建源模板")
    args = parser.parse_args(argv)
    try:
        changed = synchronize(TEMPLATES, write=args.write)
    except (OSError, ValueError) as error:
        parser.exit(1, f"模板同步失败: {error}\n")
    for name in changed:
        print(f"{'updated' if args.write else 'drift'}: {name}")
    return int(bool(changed) and not args.write)


if __name__ == "__main__":
    raise SystemExit(main())
