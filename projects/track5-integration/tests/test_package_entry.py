import types
import unittest

from package import Components, assemble, dispatch_cli


class PackageEntryTests(unittest.TestCase):
    def test_assemble_preserves_named_module_references(self):
        modules = [types.ModuleType(name) for name in ("core", "cli", "blackboard", "gate")]
        result = assemble(core=modules[0], cli=modules[1], blackboard=modules[2], gate=modules[3])
        self.assertIsInstance(result, Components)
        self.assertEqual((result.core, result.cli, result.blackboard, result.gate), tuple(modules))

    def test_assemble_rejects_non_module_component(self):
        with self.assertRaisesRegex(TypeError, "core"):
            assemble(core=object(), cli=types.ModuleType("cli"),
                     blackboard=types.ModuleType("blackboard"), gate=types.ModuleType("gate"))

    def test_assemble_reports_every_invalid_component(self):
        with self.assertRaises(TypeError) as raised:
            assemble(core=None, cli=types.ModuleType("cli"),
                     blackboard=None, gate=types.ModuleType("gate"))
        self.assertIn("core, blackboard", str(raised.exception))


class CliDispatchTests(unittest.TestCase):
    def setUp(self):
        modules = {name: types.ModuleType(name)
                   for name in ("core", "cli", "blackboard", "gate")}
        self.components = assemble(**modules)
        self.calls = []

        def invoke(argv):
            self.calls.append(list(argv))
            argv.append("worker-local")
            return 7

        self.components.cli.invoke = invoke

    def test_explicit_entry_receives_arguments_and_preserves_exit_code(self):
        argv = ["assess", "--mode", "observe", "literal;$(no-shell)"]
        self.assertEqual(dispatch_cli(self.components, argv, entrypoint="invoke"), 7)
        self.assertEqual(self.calls, [argv])
        self.assertNotIn("worker-local", argv)

    def test_empty_argument_list_is_forwarded(self):
        self.assertEqual(dispatch_cli(self.components, [], entrypoint="invoke"), 7)
        self.assertEqual(self.calls, [[]])

    def test_invalid_entrypoints_are_rejected_before_execution(self):
        self.components.cli.constant = 0
        self.components.cli._private = self.components.cli.invoke
        for entrypoint in (None, "", "_private", "cli.invoke", "missing", "constant"):
            with self.subTest(entrypoint=entrypoint):
                with self.assertRaises(ValueError):
                    dispatch_cli(self.components, [], entrypoint=entrypoint)
        self.assertEqual(self.calls, [])

    def test_invalid_arguments_are_rejected_before_execution(self):
        for argv in (None, "assess", b"assess", ("assess",), ["assess", 1]):
            with self.subTest(argv=argv):
                with self.assertRaises(TypeError):
                    dispatch_cli(self.components, argv, entrypoint="invoke")
        self.assertEqual(self.calls, [])

    def test_unassembled_components_are_rejected(self):
        with self.assertRaises(TypeError):
            dispatch_cli(object(), [], entrypoint="invoke")

    def test_non_integer_exit_codes_are_rejected(self):
        for result in (None, True, "0"):
            with self.subTest(result=result):
                self.components.cli.invoke = lambda argv: result
                with self.assertRaisesRegex(TypeError, "integer exit code"):
                    dispatch_cli(self.components, [], entrypoint="invoke")

    def test_worker_failure_propagates_without_retry(self):
        failure = RuntimeError("authorization failed")

        def fail(argv):
            self.calls.append(argv)
            raise failure

        self.components.cli.invoke = fail
        with self.assertRaises(RuntimeError) as raised:
            dispatch_cli(self.components, ["assess"], entrypoint="invoke")
        self.assertIs(raised.exception, failure)
        self.assertEqual(self.calls, [["assess"]])


    def test_public_identifier_boundaries_are_accepted(self):
        for name in ("invoke_2", "执行"):
            with self.subTest(name=name):
                setattr(self.components.cli, name, self.components.cli.invoke)
                self.assertEqual(dispatch_cli(self.components, ["assess"], entrypoint=name), 7)
        self.assertEqual(self.calls, [["assess"], ["assess"]])


if __name__ == "__main__":
    unittest.main()
