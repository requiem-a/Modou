#!/usr/bin/env python3
"""Structured threshold findings for automated metric validation and follow-up.

Rates and policy minima accept finite int/float values in [0, 1], excluding bool.
AlertPolicy rejects invalid minima with ValueError. Its default minima are 0.8
for tool_rate and 0.5 for cache_rate. Only policy=None selects these defaults;
an explicit policy is used without evaluating its boolean value.

evaluate_metrics returns ok, invalid and alerts for caller routing. Invalid
metrics appear in invalid in tool_rate/cache_rate order and suppress all
threshold alerts for that sample. With valid metrics, values strictly below
their minima produce tool_rate_low/cache_rate_low alerts in the same order;
equality is healthy. Each alert contains metric, code, value and threshold.
ok is true exactly when both invalid and alerts are empty.

For example:
    from metrics_alert import AlertPolicy, evaluate_metrics
    policy = AlertPolicy(min_tool_rate=0.6, min_cache_rate=0.7)
    result = evaluate_metrics(0.4, 0.5, policy)  # Two alerts, no invalid metrics.

Every call creates new result containers and alert dictionaries. Annotating or
modifying those containers leaves other evaluations and policy minima intact.
"""
from __future__ import annotations

from dataclasses import dataclass
import math


def _is_valid_rate(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return 0 <= value <= 1 and math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


@dataclass(frozen=True)
class AlertPolicy:
    min_tool_rate: float = 0.8
    min_cache_rate: float = 0.5

    def __post_init__(self) -> None:
        if any(not _is_valid_rate(value) for value in (self.min_tool_rate, self.min_cache_rate)):
            raise ValueError("thresholds must be between 0 and 1")


def evaluate_metrics(tool_rate: float, cache_rate: float, policy: AlertPolicy | None = None) -> dict:
    """Return structured threshold findings without parsing free text."""
    policy = AlertPolicy() if policy is None else policy
    values = {"tool_rate": tool_rate, "cache_rate": cache_rate}
    invalid = [name for name, value in values.items() if not _is_valid_rate(value)]
    alerts = []
    if not invalid and tool_rate < policy.min_tool_rate:
        alerts.append({"metric": "tool_rate", "code": "tool_rate_low", "value": tool_rate, "threshold": policy.min_tool_rate})
    if not invalid and cache_rate < policy.min_cache_rate:
        alerts.append({"metric": "cache_rate", "code": "cache_rate_low", "value": cache_rate, "threshold": policy.min_cache_rate})
    return {"ok": not invalid and not alerts, "invalid": invalid, "alerts": alerts}
