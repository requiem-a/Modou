import io
import json
import subprocess
import sys
import unittest
import runpy
import os
import shlex
import shutil
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO, TextIOWrapper
from pathlib import Path
from unittest import mock

from docs.verify_all import (ROOT, REQUIRED_FILES, checks, validate_assets,
                             validate_document_commands, validate_shell_commands,
                             validate_document_links, validate_navigation, run_checks, main, OUTPUT_LIMIT,
                             escape_control_characters, write_all, validate_workflow_reference)


class VerifyAllTests(unittest.TestCase):
    def test_no_checks_returns_success_without_running_or_writing(self):
        output, errors = mock.Mock(), mock.Mock()
        runner = mock.Mock()
        with mock.patch("docs.verify_all.checks", return_value=()):
            with redirect_stdout(output), redirect_stderr(errors):
                status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 0)
        runner.assert_not_called()
        output.write.assert_not_called()
        output.flush.assert_not_called()
        errors.write.assert_not_called()
        errors.flush.assert_not_called()

    def test_check_list_generation_error_propagates_before_running(self):
        output, errors = mock.Mock(), mock.Mock()
        runner = mock.Mock()
        with mock.patch("docs.verify_all.checks", side_effect=RuntimeError("check setup failed")):
            with redirect_stdout(output), redirect_stderr(errors):
                with self.assertRaisesRegex(RuntimeError, "check setup failed"):
                    run_checks(ROOT, runner=runner)
        runner.assert_not_called()
        output.write.assert_not_called()
        output.flush.assert_not_called()
        errors.write.assert_not_called()
        errors.flush.assert_not_called()

    def test_unexpected_runner_error_propagates_and_stops_checks(self):
        output, errors = mock.Mock(), mock.Mock()
        runner = mock.Mock(side_effect=RuntimeError("runner configuration failed"))
        with redirect_stdout(output), redirect_stderr(errors):
            with self.assertRaisesRegex(RuntimeError, "runner configuration failed"):
                run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)
        output.write.assert_not_called()
        output.flush.assert_not_called()
        errors.write.assert_not_called()
        errors.flush.assert_not_called()

    def test_runner_result_missing_returncode_propagates_without_diagnostic(self):
        output, errors = mock.Mock(), mock.Mock()
        runner = mock.Mock(return_value=object())
        with redirect_stdout(output), redirect_stderr(errors):
            with self.assertRaises(AttributeError):
                run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)
        output.write.assert_not_called()
        output.flush.assert_not_called()
        errors.write.assert_not_called()
        errors.flush.assert_not_called()

    def test_runner_result_rejects_non_integer_exit_codes(self):
        for value in (None, True, "0", 0.0):
            with self.subTest(value=value):
                output, errors = mock.Mock(), mock.Mock()
                result = type("Result", (), {"returncode": value})()
                runner = mock.Mock(return_value=result)
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaisesRegex(TypeError, "non-integer exit code"):
                        run_checks(ROOT, runner=runner)
                self.assertEqual(runner.call_count, 1)
                output.write.assert_not_called()
                output.flush.assert_not_called()
                errors.write.assert_not_called()
                errors.flush.assert_not_called()

    def test_main_propagates_invalid_exit_code_without_check_pass(self):
        output, errors = StringIO(), StringIO()
        malformed = type("Result", (), {"returncode": None})()

        def run_with_malformed_result(root):
            return run_checks(root, runner=mock.Mock(return_value=malformed))

        with mock.patch("docs.verify_all.run_checks", side_effect=run_with_malformed_result):
            with redirect_stdout(output), redirect_stderr(errors):
                with self.assertRaisesRegex(TypeError, "non-integer exit code"):
                    main()
        self.assertEqual(output.getvalue(), "PASS: documented command coverage\n")
        self.assertEqual(errors.getvalue(), "")

    def test_cli_entry_propagates_invalid_exit_code_without_success_exit(self):
        output, errors = StringIO(), StringIO()
        malformed = type("Result", (), {"returncode": None})()
        with mock.patch("subprocess.run", return_value=malformed):
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaisesRegex(TypeError, "non-integer exit code"):
                        runpy.run_path(str(ROOT / "docs/verify_all.py"),
                                       run_name="__main__")
        self.assertEqual(output.getvalue(), "PASS: documented command coverage\n")
        self.assertEqual(errors.getvalue(), "")

    def test_cli_invalid_later_exit_code_keeps_only_completed_passes(self):
        output, errors = StringIO(), StringIO()
        malformed = type("Result", (), {"returncode": None})()
        outcomes = [subprocess.CompletedProcess([], 0, stdout="", stderr=""), malformed]
        runner = mock.Mock(side_effect=outcomes)
        with mock.patch("subprocess.run", runner):
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaisesRegex(TypeError, "non-integer exit code"):
                        runpy.run_path(str(ROOT / "docs/verify_all.py"),
                                       run_name="__main__")
        self.assertEqual(runner.call_count, 2)
        self.assertEqual(output.getvalue().splitlines(), [
            "PASS: documented command coverage", "PASS: task card JSON"] )
        self.assertNotIn("PASS: adapter guide", output.getvalue())
        self.assertEqual(errors.getvalue(), "")

    def test_empty_write_all_does_not_write_or_flush(self):
        class BufferedStream:
            def __init__(self):
                self.events = []

            def write(self, text):
                self.events.append(("write", text))
                return len(text)

            def flush(self):
                self.events.append(("flush", None))

        stream = BufferedStream()
        write_all(stream, "")
        self.assertEqual(stream.events, [])

    def test_validation_assets_are_present(self):
        validate_assets(Path(__file__).resolve().parents[1])
        self.assertEqual(len(checks()), 4)

    def test_missing_asset_is_rejected(self):
        with mock.patch("docs.verify_all.REQUIRED_FILES", REQUIRED_FILES + ("missing-test-only",)):
            with self.assertRaisesRegex(ValueError, "missing verification assets"):
                validate_assets(ROOT)

    def test_entry_point_reports_missing_core_docs_and_helpers(self):
        for missing in ("docs/missing-core.md", "docs/missing-helper.py"):
            with self.subTest(missing=missing):
                output = StringIO()
                success = StringIO()
                with mock.patch("docs.verify_all.REQUIRED_FILES", REQUIRED_FILES + (missing,)):
                    with redirect_stdout(success), redirect_stderr(output):
                        status = main(validate_only=True)
                self.assertEqual(status, 1)
                self.assertEqual(success.getvalue(), "")
                self.assertIn("FAIL: documentation validation", output.getvalue())
                self.assertIn(missing, output.getvalue())

    def test_unreadable_markdown_reports_relative_path(self):
        target = ROOT / "docs/adapters.md"
        original_read_text = Path.read_text

        def read_with_error(path, *args, **kwargs):
            if path == target:
                raise PermissionError("read denied")
            return original_read_text(path, *args, **kwargs)

        output = StringIO()
        with mock.patch.object(Path, "read_text", read_with_error):
            with redirect_stderr(output):
                status = main(validate_only=True)
        self.assertEqual(status, 1)
        self.assertIn("docs/adapters.md: could not be read", output.getvalue())

    def test_quickstart_invocation_drift_stops_static_and_default_modes(self):
        original_read_text = Path.read_text

        def read_with_drift(path, *args, **kwargs):
            text = original_read_text(path, *args, **kwargs)
            if path == ROOT / "docs/quickstart.md":
                return text.replace("`python3 verify_all.py`", "`python3 docs/verify_all.py`", 1)
            return text

        for validate_only in (False, True):
            with self.subTest(validate_only=validate_only):
                output, errors = StringIO(), StringIO()
                with mock.patch.object(Path, "read_text", read_with_drift):
                    with mock.patch("docs.verify_all.run_checks") as runner:
                        with redirect_stdout(output), redirect_stderr(errors):
                            status = main(validate_only=validate_only)
                self.assertEqual(status, 1)
                self.assertEqual(output.getvalue(), "")
                self.assertIn("FAIL: documentation validation: docs/quickstart.md: missing verifier invocation context", errors.getvalue())
                runner.assert_not_called()

    def test_real_cli_rejects_quickstart_guidance_drift_and_accepts_fix(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            project = Path(directory)
            shutil.copytree(ROOT / "docs", project / "docs",
                            ignore=shutil.ignore_patterns("__pycache__"))
            (project / "tests").mkdir()
            quickstart = project / "docs/quickstart.md"
            original = quickstart.read_text(encoding="utf-8")
            mutations = (
                ("`python3 verify_all.py`", "`python3 docs/verify_all.py`",
                 "如果当前目录是 `docs/`，使用 `python3 verify_all.py`"),
                ("交付物标明自动化来源", "", "交付物标明自动化来源"),
                ("黑板记录 `deliver` 事件", "", "黑板记录 `deliver` 事件"),
            )
            for phrase, replacement, missing in mutations:
                invalid = original.replace(phrase, replacement, 1)
                self.assertNotEqual(invalid, original)
                quickstart.write_bytes(invalid.encode("utf-8"))
                for arguments in ([], ["--validate-only"]):
                    with self.subTest(missing=missing, arguments=arguments):
                        result = subprocess.run(
                            [sys.executable, "verify_all.py", *arguments], cwd=project / "docs",
                            text=True, encoding="utf-8", capture_output=True, timeout=10)
                        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                        self.assertEqual(result.stdout, "")
                        self.assertEqual(result.stderr,
                            "FAIL: documentation validation: docs/quickstart.md: "
                            f"missing verifier invocation context: {missing}\n")
            quickstart.write_bytes(original.encode("utf-8"))
            repaired = subprocess.run(
                [sys.executable, "verify_all.py", "--validate-only"], cwd=project / "docs",
                text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(repaired.returncode, 0, repaired.stdout + repaired.stderr)
            self.assertEqual(repaired.stdout, "PASS: documented command coverage\n")
            self.assertEqual(repaired.stderr, "")

    def test_real_cli_blocks_workflow_rule_drift_and_passes_after_repair(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            project = Path(directory)
            shutil.copytree(ROOT / "docs", project / "docs",
                            ignore=shutil.ignore_patterns("__pycache__"))
            (project / "tests").mkdir()
            marker = project / "tests-started"
            (project / "tests/test_workflow_probe.py").write_text(
                "import unittest\nfrom pathlib import Path\n"
                "from docs.verify_all import validate_workflow_reference\n"
                "class WorkflowProbe(unittest.TestCase):\n"
                "    def test_repaired_reference(self):\n"
                "        root = Path(__file__).resolve().parents[1]\n"
                "        reference = root / 'docs/workflow-reference.md'\n"
                "        self.assertTrue(validate_workflow_reference(reference.read_text(encoding='utf-8')))\n"
                "        (root / 'tests-started').write_bytes(reference.read_bytes())\n",
                encoding="utf-8")
            reference = project / "docs/workflow-reference.md"
            original = reference.read_bytes()
            text = original.decode("utf-8")
            last = next(line for line in text.splitlines() if line.startswith("| 跟进 |"))
            cases = (
                (text.replace("默认 `observe` 只记录 `would-accept`", "默认 `auto` 自动执行", 1),
                 "workflow reference rule mismatch: 授权"),
                (text.replace(last, last + "\n| 未登记阶段 | 额外规则 | 说明 |", 1),
                 "workflow table must end after the eight registered stages"),
            )
            for invalid, diagnostic in cases:
                self.assertNotEqual(invalid.encode("utf-8"), original)
                reference.write_bytes(invalid.encode("utf-8"))
                for arguments in ([], ["--validate-only"]):
                    with self.subTest(arguments=arguments, diagnostic=diagnostic):
                        result = subprocess.run(
                            [sys.executable, "docs/verify_all.py", *arguments], cwd=project,
                            text=True, encoding="utf-8", capture_output=True, timeout=10)
                        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                        self.assertEqual(result.stdout, "")
                        self.assertEqual(result.stderr,
                            f"FAIL: documentation validation: docs/workflow-reference.md: {diagnostic}\n")
                        self.assertFalse(marker.exists())
            reference.write_bytes(original)
            repaired = subprocess.run(
                [sys.executable, "docs/verify_all.py"], cwd=project,
                text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(repaired.returncode, 0, repaired.stdout + repaired.stderr)
            self.assertEqual(repaired.stdout.splitlines(), [
                "PASS: documented command coverage", "PASS: task card JSON",
                "PASS: adapter guide", "PASS: automation FAQ", "PASS: unit tests"])
            self.assertEqual(repaired.stderr, "")
            self.assertEqual(marker.read_bytes(), original)

    def test_real_cli_rejects_legacy_acceptance_and_recovers_after_fix(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            project = Path(directory)
            shutil.copytree(ROOT / "docs", project / "docs",
                            ignore=shutil.ignore_patterns("__pycache__"))
            (project / "tests").mkdir()
            marker = project / "example-validated"
            (project / "tests/test_example_probe.py").write_text(
                "import json, unittest\nfrom pathlib import Path\n"
                "from docs.verify_all import validate_example_acceptance\n"
                "class ExampleProbe(unittest.TestCase):\n"
                "    def test_repaired_example(self):\n"
                "        root = Path(__file__).resolve().parents[1]\n"
                "        original = (root / 'docs/examples/observe-task.json').read_bytes()\n"
                "        self.assertTrue(validate_example_acceptance(json.loads(original)))\n"
                "        (root / 'example-validated').write_bytes(original)\n",
                encoding="utf-8")
            example = project / "docs/examples/observe-task.json"
            original = example.read_bytes()
            legacy = json.loads(original)
            legacy["acceptance"] = ["快速开始文档完成"]
            example.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
            failed = subprocess.run(
                [sys.executable, "docs/verify_all.py"], cwd=project,
                text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
            self.assertEqual(failed.stdout, "")
            self.assertEqual(failed.stderr,
                "FAIL: documentation validation: docs/examples/observe-task.json: acceptance[0] must be a predicate object\n")
            self.assertFalse(marker.exists())
            static = subprocess.run(
                [sys.executable, "docs/verify_all.py", "--validate-only"], cwd=project,
                text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(static.returncode, 0, static.stdout + static.stderr)
            self.assertEqual(static.stdout, "PASS: documented command coverage\n")
            self.assertEqual(static.stderr, "")
            self.assertFalse(marker.exists())
            example.write_bytes(original)
            repaired = subprocess.run(
                [sys.executable, "docs/verify_all.py"], cwd=project,
                text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(repaired.returncode, 0, repaired.stdout + repaired.stderr)
            self.assertEqual(repaired.stdout.splitlines(), [
                "PASS: documented command coverage", "PASS: task card JSON",
                "PASS: adapter guide", "PASS: automation FAQ", "PASS: unit tests"])
            self.assertEqual(repaired.stderr, "")
            self.assertEqual(marker.read_bytes(), original)

    def test_real_cli_validates_observe_predicate_without_executing_its_command(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            project = Path(directory)
            shutil.copytree(ROOT / "docs", project / "docs",
                            ignore=shutil.ignore_patterns("__pycache__"))
            (project / "tests").mkdir()
            probe = project / "predicate_probe.py"
            marker = project / "predicate-command-ran"
            probe.write_text(
                "from pathlib import Path\n"
                "Path(__file__).with_name('predicate-command-ran').write_text('ran', encoding='utf-8')\n"
                "print('probe executed')\n", encoding="utf-8")
            example = project / "docs/examples/observe-task.json"
            card = json.loads(example.read_bytes())
            self.assertEqual(card["auth"]["mode"], "observe")
            command = shlex.join([sys.executable, probe.name])
            card["acceptance"] = [{
                "cmd": command, "expect_exit": 0, "expect_contains": "probe executed"}]
            example.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
            (project / "tests/test_observe_probe.py").write_text(
                "import json, unittest\nfrom pathlib import Path\n"
                "from docs.verify_all import validate_example_acceptance\n"
                "class ObserveProbe(unittest.TestCase):\n"
                "    def test_predicate_is_only_validated(self):\n"
                "        root = Path(__file__).resolve().parents[1]\n"
                "        raw = (root / 'docs/examples/observe-task.json').read_bytes()\n"
                "        self.assertTrue(validate_example_acceptance(json.loads(raw)))\n"
                "        self.assertFalse((root / 'predicate-command-ran').exists())\n"
                "        (root / 'example-validated').write_bytes(raw)\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "docs/verify_all.py"], cwd=project,
                text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stdout.splitlines(), ["PASS: documented command coverage"] +
                             [f"PASS: {label}" for label, _ in checks()])
            self.assertEqual(result.stderr, "")
            self.assertEqual((project / "example-validated").read_bytes(), example.read_bytes())
            self.assertFalse(marker.exists())
            # Positive control: the exact card command really would create the probe file.
            control = subprocess.run(shlex.split(command), cwd=project,
                text=True, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(control.returncode, 0, control.stdout + control.stderr)
            self.assertEqual(control.stdout, "probe executed\n")
            self.assertEqual(marker.read_text(encoding="utf-8"), "ran")

    def test_example_acceptance_failure_blocks_full_mode_but_static_mode_skips_it(self):
        for validate_only in (False, True):
            with self.subTest(validate_only=validate_only):
                output, errors = StringIO(), StringIO()
                with mock.patch("docs.verify_all.validate_example_acceptance",
                                side_effect=ValueError("invalid example acceptance")) as validator:
                    with mock.patch("docs.verify_all.run_checks") as runner:
                        with redirect_stdout(output), redirect_stderr(errors):
                            status = main(validate_only=validate_only)
                runner.assert_not_called()
                if validate_only:
                    validator.assert_not_called()
                    self.assertEqual(status, 0)
                    self.assertEqual(output.getvalue(), "PASS: documented command coverage\n")
                    self.assertEqual(errors.getvalue(), "")
                else:
                    validator.assert_called_once()
                    self.assertEqual(status, 1)
                    self.assertEqual(output.getvalue(), "")
                    self.assertIn("FAIL: documentation validation: invalid example acceptance", errors.getvalue())

    def test_static_failure_diagnostic_escapes_controls_and_stops_checks(self):
        cases = (
            (PermissionError("docs/中文.md: read denied"), "docs/中文.md: read denied"),
            (ValueError("bad\r\nPASS: forged\t\x1b[31m\u202e\u00a0"),
             r"bad\r\nPASS: forged\x09\x1b[31m\u202e\u00a0"),
            (UnicodeError("invalid " + chr(0xDCFF)), r"invalid \udcff"),
        )
        for validate_only in (False, True):
            for failure, expected in cases:
                with self.subTest(validate_only=validate_only, failure=type(failure).__name__):
                    sink, output = BytesIO(), StringIO()
                    with TextIOWrapper(sink, encoding="utf-8", errors="strict") as errors:
                        with mock.patch("docs.verify_all.validate_assets", side_effect=failure):
                            with mock.patch("docs.verify_all.validate_document_commands") as commands:
                                with mock.patch("docs.verify_all.run_checks") as runner:
                                    with redirect_stdout(output), redirect_stderr(errors):
                                        status = main(validate_only=validate_only)
                        errors.flush()
                        message = sink.getvalue().decode("utf-8")
                    self.assertEqual(status, 1)
                    self.assertEqual(output.getvalue(), "")
                    self.assertEqual(message, f"FAIL: documentation validation: {expected}\n")
                    commands.assert_not_called()
                    runner.assert_not_called()

    def test_static_failure_with_unprintable_message_has_fallback(self):
        class BrokenStringError(ValueError):
            def __str__(self):
                raise RuntimeError("message conversion failed")

        class NonStringError(ValueError):
            def __str__(self):
                return None

        ControlNameError = type("Broken\x1b\nType", (BrokenStringError,), {})
        class InjectedNameMeta(type):
            def __getattribute__(cls, name):
                if name == "__name__":
                    try:
                        return type.__getattribute__(cls, "_injected_name")
                    except AttributeError:
                        pass
                return type.__getattribute__(cls, name)

        class RaisingNameMeta(type):
            def __getattribute__(cls, name):
                if name == "__name__":
                    raise RuntimeError("type name unavailable")
                return type.__getattribute__(cls, name)

        SurrogateNameError = InjectedNameMeta("SurrogateNameError", (BrokenStringError,), {})
        SurrogateNameError._injected_name = "Broken" + chr(0xDCFF) + "Type"
        EmptyNameError = InjectedNameMeta("EmptyNameError", (BrokenStringError,), {})
        EmptyNameError._injected_name = ""
        NonStringNameError = InjectedNameMeta("NonStringNameError", (BrokenStringError,), {})
        NonStringNameError._injected_name = None
        RaisingNameError = RaisingNameMeta("RaisingNameError", (BrokenStringError,), {})
        cases = (
            (ValueError("ordinary error"), "ordinary error"),
            (ValueError(), "ValueError: message unavailable"),
            (BrokenStringError(), "BrokenStringError: message unavailable"),
            (NonStringError(), "NonStringError: message unavailable"),
            (ControlNameError(), r"Broken\x1b\nType: message unavailable"),
            (SurrogateNameError(), r"Broken\udcffType: message unavailable"),
            (EmptyNameError(), "unknown exception: message unavailable"),
            (NonStringNameError(), "unknown exception: message unavailable"),
            (RaisingNameError(), "unknown exception: message unavailable"),
        )
        for validate_only in (False, True):
            for case_index, (failure, expected) in enumerate(cases):
                with self.subTest(validate_only=validate_only, case=case_index):
                    output, sink = StringIO(), BytesIO()
                    with TextIOWrapper(sink, encoding="utf-8", errors="strict") as errors:
                        with mock.patch("docs.verify_all.validate_assets", side_effect=failure):
                            with mock.patch("docs.verify_all.validate_document_commands") as commands:
                                with mock.patch("docs.verify_all.run_checks") as runner:
                                    with redirect_stdout(output), redirect_stderr(errors):
                                        status = main(validate_only=validate_only)
                        errors.flush()
                        diagnostic = sink.getvalue().decode("utf-8")
                    self.assertEqual(status, 1)
                    self.assertEqual(output.getvalue(), "")
                    self.assertEqual(diagnostic, f"FAIL: documentation validation: {expected}\n")
                    commands.assert_not_called()
                    runner.assert_not_called()

    def test_static_failure_type_lookup_failure_uses_unknown_exception(self):
        class BrokenStringError(ValueError):
            def __str__(self):
                raise RuntimeError("message conversion failed")

        output, errors = StringIO(), StringIO()
        failure = BrokenStringError()
        with mock.patch("docs.verify_all.validate_assets", side_effect=failure):
            with mock.patch("builtins.type", side_effect=RuntimeError("type lookup failed")):
                with redirect_stdout(output), redirect_stderr(errors):
                    status = main(validate_only=True)
        self.assertEqual(status, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(errors.getvalue(), "FAIL: documentation validation: unknown exception: message unavailable\n")

    def test_static_failure_diagnostic_is_capped_at_output_limit(self):
        cases = (
            ("x" * OUTPUT_LIMIT, False, "x" * OUTPUT_LIMIT),
            ("x" * (OUTPUT_LIMIT + 8) + "TAIL", True, "x" * (OUTPUT_LIMIT - 4) + "TAIL"),
        )
        for message, truncated, expected_tail in cases:
            with self.subTest(length=len(message)):
                output, errors = StringIO(), StringIO()
                with mock.patch("docs.verify_all.validate_assets", side_effect=ValueError(message)):
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = main(validate_only=True)
                self.assertEqual(status, 1)
                self.assertEqual(output.getvalue(), "")
                prefix = "FAIL: documentation validation: "
                diagnostic = errors.getvalue()[len(prefix):].rstrip("\n")
                self.assertEqual(truncated, "earlier characters omitted" in diagnostic)
                if truncated:
                    self.assertIn(f"[... 12 earlier characters omitted ...]\n", diagnostic)
                    diagnostic = diagnostic.split("\n", 1)[1]
                self.assertEqual(len(diagnostic), OUTPUT_LIMIT)
                self.assertTrue(diagnostic.endswith(expected_tail[-4:]))

    def test_static_failure_unicode_truncation_counts_characters(self):
        cases = (
            ("🙂" * OUTPUT_LIMIT, None),
            ("🙂" * (OUTPUT_LIMIT + 3) + "尾🙂", 5),
        )
        for message, omitted in cases:
            with self.subTest(omitted=omitted):
                output, sink = StringIO(), BytesIO()
                with TextIOWrapper(sink, encoding="utf-8", errors="strict") as errors:
                    with mock.patch("docs.verify_all.validate_assets", side_effect=ValueError(message)):
                        with redirect_stdout(output), redirect_stderr(errors):
                            status = main(validate_only=True)
                    errors.flush()
                    rendered = sink.getvalue().decode("utf-8")
                self.assertEqual(status, 1)
                self.assertEqual(output.getvalue(), "")
                diagnostic = rendered.split("FAIL: documentation validation: ", 1)[1].rstrip("\n")
                if omitted is not None:
                    marker = f"[... {omitted} earlier characters omitted ...]\n"
                    self.assertTrue(diagnostic.startswith(marker))
                    diagnostic = diagnostic[len(marker):]
                else:
                    self.assertNotIn("earlier characters omitted", diagnostic)
                self.assertEqual(len(diagnostic), OUTPUT_LIMIT)
                self.assertTrue(diagnostic.endswith("尾🙂") if omitted is not None else diagnostic.endswith("🙂"))
                self.assertFalse(any(0xD800 <= ord(character) <= 0xDFFF for character in diagnostic))

    def test_static_failure_truncates_after_control_escape_expansion(self):
        message = "x" * (OUTPUT_LIMIT - 1) + chr(27)
        output, errors = StringIO(), StringIO()
        with mock.patch("docs.verify_all.validate_assets", side_effect=ValueError(message)):
            with redirect_stdout(output), redirect_stderr(errors):
                status = main(validate_only=True)
        self.assertEqual(status, 1)
        self.assertEqual(output.getvalue(), "")
        prefix = "FAIL: documentation validation: "
        diagnostic = errors.getvalue()[len(prefix):].rstrip("\n")
        marker = "[... 3 earlier characters omitted ...]\n"
        self.assertTrue(diagnostic.startswith(marker))
        payload = diagnostic[len(marker):]
        self.assertEqual(len(payload), OUTPUT_LIMIT)
        self.assertEqual(payload[-4:], r"\x1b")

    def test_static_failure_truncation_skips_partial_escape_sequences(self):
        cases = (
            (chr(27), r"\x1b"), (chr(0x2028), r"\u2028"),
            (chr(0xE0001), r"\U000e0001"), ("\r", r"\r"), ("\n", r"\n"),
        )
        prefix = "boundary "
        for raw, escaped in cases:
            with self.subTest(escape=escaped):
                suffix = "x" * (OUTPUT_LIMIT + 1 - len(escaped))
                output, errors = StringIO(), StringIO()
                with mock.patch("docs.verify_all.validate_assets", side_effect=ValueError(
                        "boundary " + raw + suffix)):
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = main(validate_only=True)
                self.assertEqual(status, 1)
                self.assertEqual(output.getvalue(), "")
                diagnostic = errors.getvalue()[len("FAIL: documentation validation: "):].rstrip("\n")
                omitted = len(prefix) + len(escaped)
                self.assertEqual(diagnostic, f"[... {omitted} earlier characters omitted ...]\n{suffix}")

    def test_static_failure_truncation_skips_adjacent_escape_sequences(self):
        cases = (
            (chr(27) + chr(0x2028), r"\x1b", r"\u2028"),
            (chr(0x2028) + chr(0xE0001), r"\u2028", r"\U000e0001"),
        )
        prefix = "boundary "
        for raw, first_escape, second_escape in cases:
            with self.subTest(escapes=(first_escape, second_escape)):
                escaped = first_escape + second_escape
                suffix = "x" * (OUTPUT_LIMIT + 1 - len(second_escape))
                output, errors = StringIO(), StringIO()
                with mock.patch("docs.verify_all.validate_assets", side_effect=ValueError(prefix + raw + suffix)):
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = main(validate_only=True)
                self.assertEqual(status, 1)
                self.assertEqual(output.getvalue(), "")
                diagnostic = errors.getvalue()[len("FAIL: documentation validation: "):].rstrip("\n")
                omitted = len(prefix) + len(escaped)
                self.assertEqual(diagnostic, f"[... {omitted} earlier characters omitted ...]\n{suffix}")

    def test_static_failure_truncation_keeps_escape_at_exact_boundary(self):
        cases = (
            (chr(27), r"\x1b"), (chr(0x2028), r"\u2028"),
            (chr(0xE0001), r"\U000e0001"), ("\r", r"\r"), ("\n", r"\n"),
        )
        prefix = "boundary "
        for raw, escaped in cases:
            with self.subTest(escape=escaped):
                suffix = "x" * (OUTPUT_LIMIT - len(escaped))
                output, errors = StringIO(), StringIO()
                with mock.patch("docs.verify_all.validate_assets", side_effect=ValueError(prefix + raw + suffix)):
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = main(validate_only=True)
                self.assertEqual(status, 1)
                self.assertEqual(output.getvalue(), "")
                diagnostic = errors.getvalue()[len("FAIL: documentation validation: "):].rstrip("\n")
                self.assertEqual(diagnostic, f"[... {len(prefix)} earlier characters omitted ...]\n{escaped}{suffix}")

    def test_static_failure_truncation_keeps_sequence_ending_at_boundary(self):
        cases = (
            (chr(27), r"\x1b"), (chr(0x2028), r"\u2028"),
            (chr(0xE0001), r"\U000e0001"), ("\r", r"\r"), ("\n", r"\n"),
        )
        prefix = "boundary "
        suffix = "x" * OUTPUT_LIMIT
        for raw, escaped in cases:
            with self.subTest(escape=escaped):
                output, errors = StringIO(), StringIO()
                with mock.patch("docs.verify_all.validate_assets", side_effect=ValueError(prefix + raw + suffix)):
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = main(validate_only=True)
                self.assertEqual(status, 1)
                self.assertEqual(output.getvalue(), "")
                diagnostic = errors.getvalue()[len("FAIL: documentation validation: "):].rstrip("\n")
                omitted = len(prefix) + len(escaped)
                self.assertEqual(diagnostic, f"[... {omitted} earlier characters omitted ...]\n{suffix}")

    def test_blank_markdown_reports_relative_path(self):
        target = ROOT / "docs/adapters.md"
        original_read_text = Path.read_text

        def read_with_blank(path, *args, **kwargs):
            if path == target:
                return " \n\t"
            return original_read_text(path, *args, **kwargs)

        output = StringIO()
        with mock.patch.object(Path, "read_text", read_with_blank):
            with redirect_stderr(output):
                status = main(validate_only=True)
        self.assertEqual(status, 1)
        self.assertIn("docs/adapters.md: document is empty", output.getvalue())

    def test_documented_commands_are_covered(self):
        validate_document_commands(ROOT)

    def test_workflow_reference_covers_the_automation_loop(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))

    def test_workflow_reference_allows_prose_outside_the_stage_table(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference("速查说明。\n\n" + text + "\n补充说明。\n"))

    def test_workflow_reference_rejects_disconnected_stage_rows(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        for stage in ("触发", "授权", "建票", "分派", "执行", "验证", "交付", "跟进"):
            row = next(line for line in text.splitlines() if line.startswith(f"| {stage} |"))
            for interruption in ("", "说明中断表格", "| 未登记阶段 | 额外规则 | 说明 |"):
                with self.subTest(stage=stage, interruption=interruption):
                    invalid = text.replace(row, interruption + "\n" + row, 1)
                    with self.assertRaisesRegex(ValueError, "workflow stage rows must be contiguous"):
                        validate_workflow_reference(invalid)

    def test_workflow_reference_rejects_unregistered_rows_at_table_end(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        last = next(line for line in text.splitlines() if line.startswith("| 跟进 |"))
        for extra in ("| 未登记阶段 | 额外规则 | 说明 |", "|新增阶段|额外规则|说明|",
                      "   | 未登记阶段 | 额外规则 | 说明 |"):
            with self.subTest(extra=extra):
                invalid = text.replace(last, last + "\n" + extra, 1)
                with self.assertRaisesRegex(ValueError, "workflow table must end after the eight registered stages"):
                    validate_workflow_reference(invalid)

    def test_workflow_reference_allows_an_independent_notes_table(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        notes = "\n| 事项 | 说明 |\n| --- | --- |\n| 注意 | 此表是独立说明 |\n"
        self.assertTrue(validate_workflow_reference(text + notes))

    def test_workflow_reference_reports_stage_boundary_and_column_errors(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        for stage in ("触发", "授权", "建票", "分派", "执行", "验证", "交付", "跟进"):
            row = next(line for line in text.splitlines() if line.startswith(f"| {stage} |"))
            cells = row.split("|")
            cases = (
                (row[1:], "must have boundary pipes"),
                (row[:-1], "must have boundary pipes"),
                ("|".join(cells[:3] + [""]), "must contain exactly three columns"),
                (row + " 额外列 |", "must contain exactly three columns"),
            )
            for replacement, reason in cases:
                with self.subTest(stage=stage, replacement=replacement):
                    with self.assertRaises(ValueError) as raised:
                        validate_workflow_reference(text.replace(row, replacement, 1))
                    self.assertEqual(str(raised.exception),
                        f"docs/workflow-reference.md: workflow stage row {reason}: {stage}")

    def test_workflow_reference_accepts_header_padding_and_column_alignment(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        text = text.replace("| 阶段 | 核心约束 | 详见 |", "|  阶段  | 核心约束  | 详见 |", 1)
        text = text.replace("| --- | --- | --- |", "| :--- | :----: | ---: |", 1)
        self.assertTrue(validate_workflow_reference(text))

    def test_workflow_reference_rejects_header_drift(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        header = "| 阶段 | 核心约束 | 详见 |"
        for replacement in ("", "| 步骤 | 核心约束 | 详见 |", "| 阶段 | 详见 | 核心约束 |",
                            "| 阶段 | 核心约束 |", "| 阶段 | 核心约束 | 详见 | 备注 |",
                            "阶段 | 核心约束 | 详见 |", "| 阶段 | 核心约束 | 详见"):
            with self.subTest(header=replacement):
                with self.assertRaisesRegex(ValueError, "workflow table header"):
                    validate_workflow_reference(text.replace(header, replacement, 1))

    def test_workflow_reference_rejects_invalid_table_separator(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        for replacement in ("", "| --- | --- |", "| --- | --- | --- | --- |", "| -- | --- | --- |",
                            "| --- | text | --- |", "| ::--- | --- | --- |",
                            "--- | --- | --- |", "| --- | --- | ---"):
            with self.subTest(separator=replacement):
                with self.assertRaisesRegex(ValueError, "workflow table separator"):
                    validate_workflow_reference(text.replace("| --- | --- | --- |", replacement, 1))

    def test_workflow_reference_enforces_trigger_sources_and_authorization_first(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        row = next(line for line in text.splitlines() if line.startswith("| 触发 |"))
        mutations = [(source, "") for source in ("消息", "issue", "CI", "定时", "文件变化", "规则匹配")]
        mutations.extend((
            ("触发来源均先评估授权", "触发来源跳过授权评估"),
            ("不直接启动 worker", "直接启动 worker"),
        ))
        for original, replacement in mutations:
            with self.subTest(rule=original):
                changed_row = row.replace(original, replacement, 1)
                self.assertNotEqual(changed_row, row)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 触发"):
                    validate_workflow_reference(text.replace(row, changed_row, 1))

    def test_workflow_reference_enforces_authorization_modes_and_human_approval(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        mutations = (
            ("默认 `observe` 只记录 `would-accept`", "默认 `observe` 自动执行"),
            ("`off` 仅处理明确指令", "`off` 自动接受全部触发"),
            ("`auto` 仅在预设规则评估通过后执行", "`auto` 跳过规则评估直接执行"),
            ("不可逆操作在 `auto` 下仍须真人 `approved_by`", "不可逆操作由 `auto` 自行批准"),
        )
        for original, replacement in mutations:
            with self.subTest(rule=original):
                invalid = text.replace(original, replacement, 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 授权"):
                    validate_workflow_reference(invalid)

    def test_workflow_reference_enforces_ticket_field_mapping(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        mutations = (
            ("`title`", "`goal`"),
            ("`acceptance`", "`criteria`"),
            ("`auth.mode`", "`auth.execution_mode`"),
            ("`auth.rule_id`", "`auth.rule`"),
            ("`auth.approved_by`", "`auth.approver`"),
        )
        for field, replacement in mutations:
            with self.subTest(field=field):
                invalid = text.replace(field, replacement, 1)
                self.assertNotEqual(invalid, text)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 建票"):
                    validate_workflow_reference(invalid)

    def test_workflow_reference_enforces_dispatch_hierarchy_and_dependencies(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        row = next(line for line in text.splitlines() if line.startswith("| 分派 |"))
        mutations = (
            ("主会话→一级→二级", "主会话→二级"),
            ("`owner` 为负责会话名", "`owner` 为父任务 id"),
            ("一级 `parent` 指向主目标 id", "一级 `parent` 可为空"),
            ("二级 `parent` 指向一级任务 id", "二级 `parent` 指向主目标 id"),
            ("`deps` 全部为 `done` 才可 `claim`", "`deps` 任一为 `done` 即可 `claim`"),
            ("`deps`", "`dependencies`"),
            ("二级不得派生下级", "二级可继续派生下级"),
        )
        for original, replacement in mutations:
            with self.subTest(rule=original):
                changed_row = row.replace(original, replacement, 1)
                self.assertNotEqual(changed_row, row)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 分派"):
                    validate_workflow_reference(text.replace(row, changed_row, 1))

    def test_workflow_reference_enforces_acceptance_and_evidence_mapping(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        row = next(line for line in text.splitlines() if line.startswith("| 验证 |"))
        mutations = (
            ("`acceptance` 使用 `cmd`", "`acceptance` 使用 `command`"),
            ("`expect_exit`（默认 0）", "`expect_exit`（默认 1）"),
            ("可选 `expect_contains`", "必填 `expect_contains`"),
            ("`evidence` 使用 `cmd`", "`evidence` 使用 `command`"),
            ("`exit`", "`exit_code`"),
            ("`output_tail`", "`output`"),
            ("按 `cmd` 逐条对应验收条件", "按记录顺序匹配验收条件"),
            ("验证或审查失败重试，超限升级", "验证或审查失败后无限重试"),
        )
        for original, replacement in mutations:
            with self.subTest(rule=original):
                changed_row = row.replace(original, replacement, 1)
                self.assertNotEqual(changed_row, row)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 验证"):
                    validate_workflow_reference(text.replace(row, changed_row, 1))

    def test_workflow_reference_enforces_delivery_rejection_and_evidence_history(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        row = next(line for line in text.splitlines() if line.startswith("| 交付 |"))
        mutations = (
            ("产物与 evidence 留痕", "仅记录交付结论"),
            ("交付物标明自动化来源", "交付物省略自动化来源"),
            ("黑板记录 `deliver` 事件", "交付不写入黑板"),
            ("`deliver`", "`done`"),
            ("主会话验收通过后完成", "worker 提交后立即完成"),
            ("验收失败关联原任务 `taskId`", "验收失败丢弃原任务关联"),
            ("并交回原 worker", "并交给任意新 worker"),
            ("保留旧 evidence", "删除旧 evidence"),
            ("修复后追加新 evidence", "修复后覆盖旧 evidence"),
        )
        for original, replacement in mutations:
            with self.subTest(rule=original):
                changed_row = row.replace(original, replacement, 1)
                self.assertNotEqual(changed_row, row)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 交付"):
                    validate_workflow_reference(text.replace(row, changed_row, 1))

    def test_workflow_reference_enforces_followup_trace_and_current_dispatch(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        row = next(line for line in text.splitlines() if line.startswith("| 跟进 |"))
        mutations = (
            ("按 `taskId` 路由", "按任务标题路由"),
            ("路由原 worker", "交由主会话重新分派"),
            ("黑板记录 `followup` 事件", "不记录跟进事件"),
            ("`followup`", "`note`"),
            ("必须同时匹配 `taskId` 和当前 `dispatchId`", "仅匹配 `taskId`"),
            ("当前 `dispatchId`", "任意 `dispatchId`"),
            ("拒绝过期尝试的完成报告", "接受过期尝试的完成报告"),
        )
        for original, replacement in mutations:
            with self.subTest(rule=original):
                changed_row = row.replace(original, replacement, 1)
                self.assertNotEqual(changed_row, row)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 跟进"):
                    validate_workflow_reference(text.replace(row, changed_row, 1))

    def test_workflow_reference_enforces_persisted_resume_and_side_effect_boundaries(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertTrue(validate_workflow_reference(text))
        row = next(line for line in text.splitlines() if line.startswith("| 执行 |"))
        mutations = (
            ("隔离目录", "共用执行目录"),
            ("每步调用工具", "允许纯聊天执行"),
            ("每小步测试并记录", "仅在最后测试"),
            ("从持久化状态只续跑未完成阶段", "恢复时从头重跑全部阶段"),
            ("跳过已完成阶段及其外部副作用", "重放已完成阶段及其外部副作用"),
            ("状态缺失或冲突时暂停恢复", "状态缺失或冲突时继续恢复"),
            ("确认前不重放外部副作用", "确认前直接重放外部副作用"),
        )
        for original, replacement in mutations:
            with self.subTest(rule=original):
                changed_row = row.replace(original, replacement, 1)
                self.assertNotEqual(changed_row, row)
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch: 执行"):
                    validate_workflow_reference(text.replace(row, changed_row, 1))

    def test_workflow_reference_rejects_missing_stages_and_changed_rules(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        for stage in ("触发", "授权", "建票", "分派", "执行", "验证", "交付", "跟进"):
            row = next(line for line in text.splitlines() if line.startswith(f"| {stage} |"))
            with self.subTest(stage=stage, mutation="missing"):
                with self.assertRaisesRegex(ValueError, "workflow stages"):
                    validate_workflow_reference(text.replace(row, "", 1))
            with self.subTest(stage=stage, mutation="rule"):
                cells = row.split("|")
                cells[2] = " 已删除阶段约束 "
                with self.assertRaisesRegex(ValueError, "workflow reference rule mismatch"):
                    validate_workflow_reference(text.replace(row, "|".join(cells), 1))

    def test_workflow_reference_rejects_reordered_or_duplicate_stages(self):
        text = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        first = next(index for index, line in enumerate(lines) if line.startswith("| 触发 |"))
        lines[first], lines[first + 1] = lines[first + 1], lines[first]
        for invalid in ("\n".join(lines), text + "\n" + text.splitlines()[first]):
            with self.assertRaisesRegex(ValueError, "workflow stages"):
                validate_workflow_reference(invalid)

    def test_document_navigation_links_resolve(self):
        validate_document_links(ROOT)
        validate_navigation(ROOT)
        quickstart = (ROOT / "docs/quickstart.md").read_text(encoding="utf-8")
        adapters = (ROOT / "docs/adapters.md").read_text(encoding="utf-8")
        faq = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        reference = (ROOT / "docs/workflow-reference.md").read_text(encoding="utf-8")
        self.assertIn("(workflow-reference.md)", quickstart)
        self.assertIn("(quickstart.md)", reference)
        self.assertIn("(adapters.md)", quickstart)
        self.assertIn("(automation-faq.md)", quickstart)
        self.assertIn("(quickstart.md)", adapters)
        self.assertIn("(quickstart.md)", faq)
        self.assertIn("(verify_all.py)", quickstart)
        self.assertIn("(automation-faq.md)", adapters)
        self.assertIn("(adapters.md)", faq)

    def test_faq_documents_verifier_output_and_failure_diagnostics(self):
        faq = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        for detail in ("标准输出", "标准错误", "检查标签", "可复制命令",
                       "退出码 `127`", "末尾 4000 个字符", "省略数量", "空流不显示"):
            with self.subTest(detail=detail):
                self.assertIn(detail, faq)

    def test_faq_locks_success_and_failure_transcript_examples(self):
        faq = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        success = ["PASS: documented command coverage", "PASS: task card JSON",
                   "PASS: adapter guide", "PASS: automation FAQ", "PASS: unit tests"]
        failure = ["FAIL: automation FAQ", "command: <Python解释器> docs/verify_faq.py",
                   "exit code: 1", "stdout:", "stderr:"]
        self.assertLess(faq.index(success[0]), faq.index(success[-1]))
        for line in success + failure:
            with self.subTest(line=line):
                self.assertIn(f"`{line}`", faq)

    def test_faq_failure_example_matches_real_runner_diagnostic_shape(self):
        results = [subprocess.CompletedProcess([], 0, stdout="", stderr="")
                   for _ in range(2)]
        results.append(subprocess.CompletedProcess(
            [], 1, stdout="FAIL: automation FAQ: sample" + chr(0x1B) + chr(0),
            stderr="external" + chr(0x85) + "diagnostic"))
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            status = run_checks(ROOT, runner=mock.Mock(side_effect=results))
        self.assertEqual(status, 1)
        lines = errors.getvalue().splitlines()
        self.assertEqual(lines[:3], [
            "FAIL: automation FAQ",
            f"  command: {shlex.join(checks()[2][1])}",
            "  exit code: 1",
        ])
        raw_stdout = "FAIL: automation FAQ: sample" + chr(0x1B) + chr(0)
        raw_stderr = "external" + chr(0x85) + "diagnostic"
        self.assertEqual(errors.getvalue(), "\n".join([
            "FAIL: automation FAQ", f"  command: {shlex.join(checks()[2][1])}",
            "  exit code: 1", "  stdout:", raw_stdout, "  stderr:", raw_stderr,
        ]) + "\n")
        self.assertEqual(output.getvalue().splitlines(), [
            "PASS: task card JSON", "PASS: adapter guide"])
        faq = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        for detail in ("`FAIL: automation FAQ`",
                       "`command: <Python解释器> docs/verify_faq.py`",
                       "`exit code: 1`", "`stdout:` 校验器诊断（捕获内容按原文）",
                       "`stderr:` 外部错误输出（捕获内容按原文）"):
            with self.subTest(detail=detail):
                self.assertIn(detail, faq)
        empty_stdout = [subprocess.CompletedProcess([], 0, stdout="", stderr="")
                        for _ in range(2)]
        empty_stdout.append(subprocess.CompletedProcess(
            [], 1, stdout="", stderr="external diagnostic"))
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            status = run_checks(ROOT, runner=mock.Mock(side_effect=empty_stdout))
        self.assertEqual(status, 1)
        self.assertNotIn("stdout:", errors.getvalue())
        self.assertIn("  stderr:\nexternal diagnostic\n", errors.getvalue())
        self.assertIn("空流不显示", faq)
        no_output = [subprocess.CompletedProcess([], 0, stdout="", stderr="")
                     for _ in range(2)]
        no_output.append(subprocess.CompletedProcess([], 1, stdout="", stderr=""))
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            status = run_checks(ROOT, runner=mock.Mock(side_effect=no_output))
        self.assertEqual(status, 1)
        self.assertEqual(errors.getvalue().splitlines(), [
            "FAIL: automation FAQ",
            f"  command: {shlex.join(checks()[2][1])}",
            "  exit code: 1",
        ])

    def test_faq_startup_failure_matches_documented_exit_127(self):
        runner = mock.Mock(side_effect=[
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            FileNotFoundError("interpreter unavailable"),
        ])
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 127)
        self.assertEqual(errors.getvalue().splitlines(), [
            "FAIL: automation FAQ",
            f"  command: {shlex.join(checks()[2][1])}",
            "  exit code: 127",
            "  startup error: interpreter unavailable",
        ])
        self.assertEqual(output.getvalue().splitlines(), [
            "PASS: task card JSON", "PASS: adapter guide"])
        faq = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        self.assertIn("启动失败使用退出码 `127`", faq)

    def test_faq_startup_failure_preserves_unicode_cause(self):
        runner = mock.Mock(side_effect=[
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            FileNotFoundError("解释器路径不可用：配置缺失"),
        ])
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 127)
        self.assertIn("startup error: 解释器路径不可用：配置缺失", errors.getvalue())

    def test_faq_multiline_startup_cause_preserves_diagnostic_fields(self):
        runner = mock.Mock(side_effect=[
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            FileNotFoundError("runtime missing\nsecond line\rthird line"),
        ])
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 127)
        self.assertEqual(errors.getvalue().splitlines(), [
            "FAIL: automation FAQ",
            f"  command: {shlex.join(checks()[2][1])}",
            "  exit code: 127",
            "  startup error: runtime missing\\nsecond line\\rthird line",
        ])

    def test_startup_diagnostic_escapes_terminal_control_characters(self):
        unsafe = ("bad" + chr(27) + "[31mred" + chr(7) + " done" + chr(133)
                  + chr(0x2028) + chr(0x2029) + chr(0xDCFF) + "🙂")
        escaped = ("bad" + chr(92) + "x1b[31mred" + chr(92) + "x07 done" + chr(92) + "x85"
                   + chr(92) + "u2028" + chr(92) + "u2029" + chr(92) + "udcff" + "🙂")
        self.assertEqual(escape_control_characters(unsafe), escaped)
        self.assertEqual(escape_control_characters(escaped), escaped)
        runner = mock.Mock(side_effect=[
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            FileNotFoundError(unsafe),
        ])
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 127)
        message = errors.getvalue()
        self.assertIn("startup error: " + escaped, message)
        self.assertNotIn(chr(27), message)
        self.assertNotIn(chr(0xDCFF), message)

    def test_startup_diagnostic_keeps_cr_lf_and_tab_on_one_line(self):
        unsafe = "runtime\tmissing\r\nsecond line"
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertEqual(errors.getvalue().splitlines(), [
            "FAIL: task card JSON",
            f"  command: {shlex.join(checks()[0][1])}",
            "  exit code: 127",
            r"  startup error: runtime\x09missing\r\nsecond line",
        ])

    def test_startup_diagnostic_escapes_c1_and_unicode_line_separators(self):
        unsafe = "runtime" + chr(0x85) + "missing" + chr(0x2028) + chr(0x2029) + "file"
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertEqual(errors.getvalue().splitlines(), [
            "FAIL: task card JSON",
            f"  command: {shlex.join(checks()[0][1])}",
            "  exit code: 127",
            r"  startup error: runtime\x85missing\u2028\u2029file",
        ])

    def test_startup_diagnostic_escapes_bidi_format_controls(self):
        unsafe = "report " + chr(0x202E) + "evil" + chr(0x2066) + "isolated" + chr(0x2069) + chr(0xE0001)
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: report \u202eevil\u2066isolated\u2069\U000e0001", errors.getvalue())
        for character in (chr(0x202E), chr(0x2066), chr(0x2069), chr(0xE0001)):
            self.assertNotIn(character, errors.getvalue())

    def test_startup_diagnostic_escapes_bom_and_soft_hyphen(self):
        unsafe = "before" + chr(0xFEFF) + "middle" + chr(0x00AD) + "after"
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: before\ufeffmiddle\u00adafter", errors.getvalue())
        self.assertNotIn(chr(0xFEFF), errors.getvalue())
        self.assertNotIn(chr(0x00AD), errors.getvalue())

    def test_startup_diagnostic_escapes_non_ascii_space_separators(self):
        unsafe = "left right" + chr(0x00A0) + "nbsp" + chr(0x2002) + "en" + chr(0x2009) + "thin" + chr(0x202F) + "narrow" + chr(0x3000) + "ideographic"
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: left right\u00a0nbsp\u2002en\u2009thin\u202fnarrow\u3000ideographic", errors.getvalue())
        for codepoint in (0x00A0, 0x2002, 0x2009, 0x202F, 0x3000):
            self.assertNotIn(chr(codepoint), errors.getvalue())

    def test_remaining_whitespace_keeps_startup_diagnostic_on_one_line(self):
        cases = (
            (0x0B, r"\x0b"), (0x0C, r"\x0c"),
            (0x1C, r"\x1c"), (0x1D, r"\x1d"),
            (0x1E, r"\x1e"), (0x1F, r"\x1f"),
            (0x1680, r"\u1680"), (0x2000, r"\u2000"),
            (0x2001, r"\u2001"), (0x2003, r"\u2003"),
            (0x2004, r"\u2004"), (0x2005, r"\u2005"),
            (0x2006, r"\u2006"), (0x2007, r"\u2007"),
            (0x2008, r"\u2008"), (0x200A, r"\u200a"),
            (0x205F, r"\u205f"),
        )
        for codepoint, escaped in cases:
            with self.subTest(codepoint=hex(codepoint)):
                runner = mock.Mock(side_effect=FileNotFoundError(
                    "before" + chr(codepoint) + "after"))
                errors = StringIO()
                with redirect_stderr(errors):
                    status = run_checks(ROOT, runner=runner)
                self.assertEqual(status, 127)
                runner.assert_called_once()
                self.assertEqual(errors.getvalue().splitlines(), [
                    "FAIL: task card JSON",
                    f"  command: {shlex.join(checks()[0][1])}",
                    "  exit code: 127",
                    "  startup error: before" + escaped + "after",
                ])

    def test_startup_diagnostic_escapes_zero_width_format_chars_between_visible_text(self):
        controls = (0x200B, 0x200C, 0x200D, 0x2060)
        unsafe = "A" + "".join(chr(codepoint) + chr(0x42 + index) for index, codepoint in enumerate(controls))
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: A\u200bB\u200cC\u200dD\u2060E", errors.getvalue())
        for codepoint in controls:
            self.assertNotIn(chr(codepoint), errors.getvalue())

    def test_format_character_escaping_is_idempotent_and_preserves_escape_text(self):
        codepoints = (0x00AD, 0xFEFF, 0x200B, 0x200C, 0x200D, 0x202E, 0x2060, 0xE0001)
        raw = "".join(chr(codepoint) for codepoint in codepoints)
        expected = r"\u00ad\ufeff\u200b\u200c\u200d\u202e\u2060\U000e0001"
        escaped = escape_control_characters(raw)
        self.assertEqual(escaped, expected)
        self.assertEqual(escape_control_characters(escaped), escaped)
        self.assertEqual(escape_control_characters(expected), expected)

    def test_startup_diagnostic_preserves_rtl_text_and_bidi_marker_order(self):
        rtl_text = "فشل تشغيل العامل"
        unsafe = rtl_text + chr(0x202E) + "123" + chr(0x202C) + " انتهى"
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: " + rtl_text + r"\u202e123\u202c انتهى", errors.getvalue())
        self.assertNotIn(chr(0x202E), errors.getvalue())
        self.assertNotIn(chr(0x202C), errors.getvalue())

    def test_startup_diagnostic_keeps_rtl_paired_punctuation_visible(self):
        rtl_text = "فشل (العامل-12) [إعادة المحاولة]"
        unsafe = rtl_text + " " + chr(0x202E) + "(attempt-2)" + chr(0x202C)
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        expected = r"startup error: " + rtl_text + r" \u202e(attempt-2)\u202c"
        self.assertIn(expected, errors.getvalue())
        self.assertNotIn(chr(0x202E), errors.getvalue())
        self.assertNotIn(chr(0x202C), errors.getvalue())

    def test_startup_diagnostic_escapes_surrogate_pair_without_utf8_failure(self):
        unsafe = "runtime" + chr(0xD83D) + chr(0xDE00) + "missing"
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: runtime\ud83d\ude00missing", errors.getvalue())
        self.assertNotIn(chr(0xD83D), errors.getvalue())
        self.assertNotIn(chr(0xDE00), errors.getvalue())

    def test_already_escaped_startup_text_remains_unchanged(self):
        for text in ("", r"missing\r\nfile", r"\x1b[31m\x07\x85",
                     r"\u2028\u2029\udcff", r"C:\new\runtime.exe", "中文🙂"):
            with self.subTest(text=text):
                self.assertEqual(escape_control_characters(text), text)
                self.assertEqual(escape_control_characters(
                    escape_control_characters(text)), text)

    def test_startup_diagnostic_writes_to_strict_utf8_stderr(self):
        sink = BytesIO()
        stderr = TextIOWrapper(sink, encoding="utf-8", errors="strict")
        unsafe = "runtime unavailable" + chr(0xDCFF)
        with redirect_stderr(stderr):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        stderr.flush()
        message = sink.getvalue().decode("utf-8")
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: runtime unavailable\udcff", message)

    def test_short_startup_writes_are_safe_on_strict_utf8_stderr(self):
        sink = BytesIO()
        utf8_stream = TextIOWrapper(sink, encoding="utf-8", errors="strict")

        class ShortUtf8Writer:
            def write(self, text):
                return utf8_stream.write(text[:1])

        unsafe = "runtime unavailable" + chr(0xDCFF) + "🙂"
        with redirect_stderr(ShortUtf8Writer()):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError(unsafe)))
        utf8_stream.flush()
        message = sink.getvalue().decode("utf-8")
        self.assertEqual(status, 127)
        self.assertIn(r"startup error: runtime unavailable\udcff🙂", message)

    def test_utf8_buffer_completes_real_partial_byte_writes(self):
        class OneByteRawWriter(io.RawIOBase):
            def __init__(self):
                self.data = bytearray()
                self.calls = 0

            def writable(self):
                return True

            def write(self, data):
                self.calls += 1
                self.data.extend(data[:1])
                return min(1, len(data))

        raw = OneByteRawWriter()
        stream = TextIOWrapper(io.BufferedWriter(raw), encoding="utf-8", errors="strict")
        with redirect_stderr(stream):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: (_ for _ in ()).throw(
                FileNotFoundError("解释器🙂不可用")))
        stream.flush()
        message = bytes(raw.data).decode("utf-8")
        self.assertEqual(status, 127)
        self.assertIn("startup error: 解释器🙂不可用", message)
        self.assertGreater(raw.calls, 1)

    def test_startup_diagnostic_write_failure_is_not_reported_as_success(self):
        stderr = mock.Mock()
        stderr.write.side_effect = OSError("stderr closed")
        runner = mock.Mock(side_effect=FileNotFoundError("runtime missing"))
        with redirect_stderr(stderr), self.assertRaisesRegex(OSError, "stderr closed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_startup_diagnostic_short_write_then_error_propagates(self):
        class FailingShortWriter:
            def __init__(self):
                self.parts = []
                self.calls = 0

            def write(self, text):
                self.calls += 1
                if self.calls == 1:
                    self.parts.append(text[:1])
                    return 1
                raise OSError("stderr failed after startup short write")

        stderr = FailingShortWriter()
        runner = mock.Mock(side_effect=FileNotFoundError("runtime missing"))
        with redirect_stderr(stderr), self.assertRaisesRegex(
                OSError, "stderr failed after startup short write"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(stderr.parts, ["F"])
        self.assertEqual(runner.call_count, 1)

    def test_startup_diagnostic_short_writes_preserve_full_failure_fields(self):
        class ShortWriter:
            def __init__(self):
                self.parts = []

            def write(self, text):
                part = text[:1]
                self.parts.append(part)
                return len(part)

        stderr = ShortWriter()
        runner = mock.Mock(side_effect=FileNotFoundError("解释器缺失🙂"))
        with redirect_stderr(stderr):
            status = run_checks(ROOT, runner=runner)
        message = "".join(stderr.parts)
        self.assertEqual(status, 127)
        self.assertIn("FAIL: task card JSON", message)
        self.assertIn(f"command: {shlex.join(checks()[0][1])}", message)
        self.assertIn("exit code: 127", message)
        self.assertIn("startup error: 解释器缺失🙂", message)
        self.assertEqual(runner.call_count, 1)

    def test_startup_crlf_escaping_stays_single_line_under_short_writes(self):
        class ShortWriter:
            def __init__(self):
                self.parts = []

            def write(self, text):
                part = text[:1]
                self.parts.append(part)
                return len(part)

        stderr = ShortWriter()
        runner = mock.Mock(side_effect=FileNotFoundError(
            "runtime missing\r\nsecond line"))
        with redirect_stderr(stderr):
            status = run_checks(ROOT, runner=runner)
        message = "".join(stderr.parts)
        self.assertEqual(status, 127)
        self.assertEqual(message.splitlines(), [
            "FAIL: task card JSON",
            f"  command: {shlex.join(checks()[0][1])}",
            "  exit code: 127",
            r"  startup error: runtime missing\r\nsecond line",
        ])
        self.assertEqual(runner.call_count, 1)

    def test_unicode_separators_stay_single_line_under_short_writes(self):
        class ShortWriter:
            def __init__(self):
                self.parts = []

            def write(self, text):
                part = text[:1]
                self.parts.append(part)
                return len(part)

        stderr = ShortWriter()
        cause = "before" + chr(0x2028) + "middle" + chr(0x2029) + "after"
        runner = mock.Mock(side_effect=FileNotFoundError(cause))
        with redirect_stderr(stderr):
            status = run_checks(ROOT, runner=runner)
        message = "".join(stderr.parts)
        self.assertEqual(status, 127)
        self.assertEqual(message.splitlines(), [
            "FAIL: task card JSON",
            f"  command: {shlex.join(checks()[0][1])}",
            "  exit code: 127",
            r"  startup error: before\u2028middle\u2029after",
        ])
        self.assertEqual(runner.call_count, 1)

    def test_check_failure_diagnostic_write_error_is_propagated(self):
        stderr = mock.Mock()
        stderr.write.side_effect = OSError("stderr closed")
        failed = subprocess.CompletedProcess([], 6, stdout="details", stderr="")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(stderr), self.assertRaisesRegex(OSError, "stderr closed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_captured_failure_output_write_error_is_propagated(self):
        stderr = mock.Mock()

        def write(text):
            if text.startswith("  stdout:"):
                raise OSError("stderr closed during output")
            return len(text)

        stderr.write.side_effect = write
        failed = subprocess.CompletedProcess([], 6, stdout="details", stderr="")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(stderr), self.assertRaisesRegex(
                OSError, "stderr closed during output"):
            run_checks(ROOT, runner=runner)
        self.assertTrue(any(call.args[0].startswith("  stdout:")
                            for call in stderr.write.call_args_list))
        self.assertEqual(runner.call_count, 1)

    def test_buffered_diagnostic_flush_error_is_propagated(self):
        class FlushFailingBuffer:
            def __init__(self):
                self.pending = []

            def write(self, text):
                self.pending.append(text)
                return len(text)

            def flush(self):
                raise OSError("diagnostic flush failed")

        stderr = FlushFailingBuffer()
        failed = subprocess.CompletedProcess([], 6, stdout="details", stderr="")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(stderr), self.assertRaisesRegex(
                OSError, "diagnostic flush failed"):
            run_checks(ROOT, runner=runner)
        self.assertTrue("".join(stderr.pending).startswith("FAIL: task card JSON\n"))
        self.assertEqual(runner.call_count, 1)

    def test_captured_stderr_write_error_is_propagated(self):
        stderr = mock.Mock()

        def write(text):
            if text.startswith("  stderr:"):
                raise OSError("stderr closed during stderr output")
            return len(text)

        stderr.write.side_effect = write
        failed = subprocess.CompletedProcess([], 6, stdout="", stderr="details")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(stderr), self.assertRaisesRegex(
                OSError, "stderr closed during stderr output"):
            run_checks(ROOT, runner=runner)
        self.assertTrue(any(call.args[0].startswith("  stderr:")
                            for call in stderr.write.call_args_list))
        self.assertEqual(runner.call_count, 1)

    def test_stderr_error_after_short_write_stops_diagnostic_and_status_return(self):
        class FailingShortWriter:
            def __init__(self):
                self.parts = []
                self.calls = 0

            def write(self, text):
                self.calls += 1
                if self.calls == 1:
                    self.parts.append(text[:1])
                    return 1
                raise OSError("stderr failed after short write")

        stderr = FailingShortWriter()
        failed = subprocess.CompletedProcess([], 6, stdout="details", stderr="")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(stderr), self.assertRaisesRegex(
                OSError, "stderr failed after short write"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(stderr.parts, ["F"])
        self.assertEqual(runner.call_count, 1)

    def test_short_diagnostic_writes_are_retried_until_complete(self):
        class ShortWriter:
            def __init__(self):
                self.parts = []

            def write(self, text):
                part = text[:1]
                self.parts.append(part)
                return len(part)

        stderr = ShortWriter()
        failed = subprocess.CompletedProcess([], 6, stdout="故障🙂", stderr="尾")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(stderr):
            status = run_checks(ROOT, runner=runner)
        message = "".join(stderr.parts)
        self.assertEqual(status, 6)
        self.assertIn("FAIL: task card JSON", message)
        self.assertIn("exit code: 6", message)
        self.assertIn("  stdout:\n故障🙂\n", message)
        self.assertIn("  stderr:\n尾\n", message)
        self.assertEqual(runner.call_count, 1)

    def test_zero_length_diagnostic_write_raises_instead_of_truncating(self):
        stderr = mock.Mock()
        stderr.write.return_value = 0
        failed = subprocess.CompletedProcess([], 6, stdout="details", stderr="")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(stderr), self.assertRaisesRegex(
                OSError, "diagnostic stream made no progress"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_invalid_diagnostic_write_lengths_are_rejected(self):
        failed = subprocess.CompletedProcess([], 6, stdout="details", stderr="")
        for result in (None, True, 0, -1, 10_000):
            with self.subTest(result=result):
                stderr = mock.Mock()
                stderr.write.return_value = result
                runner = mock.Mock(return_value=failed)
                with redirect_stderr(stderr), self.assertRaisesRegex(
                        OSError, "diagnostic stream made no progress"):
                    run_checks(ROOT, runner=runner)
                self.assertEqual(runner.call_count, 1)

    def test_missing_navigation_edge_is_rejected(self):
        source = ROOT / "docs/adapters.md"
        original_read_text = Path.read_text

        def read_without_faq(path, *args, **kwargs):
            if path == source:
                return "[快速开始](quickstart.md)"
            return original_read_text(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read_without_faq):
            with self.assertRaisesRegex(ValueError, "docs/adapters.md: missing navigation links: docs/automation-faq.md"):
                validate_navigation(ROOT)

    def test_workflow_navigation_rejects_missing_links_in_either_direction(self):
        original_read_text = Path.read_text
        for source, target in (("docs/quickstart.md", "docs/workflow-reference.md"),
                               ("docs/workflow-reference.md", "docs/quickstart.md")):
            with self.subTest(source=source):
                def read_without_navigation(path, *args, **kwargs):
                    text = original_read_text(path, *args, **kwargs)
                    if path == ROOT / source:
                        return text.replace(f"({Path(target).name})", "")
                    return text

                with mock.patch.object(Path, "read_text", read_without_navigation):
                    with self.assertRaises(ValueError) as raised:
                        validate_navigation(ROOT)
                self.assertEqual(str(raised.exception), f"{source}: missing navigation links: {target}")

    def test_navigation_normalizes_encoded_paths_queries_and_fragments(self):
        source = ROOT / "docs/quickstart.md"
        original_read_text = Path.read_text
        rewritten = ("[adapter](adapters%2Emd?view=full#setup) "
                     "[faq](automation-faq%2Emd#retry) "
                     "[verify](verify_all%2Epy?mode=all#main) "
                     "[reference](workflow-reference%2Emd?view=full#workflow)")

        def read_with_encoded_navigation(path, *args, **kwargs):
            if path == source:
                return rewritten
            return original_read_text(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", read_with_encoded_navigation):
            validate_document_links(ROOT)
            validate_navigation(ROOT)

    def test_navigation_read_errors_report_relative_source(self):
        target = ROOT / "docs/adapters.md"
        original_read_text = Path.read_text
        for error in (FileNotFoundError("missing"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid byte")):
            with self.subTest(error=type(error).__name__):
                def read_with_error(path, *args, **kwargs):
                    if path == target:
                        raise error
                    return original_read_text(path, *args, **kwargs)

                with mock.patch.object(Path, "read_text", read_with_error):
                    with self.assertRaisesRegex(ValueError, "docs/adapters.md: could not be read"):
                        validate_navigation(ROOT)

    def test_entry_point_reports_navigation_failure_and_returns_error(self):
        output, errors = StringIO(), StringIO()
        with mock.patch("docs.verify_all.validate_navigation",
                        side_effect=ValueError("docs/adapters.md: missing navigation links")):
            with redirect_stdout(output), redirect_stderr(errors):
                status = main(validate_only=True)
        self.assertEqual(status, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("FAIL: documentation validation: docs/adapters.md: missing navigation links",
                      errors.getvalue())

    def test_cli_propagates_navigation_validation_failure_as_exit_one(self):
        source = ROOT / "docs/quickstart.md"
        original_read_text = Path.read_text

        def read_without_verifier_link(path, *args, **kwargs):
            text = original_read_text(path, *args, **kwargs)
            if path == source:
                return text.replace("(verify_all.py)", "")
            return text

        output, errors = StringIO(), StringIO()
        with mock.patch.object(Path, "read_text", read_without_verifier_link):
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("docs/quickstart.md: missing navigation links: docs/verify_all.py",
                      errors.getvalue())

    def test_validate_only_cli_reports_navigation_failure_without_running_checks(self):
        source = ROOT / "docs/quickstart.md"
        original_read_text = Path.read_text

        def read_without_verifier_link(path, *args, **kwargs):
            text = original_read_text(path, *args, **kwargs)
            if path == source:
                return text.replace("(verify_all.py)", "")
            return text

        output, errors = StringIO(), StringIO()
        with mock.patch.object(Path, "read_text", read_without_verifier_link):
            with mock.patch.object(sys, "argv", ["docs/verify_all.py", "--validate-only"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("docs/quickstart.md: missing navigation links: docs/verify_all.py",
                      errors.getvalue())

    def test_validate_only_success_skips_subprocess_checks(self):
        output = StringIO()
        with mock.patch("docs.verify_all.run_checks") as run_checks_mock:
            with redirect_stdout(output):
                status = main(validate_only=True)
        self.assertEqual(status, 0)
        self.assertEqual(output.getvalue(), "PASS: documented command coverage\n")
        run_checks_mock.assert_not_called()

    def test_broken_and_project_escaping_links_are_rejected(self):
        for target, message in (("missing.md", "broken link target"),
                                ("../../outside.md", "link escapes project")):
            with self.subTest(target=target):
                source = ROOT / "docs/quickstart.md"
                original_read_text = Path.read_text

                def read_override(path, *args, **kwargs):
                    if path == source:
                        return f"[broken]({target})"
                    return original_read_text(path, *args, **kwargs)

                with mock.patch.object(Path, "read_text", read_override):
                    with self.assertRaisesRegex(ValueError, message):
                        validate_document_links(ROOT)

    def test_supported_shell_fences_and_entry_point(self):
        for language in ("sh", "shell", "bash"):
            with self.subTest(language=language):
                validate_shell_commands(
                    f"```{language}\n# local verification\npython3 docs/verify_all.py\n```")

    def test_uncovered_or_modified_commands_are_rejected(self):
        for command in ("python3 docs/unknown.py",
                        "python3 docs/verify_faq.py --skip",
                        "python3 docs/verify_faq.py | cat",
                        "python3 docs/verify_faq.py; false"):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ValueError, "guide.md:2: command is not covered"):
                    validate_shell_commands(f"```sh\n{command}\n```", "guide.md")

    def test_blank_lines_and_comments_are_ignored(self):
        validate_shell_commands("```sh\n\n   # comment\npython3 docs/verify_all.py # local check\n```")

    def test_entry_point_resolves_root_from_docs_directory(self):
        result = subprocess.run(
            [sys.executable, "verify_all.py", "--validate-only"],
            cwd=ROOT / "docs", text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "PASS: documented command coverage\n")
        self.assertEqual(result.stderr, "")

    def test_default_cli_runs_all_checks_in_order_and_exits_zero(self):
        results = [subprocess.CompletedProcess([], 0, stdout="", stderr="")
                   for _ in checks()]
        output, errors = StringIO(), StringIO()
        with mock.patch("subprocess.run", side_effect=results) as runner:
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
        self.assertEqual(raised.exception.code, 0)
        self.assertEqual(runner.call_count, len(checks()))
        self.assertEqual(output.getvalue().splitlines(), [
            "PASS: documented command coverage", "PASS: task card JSON",
            "PASS: adapter guide", "PASS: automation FAQ", "PASS: unit tests",
        ])
        faq = (ROOT / "docs/automation-faq.md").read_text(encoding="utf-8")
        documented_passes = [
            line.strip()[3:-1] for line in faq.splitlines()
            if line.strip().startswith("> `PASS:") and line.strip().endswith("`")
        ]
        self.assertEqual(output.getvalue().splitlines(), documented_passes)
        self.assertEqual(errors.getvalue(), "")

    def test_default_cli_propagates_each_check_failure_exit_code(self):
        for failed_index, (failed_label, _) in enumerate(checks()):
            with self.subTest(label=failed_label):
                results = [subprocess.CompletedProcess([], 0, stdout="", stderr="")
                           for _ in range(failed_index)]
                results.append(subprocess.CompletedProcess([], 7, stdout="out", stderr="err"))
                output, errors = StringIO(), StringIO()
                with mock.patch("subprocess.run", side_effect=results) as runner:
                    with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                        with redirect_stdout(output), redirect_stderr(errors):
                            with self.assertRaises(SystemExit) as raised:
                                runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
                self.assertEqual(raised.exception.code, 7)
                self.assertEqual(runner.call_count, failed_index + 1)
                self.assertIn(f"FAIL: {failed_label}", errors.getvalue())
                self.assertNotIn(f"PASS: {failed_label}", output.getvalue())
                self.assertIn("exit code: 7", errors.getvalue())
                self.assertIn("stdout:\nout", errors.getvalue())
                self.assertIn("stderr:\nerr", errors.getvalue())

    def test_default_cli_long_failure_output_preserves_summary(self):
        result = subprocess.CompletedProcess(
            [], 9, stdout="x" * OUTPUT_LIMIT + "OUTTAIL",
            stderr="y" * OUTPUT_LIMIT + "ERRTAIL")
        output, errors = StringIO(), StringIO()
        with mock.patch("subprocess.run", return_value=result) as runner:
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
        self.assertEqual(raised.exception.code, 9)
        runner.assert_called_once()
        self.assertEqual(output.getvalue(), "PASS: documented command coverage\n")
        message = errors.getvalue()
        self.assertEqual(message.splitlines()[:3], [
            "FAIL: task card JSON",
            f"  command: {shlex.join(checks()[0][1])}", "  exit code: 9",
        ])
        self.assertEqual(message.count("7 earlier characters omitted"), 2)
        self.assertIn("OUTTAIL\n  stderr:\n", message)
        self.assertTrue(message.endswith("ERRTAIL\n"))
        stdout_body = message.split("earlier characters omitted ...]\n", 1)[1].split("\n  stderr:", 1)[0]
        stderr_body = message.rsplit("earlier characters omitted ...]\n", 1)[1].rstrip("\n")
        self.assertEqual(len(stdout_body), OUTPUT_LIMIT)
        self.assertEqual(len(stderr_body), OUTPUT_LIMIT)

    def test_cli_system_exit_preserves_unusual_runner_statuses(self):
        for code in (-9, 300):
            with self.subTest(code=code):
                output, errors = StringIO(), StringIO()
                result = subprocess.CompletedProcess([], code, stdout="", stderr="failed")
                with mock.patch("subprocess.run", return_value=result):
                    with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                        with redirect_stdout(output), redirect_stderr(errors):
                            with self.assertRaises(SystemExit) as raised:
                                runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
                self.assertEqual(raised.exception.code, code)
                self.assertIn("FAIL: task card JSON", errors.getvalue())
                self.assertIn(f"exit code: {code}", errors.getvalue())

    @unittest.skipUnless(os.name == "posix", "POSIX process exit status semantics")
    def test_os_process_status_exposes_system_exit_modulo_256(self):
        program = ("import runpy, subprocess, sys; status = int(sys.argv[1]); "
                   "script = sys.argv[2]; subprocess.run = lambda *a, **k: "
                   "subprocess.CompletedProcess([], status, stdout='', stderr='failed'); "
                   "sys.argv = [script]; runpy.run_path(script, run_name='__main__')")
        for code in (-9, 300):
            with self.subTest(code=code):
                result = subprocess.run(
                    [sys.executable, "-c", program, str(code), str(ROOT / "docs/verify_all.py")],
                    text=True, capture_output=True)
                self.assertEqual(result.returncode, code % 256)
                self.assertIn("PASS: documented command coverage", result.stdout)
                self.assertIn("FAIL: task card JSON", result.stderr)

    def test_real_process_escapes_surrogate_startup_error_as_utf8(self):
        program = (
            "import runpy, subprocess, sys; script = sys.argv[1]; "
            "unsafe = 'runtime' + chr(0xD83D) + chr(0xDE00) + 'missing'; "
            "subprocess.run = lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError(unsafe)); "
            "sys.argv = [script]; runpy.run_path(script, run_name='__main__')"
        )
        result = subprocess.run(
            [sys.executable, "-c", program, str(ROOT / "docs/verify_all.py")],
            cwd=ROOT, env={"PYTHONIOENCODING": "utf-8:strict"},
            text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 127, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "PASS: documented command coverage\n")
        self.assertIn(r"startup error: runtime\ud83d\ude00missing", result.stderr)
        self.assertNotIn("UnicodeEncodeError", result.stderr)

    def test_default_cli_reports_check_startup_error_and_exits_127(self):
        output, errors = StringIO(), StringIO()
        with mock.patch("subprocess.run", side_effect=FileNotFoundError("python missing")) as runner:
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
        self.assertEqual(raised.exception.code, 127)
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(output.getvalue(), "PASS: documented command coverage\n")
        self.assertIn("FAIL: task card JSON", errors.getvalue())
        self.assertNotIn("PASS: task card JSON", output.getvalue())
        self.assertIn("startup error: python missing", errors.getvalue())
        self.assertIn("exit code: 127", errors.getvalue())
        self.assertIn("command: ", errors.getvalue())

    def test_real_cli_propagates_adapter_control_character_failure(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            project = Path(directory) / "project"
            (project / "docs/examples").mkdir(parents=True)
            (project / "tests").mkdir()
            for relative in (
                "docs/quickstart.md", "docs/adapters.md",
                "docs/automation-faq.md", "docs/workflow-reference.md", "docs/guide_io.py",
                "docs/verify_adapters.py", "docs/verify_faq.py",
                "docs/verify_all.py", "docs/examples/observe-task.json",
            ):
                destination = project / relative
                shutil.copy2(ROOT / relative, destination)
            guide = project / "docs/adapters.md"
            guide.write_text(guide.read_text(encoding="utf-8").replace(
                "CLAUDE.md", "CLAUDE\x01.md", 1), encoding="utf-8")
            faq_marker = project / "faq-started"
            tests_marker = project / "tests-started"
            (project / "docs/verify_faq.py").write_text(
                "from pathlib import Path\n"
                "Path(__file__).resolve().parents[1].joinpath('faq-started').touch()\n",
                encoding="utf-8")
            (project / "tests/test_unexpected_check.py").write_text(
                "from pathlib import Path\n"
                "Path(__file__).resolve().parents[1].joinpath('tests-started').touch()\n",
                encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "docs/verify_all.py"], cwd=project,
                text=True, capture_output=True)
            self.assertFalse(faq_marker.exists(), result.stdout + result.stderr)
            self.assertFalse(tests_marker.exists(), result.stdout + result.stderr)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), [
            "PASS: documented command coverage", "PASS: task card JSON"])
        self.assertIn("FAIL: adapter guide", result.stderr)
        self.assertIn("exit code: 1", result.stderr)
        self.assertIn("adapter guide contains C0 control characters", result.stderr)
        self.assertNotIn("\x01", result.stderr)

    def test_real_cli_stops_after_faq_transcript_failure_and_passes_after_fix(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            project = Path(directory)
            (project / "docs/examples").mkdir(parents=True)
            (project / "tests").mkdir()
            for relative in (
                "docs/quickstart.md", "docs/adapters.md", "docs/automation-faq.md", "docs/workflow-reference.md",
                "docs/guide_io.py", "docs/verify_adapters.py", "docs/verify_faq.py",
                "docs/verify_all.py", "docs/examples/observe-task.json",
            ):
                shutil.copy2(ROOT / relative, project / relative)
            marker = project / "tests-started"
            (project / "tests/test_execution_probe.py").write_text(
                "import unittest\nfrom pathlib import Path\n"
                "from docs.verify_faq import validate_faq\n"
                "class ExecutionProbe(unittest.TestCase):\n"
                "    def test_repaired_faq(self):\n"
                "        root = Path(__file__).resolve().parents[1]\n"
                "        self.assertTrue(validate_faq((root / 'docs/automation-faq.md').read_text(encoding='utf-8')))\n"
                "        (root / 'tests-started').write_bytes((root / 'docs/automation-faq.md').read_bytes())\n",
                encoding="utf-8")
            faq = project / "docs/automation-faq.md"
            original = faq.read_text(encoding="utf-8")
            swaps = (
                ("> `PASS: adapter guide`", "> `PASS: automation FAQ`",
                 "FAQ success transcript order does not match unified check order"),
                ("> `stdout:` 校验器诊断（捕获内容按原文）",
                 "> `stderr:` 外部错误输出（捕获内容按原文）",
                 "FAQ failure transcript order does not match unified verification output"),
            )
            cases = [
                (original.replace(f"{first}\n{second}", f"{second}\n{first}", 1), diagnostic)
                for first, second, diagnostic in swaps
            ]
            endings = ("\r\n", "\n", "\r")
            for invalid, diagnostic in cases[:len(swaps)]:
                cases.append((invalid.replace("\n", "\r\n"), diagnostic))
                mixed_invalid = "".join(line + endings[index % len(endings)]
                                        for index, line in enumerate(invalid.splitlines()))
                cases.append((mixed_invalid, diagnostic))
            for introduction in (
                "成功时，统一入口会打印完整通过清单：",
                "某项检查失败时，后续检查停止；例如 FAQ 校验失败会显示检查名、命令、退出码和输出流：",
            ):
                diagnostic = f"FAQ transcript introduction must appear exactly once: {introduction}"
                for replacement in ("示例说明", introduction + "\n" + introduction):
                    cases.append((original.replace(introduction, replacement, 1), diagnostic))
            for row, missing_rule in (
                ("> `stdout:` 校验器诊断（捕获内容按原文）", "failure output streams shown"),
                ("> `stderr:` 外部错误输出（捕获内容按原文）", "failure stderr stream shown"),
            ):
                cases.append((original.replace(row, "", 1),
                              f"FAQ missing required guidance: {missing_rule}"))
                cases.append((original.replace(row, row + "\n" + row, 1),
                              "FAQ failure transcript order does not match unified verification output"))
            for phrase, missing_rule in (
                ("静态通过不能替代完整验收", "static pass is not acceptance"),
                ("本例交付 evidence 使用默认完整验证结果", "delivery evidence requires full checks"),
                ("交付物标明自动化来源", "delivery identifies automation origin"),
                ("黑板记录 `deliver` 事件", "delivery recorded on blackboard"),
            ):
                cases.append((original.replace(phrase, "", 1),
                              f"FAQ missing required guidance: {missing_rule}"))
            runs = [(invalid, diagnostic, project, "docs/verify_all.py")
                    for invalid, diagnostic in cases]
            runs.extend((invalid, diagnostic, project / "docs", "verify_all.py")
                        for invalid, diagnostic in cases[:len(swaps)])
            for case_index, (invalid, diagnostic, working_dir, entry) in enumerate(runs):
                with self.subTest(case=case_index, entry=entry, diagnostic=diagnostic):
                    self.assertNotEqual(invalid, original)
                    faq.write_bytes(invalid.encode("utf-8"))
                    failed = subprocess.run(
                        [sys.executable, entry], cwd=working_dir,
                        text=True, encoding="utf-8", capture_output=True, timeout=10)
                    self.assertEqual(failed.returncode, 1, failed.stdout + failed.stderr)
                    self.assertEqual(failed.stdout.splitlines(), [
                        "PASS: documented command coverage", "PASS: task card JSON", "PASS: adapter guide"])
                    self.assertIn("FAIL: automation FAQ\n", failed.stderr)
                    self.assertIn("exit code: 1", failed.stderr)
                    self.assertIn(diagnostic, failed.stderr)
                    self.assertFalse(marker.exists(), failed.stdout + failed.stderr)
            mixed = "".join(line + endings[index % len(endings)]
                            for index, line in enumerate(original.splitlines()))
            repaired_runs = [
                (label, document, project, "docs/verify_all.py")
                for label, document in (("LF", original), ("CRLF", original.replace("\n", "\r\n")),
                                        ("mixed", mixed))
            ]
            repaired_runs.append(("LF", original, project / "docs", "verify_all.py"))
            for label, document, working_dir, entry in repaired_runs:
                with self.subTest(line_endings=label, entry=entry):
                    expected_bytes = document.encode("utf-8")
                    faq.write_bytes(expected_bytes)
                    marker.write_bytes(b"")
                    repaired = subprocess.run(
                        [sys.executable, entry], cwd=working_dir,
                        text=True, encoding="utf-8", capture_output=True, timeout=10)
                    self.assertEqual(repaired.returncode, 0, repaired.stdout + repaired.stderr)
                    self.assertEqual(repaired.stdout.splitlines(), [
                        "PASS: documented command coverage", "PASS: task card JSON",
                        "PASS: adapter guide", "PASS: automation FAQ", "PASS: unit tests"])
                    self.assertEqual(repaired.stderr, "")
                    self.assertEqual(marker.read_bytes(), expected_bytes)

    def test_default_cli_stops_after_later_check_startup_error(self):
        failed_index = 2
        failed_label = checks()[failed_index][0]
        outcomes = ([subprocess.CompletedProcess([], 0, stdout="", stderr="")] * failed_index
                    + [FileNotFoundError("runtime vanished")])
        output, errors = StringIO(), StringIO()
        with mock.patch("subprocess.run", side_effect=outcomes) as runner:
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
        self.assertEqual(raised.exception.code, 127)
        self.assertEqual(runner.call_count, failed_index + 1)
        self.assertEqual(output.getvalue().splitlines(), [
            "PASS: documented command coverage", "PASS: task card JSON", "PASS: adapter guide",
        ])
        self.assertIn(f"FAIL: {failed_label}", errors.getvalue())
        self.assertIn("startup error: runtime vanished", errors.getvalue())
        self.assertIn("exit code: 127", errors.getvalue())

    def test_default_cli_last_check_startup_error_preserves_all_prior_passes(self):
        failed_index = len(checks()) - 1
        failed_label = checks()[failed_index][0]
        outcomes = ([subprocess.CompletedProcess([], 0, stdout="", stderr="")] * failed_index
                    + [OSError("test runner unavailable")])
        output, errors = StringIO(), StringIO()
        with mock.patch("subprocess.run", side_effect=outcomes) as runner:
            with mock.patch.object(sys, "argv", ["docs/verify_all.py"]):
                with redirect_stdout(output), redirect_stderr(errors):
                    with self.assertRaises(SystemExit) as raised:
                        runpy.run_path(str(ROOT / "docs/verify_all.py"), run_name="__main__")
        self.assertEqual(raised.exception.code, 127)
        self.assertEqual(runner.call_count, len(checks()))
        expected = ["PASS: documented command coverage"]
        expected.extend(f"PASS: {label}" for label, _ in checks()[:failed_index])
        self.assertEqual(output.getvalue().splitlines(), expected)
        self.assertIn(f"FAIL: {failed_label}", errors.getvalue())
        self.assertIn("startup error: test runner unavailable", errors.getvalue())
        self.assertIn("exit code: 127", errors.getvalue())

    def test_unknown_entry_point_option_is_rejected(self):
        result = subprocess.run(
            [sys.executable, "verify_all.py", "--skip"],
            cwd=ROOT / "docs", text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("usage:", result.stderr)

    def test_malformed_shell_blocks_are_rejected(self):
        for text, message in (("```sh\n'", "invalid shell command"),
                              ("```bash\npython3 docs/verify_all.py", "unclosed code block")):
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, message):
                    validate_shell_commands(text)

    def test_unsupported_language_and_nested_fences_are_rejected(self):
        cases = (("```console\npython3 docs/verify_all.py\n```", "unsupported code fence language"),
                 ("````markdown\n```sh\npython3 docs/verify_all.py\n```\n````",
                  "nested code fence is not supported"))
        for text, message in cases:
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, message):
                    validate_shell_commands(text, "nested.md")

    def test_tilde_fences_and_longer_closer_are_supported(self):
        validate_shell_commands("~~~~sh\npython3 docs/verify_all.py\n~~~~~\n")

    def test_failed_check_reports_label_command_and_separate_output(self):
        failed = subprocess.CompletedProcess([], 3, stdout="assertion failed\n", stderr="traceback\n")
        output = StringIO()
        with redirect_stderr(output):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: failed)
        message = output.getvalue()
        self.assertEqual(status, 3)
        self.assertIn("FAIL: task card JSON", message)
        self.assertIn("command: ", message)
        self.assertIn("stdout:\nassertion failed", message)
        self.assertIn("stderr:\ntraceback", message)

    def test_invalid_utf8_output_preserves_check_result(self):
        program = ("import os, sys; os.write(1, b'out:' + bytes([255])); "
                   "os.write(2, b'err:' + bytes([254])); sys.exit(int(sys.argv[1]))")
        for code in (0, 7):
            with self.subTest(code=code):
                commands = (("byte output", [sys.executable, "-c", program, str(code)]),
                            ("following check", [sys.executable, "-c", "pass"]))
                output, errors = StringIO(), StringIO()
                runner = mock.Mock(wraps=subprocess.run)
                with mock.patch("docs.verify_all.checks", return_value=commands):
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = run_checks(ROOT, runner=runner)
                self.assertEqual(status, code)
                self.assertEqual(runner.call_count, 1 if code else 2)
                if code:
                    self.assertEqual(output.getvalue(), "")
                    self.assertIn("FAIL: byte output", errors.getvalue())
                    self.assertIn("exit code: 7", errors.getvalue())
                    self.assertIn("stdout:\nout:\ufffd", errors.getvalue())
                    self.assertIn("stderr:\nerr:\ufffd", errors.getvalue())
                else:
                    self.assertEqual(errors.getvalue(), "")
                    self.assertEqual(output.getvalue().splitlines(),
                                     ["PASS: byte output", "PASS: following check"])

    def test_mixed_unicode_and_invalid_bytes_remain_readable(self):
        program = ("import os; os.write(1, '验证失败：'.encode() + bytes([255]) + '尾部'.encode()); "
                   "os.write(2, 'stderr：'.encode() + bytes([254]) + '完成'.encode()); raise SystemExit(4)")
        command = ("unicode output", [sys.executable, "-c", program])
        output, errors = StringIO(), StringIO()
        with mock.patch("docs.verify_all.checks", return_value=(command,)):
            with redirect_stdout(output), redirect_stderr(errors):
                status = run_checks(ROOT)
        self.assertEqual(status, 4)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("验证失败：�尾部", errors.getvalue())
        self.assertIn("stderr：�完成", errors.getvalue())

    def test_startup_error_reports_command_label_and_error(self):
        output = StringIO()
        def fail_to_start(*args, **kwargs):
            raise FileNotFoundError("python runtime unavailable")

        with redirect_stderr(output):
            status = run_checks(ROOT, runner=fail_to_start)
        message = output.getvalue()
        self.assertEqual(status, 127)
        self.assertIn("FAIL: task card JSON", message)
        self.assertIn("command: ", message)
        self.assertIn("startup error: python runtime unavailable", message)

    def test_check_exit_code_is_propagated_and_later_checks_stop(self):
        runner = mock.Mock(side_effect=[
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 7, stdout="", stderr="bad input"),
        ])
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 7)
        self.assertEqual(runner.call_count, 2)
        self.assertIn("PASS: task card JSON", output.getvalue())
        self.assertNotIn("PASS: adapter guide", output.getvalue())
        self.assertIn("FAIL: adapter guide", errors.getvalue())

    def test_adapter_control_character_failure_is_reported_and_stops_checks(self):
        results = [
            subprocess.CompletedProcess([], 0, stdout="", stderr=""),
            subprocess.CompletedProcess([], 1, stdout="",
                                         stderr="FAIL: adapter guide: adapter guide contains C0 control characters\n"),
        ]
        runner = mock.Mock(side_effect=results)
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 1)
        self.assertEqual(runner.call_count, 2)
        self.assertEqual(output.getvalue().splitlines(), ["PASS: task card JSON"])
        message = errors.getvalue()
        self.assertIn("FAIL: adapter guide", message)
        self.assertIn("adapter guide contains C0 control characters", message)
        self.assertNotIn("PASS: automation FAQ", output.getvalue())

    def test_check_runner_preserves_unusual_return_codes(self):
        for code in (-9, 300):
            with self.subTest(code=code):
                failed = subprocess.CompletedProcess([], code, stdout="", stderr="failed")
                runner = mock.Mock(return_value=failed)
                with redirect_stderr(StringIO()):
                    status = run_checks(ROOT, runner=runner)
                self.assertEqual(status, code)
                self.assertEqual(runner.call_count, 1)

    def test_successful_checks_continue_through_all_commands(self):
        results = [subprocess.CompletedProcess([], 0, stdout="", stderr="")
                   for _ in checks()]
        runner = mock.Mock(side_effect=results)
        output = StringIO()
        with redirect_stdout(output):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 0)
        self.assertEqual(runner.call_count, len(checks()))
        self.assertIn("PASS: unit tests", output.getvalue())

    def test_success_diagnostics_retry_short_stdout_writes(self):
        class ShortWriter:
            def __init__(self):
                self.parts = []

            def write(self, text):
                part = text[:1]
                self.parts.append(part)
                return len(part)

        results = [subprocess.CompletedProcess([], 0, stdout="", stderr="")
                   for _ in checks()]
        runner, output = mock.Mock(side_effect=results), ShortWriter()
        with redirect_stdout(output):
            status = run_checks(ROOT, runner=runner)
        message = "".join(output.parts)
        self.assertEqual(status, 0)
        self.assertEqual(message.splitlines(), [f"PASS: {label}" for label, _ in checks()])

    def test_success_diagnostics_reject_invalid_stdout_write_lengths(self):
        for result in (None, True, 0, -1, 10_000):
            with self.subTest(result=result):
                output = mock.Mock()
                output.write.return_value = result
                runner = mock.Mock(return_value=subprocess.CompletedProcess(
                    [], 0, stdout="", stderr=""))
                with redirect_stdout(output), self.assertRaisesRegex(
                        OSError, "diagnostic stream made no progress"):
                    run_checks(ROOT, runner=runner)
                self.assertEqual(runner.call_count, 1)

    def test_success_diagnostic_oserror_stops_later_checks(self):
        output = mock.Mock()
        output.write.side_effect = OSError("stdout closed")
        success = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        runner = mock.Mock(side_effect=[success] * len(checks()))
        with redirect_stdout(output), self.assertRaisesRegex(OSError, "stdout closed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_buffered_success_diagnostic_flush_error_stops_later_checks(self):
        class FlushFailingBuffer:
            def __init__(self):
                self.pending = []

            def write(self, text):
                self.pending.append(text)
                return len(text)

            def flush(self):
                raise OSError("stdout diagnostic flush failed")

        output = FlushFailingBuffer()
        success = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        runner = mock.Mock(side_effect=[success] * len(checks()))
        with redirect_stdout(output), self.assertRaisesRegex(
                OSError, "stdout diagnostic flush failed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual("".join(output.pending), "PASS: task card JSON\n")
        self.assertEqual(runner.call_count, 1)

    def test_success_diagnostics_reach_textio_underlying_buffer_before_return(self):
        raw = BytesIO()
        output = TextIOWrapper(raw, encoding="utf-8", write_through=False)
        success = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        runner = mock.Mock(return_value=success)
        with redirect_stdout(output):
            status = run_checks(ROOT, runner=runner)
        self.assertEqual(status, 0)
        self.assertEqual(raw.getvalue().decode("utf-8").splitlines(),
                         [f"PASS: {label}" for label, _ in checks()])
        self.assertEqual(runner.call_count, len(checks()))

    def test_closed_textio_stdout_propagates_closed_stream_error(self):
        output = TextIOWrapper(BytesIO(), encoding="utf-8")
        output.close()
        success = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        runner = mock.Mock(return_value=success)
        with redirect_stdout(output), self.assertRaisesRegex(ValueError, "closed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_closed_textio_stderr_propagates_failure_diagnostic_error(self):
        errors = TextIOWrapper(BytesIO(), encoding="utf-8")
        errors.close()
        failed = subprocess.CompletedProcess([], 5, stdout="details", stderr="")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(errors), self.assertRaisesRegex(ValueError, "closed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_textio_underlying_write_error_stops_success_path(self):
        class FailingRaw(io.RawIOBase):
            def writable(self):
                return True

            def write(self, data):
                raise OSError("raw stdout write failed")

        output = TextIOWrapper(FailingRaw(), encoding="utf-8", write_through=False)
        success = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        runner = mock.Mock(side_effect=[success] * len(checks()))
        with redirect_stdout(output), self.assertRaisesRegex(
                OSError, "raw stdout write failed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_textio_underlying_write_error_propagates_for_failure_diagnostic(self):
        class FailingRaw(io.RawIOBase):
            def writable(self):
                return True

            def write(self, data):
                raise OSError("raw stderr write failed")

        errors = TextIOWrapper(FailingRaw(), encoding="utf-8", write_through=False)
        runner = mock.Mock(side_effect=FileNotFoundError("runtime unavailable"))
        with redirect_stderr(errors), self.assertRaisesRegex(
                OSError, "raw stderr write failed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(runner.call_count, 1)

    def test_buffered_stderr_first_flush_failure_stops_later_sections(self):
        class FailingRaw(io.RawIOBase):
            def __init__(self):
                self.write_calls = 0

            def writable(self):
                return True

            def write(self, data):
                self.write_calls += 1
                raise OSError("buffered stderr sink failed")

        raw = FailingRaw()
        errors = TextIOWrapper(io.BufferedWriter(raw), encoding="utf-8")
        failed = subprocess.CompletedProcess([], 6, stdout="stdout details",
                                             stderr="stderr details")
        runner = mock.Mock(return_value=failed)
        with redirect_stderr(errors), self.assertRaisesRegex(
                OSError, "buffered stderr sink failed"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(raw.write_calls, 1)
        self.assertEqual(runner.call_count, 1)

    def test_success_diagnostic_oserror_after_short_write_stops_later_checks(self):
        class FailingShortWriter:
            def __init__(self):
                self.parts = []
                self.calls = 0

            def write(self, text):
                self.calls += 1
                if self.calls == 1:
                    self.parts.append(text[:1])
                    return 1
                raise OSError("stdout failed after short write")

        output = FailingShortWriter()
        success = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        runner = mock.Mock(side_effect=[success] * len(checks()))
        with redirect_stdout(output), self.assertRaisesRegex(
                OSError, "stdout failed after short write"):
            run_checks(ROOT, runner=runner)
        self.assertEqual(output.parts, ["P"])
        self.assertEqual(runner.call_count, 1)

    def test_long_failure_output_is_capped_and_empty_streams_are_omitted(self):
        failed = subprocess.CompletedProcess(
            [], 9, stdout="x" * (OUTPUT_LIMIT + 5) + "TAIL",
            stderr="y" * (OUTPUT_LIMIT + 3) + "ERRTAIL")
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: failed)
        message = errors.getvalue()
        self.assertEqual(status, 9)
        self.assertIn("FAIL: task card JSON", message)
        self.assertIn("command: ", message)
        self.assertIn("exit code: 9", message)
        self.assertIn("9 earlier characters omitted", message)
        self.assertIn("10 earlier characters omitted", message)
        self.assertIn("TAIL", message)
        self.assertTrue(message.rstrip().endswith("ERRTAIL"))

    def test_captured_output_truncation_preserves_literal_backslash_text(self):
        suffix = "x" * (OUTPUT_LIMIT - 3)
        content = "C:\\new" + suffix
        failed = subprocess.CompletedProcess([], 5, stdout="", stderr=content)
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: failed)
        self.assertEqual(status, 5)
        self.assertIn(f"  stderr:\n[... 3 earlier characters omitted ...]\nnew{suffix}\n", errors.getvalue())

    def test_captured_output_truncation_preserves_raw_newline_at_boundary(self):
        suffix = "x" * (OUTPUT_LIMIT - 1)
        content = "C:\\" + "\n" + suffix
        failed = subprocess.CompletedProcess([], 5, stdout="", stderr=content)
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: failed)
        self.assertEqual(status, 5)
        self.assertTrue(errors.getvalue().endswith(
            f"  stderr:\n[... 3 earlier characters omitted ...]\n\n{suffix}\n"))

    def test_captured_output_truncation_preserves_raw_esc_and_nul(self):
        suffix = "x" * (OUTPUT_LIMIT - 1)
        for label, control in (("ESC", chr(0x1B)), ("NUL", chr(0))):
            with self.subTest(control=label):
                failed = subprocess.CompletedProcess([], 5, stdout="", stderr="pre" + control + suffix)
                sink = BytesIO()
                with TextIOWrapper(sink, encoding="utf-8", errors="strict") as errors:
                    with redirect_stderr(errors):
                        status = run_checks(ROOT, runner=lambda *args, **kwargs: failed)
                    errors.flush()
                    rendered = sink.getvalue().decode("utf-8")
                self.assertEqual(status, 5)
                self.assertTrue(rendered.endswith(
                    f"  stderr:\n[... 3 earlier characters omitted ...]\n{control}{suffix}\n"))

    def test_captured_output_truncation_preserves_raw_c1_and_unicode_separators(self):
        suffix = "x" * (OUTPUT_LIMIT - 1)
        for label, control in (("NEL", chr(0x85)), ("LINE", chr(0x2028)), ("PARAGRAPH", chr(0x2029))):
            with self.subTest(control=label):
                failed = subprocess.CompletedProcess([], 5, stdout="", stderr="pre" + control + suffix)
                sink = BytesIO()
                with TextIOWrapper(sink, encoding="utf-8", errors="strict") as errors:
                    with redirect_stderr(errors):
                        status = run_checks(ROOT, runner=lambda *args, **kwargs: failed)
                    errors.flush()
                    rendered = sink.getvalue().decode("utf-8")
                self.assertEqual(status, 5)
                self.assertTrue(rendered.endswith(
                    f"  stderr:\n[... 3 earlier characters omitted ...]\n{control}{suffix}\n"))

    def test_captured_output_trims_trailing_separators_before_truncation(self):
        for separator in ("\n", "\x85", "\u2028", "\u2029"):
            tail = "x" * (OUTPUT_LIMIT - 4) + separator + "END"
            for prefix in ("", "pre"):
                with self.subTest(separator=ord(separator), prefix=prefix):
                    content = prefix + tail + separator + " \t\r\n"
                    failed = subprocess.CompletedProcess([], 5, stdout=content, stderr=content)
                    runner, errors = mock.Mock(return_value=failed), StringIO()
                    with redirect_stderr(errors):
                        status = run_checks(ROOT, runner=runner)
                    self.assertEqual(status, 5)
                    runner.assert_called_once()
                    marker = "[... 3 earlier characters omitted ...]\n" if prefix else ""
                    self.assertEqual(errors.getvalue(), (
                        "FAIL: task card JSON\n"
                        f"  command: {shlex.join(checks()[0][1])}\n"
                        "  exit code: 5\n"
                        f"  stdout:\n{marker}{tail}\n"
                        f"  stderr:\n{marker}{tail}\n"
                    ))

    def test_trailing_whitespace_trim_stops_at_nul_and_esc(self):
        for control in ("\x00", "\x1b"):
            tail = "x" * (OUTPUT_LIMIT - 2) + " " + control
            for prefix in ("", "pre"):
                with self.subTest(control=ord(control), prefix=prefix):
                    content = prefix + tail + " \t\r\n\x85\u2028\u2029"
                    failed = subprocess.CompletedProcess([], 5, stdout=content, stderr=content)
                    runner, output, errors = mock.Mock(return_value=failed), StringIO(), StringIO()
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = run_checks(ROOT, runner=runner)
                    self.assertEqual(status, 5)
                    runner.assert_called_once()
                    self.assertEqual(output.getvalue(), "")
                    marker = "[... 3 earlier characters omitted ...]\n" if prefix else ""
                    self.assertEqual(errors.getvalue(), (
                        "FAIL: task card JSON\n"
                        f"  command: {shlex.join(checks()[0][1])}\n"
                        "  exit code: 5\n"
                        f"  stdout:\n{marker}{tail}\n"
                        f"  stderr:\n{marker}{tail}\n"
                    ))

    def test_empty_failure_output_keeps_label_without_empty_sections(self):
        failed = subprocess.CompletedProcess([], 2, stdout="", stderr="")
        errors = StringIO()
        with redirect_stderr(errors):
            status = run_checks(ROOT, runner=lambda *args, **kwargs: failed)
        message = errors.getvalue()
        self.assertEqual(status, 2)
        self.assertIn("FAIL: task card JSON", message)
        self.assertNotIn("stdout:", message)
        self.assertNotIn("stderr:", message)

    def test_whitespace_only_failure_streams_are_omitted(self):
        for whitespace in (" \t\r\n\v\f\x85\u2028\u2029\u00a0\u202f", " \u2028" * OUTPUT_LIMIT):
            cases = (
                (whitespace, whitespace, ""),
                (whitespace, "details", "  stderr:\ndetails\n"),
                ("details", whitespace, "  stdout:\ndetails\n"),
                (whitespace, "\u200b", "  stderr:\n\u200b\n"),
            )
            for index, (stdout, stderr, expected_sections) in enumerate(cases):
                with self.subTest(whitespace_length=len(whitespace), case=index):
                    failed = subprocess.CompletedProcess([], 5, stdout=stdout, stderr=stderr)
                    runner, output, errors = mock.Mock(return_value=failed), StringIO(), StringIO()
                    with redirect_stdout(output), redirect_stderr(errors):
                        status = run_checks(ROOT, runner=runner)
                    self.assertEqual(status, 5)
                    runner.assert_called_once()
                    self.assertEqual(output.getvalue(), "")
                    self.assertEqual(errors.getvalue(), (
                        "FAIL: task card JSON\n"
                        f"  command: {shlex.join(checks()[0][1])}\n"
                        "  exit code: 5\n" + expected_sections
                    ))

    def test_output_exactly_at_limit_is_not_truncated(self):
        content = "🙂" * OUTPUT_LIMIT
        failed = subprocess.CompletedProcess([], 1, stdout=content, stderr="")

        class ShortWriter:
            def __init__(self):
                self.parts = []

            def write(self, text):
                part = text[:1]
                self.parts.append(part)
                return len(part)

        errors = ShortWriter()
        with redirect_stderr(errors):
            run_checks(ROOT, runner=lambda *args, **kwargs: failed)
        message = "".join(errors.parts)
        self.assertNotIn("characters omitted", message)
        self.assertEqual(message.count("🙂"), OUTPUT_LIMIT)

    def test_unicode_output_truncation_counts_characters_and_keeps_tail(self):
        content = "🙂" * (OUTPUT_LIMIT + 2) + "尾🙂"
        failed = subprocess.CompletedProcess([], 1, stdout=content, stderr="")

        class ShortWriter:
            def __init__(self):
                self.parts = []

            def write(self, text):
                part = text[:1]
                self.parts.append(part)
                return len(part)

        errors = ShortWriter()
        with redirect_stderr(errors):
            run_checks(ROOT, runner=lambda *args, **kwargs: failed)
        message = "".join(errors.parts)
        self.assertIn("4 earlier characters omitted", message)
        self.assertIn(
            f"[... 4 earlier characters omitted ...]\n{content[-OUTPUT_LIMIT:]}", message)
        self.assertTrue(message.rstrip().endswith("尾🙂"))
        self.assertEqual(message.count("🙂"), OUTPUT_LIMIT - 1)
        self.assertFalse(any(0xD800 <= ord(char) <= 0xDFFF for char in message))


if __name__ == "__main__":
    unittest.main()
