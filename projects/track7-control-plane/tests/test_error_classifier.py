import unittest
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction
from http import HTTPStatus

from error_classifier import classify_status


class ErrorClassifierTests(unittest.TestCase):
    def test_int_enum_status_is_normalized_to_builtin_int(self):
        class Status(IntEnum):
            OK = 200

        result = classify_status(Status.OK)
        self.assertEqual(result, {"status": 200, "category": "ok", "retryable": False})
        self.assertIs(type(result["status"]), int)

    def test_stdlib_http_status_preserves_routing_and_normalizes_output(self):
        for status, code, category, retryable in (
            (HTTPStatus.UNAUTHORIZED, 401, "auth", False),
            (HTTPStatus.FORBIDDEN, 403, "auth", False),
            (HTTPStatus.REQUEST_TIMEOUT, 408, "timeout", True),
            (HTTPStatus.CONFLICT, 409, "conflict", False),
            (HTTPStatus.TOO_MANY_REQUESTS, 429, "rate_limit", True),
            (HTTPStatus.BAD_GATEWAY, 502, "gateway", True),
        ):
            with self.subTest(status=status):
                result = classify_status(status)
                self.assertEqual(result, {
                    "status": code, "category": category, "retryable": retryable,
                })
                self.assertIs(type(result["status"]), int)
                self.assertIs(type(result["retryable"]), bool)

    def test_known_statuses_have_structured_categories(self):
        self.assertEqual(classify_status(429), {"status": 429, "category": "rate_limit", "retryable": True})
        self.assertEqual(classify_status(401)["category"], "auth")

    def test_success_is_not_retryable(self):
        self.assertEqual(classify_status(204)["category"], "ok")
        self.assertFalse(classify_status(204)["retryable"])

    def test_returned_classification_mutation_does_not_affect_other_calls(self):
        for status, category, retryable in ((204, "ok", False), (429, "rate_limit", True)):
            with self.subTest(status=status):
                expected = {"status": status, "category": category, "retryable": retryable}
                modified = classify_status(status)
                retained = classify_status(status)
                self.assertEqual(modified, expected)
                modified.update(status=0, category="caller_modified", retryable=not retryable)
                self.assertEqual(retained, expected)
                self.assertEqual(classify_status(status), expected)
                self.assertEqual(classify_status(401), {
                    "status": 401, "category": "auth", "retryable": False,
                })
                self.assertEqual(retained, expected)

    def test_unknown_server_error_is_gateway(self):
        self.assertEqual(classify_status(599), {"status": 599, "category": "gateway", "retryable": True})

    def test_common_server_error_is_gateway(self):
        self.assertEqual(classify_status(500), {"status": 500, "category": "gateway", "retryable": True})

    def test_last_client_error_before_server_boundary_is_not_retryable(self):
        result = classify_status(499)
        self.assertEqual(result, {"status": 499, "category": "request", "retryable": False})

    def test_auth_error_is_not_retryable(self):
        self.assertEqual(classify_status(403), {"status": 403, "category": "auth", "retryable": False})

    def test_unauthorized_error_has_complete_non_retryable_result(self):
        self.assertEqual(classify_status(401), {"status": 401, "category": "auth", "retryable": False})

    def test_not_found_is_non_retryable_request_and_preserves_status(self):
        self.assertEqual(classify_status(404), {"status": 404, "category": "request", "retryable": False})

    def test_timeout_is_retryable(self):
        self.assertEqual(classify_status(408), {"status": 408, "category": "timeout", "retryable": True})

    def test_conflict_is_not_retryable(self):
        result = classify_status(409)
        self.assertEqual(result, {"status": 409, "category": "conflict", "retryable": False})

    def test_client_error_is_not_retryable(self):
        result = classify_status(422)
        self.assertEqual(result["category"], "request")
        self.assertFalse(result["retryable"])

    def test_invalid_status_types_rejected(self):
        for value in ("429", None, b"429", [429], {"status": 429}):
            with self.subTest(value=value):
                with self.assertRaises(TypeError) as error:
                    classify_status(value)
                self.assertEqual(str(error.exception), "status_code must be an integer")
        for value in (99, 600, -(10 ** 1000), 10 ** 1000):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as error:
                    classify_status(value)
                self.assertEqual(str(error.exception), "status_code outside HTTP range")

    def test_integer_convertible_object_is_rejected_without_conversion(self):
        conversions = []

        class ConvertibleStatus:
            def __int__(self):
                conversions.append("converted")
                return 429

        value = ConvertibleStatus()
        self.assertEqual(int(value), 429)
        self.assertEqual(conversions, ["converted"])
        conversions.clear()
        with self.assertRaisesRegex(TypeError, "^status_code must be an integer$"):
            classify_status(value)
        self.assertEqual(conversions, [])

    def test_boolean_is_not_accepted_as_status(self):
        with self.assertRaises(TypeError):
            classify_status(True)

    def test_boundary_status_codes_are_accepted(self):
        self.assertEqual(classify_status(100)["category"], "request")
        self.assertEqual(classify_status(599)["category"], "gateway")

    def test_success_range_boundaries_have_complete_non_retryable_results(self):
        for status, category in (
            (199, "request"), (200, "ok"), (399, "ok"), (400, "request"),
        ):
            with self.subTest(status=status):
                self.assertEqual(classify_status(status), {
                    "status": status, "category": category, "retryable": False,
                })

    def test_non_finite_status_is_rejected(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                classify_status(value)

    def test_boolean_status_does_not_reach_range_check(self):
        with self.assertRaises(TypeError):
            classify_status(False)

    def test_float_status_is_rejected_even_when_integral(self):
        with self.assertRaises(TypeError):
            classify_status(200.0)

    def test_non_integer_numeric_types_are_rejected(self):
        for value in (Decimal(200), Fraction(200, 1), Fraction(201, 2)):
            with self.subTest(value=value), self.assertRaises(TypeError):
                classify_status(value)


if __name__ == "__main__":
    unittest.main()
