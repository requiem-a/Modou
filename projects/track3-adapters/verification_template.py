"""P1 validation workflow template content."""
VERIFY_TEMPLATE = """# 自动化任务验证清单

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


def validate_verify_template(text):
    missing = [section for section in REQUIRED_SECTIONS if f"## {section}" not in text]
    missing.extend(item for item in REQUIRED_FEATURE_MAP if item not in text)
    if missing:
        raise ValueError("验证模板缺少必需流程或 feature map 内容: " + ", ".join(missing))
