"""Role-to-site/model mapping template without provider-specific API assumptions."""
import re

from verification_template import _split_table_row

ROLE_MAPPING_TEMPLATE = """# Modou 角色→站点/模型映射

本表是项目级路由策略说明；由获授权的 Router/调度器读取。占位值须由项目维护者填写，不代表已配置或已验证可用的 provider API。不得在此记录密钥或凭据。

| Role / domain | Site / provider | Model | Allowed task scope | Fallback | Failure policy |
| --- | --- | --- | --- | --- | --- |
| 主会话 / Router | `<configured-site>` | `<configured-model>` | 只拆解、分派和验收 | `<approved-fallback>` | 同一任务连续失败 2 次后暂停该映射并升级 |
| 一级-<领域> | `<configured-site>` | `<configured-model>` | 领域内拆分与质量把关 | `<approved-fallback>` | 同一任务连续失败 2 次后升级给主会话 |
| 二级-<领域>-<序号> | `<configured-site>` | `<configured-model>` | 任务卡验收范围内的原子执行 | `<approved-fallback>` | 同一任务连续失败 2 次后停止重试并升级 |

## 使用约束

- 只把角色、站点、模型和任务范围映射到项目已配置且获授权的执行端；此模板不创建连接、不探测账户，也不设置凭据。
- fallback 也必须在预先授权范围内；鉴权/额度错误按故障策略停止，不能靠切换站点绕过授权。
- 失败次数按同一任务持久化统计；第二次失败时记录证据和黑板事件、停止自动重试并升级，不能静默重置计数。
- 映射缺失、站点/模型不可用或范围不匹配时停止分派并报告阻塞，不猜测默认值。
"""

REQUIRED_MAPPING_HEADERS = (
    "Role / domain", "Site / provider", "Model", "Allowed task scope",
    "Fallback", "Failure policy",
)
ROLE_POLICIES = {
    "主会话 / Router": "同一任务连续失败 2 次后暂停该映射并升级",
    "一级-<领域>": "同一任务连续失败 2 次后升级给主会话",
    "二级-<领域>-<序号>": "同一任务连续失败 2 次后停止重试并升级",
}


def validate_role_mapping(text):
    """校验说明性模板的三层映射表，不作为运行时路由配置解析器。"""
    lines = []
    fence = None
    for line in re.split(r"\r\n|\r|\n", text):
        if fence is not None:
            # 结束围栏必须同字符且至少同长度，允许最多三个前导空格。
            closing = r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*"
            if re.fullmatch(closing, line):
                fence = None
            continue
        opening = re.match(r" {0,3}(`{3,}|~{3,})(.*)$", line)
        if opening and not (opening[1][0] == "`" and "`" in opening[2]):
            fence = opening[1]
            lines.append("")  # 围栏结束表格块，不能删掉后拼接两侧表格行。
            continue
        lines.append(line)
    # 必需规则须在模板顶层正文中，四列缩进的代码示例不能补齐规则。
    visible_text = "\n".join(line for line in lines
                             if not line.expandtabs(4).startswith("    "))
    missing = [header for header in REQUIRED_MAPPING_HEADERS if header not in visible_text]
    missing.extend(marker for marker in (
        "连续失败 2 次", "停止自动重试并升级", "不得在此记录密钥或凭据")
                   if marker not in visible_text)
    if missing:
        raise ValueError("角色映射模板缺少路由/升级约束: " + ", ".join(missing))
    header = "| " + " | ".join(REQUIRED_MAPPING_HEADERS) + " |"
    starts = [i for i, line in enumerate(lines)
              if re.fullmatch(r" {0,3}" + re.escape(header) + r"[ \t]*", line)]
    if len(starts) != 1:
        raise ValueError("角色映射表必须有唯一的完整表头")
    start = starts[0]
    raw_lines = lines
    separator_line = raw_lines[start + 1] if start + 1 < len(raw_lines) else ""
    if any(char.isspace() and char not in " \t" for char in separator_line):
        raise ValueError("角色映射表分隔行无效")
    separator = (_split_table_row(separator_line.strip(" \t"))
                 if re.match(r" {0,3}\|", separator_line) else [])
    if len(separator) != 6 or any(
            not re.fullmatch(r":?-+:?", cell.strip(" \t")) for cell in separator):
        raise ValueError("角色映射表分隔行无效")
    seen = set()
    for raw_line in raw_lines[start + 2:]:
        if not re.match(r" {0,3}\|", raw_line):
            break
        row = raw_line.strip(" \t")
        cells = _split_table_row(row, trim=" \t")
        if len(cells) != 6 or not all(cells):
            raise ValueError("角色映射每行必须有六个非空字段")
        role = cells[0]
        if role not in ROLE_POLICIES or role in seen:
            raise ValueError("角色映射存在未知或重复角色: " + role)
        if cells[-1] != ROLE_POLICIES[role]:
            raise ValueError("角色的失败两次升级策略发生漂移: " + role)
        seen.add(role)
    if seen != set(ROLE_POLICIES):
        raise ValueError("角色映射表必须包含主会话、一级和二级")
