import contextlib
import io
import json
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

from package import assemble, dispatch_cli
from package import __main__ as entry


class DynamicEntrypointTests(unittest.TestCase):
    def arguments(self):
        args = []
        for role in entry.ROLES:
            fixture = "dynamic_component.py" if role == "cli" else "entry_component.py"
            args.extend((f"--{role}", f"tests/fixtures/{fixture}"))
        return args + ["--entrypoint", "invoke", "--", "assess"]

    def assert_execution(self, output):
        self.assertEqual(json.loads(output), {"lookups": 1, "args": ["assess"]})
        cli = sys.modules["package._component_cli"]
        self.assertEqual(cli.lookups, 1)
        self.assertEqual(cli.calls, [["assess"]])
        self.assertNotIn("invoke", cli.__dict__)

    def test_main_executes_preflight_callable_without_resolving_again(self):
        with patch.dict(sys.modules):
            output = io.StringIO()
            argv = self.arguments()
            original = list(argv)
            with contextlib.redirect_stdout(output):
                self.assertEqual(entry.main(argv), 7)
            self.assertEqual(argv, original)
            self.assert_execution(output.getvalue())

    def test_public_dispatch_resolves_once_and_copies_arguments(self):
        with patch.dict(sys.modules):
            cli = entry._load_component("cli", entry.PROJECT_ROOT / "tests/fixtures/dynamic_component.py")
            modules = {role: types.ModuleType(role) for role in ("core", "blackboard", "gate")}
            components = assemble(cli=cli, **modules)
            argv = ["assess"]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(dispatch_cli(components, argv, entrypoint="invoke"), 7)
            self.assertEqual(argv, ["assess"])
            self.assert_execution(output.getvalue())

    def test_executable_runs_dynamic_entrypoint_once(self):
        result = subprocess.run([sys.executable, "-B", "-m", "package", *self.arguments()],
                                cwd=entry.PROJECT_ROOT, capture_output=True, text=True,
                                timeout=10)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"lookups": 1, "args": ["assess"]})
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
