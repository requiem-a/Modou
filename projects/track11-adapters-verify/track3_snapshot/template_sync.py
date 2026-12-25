"""检查或重新生成本轨维护的入口模板；不用于合并目标项目文件。"""
import argparse
import stat
import sys
from pathlib import Path

from automation_guidance import CURSOR_SPEC_LINK, GUIDANCE, SPEC_ADMISSION, validate_entry
from role_mapping_template import ROLE_MAPPING_TEMPLATE, validate_role_mapping
from verification_template import VERIFY_TEMPLATE, validate_verify_template

TEMPLATES = Path(__file__).resolve().parent / "templates"
HEADINGS = {
    "AGENTS.md": "# Agent 协作入口",
    "CLAUDE.md": "# Claude Code 协作入口",
    "GEMINI.md": "# Gemini CLI 协作入口",
    "copilot-instructions.md": "# GitHub Copilot 协作入口",
    "cursor-rules.md": "# Cursor Agent 协作入口",
    "README-片段.md": "## Coding agent 协作规范",
}
INTRO = (
    "开始工作前阅读 `.agent/spec.md`。会话必须按规范命名，并在黑板登记名称、"
    "父会话、目标和目录；未登记不得开始任务。遵守对应层级职责及每步测试、进度记录要求。"
)


def _entry_template(name):
    text = f"{HEADINGS[name]}\n\n{INTRO}\n\n{SPEC_ADMISSION}\n\n{GUIDANCE}"
    if name == "cursor-rules.md":
        text += f"\n{CURSOR_SPEC_LINK}\n"
    validate_entry(text)
    return text


def _contextual_os_error(error, context):
    message = f"{context}: {error.strerror or error}"
    arguments = ((message,) if error.errno is None else
                 (error.errno, message, error.filename))
    contextual = type(error)(*arguments)
    if isinstance(error, BlockingIOError) and hasattr(error, "characters_written"):
        contextual.characters_written = error.characters_written
    return contextual


def _read_template(path):
    try:
        return path.read_bytes()
    except OSError as error:
        raise _contextual_os_error(error, f"读取模板 {path.name} 失败") from error


def synchronize(directory, *, write=False):
    """预检所有入口；默认只报告不同项，write=True 同步源模板。"""
    directory = Path(directory)
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("模板目录必须是普通目录")
    lexical_directory = directory if directory.is_absolute() else Path.cwd() / directory
    current = Path(lexical_directory.anchor)
    for part in lexical_directory.parts[1:]:
        if current.exists() and not current.is_dir():
            raise ValueError(f"模板父路径不是目录: {current}")
        if part == "..":
            current = current.parent
            continue
        current /= part
        if current.is_symlink():
            raise ValueError(f"模板路径包含符号链接: {current}")
    directory = current
    if directory.exists() and not directory.is_dir():
        raise ValueError("模板目录必须是普通目录")
    plan = []
    managed_inodes = {}

    def check_managed_inode(path, expected):
        try:
            info = path.stat()
        except FileNotFoundError:
            return
        except OSError as error:
            raise _contextual_os_error(
                error, f"读取模板元数据 {path.name} 失败") from error
        key = (info.st_dev, info.st_ino)
        prior = managed_inodes.get(key)
        if prior is not None and prior[1] != expected:
            raise ValueError(f"受管模板硬链接冲突: {prior[0]} 与 {path.name}")
        managed_inodes[key] = (path.name, expected)
        return info

    for name in HEADINGS:
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"模板必须是普通文件: {name}")
        expected = _entry_template(name).encode("utf-8")
        info = check_managed_inode(path, expected)
        if info is not None and not stat.S_ISREG(info.st_mode):
            raise ValueError(f"模板必须是普通文件: {name}")
        missing = info is None
        if missing or _read_template(path) != expected:
            plan.append((path, expected, missing))
    for name, content, validator in (
            ("VERIFY.md", VERIFY_TEMPLATE, validate_verify_template),
            ("ROLE-MAP.md", ROLE_MAPPING_TEMPLATE, validate_role_mapping)):
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"模板必须是普通文件: {name}")
        validator(content)
        expected = content.encode("utf-8")
        info = check_managed_inode(path, expected)
        if info is not None and not stat.S_ISREG(info.st_mode):
            raise ValueError(f"模板必须是普通文件: {name}")
        missing = info is None
        if missing or _read_template(path) != expected:
            plan.append((path, expected, missing))
    if write and plan:
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise _contextual_os_error(error, f"创建模板目录 {directory} 失败") from error
        for path, expected, missing in plan:
            try:
                with path.open("xb" if missing else "wb") as stream:
                    written = stream.write(expected)
                    if written != len(expected):
                        raise OSError(f"写入不完整: {written}/{len(expected)} 字节")
            except OSError as error:
                raise _contextual_os_error(
                    error, f"写入模板 {path.name} 失败；请检查部分产物") from error
    return [path.name for path, _, _ in plan]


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
    try:
        if changed and sys.stdout is None:
            raise ValueError("标准输出不可用")
        for name in changed:
            print(f"{'updated' if args.write else 'drift'}: {name}")
        if changed:
            sys.stdout.flush()
    except (OSError, ValueError) as error:
        recovery = "模板可能已写入，请核对后重试" if args.write else "请检查输出设置后重试"
        parser.exit(1, f"模板同步结果输出失败: {error}；{recovery}\n")
    return int(bool(changed) and not args.write)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit as error:
        if error.code == 1:
            # 输出已刷新或失败，避免退出时再次刷新将退出码改为 120。
            stream = sys.stdout
            sys.stdout = None
            if stream is not None:
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
        raise
