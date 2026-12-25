from copy import deepcopy
from datetime import datetime, timezone
from html import unescape
import json
import unittest

from metrics import render_markdown, summarize_attention, summarize_blackboard
from watchdog import find_repeated_failures, find_stalled


class AttentionMetricsTests(unittest.TestCase):
    def stall(self, **changes):
        return dict(session="二级-开发-01", task="T-0001", reason="no_progress",
                    last_activity_at="2026-12-16T12:00:00Z", idle_seconds=600,
                    **changes)

    def failure(self):
        return {"session": "二级-测试-01", "task": "T-0001",
                "reason": "repeated_failures", "action": "escalate",
                "last_failure_at": "2026-12-16T12:03:00Z", "failure_count": 3}

    def test_counts_and_poll_deduplication(self):
        stall, failure = self.stall(), self.failure()
        decisions = [stall, dict(stall, idle_seconds=700), failure, dict(failure),
                     dict(stall, last_activity_at="2026-12-16T13:00:00+01:00"),
                     dict(failure, failure_count=4), dict(stall, task="T-0002")]
        before = deepcopy(decisions)
        result = summarize_attention(iter(decisions))
        self.assertEqual(result, {
            "unique_decisions": 4, "no_progress_decisions": 2,
            "escalation_decisions": 2, "by_session": {
                "二级-开发-01": {"unique_decisions": 2, "no_progress_decisions": 2,
                                 "escalation_decisions": 0},
                "二级-测试-01": {"unique_decisions": 2, "no_progress_decisions": 0,
                                 "escalation_decisions": 2}}})
        self.assertEqual(summarize_attention(reversed(decisions)), result)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(decisions, before)

    def test_empty_and_separate_activity_instants(self):
        self.assertEqual(summarize_attention([]), {"unique_decisions": 0,
                         "no_progress_decisions": 0, "escalation_decisions": 0,
                         "by_session": {}})
        decisions = [self.stall(), dict(self.stall(), task=None),
                     dict(self.stall(), last_activity_at="2026-12-16T12:01:00Z")]
        self.assertEqual(summarize_attention(decisions)["unique_decisions"], 3)

    def test_rejects_malformed_decisions_including_duplicates(self):
        invalid = [None, {}, dict(self.stall(), reason="unknown"),
                   dict(self.stall(), session="bad"), dict(self.stall(), task="T-1"),
                   dict(self.stall(), last_activity_at="2026-12-16T12:00:00"),
                   dict(self.failure(), action="notify"),
                   dict(self.failure(), failure_count=True)]
        for idle in (0, -1, True, "600", float("nan"), float("inf")):
            invalid.append(dict(self.stall(), idle_seconds=idle))
        for decision in invalid:
            with self.subTest(decision=decision), self.assertRaises(ValueError):
                summarize_attention([self.stall(), decision])

    def test_consumes_actual_watchdog_decisions(self):
        event = {"ts": "2026-12-16T12:00:00Z", "session": "二级-开发-01",
                 "task": "T-0001", "type": "claim", "msg": "start"}
        events = [event] + [dict(event, type="test", msg="failed") for _ in range(3)]
        decisions = find_stalled(events, now=datetime(2026, 12, 16, 12, 10,
                                tzinfo=timezone.utc), timeout_seconds=300)
        decisions += find_repeated_failures(events, exit_code_of=lambda event: 1)
        result = summarize_attention(decisions + decisions)
        self.assertEqual(result["unique_decisions"], 2)
        self.assertEqual(result["no_progress_decisions"], 1)
        self.assertEqual(result["escalation_decisions"], 1)

    def test_unrepresentable_idle_rejects_before_and_after_deduplication(self):
        invalid = dict(self.stall(), idle_seconds=10 ** 1000)
        for decisions in ([invalid], [self.stall(), invalid]):
            with self.subTest(has_prior=len(decisions) > 1):
                original = deepcopy(decisions)
                with self.assertRaisesRegex(ValueError, "idle_seconds"):
                    summarize_attention(decisions)
                self.assertEqual(decisions, original)
        valid = dict(self.stall(), idle_seconds=1e300)
        self.assertEqual(summarize_attention([valid, self.stall()]),
                         summarize_attention([self.stall()]))


class BlackboardReportTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 10, tzinfo=timezone.utc)

    def event(self, kind, minute, *, session="二级-开发-01", task="T-0001"):
        return {"ts": f"2026-12-16T12:{minute:02d}:00Z", "session": session,
                "type": kind, "task": task, "msg": kind}

    def test_report_aggregates_activity_test_rate_and_blocked_intervals(self):
        events = [self.event("claim", 0), self.event("test", 1),
                  self.event("test", 2), self.event("blocked", 3),
                  self.event("blocked", 4), self.event("progress", 6),
                  self.event("blocked", 7, task="T-0002"),
                  self.event("note", 8, session="二级-测试-01", task=None)]
        results = iter((True, False))
        report = summarize_blackboard(events, now=self.NOW,
                                      test_result_of=lambda event: next(results))
        self.assertEqual(report["events"], 8)
        self.assertEqual(report["test_pass_rate"], 0.5)
        self.assertEqual(report["blocked_seconds"], 360)
        dev = report["sessions"]["二级-开发-01"]
        self.assertEqual(dev["events"], 7)
        self.assertEqual(dev["blocked_seconds"], 360)
        self.assertEqual(dev["event_types"]["blocked"], 3)
        self.assertEqual(render_markdown(report), """# Agent run report

Source: unspecified

Events: 8  |  Test pass rate: 50.0%  |  Blocked: 360.0s

| Session | Events | Test pass rate | Blocked |
| --- | ---: | ---: | ---: |
| 二级-开发-01 | 7 | 50.0% | 360.0s |
| 二级-测试-01 | 1 | n/a | 0.0s |

## Task progress

| Session | Task | Observed status | Last event | Events |
| --- | --- | --- | --- | ---: |
| 二级-开发-01 | T-0001 | doing | progress | 6 |
| 二级-开发-01 | T-0002 | blocked | blocked | 1 |""")

    def test_unknown_test_results_and_empty_report_are_explicit(self):
        report = summarize_blackboard([self.event("test", 0)], now=self.NOW)
        self.assertEqual(report["test_events"], 1)
        self.assertEqual(report["test_results"], 0)
        self.assertIsNone(report["test_pass_rate"])
        self.assertIn("n/a", render_markdown(report))
        empty = summarize_blackboard([], now=self.NOW)
        self.assertEqual(empty["events"], 0)
        self.assertEqual(empty["sessions"], {})
        self.assertIn("Events: 0", render_markdown(empty))

    def test_rejects_invalid_time_order_and_adapter_values(self):
        for events, now, adapter in (
                ([self.event("progress", 11)], self.NOW, None),
                ([self.event("progress", 2), self.event("note", 1)], self.NOW, None),
                ([self.event("test", 0)], datetime(2026, 12, 16), None),
                ([self.event("test", 0)], self.NOW, lambda event: 1),
                ([], self.NOW, "adapter")):
            with self.subTest(events=events, adapter=adapter), self.assertRaises(ValueError):
                summarize_blackboard(events, now=now, test_result_of=adapter)

    def test_task_progress_status_is_derived_and_scoped_by_session(self):
        task = "T-0001"
        events = [self.event("claim", 0, task=task),
                  self.event("review", 1, task=task),
                  self.event("handoff", 2, task=task),
                  self.event("claim", 3, task=task, session="二级-测试-01"),
                  self.event("done", 4, task=task, session="二级-测试-01")]
        report = summarize_blackboard(events, now=self.NOW)
        self.assertEqual([(row["session"], row["status"], row["last_event_type"])
                          for row in report["tasks"]],
                         [("二级-开发-01", "handed_off", "handoff"),
                          ("二级-测试-01", "done", "done")])
        self.assertEqual(sum(row["events"] for row in report["tasks"]), len(events))

    def test_session_pipes_do_not_create_markdown_table_columns(self):
        sessions = [
            ("一级-审查|测试", "一级-审查&#124;测试"),
            ("一级-审查\\|测试", "一级-审查&#92;&#124;测试"),
        ]
        for session, display in sessions:
            with self.subTest(session=session):
                report = summarize_blackboard(
                    [self.event("progress", 0, session=session)], now=self.NOW)
                before = deepcopy(report)
                markdown = render_markdown(report)
                rows = [line for line in markdown.splitlines()
                        if line.startswith("| 一级-")]
                self.assertEqual(rows, [
                    f"| {display} | 1 | n/a | 0.0s |",
                    f"| {display} | T-0001 | doing | progress | 1 |"])
                self.assertEqual([len(row.split("|")) for row in rows], [6, 7])
                self.assertEqual(report, before)

    def test_markdown_session_markup_remains_literal_in_both_tables(self):
        sessions = [
            ("一级-<script>alert(1)</script>", "一级-&lt;script&gt;alert(1)&lt;/script&gt;"),
            ("一级-审查&#124;测试", "一级-审查&amp;#124;测试"),
            ("一级-<b>审查</b>&测试|", "一级-&lt;b&gt;审查&lt;/b&gt;&amp;测试&#124;"),
        ]
        for session, display in sessions:
            with self.subTest(session=session):
                report = summarize_blackboard(
                    [self.event("progress", 0, session=session)], now=self.NOW)
                before = deepcopy(report)
                markdown = render_markdown(report)
                rows = [line for line in markdown.splitlines()
                        if line.startswith("| 一级-")]
                self.assertEqual(len(rows), 2)
                for row in rows:
                    cell = row.split("|")[1].strip()
                    self.assertEqual(cell, display)
                    self.assertEqual(unescape(cell), session)
                self.assertNotIn("<script>", markdown)
                self.assertNotIn("<b>", markdown)
                self.assertEqual(report, before)

    def test_markdown_inline_syntax_cannot_reformat_session_names(self):
        sessions = [
            ("一级-[report](https://example.test)",
             "一级-&#91;report&#93;(https://example.test)"),
            ("一级-`code`", "一级-&#96;code&#96;"),
            ("一级-**审查**", "一级-&#42;&#42;审查&#42;&#42;"),
            ("一级-__审查__", "一级-&#95;&#95;审查&#95;&#95;"),
            ("一级-~~审查~~", "一级-&#126;&#126;审查&#126;&#126;"),
        ]
        for session, display in sessions:
            with self.subTest(session=session):
                report = summarize_blackboard(
                    [self.event("progress", 0, session=session)], now=self.NOW)
                before = deepcopy(report)
                rows = [line for line in render_markdown(report).splitlines()
                        if line.startswith("| 一级-")]
                self.assertEqual(len(rows), 2)
                for row in rows:
                    self.assertEqual(row.split("|")[1].strip(), display)
                    self.assertEqual(unescape(display), session)
                self.assertEqual(report, before)
