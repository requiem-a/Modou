import json
import math
import unittest
from decimal import Decimal
from fractions import Fraction

from metrics_alert import AlertPolicy, evaluate_metrics


class MetricsAlertTests(unittest.TestCase):
    def test_low_metrics_emit_structured_alerts(self):
        result = evaluate_metrics(0.2, 0.1)
        self.assertFalse(result["ok"])
        self.assertEqual([item["code"] for item in result["alerts"]], ["tool_rate_low", "cache_rate_low"])
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_threshold_values_are_healthy(self):
        self.assertTrue(evaluate_metrics(0.8, 0.5)["ok"])

    def test_custom_threshold_equality_is_healthy(self):
        policy = AlertPolicy(min_tool_rate=0.3, min_cache_rate=0.7)
        result = evaluate_metrics(0.3, 0.7, policy)
        self.assertTrue(result["ok"])
        self.assertEqual(result["alerts"], [])

    def test_custom_threshold_endpoints_accept_equal_metrics(self):
        for tool_rate, cache_rate in ((0, 1), (1, 0)):
            with self.subTest(tool_rate=tool_rate, cache_rate=cache_rate):
                policy = AlertPolicy(min_tool_rate=tool_rate, min_cache_rate=cache_rate)
                result = evaluate_metrics(tool_rate, cache_rate, policy)
                self.assertEqual(result, {"ok": True, "invalid": [], "alerts": []})

    def test_metric_one_float_step_below_unit_threshold_alerts(self):
        value = math.nextafter(1.0, -math.inf)
        result = evaluate_metrics(value, 0, AlertPolicy(min_tool_rate=1, min_cache_rate=0))
        self.assertEqual(result["invalid"], [])
        self.assertEqual([item["code"] for item in result["alerts"]], ["tool_rate_low"])

    def test_value_below_zero_is_invalid_and_suppresses_other_alerts(self):
        value = math.nextafter(0.0, -math.inf)
        policy = AlertPolicy(min_tool_rate=0, min_cache_rate=0.5)
        result = evaluate_metrics(value, 0.1, policy)
        self.assertEqual(result["invalid"], ["tool_rate"])
        self.assertEqual(result["alerts"], [])
        self.assertFalse(result["ok"])

    def test_value_above_one_is_invalid_and_suppresses_other_alerts(self):
        value = math.nextafter(1.0, math.inf)
        policy = AlertPolicy(min_tool_rate=0.5, min_cache_rate=0)
        result = evaluate_metrics(value, 0, policy)
        self.assertEqual(result["invalid"], ["tool_rate"])
        self.assertEqual(result["alerts"], [])
        self.assertFalse(result["ok"])

    def test_cache_value_above_one_is_invalid_independently(self):
        value = math.nextafter(1.0, math.inf)
        policy = AlertPolicy(min_tool_rate=0.5, min_cache_rate=0.5)
        result = evaluate_metrics(0.1, value, policy)
        self.assertEqual(result["invalid"], ["cache_rate"])
        self.assertEqual(result["alerts"], [])

    def test_cache_value_below_zero_is_invalid_independently(self):
        value = math.nextafter(0.0, -math.inf)
        policy = AlertPolicy(min_tool_rate=0.5, min_cache_rate=0)
        result = evaluate_metrics(0.1, value, policy)
        self.assertEqual(result["invalid"], ["cache_rate"])
        self.assertEqual(result["alerts"], [])

    def test_one_float_step_below_custom_threshold_alerts(self):
        threshold = 0.3
        value = math.nextafter(threshold, -math.inf)
        result = evaluate_metrics(value, 0.7, AlertPolicy(min_tool_rate=threshold, min_cache_rate=0.7))
        self.assertFalse(result["ok"])
        self.assertEqual([item["code"] for item in result["alerts"]], ["tool_rate_low"])
        self.assertEqual(result["alerts"][0]["value"], value)

    def test_cache_one_float_step_below_custom_threshold_alerts(self):
        threshold = 0.7
        value = math.nextafter(threshold, -math.inf)
        result = evaluate_metrics(0.3, value, AlertPolicy(min_tool_rate=0.3, min_cache_rate=threshold))
        self.assertFalse(result["ok"])
        self.assertEqual([item["code"] for item in result["alerts"]], ["cache_rate_low"])
        self.assertEqual(result["alerts"][0]["value"], value)

    def test_out_of_range_values_are_invalid(self):
        result = evaluate_metrics(1.1, -0.1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["invalid"], ["tool_rate", "cache_rate"])

    def test_invalid_policy_rejected(self):
        with self.assertRaises(ValueError):
            AlertPolicy(min_tool_rate=2)

    def test_policy_thresholds_reject_invalid_types_and_adjacent_out_of_range_values(self):
        invalid_values = (
            None, "0.5", False, float("nan"), -math.inf,
            math.nextafter(0.0, -math.inf), math.nextafter(1.0, math.inf),
        )
        for field in ("min_tool_rate", "min_cache_rate"):
            for value in invalid_values:
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError) as error:
                        AlertPolicy(**{field: value})
                    self.assertEqual(str(error.exception), "thresholds must be between 0 and 1")

    def test_custom_policy_is_applied(self):
        result = evaluate_metrics(0.6, 0.7, AlertPolicy(min_tool_rate=0.5, min_cache_rate=0.8))
        self.assertEqual([item["code"] for item in result["alerts"]], ["cache_rate_low"])

    def test_falsey_policy_is_applied_instead_of_defaults(self):
        class FalseyPolicy(AlertPolicy):
            def __bool__(self):
                return False

        self.assertEqual(evaluate_metrics(0.85, 0.7), {
            "ok": True, "invalid": [], "alerts": [],
        })
        policy = FalseyPolicy(min_tool_rate=0.9, min_cache_rate=0.8)
        self.assertEqual(evaluate_metrics(0.85, 0.7, policy), {
            "ok": False, "invalid": [], "alerts": [
                {"metric": "tool_rate", "code": "tool_rate_low",
                 "value": 0.85, "threshold": 0.9},
                {"metric": "cache_rate", "code": "cache_rate_low",
                 "value": 0.7, "threshold": 0.8},
            ],
        })

    def test_explicit_policy_does_not_evaluate_its_truth_value(self):
        class RaisingPolicy(AlertPolicy):
            def __bool__(self):
                raise RuntimeError("policy truth value must not be evaluated")

        policy = RaisingPolicy(min_tool_rate=0.7, min_cache_rate=0.9)
        self.assertEqual(evaluate_metrics(0.85, 0.7, policy), {
            "ok": False, "invalid": [], "alerts": [
                {"metric": "cache_rate", "code": "cache_rate_low",
                 "value": 0.7, "threshold": 0.9},
            ],
        })
        self.assertEqual(evaluate_metrics(1, 1, policy), {
            "ok": True, "invalid": [], "alerts": [],
        })
        self.assertEqual(evaluate_metrics(0.85, 0.7, None), {
            "ok": True, "invalid": [], "alerts": [],
        })

    def test_boundary_zero_and_one_are_valid(self):
        self.assertFalse(evaluate_metrics(0, 1)["ok"])
        self.assertEqual(evaluate_metrics(0, 1)["invalid"], [])

    def test_alerts_preserve_metric_values_and_thresholds(self):
        result = evaluate_metrics(0.4, 0.4, AlertPolicy(min_tool_rate=0.5, min_cache_rate=0.6))
        self.assertEqual(result["alerts"][0]["value"], 0.4)
        self.assertEqual(result["alerts"][1]["threshold"], 0.6)

    def test_custom_policy_results_are_isolated_from_caller_mutation(self):
        policy = AlertPolicy(min_tool_rate=0.6, min_cache_rate=0.7)
        expected = {"ok": False, "invalid": [], "alerts": [
            {"metric": "tool_rate", "code": "tool_rate_low",
             "value": 0.4, "threshold": 0.6},
            {"metric": "cache_rate", "code": "cache_rate_low",
             "value": 0.5, "threshold": 0.7},
        ]}
        modified = evaluate_metrics(0.4, 0.5, policy)
        retained = evaluate_metrics(0.4, 0.5, policy)
        self.assertEqual(modified, expected)
        modified["ok"] = True
        modified["invalid"].append("caller_modified")
        modified["alerts"][0]["threshold"] = 0
        modified["alerts"][0]["code"] = "caller_modified"
        modified["alerts"].pop()
        self.assertEqual(retained, expected)
        subsequent = evaluate_metrics(0.4, 0.5, policy)
        self.assertEqual(subsequent, expected)
        self.assertEqual(evaluate_metrics(1, 1, policy), {
            "ok": True, "invalid": [], "alerts": [],
        })
        self.assertEqual(subsequent, expected)
        self.assertEqual((policy.min_tool_rate, policy.min_cache_rate), (0.6, 0.7))

    def test_invalid_metric_suppresses_threshold_alerts(self):
        result = evaluate_metrics(1.2, 0.1)
        self.assertEqual(result["invalid"], ["tool_rate"])
        self.assertEqual(result["alerts"], [])

    def test_non_finite_metrics_and_policy_are_rejected(self):
        for value in (float("nan"), math.inf, -math.inf):
            for tool_rate, cache_rate, invalid in (
                (value, 0.1, ["tool_rate"]),
                (0.1, value, ["cache_rate"]),
                (value, value, ["tool_rate", "cache_rate"]),
            ):
                with self.subTest(value=value, invalid=invalid):
                    result = evaluate_metrics(tool_rate, cache_rate)
                    expected = {"ok": False, "invalid": invalid, "alerts": []}
                    self.assertEqual(result, expected)
                    restored = json.loads(json.dumps(result, allow_nan=False))
                    self.assertEqual(restored, expected)
                    self.assertIs(restored["ok"], False)
        with self.assertRaises(ValueError):
            AlertPolicy(min_cache_rate=float("inf"))

    def test_boolean_metric_is_invalid(self):
        result = evaluate_metrics(True, 0.5)
        self.assertEqual(result["invalid"], ["tool_rate"])
        self.assertFalse(result["ok"])

    def test_missing_metric_values_are_structured_invalid_inputs(self):
        for tool_rate, cache_rate, expected in (
            (None, 0.5, ["tool_rate"]),
            (0.8, None, ["cache_rate"]),
            (None, None, ["tool_rate", "cache_rate"]),
        ):
            with self.subTest(tool_rate=tool_rate, cache_rate=cache_rate):
                result = evaluate_metrics(tool_rate, cache_rate)
                self.assertFalse(result["ok"])
                self.assertEqual(result["invalid"], expected)
                self.assertEqual(result["alerts"], [])

    def test_string_metric_values_are_structured_invalid_inputs(self):
        for tool_rate, cache_rate, expected in (
            ("0.7", 0.5, ["tool_rate"]),
            (0.8, "0.4", ["cache_rate"]),
            ("bad", "also-bad", ["tool_rate", "cache_rate"]),
        ):
            with self.subTest(tool_rate=tool_rate, cache_rate=cache_rate):
                result = evaluate_metrics(tool_rate, cache_rate)
                self.assertFalse(result["ok"])
                self.assertEqual(result["invalid"], expected)
                self.assertEqual(result["alerts"], [])

    def test_extremely_large_integer_metrics_are_structured_invalid(self):
        huge = 10 ** 1000
        result = evaluate_metrics(huge, 0.5)
        self.assertFalse(result["ok"])
        self.assertEqual(result["invalid"], ["tool_rate"])
        self.assertEqual(result["alerts"], [])

    def test_extremely_large_integer_policy_threshold_is_rejected(self):
        with self.assertRaises(ValueError):
            AlertPolicy(min_tool_rate=10 ** 1000)

    def test_nonstandard_numeric_types_are_structured_invalid_inputs(self):
        result = evaluate_metrics(Decimal("0.4"), Fraction(1, 2))
        self.assertFalse(result["ok"])
        self.assertEqual(result["invalid"], ["tool_rate", "cache_rate"])
        self.assertEqual(result["alerts"], [])
        with self.assertRaises(ValueError):
            AlertPolicy(min_cache_rate=Decimal("0.5"))

    def test_boolean_policy_threshold_is_rejected(self):
        with self.assertRaises(ValueError):
            AlertPolicy(min_tool_rate=True)


if __name__ == "__main__":
    unittest.main()
