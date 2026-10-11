"""Tags and surprise score (SPEC §7.2, §9; PROGRESS trader decisions through T4).

Thresholds are read from config. The numbers in comments are the SPEC's values
(gap 8, hold 1.05 / 0.5, 9M, 100/25, −30/+20, 50, 10) which config.yaml holds.
Full confidence arithmetic is T6: these tests never expect a 0–100 score.

`scoring.ep_surprise_score_no_estimate` is still the placeholder 3 (PROGRESS open
question 1). Tests use that key; they do not invent a different score.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from scanner.core.strategies.catalyst.catalyst_rules import (
    dep_stop_loss,
    is_big_growth,
    is_extended,
    is_neglected,
    is_wide_stop,
    surprise_score,
)
from tests.fakes.catalyst import CFG

SCORING = CFG["scoring"]
TAGS = CFG["catalyst"]["tags"]
TOL = float(CFG["features"]["compare_rel_tol"])
WIDE = float(CFG["catalyst"]["ep2"]["wide_stop_pct"])


def score(actual: str, estimate: str) -> int:
    return surprise_score(Decimal(actual), Decimal(estimate), SCORING)


# ---------------------------------------------------------------- surprise score (§9)


def test_surprise_pct_buckets_are_hand_computed() -> None:
    # EPS surprise% = (actual − estimate) / |estimate| × 100.
    # estimate 100: 100 → 0% → 1; 110 → 10% → 2; 125 → 25% → 3; 150 → 50% → 4.
    assert score("100", "100") == 1
    assert score("110", "100") == 2
    assert score("125", "100") == 3
    assert score("150", "100") == 4
    # 150.01 → 50.01% > 50 → 5 (ep_surprise_score_above).
    assert score("150.01", "100") == int(SCORING["ep_surprise_score_above"])


@pytest.mark.parametrize(
    ("actual", "estimate", "pct", "expected"),
    [
        ("90", "100", -10, 1),  # ≤ 0 → 1
        ("100", "100", 0, 1),  # exactly 0 → 1, not the (0, 10] bucket
        ("100.01", "100", 0.01, 2),  # just above 0 → 2
        ("110", "100", 10, 2),  # exactly 10 → 2
        ("110.01", "100", 10.01, 3),  # just above 10 → 3
        ("125", "100", 25, 3),  # exactly 25 → 3
        ("125.01", "100", 25.01, 4),
        ("150", "100", 50, 4),  # exactly 50 → 4
        ("150.01", "100", 50.01, 5),
    ],
)
def test_surprise_bucket_boundaries(actual: str, estimate: str, pct: float, expected: int) -> None:
    # (actual − estimate) / |estimate| × 100 == pct, with estimate 100.
    assert (Decimal(actual) - Decimal(estimate)) / abs(Decimal(estimate)) * 100 == Decimal(str(pct))
    assert score(actual, estimate) == expected


def test_surprise_uses_absolute_estimate() -> None:
    # estimate −4, actual −2: (−2 − −4) / 4 × 100 = 50% → 4. The sign of the estimate
    # must not flip the bucket.
    assert score("-2", "-4") == 4


def test_missing_or_zero_estimate_uses_the_placeholder_score() -> None:
    # PROGRESS open question 1 is still open. The config placeholder is 3; do not
    # invent a different score for a missing actual, a missing estimate, or estimate 0.
    placeholder = int(SCORING["ep_surprise_score_no_estimate"])
    assert placeholder == 3
    assert surprise_score(Decimal("1.20"), Decimal("0"), SCORING) == placeholder
    assert surprise_score(Decimal("1.20"), None, SCORING) == placeholder
    assert surprise_score(None, Decimal("1.00"), SCORING) == placeholder
    assert surprise_score(None, None, SCORING) == placeholder


def test_news_surprise_score_is_the_config_constant() -> None:
    # NEWS EPs are not bucketed. The constant lives on the scoring section.
    assert int(SCORING["ep_surprise_score_news"]) == 3


# ---------------------------------------------------------------- BIG GROWTH


@pytest.mark.parametrize(
    ("eps", "revenue", "passes"),
    [
        ("100", "0", True),  # EPS YoY exactly 100% passes
        ("99.99", "24.99", False),  # each bound just under
        ("0", "25", True),  # revenue YoY exactly 25% passes on its own
        ("150", "40", True),  # QNEG: 150 ≥ 100 and 40 ≥ 25
        ("20", "10", False),  # QHOT
        (None, None, False),
        (None, "25", True),
        ("100", None, True),
    ],
)
def test_big_growth_boundaries(eps: str | None, revenue: str | None, passes: bool) -> None:
    eps_d = None if eps is None else Decimal(eps)
    rev_d = None if revenue is None else Decimal(revenue)
    assert is_big_growth(eps_d, rev_d, TAGS, TOL) is passes


def test_big_growth_exact_100_is_not_failed_by_float_dust() -> None:
    # A YoY that is 100% in cents can land a hair under in float. compare_rel_tol
    # (1e-9) keeps it inside the inclusive bound. 99.99 is outside that hair.
    dusty = 100.0 * (1 - 1e-12)
    assert is_big_growth(dusty, 0.0, TAGS, TOL) is True
    assert is_big_growth(99.99, 24.99, TAGS, TOL) is False


# ---------------------------------------------------------------- EXTENDED


@pytest.mark.parametrize(
    ("ret", "passes"),
    [
        (50.0, False),  # exactly +50% is NOT extended (strict)
        (50.01, True),
        (49.99, False),
        (85.0, True),  # QHOT: 37/20 − 1 = 85%
        (None, False),
    ],
)
def test_extended_is_strictly_above_50(ret: float | None, passes: bool) -> None:
    assert is_extended(ret, TAGS, TOL) is passes


def test_extended_exact_50_with_cent_prices_is_not_extended() -> None:
    # 15.00/10.00 − 1 = 50% exactly in cents. Float must not push a strict bound over.
    ret = (15.00 / 10.00 - 1) * 100
    assert is_extended(ret, TAGS, TOL) is False


# ---------------------------------------------------------------- NEGLECTED


def _quiet(last: float, first: float = 100.0, n: int = 127) -> tuple[list[float], list[float]]:
    """127 closes (126-session return) and quiet 1_000_000 volume. ADV of each of the
    last 60 sessions is 1_000_000, so nothing exceeds 2×."""
    closes = [first] * (n - 1) + [last]
    volumes = [1_000_000.0] * n
    return closes, volumes


def test_neglected_needs_two_of_three() -> None:
    closes, volumes = _quiet(70.0)  # 70/100 − 1 = −30% exactly: in [−30, +20]
    # Trend true (close 70 < ema50 80). Volume quiet. Return in range. All three.
    assert is_neglected(closes, volumes, 80.0, 90.0, TAGS, TOL) is True
    # Only the trend signal: return −40% is outside, and the last bar is louder than 2×.
    loud = list(volumes)
    loud[-1] = 2_000_001.0
    outside, _ = _quiet(60.0)  # 60/100 − 1 = −40%
    assert is_neglected(outside, loud, 80.0, 90.0, TAGS, TOL) is False


@pytest.mark.parametrize(
    ("last", "passes"),
    [
        (70.0, True),  # 70/100 − 1 = −30% exactly: inclusive
        (69.99, False),  # −30.01% just outside
        (120.0, True),  # 120/100 − 1 = +20% exactly
        (120.01, False),  # +20.01% just outside
        (100.0, True),  # 0% inside
    ],
)
def test_neglected_return_boundaries(last: float, passes: bool) -> None:
    # Volume quiet, trend false (close is not < ema50, ema50 is not < ema200), so the
    # return signal is required to reach 2 of 3 together with quiet volume.
    closes, volumes = _quiet(last)
    assert is_neglected(closes, volumes, 1.0, 1.0, TAGS, TOL) is passes


def test_neglected_volume_exactly_two_adv_is_still_quiet() -> None:
    # "volume > 2× that session's own ADV" is strict. 2_000_000 == 2 × 1_000_000 does
    # not count. Trend is false, return is in range, so quiet volume is the second signal.
    closes, volumes = _quiet(100.0)
    at = list(volumes)
    at[-1] = 2_000_000.0
    over = list(volumes)
    over[-1] = 2_000_001.0
    assert is_neglected(closes, at, 1.0, 1.0, TAGS, TOL) is True
    assert is_neglected(closes, over, 1.0, 1.0, TAGS, TOL) is False


@pytest.mark.parametrize(
    ("close_last", "ema50", "ema200", "passes"),
    [
        (40.0, 50.0, 60.0, True),  # close < EMA50
        (55.0, 50.0, 60.0, True),  # EMA50 < EMA200 even though close is above EMA50
        (50.0, 50.0, 60.0, True),  # close == EMA50, but EMA50 < EMA200
        (50.0, 50.0, 50.0, False),  # close == EMA50 and EMA50 == EMA200
        (60.0, 50.0, 40.0, False),  # close above EMA50 and EMA50 above EMA200
    ],
)
def test_neglected_trend_signal(
    close_last: float, ema50: float, ema200: float, passes: bool
) -> None:
    # Return is 0% (in range) and the last bar is louder than 2× ADV, so the trend
    # signal is the one that makes 2 of 3. `passes` is that trend clause.
    flat, vols = _quiet(close_last, first=close_last)
    vols[-1] = 2_000_001.0
    assert is_neglected(flat, vols, ema50, ema200, TAGS, TOL) is passes


def test_neglected_drops_the_trend_signal_when_ema200_is_missing() -> None:
    # Trader decision (T2): no EMA200 → drop that signal and require 2 of the remaining 2.
    # A close far under EMA50 must NOT count, or this would be 2 of 3 (return + trend).
    closes, volumes = _quiet(100.0)  # return 0%, quiet
    loud = list(volumes)
    loud[-1] = 2_000_001.0
    assert is_neglected(closes, volumes, None, None, TAGS, TOL) is True
    assert is_neglected(closes, loud, 1_000.0, None, TAGS, TOL) is False
    outside, vols = _quiet(60.0)  # −40%, quiet
    assert is_neglected(outside, vols, 1_000.0, None, TAGS, TOL) is False


def test_short_ema200_still_counts() -> None:
    # A numeric EMA200 is usable even when the history is short of 3×200 (SHORT EMA200).
    closes, volumes = _quiet(100.0)
    loud = list(volumes)
    loud[-1] = 2_000_001.0  # volume false, return true, trend true via EMA50 < EMA200
    assert is_neglected(closes, loud, 40.0, 50.0, TAGS, TOL) is True


# ---------------------------------------------------------------- WIDE STOP and DEP stop


def test_wide_stop_exactly_10_percent_is_not_wide() -> None:
    # (trigger − stop) / trigger × 100 > wide_stop_pct. Exactly 10% is not wide.
    # trigger 100, stop 90 → 10%. stop 89.99 → 10.01%.
    pct = WIDE
    trigger = Decimal("100")
    at = trigger * (1 - Decimal(str(pct)) / Decimal(100))
    assert at == Decimal("90")
    assert is_wide_stop(trigger, at, pct, TOL) is False
    assert is_wide_stop(trigger, Decimal("89.99"), pct, TOL) is True
    # QNEG: (48 − 45) / 48 = 6.25% ≤ 10 → not wide.
    assert is_wide_stop(Decimal("48"), Decimal("45"), pct, TOL) is False


def test_dep_stop_is_the_max_of_today_low_and_the_adr_floor() -> None:
    # stop = max(today_low, pivot × (1 − ADR%/100)), as Decimal.
    # pivot 36, ADR 4.37%: 36 × (1 − 0.0437) = 34.4268. today_low 35.10 binds.
    assert dep_stop_loss(Decimal("36"), Decimal("35.10"), 4.37) == Decimal("35.10")
    # today_low 30 is under the floor: 100 × (1 − 0.0437) = 95.63 exactly.
    assert dep_stop_loss(Decimal("100"), Decimal("30"), 4.37) == Decimal("95.63")


def test_dep_stop_uses_decimal_not_binary_float() -> None:
    # Decimal(4.37) is not 4.37. The stop must be the exact decimal 95.63.
    stop = dep_stop_loss(Decimal("100"), Decimal("1"), 4.37)
    assert stop == Decimal("95.63")
    assert isinstance(stop, Decimal)
