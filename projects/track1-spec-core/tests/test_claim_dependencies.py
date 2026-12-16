import unittest

from agentspec_core import validate_claim_dependencies


class ClaimDependenciesTests(unittest.TestCase):
    def setUp(self):
        self.tasks = {
            "T-0001": {"id": "T-0001", "status": "done"},
            "T-0002": {"id": "T-0002", "status": "doing"},
        }

    def test_no_dependencies_and_all_done(self):
        self.assertIsNone(validate_claim_dependencies([], self.tasks))
        self.assertIsNone(validate_claim_dependencies(["T-0001"], self.tasks))
        self.assertIsNone(validate_claim_dependencies(["T-0001", "T-0001"], self.tasks))

    def test_missing_dependency_rejected(self):
        with self.assertRaisesRegex(ValueError, "不存在"):
            validate_claim_dependencies(["T-9999"], self.tasks)

    def test_completed_dependency_does_not_hide_unfinished_or_missing_one(self):
        for dependencies in (["T-0001", "T-0002"], ["T-0002", "T-0001"],
                             ["T-0001", "T-9999"]):
            with self.subTest(dependencies=dependencies):
                with self.assertRaises(ValueError):
                    validate_claim_dependencies(dependencies, self.tasks)

    def test_every_non_done_status_blocks_claim(self):
        for status in ("pending", "claimed", "doing", "review", "blocked", "unknown", None):
            with self.subTest(status=status):
                tasks = {"T-0001": {"id": "T-0001", "status": status}}
                with self.assertRaisesRegex(ValueError, "尚未 done"):
                    validate_claim_dependencies(["T-0001"], tasks)

    def test_malformed_arguments_or_dependency_ids_rejected(self):
        cases = ((None, self.tasks), ("T-0001", self.tasks), ([], None),
                 (["T-001"], self.tasks), ([1], self.tasks), ([None], self.tasks))
        for dependencies, tasks in cases:
            with self.subTest(dependencies=dependencies, tasks=tasks):
                with self.assertRaises(ValueError):
                    validate_claim_dependencies(dependencies, tasks)

    def test_dependency_record_must_be_an_object(self):
        for record in (None, "done", [], 1):
            with self.subTest(record=record):
                with self.assertRaisesRegex(ValueError, "不存在"):
                    validate_claim_dependencies(["T-0001"], {"T-0001": record})

    def test_dependency_record_identity_must_match_index_key(self):
        for record in ({"id": "T-0002", "status": "done"},
                       {"status": "done"}, {"id": None, "status": "done"}):
            with self.subTest(record=record):
                with self.assertRaisesRegex(ValueError, "id 不匹配"):
                    validate_claim_dependencies(["T-0001"], {"T-0001": record})

    def test_input_not_mutated(self):
        before = {key: value.copy() for key, value in self.tasks.items()}
        validate_claim_dependencies(["T-0001"], self.tasks)
        self.assertEqual(self.tasks, before)
