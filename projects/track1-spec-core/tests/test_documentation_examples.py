import copy
import errno
import hashlib
import json
from pathlib import Path
import re
import stat
import unittest
from unittest.mock import Mock, patch

from agentspec_core import validate_task_claim, validate_task_schema
from tests.test_source_integrity import _test_source_paths


class DocumentationExampleTests(unittest.TestCase):
    def _example_code(self, filename, heading):
        path = Path(__file__).resolve().parents[1] / filename
        sections = path.read_text(encoding="utf-8").split(f"## {heading}\n")
        self.assertEqual(len(sections), 2, f"{heading} 章节须存在且唯一")
        section = sections[1].split("\n## ", 1)[0]
        blocks = re.findall(r"```python\n(.*?)\n```", section, re.S)
        self.assertEqual(len(blocks), 1, f"{heading} 须保留一个可运行示例")
        return compile(blocks[0], str(path), "exec")

    def test_evidence_structure_errors_abort_before_source_scanning(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        content = b"# simulated source\n"
        manifest = {name: hashlib.sha256(content).hexdigest()
                    for name in ("agentspec_core.py", "spec.md")}
        invalid = ("{", "null", "{}", "[]", "[null]", "[{}]",
                   '[{"source_sha256": []}]')
        with (patch.object(Path, "read_text") as read,
              patch.object(Path, "read_bytes", return_value=content) as source_read,
              patch("tests.test_source_integrity._test_source_paths", return_value=[]) as collect):
            for payload in invalid:
                with self.subTest(payload=payload):
                    read.return_value = payload
                    collect.reset_mock()
                    source_read.reset_mock()
                    with self.assertRaises(ValueError):
                        exec(code, {})
                    collect.assert_not_called()
                    source_read.assert_not_called()
            read.return_value = json.dumps([{"source_sha256": manifest}])
            exec(code, {})
            collect.assert_called_once()
            self.assertEqual(source_read.call_count, 2)

    def test_evidence_read_errors_abort_before_source_scanning(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        filename = "S1-EVIDENCE.json"
        content = b"# simulated source\n"
        manifest = {name: hashlib.sha256(content).hexdigest()
                    for name in ("agentspec_core.py", "spec.md")}
        errors = (FileNotFoundError(errno.ENOENT, "evidence vanished", filename),
                  PermissionError(errno.EACCES, "evidence denied", filename),
                  OSError(errno.EIO, "evidence read failed", filename),
                  UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid evidence encoding"))
        with (patch.object(Path, "read_text", return_value=json.dumps([
                  {"source_sha256": manifest}])) as read,
              patch.object(Path, "read_bytes", return_value=content) as source_read,
              patch("tests.test_source_integrity._test_source_paths", return_value=[]) as collect):
            exec(code, {})
            for error in errors:
                with self.subTest(error=type(error).__name__):
                    read.side_effect = error
                    collect.reset_mock()
                    source_read.reset_mock()
                    with self.assertRaises(type(error)) as raised:
                        exec(code, {})
                    self.assertIs(raised.exception, error)
                    collect.assert_not_called()
                    source_read.assert_not_called()
            read.side_effect = None
            exec(code, {})
            collect.assert_called_once()
            self.assertEqual(source_read.call_count, 2)

    def test_evidence_file_type_is_checked_before_reading_or_scanning(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        evidence = Path("S1-EVIDENCE.json")
        content = b"# simulated source\n"
        manifest = {name: hashlib.sha256(content).hexdigest()
                    for name in ("agentspec_core.py", "spec.md")}
        cases = ((False, stat.S_IFREG), (True, stat.S_IFREG),
                 (False, stat.S_IFDIR), (False, stat.S_IFIFO))
        for linked, mode in cases:
            with self.subTest(linked=linked, mode=mode):
                def metadata(path):
                    kind = mode if path == evidence else (
                        stat.S_IFDIR if path == Path(".") else stat.S_IFREG)
                    return Mock(st_mode=kind)

                with (patch.object(Path, "is_symlink", autospec=True,
                                   side_effect=lambda p: p == evidence and linked),
                      patch.object(Path, "stat", autospec=True, side_effect=metadata),
                      patch.object(Path, "read_text", return_value=json.dumps([
                          {"source_sha256": manifest}])) as read,
                      patch.object(Path, "read_bytes", return_value=content) as source_read,
                      patch("tests.test_source_integrity._test_source_paths",
                            return_value=[]) as collect):
                    if not linked and mode == stat.S_IFREG:
                        exec(code, {})
                        read.assert_called_once()
                        collect.assert_called_once()
                    else:
                        with self.assertRaises(ValueError) as raised:
                            exec(code, {})
                        self.assertIn(str(evidence), str(raised.exception))
                        read.assert_not_called()
                        source_read.assert_not_called()
                        collect.assert_not_called()

    def test_evidence_freshness_includes_nested_test_sources(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        tests = _test_source_paths(Path("tests"))
        paths = [Path("agentspec_core.py"), Path("spec.md"), *tests]
        sources = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        nested = Path("tests/nested/test_contract.py")
        content = b"# simulated nested regression\n"
        complete = dict(sources, **{str(nested): hashlib.sha256(content).hexdigest()})
        read_bytes = Path.read_bytes
        source_stat = Path.stat

        def metadata(path, *args, **kwargs):
            if path == nested:
                return Mock(st_mode=stat.S_IFREG)
            if path == nested.parent:
                return Mock(st_mode=stat.S_IFDIR)
            return source_stat(path, *args, **kwargs)

        for manifest, valid in ((complete, True), (sources, False)):
            with self.subTest(valid=valid):
                # 在内存中模拟新子目录文件，不创建或删除项目文件。
                with patch("tests.test_source_integrity._test_source_paths",
                           return_value=[*tests, nested]), \
                     patch.object(Path, "stat", autospec=True, side_effect=metadata), \
                     patch.object(Path, "read_bytes", autospec=True,
                                  side_effect=lambda p: content if p == nested else read_bytes(p)), \
                     patch.object(Path, "read_text", return_value=json.dumps([
                         {"source_sha256": manifest}])):
                    if valid:
                        exec(code, {})
                    else:
                        with self.assertRaisesRegex(ValueError, "源码不匹配"):
                            exec(code, {})

    def test_evidence_freshness_rechecks_parents_after_source_collection(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        parent = Path("tests/含 空格")
        source = parent / "test_contract.py"
        paths = [Path("agentspec_core.py"), Path("spec.md"), source]
        content = b"# simulated source\n"
        manifest = {str(p): hashlib.sha256(content).hexdigest() for p in paths}
        for change in (None, "symlink", "regular"):
            links = set()

            def collect(root):
                if change == "symlink":
                    links.add(parent)
                return [source]

            def metadata(path):
                directory = path in (Path("."), Path("tests"), parent)
                if path == parent and change == "regular":
                    directory = False
                return Mock(st_mode=stat.S_IFDIR if directory else stat.S_IFREG)

            with self.subTest(change=change):
                with (patch("tests.test_source_integrity._test_source_paths", side_effect=collect),
                      patch.object(Path, "is_symlink", autospec=True,
                                   side_effect=lambda p: p in links),
                      patch.object(Path, "stat", autospec=True, side_effect=metadata),
                      patch.object(Path, "read_bytes", autospec=True, return_value=content) as read,
                      patch.object(Path, "read_text", return_value=json.dumps([
                          {"source_sha256": manifest}]))):
                    if change is None:
                        exec(code, {})
                        self.assertIn(source, [call.args[0] for call in read.call_args_list])
                    else:
                        with self.assertRaises(ValueError) as raised:
                            exec(code, {})
                        self.assertIn(str(parent), str(raised.exception))
                        self.assertNotIn(source, [call.args[0] for call in read.call_args_list])

    def test_evidence_freshness_stops_before_hashing_on_scan_error(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        error = PermissionError("directory enumeration failed")
        with (patch("tests.test_source_integrity._test_source_paths", side_effect=error),
              patch.object(Path, "read_text", return_value='[{"source_sha256": {}}]'),
              patch.object(Path, "read_bytes",
                           side_effect=AssertionError("incomplete scan must not be hashed")) as read):
            with self.assertRaises(PermissionError) as raised:
                exec(code, {})
            self.assertIs(raised.exception, error)
            read.assert_not_called()

    def test_evidence_freshness_example_rejects_changed_or_incomplete_sources(self):
        code = self._example_code("PROGRESS.md", "S1 证据新鲜度复核")
        paths = [Path("agentspec_core.py"), Path("spec.md"), *_test_source_paths(Path("tests"))]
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
        task = namespace["task"]
        self.assertEqual(task["status"], "done")
        before_retry = copy.deepcopy((task, acceptance, evidence))
        with self.assertRaisesRegex(ValueError, "非法任务状态转移"):
            task["status"] = namespace["completion_target"](
                task["status"], acceptance, evidence)
        self.assertEqual((task, acceptance, evidence), before_retry)
        for current, records in (("review", []),
                                  ("review", [dict(evidence[0], exit=1)]),
                                  ("review", [dict(evidence[0], output_tail="失败")]),
                                  ("doing", evidence)):
            task["status"] = current
            before_failure = copy.deepcopy((task, acceptance, evidence, records))
            with self.subTest(current=current, records=records):
                with self.assertRaises(ValueError):
                    # 使用文档中的赋值方式；校验失败时不得提前写入 done。
                    task["status"] = namespace["completion_target"](
                        task["status"], acceptance, records)
                self.assertEqual((task, acceptance, evidence, records), before_failure)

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
