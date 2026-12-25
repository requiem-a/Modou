import unittest

from demo.delivery import build_report, validate_report


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.task = {"id": "T-0002", "dispatchId": 1, "status": "done",
                     "title": "Greeting", "owner": "二级-开发-01",
                     "auth": {"rule_id": "demo-rule"},
                     "acceptance": [{"cmd": "check", "expect_exit": 0}],
                     "evidence": [{"cmd": "check", "exit": 0,
                                     "output_tail": "2 tests OK"}]}

    def test_report_contains_done_identity_and_evidence(self):
        report = build_report(self.task)
        self.assertTrue(validate_report(report))
        self.assertEqual((report["taskId"], report["dispatchId"]), ("T-0002", 1))
        self.assertEqual(report["evidence"], self.task["evidence"])
        self.assertEqual(report["source"], "demo-rule")

    def test_report_rejects_non_done_task_or_bad_evidence(self):
        with self.assertRaises(ValueError):
            build_report({**self.task, "status": "review"})
        with self.assertRaises(ValueError):
            build_report({**self.task, "evidence": []})
        report = build_report(self.task)
        for patch in ({"dispatchId": True}, {"status": "review"},
                      {"taskId": "G-0001"}, {"taskId": "T-1"},
                      {"worker": "一级-开发"}, {"delivered_at": "tomorrow"},
                      {"evidence": []}):
            self.assertFalse(validate_report({**report, **patch}))

    def test_report_rejects_forged_evidence_shape(self):
        report = build_report(self.task)
        forged = {**report, "evidence": [{"cmd": "other", "exit": 0,
                                              "output_tail": "2 tests OK"}]}
        self.assertFalse(validate_report(forged))
        from demo.followup import route_followup
        with self.assertRaises(ValueError):
            route_followup(forged, "continue")
        with self.assertRaises(ValueError):
            build_report({**self.task, "id": "G-0001"})

    def test_worker_and_timestamp_boundaries(self):
        report = build_report(self.task)
        for field, values in (("worker", ("主会话", "二级-开发-1", "二级-开 发-01", None)),
                              ("delivered_at", ("2026-12-17", "2026-12-17T10:00:00",
                                                "2026-13-17T10:00:00Z", None))):
            for value in values:
                with self.subTest(field=field, value=value):
                    self.assertIs(validate_report({**report, field: value}), False)
        for timestamp in ("2026-12-17T10:00:00Z", "2026-12-17T11:00:00+01:00"):
            self.assertIs(validate_report({**report, "delivered_at": timestamp}), True)

    def test_report_rechecks_exit_output_and_unique_command(self):
        report = build_report(self.task)
        good = report["evidence"][0]
        for evidence in ([{**good, "exit": 1}], [{**good, "exit": False}],
                         [good, good], [{}], [None]):
            with self.subTest(evidence=evidence):
                self.assertIs(validate_report({**report, "evidence": evidence}), False)
        for marker in ("missing", [], None):
            predicate = {**report["acceptance"][0], "expect_contains": marker}
            self.assertIs(validate_report({**report, "acceptance": [predicate]}), False)
