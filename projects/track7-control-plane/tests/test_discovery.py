"""Check that local test declarations survive automated unittest discovery.

The inventory scans direct test_* methods on module-level classes in immediate
tests/test_*.py files. Full IDs and instance counts must match discovery;
duplicate declarations, omitted/extra IDs and duplicate instances fail the gate.
Nested TestSuites and reordered complete suites are accepted.

loadTestsFromModule forwards load_tests results before discover builds its outer
suite. Return TestSuite([...]) for multiple cases: a bare list, tuple or iterator
raises TypeError during default discover, outside loader.errors. Explicitly
wrapping such a collection in TestSuite is a separate supported construction.
A lone TestCase works with discover, but omitted declarations still fail here.
These compatibility tests replace module import with an in-memory fixture while
keeping the standard discover and outer suite construction paths.

Inherited, nested and dynamically generated tests are outside the static
inventory and need an inventory extension before use. This gate checks discovery,
not execution, skip status or assertions. Loader tracebacks remain intact; partial
error iteration diagnostics use exception notes (Python 3.11+).

Run the complete verification with:
    TMPDIR="$PWD" python3 -W error::SyntaxWarning -m unittest discover -s tests
"""
import ast
from collections import Counter
from pathlib import Path
import sys
from types import ModuleType
import traceback
import unittest
from unittest.mock import patch


def _fixture_module(source, name, *, filename=None):
    module = ModuleType(name)
    if filename is not None:
        module.__file__ = str(filename)
    source_filename = str(filename) if filename is not None else f"{name}.py"
    exec(compile(source, source_filename, "exec"), module.__dict__)
    return module


def _declared_test_ids(source, module):
    identifiers = set()
    declaration_lines = {}
    for node in ast.parse(source, filename=module).body:
        if not isinstance(node, ast.ClassDef):
            continue
        for method in node.body:
            if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not method.name.startswith("test_"):
                continue
            identifier = f"{module}.{node.name}.{method.name}"
            if identifier in identifiers:
                raise ValueError(
                    f"duplicate test method: {identifier} at lines "
                    f"{declaration_lines[identifier]} and {method.lineno}"
                )
            identifiers.add(identifier)
            declaration_lines[identifier] = method.lineno
    return identifiers


def _loaded_test_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _loaded_test_cases(item)
        else:
            yield item


def _loaded_test_ids(suite):
    for case in _loaded_test_cases(suite):
        yield case.id()


def _assert_discovery_matches(expected_ids, loaded_ids, *, load_errors=()):
    if isinstance(load_errors, (str, bytes, bytearray)):
        raise TypeError(
            "load_errors must be an iterable of traceback strings, not "
            f"{type(load_errors).__name__}"
        )
    try:
        error_iterator = iter(load_errors)
    except TypeError as error:
        raise TypeError(
            "load_errors must be iterable of traceback strings, got "
            f"{type(load_errors).__name__}"
        ) from error
    errors = []
    try:
        for index, error in enumerate(error_iterator):
            if not isinstance(error, str):
                raise TypeError(
                    f"load_errors[{index}] must be a string, got {type(error).__name__}"
                )
            errors.append(error)
    except Exception as error:
        if errors:
            error.add_note(
                "test discovery loading errors collected before iteration failed:\n"
                + "\n".join(errors)
            )
        raise
    if errors:
        raise AssertionError("test discovery loading errors:\n" + "\n".join(errors))
    expected = set(expected_ids)
    actual = list(loaded_ids)
    counts = Counter(actual)
    missing = sorted(expected - set(actual))
    unexpected = sorted(set(actual) - expected)
    duplicates = sorted(
        f"{identifier} x{count}"
        for identifier, count in counts.items() if count > 1
    )
    if missing or unexpected or len(actual) != len(expected):
        raise AssertionError(
            f"test discovery mismatch: declared={len(expected)}, loaded={len(actual)}, "
            f"missing={missing}, unexpected={unexpected}, duplicates={duplicates}"
        )


