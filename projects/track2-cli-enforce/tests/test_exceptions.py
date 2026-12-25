from copy import deepcopy
from datetime import date, datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agentspec import init_project, register_exception, validate_exception_record


class ExceptionValidationTests(unittest.TestCase):
    def record(self):
        return {"reason": "临时兼容旧工具", "approved_by": "负责人",
                "expires_on": "2026-12-16"}

    def test_expiry_day_is_inclusive_and_record_is_not_mutated(self):
        for today in (date(2026, 12, 15), date(2026, 12, 16)):
            with self.subTest(today=today):
                record = self.record()
                before = deepcopy(record)
                self.assertIsNone(validate_exception_record(record, today=today))
                self.assertEqual(record, before)
        leap_day = {**self.record(), "expires_on": "2028-02-29"}
        self.assertIsNone(validate_exception_record(leap_day, today=date(2028, 2, 29)))

    def test_expired_record_is_rejected_without_mutation(self):
        record = self.record()
        before = deepcopy(record)
        with self.assertRaisesRegex(ValueError, "expired"):
            validate_exception_record(record, today=date(2026, 12, 17))
        self.assertEqual(record, before)

    def test_required_fields_and_non_object_records(self):
        for value in (None, [], "record", 1, True):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "object"):
                validate_exception_record(value)
        for field in self.record():
            record = self.record()
            record.pop(field)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "missing"):
                validate_exception_record(record)
            for value in (None, False, 1, [], "", " \n"):
                candidate = {**self.record(), field: value}
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                    validate_exception_record(candidate)

    def test_invalid_calendar_and_noncanonical_formats_are_rejected(self):
        for value in ("2026-02-29", "2026-13-01", "0000-01-01", "2026-04-31",
                      "20261216", "2026-1-01", "2026-W51-3", "2026-12-16T00:00:00Z",
                      "2026-12-16\n", "２０２６-１２-１６"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "expires_on"):
                validate_exception_record({**self.record(), "expires_on": value})

    def test_default_clock_uses_utc_date_and_invalid_clock_is_rejected(self):
        with patch("agentspec.datetime") as clock:
            clock.now.return_value = datetime(2026, 12, 17, tzinfo=timezone.utc)
            with self.assertRaisesRegex(ValueError, "expired"):
                validate_exception_record(self.record())
            clock.now.assert_called_once_with(timezone.utc)
        for today in (False, "2026-12-16", datetime(2026, 12, 16)):
            with self.subTest(today=today), self.assertRaisesRegex(ValueError, "today"):
                validate_exception_record(self.record(), today=today)


class ExceptionRegistrationExpiryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        init_project(self.root)
        self.record = {"reason": "temporary fallback", "approved_by": "reviewer",
                       "expires_on": "2026-12-16"}

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def test_expiry_crossed_while_waiting_for_lock_rejects_without_writes(self):
        before = self.snapshot()
        with patch("agentspec.datetime") as clock:
            clock.now.side_effect = [datetime(2026, 12, 16, 23, 59, 59, tzinfo=timezone.utc),
                                     datetime(2026, 12, 17, 0, 0, tzinfo=timezone.utc)]
            with self.assertRaisesRegex(ValueError, "expired"):
                register_exception(self.root, self.record)
            self.assertEqual(clock.now.call_count, 2)
        self.assertEqual(self.snapshot(), before)

    def test_registration_on_expiry_day_still_succeeds_after_lock(self):
        with patch("agentspec.datetime") as clock:
            clock.now.side_effect = [datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
                                     datetime(2026, 12, 16, 23, 59, 59, tzinfo=timezone.utc)]
            path = register_exception(self.root, self.record)
            self.assertEqual(clock.now.call_count, 2)
        self.assertEqual(json.loads(path.read_text()), {"exceptions": [self.record]})
