#!/usr/bin/env python3
"""Structured status classification for automated failure routing.

classify_status accepts integer HTTP-like codes from 100 through 599, excluding
bool. Integer subclasses such as IntEnum are normalized to a built-in int.
Strings, finite floats and other non-integer objects raise TypeError without
implicit conversion. Non-finite floats and out-of-range integers raise ValueError.

Classification rules:
    200-399: ok; 500-599: gateway.
    401/403: auth; 408: timeout; 409: conflict; 429: rate_limit.
    All remaining accepted codes, including 100-199, are request.

Each call returns a fresh dictionary with status, category and retryable.
Only timeout, rate_limit and gateway have retryable=True. For example,
classify_status(429) returns:
    {"status": 429, "category": "rate_limit", "retryable": True}

Callers can route using these fields without parsing error messages. The retry
hint does not schedule retries or perform authorization; those remain caller
decisions. Modifying a returned dictionary does not affect later classifications.
"""
from __future__ import annotations

import math


_CATEGORIES = {
    400: "request",
    401: "auth",
    403: "auth",
    404: "request",
    408: "timeout",
    409: "conflict",
    429: "rate_limit",
}


def classify_status(status_code: int) -> dict:
    """Return a stable category and retry hint for an HTTP-like status code."""
    if isinstance(status_code, float) and not math.isfinite(status_code):
        raise ValueError("status_code must be finite")
    if not isinstance(status_code, int) or isinstance(status_code, bool):
        raise TypeError("status_code must be an integer")
    status_code = int(status_code)
    if status_code < 100 or status_code > 599:
        raise ValueError("status_code outside HTTP range")
    if 200 <= status_code < 400:
        return {"status": status_code, "category": "ok", "retryable": False}
    category = _CATEGORIES.get(status_code, "gateway" if status_code >= 500 else "request")
    return {"status": status_code, "category": category, "retryable": category in {"timeout", "rate_limit", "gateway"}}
