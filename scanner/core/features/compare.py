"""Threshold comparisons that are exact in intent despite float rounding.

Prices are floats (T1 decision), so a value that is exactly at a SPEC threshold in cents can
compute a hair on the wrong side (e.g. 13.52/10.40 - 1 = 0.29999999999999982). These helpers
accept a relative tolerance (config `features.compare_rel_tol`): inclusive bounds pass at the
threshold, strict bounds fail at it.
"""

from __future__ import annotations


def at_least(value: float, bound: float, tol: float) -> bool:
    """value >= bound (inclusive)."""
    return value >= bound - tol * abs(bound)


def at_most(value: float, bound: float, tol: float) -> bool:
    """value <= bound (inclusive)."""
    return value <= bound + tol * abs(bound)


def below(value: float, bound: float, tol: float) -> bool:
    """value < bound (strict: a value at the bound fails)."""
    return value < bound - tol * abs(bound)
