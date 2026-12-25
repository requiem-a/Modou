from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from agentspec import TASK_FIELDS, TASK_STATUSES, read_task_card, validate_task_card


PREDICATE = {"cmd": "python3 -m unittest", "expect_contains": "OK"}


class TaskSchemaTests(unittest.TestCase):
    def card(self):
        return {"id": "T-0001", "title": "实现自动建票", "level": 2,
                "domain": "开发", "owner": "二级-开发-01", "parent": "T-0000",
                "deps": ["T-0002"], "status": "pending",
                "acceptance": [PREDICATE], "created_at": "2026-12-16T10:00:00Z",
                "auth": {"mode": "off", "rule_id": "explicit-instruction", "approved_by": "青木"}}

    def test_valid_schema_does_not_mutate_card(self):
        for status in TASK_STATUSES:
            for level, owner, parent in ((1, "一级-开发", "G-0000"),
                                         (2, "二级-开发-01", "T-0000")):
                with self.subTest(status=status, level=level):
                    card = self.card()
                    card.update(status=status, level=level, owner=owner, parent=parent,
                                deps=[], evidence=[])
                    if status == "done":
                        card["evidence"] = [{"cmd": predicate["cmd"], "exit": 0,
                                             "output_tail": "OK"}
                                            for predicate in card["acceptance"]]
                    before = deepcopy(card)
                    self.assertIsNone(validate_task_card(card))
                    self.assertEqual(card, before)

    def test_goal_schema_and_read_preserve_card(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            path = Path(directory) / "G-0001.json"
            card = self.card()
            card.update(id="G-0001", level=0, owner="主会话", parent=None, deps=[])
            before = deepcopy(card)
            self.assertIsNone(validate_task_card(card))
            self.assertEqual(card, before)
            path.write_text(json.dumps(card), encoding="utf-8")
            content = path.read_bytes()
            self.assertEqual(read_task_card(path), before)
            self.assertEqual(path.read_bytes(), content)

    def test_invalid_goal_identity_owner_and_parent_rejected(self):
        for changes in ({"id": "T-0001"}, {"id": "G-１２３４"},
                        {"id": "G-0001\n"}, {"level": 1}, {"level": 2},
                        {"owner": "一级-开发"}, {"owner": "二级-开发-01"},
                        {"parent": "T-0001"}, {"parent": "G-0002"}):
            with self.subTest(changes=changes):
                card = self.card()
                card.update(id="G-0001", level=0, owner="主会话", parent=None)
                card.update(changes)
                before = deepcopy(card)
                with self.assertRaises(ValueError):
                    validate_task_card(card)
                self.assertEqual(card, before)

    def test_level_one_requires_goal_parent_without_mutation(self):
        for parent in (None, False, 1, [], {}, "", "T-0000", "G-001",
                       "G-00001", "G-１２３４", "G-0001\n", "../G-0001"):
            with self.subTest(parent=parent):
                card = self.card()
                card.update(level=1, owner="一级-开发", parent=parent)
                before = deepcopy(card)
                with self.assertRaisesRegex(ValueError, "level 1 task parent"):
                    validate_task_card(card)
                self.assertEqual(card, before)

    def test_level_two_requires_task_parent_without_mutation(self):
        for parent in (None, False, 1, [], {}, "", "G-0000", "T-001",
                       "T-00001", "T-１２３４", "T-0001\n", "../T-0001"):
            with self.subTest(parent=parent):
                card = self.card()
                card["parent"] = parent
                before = deepcopy(card)
                with self.assertRaisesRegex(ValueError, "level 2 task parent"):
                    validate_task_card(card)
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
        card.update(status="done", acceptance=[{"cmd": "test A", "expect_contains": "passed"},
                    {"cmd": "test B", "expect_contains": "passed"}], evidence=[
            {"cmd": "test A", "exit": 0, "output_tail": "passed"},
            {"cmd": "test B", "exit": 0, "output_tail": "passed"},
        ])
        self.assertIsNone(validate_task_card(card))
        invalid = (
            None,
            [],
            [card["evidence"][0]],
            [card["evidence"][0], {**card["evidence"][1], "exit": 1}],
            [card["evidence"][0], {**card["evidence"][1], "cmd": "test C"}],
            [card["evidence"][0], {**card["evidence"][1], "output_tail": " "}],
            [card["evidence"][0], {**card["evidence"][1], "cmd": 1}],
        )
        for evidence in invalid:
            with self.subTest(evidence=evidence):
                candidate = deepcopy(card)
                candidate["evidence"] = evidence
                with self.assertRaisesRegex(ValueError, "evidence"):
                    validate_task_card(candidate)

    def test_legacy_acceptance_is_rejected_in_every_state_without_mutation(self):
        for status in TASK_STATUSES:
            for acceptance in (["测试通过"], ["测试通过", PREDICATE],
                               [PREDICATE, "测试通过"]):
                with self.subTest(status=status, acceptance=acceptance):
                    card = self.card()
                    card.update(status=status, acceptance=acceptance,
                                evidence=[{"acceptance": "测试通过", "command": "test",
                                           "exit_code": 0, "result": "OK"}])
                    before = deepcopy(card)
                    with self.assertRaisesRegex(ValueError, "acceptance predicate"):
                        validate_task_card(card)
                    self.assertEqual(card, before)

    def test_read_legacy_card_rejects_without_rewriting_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            path = Path(directory) / "T-0001.json"
            card = self.card()
            card["acceptance"] = ["测试通过"]
            path.write_text(json.dumps(card), encoding="utf-8")
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "acceptance predicate"):
                read_task_card(path)
            self.assertEqual(path.read_bytes(), before)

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
