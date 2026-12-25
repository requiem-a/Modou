from datetime import datetime, timedelta, timezone
import unittest

from watchdog import find_stalled


class WatchdogTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 10, tzinfo=timezone.utc)

    def event(self, kind, minute, *, session="二级-开发-01", task="T-0001"):
        return {"ts": f"2026-12-16T12:{minute:02d}:00Z", "session": session,
                "type": kind, "task": task, "msg": kind}

    def test_reports_only_active_work_over_timeout(self):
        events = [self.event("progress", 0),
                  self.event("claim", 0, task="T-0002"),
                  self.event("test", 8, task="T-0002"),
                  self.event("progress", 9, session="二级-测试-01"),
                  self.event("done", 1, task="T-0003"),
                  self.event("progress", 0, task="T-0004"),
                  self.event("handoff", 2, task="T-0004"),
                  self.event("note", 8, task="T-0004")]
        events.sort(key=lambda event: event["ts"])
        stalled = find_stalled(events, now=self.NOW, timeout_seconds=300)
        self.assertEqual([(item["session"], item["task"]) for item in stalled],
                         [("二级-开发-01", "T-0001"),
                          ("二级-开发-01", "T-0002")])
        self.assertEqual(stalled[0]["idle_seconds"], 600)
        self.assertEqual(stalled[0]["reason"], "no_progress")
        self.assertEqual(stalled[0]["last_activity_at"], "2026-12-16T12:00:00+00:00")

    def test_threshold_is_strict_and_progress_resets_timer(self):
        exact = [self.event("progress", 5)]
        self.assertEqual(find_stalled(exact, now=self.NOW, timeout_seconds=300), [])
        refreshed = exact + [self.event("progress", 7)]
        self.assertEqual(find_stalled(refreshed, now=self.NOW, timeout_seconds=180), [])

    def test_fractional_microsecond_threshold_is_not_rounded_up(self):
        start = self.NOW
        event = dict(self.event("claim", 0), ts=start.isoformat())
        for idle_us, threshold, expected in (
                (1, 0.0000016, False), (2, 0.0000016, True),
                (2, 0.000002, False), (3, 0.000002, True)):
            with self.subTest(idle_us=idle_us, threshold=threshold):
                result = find_stalled(
                    [event], now=start + timedelta(microseconds=idle_us),
                    timeout_seconds=threshold)
                self.assertEqual(bool(result), expected)
                if expected:
                    self.assertGreater(result[0]["idle_seconds"], threshold)

    def test_long_idle_keeps_microsecond_precision_at_threshold(self):
        start = datetime(2000, 1, 1, tzinfo=timezone.utc)
        event = dict(self.event("claim", 0), ts=start.isoformat())
        seconds = 2 ** 34
        for threshold in (seconds, float(seconds)):
            for offset, expected in ((-1, False), (0, False), (1, True)):
                with self.subTest(threshold=threshold, offset=offset):
                    now = start + timedelta(seconds=seconds, microseconds=offset)
                    result = find_stalled([event], now=now, timeout_seconds=threshold)
                    self.assertEqual(bool(result), expected)

    def test_terminal_state_persists_until_new_progress(self):
        events = [self.event("claim", 0), self.event("blocked", 3),
                  self.event("note", 4), self.event("test", 5)]
        self.assertEqual(find_stalled(events, now=self.NOW, timeout_seconds=60), [])
        events.append(self.event("progress", 6))
        self.assertEqual(len(find_stalled(events, now=self.NOW, timeout_seconds=60)), 1)
        events.append(self.event("done", 7))
        self.assertEqual(find_stalled(events, now=self.NOW, timeout_seconds=60), [])

    def test_rejects_bad_clock_or_timeout(self):
        for now, timeout in ((datetime(2026, 12, 16), 60),
                             (self.NOW, 0), (self.NOW, -1), (self.NOW, True),
                             (self.NOW, "60"), (self.NOW, float("nan")),
                             (self.NOW, float("inf"))):
            with self.subTest(now=now, timeout=timeout), self.assertRaises(ValueError):
                find_stalled([], now=now, timeout_seconds=timeout)

    def test_empty_and_invalid_event_streams(self):
        self.assertEqual(find_stalled([], now=self.NOW, timeout_seconds=60), [])
        for events in ([self.event("progress", 11)],
                       [self.event("progress", 2), self.event("test", 1)],
                       [self.event("unknown", 0)]):
            with self.subTest(events=events), self.assertRaises(ValueError):
                find_stalled(events, now=self.NOW, timeout_seconds=60)


if __name__ == "__main__":
    unittest.main()
