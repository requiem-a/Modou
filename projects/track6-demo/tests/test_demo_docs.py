import json
import re
import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

from demo.blackboard import chain_events, verify_chain
from demo.delivery import validate_report
from demo.followup import route_followup
from demo.router import execute_acceptance
from demo.workflow import run_demo


ROOT = Path(__file__).resolve().parents[1]


class DemoDocumentationTests(unittest.TestCase):
    def test_documented_fields_match_demo_output(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        result = run_demo("auto", followup_message="字段复核")
        self.assertEqual(
            set(result),
            {"assessment", "tasks", "blackboard",
             "blackboard_jsonl", "delivery", "followup"},
        )
        for field in ("tasks", "delivery", "blackboard",
                      "blackboard_jsonl", "followup", "taskId",
                      "dispatchId", "worker", "acceptance",
                      "evidence", "delivered_at", "source"):
            self.assertIn(f"`{field}`", text)
        self.assertEqual(
            set(result["delivery"]),
            {"taskId", "dispatchId", "status", "title",
             "worker", "acceptance", "evidence", "delivered_at",
             "source"},
        )
        self.assertEqual(set(result["followup"]), {"session", "type",
                                                     "task", "msg"})
        self.assertTrue(all(
            set(event) == {"ts", "session", "type", "task",
                           "msg", "prev_hash", "hash"}
            for event in result["blackboard"]
        ))

    def test_documented_event_order_matches_blackboard(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        result = run_demo("auto", followup_message="顺序复核")
        actual = [event["type"] for event in result["blackboard"]]
        for event_type in ("trigger", "assess", "progress", "claim",
                           "test", "review", "done", "deliver",
                           "followup"):
            self.assertIn(event_type, text)
        self.assertEqual(actual[:2], ["trigger", "assess"])
        self.assertEqual(actual[-5:], ["test", "review", "done",
                                       "deliver", "followup"])
        self.assertTrue(
            all(actual.index(left) < actual.index(right)
                for left, right in (("trigger", "assess"),
                                    ("assess", "claim"),
                                    ("claim", "test"),
                                    ("test", "review"),
                                    ("review", "done"),
                                    ("done", "deliver"),
                                    ("deliver", "followup")))
        )

    def test_documented_authorization_modes_match_router(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        observe = run_demo()
        rejected = run_demo("auto", matched=False)
        off_rejected = run_demo("off", matched=False)
        off_allowed = run_demo("off", explicit=True)
        self.assertIn("observe", text)
        self.assertIn("off", text)
        self.assertIn("auto", text)
        self.assertIn("matched=False", text)
        self.assertEqual(observe["assessment"]["decision"], "would-accept")
        self.assertEqual(observe["tasks"], [])
        self.assertEqual(rejected["assessment"]["decision"], "reject")
        self.assertEqual(rejected["tasks"], [])
        self.assertEqual(off_rejected["assessment"]["decision"], "reject")
        self.assertEqual(off_rejected["tasks"], [])
        self.assertEqual(off_allowed["assessment"]["decision"], "accept")
        self.assertEqual(len(off_allowed["tasks"]), 3)

    def test_documented_boundaries_match_return_object_storage(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        result = run_demo("auto")
        self.assertIn("单进程内模拟", text)
        self.assertIn("隔离工作目录", text)
        self.assertIn("常驻 Router", text)
        self.assertIn("自动重试", text)
        self.assertIn("Watchdog", text)
        self.assertIn("JSONL 尚未追加到文件", text)
        self.assertIn(".agent/blackboard.head", text)
        self.assertIn("崩溃恢复", text)
        self.assertIn("保存在返回对象中", text)
        self.assertIsInstance(result, dict)
        self.assertNotIn("blackboard_path", result)
        self.assertNotIn("head_path", result)
        self.assertIsInstance(result["blackboard"], list)
        self.assertIsInstance(result["blackboard_jsonl"], str)
        self.assertNotIn("watchdog", result)

    def test_documented_delivery_scope_matches_task_hierarchy(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        result = run_demo("auto")
        self.assertIn("一级任务与主目标尚未汇总验收完成", text)
        self.assertIn("交付报告仅代表二级任务", text)
        self.assertIn("每次运行创建固定编号、dispatchId=1", text)
        self.assertEqual([task["level"] for task in result["tasks"]], [0, 1, 2])
        self.assertEqual([task["status"] for task in result["tasks"]],
                         ["pending", "doing", "done"])
        self.assertEqual(result["delivery"]["taskId"], result["tasks"][2]["id"])
        self.assertEqual(result["delivery"]["worker"], result["tasks"][2]["owner"])
        self.assertEqual(result["delivery"]["dispatchId"], 1)
        self.assertEqual(result["tasks"][0]["status"], "pending")
        self.assertNotEqual(result["delivery"]["taskId"], result["tasks"][0]["id"])

    def test_documented_failure_and_completion_gates_match_workflow(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        self.assertIn("验收失败保留 doing 状态和证据，不生成交付报告", text)
        self.assertIn("done 门重新核验证据并拒绝过期尝试", text)
        self.assertIn("超时记录退出码 124", text)
        self.assertIn("启动失败记录退出码 127", text)
        self.assertIn("多条验收命令逐条执行", text)
        self.assertIn("命令引号或语法解析失败记录退出码 2", text)
        self.assertIn("空或格式错误的 evidence 会进入 review 拒绝", text)
        self.assertIn("不可 JSON 序列化的 evidence 值仅使用字符串副本", text)
        self.assertIn("仅使用字符串副本", text)
        self.assertIn("原始 evidence 保持不变", text)
        self.assertIn("若对象字符串化本身失败或出现循环引用，则写入类型标记", text)
        self.assertIn("含非字符串键的映射转为有序键值对", text)
        self.assertIn("保留多组复合非有限键的插入顺序", text)
        self.assertIn("键字符串化失败时以类型标记表示", text)
        self.assertIn("复合键也按类型与字符串值记录", text)
        self.assertIn("frozenset 元素会先排序", text)
        self.assertIn("NaN/Infinity 等非有限浮点数也转为可解析标记", text)
        self.assertIn("同类型同标记键保持原插入顺序", text)
        self.assertIn("bool/int/float/Decimal/Fraction 等 Python 等价键遵循原生字典覆盖语义", text)
        self.assertIn("正负零也按相等规则覆盖", text)
        self.assertIn("Decimal NaN 与 float NaN 保留独立键", text)
        self.assertIn("Decimal 正负 Infinity 与对应 float Infinity 按相等规则覆盖", text)
        self.assertIn("NaN payload 按字符串保留", text)
        self.assertIn("signaling NaN 作为值也安全转为字符串", text)
        self.assertIn("Decimal/float 键与同名字符串键按类型隔离", text)
        self.assertIn("frozenset 元素会先按类型和值排序", text)
        self.assertIn("非有限值与字符串化失败标记混合时仍保持类型隔离", text)
        self.assertIn("复合键嵌套 Decimal payload、Infinity 与循环引用时继续保留类型标记", text)
        self.assertIn("多组映射条目的循环引用标记保持稳定", text)
        self.assertIn("循环引用标记与同名字符串键按类型隔离", text)
        self.assertIn("深层列表/元组嵌套中的非有限标记保持确定", text)
        self.assertIn("重复值与同名字符串标记计数完整", text)
        self.assertIn("更深层嵌套中同名标记与循环引用顺序稳定", text)
        self.assertIn("重复对象引用保持完整而真实循环才写入标记", text)
        self.assertIn("跨多个映射键的共享引用按插入顺序审计", text)
        self.assertIn("共享引用与循环引用交叉时仍保留各自标记", text)
        self.assertIn("Decimal payload 与正负 Infinity 混合排序稳定", text)
        self.assertIn("共享/循环映射中的 signaling NaN 始终安全字符串化", text)
        self.assertIn("和同名字符串键及共享引用保持类型与计数隔离", text)
        self.assertIn("重复共享对象中的 signaling NaN 与循环标记顺序稳定", text)
        self.assertIn("跨映射键的共享容器 JSON 转义与哈希链保持稳定", text)
        self.assertIn("容器内循环标记与 Unicode 转义同时可验证", text)
        self.assertIn("共享容器中的重复 NaN/Infinity 条目计数完整", text)
        self.assertIn("JSON 转义后哈希链仍可验证", text)
        self.assertIn("多层复合键的失败标记在重复运行中保持确定", text)
        self.assertIn("重复标记与同名字符串成员均保留并按类型排序", text)
        self.assertIn("等价 Infinity 成员遵循 frozenset 去重，NaN 成员保持独立", text)
        self.assertIn("正负 Infinity 各自按首成员类型保留", text)
        self.assertIn("构造顺序决定首类型且重复运行消息稳定", text)
        self.assertIn("共享容器在不同首类型 Infinity 顺序下仍保持重复 NaN/Infinity 条目计数、循环标记与审计消息稳定", text)
        self.assertIn("共享容器在多组复合映射键插入顺序变化时保持审计条目顺序与哈希链稳定", text)
        self.assertIn("共享容器在复合键首成员类型切换时保持 Infinity 去重类型与审计排序稳定", text)
        self.assertIn("共享容器复合键中的重复 NaN payload 按类型隔离并保持计数稳定", text)
        self.assertIn("共享容器复合键映射值中的 signaling NaN payload 与普通 NaN 重复计数及排序稳定", text)
        self.assertIn("共享容器复合键映射值中 signaling NaN 与 Infinity 混合时条目顺序和类型隔离稳定", text)
        self.assertIn("共享容器中正负 Infinity 首类型切换与 signaling NaN 审计一致", text)
        self.assertIn("共享容器重复 signaling NaN payload 与 Infinity 首类型切换组合时计数稳定", text)
        self.assertIn("共享容器多组复合键重复引用下 signaling NaN/Infinity 审计一致", text)
        self.assertIn("共享容器多组复合键引用下 signaling NaN/Infinity 与 Unicode 转义组合稳定", text)
        self.assertIn("共享容器多组复合键 Unicode 转义与重复非有限条目联合计数稳定", text)
        self.assertIn("共享容器 Unicode 转义、重复 signaling NaN payload 与 Infinity 首类型切换综合稳定", text)
        self.assertIn("共享容器综合边界下多组复合键审计插入顺序与首类型切换联合稳定", text)
        self.assertIn("共享容器综合边界多组复合键重复引用与真实循环标记顺序稳定", text)
        self.assertIn("共享容器综合边界重复对象引用与真实循环嵌套顺序稳定", text)
        self.assertIn("共享容器综合边界重复对象、真实循环与多层列表元组嵌套顺序稳定", text)
        self.assertIn("共享容器综合边界深层嵌套重复非有限计数与首类型切换稳定", text)
        self.assertIn("共享容器综合边界深层嵌套重复 signaling NaN payload 与 Unicode 转义联合稳定", text)
        self.assertIn("共享容器综合边界深层嵌套 signaling NaN、Infinity 与真实循环联合计数稳定", text)
        self.assertIn("共享容器综合边界深层嵌套首类型切换、重复引用与 Unicode 转义长期哈希稳定", text)
        self.assertIn("共享容器综合边界深层多组复合键审计消息与原始 evidence 身份保持一致", text)
        self.assertIn("共享容器综合边界中审计副本与原始 evidence 在失败重试/跟进前后的身份与消息一致性", text)
        self.assertIn("共享容器审计副本在多次失败重试后仍保持每次原始 evidence 身份隔离与消息稳定", text)
        self.assertIn("共享容器多次失败重试后追加 followup 时，历史失败审计消息与最终交付消息互不污染", text)
        self.assertIn("失败重试历史中相同共享对象被不同复合键引用时，审计消息与最终 followup 的键顺序保持稳定", text)
        self.assertIn("相同共享对象的复合键顺序在失败重试中改变时，审计消息明确反映插入顺序且最终 followup 不携带历史消息", text)
        self.assertIn("复合键顺序变化后重复失败再成功时，审计消息历史顺序与最终交付字段保持长期一致", text)
        self.assertIn("重复运行相同失败/成功尝试序列时，审计消息与交付字段（忽略交付时间）及 followup 消息保持稳定", text)
        self.assertIn("失败 evidence 后续被调用方修改时，已记录审计消息与最终交付快照保持隔离", text)
        self.assertIn("交付 evidence 的嵌套可变数据被后续修改时，交付和 followup 序列化快照保持不变", text)
        self.assertIn("build_report 复制含共享子对象的嵌套 evidence 时，交付快照保留共享关系且与输入隔离", text)
        self.assertIn("acceptance 与 evidence 交叉共享子对象时，交付快照保留跨字段别名并隔离输入", text)
        self.assertIn("验收拒绝或快照复制异常时不生成部分交付产物", text)
        self.assertIn("复制异常由 run_demo 记录 note 并完成黑板序列化，不生成部分交付或 followup", text)
        self.assertIn("delivery rejected note 对控制字符进行 JSON 转义，并为 str/repr 均失败的异常保留类型标记", text)
        self.assertIn("异常类型名或 note 内容含 Unicode 行分隔符时仍可 ASCII JSONL 往返并验证哈希链，保持单条记录", text)
        self.assertIn("异常类型名含 U+0085/U+2029 时也保持 JSONL 往返稳定", text)
        self.assertIn("note 同时含多个 Unicode 行分隔符时仍保持单条 JSONL 记录与消息完整", text)
        self.assertIn("note 含孤立代理码点时仍安全序列化并验证哈希链", text)
        self.assertIn("嵌套 evidence 的孤立代理码点在值、字符串键和复合键审计中均安全转义", text)
        self.assertIn("碰撞的孤立代理转义键仍按审计键记录保留全部映射项", text)
        self.assertIn("复合键可区分含孤立代理码点与字面转义文本，并保持重复审计消息稳定", text)
        self.assertIn("frozenset 复合键区分孤立代理成员与字面转义成员并保持顺序稳定", text)
        self.assertIn("跨插入顺序与 Python 哈希种子保持审计消息一致", text)
        self.assertIn("区分代理码点序列相同但位置不同的成员", text)
        self.assertIn("普通字符串映射键发生转义碰撞时也记录代理码点原字符位置", text)
        self.assertIn("多层碰撞映射中的共享值仍分别审计", text)
        self.assertIn("tuple 映射键保留原有 repr 字段并递归记录成员类型/代理位置", text)
        self.assertIn("按完整规范化成员记录排序", text)
        self.assertIn("tuple repr 中默认对象地址统一标为 `<address>`", text)
        self.assertIn("同一地址规范化也用于 frozenset 自定义成员", text)
        self.assertIn("字符串键即使进入碰撞映射审计也不套用对象地址规则", text)
        self.assertIn("对象自定义 `__str__` 返回的地址样式文本也原样保留", text)
        self.assertIn("保留类型名中的地址样式文本、尖括号和换行", text)
        self.assertIn("tuple repr 由递归成员 repr 拼装", text)
        self.assertIn("保留空 tuple `()`、单元素 tuple 的尾逗号及空 frozenset", text)
        self.assertIn("tuple/frozenset 子类键保留实际子类名", text)
        self.assertIn("容器子类 repr 抛错时", text)
        self.assertIn("容器子类 repr 返回非字符串时也使用同一类型标记降级", text)
        self.assertIn("容器子类 repr 返回 str 子类时按普通文本安全化", text)
        self.assertIn("str 子类重写 encode 时即使抛错或改写结果", text)
        self.assertIn("编码结果含 NUL、U+0085/U+2028/U+2029 及孤立代理时", text)
        self.assertIn("encode 覆写隔离与上述分隔符内容跨 4 个 Python 哈希种子", text)
        self.assertIn("默认对象地址规范化与 repr 的 encode 覆写隔离组合时", text)
        self.assertIn("该组合经 4 个哈希种子、3 种集合构造顺序共 12 次工作流验证", text)
        self.assertIn("成员 repr 失败时 tuple value 降级，items 继续分别保留类型标记与安全文本", text)
        self.assertIn("4 个哈希种子下共运行 16 次", text)
        self.assertIn("repr 失败留下的 test 黑板消息在后续重试成功", text)
        self.assertIn("两份 test 消息仍分别保留当时状态", text)
        self.assertIn("该恢复路径在 4 个 Python 哈希种子下复跑", text)
        self.assertIn("两个 metadata 分支若引用同一嵌套对象", text)
        self.assertIn("JSON 不保存 Python 对象身份，followup 校验按报告结构内容匹配", text)
        self.assertIn("4 个哈希种子恢复回归分别断言内存报告保留并隔离别名", text)
        self.assertIn("交付快照保留跨字段别名并与输入隔离", text)
        self.assertIn("分别修改 acceptance 或 evidence 的 metadata 会被拒绝", text)
        self.assertIn("跟进仍须匹配最新 deliver 记录", text)
        self.assertIn("合法恢复跟进可追加到重载黑板，历史 JSONL 前缀逐字不变", text)
        self.assertIn("重写 encode 返回的 str、bytes 子类或长度异常对象", text)
        self.assertIn("str 子类 repr 与代理成员在 4 个 Python 哈希种子", text)
        self.assertIn("2000 字符限制只用于命令 output_tail", text)
        self.assertIn("blackboard_jsonl 仍保持 ASCII 且每个事件单行", text)
        self.assertIn("重复运行同一组控制字符/代理成员时", text)
        self.assertIn("4 个 Python 哈希种子与 3 种 frozenset 构造顺序", text)
        self.assertIn("repr 成功返回含换行、U+2028/U+2029 或孤立代理时", text)
        self.assertIn("成功 repr 的 frozenset 子类也在多种 Python 哈希种子", text)
        self.assertIn("tuple 中重复引用同一对象或相同代理/control 字符串时", text)
        self.assertIn("重复成员的成功 repr 在 4 个 Python 哈希种子下复跑时", text)
        self.assertIn("逐项比较 tuple/frozenset 的完整 repr value 与 items", text)
        self.assertIn("同一对象重复出现在 tuple 与 frozenset 的嵌套路径时", text)
        self.assertIn("混合成员条目按类型和值完整排序", text)
        self.assertIn("正负 Infinity 与重复 NaN 的原始成员计数与审计条目数一致", text)
        self.assertIn("bytes 或其他类型的 stdout/stderr 安全转换", text)
        evidence = [{"cmd": "python3 -m unittest discover -s demo/sample_tests",
                     "exit": 1, "output_tail": "FAILED"}]
        with patch("demo.workflow.execute_acceptance", return_value=evidence):
            failed = run_demo("auto")
        self.assertEqual(failed["tasks"][2]["status"], "doing")
        self.assertEqual(failed["tasks"][2]["evidence"], evidence)
        self.assertIsNone(failed["delivery"])
        self.assertFalse(any(event["type"] == "done"
                             for event in failed["blackboard"]))
        from demo.router import verify_task as real_verify_task
        def supersede_attempt(task, evidence):
            return real_verify_task({**task, "dispatchId": 2}, evidence)
        with patch("demo.workflow.verify_task", side_effect=supersede_attempt):
            stale = run_demo("auto")
        self.assertEqual(stale["tasks"][2]["status"], "review")
        self.assertIsNone(stale["delivery"])
        self.assertFalse(any(event["type"] == "done"
                             for event in stale["blackboard"]))

    def test_documented_followup_route_requires_done_delivery(self):
        from demo.followup import route_followup
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        self.assertIn("路由目标直接为原二级 worker", text)
        self.assertIn("不连接外部消息服务", text)
        failed_evidence = [{"cmd": "python3 -m unittest discover -s demo/sample_tests",
                            "exit": 1, "output_tail": "FAILED"}]
        with patch("demo.workflow.execute_acceptance", return_value=failed_evidence):
            failed = run_demo("auto", followup_message="修复后重试")
        self.assertIsNone(failed["delivery"])
        self.assertIsNone(failed["followup"])
        self.assertFalse(any(event["type"] == "followup"
                             for event in failed["blackboard"]))
        success = run_demo("auto", followup_message="复核")
        routed = success["followup"]
        self.assertEqual(routed["session"], success["delivery"]["worker"])
        self.assertEqual(routed["task"], success["delivery"]["taskId"])
        self.assertEqual(json.loads(routed["msg"])["dispatchId"],
                         success["delivery"]["dispatchId"])
        with self.assertRaises(ValueError):
            route_followup(success["delivery"], "  ",
                           task=success["tasks"][2],
                           blackboard=success["blackboard"])

    def test_documented_jsonl_ascii_escape_preserves_line_boundaries(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        self.assertIn("使用 ASCII 转义表示中文和 Unicode 行分隔符", text)
        message = "第一段\u0085第二段\u2028第三段\u2029第四段\n尾部"
        result = run_demo("auto", followup_message=message)
        jsonl = result["blackboard_jsonl"]
        self.assertIn("\\u2028", jsonl)
        self.assertIn("\\u2029", jsonl)
        self.assertNotIn("\u2028", jsonl)
        self.assertNotIn("\u2029", jsonl)
        rows = [json.loads(line) for line in jsonl.splitlines()]
        self.assertEqual(rows, result["blackboard"])
        self.assertEqual(json.loads(rows[-1]["msg"])["message"], message)


    def test_shell_commands_match_supported_test_entries(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        blocks = re.findall(r"```bash\n(.*?)\n```", text, re.DOTALL)
        self.assertGreaterEqual(len(blocks), 2, "DEMO.md shell blocks missing")
        commands = blocks[0].splitlines()
        self.assertEqual(
            commands,
            [
                "python3 -m unittest discover -s tests",
                "python3 -m unittest discover -s demo/sample_tests",
            ],
        )
        self.assertIn("python3 - <<'PY'", blocks[1])
        self.assertIn("run_demo(\"auto\"", blocks[1])

    def test_jsonl_recovery_documented_block_runs(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"## 从 JSONL 恢复跟进\n.*?```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text, re.DOTALL)
        self.assertIsNotNone(match, "DEMO.md recovery block missing")
        completed = subprocess.run(
            [sys.executable, "-c", match.group(1)], cwd=ROOT,
            text=True, capture_output=True, timeout=30)
        self.assertEqual(completed.returncode, 0, completed.stderr or completed.stdout)
        result = json.loads(completed.stdout)
        previous = [json.loads(line) for line in result["original_jsonl"].splitlines()]
        rows = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertTrue(result["blackboard_jsonl"].isascii())
        self.assertTrue(result["blackboard_jsonl"].startswith(result["original_jsonl"] + "\n"))
        self.assertEqual(rows[:-1], previous)
        self.assertTrue(verify_chain(previous))
        self.assertTrue(verify_chain(rows))
        self.assertEqual(rows[-1]["prev_hash"], previous[-1]["hash"])
        self.assertEqual([row["type"] for row in rows].count("test"), 1)
        self.assertEqual([row["type"] for row in rows].count("deliver"), 1)
        self.assertEqual(result["task"]["status"], "done")
        self.assertTrue(validate_report(result["delivery"]))
        self.assertEqual(json.loads(previous[-1]["msg"]), result["delivery"])
        self.assertEqual(result["followup"],
                         {key: rows[-1][key] for key in ("session", "type", "task", "msg")})
        self.assertEqual(result["followup"]["session"], result["task"]["owner"])
        self.assertEqual(json.loads(rows[-1]["msg"]), {
            "taskId": result["task"]["id"], "dispatchId": result["task"]["dispatchId"],
            "message": "恢复后复核交付",
        })

    def test_jsonl_recovery_example_rejects_missing_delivery_and_stale_dispatch(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"## 从 JSONL 恢复跟进\n.*?```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text, re.DOTALL)
        self.assertIsNotNone(match, "DEMO.md recovery block missing")
        original = run_demo("auto")
        for case, message in (
                ("missing-delivery", "^recovery requires a recorded delivery$"),
                ("stale-dispatch", "delivery must match the current done task")):
            with self.subTest(case=case):
                snapshot = json.loads(json.dumps(original))
                if case == "missing-delivery":
                    self.assertEqual(snapshot["blackboard"][-1]["type"], "deliver")
                    snapshot["blackboard"] = snapshot["blackboard"][:-1]
                    snapshot["blackboard_jsonl"] = "\n".join(
                        snapshot["blackboard_jsonl"].splitlines()[:-1])
                    snapshot["delivery"] = None
                else:
                    snapshot["tasks"][2]["dispatchId"] += 1
                records = [json.loads(line) for line in snapshot["blackboard_jsonl"].splitlines()]
                self.assertEqual(records, snapshot["blackboard"])
                self.assertTrue(verify_chain(records))
                before = json.loads(json.dumps(snapshot))
                with patch("demo.workflow.run_demo", return_value=snapshot) as demo, \
                     patch("demo.workflow.execute_acceptance") as execute, \
                     patch("demo.blackboard.chain_events") as append, \
                     patch("builtins.print") as output:
                    with self.assertRaisesRegex(ValueError, message):
                        exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                    demo.assert_called_once_with("auto")
                    execute.assert_not_called()
                    append.assert_not_called()
                    output.assert_not_called()
                self.assertEqual(snapshot, before)

    @staticmethod
    def _recovery_snapshot(previous, recovered):
        task = recovered["task"]
        return json.loads(json.dumps({
            **previous,
            "tasks": [task if row["id"] == task["id"] else row for row in previous["tasks"]],
            "delivery": recovered["delivery"], "followup": recovered["followup"],
            "blackboard": [json.loads(line) for line in recovered["blackboard_jsonl"].splitlines()],
            "blackboard_jsonl": recovered["blackboard_jsonl"],
        }))

    def _execute_recovery(self, script, snapshot, report, *, error=None):
        result = None
        with patch("demo.workflow.run_demo", return_value=snapshot) as demo, \
             patch("demo.workflow.execute_acceptance") as execute, \
             patch("demo.followup.route_followup", wraps=route_followup) as route, \
             patch("demo.blackboard.chain_events", wraps=chain_events) as append, \
             patch("builtins.print") as output:
            if error is None:
                exec(script, {})
                append.assert_called_once()
                output.assert_called_once()
                result = json.loads(output.call_args.args[0])
            else:
                with self.assertRaisesRegex(ValueError, error):
                    exec(script, {})
                append.assert_not_called()
                output.assert_not_called()
            demo.assert_called_once_with("auto")
            execute.assert_not_called()
            route.assert_called_once_with(report, "恢复后复核交付",
                                          task=snapshot["tasks"][2], blackboard=snapshot["blackboard"])
        return result

    def test_jsonl_recovery_selects_latest_delivery_for_current_task(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"## 从 JSONL 恢复跟进\n.*?```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text, re.DOTALL)
        self.assertIsNotNone(match, "DEMO.md recovery block missing")
        script = compile(match.group(1), str(ROOT / "DEMO.md"), "exec")
        original = run_demo("auto")
        current = {**original["delivery"], "dispatchId": 2}
        foreign = {**original["delivery"], "taskId": "T-0003",
                   "worker": "二级-开发-02", "dispatchId": 3}
        self.assertTrue(validate_report(current))
        self.assertTrue(validate_report(foreign))

        def delivery_event(report):
            return {"ts": original["blackboard"][-1]["ts"], "type": "deliver",
                    "session": report["worker"], "task": report["taskId"],
                    "msg": json.dumps(report, ensure_ascii=False)}

        errors = {
            "foreign-only": "^recovery requires a recorded delivery$",
            "foreign-followup-only": "^recovery requires a recorded delivery$",
            "foreign-event-current-report": "^recovery requires a recorded delivery$",
            "report-in-note": "^recovery requires a recorded delivery$",
            "report-in-handoff": "^recovery requires a recorded delivery$",
            "history-only-matches": "^delivery must match the current done task and worker$",
            "followup-before-mismatched-delivery": "^delivery must match the current done task and worker$",
            "wrong-latest-session": "^report must match the latest recorded delivery$",
            "same-attempt-wrong-session": "^report must match the latest recorded delivery$",
            "wrong-report-task": "^delivery must match the current done task and worker$",
        }
        for case, reports in (("foreign-first", (foreign, current)),
                              ("foreign-last", (current, foreign)),
                              ("later-note", (current, foreign)),
                              ("later-handoff", (current, foreign)),
                              ("later-note-text", (current, foreign)),
                              ("later-handoff-text", (current, foreign)),
                              ("existing-followup", (current, foreign)),
                              ("followup-before-mismatched-delivery", (current, foreign)),
                              ("foreign-followup", (current, foreign)),
                              ("foreign-followup-only", (foreign,)),
                              ("wrong-latest-session", (current, foreign)),
                              ("same-attempt-wrong-session", (current, current, foreign)),
                              ("wrong-report-task", (current, foreign)),
                              ("foreign-event-current-report", (current, foreign)),
                              ("report-in-note", (current, foreign)),
                              ("report-in-handoff", (current, foreign)),
                              ("history-only-matches", (current, foreign)),
                              ("foreign-only", (foreign,))):
            with self.subTest(case=case):
                snapshot = json.loads(json.dumps(original))
                if case != "history-only-matches":
                    snapshot["tasks"][2]["dispatchId"] = 2
                    snapshot["delivery"] = current
                no_target_delivery = case in (
                    "foreign-only", "foreign-followup-only", "foreign-event-current-report",
                    "report-in-note", "report-in-handoff")
                prefix = original["blackboard"][:-1] if no_target_delivery else original["blackboard"]
                appended = [delivery_event(report) for report in reports]
                if case.startswith("later-"):
                    later_report = {**current, "dispatchId": 3}
                    later_event = {**delivery_event(later_report), "type": case.split("-")[1]}
                    if case.endswith("-text"):
                        later_event["msg"] = "交付后的普通消息：\n继续复核\u2028不含报告 JSON"
                    appended.append(later_event)
                if case == "foreign-event-current-report":
                    appended[0]["task"] = foreign["taskId"]
                if case in ("report-in-note", "report-in-handoff"):
                    appended[0]["type"] = case.removeprefix("report-in-")
                if case == "wrong-report-task":
                    appended[0]["msg"] = json.dumps({**current, "taskId": foreign["taskId"]})
                if case in ("wrong-latest-session", "same-attempt-wrong-session"):
                    latest_target = next(row for row in reversed(appended)
                                         if row["task"] == current["taskId"])
                    latest_target["session"] = foreign["worker"]
                records = chain_events([*prefix, *appended])
                self.assertIsNotNone(records)
                if case in ("existing-followup", "foreign-followup", "foreign-followup-only",
                            "followup-before-mismatched-delivery"):
                    followup_report = foreign if case.startswith("foreign-") else current
                    followup_task = {**snapshot["tasks"][2], "id": followup_report["taskId"],
                                     "owner": followup_report["worker"],
                                     "dispatchId": followup_report["dispatchId"]}
                    previous_followup = route_followup(
                        followup_report, "已有跟进：复核交付", task=followup_task, blackboard=records)
                    self.assertEqual(previous_followup["session"], followup_report["worker"])
                    self.assertEqual(previous_followup["task"], followup_report["taskId"])
                    self.assertEqual(json.loads(previous_followup["msg"])["dispatchId"],
                                     followup_report["dispatchId"])
                    records = chain_events([*records, {"ts": records[-1]["ts"], **previous_followup}])
                    self.assertIsNotNone(records)
                if case == "followup-before-mismatched-delivery":
                    mismatched_report = {**current, "dispatchId": current["dispatchId"] + 1}
                    records = chain_events([*records, delivery_event(mismatched_report)])
                    self.assertIsNotNone(records)
                    self.assertTrue(validate_report(mismatched_report))
                    self.assertEqual({key: records[-2][key] for key in previous_followup},
                                     previous_followup)
                    self.assertEqual(json.loads(records[-2]["msg"])["dispatchId"],
                                     snapshot["tasks"][2]["dispatchId"])
                    self.assertEqual(json.loads(records[-1]["msg"]), mismatched_report)
                    self.assertTrue(any(row["type"] == "deliver" and row["task"] == current["taskId"]
                                        and json.loads(row["msg"]) == current for row in records[:-1]))
                    self.assertNotEqual(mismatched_report["dispatchId"],
                                        snapshot["tasks"][2]["dispatchId"])
                self.assertTrue(verify_chain(records))
                self.assertEqual(records[:len(prefix)], prefix)
                snapshot["blackboard"] = records
                snapshot["blackboard_jsonl"] = "\n".join(
                    json.dumps(row, ensure_ascii=True) for row in records)
                if case.startswith("later-"):
                    self.assertEqual(records[-1]["task"], snapshot["tasks"][2]["id"])
                    self.assertEqual(records[-1]["type"], case.split("-")[1])
                    self.assertEqual(records[-1]["session"], current["worker"])
                    if case.endswith("-text"):
                        with self.assertRaises(json.JSONDecodeError):
                            json.loads(records[-1]["msg"])
                    else:
                        latest_report = json.loads(records[-1]["msg"])
                        self.assertTrue(validate_report(latest_report))
                        self.assertNotEqual(latest_report["dispatchId"], snapshot["tasks"][2]["dispatchId"])
                if case in ("foreign-event-current-report", "report-in-note", "report-in-handoff"):
                    task = snapshot["tasks"][2]
                    candidate_event = records[len(prefix)]
                    payload = json.loads(candidate_event["msg"])
                    self.assertEqual(payload, current)
                    self.assertTrue(validate_report(payload))
                    self.assertEqual(payload["taskId"], task["id"])
                    self.assertEqual(payload["dispatchId"], task["dispatchId"])
                    self.assertEqual(payload["worker"], task["owner"])
                    self.assertEqual(candidate_event["session"], task["owner"])
                    if case == "foreign-event-current-report":
                        self.assertNotEqual(candidate_event["task"], task["id"])
                    else:
                        self.assertEqual(candidate_event["task"], task["id"])
                        self.assertEqual(candidate_event["type"], case.removeprefix("report-in-"))
                    self.assertFalse(any(row["type"] == "deliver" and row["task"] == task["id"]
                                         for row in records))
                if case == "wrong-report-task":
                    task = snapshot["tasks"][2]
                    latest_event = next(row for row in reversed(records)
                                        if row["type"] == "deliver" and row["task"] == task["id"])
                    mismatched = json.loads(latest_event["msg"])
                    self.assertTrue(validate_report(mismatched))
                    self.assertEqual(latest_event["session"], task["owner"])
                    self.assertEqual(mismatched["worker"], task["owner"])
                    self.assertEqual(mismatched["dispatchId"], task["dispatchId"])
                    self.assertEqual(mismatched["acceptance"], task["acceptance"])
                    self.assertEqual(mismatched["evidence"], task["evidence"])
                    self.assertEqual(mismatched["taskId"], foreign["taskId"])
                    self.assertNotEqual(mismatched["taskId"], latest_event["task"])
                if case == "history-only-matches":
                    target_reports = [json.loads(row["msg"]) for row in records
                                      if row["type"] == "deliver"
                                      and row["task"] == snapshot["tasks"][2]["id"]]
                    self.assertEqual(target_reports[0], snapshot["delivery"])
                    self.assertEqual(target_reports[0]["dispatchId"],
                                     snapshot["tasks"][2]["dispatchId"])
                    self.assertEqual(target_reports[-1], current)
                    self.assertNotEqual(target_reports[-1]["dispatchId"],
                                        snapshot["tasks"][2]["dispatchId"])
                if case in ("wrong-latest-session", "same-attempt-wrong-session"):
                    task = snapshot["tasks"][2]
                    latest_event = next(row for row in reversed(records)
                                        if row["type"] == "deliver" and row["task"] == task["id"])
                    self.assertEqual(json.loads(latest_event["msg"]), current)
                    self.assertEqual(task["owner"], current["worker"])
                    self.assertEqual(task["acceptance"], current["acceptance"])
                    self.assertEqual(task["evidence"], current["evidence"])
                    self.assertEqual(task["status"], "done")
                    self.assertNotEqual(latest_event["session"], task["owner"])
                    if case == "same-attempt-wrong-session":
                        previous_target = records[len(prefix)]
                        self.assertEqual(previous_target["session"], task["owner"])
                        self.assertEqual(previous_target["task"], task["id"])
                        self.assertEqual(previous_target["msg"], latest_event["msg"])
                        self.assertEqual(json.loads(previous_target["msg"])["dispatchId"],
                                         task["dispatchId"])
                before = json.loads(json.dumps(snapshot))
                with patch("demo.workflow.run_demo", return_value=snapshot) as demo, \
                     patch("demo.workflow.execute_acceptance") as execute, \
                     patch("demo.followup.route_followup", wraps=route_followup) as route, \
                     patch("demo.blackboard.chain_events", wraps=chain_events) as append, \
                     patch("builtins.print") as output:
                    if case in errors:
                        with self.assertRaisesRegex(ValueError, errors[case]):
                            exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                        append.assert_not_called()
                        output.assert_not_called()
                    else:
                        exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                        append.assert_called_once()
                        output.assert_called_once()
                        result = json.loads(output.call_args.args[0])
                        self.assertEqual(result["task"], snapshot["tasks"][2])
                        self.assertEqual(result["delivery"], current)
                        self.assertEqual(result["followup"]["type"], "followup")
                        self.assertEqual(result["followup"]["session"], current["worker"])
                        self.assertEqual(result["followup"]["task"], current["taskId"])
                        self.assertEqual(json.loads(result["followup"]["msg"])["dispatchId"], 2)
                        resumed = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                        self.assertEqual(resumed[:-1], records)
                        self.assertTrue(verify_chain(resumed))
                        self.assertTrue(result["blackboard_jsonl"].isascii())
                        self.assertTrue(result["blackboard_jsonl"].startswith(snapshot["blackboard_jsonl"] + "\n"))
                        if case in ("existing-followup", "foreign-followup"):
                            previous = [row for row in records if row["type"] == "followup"]
                            followups = [row for row in resumed if row["type"] == "followup"]
                            self.assertEqual(previous, [records[-1]])
                            self.assertEqual(followups, [*previous, resumed[-1]])
                            self.assertEqual({key: resumed[-1][key] for key in result["followup"]},
                                             result["followup"])
                            if case == "foreign-followup":
                                self.assertNotEqual(previous[0]["task"], result["followup"]["task"])
                                self.assertNotEqual(previous[0]["session"], result["followup"]["session"])
                    demo.assert_called_once_with("auto")
                    execute.assert_not_called()
                    if no_target_delivery:
                        route.assert_not_called()
                    else:
                        route.assert_called_once()
                        if case.startswith("later-") or case in ("existing-followup", "foreign-followup"):
                            self.assertEqual(route.call_args.args[0], current)
                        if case == "followup-before-mismatched-delivery":
                            self.assertEqual(route.call_args.args[0], mismatched_report)
                            self.assertNotEqual(route.call_args.args[0], current)
                self.assertEqual(snapshot, before)

                if case not in ("wrong-latest-session", "followup-before-mismatched-delivery"):
                    continue
                rejected_event = next(row for row in reversed(records)
                                      if row["type"] == "deliver" and row["task"] == current["taskId"])
                repaired = json.loads(json.dumps(snapshot))
                repaired_rows = chain_events([*records, delivery_event(current)])
                self.assertIsNotNone(repaired_rows)
                self.assertEqual(repaired_rows[:-1], records)
                repaired["blackboard"] = repaired_rows
                repaired["blackboard_jsonl"] = "\n".join(
                    json.dumps(row, ensure_ascii=True) for row in repaired_rows)
                repaired_before = json.loads(json.dumps(repaired))
                result = self._execute_recovery(script, repaired, current)
                resumed = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                self.assertEqual(len(resumed), len(records) + 2)
                self.assertEqual(resumed[:-1], repaired_rows)
                self.assertIn(rejected_event, resumed[:-2])
                self.assertEqual(resumed[-2]["session"], current["worker"])
                self.assertEqual(json.loads(resumed[-2]["msg"]), current)
                self.assertEqual(resumed[-1]["type"], "followup")
                self.assertEqual(result["task"], repaired["tasks"][2])
                self.assertEqual(result["delivery"], current)
                self.assertEqual(result["followup"]["type"], "followup")
                self.assertEqual(result["followup"]["session"], current["worker"])
                self.assertEqual(result["followup"]["task"], current["taskId"])
                self.assertEqual(json.loads(result["followup"]["msg"]), {
                    "taskId": current["taskId"], "dispatchId": current["dispatchId"],
                    "message": "恢复后复核交付",
                })
                self.assertTrue(verify_chain(resumed))
                self.assertTrue(result["blackboard_jsonl"].isascii())
                self.assertEqual(result["original_jsonl"], repaired["blackboard_jsonl"])
                self.assertTrue(result["blackboard_jsonl"].startswith(repaired["blackboard_jsonl"] + "\n"))
                if case == "followup-before-mismatched-delivery":
                    historical_followups = [row for row in records if row["type"] == "followup"]
                    self.assertEqual(historical_followups, [records[-2]])
                    self.assertEqual(json.loads(rejected_event["msg"]), mismatched_report)
                    self.assertEqual([row for row in resumed if row["type"] == "followup"],
                                     [*historical_followups, resumed[-1]])
                self.assertEqual(repaired, repaired_before)
                self.assertEqual(snapshot, before)

    def test_jsonl_recovery_continues_after_repair_and_worker_takeover(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"## 从 JSONL 恢复跟进\n.*?```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text, re.DOTALL)
        self.assertIsNotNone(match, "DEMO.md recovery block missing")
        script = compile(match.group(1), str(ROOT / "DEMO.md"), "exec")
        original = run_demo("auto", followup_message="已有跟进：复核交付")
        current = original["delivery"]
        foreign = {**current, "taskId": "T-0003", "worker": "二级-开发-02", "dispatchId": 3}

        def delivery_event(report):
            return {"ts": original["blackboard"][-1]["ts"], "type": "deliver",
                    "session": report["worker"], "task": report["taskId"],
                    "msg": json.dumps(report, ensure_ascii=False)}

        mismatched_report = {**current, "dispatchId": current["dispatchId"] + 1}
        snapshot = json.loads(json.dumps(original))
        records = chain_events([*snapshot["blackboard"], delivery_event(foreign),
                                delivery_event(mismatched_report)])
        self.assertIsNotNone(records)
        self.assertTrue(verify_chain(records))
        rejected_event = records[-1]
        snapshot["blackboard"] = records
        snapshot["blackboard_jsonl"] = "\n".join(json.dumps(row, ensure_ascii=True) for row in records)
        before = json.loads(json.dumps(snapshot))
        mismatch_error = "^delivery must match the current done task and worker$"
        self.assertIsNone(self._execute_recovery(script, snapshot, mismatched_report, error=mismatch_error))
        self.assertEqual(snapshot, before)
        repaired = json.loads(json.dumps(snapshot))
        repaired_rows = chain_events([*records, delivery_event(current)])
        self.assertIsNotNone(repaired_rows)
        self.assertEqual(repaired_rows[:-1], records)
        repaired["blackboard"] = repaired_rows
        repaired["blackboard_jsonl"] = "\n".join(json.dumps(row, ensure_ascii=True) for row in repaired_rows)
        repaired_before = json.loads(json.dumps(repaired))
        result = self._execute_recovery(script, repaired, current)
        resumed = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
        self.assertEqual(resumed[:-1], repaired_rows)
        self.assertEqual([row for row in resumed if row["type"] == "followup"],
                         [original["blackboard"][-1], resumed[-1]])
        self.assertTrue(verify_chain(resumed))
        self.assertEqual(repaired, repaired_before)
        self.assertEqual(snapshot, before)
        for history_count, attempt in ((2, "same"), (3, "same"),
                                       (4, "pending"), (4, "delivered"),
                                       (5, "reassigned-wrong-worker"), (5, "reassigned"),
                                       (6, "same"), (7, "same"),
                                       (8, "stale-owner"), (8, "same")):
            with self.subTest(history_followups=history_count, attempt=attempt):
                result_before = json.loads(json.dumps(result))
                replay = self._recovery_snapshot(repaired, result)
                self.assertEqual(replay["blackboard"], resumed)
                expected_report = result["delivery"]
                if attempt == "stale-owner":
                    replay["tasks"][2]["owner"] = current["worker"]
                    self.assertTrue(validate_report(expected_report))
                    self.assertNotEqual(expected_report["worker"], replay["tasks"][2]["owner"])
                    self.assertEqual({**replay["tasks"][2], "owner": result["task"]["owner"]},
                                     result["task"])
                elif attempt != "same":
                    advanced_report = {**expected_report, "dispatchId": max(
                        expected_report["dispatchId"], mismatched_report["dispatchId"]) + 1}
                    replay["tasks"][2]["dispatchId"] = advanced_report["dispatchId"]
                    if attempt.startswith("reassigned"):
                        replay["tasks"][2]["owner"] = foreign["worker"]
                        self.assertNotEqual(expected_report["worker"], foreign["worker"])
                        if attempt == "reassigned":
                            advanced_report["worker"] = foreign["worker"]
                        else:
                            self.assertNotEqual(advanced_report["worker"], replay["tasks"][2]["owner"])
                    self.assertTrue(validate_report(advanced_report))
                    if attempt != "pending":
                        expected_report = advanced_report
                        replay["delivery"] = advanced_report
                        replay_rows = chain_events([*resumed, delivery_event(advanced_report)])
                        self.assertIsNotNone(replay_rows)
                        self.assertEqual(replay_rows[:-1], resumed)
                        replay["blackboard"] = replay_rows
                        replay["blackboard_jsonl"] = "\n".join(
                            json.dumps(row, ensure_ascii=True) for row in replay_rows)
                replay_before = json.loads(json.dumps(replay))
                previous_followups = [row for row in replay["blackboard"] if row["type"] == "followup"]
                self.assertEqual(len(previous_followups), history_count)
                if attempt == "stale-owner":
                    self.assertEqual([row["session"] for row in previous_followups],
                                     [current["worker"]] * 5
                                     + [foreign["worker"]] * (history_count - 5))
                expected_error = (mismatch_error
                                  if attempt in ("pending", "reassigned-wrong-worker", "stale-owner")
                                  else None)
                repeated = self._execute_recovery(script, replay, expected_report, error=expected_error)
                self.assertEqual(replay, replay_before)
                self.assertEqual(result, result_before)
                self.assertEqual(repaired, repaired_before)
                self.assertEqual(snapshot, before)
                if expected_error is not None:
                    continue
                next_rows = [json.loads(line) for line in repeated["blackboard_jsonl"].splitlines()]
                self.assertEqual(next_rows[:-1], replay["blackboard"])
                self.assertEqual(next_rows[:len(resumed)], resumed)
                self.assertEqual([row for row in next_rows if row["type"] == "followup"],
                                 [*previous_followups, next_rows[-1]])
                self.assertEqual({key: next_rows[-1][key] for key in repeated["followup"]},
                                 repeated["followup"])
                if attempt in ("delivered", "reassigned"):
                    self.assertEqual(len(next_rows), len(resumed) + 2)
                    if attempt == "delivered":
                        self.assertEqual([json.loads(row["msg"])["dispatchId"] for row in previous_followups],
                                         [current["dispatchId"]] * history_count)
                    else:
                        self.assertEqual([row["session"] for row in previous_followups],
                                         [current["worker"]] * history_count)
                        self.assertNotEqual(repeated["followup"]["session"], current["worker"])
                    self.assertNotEqual(repeated["followup"], result["followup"])
                    self.assertEqual(json.loads(repeated["followup"]["msg"]), {
                        "taskId": advanced_report["taskId"], "dispatchId": advanced_report["dispatchId"],
                        "message": "恢复后复核交付",
                    })
                    self.assertEqual(repeated["followup"]["session"], advanced_report["worker"])
                    self.assertEqual(repeated["followup"]["task"], advanced_report["taskId"])
                else:
                    self.assertEqual(len(next_rows), len(resumed) + 1)
                    self.assertEqual(repeated["followup"], result["followup"])
                    if expected_report["worker"] == foreign["worker"]:
                        self.assertEqual([row["session"] for row in previous_followups],
                                         [current["worker"]] * 5
                                         + [foreign["worker"]] * (history_count - 5))
                        self.assertEqual(repeated["followup"]["session"], foreign["worker"])
                        self.assertEqual(json.loads(repeated["followup"]["msg"])["dispatchId"],
                                         expected_report["dispatchId"])
                self.assertEqual(repeated["task"], replay["tasks"][2])
                self.assertEqual(repeated["delivery"], expected_report)
                self.assertIn(rejected_event, next_rows)
                self.assertTrue(verify_chain(next_rows))
                self.assertTrue(repeated["blackboard_jsonl"].isascii())
                self.assertEqual(repeated["original_jsonl"], replay["blackboard_jsonl"])
                self.assertTrue(repeated["blackboard_jsonl"].startswith(replay["blackboard_jsonl"] + "\n"))
                resumed, result = next_rows, repeated

    def test_jsonl_recovery_rejects_malformed_latest_delivery_without_fallback(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"## 从 JSONL 恢复跟进\n.*?```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text, re.DOTALL)
        self.assertIsNotNone(match, "DEMO.md recovery block missing")
        original = run_demo("auto")
        for malformed in ("", '{"taskId":', "not json"):
            with self.subTest(latest_msg=malformed):
                snapshot = json.loads(json.dumps(original))
                old_delivery = snapshot["blackboard"][-1]
                self.assertEqual(old_delivery["type"], "deliver")
                self.assertEqual(json.loads(old_delivery["msg"]), snapshot["delivery"])
                self.assertTrue(validate_report(snapshot["delivery"]))
                self.assertEqual(snapshot["delivery"]["dispatchId"],
                                 snapshot["tasks"][2]["dispatchId"])
                records = chain_events([
                    *snapshot["blackboard"], {**old_delivery, "msg": malformed}])
                self.assertIsNotNone(records)
                self.assertTrue(verify_chain(records))
                self.assertEqual(records[:-1], snapshot["blackboard"])
                snapshot["blackboard"] = records
                snapshot["blackboard_jsonl"] = "\n".join(
                    json.dumps(row, ensure_ascii=True) for row in records)
                before = json.loads(json.dumps(snapshot))
                with patch("demo.workflow.run_demo", return_value=snapshot) as demo, \
                     patch("demo.workflow.execute_acceptance") as execute, \
                     patch("demo.followup.route_followup") as route, \
                     patch("demo.blackboard.chain_events") as append, \
                     patch("builtins.print") as output:
                    with self.assertRaises(json.JSONDecodeError):
                        exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                    demo.assert_called_once_with("auto")
                    execute.assert_not_called()
                    route.assert_not_called()
                    append.assert_not_called()
                    output.assert_not_called()
                self.assertEqual(snapshot, before)
                self.assertTrue(verify_chain(snapshot["blackboard"]))

    def test_jsonl_recovery_rejects_latest_report_schema_or_evidence_without_fallback(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"## 从 JSONL 恢复跟进\n.*?```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text, re.DOTALL)
        self.assertIsNotNone(match, "DEMO.md recovery block missing")
        original = run_demo("auto")
        report = original["delivery"]
        missing_fragment = "__MISSING_RECOVERY_ACCEPTANCE_FRAGMENT__"
        self.assertNotIn(missing_fragment, report["evidence"][0]["output_tail"])
        for case, invalid in (
                ("null", None), ("array", []), ("missing-fields", {}),
                ("not-done", {**original["delivery"], "status": "review"}),
                ("no-evidence", {**original["delivery"], "evidence": []}),
                ("wrong-command", {**report, "evidence": [
                    {**report["evidence"][0], "cmd": "unexpected command"}]}),
                ("wrong-exit", {**report, "evidence": [
                    {**report["evidence"][0], "exit": 1}]}),
                ("missing-output", {**report, "acceptance": [
                    {**report["acceptance"][0], "expect_contains": missing_fragment}]})):
            with self.subTest(case=case):
                snapshot = json.loads(json.dumps(original))
                previous = snapshot["blackboard"][-1]
                self.assertEqual(json.loads(previous["msg"]), snapshot["delivery"])
                self.assertTrue(validate_report(snapshot["delivery"]))
                self.assertFalse(validate_report(invalid))
                latest_msg = json.dumps(invalid, ensure_ascii=True)
                self.assertEqual(json.loads(latest_msg), invalid)
                records = chain_events([
                    *snapshot["blackboard"], {**previous, "msg": latest_msg}])
                self.assertIsNotNone(records)
                self.assertTrue(verify_chain(records))
                self.assertEqual(records[:-1], snapshot["blackboard"])
                snapshot["blackboard"] = records
                snapshot["blackboard_jsonl"] = "\n".join(
                    json.dumps(row, ensure_ascii=True) for row in records)
                before = json.loads(json.dumps(snapshot))
                with patch("demo.workflow.run_demo", return_value=snapshot) as demo, \
                     patch("demo.workflow.execute_acceptance") as execute, \
                     patch("demo.followup.route_followup", wraps=route_followup) as route, \
                     patch("demo.blackboard.chain_events") as append, \
                     patch("builtins.print") as output:
                    with self.assertRaisesRegex(ValueError, "^follow-up requires a valid delivery report$"):
                        exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                    demo.assert_called_once_with("auto")
                    route.assert_called_once()
                    self.assertEqual(route.call_args.args[0], invalid)
                    execute.assert_not_called()
                    append.assert_not_called()
                    output.assert_not_called()
                self.assertEqual(snapshot, before)
                self.assertTrue(verify_chain(snapshot["blackboard"]))

    def test_jsonl_recovery_requires_evidence_for_every_acceptance(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"## 从 JSONL 恢复跟进\n.*?```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text, re.DOTALL)
        self.assertIsNotNone(match, "DEMO.md recovery block missing")
        original = run_demo("auto")
        extra_predicate = {"cmd": original["delivery"]["acceptance"][0]["cmd"] + " -v",
                           "expect_exit": 0, "expect_contains": "test_"}
        extra_evidence = execute_acceptance({"status": "doing", "acceptance": [extra_predicate]})
        self.assertEqual(extra_evidence[0]["exit"], 0)
        self.assertIn("test_", extra_evidence[0]["output_tail"])
        self.assertNotIn("test_", original["delivery"]["evidence"][0]["output_tail"])
        complete = {**original["delivery"],
                    "acceptance": [*original["delivery"]["acceptance"], extra_predicate],
                    "evidence": [*original["delivery"]["evidence"], *extra_evidence]}
        self.assertEqual(len({item["cmd"] for item in complete["acceptance"]}), 2)
        for case, evidence in (("first-only", complete["evidence"][:1]),
                               ("last-only", complete["evidence"][1:]),
                               ("complete", complete["evidence"]),
                               ("complete-reversed", complete["evidence"][::-1]),
                               ("reversed-first-failed", [
                                   {**complete["evidence"][1], "exit": 1}, complete["evidence"][0]]),
                               ("reversed-last-failed", [
                                   complete["evidence"][1], {**complete["evidence"][0], "exit": 1}]),
                               ("reversed-output-borrowed", [
                                   {**complete["evidence"][1],
                                    "output_tail": complete["evidence"][0]["output_tail"]},
                                   {**complete["evidence"][0],
                                    "output_tail": complete["evidence"][1]["output_tail"]}]),
                               ("duplicate-fail-first", [
                                   {**complete["evidence"][1], "exit": 1}, *complete["evidence"]]),
                               ("duplicate-fail-last", [
                                   *complete["evidence"], {**complete["evidence"][1], "exit": 1}]),
                               ("duplicate-all-success", [
                                   *complete["evidence"], complete["evidence"][1]]),
                               ("duplicate-output-first-valid", [
                                   *complete["evidence"],
                                   {**complete["evidence"][1],
                                    "output_tail": complete["evidence"][0]["output_tail"]}]),
                               ("duplicate-output-last-valid", [
                                   {**complete["evidence"][1],
                                    "output_tail": complete["evidence"][0]["output_tail"]},
                                   *complete["evidence"]])):
            with self.subTest(case=case):
                snapshot = json.loads(json.dumps(original))
                latest = json.loads(json.dumps({**complete, "evidence": evidence}))
                allowed = case in ("complete", "complete-reversed")
                self.assertEqual(validate_report(latest), allowed)
                if case == "complete-reversed" or case.startswith("reversed-"):
                    self.assertEqual([item["cmd"] for item in latest["evidence"]],
                                     [item["cmd"] for item in latest["acceptance"]][::-1])
                if case in ("reversed-first-failed", "reversed-last-failed"):
                    self.assertCountEqual([item["exit"] for item in latest["evidence"]], [0, 1])
                if case == "reversed-output-borrowed":
                    fragment = latest["acceptance"][1]["expect_contains"]
                    self.assertEqual([item["exit"] for item in latest["evidence"]], [0, 0])
                    self.assertNotIn(fragment, latest["evidence"][0]["output_tail"])
                    self.assertIn(fragment, latest["evidence"][1]["output_tail"])
                if case.startswith("duplicate-"):
                    commands = [item["cmd"] for item in latest["evidence"]]
                    self.assertEqual(len(commands), 3)
                    self.assertEqual(set(commands), {item["cmd"] for item in latest["acceptance"]})
                    repeated = [item["exit"] for item in latest["evidence"]
                                if item["cmd"] == extra_predicate["cmd"]]
                    self.assertEqual(repeated, {
                        "duplicate-fail-first": [1, 0], "duplicate-fail-last": [0, 1],
                        "duplicate-all-success": [0, 0],
                        "duplicate-output-first-valid": [0, 0],
                        "duplicate-output-last-valid": [0, 0],
                    }[case])
                    if case.startswith("duplicate-output-"):
                        contains = [extra_predicate["expect_contains"] in item["output_tail"]
                                    for item in latest["evidence"]
                                    if item["cmd"] == extra_predicate["cmd"]]
                        self.assertEqual(contains, [True, False]
                                         if case == "duplicate-output-first-valid" else [False, True])
                self.assertTrue(validate_report(snapshot["delivery"]))
                snapshot["tasks"][2]["acceptance"] = latest["acceptance"]
                snapshot["tasks"][2]["evidence"] = latest["evidence"]
                records = chain_events([
                    *snapshot["blackboard"],
                    {**snapshot["blackboard"][-1], "msg": json.dumps(latest)}])
                self.assertIsNotNone(records)
                self.assertTrue(verify_chain(records))
                snapshot["blackboard"] = records
                snapshot["blackboard_jsonl"] = "\n".join(
                    json.dumps(row, ensure_ascii=True) for row in records)
                before = json.loads(json.dumps(snapshot))
                with patch("demo.workflow.run_demo", return_value=snapshot) as demo, \
                     patch("demo.workflow.execute_acceptance") as execute, \
                     patch("demo.followup.route_followup", wraps=route_followup) as route, \
                     patch("demo.blackboard.chain_events", wraps=chain_events) as append, \
                     patch("builtins.print") as output:
                    if not allowed:
                        with self.assertRaisesRegex(ValueError, "^follow-up requires a valid delivery report$"):
                            exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                        append.assert_not_called()
                        output.assert_not_called()
                    else:
                        exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                        append.assert_called_once()
                        output.assert_called_once()
                        result = json.loads(output.call_args.args[0])
                        self.assertEqual(result["delivery"], latest)
                        self.assertEqual(result["followup"]["session"], latest["worker"])
                        resumed = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                        self.assertEqual(resumed[:-1], records)
                        self.assertTrue(verify_chain(resumed))
                    demo.assert_called_once_with("auto")
                    route.assert_called_once()
                    self.assertEqual(route.call_args.args[0], latest)
                    execute.assert_not_called()
                self.assertEqual(snapshot, before)

                if not case.startswith("duplicate-"):
                    continue
                corrected = json.loads(json.dumps(complete))
                self.assertTrue(validate_report(corrected))
                recovered = json.loads(json.dumps(snapshot))
                recovered["tasks"][2]["evidence"] = corrected["evidence"]
                recovered["delivery"] = corrected
                unrecorded_before = json.loads(json.dumps(recovered))
                self.assertEqual(recovered["tasks"][2]["acceptance"], corrected["acceptance"])
                self.assertEqual(recovered["tasks"][2]["evidence"], corrected["evidence"])
                self.assertEqual(recovered["blackboard"], records)
                with patch("demo.workflow.run_demo", return_value=recovered) as demo, \
                     patch("demo.workflow.execute_acceptance") as execute, \
                     patch("demo.followup.route_followup", wraps=route_followup) as route, \
                     patch("demo.blackboard.chain_events", wraps=chain_events) as append, \
                     patch("builtins.print") as output:
                    with self.assertRaisesRegex(ValueError, "^follow-up requires a valid delivery report$"):
                        exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                    demo.assert_called_once_with("auto")
                    route.assert_called_once()
                    self.assertEqual(route.call_args.args[0], latest)
                    execute.assert_not_called()
                    append.assert_not_called()
                    output.assert_not_called()
                self.assertEqual(recovered, unrecorded_before)
                self.assertTrue(verify_chain(recovered["blackboard"]))
                corrected_rows = chain_events([
                    *records, {**records[-1], "msg": json.dumps(corrected)}])
                self.assertIsNotNone(corrected_rows)
                self.assertEqual(corrected_rows[:-1], records)
                recovered["blackboard"] = corrected_rows
                recovered["blackboard_jsonl"] = "\n".join(
                    json.dumps(row, ensure_ascii=True) for row in corrected_rows)
                self.assertTrue(recovered["blackboard_jsonl"].startswith(
                    snapshot["blackboard_jsonl"] + "\n"))
                recovered_before = json.loads(json.dumps(recovered))
                task_changes = [
                    ("stale-evidence", {"evidence": latest["evidence"]}),
                    ("different-owner", {"owner": "二级-开发-02"}),
                ]
                task_changes.extend((status, {"status": status}) for status in
                                    ("pending", "claimed", "doing", "review", "blocked"))
                for context, changes in task_changes:
                    with self.subTest(task_context=context):
                        stale_task_snapshot = json.loads(json.dumps(recovered))
                        stale_task_snapshot["tasks"][2].update(json.loads(json.dumps(changes)))
                        stale_before = json.loads(json.dumps(stale_task_snapshot))
                        task = stale_task_snapshot["tasks"][2]
                        self.assertEqual(task["acceptance"], corrected["acceptance"])
                        self.assertEqual(task["id"], corrected["taskId"])
                        self.assertEqual(task["dispatchId"], corrected["dispatchId"])
                        if context == "stale-evidence":
                            self.assertEqual(task["status"], "done")
                            self.assertNotEqual(task["evidence"], corrected["evidence"])
                        elif context == "different-owner":
                            self.assertEqual(task["status"], "done")
                            self.assertEqual(task["evidence"], corrected["evidence"])
                            self.assertEqual(task["owner"], "二级-开发-02")
                            self.assertNotEqual(task["owner"], corrected["worker"])
                        else:
                            self.assertEqual(task["status"], context)
                            self.assertEqual(task["evidence"], corrected["evidence"])
                        self.assertTrue(validate_report(stale_task_snapshot["delivery"]))
                        self.assertTrue(verify_chain(stale_task_snapshot["blackboard"]))
                        with patch("demo.workflow.run_demo", return_value=stale_task_snapshot) as demo, \
                             patch("demo.workflow.execute_acceptance") as execute, \
                             patch("demo.followup.route_followup", wraps=route_followup) as route, \
                             patch("demo.blackboard.chain_events", wraps=chain_events) as append, \
                             patch("builtins.print") as output:
                            with self.assertRaisesRegex(ValueError, "^delivery must match the current done task and worker$"):
                                exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                            demo.assert_called_once_with("auto")
                            route.assert_called_once()
                            self.assertEqual(route.call_args.args[0], corrected)
                            self.assertEqual(route.call_args.kwargs["task"], task)
                            execute.assert_not_called()
                            append.assert_not_called()
                            output.assert_not_called()
                        self.assertEqual(stale_task_snapshot, stale_before)
                self.assertEqual(recovered, recovered_before)
                with patch("demo.workflow.run_demo", return_value=recovered) as demo, \
                     patch("demo.workflow.execute_acceptance") as execute, \
                     patch("demo.followup.route_followup", wraps=route_followup) as route, \
                     patch("demo.blackboard.chain_events", wraps=chain_events) as append, \
                     patch("builtins.print") as output:
                    exec(compile(match.group(1), str(ROOT / "DEMO.md"), "exec"), {})
                    demo.assert_called_once_with("auto")
                    execute.assert_not_called()
                    route.assert_called_once()
                    self.assertEqual(route.call_args.args[0], corrected)
                    append.assert_called_once()
                    output.assert_called_once()
                    result = json.loads(output.call_args.args[0])
                self.assertEqual(result["delivery"], corrected)
                self.assertEqual(result["followup"]["session"], corrected["worker"])
                self.assertEqual(json.loads(result["followup"]["msg"]), {
                    "taskId": corrected["taskId"], "dispatchId": corrected["dispatchId"],
                    "message": "恢复后复核交付",
                })
                resumed = [json.loads(line) for line in result["blackboard_jsonl"].splitlines()]
                self.assertEqual(len(resumed), len(records) + 2)
                self.assertEqual(resumed[:-1], corrected_rows)
                self.assertEqual(json.loads(resumed[-3]["msg"]), latest)
                self.assertEqual(json.loads(resumed[-2]["msg"]), corrected)
                self.assertEqual(resumed[-1]["type"], "followup")
                self.assertTrue(verify_chain(resumed))
                self.assertTrue(result["blackboard_jsonl"].isascii())
                self.assertTrue(result["blackboard_jsonl"].startswith(
                    recovered["blackboard_jsonl"] + "\n"))
                self.assertEqual(recovered, recovered_before)
                self.assertEqual(snapshot, before)

    def test_reproduction_python_block_runs(self):
        text = (ROOT / "DEMO.md").read_text(encoding="utf-8")
        match = re.search(
            r"```bash\npython3 - <<'PY'\n(.*?)\nPY\n```",
            text,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "DEMO.md reproduction block missing")
        code = match.group(1)
        self.assertIn("assert verify_chain(result[\"blackboard\"])", code)
        self.assertIn("json.loads(records[-1][\"msg\"])", code)
        completed = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=30,
        )
        self.assertEqual(
            completed.returncode,
            0,
            completed.stderr or completed.stdout,
        )
        result = json.loads(completed.stdout)
        assessment = result["assessment"]
        self.assertEqual(assessment,
                         {"type": "assess", "mode": "auto",
                          "rule_id": "demo-local-greeting",
                          "approved_by": "demo-owner", "decision": "accept"})
        assessments = [event for event in result["blackboard"]
                       if event["type"] == "assess"]
        self.assertEqual(len(assessments), 1)
        self.assertEqual(assessments[0]["msg"], assessment["decision"])
        self.assertEqual(assessments[0]["session"], "主会话")
        self.assertIsNone(assessments[0]["task"])
        authorization = {key: assessment[key]
                         for key in ("mode", "rule_id", "approved_by")}
        for task in result["tasks"]:
            self.assertEqual(task["auth"], authorization)
        child = result["tasks"][2]
        report = result["delivery"]
        self.assertEqual(child["status"], "done")
        self.assertTrue(validate_report(report))
        self.assertEqual(report["taskId"], child["id"])
        self.assertEqual(report["dispatchId"], child["dispatchId"])
        deliver_events = [event for event in result["blackboard"]
                          if event["type"] == "deliver"]
        self.assertEqual(len(deliver_events), 1)
        self.assertEqual(deliver_events[0]["session"], report["worker"])
        self.assertEqual(deliver_events[0]["task"], report["taskId"])
        self.assertEqual(json.loads(deliver_events[0]["msg"]), report)
        jsonl = result["blackboard_jsonl"]
        self.assertTrue(jsonl.isascii())
        records = [json.loads(line) for line in jsonl.splitlines()]
        self.assertEqual(records, result["blackboard"])
        self.assertTrue(verify_chain(records))
        self.assertEqual(records[-1]["type"], "followup")
        self.assertEqual(result["followup"],
                         {key: records[-1][key]
                          for key in ("session", "type", "task", "msg")})
        self.assertEqual(result["followup"]["session"], report["worker"])
        self.assertEqual(json.loads(records[-1]["msg"]),
                         {"taskId": report["taskId"],
                          "dispatchId": report["dispatchId"],
                          "message": "复查空白名称\u2028边界"})


if __name__ == "__main__":
    unittest.main()
