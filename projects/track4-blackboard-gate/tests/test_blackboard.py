import json
import multiprocessing
import sys
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from blackboard import (BlackboardError, GENESIS, append_event,
                        canonical_event_hash, query_events, read_events)


def append_from_process(args):
    path, index = args
    append_event(path, {"ts": "2026-12-16T12:00:00Z", "session": "二级-开发-01",
                        "task": "T-0001", "type": "progress", "msg": str(index)})
    return index


class BlackboardTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "blackboard.jsonl"

    def event(self, **changes):
        return dict({"ts": "2026-12-16T12:00:00Z", "session": "二级-开发-01",
                     "type": "progress", "task": "T-0001", "msg": "完成一步"}, **changes)

    def test_append_read_and_hash(self):
        self.assertEqual(read_events(self.path), [])
        first = append_event(self.path, self.event())
        second = append_event(self.path, self.event(session="一级-开发", task=None))
        third = append_event(self.path, self.event(session="主会话"))
        self.assertEqual(first["prev_hash"], GENESIS)
        self.assertEqual(second["prev_hash"], first["hash"])
        self.assertEqual(third["prev_hash"], second["hash"])
        self.assertEqual((self.path.parent / "blackboard.head").read_text(), third["hash"] + "\n")
        self.assertEqual(read_events(self.path), [first, second, third])

    def test_log_path_cannot_be_its_own_head_file(self):
        for existing in (False, True):
            path = self.path.parent / ("existing.head" if existing else "new.head")
            original = b"existing diagnostic data\n" if existing else None
            if existing:
                path.write_bytes(original)
            with self.subTest(existing=existing):
                with self.assertRaisesRegex(BlackboardError, "collides"):
                    append_event(path, self.event())
                self.assertEqual(path.read_bytes() if path.exists() else None, original)
                with self.assertRaisesRegex(BlackboardError, "collides"):
                    read_events(path)
                self.assertEqual(path.read_bytes() if path.exists() else None, original)

    def test_normal_log_suffix_still_uses_distinct_sibling_head(self):
        path = self.path.parent / "events.jsonl"
        stored = append_event(path, self.event())
        self.assertEqual(json.loads(path.read_bytes()), stored)
        self.assertEqual((path.parent / "events.head").read_text(),
                         stored["hash"] + "\n")
        self.assertEqual(read_events(path), [stored])

    def test_decision_event_types_roundtrip_through_blackboard(self):
        types = ("trigger", "assess", "decision", "deliver", "followup")
        decision = json.dumps({"decision_id": "D-0001", "question": "疑问",
                               "ruling": "裁决", "supersedes": None})
        stored = [append_event(self.path, self.event(
                      type=kind, task=None, msg=decision if kind == "decision" else kind))
                  for kind in types]
        self.assertEqual([event["type"] for event in read_events(self.path)], list(types))
        self.assertEqual([event["type"] for event in stored], list(types))

    def test_duplicate_json_keys_reject_even_when_digest_and_head_match(self):
        stored = append_event(self.path, self.event(extra={"value": 2}))
        raw = self.path.read_bytes()
        head = self.path.parent / "blackboard.head"
        head_before = head.read_bytes()
        variants = [
            b'{"msg":"hidden first message",' + raw[1:],
            b'{"hash":"' + b"f" * 64 + b'",' + raw[1:],
            raw.replace(b'"value": 2', b'"value": 1, "value": 2'),
            b'{"m\\u0073g":"escaped duplicate",' + raw[1:],
        ]
        for candidate in variants:
            with self.subTest(candidate=candidate):
                # Ordinary json.loads silently keeps the final value.
                self.assertEqual(json.loads(candidate), stored)
                self.path.write_bytes(candidate)
                operations = (
                    lambda: read_events(self.path),
                    lambda: query_events(self.path, task="T-9999"),
                    lambda: append_event(self.path, self.event(msg="must not append")),
                )
                for operation in operations:
                    with self.assertRaisesRegex(BlackboardError, "duplicate JSON key"):
                        operation()
                    self.assertEqual(self.path.read_bytes(), candidate)
                    self.assertEqual(head.read_bytes(), head_before)

    def test_unique_json_keys_allow_different_whitespace_and_order(self):
        stored = append_event(self.path, self.event(extra={"value": 2}))
        reformatted = (json.dumps(dict(reversed(list(stored.items()))),
                                  ensure_ascii=True, separators=(", ", ": ")) + "\n")
        self.path.write_text(reformatted, encoding="utf-8")
        self.assertEqual(read_events(self.path), [stored])
        second = append_event(self.path, self.event(msg="after reformatted line"))
        self.assertEqual(second["prev_hash"], stored["hash"])
        self.assertEqual(read_events(self.path), [stored, second])

    def test_non_utf8_and_bom_logs_reject_before_append(self):
        stored = append_event(self.path, self.event(msg="墨斗"))
        text = json.dumps(stored, ensure_ascii=False) + "\n"
        head = self.path.parent / "blackboard.head"
        head_before = head.read_bytes()
        variants = [text.encode("utf-16-be"), text.encode("utf-32-be"),
                    text.encode("utf-8-sig")]
        for raw in variants:
            with self.subTest(prefix=raw[:12]):
                # json.loads(bytes) auto-detects these alternate encodings.
                self.assertEqual(json.loads(raw), stored)
                self.path.write_bytes(raw)
                for operation in (
                        lambda: read_events(self.path),
                        lambda: query_events(self.path, task="T-9999"),
                        lambda: append_event(self.path, self.event(msg="must not append"))):
                    with self.assertRaises(BlackboardError):
                        operation()
                    self.assertEqual(self.path.read_bytes(), raw)
                    self.assertEqual(head.read_bytes(), head_before)

    def test_canonical_event_hash_is_stable_and_excludes_derived_hash(self):
        event = self.event(type="decision", msg="墨斗")
        reordered = dict(reversed(list(event.items())))
        first = canonical_event_hash(event)
        self.assertEqual(first, canonical_event_hash(reordered))
        self.assertEqual(first, canonical_event_hash(dict(event, hash="derived")))
        self.assertNotEqual(first, canonical_event_hash(dict(event, prev_hash="f" * 64)))
        self.assertEqual(len(first), 64)
        for invalid in (None, [], {"nan": float("nan")}, {"bad": object()}):
            with self.subTest(invalid=invalid), self.assertRaises(BlackboardError):
                canonical_event_hash(invalid)

    def test_excessive_json_nesting_uses_blackboard_error_without_writes(self):
        stored = append_event(self.path, self.event())
        head = self.path.parent / "blackboard.head"
        before = (self.path.read_bytes(), head.read_bytes())
        depth = max(10000, sys.getrecursionlimit() + 100)
        nested = None
        for _ in range(depth):
            nested = [nested]
        candidate = self.event(extra=nested)
        for operation in (lambda: canonical_event_hash(candidate),
                          lambda: append_event(self.path, candidate)):
            with self.assertRaises(BlackboardError):
                operation()
            self.assertEqual((self.path.read_bytes(), head.read_bytes()), before)
        self.assertEqual(read_events(self.path), [stored])

        raw = b'{"extra":' + b"[" * depth + b"0" + b"]" * depth + b"}\n"
        self.path.write_bytes(raw)
        for operation in (lambda: read_events(self.path),
                          lambda: query_events(self.path),
                          lambda: append_event(self.path, self.event())):
            with self.assertRaisesRegex(BlackboardError, "line 1"):
                operation()
            self.assertEqual((self.path.read_bytes(), head.read_bytes()), (raw, before[1]))

    def test_moderately_nested_json_remains_readable(self):
        nested = {"result": "ok"}
        for _ in range(20):
            nested = [nested]
        stored = append_event(self.path, self.event(extra=nested))
        self.assertEqual(read_events(self.path), [stored])

    def test_non_string_object_keys_reject_before_log_or_head_changes(self):
        first = append_event(self.path, self.event())
        head = self.path.parent / "blackboard.head"
        before = (self.path.read_bytes(), head.read_bytes())
        for extra in ({2: "two", 10: "ten"}, {True: "boolean"},
                      {None: "null"}, [{2: "in list"}],
                      ({"nested": {1.5: "float"}},)):
            with self.subTest(extra=extra):
                event = self.event(extra=extra)
                with self.assertRaisesRegex(BlackboardError, "keys must be strings"):
                    canonical_event_hash(event)
                with self.assertRaisesRegex(BlackboardError, "keys must be strings"):
                    append_event(self.path, event)
                self.assertEqual((self.path.read_bytes(), head.read_bytes()), before)
                self.assertEqual(read_events(self.path), [first])

    def test_string_numeric_keys_keep_digest_stable_across_roundtrip(self):
        stored = append_event(self.path, self.event(
            extra={"2": "two", "10": "ten", "nested": [{"true": "value"}]}))
        self.assertEqual(read_events(self.path), [stored])
        self.assertEqual(canonical_event_hash(read_events(self.path)[0]), stored["hash"])

    def test_supplied_hash_requires_exact_digest_and_preserves_files_on_rejection(self):
        first = append_event(self.path, self.event())
        head = self.path.parent / "blackboard.head"
        before = (self.path.read_bytes(), head.read_bytes())
        candidate = self.event(msg="checked digest", prev_hash=first["hash"])
        digest = canonical_event_hash(candidate)
        for invalid in (None, False, 0, [], {}, "", "f" * 64, digest.upper()):
            with self.subTest(hash=invalid), self.assertRaisesRegex(
                    BlackboardError, "supplied event hash mismatch"):
                append_event(self.path, dict(candidate, hash=invalid))
            self.assertEqual((self.path.read_bytes(), head.read_bytes()), before)
        self.assertEqual(candidate, self.event(msg="checked digest", prev_hash=first["hash"]))
        second = append_event(self.path, dict(candidate, hash=digest))
        self.assertEqual(second["hash"], digest)
        third = append_event(self.path, self.event(msg="hash omitted"))
        self.assertEqual(third["prev_hash"], digest)
        self.assertEqual(read_events(self.path), [first, second, third])

    def test_head_and_old_format_are_checked_without_implicit_repair(self):
        stored = append_event(self.path, self.event())
        line = self.path.read_bytes()
        missing_head = self.path.parent / "missing-head.jsonl"
        missing_head.write_bytes(line)
        with self.assertRaisesRegex(BlackboardError, "head is missing"):
            read_events(missing_head)

        wrong_head = self.path.parent / "wrong-head.jsonl"
        wrong_head.write_bytes(line)
        (self.path.parent / "wrong-head.head").write_text(GENESIS + "\n")
        with self.assertRaisesRegex(BlackboardError, "head mismatch"):
            read_events(wrong_head)

        legacy = self.path.parent / "legacy.jsonl"
        old = dict(self.event(), prev_hash=GENESIS)
        legacy.write_text(json.dumps(old, ensure_ascii=False) + "\n")
        with self.assertRaisesRegex(BlackboardError, "invalid event hash"):
            append_event(legacy, self.event(msg="must not extend legacy chain"))
        self.assertEqual(legacy.read_text(encoding="utf-8"),
                         json.dumps(old, ensure_ascii=False) + "\n")

        orphan = self.path.parent / "orphan.head"
        orphan.write_text(stored["hash"] + "\n")
        with self.assertRaisesRegex(BlackboardError, "head exists without event log"):
            read_events(self.path.parent / "orphan.jsonl")

    def test_tampering_detected(self):
        append_event(self.path, self.event())
        append_event(self.path, self.event())
        data = self.path.read_text(encoding="utf-8")
        self.path.write_text(data.replace("完成一步", "篡改内容", 1), encoding="utf-8")
        with self.assertRaisesRegex(BlackboardError, "line 1: event hash mismatch"):
            read_events(self.path)

    def test_query_filters_and_preserves_order(self):
        records = [self.event(), self.event(session="主会话"),
                   self.event(task="T-0002"), self.event(task=None)]
        stored = [append_event(self.path, event) for event in records]
        before = self.path.read_bytes()
        self.assertEqual(query_events(self.path), stored)
        self.assertEqual(query_events(self.path, session=None), stored)
        self.assertEqual(query_events(self.path, session="二级-开发-01"),
                         [stored[0], stored[2], stored[3]])
        self.assertEqual(query_events(self.path, task="T-0001"), stored[:2])
        self.assertEqual(query_events(self.path, session="二级-开发-01",
                                      task="T-0001"), stored[:1])
        self.assertEqual(query_events(self.path, task=None), stored[3:])
        self.assertEqual(query_events(self.path, session="主会话", task=None), [])
        self.assertEqual(query_events(self.path, task="T-9999"), [])
        self.assertEqual(query_events(self.path, session="一级-测试"), [])
        self.assertEqual(self.path.read_bytes(), before)

    def test_query_missing_log_does_not_create_file(self):
        self.assertEqual(query_events(self.path), [])
        self.assertEqual(query_events(self.path, task=None), [])
        self.assertFalse(self.path.exists())

    def test_query_invalid_filters(self):
        for filters in ({"session": "bad"}, {"session": 1},
                        {"session": "主会话\n"}, {"session": []},
                        {"task": "T-1"}, {"task": False}, {"task": []}):
            with self.subTest(filters=filters), self.assertRaises(BlackboardError):
                query_events(self.path, **filters)
        self.assertFalse(self.path.exists())

    def test_query_rejects_corruption_outside_selected_session(self):
        append_event(self.path, self.event(session="主会话"))
        append_event(self.path, self.event())
        raw = self.path.read_bytes().replace("完成一步".encode(), b"tampered", 1)
        self.path.write_bytes(raw)
        for filters in ({"session": "二级-开发-01"}, {"task": "T-9999"}):
            with self.subTest(filters=filters), self.assertRaisesRegex(
                    BlackboardError, "line 1: event hash mismatch"):
                query_events(self.path, **filters)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_invalid_events_do_not_change_log(self):
        append_event(self.path, self.event())
        before = self.path.read_bytes()
        invalid = [self.event(session=name) for name in
                   ("二级-开发-1", "一级-开 发", "主会话\n", "三级-开发-01")]
        invalid += [self.event(type="unknown"), self.event(type="authorize"), self.event(task="T-1"),
                    self.event(msg=1), self.event(ts="yesterday"),
                    self.event(ts="2026-12-16T12:00:00"),
                    self.event(prev_hash="bad"), {"msg": "missing fields"}, []]
        for event in invalid:
            with self.subTest(event=event), self.assertRaises(BlackboardError):
                append_event(self.path, event)
            self.assertEqual(self.path.read_bytes(), before)

    def test_timestamp_order_uses_offsets(self):
        append_event(self.path, self.event())
        append_event(self.path, self.event(ts="2026-12-16T07:00:00-05:00"))
        with self.assertRaisesRegex(BlackboardError, "backwards"):
            append_event(self.path, self.event(ts="2026-12-16T11:59:59Z"))

    def test_corrupt_log_blocks_read_and_append(self):
        bad_events = ["{bad json}\n", "[]\n", '{"ts": 1}\n',
                      json.dumps(dict(self.event(), prev_hash="bad")) + "\n",
                      json.dumps(dict(self.event(), prev_hash=GENESIS))]
        for content in bad_events:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                for operation in (lambda: read_events(self.path),
                                  lambda: append_event(self.path, self.event())):
                    with self.assertRaises(BlackboardError):
                        operation()
                self.assertEqual(self.path.read_text(encoding="utf-8"), content)

    def test_concurrent_appends_keep_chain_valid(self):
        def append(index):
            return append_event(self.path, self.event(msg=f"event-{index}"))

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(append, range(40)))
        events = read_events(self.path)
        self.assertEqual(len(results), 40)
        self.assertEqual(len(events), 40)
        self.assertEqual({event["msg"] for event in events},
                         {f"event-{index}" for index in range(40)})
        previous = GENESIS
        for event in events:
            self.assertEqual(event["prev_hash"], previous)
            self.assertEqual(event["hash"], canonical_event_hash(event))
            previous = event["hash"]
        self.assertEqual((self.path.parent / "blackboard.head").read_text(), previous + "\n")
        self.assertTrue(self.path.with_name(self.path.name + ".lock").exists())

    def test_independent_processes_share_the_log_lock(self):
        with ProcessPoolExecutor(max_workers=4,
                                 mp_context=multiprocessing.get_context("spawn")) as pool:
            results = list(pool.map(append_from_process,
                                    [(self.path, index) for index in range(24)]))
        events = read_events(self.path)
        self.assertEqual(len(events), 24)
        self.assertEqual({event["msg"] for event in events}, {str(i) for i in results})

    def test_rejected_append_releases_lock_and_preserves_history(self):
        append_event(self.path, self.event())
        before = self.path.read_bytes()
        with self.assertRaisesRegex(BlackboardError, "prev_hash mismatch"):
            append_event(self.path, self.event(prev_hash="wrong"))
        self.assertEqual(self.path.read_bytes(), before)
        append_event(self.path, self.event(msg="after rejection"))
        self.assertEqual(len(read_events(self.path)), 2)

    def test_missing_parent_read_does_not_create_lock_file(self):
        missing = self.path.parent / "missing-parent" / "blackboard.jsonl"
        self.assertEqual(read_events(missing), [])
        self.assertFalse(missing.parent.exists())


if __name__ == "__main__":
    unittest.main()
