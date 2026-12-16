import hashlib
import json
import multiprocessing
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

from blackboard import BlackboardError, GENESIS, append_event, query_events, read_events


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
        raw = self.path.read_bytes()
        second = append_event(self.path, self.event(session="一级-开发", task=None))
        third = append_event(self.path, self.event(session="主会话"))
        self.assertEqual(first["prev_hash"], GENESIS)
        self.assertEqual(second["prev_hash"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(read_events(self.path), [first, second, third])

    def test_tampering_detected(self):
        append_event(self.path, self.event())
        append_event(self.path, self.event())
        data = self.path.read_text(encoding="utf-8")
        self.path.write_text(data.replace("完成一步", "篡改内容", 1), encoding="utf-8")
        with self.assertRaisesRegex(BlackboardError, "line 2: prev_hash"):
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
                    BlackboardError, "line 2: prev_hash"):
                query_events(self.path, **filters)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_invalid_events_do_not_change_log(self):
        append_event(self.path, self.event())
        before = self.path.read_bytes()
        invalid = [self.event(session=name) for name in
                   ("二级-开发-1", "一级-开 发", "主会话\n", "三级-开发-01")]
        invalid += [self.event(type="unknown"), self.event(task="T-1"),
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
        raw_lines = self.path.read_bytes().splitlines(keepends=True)
        for event, raw in zip(events, raw_lines):
            self.assertEqual(event["prev_hash"], previous)
            previous = hashlib.sha256(raw).hexdigest()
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
