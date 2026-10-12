"""Checklist margin and setup quality (SPEC §9).

⚠️ when |actual − threshold| ≤ warn_margin_pct% × |threshold| (T4 decision: absolute
value, range rules use the nearer bound). Exactly on that edge is WARN; just outside
is PASS. A failed rule is not a candidate, so the status is only PASS or WARN.
"""

from __future__ import annotations

from decimal import Decimal

from scanner.core.strategies.base import CheckItem
from tests.fakes.t6 import CFG, D, require

SCORING = CFG["scoring"]
MARGIN = D(SCORING["warn_margin_pct"])


def _margin():
    return require("scanner.core.scoring").margin_status


def _range():
    return require("scanner.core.scoring").range_margin_status


def test_exactly_at_the_threshold_is_warn() -> None:
    # scoring.warn_margin_pct is 10 in config.yaml (§9).
    assert Decimal("10") == MARGIN
    # distance 0 is inside the band.
    assert _margin()(Decimal("30"), Decimal("30"), warn_margin_pct=MARGIN) == "WARN"


def test_exactly_ten_percent_of_the_threshold_is_warn() -> None:
    # threshold 30, band = 10% × 30 = 3. actual 33 is the inclusive edge → WARN.
    threshold = Decimal("30")
    band = abs(threshold) * MARGIN / Decimal(100)
    assert band == Decimal("3")
    assert _margin()(threshold + band, threshold, warn_margin_pct=MARGIN) == "WARN"


def test_just_inside_the_warn_band_is_warn() -> None:
    # 32.99 is 2.99 away from 30, inside the band of 3.
    assert _margin()(Decimal("32.99"), Decimal("30"), warn_margin_pct=MARGIN) == "WARN"


def test_just_outside_the_warn_band_is_pass() -> None:
    # 33.01 is 3.01 away from 30, outside the band of 3 → PASS.
    assert _margin()(Decimal("33.01"), Decimal("30"), warn_margin_pct=MARGIN) == "PASS"


def test_warn_band_uses_the_absolute_threshold() -> None:
    # threshold −10, band = 10% × 10 = 1. actual −11 is WARN; −11.01 is PASS.
    assert _margin()(Decimal("-11"), Decimal("-10"), warn_margin_pct=MARGIN) == "WARN"
    assert _margin()(Decimal("-11.01"), Decimal("-10"), warn_margin_pct=MARGIN) == "PASS"


def test_margin_status_is_only_pass_or_warn() -> None:
    status = _margin()(Decimal("100"), Decimal("30"), warn_margin_pct=MARGIN)
    assert status == "PASS"
    CheckItem(rule="move", actual=Decimal("100"), threshold=Decimal("30"), status=status)


def test_range_rule_uses_the_nearer_bound() -> None:
    # base length 14 in [5, 30]. Nearer bound is 5. |14 − 5| = 9 > 10% × 5 = 0.5 → PASS.
    assert _range()(Decimal("14"), Decimal("5"), Decimal("30"), warn_margin_pct=MARGIN) == "PASS"


def test_range_rule_warns_exactly_at_ten_percent_of_the_nearer_bound() -> None:
    # actual 5.5, nearer bound 5, |0.5| = 10% × 5 → WARN.
    # actual 5.51 is just outside that band → PASS.
    # actual sitting on the bound (5, or the far bound 30) → WARN.
    assert _range()(Decimal("5.5"), Decimal("5"), Decimal("30"), warn_margin_pct=MARGIN) == "WARN"
    assert _range()(Decimal("5.51"), Decimal("5"), Decimal("30"), warn_margin_pct=MARGIN) == "PASS"
    assert _range()(Decimal("5"), Decimal("5"), Decimal("30"), warn_margin_pct=MARGIN) == "WARN"
    assert _range()(Decimal("30"), Decimal("5"), Decimal("30"), warn_margin_pct=MARGIN) == "WARN"


def test_range_rule_warns_on_the_upper_bound_band() -> None:
    # actual 27, nearer bound is 30. |27 − 30| = 3 = 10% × 30 → WARN.
    # actual 26.99 is 3.01 away → PASS.
    assert _range()(Decimal("27"), Decimal("5"), Decimal("30"), warn_margin_pct=MARGIN) == "WARN"
    assert _range()(Decimal("26.99"), Decimal("5"), Decimal("30"), warn_margin_pct=MARGIN) == "PASS"


def test_setup_quality_all_pass_is_the_max() -> None:
    # 40 × mean(1, 1, 1, 1) = 40.
    scoring = require("scanner.core.scoring")
    got = scoring.setup_quality(("PASS", "PASS", "PASS", "PASS"), SCORING)
    assert got == D(SCORING["setup_max_points"])
    assert got == Decimal("40")


def test_setup_quality_all_warn_is_half_the_max() -> None:
    # 40 × 0.5 = 20.
    scoring = require("scanner.core.scoring")
    assert D(SCORING["setup_warn_value"]) == Decimal("0.5")
    assert scoring.setup_quality(("WARN", "WARN"), SCORING) == Decimal("20")


def test_setup_quality_mixed_hand_computed() -> None:
    # 8 PASS and 2 WARN: mean = (8 × 1 + 2 × 0.5) / 10 = 0.9. 40 × 0.9 = 36.
    scoring = require("scanner.core.scoring")
    statuses = ("PASS",) * 8 + ("WARN",) * 2
    assert scoring.setup_quality(statuses, SCORING) == Decimal("36")


def test_setup_quality_one_pass_and_one_warn() -> None:
    # mean = (1 + 0.5) / 2 = 0.75. 40 × 0.75 = 30.
    scoring = require("scanner.core.scoring")
    assert scoring.setup_quality(("PASS", "WARN"), SCORING) == Decimal("30")


