import unittest
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction

from adaptive_concurrency import AdaptiveConcurrency


class AdaptiveConcurrencyTests(unittest.TestCase):
    def test_int_enum_status_code_is_accepted_like_builtin_int(self):
        class Status(IntEnum):
            SUCCESS = 200

        ctl = AdaptiveConcurrency(current=1, maximum=2, quiet_window=0)
        event = ctl.observe(Status.SUCCESS, now=0)
        self.assertEqual(event["action"], "probe")
        self.assertEqual(event["before"], 1)
        self.assertEqual(event["current"], 2)

    def test_int_enum_rate_limit_uses_throttle_branch(self):
        class Status(IntEnum):
            RATE_LIMIT = 429

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        event = ctl.observe(Status.RATE_LIMIT, now=10)
        self.assertEqual(event, {"action": "throttle", "before": 8, "current": 4, "quiet_until": 15})

    def test_int_enum_server_error_holds_during_quiet_window(self):
        class Status(IntEnum):
            SERVER_ERROR = 503

        ctl = AdaptiveConcurrency(current=4, maximum=8, quiet_window=10)
        ctl.observe(429, now=5)
        event = ctl.observe(Status.SERVER_ERROR, now=10)
        self.assertEqual(event, {"action": "hold", "before": 2, "current": 2, "quiet_until": 15})

    def test_int_enum_success_probes_after_quiet_window(self):
        class Status(IntEnum):
            SUCCESS = 200

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status.SUCCESS, now=15)
        self.assertEqual(event, {"action": "probe", "before": 1, "current": 2, "quiet_until": 15})

    def test_int_enum_client_error_holds_after_quiet_window(self):
        class Status(IntEnum):
            BAD_REQUEST = 400

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status.BAD_REQUEST, now=15)
        self.assertEqual(event, {"action": "hold", "before": 1, "current": 1, "quiet_until": 15})

    def test_int_enum_status_399_probes_after_quiet_window(self):
        class Status(IntEnum):
            REDIRECT = 399

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status.REDIRECT, now=15)
        self.assertEqual(event, {"action": "probe", "before": 1, "current": 2, "quiet_until": 15})

    def test_int_enum_status_100_probes_after_quiet_window(self):
        class Status(IntEnum):
            CONTINUE = 100

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status.CONTINUE, now=15)
        self.assertEqual(event, {"action": "probe", "before": 1, "current": 2, "quiet_until": 15})

    def test_int_enum_status_599_holds_after_quiet_window(self):
        class Status(IntEnum):
            SERVER_LIMIT = 599

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status.SERVER_LIMIT, now=15)
        self.assertEqual(event, {"action": "hold", "before": 1, "current": 1, "quiet_until": 15})

    def test_int_enum_status_600_is_rejected_without_state_change(self):
        class Status(IntEnum):
            OUT_OF_RANGE = 600

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status.OUT_OF_RANGE, now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_int_enum_status_99_is_rejected_without_state_change(self):
        class Status(IntEnum):
            BELOW_RANGE = 99

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status.BELOW_RANGE, now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_boolean_status_is_rejected_without_state_change(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(TypeError):
            ctl.observe(True, now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_string_status_is_rejected_without_state_change(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(TypeError):
            ctl.observe("429", now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_nonstandard_numeric_status_is_rejected_without_state_change(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        for value in (Decimal(429), Fraction(429, 1)):
            with self.subTest(value=value), self.assertRaises(TypeError):
                ctl.observe(value, now=11)
            self.assertEqual(ctl.snapshot(), before)

    def test_none_status_is_rejected_without_state_change(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(TypeError):
            ctl.observe(None, now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_object_status_is_rejected_without_state_change(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(TypeError):
            ctl.observe(object(), now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_custom_int_subclass_status_is_accepted(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=1, maximum=2, quiet_window=0)
        event = ctl.observe(Status(200), now=0)
        self.assertEqual(event, {"action": "probe", "before": 1, "current": 2, "quiet_until": 0.0})

    def test_plain_custom_int_subclass_status_range_and_recovery(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, maximum=6, quiet_window=2)
        limited = ctl.observe(Status(429), now=3)
        self.assertEqual(limited["action"], "throttle")
        self.assertEqual(limited["quiet_until"], 5)
        recovered = ctl.observe(Status(200), now=5)
        self.assertEqual(recovered["action"], "probe")
        self.assertEqual(recovered["current"], 3)

    def test_plain_custom_int_subclass_http_range_endpoints_are_accepted(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=0)
        lower = ctl.observe(Status(100), now=1)
        upper = ctl.observe(Status(599), now=2)
        self.assertEqual(lower["action"], "probe")
        self.assertEqual(upper["action"], "hold")
        self.assertEqual(upper["current"], 3)

    def test_plain_custom_int_subclass_repeated_throttle_then_deadline_recovery(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=3)
        first = ctl.observe(Status(429), now=1)
        second = ctl.observe(Status(429), now=4)
        early = ctl.observe(Status(200), now=6)
        recovered = ctl.observe(Status(200), now=7)
        self.assertEqual([first["current"], second["current"]], [4, 2])
        self.assertEqual(second["quiet_until"], 7)
        self.assertEqual(early["action"], "hold")
        self.assertEqual(recovered["action"], "probe")
        self.assertEqual(recovered["current"], 3)

    def test_rate_limit_at_deadline_refreshes_quiet_window_and_throttles(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, maximum=8, quiet_window=5)
        first = ctl.observe(Status(429), now=10)
        second = ctl.observe(Status(429), now=15)
        self.assertEqual(first["quiet_until"], 15)
        self.assertEqual(second["action"], "throttle")
        self.assertEqual(second["current"], 1)
        self.assertEqual(second["quiet_until"], 20)
        self.assertEqual(ctl.observe(Status(200), now=19)["action"], "hold")
        self.assertEqual(ctl.observe(Status(200), now=20)["action"], "probe")

    def test_repeated_deadline_rate_limit_matches_plain_integer_behavior(self):
        class Status(int):
            pass

        subclass_ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        integer_ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        subclass_events = [
            subclass_ctl.observe(Status(429), now=10),
            subclass_ctl.observe(Status(429), now=15),
            subclass_ctl.observe(Status(200), now=20),
        ]
        integer_events = [
            integer_ctl.observe(429, now=10),
            integer_ctl.observe(429, now=15),
            integer_ctl.observe(200, now=20),
        ]
        self.assertEqual(subclass_events, integer_events)

    def test_custom_int_subclass_rate_limit_uses_throttle_branch(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        event = ctl.observe(Status(429), now=10)
        self.assertEqual(event, {"action": "throttle", "before": 8, "current": 4, "quiet_until": 15})

    def test_custom_int_subclass_server_error_holds_in_quiet_window(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, quiet_window=10)
        ctl.observe(429, now=5)
        event = ctl.observe(Status(503), now=10)
        self.assertEqual(event, {"action": "hold", "before": 2, "current": 2, "quiet_until": 15})

    def test_custom_int_subclass_success_probes_after_quiet_window(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(200), now=15)
        self.assertEqual(event, {"action": "probe", "before": 1, "current": 2, "quiet_until": 15})

    def test_custom_int_subclass_client_error_holds_after_quiet_window(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(400), now=15)
        self.assertEqual(event, {"action": "hold", "before": 1, "current": 1, "quiet_until": 15})

    def test_custom_status_threshold_comparison_controls_recovery_branch(self):
        class Status(int):
            def __lt__(self, other):
                return other == 400

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(400), now=15)
        self.assertEqual(event["action"], "probe")
        self.assertEqual(event["current"], 2)

    def test_custom_status_threshold_comparison_exception_is_atomic(self):
        class Status(int):
            def __lt__(self, other):
                if other == 400:
                    raise ArithmeticError("recovery threshold comparison failed")
                return False

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "recovery threshold comparison failed"):
            ctl.observe(Status(400), now=15)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=15)["action"], "probe")

    def test_custom_status_threshold_truth_conversion_exception_is_atomic(self):
        class InvalidTruth:
            def __bool__(self):
                raise ArithmeticError("threshold truth conversion failed")

        class Status(int):
            def __lt__(self, other):
                if other == 400:
                    return InvalidTruth()
                return False

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "threshold truth conversion failed"):
            ctl.observe(Status(400), now=15)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=15)["action"], "probe")

    def test_custom_status_threshold_truth_is_evaluated_once(self):
        class MutableTruth:
            calls = 0

            def __bool__(self):
                self.calls += 1
                return self.calls == 1

        result = MutableTruth()

        class Status(int):
            def __lt__(self, other):
                if other == 400:
                    return result
                return False

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(400), now=15)
        self.assertEqual(event["action"], "probe")
        self.assertEqual(event["current"], 2)
        self.assertEqual(result.calls, 1)

    def test_status_range_truth_result_is_evaluated_once(self):
        class MutableTruth:
            calls = 0

            def __bool__(self):
                self.calls += 1
                return False

        result = MutableTruth()

        class Status(int):
            def __lt__(self, other):
                if other == 100:
                    return result
                return False

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(599), now=15)
        self.assertEqual(event["action"], "hold")
        self.assertEqual(result.calls, 1)

    def test_status_upper_bound_truth_result_is_evaluated_once(self):
        class MutableTruth:
            calls = 0

            def __bool__(self):
                self.calls += 1
                return False

        result = MutableTruth()

        class Status(int):
            def __gt__(self, other):
                if other == 599:
                    return result
                return False

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(599), now=15)
        self.assertEqual(event["action"], "hold")
        self.assertEqual(result.calls, 1)

    def test_status_range_validation_short_circuits_after_lower_bound(self):
        calls = []

        class Truth:
            def __bool__(self):
                calls.append("truth")
                return True

        class Status(int):
            def __lt__(self, other):
                if other == 100:
                    calls.append("lower")
                    return Truth()
                return other == 400

            def __gt__(self, other):
                calls.append("upper")
                raise AssertionError("upper comparison must be skipped")

        ctl = AdaptiveConcurrency(current=4)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ValueError, "outside HTTP range"):
            ctl.observe(Status(200), now=1)
        self.assertEqual(calls, ["lower", "truth"])
        self.assertEqual(ctl.snapshot(), before)

    def test_status_range_validation_checks_upper_bound_after_false_lower(self):
        calls = []

        class Truth:
            def __bool__(self):
                calls.append("lower_truth")
                return False

        class Status(int):
            def __lt__(self, other):
                if other == 100:
                    calls.append("lower")
                    return Truth()
                return other == 400

            def __gt__(self, other):
                calls.append("upper")
                return False

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(200), now=15)
        self.assertEqual(event["action"], "probe")
        self.assertEqual(calls, ["lower", "lower_truth", "upper"])

    def test_status_range_validation_rejects_true_upper_result_atomically(self):
        calls = []

        class Truth:
            def __bool__(self):
                calls.append("upper_truth")
                return True

        class Status(int):
            def __lt__(self, other):
                if other == 100:
                    calls.append("lower")
                    return False
                return False

            def __gt__(self, other):
                calls.append("upper")
                return Truth()

        ctl = AdaptiveConcurrency(current=4)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ValueError, "outside HTTP range"):
            ctl.observe(Status(200), now=1)
        self.assertEqual(calls, ["lower", "upper", "upper_truth"])
        self.assertEqual(ctl.snapshot(), before)

    def test_upper_bound_truth_error_preserves_state_and_clock(self):
        class InvalidTruth:
            def __bool__(self):
                raise ArithmeticError("upper-bound truth failed")

        class Status(int):
            def __lt__(self, other):
                if other == 100:
                    return False
                return False

            def __gt__(self, other):
                if other == 599:
                    return InvalidTruth()
                return False

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=5)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "upper-bound truth failed"):
            ctl.observe(Status(200), now=10)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=5)["action"], "probe")

    def test_status_lower_bound_truth_error_short_circuits_upper_comparison(self):
        calls = []

        class InvalidTruth:
            def __bool__(self):
                calls.append("lower_truth")
                raise ArithmeticError("lower bound truth failed")

        class Status(int):
            def __lt__(self, other):
                calls.append("lower")
                return InvalidTruth()

            def __gt__(self, other):
                calls.append("upper")
                raise AssertionError("upper comparison must not run")

        ctl = AdaptiveConcurrency(current=4)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "lower bound truth failed"):
            ctl.observe(Status(200), now=1)
        self.assertEqual(calls, ["lower", "lower_truth"])
        self.assertEqual(ctl.snapshot(), before)

    def test_status_lower_bound_truth_error_preserves_state_and_clock(self):
        class InvalidTruth:
            def __bool__(self):
                raise ArithmeticError("status lower-bound truth failed")

        class Status(int):
            def __lt__(self, other):
                if other == 100:
                    return InvalidTruth()
                return False

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=5)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "status lower-bound truth failed"):
            ctl.observe(Status(200), now=10)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=5)["action"], "probe")

    def test_status_upper_bound_truth_error_preserves_state_and_clock(self):
        class InvalidTruth:
            def __bool__(self):
                raise ArithmeticError("status upper-bound truth failed")

        class Status(int):
            def __gt__(self, other):
                if other == 599:
                    return InvalidTruth()
                return False

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=5)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "status upper-bound truth failed"):
            ctl.observe(Status(200), now=10)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=5)["action"], "probe")

    def test_custom_int_subclass_399_probes_after_quiet_window(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(399), now=15)
        self.assertEqual(event, {"action": "probe", "before": 1, "current": 2, "quiet_until": 15})

    def test_custom_int_subclass_100_probes_after_quiet_window(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(100), now=15)
        self.assertEqual(event, {"action": "probe", "before": 1, "current": 2, "quiet_until": 15})

    def test_custom_int_subclass_599_holds_after_quiet_window(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=4, quiet_window=5)
        ctl.observe(429, now=10)
        event = ctl.observe(Status(599), now=15)
        self.assertEqual(event, {"action": "hold", "before": 1, "current": 1, "quiet_until": 15})

    def test_custom_int_subclass_600_is_rejected_without_state_change(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status(600), now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_status_range_comparison_exception_preserves_state_and_clock(self):
        class RaisingStatus(int):
            def __lt__(self, other):
                raise ArithmeticError("status comparison failed")

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=5)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "status comparison failed"):
            ctl.observe(RaisingStatus(200), now=10)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=5)["action"], "probe")

    def test_status_upper_bound_comparison_exception_preserves_state_and_clock(self):
        class RaisingStatus(int):
            def __lt__(self, other):
                return False

            def __gt__(self, other):
                raise ArithmeticError("status upper-bound comparison failed")

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=5)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "status upper-bound comparison failed"):
            ctl.observe(RaisingStatus(200), now=10)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=5)["action"], "probe")

    def test_rate_limit_equality_exception_preserves_state_and_clock(self):
        class RaisingStatus(int):
            def __eq__(self, other):
                raise ArithmeticError("status equality failed")

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=5)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "status equality failed"):
            ctl.observe(RaisingStatus(429), now=10)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=5)["action"], "probe")

    def test_stateful_rate_limit_equality_is_evaluated_once(self):
        class StatefulStatus(int):
            comparisons = 0

            def __eq__(self, other):
                self.comparisons += 1
                return self.comparisons == 1

        status = StatefulStatus(429)
        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        event = ctl.observe(status, now=10)
        self.assertEqual(event["action"], "throttle")
        self.assertEqual(event["current"], 4)
        self.assertEqual(event["quiet_until"], 15)
        self.assertEqual(status.comparisons, 1)

    def test_rate_limit_equality_truth_error_preserves_state_and_clock(self):
        class InvalidTruth:
            def __bool__(self):
                raise ArithmeticError("equality truth conversion failed")

        class Status(int):
            def __eq__(self, other):
                return InvalidTruth()

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=5)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "equality truth conversion failed"):
            ctl.observe(Status(429), now=10)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=5)["action"], "probe")

    def test_false_custom_equality_skips_rate_limit_branch(self):
        class Status(int):
            def __eq__(self, other):
                return False

        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        before = ctl.snapshot()
        event = ctl.observe(Status(429), now=10)
        self.assertEqual(event["action"], "hold")
        self.assertEqual(ctl.snapshot(), before)
        limited = ctl.observe(429, now=10)
        self.assertEqual(limited["action"], "throttle")
        self.assertEqual(limited["current"], 4)
        self.assertEqual(limited["quiet_until"], 15)

    def test_custom_int_subclass_99_is_rejected_without_state_change(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status(99), now=11)
        self.assertEqual(ctl.snapshot(), before)

    def test_custom_int_subclass_repeated_equal_time_is_stable(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=2, quiet_window=0)
        first = ctl.observe(Status(200), now=3)
        second = ctl.observe(Status(200), now=3)
        self.assertEqual(first, {"action": "hold", "before": 2, "current": 2, "quiet_until": 0.0})
        self.assertEqual(second, first)

    def test_custom_int_subclass_incrementing_times_recover_stepwise(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=1, maximum=3, quiet_window=0)
        events = [ctl.observe(Status(200), now=t) for t in (1, 2, 3)]
        self.assertEqual([event["action"] for event in events], ["probe", "probe", "hold"])
        self.assertEqual([event["current"] for event in events], [2, 3, 3])

    def test_custom_int_subclass_alternating_throttle_and_success_stays_in_bounds(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(minimum=2, maximum=8, current=8, quiet_window=1)
        observations = [(Status(429), 0), (Status(200), 1), (Status(429), 2), (Status(200), 3)]
        events = [ctl.observe(status, now=now) for status, now in observations]
        self.assertEqual([event["action"] for event in events], ["throttle", "probe", "throttle", "probe"])
        self.assertTrue(all(2 <= event["current"] <= 8 for event in events))

    def test_custom_int_subclass_repeated_rate_limits_refresh_deadline(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        first = ctl.observe(Status(429), now=10)
        second = ctl.observe(Status(429), now=12)
        self.assertEqual(first["quiet_until"], 15)
        self.assertEqual(second["quiet_until"], 17)
        self.assertEqual(second["current"], 2)

    def test_custom_int_subclass_equal_time_rate_limits_are_idempotent(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        first = ctl.observe(Status(429), now=10)
        second = ctl.observe(Status(429), now=10)
        self.assertEqual(first, {"action": "throttle", "before": 8, "current": 4, "quiet_until": 15})
        self.assertEqual(second, {"action": "throttle", "before": 4, "current": 2, "quiet_until": 15})

    def test_custom_int_subclass_success_at_same_time_stays_in_quiet_hold(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        event = ctl.observe(Status(200), now=10)
        self.assertEqual(event, {"action": "hold", "before": 4, "current": 4, "quiet_until": 15})

    def test_custom_int_subclass_server_error_at_same_time_stays_in_quiet_hold(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        event = ctl.observe(Status(503), now=10)
        self.assertEqual(event, {"action": "hold", "before": 4, "current": 4, "quiet_until": 15})

    def test_custom_int_subclass_client_error_at_same_time_stays_in_quiet_hold(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        event = ctl.observe(Status(400), now=10)
        self.assertEqual(event, {"action": "hold", "before": 4, "current": 4, "quiet_until": 15})

    def test_custom_int_subclass_399_at_same_time_stays_in_quiet_hold(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        event = ctl.observe(Status(399), now=10)
        self.assertEqual(event, {"action": "hold", "before": 4, "current": 4, "quiet_until": 15})

    def test_custom_int_subclass_399_at_deadline_probes(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        event = ctl.observe(Status(399), now=15)
        self.assertEqual(event, {"action": "probe", "before": 4, "current": 5, "quiet_until": 15})

    def test_custom_int_subclass_400_at_deadline_holds(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        event = ctl.observe(Status(400), now=15)
        self.assertEqual(event, {"action": "hold", "before": 4, "current": 4, "quiet_until": 15})

    def test_custom_int_subclass_success_at_deadline_respects_maximum(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        ctl.current = 8
        event = ctl.observe(Status(200), now=15)
        self.assertEqual(event, {"action": "hold", "before": 8, "current": 8, "quiet_until": 15})

    def test_custom_int_subclass_successes_at_maximum_are_stable(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=2, quiet_window=0)
        first = ctl.observe(Status(200), now=1)
        second = ctl.observe(Status(200), now=2)
        self.assertEqual(first, {"action": "hold", "before": 2, "current": 2, "quiet_until": 0.0})
        self.assertEqual(second, first)

    def test_custom_int_subclass_rate_limits_respect_unit_minimum(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(minimum=1, maximum=4, current=1, quiet_window=0)
        events = [ctl.observe(Status(429), now=now) for now in range(3)]
        self.assertTrue(all(event["action"] == "throttle" for event in events))
        self.assertEqual([event["current"] for event in events], [1, 1, 1])

    def test_custom_int_subclass_rate_limits_respect_non_unit_minimum(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(minimum=3, maximum=8, current=3, quiet_window=2)
        events = [ctl.observe(Status(429), now=now) for now in range(3)]
        self.assertEqual([event["current"] for event in events], [3, 3, 3])
        self.assertEqual([event["quiet_until"] for event in events], [2, 3, 4])

    def test_custom_int_subclass_fixed_bounds_stay_fixed(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(minimum=3, maximum=3, current=3, quiet_window=1)
        throttled = ctl.observe(Status(429), now=0)
        recovered = ctl.observe(Status(200), now=1)
        self.assertEqual(throttled["current"], 3)
        self.assertEqual(recovered["current"], 3)
        self.assertEqual(recovered["action"], "hold")

    def test_custom_int_subclass_sequence_has_contiguous_before_current(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(minimum=1, maximum=8, current=6, quiet_window=1)
        observations = [(Status(429), 0), (Status(200), 1), (Status(503), 2), (Status(200), 3)]
        events = [ctl.observe(status, now=now) for status, now in observations]
        for previous, current in zip(events, events[1:]):
            self.assertEqual(current["before"], previous["current"])
        self.assertEqual([event["current"] for event in events], [3, 4, 4, 5])

    def test_custom_int_subclass_sequence_keeps_quiet_deadline_monotonic(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(minimum=1, maximum=8, current=8, quiet_window=3)
        observations = [(Status(429), 1), (Status(429), 2), (Status(200), 4), (Status(429), 5)]
        events = [ctl.observe(status, now=now) for status, now in observations]
        deadlines = [event["quiet_until"] for event in events]
        self.assertEqual(deadlines, [4, 5, 5, 8])
        self.assertEqual(deadlines, sorted(deadlines))

    def test_custom_int_subclass_sequence_stays_within_capacity_bounds(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(minimum=2, maximum=6, current=4, quiet_window=2)
        observations = [(Status(code), now) for code, now in
                        [(429, 0), (200, 1), (200, 2), (503, 3), (429, 4), (200, 6), (200, 7)]]
        events = [ctl.observe(status, now=now) for status, now in observations]
        self.assertTrue(all(2 <= event["current"] <= 6 for event in events))
        self.assertEqual(events[-1]["current"], 4)

    def test_custom_int_subclass_rate_limit_then_backwards_time_is_atomic(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=8, maximum=8, quiet_window=5)
        ctl.observe(Status(429), now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status(200), now=9)
        self.assertEqual(ctl.snapshot(), before)
        resumed = ctl.observe(Status(200), now=15)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(resumed["current"], 5)

    def test_custom_int_subclass_boolean_clock_is_rejected_atomically(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(Status(429), now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status(200), now=True)
        self.assertEqual(ctl.snapshot(), before)

    def test_custom_int_subclass_non_finite_clocks_are_rejected_atomically(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(Status(429), now=10)
        before = ctl.snapshot()
        for now in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(now=now), self.assertRaises(ValueError):
                ctl.observe(Status(200), now=now)
            self.assertEqual(ctl.snapshot(), before)

    def test_custom_int_subclass_unrepresentable_clock_is_rejected_atomically(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(Status(429), now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status(200), now=10 ** 1000)
        self.assertEqual(ctl.snapshot(), before)
        resumed = ctl.observe(Status(200), now=15)
        self.assertEqual(resumed["action"], "probe")

    def test_custom_int_subclass_float_conversion_failure_is_atomic(self):
        class UnconvertibleInt(int):
            def __float__(self):
                raise ValueError("clock conversion failed")

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ValueError, "now must be a finite number"):
            ctl.observe(200, now=UnconvertibleInt(11))
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=10)["action"], "hold")
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=14)["action"], "hold")
        self.assertEqual(ctl.snapshot(), before)
        resumed = ctl.observe(200, now=15)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(resumed["current"], 3)
        self.assertEqual(resumed["quiet_until"], 15)

    def test_custom_int_subclass_backwards_float_clock_is_rejected_atomically(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(Status(429), now=10.0)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(Status(200), now=9.5)
        self.assertEqual(ctl.snapshot(), before)
        resumed = ctl.observe(Status(200), now=15.0)
        self.assertEqual(resumed["action"], "probe")

    def test_custom_int_subclass_equal_float_clock_is_accepted(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=1, maximum=3, quiet_window=0)
        first = ctl.observe(Status(200), now=5.0)
        second = ctl.observe(Status(200), now=5.0)
        self.assertEqual([first["action"], second["action"]], ["probe", "probe"])
        self.assertEqual(ctl.current, 3)

    def test_custom_int_subclass_accepts_negative_finite_clock(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=2, maximum=3, quiet_until=-2, quiet_window=1)
        event = ctl.observe(Status(200), now=-1)
        self.assertEqual(event, {"action": "probe", "before": 2, "current": 3, "quiet_until": -2})

    def test_custom_int_subclass_recovers_from_negative_deadline(self):
        class Status(int):
            pass

        ctl = AdaptiveConcurrency(current=1, maximum=3, quiet_until=-2, quiet_window=1)
        event = ctl.observe(Status(200), now=-2)
        self.assertEqual(event["action"], "probe")
        self.assertEqual(event["current"], 2)
        self.assertEqual(event["quiet_until"], -2)

    def test_429_halves_and_opens_quiet_window(self):
        ctl = AdaptiveConcurrency(minimum=1, maximum=8, current=8, quiet_window=10)
        event = ctl.observe(429, now=5)
        self.assertEqual(event["action"], "throttle")
        self.assertEqual(ctl.current, 4)
        self.assertEqual(ctl.quiet_until, 15)

    def test_quiet_window_blocks_probe_then_recovers(self):
        ctl = AdaptiveConcurrency(maximum=4, current=2, quiet_window=10)
        ctl.observe(429, now=0)
        self.assertEqual(ctl.observe(200, now=9)["action"], "hold")
        self.assertEqual(ctl.observe(200, now=10)["action"], "probe")
        self.assertEqual(ctl.current, 2)

    def test_invalid_bounds_rejected(self):
        with self.assertRaises(ValueError):
            AdaptiveConcurrency(minimum=3, maximum=2)

    def test_maximum_is_a_hard_cap(self):
        ctl = AdaptiveConcurrency(maximum=2, current=2, quiet_window=0)
        event = ctl.observe(200, now=1)
        self.assertEqual(event["action"], "hold")
        self.assertEqual(ctl.current, 2)

    def test_recovery_status_boundary_399_probes_and_400_holds(self):
        ctl = AdaptiveConcurrency(maximum=4, current=1, quiet_window=0)
        probe = ctl.observe(399, now=1)
        hold = ctl.observe(400, now=2)
        self.assertEqual(probe["action"], "probe")
        self.assertEqual(probe["current"], 2)
        self.assertEqual(hold["action"], "hold")
        self.assertEqual(hold["current"], 2)

    def test_recovery_at_maximum_holds_and_preserves_quiet_deadline(self):
        ctl = AdaptiveConcurrency(maximum=4, current=4, quiet_until=7, quiet_window=5)
        event = ctl.observe(200, now=7)
        self.assertEqual(event, {"action": "hold", "before": 4, "current": 4, "quiet_until": 7})
        self.assertEqual(ctl.quiet_until, 7)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=6)
        self.assertEqual(ctl.snapshot(), before)

    def test_repeated_observation_at_capacity_with_equal_time_is_stable(self):
        ctl = AdaptiveConcurrency(maximum=2, current=2, quiet_until=3)
        first = ctl.observe(200, now=3)
        second = ctl.observe(200, now=3)
        self.assertEqual(first, {"action": "hold", "before": 2, "current": 2, "quiet_until": 3})
        self.assertEqual(second, first)

    def test_mixed_rate_limit_and_recovery_sequence_stays_within_bounds(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=8, current=4, quiet_window=2)
        observations = [(429, 0), (200, 1), (200, 2), (503, 3), (429, 4), (200, 5), (200, 6), (200, 7), (429, 8), (200, 10), (200, 11), (200, 12), (200, 13), (200, 14), (200, 15)]
        expected_before = ctl.current
        visited = {expected_before}
        for status_code, now in observations:
            event = ctl.observe(status_code, now=now)
            self.assertEqual(event["before"], expected_before)
            self.assertGreaterEqual(event["current"], ctl.minimum)
            self.assertLessEqual(event["current"], ctl.maximum)
            expected_before = event["current"]
            visited.add(ctl.current)
        self.assertIn(ctl.minimum, visited)
        self.assertIn(ctl.maximum, visited)
        self.assertEqual(ctl.current, ctl.maximum)

    def test_snapshot_tracks_runtime_state(self):
        ctl = AdaptiveConcurrency(maximum=4, current=3, quiet_window=5)
        ctl.observe(429, now=10)
        self.assertEqual(ctl.snapshot(), {"minimum": 1, "maximum": 4, "current": 1, "quiet_until": 15})

    def test_snapshot_mutation_does_not_change_bounds_or_recovery(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=4, current=4, quiet_window=5)
        ctl.observe(429, now=10)
        retained = ctl.snapshot()
        modified = ctl.snapshot()
        modified.update(minimum=0, maximum=99, current=99, quiet_until=0)
        self.assertEqual(ctl.snapshot(), {
            "minimum": 2, "maximum": 4, "current": 2, "quiet_until": 15,
        })
        self.assertEqual(ctl.observe(429, now=11), {
            "action": "throttle", "before": 2, "current": 2, "quiet_until": 16,
        })
        modified = ctl.snapshot()
        modified.clear()
        for now, action, before, current in (
            (15, "hold", 2, 2), (16, "probe", 2, 3),
            (16, "probe", 3, 4), (16, "hold", 4, 4),
        ):
            with self.subTest(now=now, action=action, current=current):
                self.assertEqual(ctl.observe(200, now=now), {
                    "action": action, "before": before, "current": current,
                    "quiet_until": 16,
                })
                self.assertEqual(ctl.snapshot(), {
                    "minimum": 2, "maximum": 4, "current": current, "quiet_until": 16,
                })
        self.assertEqual(retained, {
            "minimum": 2, "maximum": 4, "current": 2, "quiet_until": 15,
        })

    def test_returned_event_mutation_does_not_change_controller_recovery(self):
        ctl = AdaptiveConcurrency(maximum=4, current=4, quiet_window=5)
        limited = ctl.observe(429, now=10)
        before = ctl.snapshot()
        self.assertEqual(limited, {
            "action": "throttle", "before": 4, "current": 2, "quiet_until": 15,
        })
        limited.update(action="probe", before=100, current=100, quiet_until=0)
        self.assertEqual(ctl.snapshot(), before)
        held = ctl.observe(200, now=14)
        self.assertEqual(held, {
            "action": "hold", "before": 2, "current": 2, "quiet_until": 15,
        })
        self.assertEqual(ctl.snapshot(), before)
        held.clear()
        recovered = ctl.observe(200, now=15)
        self.assertEqual(recovered, {
            "action": "probe", "before": 2, "current": 3, "quiet_until": 15,
        })
        recovered["current"] = 0
        recovered["quiet_until"] = 100
        self.assertEqual(ctl.snapshot(), {
            "minimum": 1, "maximum": 4, "current": 3, "quiet_until": 15,
        })
        self.assertEqual(ctl.observe(200, now=16), {
            "action": "probe", "before": 3, "current": 4, "quiet_until": 15,
        })

    def test_non_success_during_quiet_window_holds_state(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=10)
        ctl.observe(429, now=0)
        event = ctl.observe(503, now=5)
        self.assertEqual(event["action"], "hold")
        self.assertEqual(ctl.current, 2)

    def test_server_error_after_quiet_window_holds_capacity_and_advances_clock(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=0)
        event = ctl.observe(503, now=6)
        self.assertEqual(event["action"], "hold")
        self.assertEqual(ctl.current, 2)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=5)
        self.assertEqual(ctl.snapshot(), before)

    def test_repeated_rate_limits_respect_minimum(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=8, current=3, quiet_window=1)
        ctl.observe(429, now=0)
        ctl.observe(429, now=1)
        self.assertEqual(ctl.current, 2)

    def test_repeated_rate_limits_at_unit_minimum_never_reach_zero(self):
        ctl = AdaptiveConcurrency(minimum=1, maximum=4, current=1, quiet_window=0)
        for now in range(5):
            event = ctl.observe(429, now=now)
            self.assertEqual(event["action"], "throttle")
            self.assertEqual(event["current"], 1)
            self.assertGreaterEqual(ctl.current, 1)

    def test_repeated_rate_limits_at_non_unit_minimum_keep_deadline_updates(self):
        ctl = AdaptiveConcurrency(minimum=3, maximum=8, current=3, quiet_window=2)
        for now in range(3):
            event = ctl.observe(429, now=now)
            self.assertEqual(event["action"], "throttle")
            self.assertEqual(event["before"], 3)
            self.assertEqual(event["current"], 3)
            self.assertEqual(event["quiet_until"], now + 2)

    def test_fixed_concurrency_bounds_hold_across_throttle_and_recovery(self):
        ctl = AdaptiveConcurrency(minimum=3, maximum=3, current=3, quiet_window=2)
        events = [ctl.observe(200, now=2), ctl.observe(429, now=3), ctl.observe(200, now=5), ctl.observe(503, now=6)]
        self.assertEqual([event["current"] for event in events], [3, 3, 3, 3])
        self.assertEqual([event["action"] for event in events], ["hold", "throttle", "hold", "hold"])
        self.assertEqual(events[1]["quiet_until"], 5)

    def test_repeated_rate_limit_at_minimum_refreshes_quiet_deadline(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=8, current=2, quiet_window=5)
        first = ctl.observe(429, now=0)
        second = ctl.observe(429, now=3)
        self.assertEqual(first["current"], 2)
        self.assertEqual(second["action"], "throttle")
        self.assertEqual(second["current"], 2)
        self.assertEqual(second["quiet_until"], 8)
        self.assertEqual(ctl.observe(200, now=7)["action"], "hold")
        self.assertEqual(ctl.observe(200, now=8)["action"], "probe")

    def test_equal_timestamp_rate_limits_at_deadline_are_both_accepted(self):
        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        first = ctl.observe(429, now=10)
        at_deadline = ctl.observe(429, now=15)
        same_timestamp = ctl.observe(429, now=15)
        self.assertEqual(first["quiet_until"], 15)
        self.assertEqual(at_deadline["quiet_until"], 20)
        self.assertEqual(same_timestamp["action"], "throttle")
        self.assertEqual(same_timestamp["quiet_until"], 20)
        resumed = ctl.observe(200, now=20)
        self.assertEqual(resumed["action"], "probe")

    def test_equal_timestamp_deadline_rate_limits_continue_reducing_capacity(self):
        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        first = ctl.observe(429, now=10)
        at_deadline = ctl.observe(429, now=15)
        same_timestamp = ctl.observe(429, now=15)
        self.assertEqual([first["current"], at_deadline["current"], same_timestamp["current"]], [4, 2, 1])
        self.assertEqual([first["quiet_until"], at_deadline["quiet_until"], same_timestamp["quiet_until"]], [15, 20, 20])
        resumed = ctl.observe(200, now=20)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(resumed["current"], 2)

    def test_equal_timestamp_rate_limits_at_minimum_preserve_capacity_and_recover(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=8, current=4, quiet_window=5)
        first = ctl.observe(429, now=10)
        at_deadline = ctl.observe(429, now=15)
        same_timestamp = ctl.observe(429, now=15)
        self.assertEqual([first["current"], at_deadline["current"], same_timestamp["current"]], [2, 2, 2])
        self.assertEqual([first["quiet_until"], at_deadline["quiet_until"], same_timestamp["quiet_until"]], [15, 20, 20])
        resumed = ctl.observe(200, now=20)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(resumed["current"], 3)

    def test_non_success_at_repeated_rate_limit_timestamp_holds_until_refreshed_deadline(self):
        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        ctl.observe(429, now=10)
        ctl.observe(429, now=15)
        repeated = ctl.observe(429, now=15)
        same_timestamp_failure = ctl.observe(503, now=15)
        before_deadline = ctl.observe(200, now=19)
        at_deadline = ctl.observe(200, now=20)
        self.assertEqual(repeated["quiet_until"], 20)
        self.assertEqual(same_timestamp_failure["action"], "hold")
        self.assertEqual(same_timestamp_failure["current"], 1)
        self.assertEqual(before_deadline["action"], "hold")
        self.assertEqual(at_deadline["action"], "probe")

    def test_success_at_repeated_rate_limit_timestamp_holds_until_refreshed_deadline(self):
        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        ctl.observe(429, now=10)
        ctl.observe(429, now=15)
        repeated = ctl.observe(429, now=15)
        same_timestamp_success = ctl.observe(204, now=15)
        before_deadline = ctl.observe(200, now=19)
        at_deadline = ctl.observe(200, now=20)
        self.assertEqual(repeated["quiet_until"], 20)
        self.assertEqual(same_timestamp_success["action"], "hold")
        self.assertEqual(same_timestamp_success["current"], 1)
        self.assertEqual(before_deadline["action"], "hold")
        self.assertEqual(at_deadline["action"], "probe")

    def test_redirect_at_refreshed_deadline_probes(self):
        ctl = AdaptiveConcurrency(current=1, quiet_window=5)
        ctl.observe(429, now=10)
        ctl.observe(429, now=15)
        ctl.observe(429, now=15)

        before_deadline = ctl.observe(302, now=19)
        at_deadline = ctl.observe(302, now=20)
        self.assertEqual(before_deadline["action"], "hold")
        self.assertEqual(at_deadline["action"], "probe")
        self.assertEqual(at_deadline["current"], 2)

    def test_client_error_after_refreshed_deadline_does_not_probe(self):
        ctl = AdaptiveConcurrency(current=1, quiet_window=5)
        ctl.observe(429, now=10)
        ctl.observe(429, now=15)
        ctl.observe(429, now=15)

        at_deadline = ctl.observe(400, now=20)
        later = ctl.observe(400, now=21)
        self.assertEqual(at_deadline["action"], "hold")
        self.assertEqual(later["action"], "hold")
        self.assertEqual(later["current"], 1)

    def test_mixed_statuses_after_refreshed_deadline_apply_independent_thresholds(self):
        ctl = AdaptiveConcurrency(current=1, quiet_window=5)
        ctl.observe(429, now=10)
        ctl.observe(429, now=15)
        ctl.observe(429, now=15)

        client_error = ctl.observe(400, now=20)
        redirect = ctl.observe(302, now=20)
        success = ctl.observe(204, now=20)
        self.assertEqual([client_error["action"], redirect["action"], success["action"]], ["hold", "probe", "probe"])
        self.assertEqual([client_error["current"], redirect["current"], success["current"]], [1, 2, 3])

    def test_repeated_successes_after_refreshed_deadline_stop_at_maximum(self):
        ctl = AdaptiveConcurrency(current=3, maximum=3, quiet_window=5)
        ctl.observe(429, now=10)
        ctl.observe(429, now=15)
        ctl.observe(429, now=15)

        first = ctl.observe(200, now=20)
        second = ctl.observe(204, now=20)
        capped = ctl.observe(200, now=20)
        client_error = ctl.observe(400, now=20)
        self.assertEqual([first["current"], second["current"]], [2, 3])
        self.assertEqual([capped["action"], client_error["action"]], ["hold", "hold"])
        self.assertEqual([capped["current"], client_error["current"]], [3, 3])

    def test_refreshed_recovery_with_fixed_bounds_always_holds(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=2, current=2, quiet_window=2)
        ctl.observe(429, now=10)
        ctl.observe(429, now=12)
        repeated = ctl.observe(429, now=12)

        events = [ctl.observe(status, now=14) for status in (200, 204, 400)]
        self.assertEqual(repeated["quiet_until"], 14)
        self.assertEqual([event["action"] for event in events], ["hold", "hold", "hold"])
        self.assertEqual([event["current"] for event in events], [2, 2, 2])

    def test_minimum_throttle_mixed_recovery_events_match_snapshots(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=5, current=2, quiet_window=5)
        ctl.observe(429, now=10)
        ctl.observe(429, now=15)
        repeated = ctl.observe(429, now=15)
        self.assertEqual(repeated["current"], 2)

        events = []
        snapshots = []
        for status in (200, 204, 400):
            events.append(ctl.observe(status, now=20))
            snapshots.append(ctl.snapshot())
        self.assertEqual([event["action"] for event in events], ["probe", "probe", "hold"])
        self.assertEqual([event["current"] for event in events], [3, 4, 4])
        self.assertEqual([snapshot["current"] for snapshot in snapshots], [3, 4, 4])
        self.assertEqual([snapshot["quiet_until"] for snapshot in snapshots], [20, 20, 20])
        self.assertEqual(ctl.snapshot(), {"minimum": 2, "maximum": 5, "current": 4, "quiet_until": 20})
        same_time = ctl.observe(204, now=20)
        self.assertEqual(same_time["action"], "probe")
        self.assertEqual(same_time["current"], 5)
        before_rewind = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=19)
        self.assertEqual(ctl.snapshot(), before_rewind)
        retry = ctl.observe(400, now=20)
        self.assertEqual(retry["action"], "hold")
        self.assertEqual(retry["current"], 5)

    def test_quiet_window_is_refreshed_on_each_rate_limit(self):
        ctl = AdaptiveConcurrency(current=8, quiet_window=10)
        ctl.observe(429, now=0)
        ctl.observe(429, now=5)
        self.assertEqual(ctl.quiet_until, 15)

    def test_positive_int_subclass_quiet_window_sets_and_expires_deadline(self):
        class PositiveInt(int):
            pass

        ctl = AdaptiveConcurrency(current=8, quiet_window=PositiveInt(3))
        limited = ctl.observe(429, now=10)
        self.assertEqual(limited["quiet_until"], 13)
        self.assertEqual(ctl.observe(200, now=12)["action"], "hold")
        resumed = ctl.observe(200, now=13)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(resumed["current"], 5)

    def test_invalid_status_codes_are_rejected(self):
        ctl = AdaptiveConcurrency()
        with self.assertRaises(TypeError):
            ctl.observe("429", now=0)
        with self.assertRaises(ValueError):
            ctl.observe(99, now=0)

    def test_invalid_status_does_not_advance_clock_baseline(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(99, now=100)
        self.assertEqual(ctl.snapshot(), before)
        same_timestamp = ctl.observe(200, now=10)
        self.assertEqual(same_timestamp["action"], "hold")
        self.assertEqual(ctl.snapshot(), before)
        event = ctl.observe(200, now=15)
        self.assertEqual(event["action"], "probe")
        self.assertEqual(ctl.current, 3)

    def test_invalid_clock_does_not_advance_baseline_or_controller_state(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=float("nan"))
        self.assertEqual(ctl.snapshot(), before)
        resumed = ctl.observe(200, now=15)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(ctl.current, 3)

    def test_unrepresentable_clock_keeps_existing_baseline(self):
        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=10 ** 1000)
        self.assertEqual(ctl.snapshot(), before)
        resumed = ctl.observe(200, now=15)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(ctl.current, 3)

    def test_overflowing_quiet_deadline_rejection_is_atomic(self):
        ctl = AdaptiveConcurrency(current=8, quiet_window=1e308)
        ctl.observe(503, now=9e307)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(429, now=1e308)
        self.assertEqual(ctl.snapshot(), before)
        same_timestamp = ctl.observe(200, now=9e307)
        self.assertEqual(same_timestamp["action"], "probe")
        self.assertEqual(same_timestamp["current"], 9)
        self.assertEqual(same_timestamp["quiet_until"], before["quiet_until"])
        resumed = ctl.observe(200, now=9.5e307)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(ctl.current, 10)
        before_retry = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(429, now=1e308)
        self.assertEqual(ctl.snapshot(), before_retry)
        ctl.quiet_window = 0
        refreshed = ctl.observe(429, now=1e308)
        self.assertEqual(refreshed, {
            "action": "throttle", "before": 10, "current": 5, "quiet_until": 1e308,
        })
        recovered = ctl.observe(200, now=1e308)
        self.assertEqual(recovered, {
            "action": "probe", "before": 5, "current": 6, "quiet_until": 1e308,
        })
        for expected in range(7, ctl.maximum + 1):
            with self.subTest(expected=expected):
                event = ctl.observe(200, now=1e308)
                self.assertEqual(event["action"], "probe")
                self.assertEqual(event["current"], expected)
        capped = ctl.observe(200, now=1e308)
        self.assertEqual(capped, {
            "action": "hold", "before": ctl.maximum,
            "current": ctl.maximum, "quiet_until": 1e308,
        })
        limited = ctl.observe(429, now=1e308)
        self.assertEqual(limited, {
            "action": "throttle", "before": ctl.maximum,
            "current": ctl.maximum // 2, "quiet_until": 1e308,
        })
        immediate_probe = ctl.observe(200, now=1e308)
        self.assertEqual(immediate_probe, {
            "action": "probe", "before": ctl.maximum // 2,
            "current": ctl.maximum // 2 + 1, "quiet_until": 1e308,
        })
        for before, throttled, probed in ((9, 4, 5), (5, 2, 3), (3, 1, 2)):
            with self.subTest(before=before):
                limited_again = ctl.observe(429, now=1e308)
                self.assertEqual(limited_again, {
                    "action": "throttle", "before": before,
                    "current": throttled, "quiet_until": 1e308,
                })
                self.assertEqual(ctl.snapshot()["current"], throttled)
                probe_again = ctl.observe(200, now=1e308)
                self.assertEqual(probe_again, {
                    "action": "probe", "before": throttled,
                    "current": probed, "quiet_until": 1e308,
                })
                self.assertEqual(ctl.snapshot()["current"], probed)
        at_minimum = ctl.observe(429, now=1e308)
        self.assertEqual(at_minimum, {
            "action": "throttle", "before": 2,
            "current": ctl.minimum, "quiet_until": 1e308,
        })
        repeated_limit = ctl.observe(429, now=1e308)
        self.assertEqual(repeated_limit, {
            "action": "throttle", "before": ctl.minimum,
            "current": ctl.minimum, "quiet_until": 1e308,
        })
        self.assertEqual(ctl.snapshot()["current"], ctl.minimum)
        minimum_probe = ctl.observe(200, now=1e308)
        self.assertEqual(minimum_probe, {
            "action": "probe", "before": ctl.minimum,
            "current": ctl.minimum + 1, "quiet_until": 1e308,
        })

    def test_int_subclass_non_finite_deadline_is_rejected_atomically(self):
        class InfiniteAddInt(int):
            def __radd__(self, other):
                return float("inf")

        ctl = AdaptiveConcurrency(current=4, quiet_window=InfiniteAddInt(5))
        ctl.observe(503, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(429, now=20)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=15)["action"], "probe")

    def test_int_subclass_boolean_deadline_is_rejected_atomically(self):
        class BooleanAddInt(int):
            def __radd__(self, other):
                return True

        ctl = AdaptiveConcurrency(current=4, quiet_window=BooleanAddInt(5))
        ctl.observe(503, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(429, now=20)
        self.assertEqual(ctl.snapshot(), before)
        self.assertEqual(ctl.observe(200, now=15)["action"], "probe")

    def test_int_subclass_addition_exception_preserves_state_and_clock(self):
        class RaisingAddInt(int):
            def __radd__(self, other):
                raise ArithmeticError("custom addition failed")

        ctl = AdaptiveConcurrency(current=4, quiet_window=RaisingAddInt(5))
        ctl.observe(503, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "custom addition failed"):
            ctl.observe(429, now=20)
        self.assertEqual(ctl.snapshot(), before)
        same_timestamp = ctl.observe(200, now=10)
        self.assertEqual(same_timestamp["action"], "probe")
        self.assertEqual(same_timestamp["current"], 5)
        self.assertEqual(same_timestamp["quiet_until"], before["quiet_until"])
        later = ctl.observe(200, now=15)
        self.assertEqual(later["action"], "probe")
        self.assertEqual(later["current"], 6)

    def test_non_finite_clock_and_window_are_rejected(self):
        ctl = AdaptiveConcurrency(current=4)
        with self.assertRaises(ValueError):
            ctl.observe(429, now=float("nan"))
        self.assertEqual(ctl.current, 4)
        with self.assertRaises(ValueError):
            AdaptiveConcurrency(quiet_window=float("inf"))

    def test_quiet_window_int_subclass_float_conversion_failure_is_rejected(self):
        class UnconvertibleInt(int):
            def __float__(self):
                raise ValueError("window conversion failed")

        with self.assertRaisesRegex(ValueError, "quiet_window must be a finite non-negative number"):
            AdaptiveConcurrency(quiet_window=UnconvertibleInt(5))

    def test_boolean_clock_is_rejected(self):
        ctl = AdaptiveConcurrency()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=True)

    def test_clock_cannot_move_backwards_or_advance_controller_state(self):
        ctl = AdaptiveConcurrency(maximum=8, current=6, quiet_window=10)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=9)
        self.assertEqual(ctl.snapshot(), before)
        same_timestamp = ctl.observe(200, now=10)
        self.assertEqual(same_timestamp["action"], "hold")
        self.assertEqual(same_timestamp["current"], before["current"])
        self.assertEqual(same_timestamp["quiet_until"], before["quiet_until"])
        resumed = ctl.observe(200, now=20)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(ctl.current, 4)

    def test_clock_comparison_exception_preserves_controller_state(self):
        class RaisingCompareInt(int):
            def __lt__(self, other):
                raise ArithmeticError("clock comparison failed")

        ctl = AdaptiveConcurrency(current=4)
        ctl.observe(503, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "clock comparison failed"):
            ctl.observe(200, now=RaisingCompareInt(11))
        self.assertEqual(ctl.snapshot(), before)
        with self.assertRaises(ValueError):
            ctl.observe(200, now=9)
        self.assertEqual(ctl.observe(200, now=10)["action"], "probe")

    def test_clock_comparison_failure_during_quiet_window_allows_recovery(self):
        class RaisingCompareInt(int):
            def __lt__(self, other):
                raise ArithmeticError("clock comparison failed")

        ctl = AdaptiveConcurrency(current=4, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "clock comparison failed"):
            ctl.observe(200, now=RaisingCompareInt(20))
        self.assertEqual(ctl.snapshot(), before)
        for now in (10, 14):
            with self.subTest(now=now):
                event = ctl.observe(200, now=now)
                self.assertEqual(event["action"], "hold")
                self.assertEqual(ctl.snapshot(), before)
        resumed = ctl.observe(200, now=15)
        self.assertEqual(resumed, {
            "action": "probe", "before": 2, "current": 3, "quiet_until": 15,
        })

    def test_rate_limit_clock_comparison_failure_does_not_refresh_quiet_window(self):
        class RaisingCompareInt(int):
            def __lt__(self, other):
                raise ArithmeticError("clock comparison failed")

        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "clock comparison failed"):
            ctl.observe(429, now=RaisingCompareInt(14))
        self.assertEqual(ctl.snapshot(), before)
        refreshed = ctl.observe(429, now=12)
        self.assertEqual(refreshed, {
            "action": "throttle", "before": 4, "current": 2, "quiet_until": 17,
        })
        waiting = ctl.observe(200, now=15)
        self.assertEqual(waiting, {
            "action": "hold", "before": 2, "current": 2, "quiet_until": 17,
        })
        resumed = ctl.observe(200, now=17)
        self.assertEqual(resumed, {
            "action": "probe", "before": 2, "current": 3, "quiet_until": 17,
        })

    def test_rate_limit_clock_conversion_failure_does_not_refresh_quiet_window(self):
        class UnconvertibleInt(int):
            def __float__(self):
                raise ValueError("clock conversion failed")

        ctl = AdaptiveConcurrency(current=8, quiet_window=5)
        ctl.observe(429, now=10)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ValueError, "now must be a finite number"):
            ctl.observe(429, now=UnconvertibleInt(14))
        self.assertEqual(ctl.snapshot(), before)
        refreshed = ctl.observe(429, now=12)
        self.assertEqual(refreshed, {
            "action": "throttle", "before": 4, "current": 2, "quiet_until": 17,
        })
        self.assertEqual(ctl.observe(200, now=16)["action"], "hold")
        resumed = ctl.observe(200, now=17)
        self.assertEqual(resumed["action"], "probe")
        self.assertEqual(resumed["current"], 3)

    def test_quiet_deadline_comparison_exception_does_not_advance_clock(self):
        class RaisingCompareInt(int):
            def __le__(self, other):
                raise ArithmeticError("deadline comparison failed")

        ctl = AdaptiveConcurrency(current=4, quiet_until=100)
        ctl.observe(503, now=5)
        ctl.quiet_until = RaisingCompareInt(0)
        before = ctl.snapshot()
        with self.assertRaisesRegex(ArithmeticError, "deadline comparison failed"):
            ctl.observe(200, now=10)
        self.assertEqual(ctl.snapshot(), before)
        ctl.quiet_until = 0
        self.assertEqual(ctl.observe(200, now=7)["action"], "probe")

    def test_equal_clock_timestamps_are_allowed(self):
        ctl = AdaptiveConcurrency(maximum=4, current=2, quiet_window=0)
        first = ctl.observe(200, now=5)
        second = ctl.observe(200, now=5)
        self.assertEqual(first["action"], "probe")
        self.assertEqual(second["action"], "probe")
        self.assertEqual(ctl.current, 4)

    def test_zero_window_same_timestamp_honors_nondefault_bounds(self):
        ctl = AdaptiveConcurrency(minimum=2, maximum=4, current=4, quiet_window=0)
        first_limit = ctl.observe(429, now=5)
        repeated_limit = ctl.observe(429, now=5)
        self.assertEqual(first_limit["current"], 2)
        self.assertEqual(repeated_limit["current"], 2)
        self.assertEqual(ctl.snapshot()["current"], ctl.minimum)
        recovered = [ctl.observe(200, now=5) for _ in range(3)]
        self.assertEqual([event["action"] for event in recovered], ["probe", "probe", "hold"])
        self.assertEqual([event["current"] for event in recovered], [3, 4, 4])
        self.assertEqual(ctl.snapshot(), {
            "minimum": 2, "maximum": 4, "current": 4, "quiet_until": 5,
        })

    def test_zero_window_fixed_bounds_stay_fixed_at_same_timestamp(self):
        ctl = AdaptiveConcurrency(minimum=3, maximum=3, current=3, quiet_window=0)
        for status, action in ((429, "throttle"), (200, "hold"),
                               (429, "throttle"), (204, "hold")):
            with self.subTest(status=status, action=action):
                self.assertEqual(ctl.observe(status, now=5), {
                    "action": action, "before": 3, "current": 3, "quiet_until": 5,
                })
                self.assertEqual(ctl.snapshot(), {
                    "minimum": 3, "maximum": 3, "current": 3, "quiet_until": 5,
                })
        before = ctl.snapshot()
        for status, action in ((429, "throttle"), (200, "hold")):
            with self.subTest(backwards_status=status):
                with self.assertRaisesRegex(ValueError, "now must not move backwards"):
                    ctl.observe(status, now=4)
                self.assertEqual(ctl.snapshot(), before)
                self.assertEqual(ctl.observe(status, now=5), {
                    "action": action, "before": 3, "current": 3, "quiet_until": 5,
                })
                self.assertEqual(ctl.snapshot(), before)
        class RaisingCompareInt(int):
            def __lt__(self, other):
                raise ArithmeticError("clock comparison failed")

        for status, action in ((429, "throttle"), (200, "hold")):
            with self.subTest(comparison_status=status):
                with self.assertRaisesRegex(ArithmeticError, "clock comparison failed"):
                    ctl.observe(status, now=RaisingCompareInt(6))
                self.assertEqual(ctl.snapshot(), before)
                self.assertEqual(ctl.observe(status, now=5), {
                    "action": action, "before": 3, "current": 3, "quiet_until": 5,
                })
                self.assertEqual(ctl.snapshot(), before)
        class UnconvertibleInt(int):
            def __float__(self):
                raise ValueError("clock conversion failed")

        for status, action in ((429, "throttle"), (200, "hold")):
            with self.subTest(conversion_status=status):
                with self.assertRaisesRegex(ValueError, "now must be a finite number"):
                    ctl.observe(status, now=UnconvertibleInt(6))
                self.assertEqual(ctl.snapshot(), before)
                self.assertEqual(ctl.observe(status, now=5), {
                    "action": action, "before": 3, "current": 3, "quiet_until": 5,
                })
                self.assertEqual(ctl.snapshot(), before)
        ctl.observe(429, now=6)
        advanced = ctl.snapshot()
        for status, action in ((429, "throttle"), (200, "hold")):
            with self.subTest(advanced_backwards_status=status):
                with self.assertRaisesRegex(ValueError, "now must not move backwards"):
                    ctl.observe(status, now=5)
                self.assertEqual(ctl.snapshot(), advanced)
                self.assertEqual(ctl.observe(status, now=6), {
                    "action": action, "before": 3, "current": 3, "quiet_until": 6,
                })
                self.assertEqual(ctl.snapshot(), advanced)
        for clock, error, message in (
            (RaisingCompareInt(7), ArithmeticError, "clock comparison failed"),
            (UnconvertibleInt(7), ValueError, "now must be a finite number"),
        ):
            for status, action in ((429, "throttle"), (200, "hold")):
                with self.subTest(clock=type(clock).__name__, status=status):
                    with self.assertRaisesRegex(error, message):
                        ctl.observe(status, now=clock)
                    self.assertEqual(ctl.snapshot(), advanced)
                    self.assertEqual(ctl.observe(status, now=6), {
                        "action": action, "before": 3, "current": 3, "quiet_until": 6,
                    })
                    self.assertEqual(ctl.snapshot(), advanced)
        for now in (7, 8, 9):
            expected_snapshot = {
                "minimum": 3, "maximum": 3, "current": 3, "quiet_until": now,
            }
            for status, action in ((429, "throttle"), (204, "hold")):
                with self.subTest(forward_now=now, status=status):
                    self.assertEqual(ctl.observe(status, now=now), {
                        "action": action, "before": 3, "current": 3, "quiet_until": now,
                    })
                    self.assertEqual(ctl.snapshot(), expected_snapshot)
            for status, action in ((429, "throttle"), (200, "hold")):
                with self.subTest(backwards_from=now, status=status):
                    with self.assertRaisesRegex(ValueError, "now must not move backwards"):
                        ctl.observe(status, now=now - 1)
                    self.assertEqual(ctl.snapshot(), expected_snapshot)
                    self.assertEqual(ctl.observe(status, now=now), {
                        "action": action, "before": 3, "current": 3, "quiet_until": now,
                    })
                    self.assertEqual(ctl.snapshot(), expected_snapshot)

    def test_unrepresentable_integer_clock_is_rejected_without_state_change(self):
        ctl = AdaptiveConcurrency(current=4)
        before = ctl.snapshot()
        with self.assertRaises(ValueError):
            ctl.observe(200, now=10 ** 1000)
        self.assertEqual(ctl.snapshot(), before)

    def test_unrepresentable_integer_window_and_deadline_are_rejected(self):
        huge = 10 ** 1000
        with self.assertRaises(ValueError):
            AdaptiveConcurrency(quiet_window=huge)
        with self.assertRaises(ValueError):
            AdaptiveConcurrency(quiet_until=huge)

    def test_boolean_quiet_window_is_rejected(self):
        with self.assertRaises(ValueError):
            AdaptiveConcurrency(quiet_window=True)

    def test_negative_finite_quiet_windows_are_rejected(self):
        class NegativeInt(int):
            pass

        for value in (-1, -0.5, NegativeInt(-2)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                AdaptiveConcurrency(quiet_window=value)

    def test_non_integer_concurrency_and_invalid_deadline_are_rejected(self):
        with self.assertRaises(ValueError):
            AdaptiveConcurrency(current=2.5)
        with self.assertRaises(ValueError):
            AdaptiveConcurrency(quiet_until=float("nan"))

    def test_nonstandard_numeric_quiet_values_are_rejected(self):
        for value in (Decimal(1), Fraction(1, 1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                AdaptiveConcurrency(quiet_window=value)

    def test_nonstandard_numeric_quiet_deadlines_are_rejected(self):
        for value in (Decimal(1), Fraction(1, 1)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                AdaptiveConcurrency(quiet_until=value)

    def test_quiet_until_int_subclass_float_conversion_failure_is_rejected(self):
        class UnconvertibleInt(int):
            def __float__(self):
                raise ValueError("deadline conversion failed")

        with self.assertRaisesRegex(ValueError, "quiet_until must be a finite number"):
            AdaptiveConcurrency(quiet_until=UnconvertibleInt(5))


if __name__ == "__main__":
    unittest.main()
