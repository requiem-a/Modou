import unittest

from agentspec_core import validate_ticket_intent


class TicketIntentTests(unittest.TestCase):
    def test_valid_goal_and_acceptance(self):
        self.assertIsNone(validate_ticket_intent("修复自动化入口", ["测试通过"]))
        self.assertIsNone(validate_ticket_intent("目标", ["标准一", "标准二"]))

    def test_invalid_goal(self):
        for title in ("", " \t\n", "\u3000", None, True, 1, [], {}):
            with self.subTest(title=title):
                with self.assertRaises(ValueError):
                    validate_ticket_intent(title, ["完成"])

    def test_invalid_acceptance(self):
        for acceptance in (None, [], "完成", (), {}, True, [""], [" \t"],
                           ["\u3000"], [1], [True], ["完成", None]):
            with self.subTest(acceptance=acceptance):
                with self.assertRaises(ValueError):
                    validate_ticket_intent("目标", acceptance)

    def test_input_values_are_not_mutated(self):
        acceptance = [" 测试通过 ", "报告已生成"]
        self.assertIsNone(validate_ticket_intent(" 目标 ", acceptance))
        self.assertEqual(acceptance, [" 测试通过 ", "报告已生成"])
        acceptance.append(None)
        with self.assertRaises(ValueError):
            validate_ticket_intent("目标", acceptance)
        self.assertEqual(acceptance, [" 测试通过 ", "报告已生成", None])
