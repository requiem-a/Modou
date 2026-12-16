"""安装入口模板（当前阶段尚未接入 spec 正文、共享 CLI 和 check）。"""
import argparse
from pathlib import Path

from automation_guidance import (CURSOR_SPEC_LINK, SPEC_ADMISSION,
                                 has_spec_reference, validate_entry)
from template_sync import synchronize

TEMPLATES = Path(__file__).resolve().parent / "templates"
ENTRIES = {
    "AGENTS.md": "AGENTS.md",
    "CLAUDE.md": "CLAUDE.md",
    "cursor-rules.md": ".cursor/rules/agent.mdc",
    "README-片段.md": "README.md",
}
REFERENCE = "开始工作前阅读 `.agent/spec.md`。".encode("utf-8")


def install_entries(target, dry_run=False, *, check_updates=False):
    """先完整预检，后创建入口或仅追加引用；预览不写文件。"""
    if dry_run and check_updates:
        raise ValueError("更新检查与 dry-run 不能同时使用")
    drift = synchronize(TEMPLATES)
    if drift:
        names = ", ".join(drift)
        raise ValueError(f"源模板存在漂移 ({names})；请先运行 template_sync.py --write")
    root = Path(target).resolve()
    if root.exists() and not root.is_dir():
        raise ValueError("目标必须是目录")
    plan = []
    for source, relative in ENTRIES.items():
        path = root / relative
        for part in (*reversed(path.parents), path):
            if part == root or root not in part.parents:
                continue
            if part.is_symlink():
                raise ValueError(f"入口路径包含符号链接: {relative}")
            if part.exists() and part != path and not part.is_dir():
                raise ValueError(f"入口父路径不是目录: {relative}")
        content = (TEMPLATES / source).read_text(encoding="utf-8")
        validate_entry(content)
        if relative.endswith(".mdc"):
            content = "---\nalwaysApply: true\n---\n\n" + content
        expected = content.encode("utf-8")
        if path.exists():
            if not path.is_file():
                raise ValueError(f"入口不是普通文件: {relative}")
            old = path.read_bytes()
            old_text = old.decode("utf-8")
            if check_updates:
                plan.append(("current" if old == expected else "different", relative, b""))
                continue
            if has_spec_reference(old_text):
                plan.append(("unchanged", relative, b""))
                continue
            newline = b"\r\n" if b"\r\n" in old else b"\n"
            payload = (b"" if not old or old.endswith(b"\n") else newline)
            payload += REFERENCE + newline
            payload += SPEC_ADMISSION.encode("utf-8") + newline
            if relative == ".cursor/rules/agent.mdc":
                payload += CURSOR_SPEC_LINK.encode("utf-8") + newline
            action = "merge"
        else:
            payload, action = expected, "missing" if check_updates else "create"
        plan.append((action, relative, payload))
    if not dry_run and not check_updates:
        for action, relative, payload in plan:
            if action == "unchanged":
                continue
            path = root / relative
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb" if action == "create" else "ab") as stream:
                    stream.write(payload)
            except OSError as error:
                raise OSError(f"写入 {relative} 失败；可能已有部分产物，"
                              f"请检查后重试: {error}") from error
    return [(action, relative) for action, relative, _ in plan]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("target", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--check-updates", action="store_true", help="只读比较目标与当前模板")
    args = parser.parse_args(argv)
    try:
        changes = install_entries(args.target, args.dry_run, check_updates=args.check_updates)
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(1, f"安装失败: {error}\n")
    for action, relative in changes:
        print(f"{action}: {relative}")
    return int(args.check_updates and any(a != "current" for a, _ in changes))


if __name__ == "__main__":
    raise SystemExit(main())
