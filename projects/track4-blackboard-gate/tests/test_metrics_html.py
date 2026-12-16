from copy import deepcopy
from datetime import datetime, timezone
from html.parser import HTMLParser
import unittest

from metrics import render_html, summarize_blackboard


class ParsedReport(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.tags, self.cells = [], []
        self.in_cell = False
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "td":
            self.in_cell = True
            self.cells.append("")

    def handle_endtag(self, tag):
        if tag == "td":
            self.in_cell = False

    def handle_data(self, data):
        if self.in_cell:
            self.cells[-1] += data


class HtmlReportTests(unittest.TestCase):
    NOW = datetime(2026, 12, 16, 12, 10, tzinfo=timezone.utc)

    def event(self, kind, minute, session="二级-开发-01"):
        return {"ts": f"2026-12-16T12:{minute:02d}:00Z", "session": session,
                "task": "T-0001", "type": kind, "msg": "event"}

    def test_html_contains_derived_numbers_and_preserves_input(self):
        events = [self.event("test", 0), self.event("blocked", 1),
                  self.event("progress", 3)]
        report = summarize_blackboard(events, now=self.NOW, test_result_of=lambda e: True)
        before = deepcopy(report)
        html = render_html(report)
        cells = ParsedReport(html).cells
        self.assertEqual(cells[:8], [
            "All sessions", "3", "100.0%", "120.0s",
            "二级-开发-01", "3", "100.0%", "120.0s"])
        self.assertEqual(cells[8:], ["二级-开发-01", "T-0001", "doing", "progress", "3"])
        self.assertEqual(report, before)
        self.assertEqual(html, render_html(report))
        self.assertTrue(html.startswith("<!doctype html>"))
        self.assertIn('charset="utf-8"', html)

    def test_empty_report_has_explicit_unknown_rate(self):
        html = render_html(summarize_blackboard([], now=self.NOW))
        self.assertEqual(ParsedReport(html).cells, ["All sessions", "0", "n/a", "0.0s"])

    def test_valid_session_domain_cannot_inject_html(self):
        session = '一级-<script>alert("x")</script>&\''
        report = summarize_blackboard([self.event("note", 0, session)], now=self.NOW)
        html = render_html(report)
        parsed = ParsedReport(html)
        self.assertEqual(parsed.cells[4], session)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&quot;", html)
        self.assertIn("&#x27;", html)
        self.assertTrue(set(parsed.tags).isdisjoint({"script", "img", "link", "iframe"}))
