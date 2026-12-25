import copy
import unittest

from demo.blackboard import chain_events, validate_events, verify_chain


class BlackboardBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.event = {
            "ts": "2026-12-17T00:00:00+00:00",
            "session": "二级-开发-01",
            "type": "note",
            "task": "T-0001",
            "msg": "ok",
        }

    def test_validate_rejects_non_list_containers(self):
        for value in (None, {}, "events", iter([self.event])):
            self.assertFalse(validate_events(value))
        self.assertTrue(validate_events([]))
        self.assertTrue(validate_events((self.event,)))

    def test_validate_rejects_unhashable_event_type(self):
        bad = {**self.event, "type": ["note"]}
        self.assertFalse(validate_events([bad]))

    def test_rechain_is_idempotent_and_does_not_mutate(self):
        source = [self.event]
        first = chain_events(source)
        snapshot = copy.deepcopy(first)
        second = chain_events(first)
        self.assertEqual(second, first)
        self.assertEqual(first, snapshot)
        self.assertTrue(verify_chain(second))

    def test_verify_rejects_unserializable_and_surrogate_extra_data(self):
        for extra in (object(), "\ud800"):
            records = chain_events([self.event])
            records[0]["extra"] = extra
            self.assertFalse(verify_chain(records))

    def test_chain_rejects_bad_inputs_with_failure_sentinel(self):
        for value in (None, {}, "events", iter([self.event]), [None], [object()]):
            self.assertIsNone(chain_events(value))
        self.assertIsNone(chain_events([{**self.event, "extra": object()}]))

    def test_timestamp_order_accepts_equal_and_equivalent_offsets(self):
        equal = {**self.event, "ts": "2026-12-17T00:00:00Z"}
        equivalent = {**self.event, "ts": "2026-12-16T19:00:00-05:00"}
        self.assertTrue(validate_events([self.event, equal]))
        self.assertTrue(validate_events([self.event, equivalent]))

    def test_timestamp_order_rejects_earlier_instant_with_offset(self):
        earlier = {**self.event, "ts": "2026-12-16T18:59:59-05:00"}
        self.assertFalse(validate_events([self.event, earlier]))

    def test_timestamp_parser_accepts_zulu_and_fractional_seconds(self):
        for ts in ("2026-12-17T00:00:00Z",
                   "2026-12-17T00:00:00.123456+00:00"):
            with self.subTest(ts=ts):
                self.assertTrue(validate_events([{**self.event, "ts": ts}]))

    def test_timestamp_parser_rejects_invalid_or_naive_formats(self):
        for ts in ("2026-12-17T00:00:00+99:00",
                   "2026-12-17T00:00:00",
                   "not-a-timestamp"):
            with self.subTest(ts=ts):
                self.assertFalse(validate_events([{**self.event, "ts": ts}]))

    def test_chain_rejects_mixed_key_types_in_extra_data(self):
        self.assertIsNone(chain_events([{**self.event, "extra": {"b": 1, 2: 3}}]))
        numeric = chain_events([{**self.event, "extra": {1: "numeric-key"}}])
        self.assertTrue(verify_chain(numeric))

    def test_verify_rejects_non_string_record_keys(self):
        records = chain_events([self.event])
        records[0][1] = "unexpected-key"
        self.assertFalse(verify_chain(records))

    def test_verify_rejects_bad_hash_types_and_lengths(self):
        for key, value in (("hash", None), ("hash", "short"),
                           ("prev_hash", None), ("prev_hash", "short")):
            with self.subTest(key=key, value=value):
                records = chain_events([self.event])
                records[0][key] = value
                self.assertFalse(verify_chain(records))

    def test_verify_rejects_non_hex_hashes(self):
        for key in ("hash", "prev_hash"):
            records = chain_events([self.event])
            records[0][key] = "g" * 64
            self.assertFalse(verify_chain(records))

    def test_verify_rejects_uppercase_hash_output(self):
        original = chain_events([self.event, self.event])
        self.assertTrue(verify_chain(original))
        for index, key in ((0, "hash"), (1, "prev_hash")):
            with self.subTest(index=index, key=key):
                records = copy.deepcopy(original)
                uppercase = records[index][key].upper()
                self.assertNotEqual(uppercase, records[index][key])
                records[index][key] = uppercase
                self.assertFalse(verify_chain(records))


if __name__ == "__main__":
    unittest.main()
