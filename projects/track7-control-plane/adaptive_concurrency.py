#!/usr/bin/env python3
"""Deterministic capacity adjustment for automated worker response handling.

Configure integer limits with 1 <= minimum <= current <= maximum; bool is
rejected. quiet_window is finite and non-negative, and quiet_until is finite.
The caller supplies finite int/float now values (excluding bool) in the same units
as the window from a non-decreasing clock. Equal timestamps are accepted; backwards timestamps
raise ValueError. Each accepted observation advances the clock baseline.

observe accepts integer HTTP-like status codes 100-599, excluding bool. A 429
halves capacity using integer division, bounded by minimum, sets quiet_until to
now + quiet_window, and returns throttle. Every further 429 repeats this action
and refreshes the deadline, including at minimum capacity or at the deadline.

Other responses hold capacity until now >= quiet_until. At or after that time,
codes below 400 increase capacity by one up to maximum and return probe when
capacity increases. Other cases return hold, including responses at maximum.
Recovery leaves quiet_until unchanged. A zero window permits immediate recovery
at the same timestamp; a retryable classification alone does not trigger probe.

For example:
    controller = AdaptiveConcurrency(maximum=4, current=4, quiet_window=5)
    controller.observe(429, now=10)  # throttle: current=2, quiet_until=15
    controller.observe(200, now=14)  # hold: current=2
    controller.observe(200, now=15)  # probe: current=3

Events contain action, before, current and quiet_until. snapshot() returns a fresh
dictionary containing minimum, maximum, current and quiet_until without advancing
the clock baseline. The caller applies current as its worker concurrency limit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math


def _is_finite_number(value: object) -> bool:
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


@dataclass
class AdaptiveConcurrency:
    """Adjust concurrency after rate limits and a quiet recovery window."""

    minimum: int = 1
    maximum: int = 16
    current: int = 1
    quiet_window: float = 30.0
    quiet_until: float = 0.0
    _last_now: float | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if any(not isinstance(value, int) or isinstance(value, bool) for value in (self.minimum, self.maximum, self.current)):
            raise ValueError("concurrency bounds must be integers")
        if self.minimum < 1 or self.maximum < self.minimum:
            raise ValueError("invalid concurrency bounds")
        if not self.minimum <= self.current <= self.maximum:
            raise ValueError("current concurrency outside bounds")
        if not isinstance(self.quiet_window, (int, float)) or isinstance(self.quiet_window, bool) or not _is_finite_number(self.quiet_window) or self.quiet_window < 0:
            raise ValueError("quiet_window must be a finite non-negative number")
        if not isinstance(self.quiet_until, (int, float)) or isinstance(self.quiet_until, bool) or not _is_finite_number(self.quiet_until):
            raise ValueError("quiet_until must be a finite number")

    def observe(self, status_code: int, now: float) -> dict:
        """Record one result and return a structured adjustment event."""
        if not isinstance(status_code, int) or isinstance(status_code, bool):
            raise TypeError("status_code must be an integer")
        if status_code < 100 or status_code > 599:
            raise ValueError("status_code outside HTTP range")
        is_rate_limit = status_code == 429
        if not isinstance(now, (int, float)) or isinstance(now, bool) or not _is_finite_number(now):
            raise ValueError("now must be a finite number")
        if self._last_now is not None and now < self._last_now:
            raise ValueError("now must not move backwards")
        next_quiet_until = None
        if is_rate_limit:
            next_quiet_until = now + self.quiet_window
            if isinstance(next_quiet_until, bool) or not _is_finite_number(next_quiet_until):
                raise ValueError("quiet deadline must be finite")
        before = self.current
        action = "hold"
        if is_rate_limit:
            self.current = max(self.minimum, max(1, self.current // 2))
            self.quiet_until = next_quiet_until
            action = "throttle"
        elif now >= self.quiet_until and status_code < 400:
            self.current = min(self.maximum, self.current + 1)
            action = "probe" if self.current > before else "hold"
        self._last_now = now
        return {"action": action, "before": before, "current": self.current, "quiet_until": self.quiet_until}

    def snapshot(self) -> dict:
        return {"minimum": self.minimum, "maximum": self.maximum, "current": self.current, "quiet_until": self.quiet_until}
