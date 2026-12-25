"""Integration evidence for the four control-plane modules.

check_workspace reports writability and required-path readiness, including a
missing marker becoming available. evaluate_metrics reports healthy, low-rate
and invalid samples; invalid samples suppress threshold alerts. classify_status
normalizes HTTPStatus values and supplies category/retryable routing fields.
AdaptiveConcurrency consumes the classified integer status with caller-supplied
timestamps and returns throttle/hold/probe events and capacity snapshots.

Response sequences verify that 429 reduces capacity, other errors hold it, and
successful responses recover after the quiet deadline within configured bounds.
A retry hint and permission to increase capacity are checked independently.
Rejected classification leaves controller capacity and its clock baseline intact.

Audit dictionaries assembled here are local verification fixtures. Their keys
group the existing module results for strict JSON round-trip checks; production
callers use the module interfaces and shared contracts for orchestration. These
tests supply no authorization, ticket dispatch or retry scheduler. Metrics and
workspace diagnostics leave controller state unchanged. Temporary workspaces
are created inside the project directory.

Run the complete local verification with:
    TMPDIR="$PWD" python3 -W error::SyntaxWarning -m unittest discover -s tests
"""
from contextlib import nullcontext
from http import HTTPStatus
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from adaptive_concurrency import AdaptiveConcurrency
from error_classifier import classify_status
from healthcheck import check_workspace
from metrics_alert import evaluate_metrics


