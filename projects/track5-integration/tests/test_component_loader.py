import importlib.machinery
import sys
import types
import unittest
from unittest.mock import patch

from package import __main__ as entry


ABSENT = object()


class ComponentLoaderTests(unittest.TestCase):
    name = "package._component_cli"
    fixture = entry.PROJECT_ROOT / "tests/fixtures/entry_component.py"
    failing_fixture = entry.PROJECT_ROOT / "tests/fixtures/failing_component.py"

    def test_success_registers_returned_module(self):
        with patch.dict(sys.modules):
            module = entry._load_component("cli", self.fixture)
            self.assertIs(sys.modules[self.name], module)
            self.assertTrue(callable(module.invoke))
            self.assertEqual(module.__file__, str(self.fixture))

    def assert_failed_load_restores(self, previous):
        with patch.dict(sys.modules):
            if previous is ABSENT:
                sys.modules.pop(self.name, None)
            else:
                sys.modules[self.name] = previous
            with self.assertRaisesRegex(RuntimeError, "fixture component import failed"):
                entry._load_component("cli", self.failing_fixture)
            if previous is ABSENT:
                self.assertFalse(self.name in sys.modules, "failed module remains registered")
            else:
                self.assertTrue(self.name in sys.modules, "previous registration lost")
                self.assertIs(sys.modules[self.name], previous)

    def test_failed_import_removes_new_registration(self):
        self.assert_failed_load_restores(ABSENT)

    def test_failed_import_restores_previous_module(self):
        self.assert_failed_load_restores(types.ModuleType("previous_cli"))

    def test_failed_import_preserves_explicit_none_registration(self):
        self.assert_failed_load_restores(None)

    def test_interrupts_propagate_once_and_restore_registration(self):
        for failure in (SystemExit(9), KeyboardInterrupt()):
            for previous in (ABSENT, None, types.ModuleType("previous_cli")):
                with self.subTest(failure=type(failure).__name__, previous=previous):
                    with patch.dict(sys.modules):
                        if previous is ABSENT:
                            sys.modules.pop(self.name, None)
                        else:
                            sys.modules[self.name] = previous

                        def fail(module):
                            self.assertIs(sys.modules[self.name], module)
                            raise failure

                        with patch.object(importlib.machinery.SourceFileLoader,
                                          "exec_module", side_effect=fail) as execute:
                            with self.assertRaises(type(failure)) as raised:
                                entry._load_component("cli", self.fixture)
                            self.assertIs(raised.exception, failure)
                            execute.assert_called_once()
                        if previous is ABSENT:
                            self.assertFalse(self.name in sys.modules, "failed module remains registered")
                        else:
                            self.assertTrue(self.name in sys.modules, "previous registration lost")
                            self.assertIs(sys.modules[self.name], previous)


if __name__ == "__main__":
    unittest.main()
