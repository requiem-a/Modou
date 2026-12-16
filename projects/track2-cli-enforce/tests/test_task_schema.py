from copy import deepcopy
import unittest

from agentspec import TASK_FIELDS, TASK_STATUSES, validate_task_card


class TaskSchemaTests(unittest.TestCase):
    def card(self):
        return {"id": "T-0001", "title": "实现自动建票", "level": 2,
                "domain": "开发", "owner": "二级-开发-01", "parent": "T-0000",
                "deps": ["T-0002"], "status": "pending",
                "acceptance": ["测试通过"], "created_at": "2026-12-16T10:00:00Z"}

    def test_valid_schema_does_not_mutate_card(self):
        for status in TASK_STATUSES:
            for level, owner, parent in ((1, "一级-开发", None),
                                         (2, "二级-开发-01", "T-0000")):
                with self.subTest(status=status, level=level):
                    card = self.card()
                    card.update(status=status, level=level, owner=owner, parent=parent,
                                deps=[], evidence=[])
                    if status == "done":
                        card["evidence"] = [{"acceptance": criterion,
                                             "command": "python3 -m unittest",
                                             "exit_code": 0, "result": "OK"}
                                            for criterion in card["acceptance"]]
                    before = deepcopy(card)
                    self.assertIsNone(validate_task_card(card))
                    self.assertEqual(card, before)

    def test_every_required_field_is_checked(self):
        for field in TASK_FIELDS:
            with self.subTest(field=field):
                card = self.card()
                card.pop(field)
                with self.assertRaisesRegex(ValueError, "missing task field: " + field):
                    validate_task_card(card)

    def test_non_object_cards_are_rejected(self):
        for value in (None, [], "task", 1, True):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "object"):
                validate_task_card(value)

    def test_done_requires_passing_evidence_for_each_acceptance(self):
        card = self.card()
        card.update(status="done", acceptance=["A", "B"], evidence=[
            {"acceptance": "A", "command": "test A", "exit_code": 0, "result": "passed"},
            {"acceptance": "B", "command": "test B", "exit_code": 0, "result": "passed"},
        ])
        self.assertIsNone(validate_task_card(card))
        invalid = (
            None,
            [],
            [card["evidence"][0]],
            [card["evidence"][0], {**card["evidence"][1], "exit_code": 1}],
            [card["evidence"][0], {**card["evidence"][1], "acceptance": "C"}],
            [card["evidence"][0], {**card["evidence"][1], "result": " "}],
            [card["evidence"][0], {**card["evidence"][1], "command": 1}],
        )
        for evidence in invalid:
            with self.subTest(evidence=evidence):
                candidate = deepcopy(card)
                candidate["evidence"] = evidence
                with self.assertRaisesRegex(ValueError, "evidence"):
                    validate_task_card(candidate)

    def test_invalid_field_values_are_rejected_without_mutation(self):
        invalid = {
            "id": (None, 1, "T-001", "T-00001", "T-0001\n", "T-１２３４"),
            "title": (None, 1, "", " \n"), "domain": (None, [], ""),
            "created_at": (None, 1, ""), "level": (True, False, 1.0, "2", 0, 3),
            "owner": (None, "主会话\n", "二级-开发-1", "一级-开 发"),
            "parent": (False, 1, "", "T-001"),
            "deps": (None, "T-0002", {}, [None], ["T-002"]),
            "status": (None, [], {}, "unknown", "DONE"),
            "acceptance": (None, [], "test", [""], [" \n"], [True]),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    card = self.card()
                    card[field] = value
                    before = deepcopy(card)
                    with self.assertRaises(ValueError):
                        validate_task_card(card)
                    self.assertEqual(card, before)
