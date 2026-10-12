"""Confidence and one allocation outcome taken from the synthetic case files.

None of the case files under tests/fixtures/synthetic/cases/ state a numeric
confidence. Totals below are computed from the checklist numbers and tags the
case file does state. Inputs the case file does not state are passed explicitly
and called out here; they are not claimed as fixture facts.

INVALID LEVELS is not asserted. §11.1 defines it after directional rounding,
which is T7.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, D, allocate, cand, require

SCORING = CFG["scoring"]
MARGIN = D(SCORING["warn_margin_pct"])


def _qneg_statuses(scoring: object) -> tuple[str, ...]:
    """QNEG.md EP rules. Each margin is outside 10% of its threshold, so PASS.

    gap 14 vs 8: |6| > 0.8.
    hold close 47.20 vs 42.00: |5.20| > 4.2.
    hold in range (47.20−45)/(48−45) = 2.2/3 ≈ 0.7333 vs 0.5: |0.2333| > 0.05.
    volume 11× vs 3×: |8| > 0.3.
    catalyst matched EARNINGS: no numeric threshold in the case file, counted PASS.
    """
    margin = scoring.margin_status
    gap = margin(Decimal("14"), Decimal("8"), warn_margin_pct=MARGIN)
    hold = margin(Decimal("47.20"), Decimal("42.00"), warn_margin_pct=MARGIN)
    location = margin(Decimal("2.2") / Decimal("3"), Decimal("0.5"), warn_margin_pct=MARGIN)
    volume = margin(Decimal("11"), Decimal("3"), warn_margin_pct=MARGIN)
    return (gap, hold, location, volume, "PASS")


def test_qneg_documented_components_are_a_high_ep_when_market_is_supplied() -> None:
    """High EP from QNEG.md.

    Documented: five passing EP rules, surprise inputs 0.62 vs 0.45 (the existing
    EP2 fixture test records surprise_score 4; T6 is given 4 and does not re-bucket),
    guidance raised, BIG GROWTH, stop distance (48−45)/48 = 6.25%.

    Not in QNEG.md: index trend and sector third. Both totals are computed.
    DOWN + bottom is the documented subtotal with market 0 (71, Medium).
    UP + top is an explicit test input (market 20) so a complete score exists:
    40 + 26 + 20 + 5 = 91, High. 91 is not a number the case file states.
    """
    scoring = require("scanner.core.scoring")
    statuses = _qneg_statuses(scoring)
    assert statuses == ("PASS", "PASS", "PASS", "PASS", "PASS")
    assert scoring.setup_quality(statuses, SCORING) == Decimal("40")
    # 4 × 4 + 5 + 5 = 26, under the cap of 30.
    assert scoring.ep_news_points(
        surprise_score=4, guidance_raised=True, big_growth=True, scoring=SCORING
    ) == Decimal("26")
    # 6.25 is above 5 and at most 8 → 5 risk points.
    assert scoring.stop_risk_points(Decimal("6.25"), SCORING) == Decimal("5")

    common = {
        "statuses": statuses,
        "kind": "ep",
        "surprise_score": 4,
        "guidance_raised": True,
        "big_growth": True,
        "news_sentiment": None,
        "earnings_soon": False,
        "stop_distance_pct": Decimal("6.25"),
        "leader": False,
        "dep_session": None,
        "scoring": SCORING,
    }
    bare = scoring.score_confidence(index_trend="DOWN", sector_third="bottom", **common)
    assert bare.market == Decimal("0")
    assert bare.adjustment == Decimal("0")
    assert bare.total == Decimal("71")
    assert bare.label == "Medium"

    supplied = scoring.score_confidence(index_trend="UP", sector_third="top", **common)
    assert supplied.market == Decimal("20")
    assert supplied.total == Decimal("91")
    assert supplied.label == "High"
    assert supplied.checks == "checks 5/5 · conf 91"


def test_qdel_setup_marks_the_near_base_high_as_warn() -> None:
    """QDEL.md base rules. The case file does not state a full confidence.

    sessions 9 vs 3 → PASS. depth 3.06 vs 15 → PASS.
    contraction 1.284 vs 2.694 → PASS.
    close 35.20 vs base high 36.00: |0.80| ≤ 10% × 36 = 3.6 → WARN.
    mean of (1, 1, 1, 0.5) = 0.875. setup = 40 × 0.875 = 35.

    Surprise size, guidance, index trend and sector third are not in the case
    file, so this test does not assert a QDEL total from the fixture alone.
    """
    scoring = require("scanner.core.scoring")
    margin = scoring.margin_status
    statuses = (
        margin(Decimal("9"), Decimal("3"), warn_margin_pct=MARGIN),
        margin(Decimal("3.06"), Decimal("15"), warn_margin_pct=MARGIN),
        margin(Decimal("1.284"), Decimal("2.694"), warn_margin_pct=MARGIN),
        margin(Decimal("35.20"), Decimal("36.00"), warn_margin_pct=MARGIN),
    )
    assert statuses == ("PASS", "PASS", "PASS", "WARN")
    assert scoring.setup_quality(statuses, SCORING) == Decimal("35")


def test_qdel_session_nine_decay_ages_a_high_dep_into_medium() -> None:
    """DEP aged into Medium.

    QDEL.md says 9 sessions since day 1. Passed as the decay session, that is
    −2 × (9 − 5) = −8. Open question: if day 1 is session 1, the scan date is
    session 10 and the decay is −10. The 5-vs-6 boundary is tested separately.

    The other components are explicit test inputs, not QDEL.md facts, chosen so
    the pre-decay total is High and session 9 is Medium:
    setup 40 + surprise 5 (20) + UP/bottom 10 + stop ≤ 5% (10) = 80 High.
    session 5 → 80 High. session 6 → 78 High. session 9 → 72 Medium.
    """
    scoring = require("scanner.core.scoring")
    common = {
        "statuses": ("PASS",),
        "kind": "dep",
        "surprise_score": 5,
        "guidance_raised": False,
        "big_growth": False,
        "news_sentiment": None,
        "earnings_soon": False,
        "index_trend": "UP",
        "sector_third": "bottom",
        "stop_distance_pct": Decimal("5"),
        "leader": False,
        "scoring": SCORING,
    }
    at_five = scoring.score_confidence(dep_session=5, **common)
    at_six = scoring.score_confidence(dep_session=6, **common)
    at_nine = scoring.score_confidence(dep_session=9, **common)
    assert at_five.adjustment == Decimal("0")
    assert at_five.total == Decimal("80")
    assert at_five.label == "High"
    assert at_six.adjustment == Decimal("-2")
    assert at_six.total == Decimal("78")
    assert at_six.label == "High"
    assert at_nine.adjustment == Decimal("-8")
    assert at_nine.total == Decimal("72")
    assert at_nine.label == "Medium"
    assert at_nine.checks == "checks 1/1 · conf 72"


def test_qfai_keeps_focus_and_qern_same_sector_is_tier_2() -> None:
    """High breakout blocked to Tier 2 by the one-per-sector FOCUS rule.

    QFAI.md and QERN.md are both Technology. QBRK.md is Industrials.
    The case files do not state a numeric confidence. 90 / 85 / 80 are test
    inputs so every name is High (label_high_min is 75) and the sector rule is
    the only reason QERN is not FOCUS. max_new_entries is 2, so without the
    one-per-sector rule both Technology names would be FOCUS.
    """
    alloc = require("scanner.core.allocation")
    assert int(CFG["allocation"]["max_new_entries_per_sector"]) == 1
    assert int(CFG["scoring"]["label_high_min"]) == 75
    qfai = cand(
        alloc, ticker="QFAI", confidence=Decimal("90"), sector="Technology", sector_third="top"
    )
    qbrk = cand(
        alloc, ticker="QBRK", confidence=Decimal("85"), sector="Industrials", sector_third="top"
    )
    # QERN.md is tagged EARNINGS SOON, which is Watch-only and would hide the
    # sector rule. This test uses the documented sector only; the earnings tag
    # is covered on its own. Confidences are not in the case files.
    qern = cand(
        alloc, ticker="QERN", confidence=Decimal("80"), sector="Technology", sector_third="top"
    )
    result = allocate(alloc, [qern, qbrk, qfai])
    focus = {t.ticker for t in result.tickets if t.tier == "FOCUS"}
    tier2 = {t.ticker for t in result.tickets if t.tier == "TIER2"}
    assert focus == {"QFAI", "QBRK"}
    assert tier2 == {"QERN"}
