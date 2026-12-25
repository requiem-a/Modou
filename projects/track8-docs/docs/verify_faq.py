from pathlib import Path
import sys

if __package__:
    from .guide_io import read_nonempty_text
else:
    from guide_io import read_nonempty_text


REQUIRED = {
    "observe does not execute": "`observe` 只记录 `would-accept`",
    "human approval for irreversible actions": "真人 `approved_by` 标识",
    "verification retry and escalation": "达到重试上限仍失败时升级处理",
    "rejected delivery returns to worker": "验收未通过时，将未满足条件和审查说明关联原任务 `taskId` 并交回负责 worker",
    "rejected delivery preserves evidence": "保留本次交付与验证 evidence，修复后追加新 evidence，不覆盖旧记录",
    "delivery identifies automation origin": "交付物标明自动化来源",
    "delivery recorded on blackboard": "黑板记录 `deliver` 事件",
    "retry applies only after authorized execution": "重试流程只适用于已获授权并进入执行阶段的任务",
    "observe has no executable failure to retry": "没有执行失败可重试",
    "resume from persisted state": "从持久化任务状态继续",
    "resume includes a nonempty handoff note": "提供非空 `note` 说明接管信息",
    "resume note identifies checkpoint and blockers": "至少记录已完成阶段、待续阶段和未解决阻塞",
    "completed stages are skipped on resume": "先前完成的阶段应跳过",
    "resume runs only incomplete stages": "只续跑状态标记为未完成的阶段",
    "resume avoids replaying completed side effects": "已完成阶段的外部副作用也应跳过",
    "resume pauses on inconsistent persisted state": "持久化状态缺失或互相矛盾，先暂停恢复并核对事件记录",
    "resume does not replay effects before state confirmation": "状态未确认前不要重放建票、分派或交付等外部副作用",
    "followup routes to original worker": "按原任务 `taskId` 路由给负责该任务的 worker 会话",
    "completion binds task and dispatch attempt": "必须同时匹配 `taskId` 和当前 `dispatchId`",
    "stale attempt is rejected": "系统拒绝该报告",
    "successful unified verification transcript": "`PASS: documented command coverage`",
    "all unified checks shown": "`PASS: unit tests`",
    "static mode document scope": "`--validate-only` 仅检查文档资源、示例命令、链接和导航",
    "static mode single pass": "仅输出一行 `PASS: documented command coverage`",
    "static mode skips subprocess checks": "不会运行任务卡 JSON 校验、指南校验器或单元测试",
    "static pass is not acceptance": "静态通过不能替代完整验收",
    "delivery evidence requires full checks": "本例交付 evidence 使用默认完整验证结果",
    "transcripts describe default mode": "以下成功和失败示例均对应默认完整验证",
    "pass results go to stdout": "成功的检查会在标准输出逐项打印 `PASS`",
    "failure summary goes to stderr": "失败信息写到标准错误",
    "failed verification transcript": "`FAIL: automation FAQ`",
    "failure command and status shown": "`command: <Python解释器> docs/verify_faq.py`",
    "failure output streams shown": "`stdout:` 校验器诊断（捕获内容按原文）",
    "failure stderr stream shown": "`stderr:` 外部错误输出（捕获内容按原文）",
    "captured output trims before truncation": "先裁剪每个捕获流的末尾空白，再按字符数执行尾部截断",
    "captured trailing whitespace scope": "裁剪只移除末尾空白，流内空白保留",
    "whitespace-only streams omitted": "纯空白流按空流省略，不输出流标题或截断提示",
    "verifier startup failure code shown": "启动失败使用退出码 `127`",
    "verifier startup cause shown": "诊断还会附上 `startup error` 和底层错误信息",
    "multiline startup cause escaped": "回车和换行会显示为 `\\r`、`\\n` 转义序列",
    "captured controls are preserved": "经过上述裁剪和截断的捕获内容按原样展示，不转义其中的终端控制字符",
    "startup control characters escaped": "自身生成的启动和校验错误原因则会转义终端控制字符",
    "unicode line separators escaped": "错误原因中的 Unicode 行分隔符 U+2028 和 U+2029 会转义",
    "surrogate code points escaped": "错误原因中的孤立代理码点也以可见码点序列转义",
}
SUCCESS_TRANSCRIPT = (
    "PASS: documented command coverage",
    "PASS: task card JSON",
    "PASS: adapter guide",
    "PASS: automation FAQ",
    "PASS: unit tests",
)
FAILURE_TRANSCRIPT = (
    "`FAIL: automation FAQ`",
    "`command: <Python解释器> docs/verify_faq.py`",
    "`exit code: 1`",
    "`stdout:` 校验器诊断（捕获内容按原文）",
    "`stderr:` 外部错误输出（捕获内容按原文）",
)


def validate_faq(text):
    missing = [topic for topic, phrase in REQUIRED.items() if phrase not in text]
    if missing:
        raise ValueError(f"FAQ missing required guidance: {', '.join(missing)}")

    def quoted_block_after(introduction):
        count = text.count(introduction)
        if count != 1:
            raise ValueError(f"FAQ transcript introduction must appear exactly once: {introduction}")
        quoted = []
        for line in text.split(introduction, 1)[1].splitlines():
            stripped = line.rstrip(" \t")
            if not stripped:
                if quoted:
                    break
                continue
            indentation = len(stripped) - len(stripped.lstrip(" "))
            quote = stripped[indentation:]
            if indentation <= 3 and quote.startswith("> "):
                quoted.append(quote[2:])
            else:
                if quoted:
                    break
                raise ValueError(f"FAQ transcript block has no quoted lines after introduction: {introduction}")
        return tuple(quoted)

    success_transcript = tuple(f"`{line}`" for line in SUCCESS_TRANSCRIPT)
    if quoted_block_after("成功时，统一入口会打印完整通过清单：") != success_transcript:
        raise ValueError("FAQ success transcript order does not match unified check order")
    failure_transcript = quoted_block_after(
        "某项检查失败时，后续检查停止；例如 FAQ 校验失败会显示检查名、命令、退出码和输出流："
    )
    if failure_transcript != FAILURE_TRANSCRIPT:
        raise ValueError("FAQ failure transcript order does not match unified verification output")
    return True


def main(path=None):
    path = path or Path(__file__).with_name("automation-faq.md")
    try:
        validate_faq(read_nonempty_text(path, "automation FAQ"))
    except ValueError as error:
        print(f"FAIL: automation FAQ: {error}", file=sys.stderr)
        return 1
    print("automation FAQ OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
