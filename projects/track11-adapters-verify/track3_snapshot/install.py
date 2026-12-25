"""把同源协作入口模板安装到目标项目，并提供预览与更新检查。"""
import argparse
import json
import stat
import subprocess
import sys
from pathlib import Path

from automation_guidance import (CURSOR_SPEC_LINK, SPEC_ADMISSION,
                                 has_spec_reference)
from role_mapping_template import ROLE_MAPPING_TEMPLATE, validate_role_mapping
from template_sync import _contextual_os_error, _entry_template, synchronize
from verification_template import VERIFY_TEMPLATE, validate_verify_template

TEMPLATES = Path(__file__).resolve().parent / "templates"
DISTRIBUTION = Path(__file__).resolve().parent / "distribution"
RUNTIME_FILES = {
    "spec.md": ".agent/spec.md",
    "agentspec.py": ".agent/tools/modou/agentspec.py",
}
ENTRIES = {
    "AGENTS.md": "AGENTS.md",
    "CLAUDE.md": "CLAUDE.md",
    "GEMINI.md": "GEMINI.md",
    "copilot-instructions.md": ".github/copilot-instructions.md",
    "cursor-rules.md": ".cursor/rules/agent.mdc",
    "README-片段.md": "README.md",
    "VERIFY.md": ".agent/verify/VERIFY.md",
    "ROLE-MAP.md": ".agent/ROLE-MAP.md",
}
STANDALONE = {"VERIFY.md", "ROLE-MAP.md"}
REFERENCE = "开始工作前阅读 `.agent/spec.md`。".encode("utf-8")


