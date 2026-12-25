import unittest

from demo.router import complete_task, execute_acceptance, verify_task


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.task = {"id": "T-0002", "dispatchId": 2, "status": "review",
                     "acceptance": [{"cmd": "check", "expect_contains": "OK"}],
                     "evidence": [{"cmd": "check", "exit": 0, "output_tail": "OK"}]}

    def test_current_attempt_with_real_evidence_completes(self):
        task = {**self.task, "status": "doing", "acceptance": [
            {"cmd": "python3 -c \"print('OK')\"", "expect_contains": "OK"}]}
        reviewed = verify_task(task, execute_acceptance(task))
        done = complete_task(reviewed, taskId="T-0002", dispatchId=2)
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["evidence"], reviewed["evidence"])
        self.assertEqual(reviewed["status"], "review")

    def test_stale_wrong_task_or_missing_attempt_rejected(self):
        for task_id, attempt in (("T-9999", 2), ("T-0002", 1),
                                 ("T-0002", 3), ("T-0002", None),
                                 ("T-0002", True), ("T-0002", "2")):
            with self.subTest(task_id=task_id, attempt=attempt), self.assertRaises(ValueError):
                complete_task(self.task, taskId=task_id, dispatchId=attempt)
        without_attempt = {k: v for k, v in self.task.items() if k != "dispatchId"}
        with self.assertRaises(ValueError):
            complete_task(without_attempt, taskId="T-0002", dispatchId=2)

    def test_missing_or_changed_evidence_cannot_bypass_done_gate(self):
        for evidence in (None, [], [{"cmd": "check", "exit": 1, "output_tail": "OK"}],
                         [{"cmd": "check", "exit": 0, "output_tail": "failed"}]):
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                complete_task({**self.task, "evidence": evidence},
                              taskId="T-0002", dispatchId=2)

    def test_only_review_can_transition_to_done(self):
        for status in ("pending", "claimed", "doing", "blocked", "done"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                complete_task({**self.task, "status": status},
                              taskId="T-0002", dispatchId=2)
