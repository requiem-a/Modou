from copy import deepcopy
import json
from pathlib import Path
import tempfile
import os
import unittest
from unittest.mock import patch

from agentspec import BUILTIN_DOMAINS, init_project, load_sessions_store, validate_sessions_store


class SessionsStoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        init_project(self.root)
        self.path = self.root / ".agent/sessions.json"

    def store(self):
        record = {"parent": None, "goal": "实现闭环", "dir": ".",
                  "registered_at": "2026-12-16T10:00:00Z", "spec_hash": "a" * 64}
        return {"sessions": {"二级-开发-01": {**record, "parent": "一级-开发"},
                             "一级-开发": {**record, "parent": "主会话"}, "主会话": record}}

    def test_empty_and_complete_hierarchy_load_without_mutation_or_writes(self):
        self.assertEqual(load_sessions_store(self.root), {"sessions": {}})
        store = self.store()
        before = deepcopy(store)
        self.assertIsNone(validate_sessions_store(store, set(BUILTIN_DOMAINS)))
        self.assertEqual(store, before)
        self.path.write_text(json.dumps(store))
        content = self.path.read_bytes()
        self.assertEqual(load_sessions_store(self.root), store)
        self.assertEqual(self.path.read_bytes(), content)

    def test_in_place_sessions_change_before_open_with_restored_mtime_is_rejected(self):
        original = json.dumps(self.store(), ensure_ascii=False)
        changed = original.replace("实现闭环", "自动交付")
        self.assertEqual(len(original), len(changed))
        self.path.write_text(original, encoding="utf-8")
        before = self.path.stat()
        real_open = os.open

        def intercepted(name, flags, *args, **kwargs):
            if name == "sessions.json":
                self.path.write_text(changed, encoding="utf-8")
                os.utime(self.path, ns=(before.st_atime_ns, before.st_mtime_ns))
                current = self.path.stat()
                self.assertEqual(current.st_ino, before.st_ino)
                self.assertEqual(current.st_mtime_ns, before.st_mtime_ns)
            return real_open(name, flags, *args, **kwargs)

        with patch("agentspec.os.open", side_effect=intercepted) as mocked:
            with patch("agentspec.os.supports_dir_fd", {mocked}):
                with self.assertRaisesRegex(ValueError, "config changed during loading"):
                    load_sessions_store(self.root)
        self.assertEqual(self.path.read_text(encoding="utf-8"), changed)

    def test_invalid_shapes_and_record_fields_rejected_without_mutation(self):
        invalid = [None, [], {}, {"sessions": []}, {"sessions": {}, "extra": True}]
        for field in ("parent", "goal", "dir", "registered_at", "spec_hash"):
            store = self.store()
            del store["sessions"]["主会话"][field]
            invalid.append(store)
        for field in ("goal", "dir", "registered_at", "spec_hash"):
            for value in (None, False, 1, [], {}, "", " "):
                store = self.store()
                store["sessions"]["主会话"][field] = value
                invalid.append(store)
        for store in invalid:
            with self.subTest(store=store):
                before = deepcopy(store)
                with self.assertRaises(ValueError):
                    validate_sessions_store(store, set(BUILTIN_DOMAINS))
                self.assertEqual(store, before)

    def test_bad_names_missing_parents_and_wrong_parent_levels_rejected(self):
        for name, parent in (("主会话", "一级-开发"), ("一级-开发", None),
                             ("一级-开发", "二级-开发-01"), ("二级-开发-01", "主会话"),
                             ("二级-开发-01", "一级-测试"), ("二级-开发-01", [])):
            with self.subTest(name=name, parent=parent):
                store = self.store()
                store["sessions"][name]["parent"] = parent
                with self.assertRaises(ValueError):
                    validate_sessions_store(store, set(BUILTIN_DOMAINS))
        for name in ("bad", "一级-未知", "二级-开发-1"):
            store = self.store()
            store["sessions"][name] = store["sessions"].pop("二级-开发-01")
            with self.assertRaises(ValueError):
                validate_sessions_store(store, set(BUILTIN_DOMAINS))

    def test_corrupt_duplicate_and_missing_store_are_not_rewritten(self):
        for raw in ('{broken', '{"sessions":{},"sessions":{}}', '{"sessions":[]}'):
            self.path.write_text(raw)
            with self.assertRaises(ValueError):
                load_sessions_store(self.root)
            self.assertEqual(self.path.read_text(), raw)
        self.path.rename(self.root / ".agent/sessions-backup.json")
        with self.assertRaisesRegex(ValueError, "missing"):
            load_sessions_store(self.root)
        self.assertFalse(self.path.exists())
        self.path.symlink_to(self.root / ".agent/sessions-backup.json")
        with self.assertRaisesRegex(ValueError, "regular file"):
            load_sessions_store(self.root)

    def test_timestamp_offsets_precision_and_sha256_digest_are_valid(self):
        for timestamp in ("2026-12-16T10:00:00Z", "2026-12-16T10:00:00.123456+00:00",
                          "2024-02-29T23:59:59.1-05:00", "2026-12-16T10:00:00+08:00"):
            with self.subTest(timestamp=timestamp):
                store = self.store()
                store["sessions"]["主会话"].update(
                    registered_at=timestamp, spec_hash="0123456789abcdef" * 4)
                before = deepcopy(store)
                self.assertIsNone(validate_sessions_store(store, set(BUILTIN_DOMAINS)))
                self.assertEqual(store, before)

    def test_invalid_metadata_rejected_without_mutating_or_rewriting_store(self):
        invalid = {"registered_at": ("yesterday", "2026-12-16", "2026-12-16T10:00:00",
                   "2026-12-16 10:00:00Z", "2025-02-29T10:00:00Z", "2026-12-16T24:00:00Z",
                   "2026-12-16T10:00:60Z", "2026-12-16T10:00:00+24:00",
                   "2026-12-16T10:00:00.1234567Z", "2026-12-16T10:00:00Z\n"),
                   "spec_hash": ("a" * 63, "a" * 65, "g" * 64, "A" * 64, "０" * 64,
                                 "a" * 64 + "\n")}
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    store = self.store()
                    store["sessions"]["主会话"][field] = value
                    before = deepcopy(store)
                    with self.assertRaisesRegex(ValueError, field):
                        validate_sessions_store(store, set(BUILTIN_DOMAINS))
                    self.assertEqual(store, before)
                    self.path.write_text(json.dumps(store))
                    content = self.path.read_bytes()
                    with self.assertRaisesRegex(ValueError, field):
                        load_sessions_store(self.root)
                    self.assertEqual(self.path.read_bytes(), content)
