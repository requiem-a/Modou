import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from healthcheck import check_workspace


_PROJECT = Path(__file__).resolve().parents[1]


def _run_cli(arguments, *, cwd=_PROJECT, env=None, encoding="utf-8"):
    return subprocess.run(
        [sys.executable, str(_PROJECT / "healthcheck.py"), *arguments],
        cwd=cwd, env=env, capture_output=True, encoding=encoding, timeout=10,
    )


class HealthcheckTests(unittest.TestCase):
    def test_required_paths_accepts_one_shot_iterable(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "ready").write_text("ok", encoding="utf-8")
            required = (name for name in ("ready", "missing"))
            result = check_workspace(tmp, required)
            self.assertFalse(result["ok"])
            self.assertEqual(result["missing"], [str(Path(tmp, "missing"))])
            self.assertEqual(result["error"], None)

    def test_required_paths_accept_pathlike_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "marker").write_text("ok", encoding="utf-8")
            result = check_workspace(tmp, [Path("marker")])
            self.assertTrue(result["ok"])
            self.assertEqual(result["missing"], [])

    def test_writable_workspace_and_required_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "marker").write_text("ok", encoding="utf-8")
            result = check_workspace(tmp, ["marker"])
            self.assertTrue(result["ok"])
            self.assertEqual(result["missing"], [])

    def test_missing_required_path_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(tmp, ["missing"])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], None)
            self.assertEqual(len(result["missing"]), 1)

    def test_invalid_roots_skip_write_probe_and_required_iteration(self):
        from unittest.mock import MagicMock

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            path = Path(tmp, "file")
            path.write_text("x", encoding="utf-8")
            for root, error in (
                (path, "root_not_directory"),
                (Path(tmp, "missing-root"), "root_not_directory"),
                (None, "invalid_root"),
            ):
                with self.subTest(root=root):
                    required = MagicMock()
                    required.__iter__.side_effect = AssertionError("unexpected path iteration")
                    with patch("healthcheck.tempfile.NamedTemporaryFile",
                               side_effect=AssertionError("unexpected write probe")) as probe:
                        result = check_workspace(root, required)
                    probe.assert_not_called()
                    required.__iter__.assert_not_called()
                    self.assertEqual(result, {
                        "ok": False, "root": str(root), "writable": False,
                        "missing": [], "error": error,
                    })

    def test_cli_reports_json_and_exit_code(self):
        import contextlib
        import io
        from healthcheck import main

        import json

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([tmp, "--require", "missing"]), 1)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(len(payload["missing"]), 1)

    def test_cli_json_matches_structured_workspace_snapshot(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            Path(tmp, "present").write_text("ok", encoding="utf-8")
            required = ["present", "missing"]
            expected = check_workspace(tmp, required)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([tmp, "--require", "present",
                                       "--require", "missing"]), 1)
        self.assertEqual(json.loads(out.getvalue()), expected)

    def test_cli_script_entrypoint_reports_json_and_process_exit_status(self):
        import json

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            marker = Path(tmp, "ready")
            marker.write_text("ok", encoding="utf-8")
            unicode_root = Path(tmp, "工作区-é")
            unicode_root.mkdir()
            unicode_marker = "就绪-ß"
            (unicode_root / unicode_marker).write_text("ok", encoding="utf-8")
            escaped_root = Path(tmp, 'workspace\n"quoted"')
            escaped_root.mkdir()
            escaped_marker = 'ready\n"marker"'
            (escaped_root / escaped_marker).write_text("ok", encoding="utf-8")
            cases = (
                (tmp, ["ready"], 0, None),
                (tmp, ["ready", "missing"], 1, None),
                (str(Path(tmp, "missing-root")), [], 1, "root_not_directory"),
                (tmp, [str(marker)], 1, "invalid_required_path"),
                (str(unicode_root), [unicode_marker], 0, None),
                (str(unicode_root), [unicode_marker, "缺失-文件"], 1, None),
                (str(escaped_root), [escaped_marker], 0, None),
                (str(escaped_root), [escaped_marker, 'missing\n"marker"'], 1, None),
            )
            for root, required, exit_code, error in cases:
                with self.subTest(root=root, required=required):
                    command = [root]
                    for item in required:
                        command.extend(["--require", item])
                    completed = _run_cli(command)
                    self.assertEqual(completed.returncode, exit_code, completed.stderr)
                    self.assertEqual(completed.stderr, "")
                    self.assertEqual(completed.stdout.count("\n"), 1)
                    self.assertTrue(completed.stdout.endswith("\n"))
                    payload = json.loads(completed.stdout)
                    self.assertEqual(payload, check_workspace(root, required))
                    self.assertEqual(payload["root"], root)
                    self.assertEqual(payload["ok"], exit_code == 0)
                    self.assertEqual(payload["error"], error)

    def test_cli_distinguishes_literal_backslash_n_from_newline_paths(self):
        import json

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            for root_name, present, absent in (
                ("workspace\nroot", "ready\nmarker", r"ready\nmarker"),
                (r"workspace\nroot", r"ready\nmarker", "ready\nmarker"),
            ):
                root = Path(tmp, root_name)
                root.mkdir()
                (root / present).write_text("ok", encoding="utf-8")
                for required, missing, exit_code in (
                    ([present], [], 0),
                    ([present, absent], [str(root / absent)], 1),
                ):
                    with self.subTest(root=root_name, required=required):
                        arguments = [str(root)]
                        for item in required:
                            arguments.extend(["--require", item])
                        completed = _run_cli(arguments)
                        self.assertEqual(completed.returncode, exit_code, completed.stderr)
                        self.assertEqual(completed.stderr, "")
                        self.assertEqual(completed.stdout.count("\n"), 1)
                        self.assertTrue(completed.stdout.endswith("\n"))
                        self.assertEqual(json.loads(completed.stdout), {
                            "ok": exit_code == 0, "root": str(root), "writable": True,
                            "missing": missing, "error": None,
                        })

    def test_cli_argument_errors_use_stderr_and_exit_two(self):
        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            for arguments, diagnostic in (
                (["--require"], "argument --require: expected one argument"),
                (["--unknown-option"], "unrecognized arguments: --unknown-option"),
            ):
                with self.subTest(arguments=arguments):
                    completed = _run_cli([tmp] + arguments)
                    self.assertEqual(completed.returncode, 2)
                    self.assertEqual(completed.stdout, "")
                    self.assertIn("usage:", completed.stderr)
                    self.assertIn(diagnostic, completed.stderr)
                    self.assertNotIn("Traceback", completed.stderr)

    def test_cli_help_and_argument_errors_skip_workspace_check(self):
        import contextlib
        import io
        from healthcheck import main

        for arguments, exit_code in (
            (["--help"], 0),
            (["--require"], 2),
            (["--unknown-option"], 2),
        ):
            with (
                self.subTest(arguments=arguments),
                patch("healthcheck.check_workspace") as checked,
                patch("healthcheck.tempfile.NamedTemporaryFile") as probe,
                contextlib.redirect_stdout(io.StringIO()) as stdout,
                contextlib.redirect_stderr(io.StringIO()) as stderr,
            ):
                with self.assertRaises(SystemExit) as exited:
                    main(arguments)
                self.assertEqual(exited.exception.code, exit_code)
                checked.assert_not_called()
                probe.assert_not_called()
                if exit_code == 0:
                    self.assertIn("usage:", stdout.getvalue())
                    self.assertEqual(stderr.getvalue(), "")
                else:
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertIn("usage:", stderr.getvalue())

    def test_cli_require_equals_accepts_option_like_filenames(self):
        import json

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            for name in ("-ready", "--help"):
                Path(tmp, name).write_text("ok", encoding="utf-8")
            for required, missing, exit_code in (
                (["-ready"], [], 0),
                (["--help"], [], 0),
                (["-ready", "--help", "-missing"], ["-missing"], 1),
            ):
                with self.subTest(required=required):
                    completed = _run_cli([tmp] + [f"--require={name}" for name in required])
                    self.assertEqual(completed.returncode, exit_code, completed.stderr)
                    self.assertEqual(completed.stderr, "")
                    self.assertEqual(json.loads(completed.stdout), {
                        "ok": exit_code == 0, "root": tmp, "writable": True,
                        "missing": [str(Path(tmp, name)) for name in missing],
                        "error": None,
                    })

    def test_cli_separator_accepts_option_like_workspace_roots(self):
        import json

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            for root in ("-workspace", "--help"):
                workspace = Path(tmp, root)
                workspace.mkdir()
                (workspace / "ready").write_text("ok", encoding="utf-8")
                for required, exit_code in (("ready", 0), ("missing", 1)):
                    with self.subTest(root=root, required=required):
                        completed = _run_cli(["--require", required, "--", root], cwd=tmp)
                        self.assertEqual(completed.returncode, exit_code, completed.stderr)
                        self.assertEqual(completed.stderr, "")
                        self.assertEqual(json.loads(completed.stdout), {
                            "ok": exit_code == 0, "root": root, "writable": True,
                            "missing": [str(Path(root, required))] if exit_code else [],
                            "error": None,
                        })

    def test_cli_relative_paths_follow_subprocess_working_directory(self):
        import json

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            launcher = Path(tmp, "launcher")
            launcher.mkdir()
            state = Path(tmp, "workspace", "state")
            state.mkdir(parents=True)
            (state / "ready").write_text("ok", encoding="utf-8")
            (launcher / "only-in-launcher").write_text("decoy", encoding="utf-8")
            for root, required, exit_code, missing in (
                ("../workspace", "state/ready", 0, []),
                ("../workspace", "only-in-launcher", 1,
                 ["../workspace/only-in-launcher"]),
                (".", "only-in-launcher", 0, []),
            ):
                with self.subTest(root=root, required=required):
                    completed = _run_cli([root, "--require", required], cwd=launcher)
                    self.assertEqual(completed.returncode, exit_code, completed.stderr)
                    self.assertEqual(completed.stderr, "")
                    self.assertEqual(json.loads(completed.stdout), {
                        "ok": exit_code == 0, "root": root, "writable": True,
                        "missing": missing, "error": None,
                    })

    def test_cli_non_utf8_stdout_preserves_unicode_paths_in_json(self):
        import json
        import os

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            root = Path(tmp, "工作区-é")
            root.mkdir()
            (root / "就绪-ß").write_text("ok", encoding="utf-8")
            for encoding in ("ascii", "latin-1"):
                for required, exit_code in ((["就绪-ß"], 0), (["就绪-ß", "缺失"], 1)):
                    with self.subTest(encoding=encoding, required=required):
                        command = [str(root)]
                        for item in required:
                            command.extend(["--require", item])
                        completed = _run_cli(
                            command, encoding=None,
                            env=dict(os.environ, PYTHONIOENCODING=f"{encoding}:strict"),
                        )
                        self.assertEqual(completed.stderr, b"")
                        self.assertEqual(completed.returncode, exit_code)
                        payload = json.loads(completed.stdout.decode(encoding))
                        self.assertEqual(payload, check_workspace(root, required))

    def test_cli_reports_invalid_required_path_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            Path(tmp, "marker").write_text("ok", encoding="utf-8")
            self.assertEqual(main([tmp, "--require", str(Path(tmp, "marker"))]), 1)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["error"], "invalid_required_path")

    def test_cli_reports_required_path_stat_error_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            with patch.object(Path, "exists", side_effect=PermissionError("denied")):
                self.assertEqual(main([tmp, "--require", "locked"]), 1)
            payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "invalid_required_path")
        self.assertEqual(payload["missing"], [str(Path(tmp, "locked"))])

    def test_cli_reports_nul_required_path_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([tmp, "--require", "bad\x00path"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "invalid_required_path")
        self.assertEqual(payload["missing"], ["bad\x00path"])

    def test_cli_reports_circular_required_symlink_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            loop = Path(tmp, "loop")
            try:
                loop.symlink_to(loop)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            self.assertEqual(main([tmp, "--require", "loop"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "invalid_required_path")
        self.assertEqual(payload["missing"], ["loop"])

    def test_cli_rejects_required_symlink_escaping_workspace(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            root = Path(tmp, "workspace")
            root.mkdir()
            external = Path(tmp, "outside-marker")
            external.write_text("ok", encoding="utf-8")
            try:
                (root / "link").symlink_to(external)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            self.assertEqual(main([str(root), "--require", "link"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "invalid_required_path")
        self.assertEqual(payload["missing"], ["link"])

    def test_cli_accepts_required_symlink_within_workspace(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp)
            (root / "marker").write_text("ok", encoding="utf-8")
            try:
                (root / "link").symlink_to("marker")
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(root), "--require", "link"]), 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["writable"])
        self.assertIsNone(payload["error"])
        self.assertEqual(payload["missing"], [])

    def test_cli_accepts_relative_symlink_to_nested_workspace_path(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp)
            nested = root / "nested"
            nested.mkdir()
            (nested / "marker").write_text("ok", encoding="utf-8")
            try:
                (root / "link").symlink_to("nested/marker")
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(root), "--require", "link"]), 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["writable"])
        self.assertIsNone(payload["error"])
        self.assertEqual(payload["missing"], [])

    def test_cli_accepts_required_symlink_to_workspace_directory(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp)
            (root / "nested").mkdir()
            try:
                (root / "link").symlink_to("nested", target_is_directory=True)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(root), "--require", "link"]), 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["writable"])
        self.assertIsNone(payload["error"])
        self.assertEqual(payload["missing"], [])

    def test_cli_reports_broken_workspace_symlink_as_missing(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp)
            try:
                (root / "link").symlink_to("missing-target")
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(root), "--require", "link"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["writable"])
        self.assertIsNone(payload["error"])
        self.assertEqual(payload["missing"], [str(root / "link")])

    def test_cli_preserves_order_of_broken_link_and_missing_paths(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp)
            try:
                (root / "broken").symlink_to("missing-target")
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(
                    main([str(root), "--require", "broken", "--require", "absent"]), 1
                )
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertIsNone(payload["error"])
        self.assertEqual(payload["missing"], [str(root / "broken"), str(root / "absent")])

    def test_cli_mixed_broken_and_valid_symlinks_reports_only_broken(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp)
            (root / "marker").write_text("ok", encoding="utf-8")
            try:
                (root / "broken").symlink_to("missing-target")
                (root / "valid").symlink_to("marker")
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(
                    main([str(root), "--require", "broken", "--require", "valid"]), 1
                )
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["writable"])
        self.assertIsNone(payload["error"])
        self.assertEqual(payload["missing"], [str(root / "broken")])

    def test_cli_reports_workspace_write_probe_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main, tempfile as healthcheck_tempfile

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            with patch.object(healthcheck_tempfile, "NamedTemporaryFile", side_effect=PermissionError("denied")):
                self.assertEqual(main([tmp]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["writable"])
        self.assertEqual(payload["error"], "root_not_writable")

    def test_cli_write_probe_failure_preserves_missing_paths(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            Path(tmp, "marker").write_text("ok", encoding="utf-8")
            with patch("healthcheck.tempfile.NamedTemporaryFile",
                       side_effect=PermissionError("denied")):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main([tmp, "--require", "z-missing",
                                           "--require", "marker",
                                           "--require", "a-missing",
                                           "--require", "z-missing"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["writable"])
        self.assertEqual(payload["error"], "root_not_writable")
        self.assertEqual(payload["missing"], [str(Path(tmp, "z-missing")),
                                              str(Path(tmp, "a-missing")),
                                              str(Path(tmp, "z-missing"))])

    def test_cli_write_failure_keeps_priority_over_repeated_invalid_paths(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            absolute_required = str(Path(tmp, "marker").resolve())
            with patch("healthcheck.tempfile.NamedTemporaryFile",
                       side_effect=PermissionError("denied")):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main([tmp, "--require", absolute_required,
                                           "--require", absolute_required]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["writable"])
        self.assertEqual(payload["error"], "root_not_writable")
        self.assertEqual(payload["missing"], [absolute_required, absolute_required])

    def test_cli_write_failure_escapes_nul_required_path_and_keeps_priority(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            with patch("healthcheck.tempfile.NamedTemporaryFile",
                       side_effect=PermissionError("denied")):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main([tmp, "--require", "bad\x00path"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["writable"])
        self.assertEqual(payload["error"], "root_not_writable")
        self.assertEqual(payload["missing"], ["bad\x00path"])

    def test_cli_write_failure_preserves_required_stat_error_diagnostic(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            with patch("healthcheck.tempfile.NamedTemporaryFile",
                       side_effect=PermissionError("write denied")):
                with patch.object(Path, "exists", side_effect=PermissionError("stat denied")):
                    with contextlib.redirect_stdout(io.StringIO()) as out:
                        self.assertEqual(main([tmp, "--require", "locked"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["writable"])
        self.assertEqual(payload["error"], "root_not_writable")
        self.assertEqual(payload["missing"], [str(Path(tmp, "locked"))])

    def test_write_probe_failure_still_reports_missing_required_paths(self):
        from healthcheck import tempfile as healthcheck_tempfile

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(healthcheck_tempfile, "NamedTemporaryFile", side_effect=PermissionError("denied")):
                result = check_workspace(tmp, ["missing"])
        self.assertFalse(result["ok"])
        self.assertFalse(result["writable"])
        self.assertEqual(result["error"], "root_not_writable")
        self.assertEqual(result["missing"], [str(Path(tmp, "missing"))])

    def test_write_failure_records_current_required_input_error_priority(self):
        # Characterize existing precedence; the combined-error contract is pending.
        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            for required, missing, error in (
                ([], [], "root_not_writable"),
                (None, [], "invalid_required_paths"),
                ([None], ["None"], "root_not_writable"),
            ):
                with self.subTest(required=required):
                    with patch("healthcheck.tempfile.NamedTemporaryFile",
                               side_effect=PermissionError("write denied")):
                        result = check_workspace(tmp, required)
                    self.assertEqual(result, {
                        "ok": False, "root": tmp, "writable": False,
                        "missing": missing, "error": error,
                    })

    def test_write_probe_retry_recovers_with_independent_diagnostics(self):
        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            Path(tmp, "ready").write_text("ok", encoding="utf-8")
            with patch("healthcheck.tempfile.NamedTemporaryFile",
                       side_effect=PermissionError("write denied")):
                failed = check_workspace(tmp, ["ready"])
            expected_failure = {
                "ok": False, "root": tmp, "writable": False,
                "missing": [], "error": "root_not_writable",
            }
            self.assertEqual(failed, expected_failure)
            recovered = check_workspace(tmp, ["ready"])
            expected_success = {
                "ok": True, "root": tmp, "writable": True,
                "missing": [], "error": None,
            }
            self.assertEqual(recovered, expected_success)
            self.assertEqual(failed, expected_failure)
            failed.update(ok=True, error="caller_modified")
            failed["missing"].append("caller_modified")
            self.assertEqual(recovered, expected_success)
            self.assertEqual(check_workspace(tmp, ["ready"]), expected_success)

    def test_write_probe_unexpected_errors_propagate(self):
        with tempfile.TemporaryDirectory(dir=".") as tmp:
            for error in (ValueError("invalid probe"), TypeError("invalid argument"),
                          RuntimeError("probe failed")):
                with self.subTest(error=type(error).__name__):
                    with patch("healthcheck.tempfile.NamedTemporaryFile", side_effect=error):
                        with self.assertRaises(type(error)) as raised:
                            check_workspace(tmp)
                    self.assertIs(raised.exception, error)

    def test_repeated_real_write_probes_leave_workspace_files_unchanged(self):
        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            root = Path(tmp)
            expected_files = {"ready": b"ok", ".modou-health-kept": b"existing data"}
            for name, content in expected_files.items():
                (root / name).write_bytes(content)
            for attempt in range(2):
                for required, missing in (("ready", []), ("missing", [str(root / "missing")])):
                    with self.subTest(attempt=attempt, required=required):
                        self.assertEqual(check_workspace(root, [required]), {
                            "ok": not missing, "root": str(root), "writable": True,
                            "missing": missing, "error": None,
                        })
                        self.assertEqual({
                            path.name: path.read_bytes() for path in root.iterdir()
                        }, expected_files)

    def test_required_path_generator_failure_preserves_exception_and_probe_cleanup(self):
        failure = RuntimeError("required path source failed")

        def required_paths():
            yield "ready"
            raise failure

        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            root = Path(tmp)
            expected_files = {"ready": b"ok", ".modou-health-kept": b"existing data"}
            for name, content in expected_files.items():
                (root / name).write_bytes(content)
            with patch("healthcheck.tempfile.NamedTemporaryFile",
                       wraps=tempfile.NamedTemporaryFile) as probe:
                with self.assertRaises(RuntimeError) as raised:
                    check_workspace(root, required_paths())
                probe.assert_called_once()
            self.assertIs(raised.exception, failure)
            self.assertEqual({
                path.name: path.read_bytes() for path in root.iterdir()
            }, expected_files)
            self.assertEqual(check_workspace(root, ["ready"]), {
                "ok": True, "root": str(root), "writable": True,
                "missing": [], "error": None,
            })
            self.assertEqual({
                path.name: path.read_bytes() for path in root.iterdir()
            }, expected_files)

    def test_write_probe_cleanup_oserror_is_structured(self):
        from unittest.mock import MagicMock

        from healthcheck import tempfile as healthcheck_tempfile

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            probe = MagicMock()
            probe.__enter__.return_value = probe
            probe.__exit__.side_effect = PermissionError("cleanup denied")
            with patch.object(healthcheck_tempfile, "NamedTemporaryFile", return_value=probe):
                result = check_workspace(tmp)
        self.assertFalse(result["ok"])
        self.assertFalse(result["writable"])
        self.assertEqual(result["error"], "root_not_writable")

    def test_write_probe_cleanup_unexpected_error_propagates(self):
        from unittest.mock import MagicMock

        from healthcheck import tempfile as healthcheck_tempfile

        with tempfile.TemporaryDirectory(dir=".") as tmp:
            probe = MagicMock()
            probe.__enter__.return_value = probe
            error = ValueError("invalid cleanup")
            probe.__exit__.side_effect = error
            with patch.object(healthcheck_tempfile, "NamedTemporaryFile", return_value=probe):
                with self.assertRaises(ValueError) as raised:
                    check_workspace(tmp)
        self.assertIs(raised.exception, error)

    def test_cli_reports_root_resolve_error_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            with patch.object(Path, "resolve", side_effect=PermissionError("denied")):
                self.assertEqual(main([tmp]), 1)
            payload = json.loads(out.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["error"], "root_not_directory")

    def test_cli_reports_nul_root_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["bad\x00root"]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "root_not_directory")
        self.assertEqual(payload["root"], "bad\x00root")

    def test_cli_reports_invalid_root_type_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([None]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "invalid_root")

    def test_cli_reports_file_root_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp:
            root_file = Path(tmp, "not-a-directory")
            root_file.write_text("x", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(root_file)]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["writable"])
        self.assertEqual(payload["error"], "root_not_directory")
        self.assertEqual(payload["root"], str(root_file))

    def test_cli_reports_missing_root_as_json_failure(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp:
            missing_root = Path(tmp, "does-not-exist")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main([str(missing_root)]), 1)
        payload = json.loads(out.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["writable"])
        self.assertEqual(payload["error"], "root_not_directory")
        self.assertEqual(payload["root"], str(missing_root))

    def test_cli_defaults_to_current_workspace(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([]), 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["root"], ".")

    def test_cli_repeated_require_preserves_missing_order_and_duplicates(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "marker").write_text("ok", encoding="utf-8")
            cases = [
                (["marker", "marker"], [], 0),
                (["z-missing", "marker", "a-missing", "z-missing"],
                 ["z-missing", "a-missing", "z-missing"], 1),
            ]
            for required, missing, exit_code in cases:
                with self.subTest(required=required), contextlib.redirect_stdout(io.StringIO()) as out:
                    argv = [tmp]
                    for item in required:
                        argv.extend(["--require", item])
                    self.assertEqual(main(argv), exit_code)
                payload = json.loads(out.getvalue())
                self.assertEqual(payload["missing"], [str(Path(tmp, item)) for item in missing])
                self.assertEqual(payload["ok"], exit_code == 0)
                self.assertIsNone(payload["error"])

    def test_cli_accepts_empty_required_path_as_workspace_root(self):
        import contextlib
        import io
        import json
        from healthcheck import main

        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([tmp, "--require", ""]), 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["missing"], [])
        self.assertIsNone(payload["error"])

    def test_required_nested_path_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            nested = Path(tmp, "state", "head")
            nested.parent.mkdir()
            nested.write_text("hash", encoding="utf-8")
            result = check_workspace(tmp, ["state/head"])
            self.assertTrue(result["ok"])

    def test_missing_root_reports_structured_error(self):
        result = check_workspace("/definitely/missing/modou-root")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "root_not_directory")
        self.assertFalse(result["writable"])

    def test_duplicate_required_paths_are_reported_once_each(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(tmp, ["missing", "missing"])
            self.assertEqual(len(result["missing"]), 2)

    def test_required_directory_counts_as_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "state").mkdir()
            result = check_workspace(tmp, ["state"])
            self.assertTrue(result["ok"])

    def test_invalid_root_type_reports_structured_error(self):
        result = check_workspace(None)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "invalid_root")

    def test_pathlike_root_is_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(Path(tmp))
            self.assertTrue(result["ok"])

    def test_root_string_is_preserved_in_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(tmp)
            self.assertEqual(result["root"], tmp)

    def test_empty_required_paths_are_healthy(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(tmp, [])
            self.assertTrue(result["ok"])
            self.assertEqual(result["missing"], [])

    def test_required_path_type_error_is_structured(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(tmp, [None])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_path")
            self.assertEqual(len(result["missing"]), 1)

    def test_absolute_required_path_is_rejected_even_inside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp, "marker")
            marker.write_text("ok", encoding="utf-8")
            result = check_workspace(tmp, [str(marker)])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_path")

    def test_parent_traversal_required_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "workspace")
            root.mkdir()
            Path(tmp, "outside-marker").write_text("ok", encoding="utf-8")
            result = check_workspace(root, ["../outside-marker"])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_path")

    def test_symlink_to_outside_required_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "workspace")
            root.mkdir()
            external = Path(tmp, "external-marker")
            external.write_text("ok", encoding="utf-8")
            link = root / "marker"
            try:
                link.symlink_to(external)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            result = check_workspace(root, ["marker"])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_path")

    def test_circular_required_path_symlink_returns_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            loop = root / "loop"
            try:
                loop.symlink_to(loop)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlink unavailable: {exc}")
            result = check_workspace(root, ["loop"])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_path")

    def test_required_path_stat_oserror_returns_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(Path, "exists", side_effect=PermissionError("denied")):
                result = check_workspace(tmp, ["locked"])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_path")
            self.assertEqual(len(result["missing"]), 1)

    def test_root_stat_oserror_returns_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(Path, "is_dir", side_effect=PermissionError("denied")):
                result = check_workspace(tmp)
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "root_not_directory")
            self.assertFalse(result["writable"])

    def test_nul_required_path_returns_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(tmp, ["bad\x00path"])
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_path")
            self.assertEqual(result["missing"], ["bad\x00path"])

    def test_nul_root_path_returns_structured_error(self):
        result = check_workspace("bad\x00root")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "root_not_directory")
        self.assertFalse(result["writable"])

    def test_root_stat_valueerror_returns_structured_error(self):
        with patch.object(Path, "is_dir", side_effect=ValueError("embedded null byte")):
            result = check_workspace("bad\x00root")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "root_not_directory")
        self.assertFalse(result["writable"])

    def test_root_resolve_oserror_returns_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(Path, "resolve", side_effect=PermissionError("denied")):
                result = check_workspace(tmp)
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "root_not_directory")

    def test_bare_string_required_paths_records_current_character_iteration(self):
        # Record existing behavior pending the required-path container decision.
        with tempfile.TemporaryDirectory(dir=_PROJECT) as tmp:
            whole = Path(tmp, "whole")
            characters = Path(tmp, "characters")
            whole.mkdir()
            characters.mkdir()
            (whole / "ab").write_text("ok", encoding="utf-8")
            for name in ("a", "b"):
                (characters / name).write_text("ok", encoding="utf-8")
            for root, required, missing in (
                (whole, ["ab"], []),
                (whole, "ab", ["a", "b"]),
                (characters, ["ab"], ["ab"]),
                (characters, "ab", []),
            ):
                with self.subTest(root=root.name, required=required):
                    self.assertEqual(check_workspace(root, required), {
                        "ok": not missing, "root": str(root), "writable": True,
                        "missing": [str(root / name) for name in missing], "error": None,
                    })

    def test_required_paths_container_type_is_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = check_workspace(tmp, None)
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], "invalid_required_paths")

    def test_required_paths_generator_is_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "marker").write_text("ok", encoding="utf-8")
            result = check_workspace(tmp, (item for item in ["marker"]))
            self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()