def install_entries(target, dry_run=False, *, check_updates=False):
    """先完整预检，后创建入口或仅追加引用；预览不写文件。"""
    if dry_run and check_updates:
        raise ValueError("更新检查与 dry-run 不能同时使用")
    drift = synchronize(TEMPLATES)
    if drift:
        names = ", ".join(drift)
        raise ValueError(f"源模板存在漂移 ({names})；请先运行 template_sync.py --write")
    target = Path(target)
    if target.is_symlink():
        raise ValueError("目标目录不能是符号链接")
    lexical_target = target if target.is_absolute() else Path.cwd() / target
    current = Path(lexical_target.anchor)
    for part in lexical_target.parts[1:]:
        if current.exists() and not current.is_dir():
            raise ValueError(f"目标父路径不是目录: {current}")
        if part == "..":
            current = current.parent
            continue
        current /= part
        if current.is_symlink():
            raise ValueError(f"目标路径包含符号链接: {current}")
    try:
        root = lexical_target.resolve()
    except (OSError, RuntimeError) as error:
        raise ValueError(f"目标路径无法解析: {target}: {error}") from error
    if root.exists() and not root.is_dir():
        raise ValueError("目标必须是目录")
    plan = []
    managed_inodes = {}
    for source, relative in ENTRIES.items():
        path = root / relative
        for part in (*reversed(path.parents), path):
            if part == root or root not in part.parents:
                continue
            if part.is_symlink():
                raise ValueError(f"入口路径包含符号链接: {relative}")
            if part.exists() and part != path and not part.is_dir():
                raise ValueError(f"入口父路径不是目录: {relative}")
        if source == "VERIFY.md":
            content = VERIFY_TEMPLATE
            validate_verify_template(content)
        elif source == "ROLE-MAP.md":
            content = ROLE_MAPPING_TEMPLATE
            validate_role_mapping(content)
        else:
            content = _entry_template(source)
        if relative.endswith(".mdc"):
            content = "---\nalwaysApply: true\n---\n\n" + content
        expected = content.encode("utf-8")
        try:
            entry_info = path.stat()
        except FileNotFoundError:
            entry_info = None
        except OSError as error:
            raise _contextual_os_error(error, f"读取入口元数据 {relative} 失败") from error
        if entry_info is not None:
            if not stat.S_ISREG(entry_info.st_mode):
                raise ValueError(f"入口不是普通文件: {relative}")
            try:
                old = path.read_bytes()
                old_text = old.decode("utf-8")
            except UnicodeDecodeError as error:
                raise UnicodeDecodeError(
                    error.encoding, error.object, error.start, error.end,
                    f"读取入口 {relative} 失败: {error.reason}") from error
            except OSError as error:
                raise _contextual_os_error(error, f"读取入口 {relative} 失败") from error
            if source in STANDALONE:
                if check_updates:
                    plan.append(("current" if old == expected else "different", relative, b""))
                elif old == expected:
                    plan.append(("unchanged", relative, b""))
                else:
                    plan.append(("different", relative, b""))
                continue
            if check_updates:
                plan.append(("current" if old == expected else "different", relative, b""))
                continue
            if has_spec_reference(old_text):
                plan.append(("unchanged", relative, b""))
                continue
            newline = (b"\r\n" if b"\r\n" in old else
                       b"\r" if b"\r" in old else b"\n")
            payload = (b"" if not old or old.endswith((b"\n", b"\r")) else newline)
            payload += REFERENCE + newline
            payload += SPEC_ADMISSION.encode("utf-8").replace(b"\n", newline) + newline
            if relative == ".cursor/rules/agent.mdc":
                payload += CURSOR_SPEC_LINK.encode("utf-8") + newline
            action = "merge"
        else:
            payload, action = expected, "missing" if check_updates else "create"
        if action == "merge" and payload:
            try:
                info = path.stat()
            except OSError as error:
                raise _contextual_os_error(error, f"读取入口元数据 {relative} 失败") from error
            key = (info.st_dev, info.st_ino)
            prior = managed_inodes.get(key)
            if prior is not None:
                prior_relative, prior_payload = prior
                if prior_payload != payload:
                    raise ValueError(
                        f"目标入口硬链接冲突: {prior_relative} 与 {relative}")
                payload = b""
            else:
                managed_inodes[key] = (relative, payload)
        plan.append((action, relative, payload))
    protected_inodes = {}
    protected_paths = [".agent/spec.md"] + [ENTRIES[source] for source in sorted(STANDALONE)]
    for relative in protected_paths:
        path = root / relative
        try:
            info = path.stat()
            protected_inodes.setdefault((info.st_dev, info.st_ino), relative)
        except FileNotFoundError:
            continue
        except OSError as error:
            raise _contextual_os_error(
                error, f"读取入口元数据 {relative} 失败") from error
    for key, (relative, _) in managed_inodes.items():
        protected = protected_inodes.get(key)
        if protected is not None:
            raise ValueError(f"目标入口硬链接冲突: {protected} 与 {relative}")
    if not dry_run and not check_updates:
        for action, relative, payload in plan:
            if action in {"unchanged", "different"} or not payload:
                continue
            path = root / relative
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb" if action == "create" else "ab") as stream:
                    written = stream.write(payload)
                    if written != len(payload):
                        raise OSError(f"写入不完整: {written}/{len(payload)} 字节")
            except OSError as error:
                raise _contextual_os_error(
                    error, f"写入 {relative} 失败；可能已有部分产物，请检查后重试") from error
    return [(action, relative) for action, relative, _ in plan]


def _runtime_plan(target, *, check_updates=False, allow_different=False):
    """Preflight the copied shared spec and its single-file CLI without overwriting."""
    target = Path(target)
    try:
        root = target.resolve()
    except (OSError, RuntimeError) as error:
        raise ValueError(f"目标路径无法解析: {target}: {error}") from error
    plan = []
    for source, relative in RUNTIME_FILES.items():
        source_path = DISTRIBUTION / source
        try:
            expected = source_path.read_bytes()
        except OSError as error:
            raise _contextual_os_error(error, f"读取分发文件 {source} 失败") from error
        path = root / relative
        for part in (*reversed(path.parents), path):
            if part == root or root not in part.parents:
                continue
            if part.is_symlink():
                raise ValueError(f"分发路径包含符号链接: {relative}")
            if part.exists() and part != path and not part.is_dir():
                raise ValueError(f"分发父路径不是目录: {relative}")
        try:
            info = path.stat()
        except FileNotFoundError:
            info = None
        except OSError as error:
            raise _contextual_os_error(error, f"读取分发元数据 {relative} 失败") from error
        if info is None:
            action, old = ("missing" if check_updates else "create"), None
        else:
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(f"分发目标不是普通文件: {relative}")
            try:
                old = path.read_bytes()
            except OSError as error:
                raise _contextual_os_error(error, f"读取分发文件 {relative} 失败") from error
            action = "current" if old == expected else "different"
        plan.append((action, relative, expected, old))
    if not check_updates and not allow_different:
        conflicts = [relative for action, relative, _, _ in plan if action == "different"]
        if conflicts:
            raise ValueError("已有分发文件不同，保留原文件并先人工核对: " + ", ".join(conflicts))
    return root, plan