class ControlPlaneFlowTests(unittest.TestCase):
    def test_classified_responses_throttle_hold_and_recover_within_bounds(self):
        controller = AdaptiveConcurrency(maximum=4, current=4, quiet_window=5)
        sequence = (
            (HTTPStatus.TOO_MANY_REQUESTS, 10, "rate_limit", True, "throttle", 4, 2, 15),
            (HTTPStatus.SERVICE_UNAVAILABLE, 11, "gateway", True, "hold", 2, 2, 15),
            (HTTPStatus.OK, 14, "ok", False, "hold", 2, 2, 15),
            (HTTPStatus.TOO_MANY_REQUESTS, 14, "rate_limit", True, "throttle", 2, 1, 19),
            (HTTPStatus.OK, 15, "ok", False, "hold", 1, 1, 19),
            (HTTPStatus.SERVICE_UNAVAILABLE, 19, "gateway", True, "hold", 1, 1, 19),
            (HTTPStatus.UNAUTHORIZED, 19, "auth", False, "hold", 1, 1, 19),
            (HTTPStatus.FORBIDDEN, 19, "auth", False, "hold", 1, 1, 19),
            (HTTPStatus.CONFLICT, 19, "conflict", False, "hold", 1, 1, 19),
            (HTTPStatus.OK, 19, "ok", False, "probe", 1, 2, 19),
            (HTTPStatus.OK, 20, "ok", False, "probe", 2, 3, 19),
            (HTTPStatus.OK, 21, "ok", False, "probe", 3, 4, 19),
            (HTTPStatus.OK, 22, "ok", False, "hold", 4, 4, 19),
        )
        for status, now, category, retryable, action, before, current, deadline in sequence:
            with self.subTest(status=status, now=now):
                classified = classify_status(status)
                self.assertEqual(classified, {
                    "status": status.value, "category": category, "retryable": retryable,
                })
                self.assertIs(type(classified["status"]), int)
                delivered = json.loads(json.dumps(classified, allow_nan=False, sort_keys=True))
                self.assertEqual(delivered, classified)
                self.assertIs(type(delivered["status"]), int)
                self.assertIs(type(delivered["retryable"]), bool)
                event = controller.observe(delivered["status"], now=now)
                self.assertEqual(event, {
                    "action": action, "before": before, "current": current,
                    "quiet_until": deadline,
                })
                snapshot = controller.snapshot()
                self.assertEqual(snapshot, {
                    "minimum": 1, "maximum": 4, "current": current, "quiet_until": deadline,
                })
                audit = {"classification": classified, "event": event, "snapshot": snapshot}
                restored = json.loads(json.dumps(audit, allow_nan=False, sort_keys=True))
                self.assertEqual(restored, audit)
                for section, fields in audit.items():
                    for field, value in fields.items():
                        with self.subTest(section=section, field=field):
                            self.assertIs(type(restored[section][field]), type(value))

    def test_metric_findings_round_trip_with_classified_throttle_audit(self):
        controller = AdaptiveConcurrency(maximum=4, current=4, quiet_window=5)
        classified = classify_status(HTTPStatus.TOO_MANY_REQUESTS)
        event = controller.observe(classified["status"], now=10)
        snapshot = controller.snapshot()
        self.assertEqual(snapshot, {
            "minimum": 1, "maximum": 4, "current": 2, "quiet_until": 15,
        })
        samples = (
            (0.8, 0.5, {"ok": True, "invalid": [], "alerts": []}),
            (0.4, 0.3, {"ok": False, "invalid": [], "alerts": [
                {"metric": "tool_rate", "code": "tool_rate_low",
                 "value": 0.4, "threshold": 0.8},
                {"metric": "cache_rate", "code": "cache_rate_low",
                 "value": 0.3, "threshold": 0.5},
            ]}),
            (float("nan"), 0.1, {
                "ok": False, "invalid": ["tool_rate"], "alerts": [],
            }),
        )
        for tool_rate, cache_rate, expected in samples:
            with self.subTest(tool_rate=tool_rate, cache_rate=cache_rate):
                findings = evaluate_metrics(tool_rate, cache_rate)
                self.assertEqual(findings, expected)
                audit = {"classification": classified, "event": event,
                         "snapshot": snapshot, "metrics": findings}
                restored = json.loads(json.dumps(audit, allow_nan=False, sort_keys=True))
                self.assertEqual(restored, audit)
                self.assertIs(type(restored["metrics"]["ok"]), bool)
                self.assertEqual(controller.snapshot(), snapshot)
        success = classify_status(HTTPStatus.OK)
        self.assertEqual(controller.observe(success["status"], now=15), {
            "action": "probe", "before": 2, "current": 3, "quiet_until": 15,
        })

    def test_workspace_readiness_round_trips_with_control_plane_findings(self):
        controller = AdaptiveConcurrency(maximum=4, current=4, quiet_window=5)
        classified = classify_status(HTTPStatus.TOO_MANY_REQUESTS)
        event = controller.observe(classified["status"], now=10)
        snapshot = controller.snapshot()
        findings = evaluate_metrics(0.8, 0.5)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            marker = Path(tmp, "state", "ready")
            marker.parent.mkdir()
            audits = []
            for writable, ready in ((False, False), (True, False), (True, True)):
                with self.subTest(writable=writable, ready=ready):
                    if ready:
                        marker.write_text("ok", encoding="utf-8")
                    probe = nullcontext() if writable else patch(
                        "healthcheck.tempfile.NamedTemporaryFile",
                        side_effect=PermissionError("write denied"),
                    )
                    with probe:
                        workspace = check_workspace(tmp, ["state/ready"])
                    expected_workspace = {
                        "ok": ready, "root": tmp, "writable": writable,
                        "missing": [] if ready else [str(marker)],
                        "error": None if writable else "root_not_writable",
                    }
                    self.assertEqual(workspace, expected_workspace)
                    audit = {"workspace": workspace, "metrics": findings,
                             "classification": classified, "event": event,
                             "snapshot": snapshot}
                    restored = json.loads(json.dumps(audit, allow_nan=False, sort_keys=True))
                    self.assertEqual(restored, audit)
                    self.assertEqual(restored["workspace"], expected_workspace)
                    self.assertIs(restored["workspace"]["ok"], ready)
                    self.assertIs(restored["workspace"]["writable"], writable)
                    self.assertEqual(controller.snapshot(), snapshot)
                    audits.append(audit)
            self.assertEqual(audits[0]["workspace"], {
                "ok": False, "root": tmp, "writable": False,
                "missing": [str(marker)], "error": "root_not_writable",
            })
            self.assertTrue(audits[-1]["workspace"]["ok"])
            self.assertEqual(json.loads(json.dumps(audits, allow_nan=False)), audits)

    def test_invalid_json_status_preserves_controller_and_clock_baseline(self):
        for payload, exception in (
            ('{"status": null}', TypeError), ('{"status": "429"}', TypeError),
            ('{"status": true}', TypeError), ('{"status": false}', TypeError),
            ('{"status": 429.0}', TypeError),
            ('{"status": 99}', ValueError), ('{"status": 600}', ValueError),
        ):
            with self.subTest(payload=payload):
                delivered = json.loads(payload)
                controller = AdaptiveConcurrency(maximum=4, current=4, quiet_window=5)
                limited = classify_status(HTTPStatus.TOO_MANY_REQUESTS)
                controller.observe(limited["status"], now=10)
                before = controller.snapshot()
                with self.assertRaises(exception):
                    controller.observe(classify_status(delivered["status"])["status"], now=100)
                self.assertEqual(controller.snapshot(), before)
                success = classify_status(HTTPStatus.OK)
                for now in (10, 14):
                    self.assertEqual(controller.observe(success["status"], now=now), {
                        "action": "hold", "before": 2, "current": 2, "quiet_until": 15,
                    })
                    self.assertEqual(controller.snapshot(), before)
                self.assertEqual(controller.observe(success["status"], now=15), {
                    "action": "probe", "before": 2, "current": 3, "quiet_until": 15,
                })


if __name__ == "__main__":
    unittest.main()
