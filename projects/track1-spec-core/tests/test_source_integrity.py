import ast
import errno
from pathlib import Path
import stat
import unittest
from unittest.mock import Mock, patch


def _validate_test_definitions(source, *, filename="<test-source>"):
    """只解析、不执行源码；检查直接定义，不推断条件或动态绑定。"""
    tree = ast.parse(source, filename=filename)
    scopes = (tree, *(node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)))
    for scope in scopes:
        seen = {}
        for node in scope.body:
            if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if isinstance(scope, ast.ClassDef) and not node.name.startswith("test_"):
                continue
            if node.name in seen:
                label = getattr(scope, "name", "<module>")
                raise ValueError(f"{filename}:{node.lineno}: 重复测试定义: {label}.{node.name}，"
                                 f"第 {seen[node.name]}、{node.lineno} 行")
            seen[node.name] = node.lineno


def _require_regular_test_file(path, *, filename):
    """读取前拒绝链接及特殊文件，保留 stat 错误以阻断验收。"""
    if path.is_symlink():
        raise ValueError(f"{filename}: 测试源码不能是符号链接")
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"{filename}: 测试源码必须是普通文件")


def _require_source_path(path, *, filename, test_root=None):
    """指定根时按顺序复核父路径和普通文件，检查阶段不读取内容。"""
    if test_root is not None:
        for parent in reversed(path.relative_to(test_root).parents):
            directory = test_root / parent
            if directory.is_symlink():
                raise ValueError(f"{directory}: 测试路径不能是符号链接")
            if not stat.S_ISDIR(directory.stat().st_mode):
                raise ValueError(f"{directory}: 测试源码父路径必须是目录")
    _require_regular_test_file(path, filename=filename)


def _read_source_bytes(path, *, filename, test_root=None):
    """复用路径检查后读取原始字节。"""
    _require_source_path(path, filename=filename, test_root=test_root)
    return path.read_bytes()


def _validate_test_file(path, *, filename, test_root=None):
    """使用与证据采集相同的读取检查，保留源码编码及读取错误。"""
    return _validate_test_definitions(
        _read_source_bytes(path, filename=filename, test_root=test_root), filename=filename)


def _test_source_paths(test_root):
    """拒绝链接并收集全部源码；类型及枚举错误传播，不返回部分集合。"""
    sources, pending = [], [test_root]
    while pending:
        directory = pending.pop()
        if directory.is_symlink():
            raise ValueError(f"{directory}: 测试路径不能是符号链接")
        for path in sorted(directory.iterdir()):
            if path.is_symlink():
                raise ValueError(f"{path}: 测试路径不能是符号链接")
            if stat.S_ISDIR(path.stat().st_mode):
                pending.append(path)
            elif path.suffix == ".py":
                _require_regular_test_file(path, filename=path.as_posix())
                sources.append(path)
    return sorted(sources)