def _install_distribution(target, *, dry_run=False, check_updates=False):
    """Copy the real shared spec/CLI and run the installed CLI's init/check gate."""
    root, plan = _runtime_plan(target, check_updates=check_updates,
                               allow_different=dry_run)
    if dry_run or check_updates:
        return [(action if action != "missing" or check_updates else "create", relative)
                for action, relative, _, _ in plan]
    for action, relative, content, old in plan:
        if action == "current":
            continue
        path = root / relative
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                written = stream.write(content)
                if written != len(content):
                    raise OSError(f"写入不完整: {written}/{len(content)} 字节")
        except OSError as error:
            raise _contextual_os_error(
                error, f"写入 {relative} 失败；可能已有部分产物，请检查后重试") from error
    _run_shared_check(root)
    return [("unchanged" if action == "current" else "create", relative)
            for action, relative, _, _ in plan]


def _run_shared_check(root):
    """Initialize the installed runtime, then require its real project check to pass."""
    cli = root / RUNTIME_FILES["agentspec.py"]
    python = [sys.executable, "-B", str(cli)]
    for command in (("init",), ("check", "--json")):
        try:
            result = subprocess.run(python + list(command), cwd=root, capture_output=True,
                                    text=True, encoding="utf-8", timeout=30, check=False)
        except (OSError, UnicodeError, subprocess.SubprocessError) as error:
            raise ValueError(f"共享 CLI {' '.join(command)} 执行失败: {error}") from error
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()[-2000:]
            raise ValueError(
                f"共享 CLI {' '.join(command)} 失败 (exit {result.returncode}): {detail}")
        if command[0] == "check":
            try:
                counts = json.loads(result.stdout)
            except (ValueError, TypeError) as error:
                raise ValueError("共享 CLI check 未返回有效 JSON") from error
            if not isinstance(counts, dict) or not {
                    "session_count", "task_count", "blackboard_event_count"} <= set(counts):
                raise ValueError("共享 CLI check 返回字段不完整")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("target", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--check-updates", action="store_true", help="只读比较目标与当前模板")
    parser.add_argument("--install-runtime", action="store_true",
                        help="同时安装共享规范/CLI，并运行目标项目 init 与 check")
    args = parser.parse_args(argv)
    try:
        if not args.install_runtime:
            changes = install_entries(args.target, args.dry_run,
                                      check_updates=args.check_updates)
        elif args.dry_run:
            changes = install_entries(args.target, True)
            changes += _install_distribution(args.target, dry_run=True)
        elif args.check_updates:
            changes = install_entries(args.target, check_updates=True)
            changes += _install_distribution(args.target, check_updates=True)
        else:
            install_entries(args.target, dry_run=True)
            _runtime_plan(args.target)
            changes = install_entries(args.target)
            changes += _install_distribution(args.target)
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(1, f"安装失败: {error}\n")
    try:
        if changes and sys.stdout is None:
            raise ValueError("标准输出不可用")
        for action, relative in changes:
            print(f"{action}: {relative}")
        if changes:
            sys.stdout.flush()
    except (OSError, ValueError) as error:
        recovery = ("请检查输出设置后重试" if args.dry_run or args.check_updates else
                    "入口可能已写入，请核对后重试")
        parser.exit(1, f"安装结果输出失败: {error}；{recovery}\n")
    return int(args.check_updates and any(a != "current" for a, _ in changes))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit as error:
        if error.code == 1:
            # 避免退出时再次刷新故障输出，将退出码改为 120。
            stream = sys.stdout
            sys.stdout = None
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
        raise
