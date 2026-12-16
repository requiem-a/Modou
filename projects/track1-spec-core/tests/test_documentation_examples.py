import copy
import hashlib
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from agentspec_core import validate_task_claim, validate_task_schema


class DocumentationExampleTests(unittest.TestCase):
    def _example_code(self, filename, heading):
        path = Path(__file__).resolve().parents[1] / filename
        sections = path.read_text(encoding="utf-8").split(f"## {heading}\n")
        self.assertEqual(len(sections), 2, f"{heading} 章节须存在且唯一")
        section = sections[1].split("\n## ", 1)[0]
        blocks = re.findall(r"```python\n(.*?)\n```", section, re.S)
        self.assertEqual(len(blocks), 1, f"{heading} 须保留一个可运行示例")
        return compile(blocks[0], str(path), "exec")

    def test_evidence_freshness_includes_nested_test_sources(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        tests = list(Path("tests").rglob("*.py"))
        paths = [Path("agentspec_core.py"), Path("spec.md"), *tests]
        sources = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        nested = Path("tests/nested/test_contract.py")
        content = b"# simulated nested regression\n"
        complete = dict(sources, **{str(nested): hashlib.sha256(content).hexdigest()})
        read_bytes = Path.read_bytes
        for manifest, valid in ((complete, True), (sources, False)):
            with self.subTest(valid=valid):
                # 在内存中模拟新子目录文件，不创建或删除项目文件。
                with patch.object(Path, "rglob", return_value=iter([*tests, nested])), \
                     patch.object(Path, "read_bytes", autospec=True,
                                  side_effect=lambda p: content if p == nested else read_bytes(p)), \
                     patch.object(Path, "read_text", return_value=json.dumps([
                         {"source_sha256": manifest}])):
                    if valid:
                        exec(code, {})
                    else:
                        with self.assertRaisesRegex(ValueError, "源码不匹配"):
                            exec(code, {})

    def test_evidence_freshness_example_rejects_changed_or_incomplete_sources(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        paths = [Path("agentspec_core.py"), Path("spec.md"), *Path("tests").rglob("*.py")]
        sources = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        changed = dict(sources, **{"agentspec_core.py": "0" * 64})
        missing = {key: value for key, value in sources.items() if key != "spec.md"}
        extra = dict(sources, **{"tests/missing.py": "0" * 64})
        for manifest, valid in ((sources, True), (changed, False), (missing, False),
                                (extra, False), (None, False)):
            record = {} if manifest is None else {"source_sha256": manifest}
            before = copy.deepcopy(record)
            # 使用内存证据验证复核代码，不依赖上一次测试生成的旧快照。
            with self.subTest(valid=valid, manifest=manifest):
                with patch.object(Path, "read_text", return_value=json.dumps([record])):
                    if valid:
                        exec(code, {})
                    else:
                        with self.assertRaisesRegex(ValueError, "源码不匹配"):
                            exec(code, {})
                self.assertEqual(record, before)

    def test_blackboard_example_uses_original_trusted_head(self):
        code = self._example_code("spec.md", "黑板事件校验")
        namespace = {}
        exec(code, namespace)
        events, head = namespace["events"], namespace["trusted_head"]
        before = copy.deepcopy(events)
        validate = namespace["validate_blackboard_hash_chain"]
        self.assertIsNone(validate(events, expected_head=head))
        changed = copy.deepcopy(events)
        changed[0]["msg"] = "修改并重新生成事件摘要"
        changed[0]["hash"] = namespace["canonical_blackboard_event_hash"](changed[0])
        with self.assertRaisesRegex(ValueError, "head"):
            validate(changed, expected_head=head)
        with self.assertRaisesRegex(ValueError, "head"):
            validate([], expected_head=head)
        self.assertEqual(events, before)

    def test_completion_example_produces_target_only_after_validation(self):
        code = self._example_code("spec.md", "任务状态转移")
        namespace = {}
        exec(code, namespace)
        self.assertEqual(namespace["next_status"], "done")
        acceptance, evidence = namespace["acceptance"], namespace["evidence"]
        before = copy.deepcopy((acceptance, evidence))
        for current, records in (("review", []),
                                  ("review", [dict(evidence[0], exit=1)]),
                                  ("review", [dict(evidence[0], output_tail="失败")]),
                                  ("doing", evidence)):
            with self.subTest(current=current, records=records):
                with self.assertRaises(ValueError):
                    namespace["completion_target"](current, acceptance, records)
                self.assertEqual((acceptance, evidence), before)

    def test_authorization_example_dispatches_only_execute(self):
        code = self._example_code("spec.md", "S1 组合授权门")
        namespace = {}
        exec(code, namespace)
        self.assertIs(namespace["should_dispatch"], False)
        dispatch = namespace["can_dispatch_reversible"]
        for mode, rule, expected in (("observe", True, False), ("auto", False, False),
                                     ("auto", True, True)):
            auth = dict(namespace["auth"], mode=mode)
            before = copy.deepcopy((auth, namespace["matrix"]))
            with self.subTest(mode=mode, rule=rule):
                self.assertIs(dispatch(auth, rule_accepted=rule), expected)
                self.assertEqual((auth, namespace["matrix"]), before)

    def test_parent_claim_example_and_explicit_dependency(self):
        code = self._example_code("spec.md", "任务 parent 校验")
        namespace = {}
        exec(code, namespace)
        child, parent, index = (namespace[key] for key in ("child", "parent", "tasks_by_id"))
        before = copy.deepcopy((child, parent, index))
        self.assertIsNone(validate_task_schema(child))
        self.assertIsNone(validate_task_schema(parent))
        self.assertEqual(parent["status"], "doing")
        self.assertIsNone(validate_task_claim(child, index))
        with self.assertRaisesRegex(ValueError, "尚未 done"):
            validate_task_claim(dict(child, deps=[parent["id"]]), index)
        with self.assertRaisesRegex(ValueError, "parent"):
            validate_task_claim(child, {})
        self.assertEqual((child, parent, index), before)