class TestSourceIntegrityTests(unittest.TestCase):
    def test_collected_source_parent_changes_are_rejected_before_reading(self):
        root = Path("tests")
        parent = root / "含 空格"
        source = parent / "test_parent.py"
        tree = {root: [parent], parent: [source]}
        modes = {root: stat.S_IFDIR, parent: stat.S_IFDIR, source: stat.S_IFREG}
        links = set()
        with (patch.object(Path, "iterdir", autospec=True,
                           side_effect=lambda path: iter(tree[path])),
              patch.object(Path, "is_symlink", autospec=True,
                           side_effect=lambda path: path in links),
              patch.object(Path, "stat", autospec=True,
                           side_effect=lambda path: Mock(st_mode=modes[path])) as metadata,
              patch.object(Path, "read_bytes", autospec=True,
                           return_value=b"def test_case(): pass\n") as read):
            collected = _test_source_paths(root)
            self.assertEqual(collected, [source])
            for directory in (root, parent):
                for change in ("symlink", "regular"):
                    with self.subTest(directory=str(directory), change=change):
                        if change == "symlink":
                            links.add(directory)
                        else:
                            modes[directory] = stat.S_IFREG
                        metadata.reset_mock()
                        with self.assertRaises(ValueError) as raised:
                            _validate_test_file(collected[0], filename=source.as_posix(),
                                                test_root=root)
                        self.assertIn(str(directory), str(raised.exception))
                        checked = [call.args[0] for call in metadata.call_args_list]
                        expected = [] if directory == root else [root]
                        if change == "regular":
                            expected.append(directory)
                        self.assertEqual(checked, expected)
                        read.assert_not_called()
                        links.clear()
                        modes[directory] = stat.S_IFDIR
            self.assertIsNone(_validate_test_file(collected[0], filename=source.as_posix(),
                                                  test_root=root))
            read.assert_called_once_with(source)

    def test_collected_source_replaced_by_directory_is_rejected_before_reading(self):
        root = Path("tests")
        source = root / "test_replaced.py"
        with (patch.object(Path, "iterdir", autospec=True,
                           side_effect=lambda path: iter([source])),
              patch.object(Path, "is_symlink", autospec=True, return_value=False),
              patch.object(Path, "stat", autospec=True,
                           return_value=Mock(st_mode=stat.S_IFREG)) as metadata,
              patch.object(Path, "read_bytes", autospec=True,
                           return_value=b"def test_case(): pass\n") as read):
            collected = _test_source_paths(root)
            self.assertEqual(collected, [source])
            metadata.return_value.st_mode = stat.S_IFDIR
            with self.assertRaisesRegex(ValueError, "测试源码必须是普通文件") as raised:
                _validate_test_file(collected[0], filename=source.as_posix())
            self.assertIn(source.as_posix(), str(raised.exception))
            read.assert_not_called()
            metadata.return_value.st_mode = stat.S_IFREG
            self.assertIsNone(_validate_test_file(collected[0], filename=source.as_posix()))
            read.assert_called_once_with(source)

    def test_directory_type_errors_abort_collection_before_descent(self):
        root = Path("tests")
        nested = root / "含 空格"
        top_source, inner_source = root / "test_top.py", nested / "test_inner.py"
        tree = {root: [top_source, nested], nested: [inner_source]}

        def metadata(path):
            return Mock(st_mode=stat.S_IFDIR if path in tree else stat.S_IFREG)

        with (patch.object(Path, "iterdir", autospec=True,
                           side_effect=lambda path: iter(tree[path])) as listing,
              patch.object(Path, "is_symlink", autospec=True, return_value=False),
              patch.object(Path, "stat", autospec=True, side_effect=metadata) as info):
            self.assertEqual(_test_source_paths(root), sorted([top_source, inner_source]))
            errors = (FileNotFoundError(errno.ENOENT, "directory vanished", str(nested)),
                      NotADirectoryError(errno.ENOTDIR, "parent changed", str(nested)),
                      PermissionError(errno.EACCES, "directory denied", str(nested)),
                      OSError(errno.EIO, "directory metadata failed", str(nested)))
            for error in errors:
                with self.subTest(error=type(error).__name__):
                    def failed_metadata(path):
                        if path == nested:
                            raise error
                        return metadata(path)

                    listing.reset_mock()
                    info.side_effect = failed_metadata
                    with self.assertRaises(type(error)) as raised:
                        _test_source_paths(root)
                    self.assertIs(raised.exception, error)
                    listing.assert_called_once_with(root)
            info.side_effect = metadata
            self.assertEqual(_test_source_paths(root), sorted([top_source, inner_source]))

    def test_stat_errors_abort_source_collection_and_reading(self):
        root = Path("tests/含 空格")
        source = root / "test_metadata.py"
        with (patch.object(Path, "iterdir", autospec=True,
                           side_effect=lambda path: iter([source])),
              patch.object(Path, "is_symlink", autospec=True, return_value=False),
              patch.object(Path, "stat", autospec=True,
                           return_value=Mock(st_mode=stat.S_IFREG)) as metadata,
              patch.object(Path, "read_bytes", autospec=True,
                           return_value=b"def test_case(): pass\n") as read):
            self.assertEqual(_test_source_paths(root), [source])
            self.assertIsNone(_validate_test_file(source, filename=source.as_posix()))
            read.reset_mock()
            errors = (FileNotFoundError(errno.ENOENT, "metadata missing", str(source)),
                      PermissionError(errno.EACCES, "metadata denied", str(source)),
                      OSError(errno.EIO, "metadata read failed", str(source)))
            for error in errors:
                metadata.side_effect = error
                for action, validate in (
                        ("collect", lambda: _test_source_paths(root)),
                        ("read", lambda: _validate_test_file(source, filename=source.as_posix()))):
                    with self.subTest(error=type(error).__name__, action=action):
                        with self.assertRaises(type(error)) as raised:
                            validate()
                        self.assertIs(raised.exception, error)
                        read.assert_not_called()
            metadata.side_effect = None
            self.assertEqual(_test_source_paths(root), [source])
            self.assertIsNone(_validate_test_file(source, filename=source.as_posix()))

    def test_special_source_files_are_rejected_before_collection_and_reading(self):
        root = Path("tests")
        source = root / "test_special.py"
        with (patch.object(Path, "iterdir", autospec=True,
                           side_effect=lambda path: iter([source])),
              patch.object(Path, "is_symlink", autospec=True, return_value=False),
              patch.object(Path, "stat", autospec=True,
                           return_value=Mock(st_mode=stat.S_IFREG | 0o600)) as metadata,
              patch.object(Path, "read_bytes", autospec=True,
                           return_value=b"def test_case(): pass\n") as read):
            self.assertEqual(_test_source_paths(root), [source])
            self.assertIsNone(_validate_test_file(source, filename=source.as_posix()))
            read.reset_mock()
            for mode in (stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFCHR, stat.S_IFBLK):
                with self.subTest(mode=mode):
                    metadata.return_value.st_mode = mode | 0o600
                    with self.assertRaisesRegex(ValueError, "测试源码必须是普通文件"):
                        _test_source_paths(root)
                    with self.assertRaisesRegex(ValueError, "测试源码必须是普通文件") as raised:
                        _validate_test_file(source, filename=source.as_posix())
                    self.assertIn(source.as_posix(), str(raised.exception))
                    read.assert_not_called()

    def test_directory_enumeration_errors_abort_collection(self):
        root, nested = Path("tests"), Path("tests/含 空格")
        top_source, inner_source = root / "test_top.py", nested / "test_inner.py"
        tree = {root: [top_source, nested], nested: [inner_source]}
        expected = sorted([top_source, inner_source])
        cases = (
            (root, PermissionError(errno.EACCES, "directory denied", str(root)), False),
            (nested, FileNotFoundError(errno.ENOENT, "directory missing", str(nested)), False),
            (nested, OSError(errno.EIO, "directory iteration failed", str(nested)), True),
        )
        with (patch.object(Path, "iterdir", autospec=True,
                           side_effect=lambda path: iter(tree[path])) as listing,
              patch.object(Path, "stat", autospec=True,
                           side_effect=lambda path: Mock(
                               st_mode=stat.S_IFDIR if path in tree else stat.S_IFREG)),
              patch.object(Path, "is_symlink", autospec=True, return_value=False)):
            self.assertEqual(_test_source_paths(root), expected)
            for failed, error, interrupted in cases:
                with self.subTest(directory=str(failed), error=type(error).__name__):
                    def partial_entries():
                        yield tree[failed][0]
                        raise error

                    def entries(path):
                        if path == failed:
                            if interrupted:
                                return partial_entries()
                            raise error
                        return iter(tree[path])

                    listing.side_effect = entries
                    with self.assertRaises(type(error)) as raised:
                        _test_source_paths(root)
                    self.assertIs(raised.exception, error)
            listing.side_effect = lambda path: iter(tree[path])
            self.assertEqual(_test_source_paths(root), expected)

    def test_directory_links_abort_source_collection_before_traversal(self):
        root = Path("tests")
        nested = root / "nested"
        top_source, nested_source = root / "test_top.py", nested / "test_inner.py"
        tree = {root: [top_source, nested, root / "README.md"], nested: [nested_source]}
        with (patch.object(Path, "iterdir", autospec=True,
                           side_effect=lambda path: iter(tree[path])) as listing,
              patch.object(Path, "stat", autospec=True,
                           side_effect=lambda path: Mock(
                               st_mode=stat.S_IFDIR if path in tree else stat.S_IFREG)),
              patch.object(Path, "is_symlink", autospec=True,
                           return_value=False) as is_link):
            self.assertEqual(_test_source_paths(root), sorted([top_source, nested_source]))
            for linked in (nested, root):
                with self.subTest(linked=linked.as_posix()):
                    listing.reset_mock()
                    is_link.side_effect = lambda path: path == linked
                    with self.assertRaisesRegex(ValueError, "测试路径不能是符号链接") as raised:
                        _test_source_paths(root)
                    self.assertIn(linked.as_posix(), str(raised.exception))
                    if linked == root:
                        listing.assert_not_called()
                    else:
                        listing.assert_called_once_with(root)

    def test_symbolic_source_files_are_rejected_before_reading(self):
        filename = "tests/nested/test_link.py"
        path = Mock(spec=Path)
        path.stat.return_value.st_mode = stat.S_IFREG
        path.is_symlink.return_value = False
        path.read_bytes.return_value = b"class Tests:\n def test_case(self): pass\n"
        self.assertIsNone(_validate_test_file(path, filename=filename))
        path.read_bytes.reset_mock()
        path.is_symlink.return_value = True
        with self.assertRaisesRegex(ValueError, "测试源码不能是符号链接") as raised:
            _validate_test_file(path, filename=filename)
        self.assertIn(filename, str(raised.exception))
        path.read_bytes.assert_not_called()

    def test_unreadable_source_files_abort_validation(self):
        filename = "tests/含 空格/test_unreadable.py"
        path = Mock(spec=Path)
        path.stat.return_value.st_mode = stat.S_IFREG
        path.is_symlink.return_value = False
        path.read_bytes.return_value = b"class Tests:\n def test_case(self): pass\n"
        self.assertIsNone(_validate_test_file(path, filename=filename))
        errors = (
            FileNotFoundError(errno.ENOENT, "source missing", filename),
            PermissionError(errno.EACCES, "source access denied", filename),
            OSError(errno.EIO, "source read failed", filename),
        )
        for error in errors:
            with self.subTest(error=type(error).__name__):
                path.read_bytes.side_effect = error
                with self.assertRaises(type(error)) as raised:
                    _validate_test_file(path, filename=filename)
                self.assertIs(raised.exception, error)
        path.read_bytes.side_effect = None
        self.assertIsNone(_validate_test_file(path, filename=filename))

    def test_invalid_encoding_declarations_preserve_relative_filename(self):
        body = b"class Tests:\n def test_case(self): pass\n"
        cases = (
            (b"# coding: agentspec-missing-codec\n", b"# coding: utf-8\n"),
            (b"\xef\xbb\xbf# coding: latin-1\n", b"\xef\xbb\xbf# coding: utf-8\n"),
        )
        for filename in ("tests/nested/test_encoding.py", "tests/含 空格/test_encoding.py"):
            for invalid_header, valid_header in cases:
                with self.subTest(filename=filename, header=invalid_header):
                    path = Mock(spec=Path)
                    path.stat.return_value.st_mode = stat.S_IFREG
                    path.is_symlink.return_value = False
                    path.read_bytes.return_value = valid_header + body
                    self.assertIsNone(_validate_test_file(path, filename=filename))
                    path.read_bytes.return_value = invalid_header + body
                    with self.assertRaises(SyntaxError) as raised:
                        _validate_test_file(path, filename=filename)
                    self.assertEqual(raised.exception.filename, filename)

    def test_source_encodings_preserve_duplicate_checks(self):
        filename = "tests/nested/test_encoded.py"
        for encoding, cookie in (("utf-8", "utf-8"), ("utf-8-sig", "utf-8"),
                                 ("latin-1", "latin-1")):
            with self.subTest(encoding=encoding):
                source = (f"# coding: {cookie}\n# café\n"
                          "class Tests:\n def test_case(self): pass\n")
                path = Mock(spec=Path)
                path.stat.return_value.st_mode = stat.S_IFREG
                path.is_symlink.return_value = False
                path.read_bytes.return_value = source.encode(encoding)
                self.assertIsNone(_validate_test_file(path, filename=filename))
                path.read_bytes.return_value = (
                    source + " def test_case(self): pass\n").encode(encoding)
                with self.assertRaises(ValueError) as raised:
                    _validate_test_file(path, filename=filename)
                self.assertEqual(str(raised.exception),
                                 f"{filename}:5: 重复测试定义: Tests.test_case，第 4、5 行")

    def test_same_method_name_in_different_scopes_is_allowed(self):
        source = ("def test_case(): pass\n"
                  "class FirstTests:\n def test_case(self): pass\n"
                  "class SecondTests:\n def test_case(self): pass\n")
        self.assertIsNone(_validate_test_definitions(source))

    def test_nested_class_scopes_allow_reuse_but_reject_local_overwrites(self):
        filename = "tests/nested/test_scopes.py"
        inner_method = "  async def test_case(self): pass\n"
        valid = ("def test_case(): pass\n"
                 "class OuterTests:\n def test_case(self): pass\n"
                 " class InnerTests:\n" + inner_method +
                 " class SiblingTests:\n  def test_case(self): pass\n")
        self.assertIsNone(_validate_test_definitions(valid, filename=filename))
        duplicate = valid.replace(inner_method, inner_method + "  def test_case(self): pass\n")
        with self.assertRaises(ValueError) as raised:
            _validate_test_definitions(duplicate, filename=filename)
        self.assertEqual(str(raised.exception),
                         f"{filename}:6: 重复测试定义: InnerTests.test_case，第 5、6 行")

    def test_shadowed_methods_and_module_definitions_are_rejected(self):
        sources = (
            "class Tests:\n def test_case(self): pass\n def test_case(self): pass\n",
            "class Tests:\n async def test_case(self): pass\n def test_case(self): pass\n",
            "class Tests: pass\nclass Tests: pass\n",
            "class Tests: pass\ndef Tests(): pass\n",
        )
        for source in sources:
            with self.subTest(source=source):
                with self.assertRaisesRegex(ValueError, "重复测试定义"):
                    _validate_test_definitions(source)

    def test_unicode_normalized_definition_collisions_are_rejected(self):
        # 全角 t/T 与 ASCII t/T 归一化后相同，异名定义应仍可通过。
        cases = (
            ("def test_case(): pass\n", "def \uff54est_other(): pass\n",
             "def \uff54est_case(): pass\n", "<module>.test_case"),
            ("class Tests:\n def test_case(self): pass\n",
             " async def \uff54est_other(self): pass\n",
             " async def \uff54est_case(self): pass\n", "Tests.test_case"),
            ("class Tests: pass\n", "class \uff34estsOther: pass\n",
             "class \uff34ests: pass\n", "<module>.Tests"),
        )
        for first, distinct, collision, label in cases:
            with self.subTest(scope=label):
                self.assertIsNone(_validate_test_definitions(first + distinct))
                with self.assertRaises(ValueError) as raised:
                    _validate_test_definitions(first + collision)
                self.assertIn(f"重复测试定义: {label}，", str(raised.exception))

    def test_diagnostic_reports_file_scope_and_both_definition_lines(self):
        filename = "tests/nested/test_example.py"
        valid = "class Tests:\n def test_case(self): pass\n"
        self.assertIsNone(_validate_test_definitions(valid, filename=filename))
        with self.assertRaises(ValueError) as raised:
            _validate_test_definitions(valid + " def test_case(self): pass\n", filename=filename)
        message = str(raised.exception)
        self.assertIn(filename + ":3:", message)
        self.assertIn("Tests.test_case", message)
        self.assertIn("第 2、3 行", message)

    def test_newline_styles_preserve_duplicate_definition_lines(self):
        filename = "tests/nested/test_newlines.py"
        lines = ("# 源码预检", "class Tests:",
                 " def test_case(self): pass", " async def test_other(self): pass")
        for newline in ("\n", "\r\n", "\r"):
            for final_newline in (False, True):
                with self.subTest(newline=repr(newline), final_newline=final_newline):
                    valid = newline.join(lines) + (newline if final_newline else "")
                    self.assertIsNone(_validate_test_definitions(valid, filename=filename))
                    with self.assertRaises(ValueError) as raised:
                        _validate_test_definitions(
                            valid.replace("test_other", "test_case"), filename=filename)
                    self.assertEqual(str(raised.exception),
                                     f"{filename}:4: 重复测试定义: Tests.test_case，第 3、4 行")

    def test_syntax_errors_preserve_relative_filename_and_line(self):
        valid = "# 源码预检\nclass Tests:\n def test_case(self): pass\n"
        cases = (
            (valid.replace("class Tests:", "class Tests"), 2, "class Tests"),
            (valid.replace(" def test_case", "def test_case"), 3,
             "def test_case(self): pass"),
        )
        for filename in ("tests/nested/test_example.py", "tests/含 空格/test_example.py"):
            with self.subTest(filename=filename):
                self.assertIsNone(_validate_test_definitions(valid, filename=filename))
                for source, line, text in cases:
                    with self.subTest(line=line):
                        with self.assertRaises(SyntaxError) as raised:
                            _validate_test_definitions(source, filename=filename)
                        error = raised.exception
                        self.assertEqual(error.filename, filename)
                        self.assertEqual(error.lineno, line)
                        self.assertEqual(error.text.strip(), text)

    def test_multiline_decorators_report_definition_lines(self):
        filename = "tests/nested/test_decorated.py"
        valid = ("class Tests:\n"
                 " @decorate(\n  'first',\n )\n"
                 " def test_case(self): pass\n"
                 " @decorate(\n  'second',\n )\n"
                 " async def test_other(self): pass\n")
        self.assertIsNone(_validate_test_definitions(valid, filename=filename))
        duplicate = valid.replace("test_other", "test_case")
        with self.assertRaises(ValueError) as raised:
            _validate_test_definitions(duplicate, filename=filename)
        self.assertEqual(str(raised.exception),
                         f"{filename}:9: 重复测试定义: Tests.test_case，第 5、9 行")

    def test_inspected_source_is_never_executed(self):
        sources = (
            "raise AssertionError('module source executed')\n"
            "class Tests:\n def test_case(self): pass\n",
            "class Tests:\n raise AssertionError('class source executed')\n"
            " def test_case(self): pass\n",
        )
        for source in sources:
            with self.subTest(source=source):
                self.assertIsNone(_validate_test_definitions(source))
                with self.assertRaisesRegex(ValueError, "重复测试定义"):
                    _validate_test_definitions(source + " def test_case(self): pass\n")

    def test_decorators_and_defaults_are_never_evaluated(self):
        sentinel = "def sentinel(*args, **kwargs):\n raise AssertionError('source evaluated')\n"
        module_duplicate = "def test_case(): pass\n"
        method_duplicate = " def test_case(self): pass\n"
        cases = (
            ("@sentinel\ndef test_case(): pass\n", module_duplicate),
            ("@sentinel\nclass Tests:\n def test_case(self): pass\n", method_duplicate),
            ("class Tests:\n @sentinel\n def test_case(self): pass\n", method_duplicate),
            ("def test_case(value=sentinel()): pass\n", module_duplicate),
            ("class Tests:\n def test_case(self, value=sentinel()): pass\n", method_duplicate),
            ("class Tests:\n async def test_case(self, *, value=sentinel()): pass\n",
             method_duplicate),
        )
        for definition, duplicate in cases:
            with self.subTest(source=definition):
                source = sentinel + definition
                self.assertIsNone(_validate_test_definitions(source))
                with self.assertRaisesRegex(ValueError, "重复测试定义"):
                    _validate_test_definitions(source + duplicate)

    def test_project_test_sources_have_no_direct_definition_overwrites(self):
        test_root = Path(__file__).resolve().parent
        for path in _test_source_paths(test_root):
            filename = path.relative_to(test_root.parent).as_posix()
            with self.subTest(path=filename):
                self.assertIsNone(_validate_test_file(path, filename=filename, test_root=test_root))
