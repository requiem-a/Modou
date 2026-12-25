"""Canonical automation guidance shared by all agent entry templates."""
import re
import unicodedata

GUIDANCE = """## 自动化协作

主会话是常驻 Router，只负责派活和验收；一级拆分任务，二级在隔离目录执行。
流程：触发→授权→建票→分派→执行→验证→交付→跟进；状态持久化以支持断点续跑。
默认 observe：只记录 would-accept，不建票、不执行；off：仅接受明确指令。
授权规则示例（说明性文字，不定义 CLI 配置接口）：
- observe：记录匹配的文件变化，不执行任务。
- auto：人预先限定触发来源、目标目录和验收命令；评估通过后建票并记录授权依据，再按层级分派。
执行后提供测试 evidence 和审查；失败自动打回，重试超限则升级。
交付注明自动化来源并记录黑板；后续消息直达原 worker。Watchdog 独立监控卡死，正常静默、异常通知。
"""
SPEC_REFERENCE = re.compile(r"(?<![\w./\\-])\.agent/spec\.md(?![\w./\\~-])")
CURSOR_SPEC_LINK = (
    "规范路径 `.agent/spec.md` 以目标项目根目录为基准；"
    "相对本规则文件的链接：[共享规范](../../.agent/spec.md)。"
)
SPEC_ADMISSION = """## 规范首读与登记

开始执行前先阅读 `.agent/spec.md`，读取其版本标识，并对读取的原始文件字节计算 SHA-256；通过项目共享 CLI 登记版本与哈希。登记缺失或与当前文件不符时，CLI 必须拒绝任务；登记命令/字段未提供时停止并上报，不自行编造接口。

授权示例：observe 仅记录 would-accept；auto 可在预先限定范围内执行可逆的本地编辑和测试。发布、部署、删除数据、对外发送或修改权限属于不可逆操作，必须升级并取得明确授权后再继续。"""


def has_spec_reference(text):
    """Return whether text contains the complete shared spec path token."""
    for match in SPEC_REFERENCE.finditer(text):
        neighbors = text[max(0, match.start() - 1):match.start()] + text[match.end():match.end() + 1]
        if not any(unicodedata.category(char).startswith("M") for char in neighbors):
            return True
    return False


def validate_entry(text):
    if not has_spec_reference(text) or "黑板登记" not in text:
        raise ValueError("入口必须引用规范并要求黑板登记")
    if text.count(GUIDANCE) != 1:
        raise ValueError("自动化说明缺失、重复或发生漂移")
    if text.count(SPEC_ADMISSION) != 1:
        raise ValueError("规范首读、哈希登记或授权边界缺失或发生漂移")
