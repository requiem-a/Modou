import unittest
from verification_template import VERIFY_TEMPLATE, validate_verify_template


class VerificationTemplateTests(unittest.TestCase):
    def test_canonical_template_covers_all_gates_and_feature_map(self):
        validate_verify_template(VERIFY_TEMPLATE)

    def test_missing_gate_or_safety_rule_is_rejected(self):
        for marker in ("## Doctor", "| Feature / acceptance |", "无证据不得报告完成",
                       "observe 只记录 would-accept", "不可逆动作先取得明确授权"):
            with self.subTest(marker=marker):
                with self.assertRaises(ValueError):
                    validate_verify_template(VERIFY_TEMPLATE.replace(marker, "removed", 1))


if __name__ == "__main__":
    unittest.main()
