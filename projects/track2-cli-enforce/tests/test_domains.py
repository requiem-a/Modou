from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agentspec import BUILTIN_DOMAINS, init_project, load_domains, validate_domains_store, validate_session_domain


class DomainTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)
        self.path = self.root / ".agent/domains.json"

    def test_registered_domains_merge_without_removing_builtins_or_writing(self):
        store = {"domains": ["数据", "开发", "数据"]}
        before = deepcopy(store)
        self.assertIsNone(validate_domains_store(store))
        self.assertEqual(store, before)
        self.path.write_text(json.dumps(store))
        content = self.path.read_bytes()
        self.assertEqual(load_domains(self.root), set(BUILTIN_DOMAINS) | {"数据"})
        self.assertEqual(self.path.read_bytes(), content)

    def test_in_place_registry_change_before_open_with_restored_mtime_is_rejected(self):
        original = '{"domains":["未知"]}'
        changed = '{"domains":["开发"]}'
        self.path.write_text(original, encoding="utf-8")
        before = self.path.stat()
        self.assertEqual(len(original), len(changed))
        real_open = os.open

        def intercepted(name, flags, *args, **kwargs):
            if name == "domains.json":
                self.path.write_text(changed, encoding="utf-8")
                os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))
                current = self.path.stat()
                self.assertEqual(current.st_ino, before.st_ino)
                self.assertEqual(current.st_mtime_ns, before.st_mtime_ns)
            return real_open(name, flags, *args, **kwargs)

        with patch("agentspec.os.open", side_effect=intercepted) as mocked:
            with patch("agentspec.os.supports_dir_fd", {mocked}), \
                    patch("agentspec.os.fdopen") as reader:
                with self.assertRaisesRegex(ValueError, "invalid domain store"):
                    load_domains(self.root)
                reader.assert_not_called()
        self.assertEqual(self.path.read_text(encoding="utf-8"), changed)

    def test_session_domain_checks_builtin_and_registered_names(self):
        domains = set(BUILTIN_DOMAINS) | {"数据"}
        for name in ("主会话", "一级-开发", "二级-数据-01"):
            self.assertIsNone(validate_session_domain(name, domains))
        for name in ("一级-未知", "二级-未知-01", "一级-开发\n", "二级-数据-1", None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_session_domain(name, domains)

    def test_missing_registry_uses_builtins_without_creating_file(self):
        self.path.rename(self.root / ".agent/domains-backup.json")
        self.assertEqual(load_domains(self.root), set(BUILTIN_DOMAINS))
        self.assertFalse(self.path.exists())

    def test_invalid_registry_shape_or_names_rejected_without_mutation(self):
        invalid = (None, [], {}, {"domains": [], "extra": True},
                   {"domains": "数据"}, *({"domains": [value]} for value in
                   (None, False, 1, [], {}, "", "数据 分析", "数据-分析", "数据\n")))
        for store in invalid:
            with self.subTest(store=store):
                before = deepcopy(store)
                with self.assertRaises(ValueError):
                    validate_domains_store(store)
                self.assertEqual(store, before)
                self.path.write_text(json.dumps(store))
                content = self.path.read_bytes()
                with self.assertRaises(ValueError):
                    load_domains(self.root)
                self.assertEqual(self.path.read_bytes(), content)

    def test_corrupt_duplicate_key_and_symlink_registry_rejected(self):
        for raw in ('{broken', '{"domains":[],"domains":["数据"]}'):
            self.path.write_text(raw)
            with self.assertRaisesRegex(ValueError, "invalid domain store"):
                load_domains(self.root)
            self.assertEqual(self.path.read_text(), raw)
        backup = self.root / ".agent/domains-backup.json"
        self.path.rename(backup)
        self.path.symlink_to(backup)
        with self.assertRaisesRegex(ValueError, "regular file"):
            load_domains(self.root)


class DomainCliTests(unittest.TestCase):
    setUp = DomainTests.setUp

    def cli(self, *args):
        cli = Path(__file__).resolve().parents[1] / "agentspec.py"
        return subprocess.run([sys.executable, "-B", str(cli), *args], cwd=self.root,
                              text=True, capture_output=True, timeout=10, check=False)

    def create(self, domain, task_id="G-0001"):
        return self.cli("task", "create", task_id, "目标", "--level", "0",
                        "--owner", "主会话", "--domain", domain,
                        "--auth", json.dumps({"mode": "off", "rule_id": "explicit",
                                              "approved_by": "青木"}),
                        "--acceptance-predicate", json.dumps({"cmd": "test"}))

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def assert_rejected_without_writes(self, call, message):
        before = self.snapshot()
        result = call()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.snapshot(), before)

    def test_builtin_domains_create_and_check_without_registration(self):
        for index, domain in enumerate(BUILTIN_DOMAINS, 1):
            result = self.create(domain, "G-%04d" % index)
            self.assertEqual(result.returncode, 0, result.stderr)
        result = self.cli("task", "check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("6 cards", result.stdout)

    def test_extended_domain_requires_registration_and_check_detects_removal(self):
        self.assert_rejected_without_writes(lambda: self.create("数据"), "unregistered task domain")
        self.path.write_text('{"domains":["数据"]}')
        result = self.create("数据")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.cli("task", "check").returncode, 0)
        self.path.write_text('{"domains":[]}')
        self.assert_rejected_without_writes(lambda: self.cli("task", "check"),
                                           "unregistered task domain")

    def test_invalid_registry_denies_builtin_create_and_empty_task_check(self):
        self.path.write_text('{"domains":null}')
        self.assert_rejected_without_writes(lambda: self.create("开发"), "domains must be")
        self.assert_rejected_without_writes(lambda: self.cli("task", "check"), "domains must be")

    def test_owner_domain_registration_required_and_rechecked_on_transition(self):
        self.assertEqual(self.create("开发").returncode, 0)
        args = ("task", "create", "T-0001", "任务", "--level", "1", "--domain", "开发",
                "--parent", "G-0001", "--owner", "一级-数据", "--auth",
                json.dumps({"mode": "off", "rule_id": "explicit", "approved_by": "青木"}),
                "--acceptance-predicate", json.dumps({"cmd": "test"}))
        self.assert_rejected_without_writes(lambda: self.cli(*args), "unregistered session domain")
        self.path.write_text('{"domains":["数据"]}')
        result = self.cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        for action in ("claim", "start"):
            result = self.cli("task", action, "T-0001", "--session", "一级-数据")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.path.write_text('{"domains":[]}')
        self.assert_rejected_without_writes(lambda: self.cli("task", "check"),
                                           "unregistered session domain")
        self.assert_rejected_without_writes(
            lambda: self.cli("task", "review", "T-0001", "--session", "一级-数据"),
            "unregistered session domain")
        self.path.write_text('{"domains":["数据"]}')
        self.assertEqual(self.cli("task", "check").returncode, 0)
        self.assertEqual(self.cli("task", "review", "T-0001", "--session", "一级-数据").returncode, 0)

    def test_unregistered_calling_session_rejected_without_writes(self):
        self.assertEqual(self.create("开发").returncode, 0)
        for name in ("一级-未知", "二级-未知-01"):
            self.assert_rejected_without_writes(
                lambda: self.cli("task", "claim", "G-0001", "--session", name),
                "unregistered session domain")
