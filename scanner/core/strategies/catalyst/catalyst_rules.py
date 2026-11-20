"""Catalyst tags, surprise score and stop helpers (SPEC §7.2, §7.3, §7.4, §9).

Thresholds come from config. Float comparisons use `features.compare_rel_tol` so a
value that is exact in cents is not pushed across a bound by binary rounding.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from scanner.core.features.compare import at_least, at_most, below
from scanner.core.features.indicators import adv, pct_return


def _above(value: float, bound: float, tol: float) -> bool:
    """value > bound (strict: a value at the bound fails)."""
    return value > bound + tol * abs(bound)


def surprise_score(
    actual: Decimal | None, estimate: Decimal | None, scoring: Mapping[str, Any]
) -> int:
    """EPS surprise% = (actual − estimate) / |estimate| × 100, then the config buckets.

    Missing actual, missing estimate, or a zero estimate uses
    `ep_surprise_score_no_estimate` (PROGRESS open question 1; placeholder 3).
    """
    if actual is None or estimate is None or estimate == 0:
        return int(scoring["ep_surprise_score_no_estimate"])
    pct = (actual - estimate) / abs(estimate) * Decimal(100)
    for bucket in scoring["ep_surprise_score_buckets"]:
        if pct <= Decimal(str(bucket["max_pct"])):
            return int(bucket["score"])
    return int(scoring["ep_surprise_score_above"])


def is_big_growth(
    eps_yoy: Decimal | float | None,
    revenue_yoy: Decimal | float | None,
    tags: Mapping[str, Any],
    tol: float,
) -> bool:
    """EPS YoY >= 100% or revenue YoY >= 25% (either bound is enough)."""
    eps_ok = eps_yoy is not None and at_least(
        float(eps_yoy), float(tags["big_growth_eps_yoy_pct"]), tol
    )
    rev_ok = revenue_yoy is not None and at_least(
        float(revenue_yoy), float(tags["big_growth_revenue_yoy_pct"]), tol
    )
    return eps_ok or rev_ok


def is_extended(ret_pct: float | None, tags: Mapping[str, Any], tol: float) -> bool:
    """63-session return strictly above the config percent. Exactly at the bound is not."""
    if ret_pct is None:
        return False
    return _above(float(ret_pct), float(tags["extended_return_pct"]), tol)


def is_neglected(
    closes: Sequence[float],
    volumes: Sequence[float],
    ema50: float | None,
    ema200: float | None,
    tags: Mapping[str, Any],
    tol: float,
) -> bool:
    """>= 2 of 3, measured on the pre-gap series (its last bar is the session before the gap).

    With no EMA200 the trend signal is dropped and both of the remaining two are required
    (trader decision, T2). A session's volume counts as loud only when it is strictly above
    2× that session's own ADV.
    """
    signals: list[bool] = []
    ret = pct_return(closes, int(tags["neglected_return_sessions"]))
    if ret is not None:
        signals.append(
            at_least(ret, float(tags["neglected_return_min_pct"]), tol)
            and at_most(ret, float(tags["neglected_return_max_pct"]), tol)
        )

    lookback = int(tags["neglected_volume_lookback_sessions"])
    mult = float(tags["neglected_volume_adv_mult"])
    adv_sessions = int(tags["neglected_adv_sessions"])
    vols = [float(v) for v in volumes]
    judged = 0
    loud = False
    for end in range(max(0, len(vols) - lookback), len(vols)):
        own_adv = adv(vols[: end + 1], adv_sessions)
        if own_adv is None:
            continue
        judged += 1
        if _above(vols[end], mult * own_adv, tol):
            loud = True
    if judged >= lookback:
        signals.append(not loud)

    # No EMA200: drop the trend signal entirely (do not let close < EMA50 stand in for it).
    if ema50 is not None and ema200 is not None and len(closes) > 0:
        last = float(closes[-1])
        signals.append(below(last, float(ema50), tol) or below(float(ema50), float(ema200), tol))

    return sum(1 for signal in signals if signal) >= int(tags["neglected_min_signals"])


def is_wide_stop(trigger: Decimal, stop: Decimal, wide_pct: float, tol: float) -> bool:
    """(trigger − stop) / trigger × 100 > wide_pct. Exactly wide_pct is not a wide stop."""
    if trigger == 0:
        return False
    distance = float((trigger - stop) / trigger * Decimal(100))
    return _above(distance, float(wide_pct), tol)


def dep_stop_loss(pivot: Decimal, today_low: Decimal, adr_pct: float) -> Decimal:
    """max(today_low, pivot × (1 − ADR%/100)).

    ADR is taken as a decimal string, not a binary float.
    """
    adr = Decimal(str(adr_pct))
    floor = pivot * (1 - adr / Decimal(100))
    return max(today_low, floor)


def rule_status(actual: Any, threshold: Any, warn_pct: float) -> str:
    """WARN when the actual is within warn_pct of the threshold; a categorical rule is PASS."""
    if actual is None or threshold is None:
        return "PASS"
    if isinstance(threshold, tuple):
        bound = min(threshold, key=lambda item: abs(float(actual) - float(item)))
    else:
        bound = threshold
    span = warn_pct / 100 * abs(float(bound))
    if abs(float(actual) - float(bound)) <= span:
        return "WARN"
    return "PASS"