class TestDiscoveryTests(unittest.TestCase):
    def test_fixture_module_names_and_syntax_errors_keep_source_location(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_example(self): pass\n"
        )
        invalid_source = source.replace("test_example(self):", "test_example(self)")
        explicit_path = Path(__file__).resolve().with_name("metadata_fixture.py")
        for filename in (None, explicit_path):
            with self.subTest(filename=filename):
                expected_filename = "metadata_fixture.py" if filename is None else str(filename)
                module = _fixture_module(source, "metadata_fixture", filename=filename)
                self.assertEqual(module.__name__, "metadata_fixture")
                self.assertEqual(module.Case.__module__, module.__name__)
                self.assertEqual(module.Case.test_example.__code__.co_filename, expected_filename)
                if filename is not None:
                    self.assertEqual(module.__file__, expected_filename)
                suite = unittest.TestLoader().loadTestsFromModule(module)
                self.assertEqual(list(_loaded_test_ids(suite)), [
                    "metadata_fixture.Case.test_example",
                ])
                with self.assertRaises(SyntaxError) as error:
                    _fixture_module(invalid_source, "metadata_fixture", filename=filename)
                self.assertEqual(error.exception.filename, expected_filename)
                self.assertEqual(error.exception.lineno, 3)
                self.assertEqual(error.exception.text, invalid_source.splitlines(keepends=True)[2])
                self.assertEqual(error.exception.msg, "expected ':'")
                rendered = "".join(traceback.format_exception(error.exception))
                self.assertIn(f'File "{expected_filename}", line 3', rendered)

    def test_equal_method_names_in_separate_classes_are_allowed(self):
        source = (
            "import unittest\n"
            "class First(unittest.TestCase):\n    def test_example(self): pass\n"
            "class Second(unittest.TestCase):\n    def test_example(self): pass\n"
        )
        expected = _declared_test_ids(source, "example")
        self.assertEqual(expected, {
            "example.First.test_example", "example.Second.test_example",
        })
        module = _fixture_module(source, "example")
        suite = unittest.TestLoader().loadTestsFromModule(module)
        _assert_discovery_matches(expected, _loaded_test_ids(suite))

    def test_inherited_test_ids_match_only_when_explicitly_declared(self):
        for explicit_override in (False, True):
            with self.subTest(explicit_override=explicit_override):
                source = (
                    "import unittest\n"
                    "class Base(unittest.TestCase):\n"
                    "    def test_example(self): pass\n"
                    "class Derived(Base):\n"
                )
                source += ("    def test_example(self): pass\n" if explicit_override
                           else "    pass\n")
                module = _fixture_module(source, "inherited_fixture")
                loader = unittest.TestLoader()
                loaded = list(_loaded_test_ids(loader.loadTestsFromModule(module)))
                self.assertEqual(loader.errors, [])
                self.assertEqual(loaded, [
                    "inherited_fixture.Base.test_example",
                    "inherited_fixture.Derived.test_example",
                ])
                expected = _declared_test_ids(source, module.__name__)
                self.assertEqual(expected, set(loaded) if explicit_override else {loaded[0]})
                if explicit_override:
                    _assert_discovery_matches(expected, loaded, load_errors=loader.errors)
                else:
                    with self.assertRaises(AssertionError) as error:
                        _assert_discovery_matches(expected, loaded, load_errors=loader.errors)
                    self.assertEqual(str(error.exception), (
                        "test discovery mismatch: declared=1, loaded=2, missing=[], "
                        "unexpected=['inherited_fixture.Derived.test_example'], duplicates=[]"
                    ))

    def test_runtime_bound_test_method_is_reported_as_unexpected(self):
        for bind_runtime_method in (False, True):
            with self.subTest(bind_runtime_method=bind_runtime_method):
                source = (
                    "import unittest\n"
                    "class Case(unittest.TestCase):\n"
                    "    def test_declared(self): pass\n"
                    "def runtime_method(self): pass\n"
                )
                if bind_runtime_method:
                    source += "setattr(Case, 'test_runtime', runtime_method)\n"
                module = _fixture_module(source, "dynamic_fixture")
                expected = _declared_test_ids(source, module.__name__)
                self.assertEqual(expected, {"dynamic_fixture.Case.test_declared"})
                loader = unittest.TestLoader()
                loaded = list(_loaded_test_ids(loader.loadTestsFromModule(module)))
                self.assertEqual(loader.errors, [])
                self.assertEqual(loaded, ["dynamic_fixture.Case.test_declared"] + (
                    ["dynamic_fixture.Case.test_runtime"] if bind_runtime_method else []
                ))
                if bind_runtime_method:
                    with self.assertRaises(AssertionError) as error:
                        _assert_discovery_matches(expected, loaded, load_errors=loader.errors)
                    self.assertEqual(str(error.exception), (
                        "test discovery mismatch: declared=1, loaded=2, missing=[], "
                        "unexpected=['dynamic_fixture.Case.test_runtime'], duplicates=[]"
                    ))
                else:
                    _assert_discovery_matches(expected, loaded, load_errors=loader.errors)

    def test_module_test_class_alias_reports_duplicate_runtime_ids(self):
        for add_alias in (False, True):
            with self.subTest(add_alias=add_alias):
                source = (
                    "import unittest\n"
                    "class Case(unittest.TestCase):\n"
                    "    def test_example(self): pass\n"
                )
                if add_alias:
                    source += "Alias = Case\n"
                module = _fixture_module(source, "alias_fixture")
                expected = _declared_test_ids(source, module.__name__)
                self.assertEqual(expected, {"alias_fixture.Case.test_example"})
                loader = unittest.TestLoader()
                suite = loader.loadTestsFromModule(module)
                loaded = list(_loaded_test_ids(suite))
                self.assertEqual(loader.errors, [])
                self.assertEqual(loaded, ["alias_fixture.Case.test_example"] * (2 if add_alias else 1))
                if add_alias:
                    self.assertIs(module.Alias, module.Case)
                    with self.assertRaises(AssertionError) as error:
                        _assert_discovery_matches(expected, loaded, load_errors=loader.errors)
                    self.assertEqual(str(error.exception), (
                        "test discovery mismatch: declared=1, loaded=2, missing=[], "
                        "unexpected=[], duplicates=['alias_fixture.Case.test_example x2']"
                    ))
                else:
                    _assert_discovery_matches(expected, loaded, load_errors=loader.errors)

    def test_imported_test_case_reports_external_id_as_unexpected(self):
        external = _fixture_module(
            "import unittest\n"
            "class ImportedCase(unittest.TestCase):\n"
            "    def test_external(self): pass\n",
            "external_case_fixture",
        )
        source = (
            "import unittest\n"
            "class LocalCase(unittest.TestCase):\n"
            "    def test_local(self): pass\n"
        )
        external_id = "external_case_fixture.ImportedCase.test_external"
        for import_statement, import_count in (
            ("", 0),
            ("import external_case_fixture\n", 0),
            ("from external_case_fixture import ImportedCase\n", 1),
            ("from external_case_fixture import ImportedCase\n" * 2, 1),
            ("from external_case_fixture import ImportedCase as _ImportedCase\n", 1),
            ("from external_case_fixture import ImportedCase as _ImportedCase\n" * 2, 1),
            ("from external_case_fixture import ImportedCase\n"
             "from external_case_fixture import ImportedCase as _ImportedCase\n", 2),
        ):
            with self.subTest(import_statement=import_statement):
                fixture_source = source + import_statement
                with patch.dict(sys.modules, {external.__name__: external}):
                    module = _fixture_module(fixture_source, "importing_fixture")
                    self.assertEqual(sum(
                        value is external.ImportedCase for value in vars(module).values()
                    ), import_count)
                    loader = unittest.TestLoader()
                    loaded = list(_loaded_test_ids(loader.loadTestsFromModule(module)))
                    if import_statement == "import external_case_fixture\n":
                        self.assertIs(module.external_case_fixture, external)
                        self.assertNotIn("ImportedCase", vars(module))
                    if "as _ImportedCase" in import_statement:
                        self.assertIs(module._ImportedCase, external.ImportedCase)
                        if import_count == 1:
                            self.assertNotIn("ImportedCase", vars(module))
                        else:
                            self.assertIs(module.ImportedCase, module._ImportedCase)
                expected = _declared_test_ids(fixture_source, module.__name__)
                self.assertEqual(expected, {"importing_fixture.LocalCase.test_local"})
                self.assertEqual(loader.errors, [])
                self.assertCountEqual(loaded, [external_id] * import_count
                                      + ["importing_fixture.LocalCase.test_local"])
                if import_count:
                    with self.assertRaises(AssertionError) as error:
                        _assert_discovery_matches(expected, loaded, load_errors=loader.errors)
                    duplicates = [f"{external_id} x{import_count}"] if import_count > 1 else []
                    self.assertEqual(str(error.exception), (
                        f"test discovery mismatch: declared=1, loaded={1 + import_count}, "
                        f"missing=[], unexpected=['{external_id}'], duplicates={duplicates}"
                    ))
                else:
                    _assert_discovery_matches(expected, loaded, load_errors=loader.errors)

    def test_empty_modules_have_matching_empty_declarations_and_discovery(self):
        for source in ("", '"""No test cases."""\nVALUE = 1\n'):
            with self.subTest(source=source):
                expected = _declared_test_ids(source, "empty_fixture")
                module = _fixture_module(source, "empty_fixture")
                loader = unittest.TestLoader()
                suite = loader.loadTestsFromModule(module)
                loaded = list(_loaded_test_ids(suite))
                self.assertEqual(expected, set())
                self.assertEqual(loaded, [])
                _assert_discovery_matches(expected, loaded, load_errors=loader.errors)

    def test_invalid_source_preserves_syntax_error_location_and_reason(self):
        source = (
            "class Case:\n"
            "    def test_valid(self): pass\n"
            "    def test_broken(self) pass\n"
        )
        with self.assertRaises(SyntaxError) as error:
            _declared_test_ids(source, "broken_fixture")
        self.assertEqual(error.exception.filename, "broken_fixture")
        self.assertEqual(error.exception.lineno, 3)
        self.assertEqual(error.exception.text, source.splitlines(keepends=True)[2])
        self.assertEqual(error.exception.msg, "expected ':'")
        rendered = "".join(traceback.format_exception(error.exception))
        self.assertIn('File "broken_fixture", line 3', rendered)
        self.assertIn("SyntaxError: expected ':'", rendered)
        corrected = source.replace("test_broken(self) pass", "test_broken(self): pass")
        self.assertEqual(_declared_test_ids(corrected, "broken_fixture"), {
            "broken_fixture.Case.test_valid", "broken_fixture.Case.test_broken",
        })

    def test_duplicate_method_is_rejected_before_it_can_be_overwritten(self):
        source = (
            "class Case:\n"
            "    def test_example(self): pass\n"
            "    def test_example(self): pass\n"
        )
        with self.assertRaises(ValueError) as error:
            _declared_test_ids(source, "example")
        self.assertEqual(
            str(error.exception),
            "duplicate test method: example.Case.test_example at lines 2 and 3",
        )

    def test_duplicate_test_id_across_redefined_classes_reports_both_lines(self):
        source = (
            "class Case:\n"
            "    def test_example(self): pass\n"
            "class Case:\n"
            "    def test_example(self): pass\n"
        )
        with self.assertRaisesRegex(
            ValueError,
            r"duplicate test method: fixture\.Case\.test_example at lines 2 and 4",
        ):
            _declared_test_ids(source, "fixture")

    def test_redefined_test_case_class_is_detected_as_missing_tests(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "class Case(unittest.TestCase):\n"
            "    def test_second(self): pass\n"
        )
        module = _fixture_module(source, "fixture")
        suite = unittest.TestLoader().loadTestsFromModule(module)
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, ["fixture.Case.test_second"])
        with self.assertRaisesRegex(AssertionError, "fixture.Case.test_first"):
            _assert_discovery_matches(_declared_test_ids(source, "fixture"), loaded)

    def test_load_tests_filtering_all_cases_reports_declared_tests_as_missing(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
        )
        module = _fixture_module(source, "filtered_fixture")

        def load_tests(loader, tests, pattern):
            return unittest.TestSuite()

        module.load_tests = load_tests
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(module)
        self.assertEqual(list(_loaded_test_ids(suite)), [])
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(
                _declared_test_ids(source, "filtered_fixture"),
                _loaded_test_ids(suite),
                load_errors=loader.errors,
            )
        self.assertEqual(str(error.exception), (
            "test discovery mismatch: declared=2, loaded=0, "
            "missing=['filtered_fixture.Case.test_first', "
            "'filtered_fixture.Case.test_second'], unexpected=[], duplicates=[]"
        ))

    def test_load_tests_partial_filter_reports_only_omitted_case(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
        )
        module = _fixture_module(source, "partial_fixture")

        def load_tests(loader, tests, pattern):
            return unittest.TestSuite(
                test for test in _loaded_test_cases(tests) if test.id().endswith("test_first")
            )

        module.load_tests = load_tests
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(module)
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, ["partial_fixture.Case.test_first"])
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(
                _declared_test_ids(source, "partial_fixture"), loaded,
                load_errors=loader.errors,
            )
        self.assertEqual(str(error.exception), (
            "test discovery mismatch: declared=2, loaded=1, "
            "missing=['partial_fixture.Case.test_second'], unexpected=[], duplicates=[]"
        ))

    def test_load_tests_duplicate_and_filter_reports_missing_and_duplicate(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
        )
        module = _fixture_module(source, "mixed_fixture")

        def load_tests(loader, tests, pattern):
            first = next(test for test in _loaded_test_cases(tests)
                         if test.id().endswith("test_first"))
            return unittest.TestSuite([first, first])

        module.load_tests = load_tests
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(module)
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, [
            "mixed_fixture.Case.test_first", "mixed_fixture.Case.test_first",
        ])
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(
                _declared_test_ids(source, "mixed_fixture"), loaded,
                load_errors=loader.errors,
            )
        self.assertEqual(str(error.exception), (
            "test discovery mismatch: declared=2, loaded=2, "
            "missing=['mixed_fixture.Case.test_second'], unexpected=[], "
            "duplicates=['mixed_fixture.Case.test_first x2']"
        ))

    def test_load_tests_reordering_complete_suite_passes_discovery_gate(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
        )
        module = _fixture_module(source, "reordered_fixture")

        def load_tests(loader, tests, pattern):
            return unittest.TestSuite(reversed(list(_loaded_test_cases(tests))))

        module.load_tests = load_tests
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(module)
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, [
            "reordered_fixture.Case.test_second",
            "reordered_fixture.Case.test_first",
        ])
        _assert_discovery_matches(
            _declared_test_ids(source, "reordered_fixture"), loaded,
            load_errors=loader.errors,
        )

    def test_load_tests_nested_duplicate_suite_reports_cross_layer_duplicate(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
        )
        module = _fixture_module(source, "nested_fixture")

        def load_tests(loader, tests, pattern):
            case = next(_loaded_test_cases(tests))
            return unittest.TestSuite([
                unittest.TestSuite([case]),
                unittest.TestSuite([unittest.TestSuite([case])]),
            ])

        module.load_tests = load_tests
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(module)
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, [
            "nested_fixture.Case.test_first", "nested_fixture.Case.test_first",
        ])
        with self.assertRaisesRegex(
            AssertionError, r"nested_fixture\.Case\.test_first x2",
        ):
            _assert_discovery_matches(
                _declared_test_ids(source, "nested_fixture"), loaded,
                load_errors=loader.errors,
            )

    def test_load_tests_nested_reordering_complete_suite_passes(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
            "    def test_third(self): pass\n"
        )
        module = _fixture_module(source, "nested_reordered_fixture")

        def load_tests(loader, tests, pattern):
            flat = list(_loaded_test_cases(tests))
            return unittest.TestSuite([
                unittest.TestSuite([flat[2]]),
                unittest.TestSuite([unittest.TestSuite([flat[1], flat[0]])]),
            ])

        module.load_tests = load_tests
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(module)
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, [
            "nested_reordered_fixture.Case.test_third",
            "nested_reordered_fixture.Case.test_second",
            "nested_reordered_fixture.Case.test_first",
        ])
        _assert_discovery_matches(
            _declared_test_ids(source, "nested_reordered_fixture"), loaded,
            load_errors=loader.errors,
        )

    def test_load_tests_returning_single_test_case_is_accepted_by_loader(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_example(self): pass\n"
        )
        module = _fixture_module(source, "single_case_fixture")
        module.load_tests = lambda loader, tests, pattern: module.Case("test_example")
        loader = unittest.TestLoader()
        case = loader.loadTestsFromModule(module)
        self.assertIsInstance(case, unittest.TestCase)
        self.assertEqual(loader.errors, [])
        self.assertEqual(case.id(), "single_case_fixture.Case.test_example")
        discovery_suite = unittest.TestSuite([unittest.TestSuite([case])])
        loaded = list(_loaded_test_ids(discovery_suite))
        self.assertEqual(loaded, [case.id()])
        _assert_discovery_matches(
            _declared_test_ids(source, "single_case_fixture"), loaded,
            load_errors=loader.errors,
        )

    def test_load_tests_returning_test_case_collections_survive_outer_suite(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
        )
        for factory in (list, tuple, iter):
            with self.subTest(factory=factory.__name__):
                module = _fixture_module(source, f"collection_{factory.__name__}_fixture")
                module.load_tests = lambda loader, tests, pattern, factory=factory: factory([
                    module.Case("test_first"), module.Case("test_second"),
                ])
                loader = unittest.TestLoader()
                cases = loader.loadTestsFromModule(module)
                self.assertEqual(loader.errors, [])
                outer_suite = unittest.TestSuite([unittest.TestSuite(cases)])
                loaded = list(_loaded_test_ids(outer_suite))
                self.assertEqual(loaded, [
                    f"collection_{factory.__name__}_fixture.Case.test_first",
                    f"collection_{factory.__name__}_fixture.Case.test_second",
                ])
                _assert_discovery_matches(
                    _declared_test_ids(source, f"collection_{factory.__name__}_fixture"),
                    loaded, load_errors=loader.errors,
                )
                module.load_tests = lambda loader, tests, pattern, factory=factory: factory([
                    module.Case("test_first"), module.Case("test_second"),
                    module.Case("test_first"),
                ])
                duplicate_suite = unittest.TestSuite([
                    unittest.TestSuite(loader.loadTestsFromModule(module)),
                ])
                duplicate_ids = list(_loaded_test_ids(duplicate_suite))
                self.assertEqual(duplicate_ids, loaded + loaded[:1])
                with self.assertRaises(AssertionError) as error:
                    _assert_discovery_matches(
                        _declared_test_ids(source, module.__name__), duplicate_ids,
                        load_errors=loader.errors,
                    )
                self.assertEqual(str(error.exception), (
                    "test discovery mismatch: declared=2, loaded=3, "
                    "missing=[], unexpected=[], "
                    f"duplicates=['{module.__name__}.Case.test_first x2']"
                ))

    def test_discover_requires_suite_for_unwrapped_test_case_collections(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
        )
        path = Path(__file__).resolve()
        for factory in (list, tuple, iter, unittest.TestSuite):
            with self.subTest(factory=factory.__name__):
                module = _fixture_module(source, path.stem, filename=path)
                module.load_tests = lambda loader, tests, pattern, factory=factory: factory([
                    module.Case("test_first"), module.Case("test_second"),
                ])
                loader = unittest.TestLoader()
                with patch.object(loader, "_get_module_from_name", return_value=module) as imported:
                    if factory is unittest.TestSuite:
                        suite = loader.discover(str(path.parent), pattern=path.name)
                        loaded = list(_loaded_test_ids(suite))
                        self.assertEqual(loaded, [
                            f"{path.stem}.Case.test_first", f"{path.stem}.Case.test_second",
                        ])
                        _assert_discovery_matches(
                            _declared_test_ids(source, path.stem), loaded,
                            load_errors=loader.errors,
                        )
                    else:
                        with self.assertRaisesRegex(TypeError, "is not callable"):
                            loader.discover(str(path.parent), pattern=path.name)
                    imported.assert_called_once_with(path.stem)
                self.assertEqual(loader.errors, [])

    def test_discover_single_test_case_return_checks_for_omitted_declarations(self):
        path = Path(__file__).resolve()
        for declared_count in (1, 2):
            with self.subTest(declared_count=declared_count):
                source = (
                    "import unittest\n"
                    "class Case(unittest.TestCase):\n"
                    "    def test_first(self): pass\n"
                )
                if declared_count == 2:
                    source += "    def test_second(self): pass\n"
                module = _fixture_module(source, path.stem, filename=path)
                module.load_tests = lambda loader, tests, pattern: module.Case("test_first")
                loader = unittest.TestLoader()
                with patch.object(loader, "_get_module_from_name", return_value=module) as imported:
                    suite = loader.discover(str(path.parent), pattern=path.name)
                    imported.assert_called_once_with(path.stem)
                self.assertEqual(loader.errors, [])
                self.assertEqual(suite.countTestCases(), 1)
                loaded = list(_loaded_test_ids(suite))
                self.assertEqual(loaded, [f"{path.stem}.Case.test_first"])
                expected = _declared_test_ids(source, path.stem)
                if declared_count == 1:
                    _assert_discovery_matches(expected, loaded, load_errors=loader.errors)
                else:
                    with self.assertRaises(AssertionError) as error:
                        _assert_discovery_matches(expected, loaded, load_errors=loader.errors)
                    self.assertEqual(str(error.exception), (
                        "test discovery mismatch: declared=2, loaded=1, "
                        f"missing=['{path.stem}.Case.test_second'], unexpected=[], duplicates=[]"
                    ))

    def test_test_method_replaced_by_class_attribute_is_detected(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_example(self): pass\n"
            "    test_example = None\n"
        )
        module = _fixture_module(source, "fixture")
        suite = unittest.TestLoader().loadTestsFromModule(module)
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, [])
        with self.assertRaisesRegex(AssertionError, "fixture.Case.test_example"):
            _assert_discovery_matches(_declared_test_ids(source, "fixture"), loaded)

    def test_duplicate_loaded_test_instance_is_detected(self):
        expected = {"fixture.Case.test_example"}
        duplicate_instances = ["fixture.Case.test_example"] * 2
        with self.assertRaisesRegex(AssertionError, r"declared=1, loaded=2.*fixture\.Case\.test_example x2"):
            _assert_discovery_matches(expected, duplicate_instances)

    def test_multiple_duplicate_diagnostics_are_sorted_independent_of_load_order(self):
        expected = {"fixture.Case.test_alpha", "fixture.Case.test_zeta"}
        loaded_orders = (
            ["fixture.Case.test_zeta", "fixture.Case.test_alpha",
             "fixture.Case.test_zeta", "fixture.Case.test_alpha", "fixture.Case.test_alpha"],
            ["fixture.Case.test_alpha", "fixture.Case.test_alpha",
             "fixture.Case.test_alpha", "fixture.Case.test_zeta", "fixture.Case.test_zeta"],
        )
        messages = []
        for loaded in loaded_orders:
            with self.assertRaises(AssertionError) as error:
                _assert_discovery_matches(expected, loaded)
            messages.append(str(error.exception))
        self.assertEqual(messages[0], messages[1])
        self.assertEqual(messages[0], (
            "test discovery mismatch: declared=2, loaded=5, missing=[], unexpected=[], "
            "duplicates=['fixture.Case.test_alpha x3', 'fixture.Case.test_zeta x2']"
        ))

    def test_nested_suites_preserve_duplicate_ids_for_discovery_gate(self):
        source = (
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            "    def test_first(self): pass\n"
            "    def test_second(self): pass\n"
        )
        module = _fixture_module(source, "fixture")
        suite = unittest.TestSuite([
            unittest.TestSuite(), module.Case("test_first"),
            unittest.TestSuite([unittest.TestSuite([module.Case("test_second")])]),
        ])
        expected = _declared_test_ids(source, "fixture")
        loaded = list(_loaded_test_ids(suite))
        self.assertEqual(loaded, ["fixture.Case.test_first", "fixture.Case.test_second"])
        _assert_discovery_matches(expected, loaded)
        suite.addTest(unittest.TestSuite([module.Case("test_first")]))
        self.assertEqual(list(_loaded_test_ids(suite)), loaded + [loaded[0]])
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(expected, _loaded_test_ids(suite))
        self.assertEqual(str(error.exception), (
            "test discovery mismatch: declared=2, loaded=3, missing=[], unexpected=[], "
            "duplicates=['fixture.Case.test_first x2']"
        ))

    def test_equal_counts_with_replaced_test_identifier_are_detected(self):
        expected = {"fixture.Case.test_expected"}
        loaded = ["fixture.Case.test_actual"]
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(expected, loaded)
        self.assertIn("missing=['fixture.Case.test_expected']", str(error.exception))
        self.assertIn("unexpected=['fixture.Case.test_actual']", str(error.exception))

    def test_empty_load_error_iterator_falls_through_to_identifier_check(self):
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(
                {"fixture.Case.test_expected"},
                ["fixture.Case.test_actual"],
                load_errors=iter(()),
            )
        self.assertEqual(str(error.exception), (
            "test discovery mismatch: declared=1, loaded=1, "
            "missing=['fixture.Case.test_expected'], "
            "unexpected=['fixture.Case.test_actual'], duplicates=[]"
        ))

    def test_empty_load_error_generator_is_consumed_once_on_matching_ids(self):
        consumed = []

        def load_errors():
            consumed.append("started")
            if False:
                yield "unreachable"
            consumed.append("finished")

        expected = {"fixture.Case.test_expected"}
        _assert_discovery_matches(expected, ["fixture.Case.test_expected"],
                                  load_errors=load_errors())
        self.assertEqual(consumed, ["started", "finished"])

    def test_load_error_iterator_failure_preserves_original_exception_context(self):
        cause = OSError("traceback source unavailable")
        failure = RuntimeError("loading error iteration failed")
        partial_error = "ImportError: earlier loading failure"

        def load_errors():
            yield partial_error
            try:
                raise cause
            except OSError:
                raise failure from cause

        with self.assertRaises(RuntimeError) as error:
            _assert_discovery_matches(
                {"fixture.Case.test_expected"}, ["fixture.Case.test_actual"],
                load_errors=load_errors(),
            )
        self.assertIs(error.exception, failure)
        self.assertIs(error.exception.__cause__, cause)
        self.assertIs(error.exception.__context__, cause)
        self.assertEqual(getattr(error.exception, "__notes__", []), [
            "test discovery loading errors collected before iteration failed:\n"
            + partial_error,
        ])
        self.assertIn(partial_error, "".join(traceback.format_exception(error.exception)))

    def test_non_string_load_errors_preserve_valid_prefix_in_diagnostic(self):
        partial_error = "ImportError: earlier loading failure"
        for prefix in ([], [partial_error]):
            for invalid in (None, 7, b"invalid traceback"):
                with self.subTest(prefix=len(prefix), invalid_type=type(invalid).__name__):
                    with self.assertRaises(TypeError) as error:
                        _assert_discovery_matches(
                            (), (), load_errors=iter(prefix + [invalid]),
                        )
                    self.assertEqual(str(error.exception), (
                        f"load_errors[{len(prefix)}] must be a string, "
                        f"got {type(invalid).__name__}"
                    ))
                    expected_notes = [
                        "test discovery loading errors collected before iteration failed:\n"
                        + partial_error,
                    ] if prefix else []
                    self.assertEqual(getattr(error.exception, "__notes__", []), expected_notes)

    def test_custom_error_iterator_yielding_none_retains_valid_prefix_note(self):
        partial_error = "ImportError: earlier loading failure"

        class ErrorIterator:
            def __init__(self):
                self.items = iter((partial_error, None))

            def __iter__(self):
                return self

            def __next__(self):
                return next(self.items)

        with self.assertRaisesRegex(
            TypeError, r"load_errors\[1\] must be a string, got NoneType",
        ) as error:
            _assert_discovery_matches((), (), load_errors=ErrorIterator())
        self.assertEqual(getattr(error.exception, "__notes__", []), [
            "test discovery loading errors collected before iteration failed:\n"
            + partial_error,
        ])

    def test_custom_error_iterator_raises_after_prefix_and_preserves_chain(self):
        partial_error = "ImportError: earlier loading failure"
        cause = OSError("iterator source failed")
        failure = RuntimeError("iterator next failed")
        failure.add_note("pre-existing diagnostic note")

        class ErrorIterator:
            def __init__(self):
                self.started = False

            def __iter__(self):
                return self

            def __next__(self):
                if not self.started:
                    self.started = True
                    return partial_error
                try:
                    raise cause
                except OSError:
                    raise failure from cause

        with self.assertRaises(RuntimeError) as error:
            _assert_discovery_matches((), (), load_errors=ErrorIterator())
        self.assertIs(error.exception, failure)
        self.assertIs(error.exception.__cause__, cause)
        self.assertIs(error.exception.__context__, cause)
        self.assertEqual(getattr(error.exception, "__notes__", []), [
            "pre-existing diagnostic note",
            "test discovery loading errors collected before iteration failed:\n"
            + partial_error,
        ])
        rendered = "".join(traceback.format_exception(error.exception))
        self.assertLess(rendered.index("pre-existing diagnostic note"), rendered.index(partial_error))
        self.assertIn(partial_error, rendered)
        self.assertIn("iterator source failed", rendered)

    def test_load_errors_string_is_rejected_instead_of_split_into_characters(self):
        with self.assertRaisesRegex(
            TypeError,
            "load_errors must be an iterable of traceback strings, not str",
        ):
            _assert_discovery_matches((), (), load_errors="ImportError: broken")

    def test_bytes_load_errors_container_is_rejected_as_a_container(self):
        for value in (b"ImportError: broken", bytearray(b"ImportError: broken")):
            with self.subTest(container=type(value).__name__):
                with self.assertRaisesRegex(
                    TypeError,
                    f"load_errors must be an iterable of traceback strings, not {type(value).__name__}",
                ):
                    _assert_discovery_matches((), (), load_errors=value)

    def test_non_iterable_load_errors_are_rejected_before_identifier_comparison(self):
        for value in (None, 0, 1.5, object()):
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(TypeError) as error:
                    _assert_discovery_matches(
                        {"expected.test_id"}, ["unexpected.test_id"],
                        load_errors=value,
                    )
                self.assertEqual(str(error.exception), (
                    "load_errors must be iterable of traceback strings, got "
                    f"{type(value).__name__}"
                ))
                self.assertIsInstance(error.exception.__cause__, TypeError)
                self.assertNotIn("test discovery mismatch:", str(error.exception))

    def test_custom_load_errors_iter_failure_preserves_exception_chain(self):
        cause = OSError("custom iterator setup failed")
        failure = RuntimeError("custom __iter__ failed")

        class BrokenIterable:
            def __iter__(self):
                try:
                    raise cause
                except OSError:
                    raise failure from cause

        with self.assertRaises(RuntimeError) as error:
            _assert_discovery_matches((), (), load_errors=BrokenIterable())
        self.assertIs(error.exception, failure)
        self.assertIs(error.exception.__cause__, cause)
        self.assertIs(error.exception.__context__, cause)

    def test_custom_load_errors_iter_returning_non_iterator_keeps_typeerror_cause(self):
        class BrokenIterable:
            def __iter__(self):
                return 7

        with self.assertRaisesRegex(
            TypeError,
            "load_errors must be iterable of traceback strings, got BrokenIterable",
        ) as error:
            _assert_discovery_matches((), (), load_errors=BrokenIterable())
        self.assertIsInstance(error.exception.__cause__, TypeError)
        self.assertIn("iter() returned non-iterator", str(error.exception.__cause__))

    def test_missing_unexpected_and_duplicate_ids_are_reported_together(self):
        expected = {"fixture.Case.test_alpha", "fixture.Case.test_beta"}
        loaded = ["fixture.Case.test_alpha", "fixture.Case.test_alpha",
                  "fixture.Case.test_unexpected"]
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(expected, loaded)
        self.assertEqual(str(error.exception), (
            "test discovery mismatch: declared=2, loaded=3, "
            "missing=['fixture.Case.test_beta'], "
            "unexpected=['fixture.Case.test_unexpected'], "
            "duplicates=['fixture.Case.test_alpha x2']"
        ))

    def test_loading_error_reports_original_traceback(self):
        module = ModuleType("broken_fixture")

        def load_tests(loader, tests, pattern):
            raise ImportError("fixture dependency unavailable")

        module.load_tests = load_tests
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromModule(module)
        self.assertEqual(len(loader.errors), 1)
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(
                {"broken_fixture.Case.test_expected"},
                ["broken_fixture.Case.test_unexpected"],
                load_errors=loader.errors,
            )
        message = str(error.exception)
        self.assertIn("test discovery loading errors:", message)
        self.assertIn("ImportError: fixture dependency unavailable", message)
        self.assertIn(loader.errors[0], message)
        self.assertNotIn("test discovery mismatch:", message)

    def test_multiple_loading_errors_keep_loader_order_and_full_tracebacks(self):
        loader = unittest.TestLoader()
        suites = []
        for name, reason in (("first", "first import failed"),
                             ("second", "second syntax failed")):
            module = ModuleType(f"broken_{name}")

            def load_tests(loader, tests, pattern, reason=reason):
                raise ImportError(reason)

            module.load_tests = load_tests
            suites.append(loader.loadTestsFromModule(module))
        self.assertEqual(len(loader.errors), 2)
        suite = unittest.TestSuite(suites)
        with self.assertRaises(AssertionError) as error:
            _assert_discovery_matches(
                {"expected.test_id"}, ["unexpected.test_id"],
                load_errors=loader.errors,
            )
        message = str(error.exception)
        first_position = message.index("ImportError: first import failed")
        second_position = message.index("ImportError: second syntax failed")
        self.assertLess(first_position, second_position)
        for traceback in loader.errors:
            self.assertIn(traceback, message)
        self.assertNotIn("test discovery mismatch:", message)
        consumed = []

        def error_stream():
            for traceback in loader.errors:
                consumed.append(traceback)
                yield traceback

        errors = error_stream()
        with self.assertRaises(AssertionError) as iterator_error:
            _assert_discovery_matches(
                {"expected.test_id"}, ["unexpected.test_id"], load_errors=errors,
            )
        self.assertEqual(str(iterator_error.exception), message)
        self.assertEqual(consumed, loader.errors)
        self.assertEqual(list(errors), [])

    def test_all_declared_tests_are_discovered_exactly_once(self):
        directory = Path(__file__).resolve().parent
        expected = set()
        for path in sorted(directory.glob("test_*.py")):
            with self.subTest(file=path.name):
                expected.update(_declared_test_ids(
                    path.read_text(encoding="utf-8"), path.stem,
                ))
        loader = unittest.TestLoader()
        suite = loader.discover(str(directory), pattern="test_*.py")
        _assert_discovery_matches(
            expected, _loaded_test_ids(suite), load_errors=loader.errors,
        )


if __name__ == "__main__":
    unittest.main()
