"""Audit edges for checklist and confidence (SPEC §9)."""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, require

SCORING = CFG["scoring"]


def test_history_percent_rounds_a_half_up() -> None:
    # 1/8 × 100 = 12.5. Half-up is 13. Half-even would leave 12.
    scoring = require("scanner.core.scoring")
    got = scoring.history_line(
        journaled_alerts=30,
        reached_target=1,
        measured=8,
        median_best_r=Decimal("1.5"),
        scoring=SCORING,
    )
    assert got == "Similar: 1 of 8 reached 2R (13%), median best 1.5R."


def test_ep_news_points_cap_a_total_above_30() -> None:
    # 4 × 6 + 5 + 5 = 34, which the catalyst cap cuts to 30.
    scoring = require("scanner.core.scoring")
    got = scoring.ep_news_points(
        surprise_score=6, guidance_raised=True, big_growth=True, scoring=SCORING
    )
    assert got == Decimal("30")


def test_score_confidence_applies_the_earnings_soon_penalty_on_breakouts_only() -> None:
    scoring = require("scanner.core.scoring")
    breakout = scoring.score_confidence(
        statuses=("PASS",),
        kind="breakout",
        surprise_score=None,
        guidance_raised=False,
        big_growth=False,
        news_sentiment="positive",
        earnings_soon=True,
        index_trend="UP",
        sector_third="top",
        stop_distance_pct=Decimal("5"),
        leader=False,
        dep_session=None,
        scoring=SCORING,
    )
    assert breakout.news == Decimal("10")
    ep = scoring.score_confidence(
        statuses=("PASS",),
        kind="ep",
        surprise_score=5,
        guidance_raised=False,
        big_growth=False,
        news_sentiment=None,
        earnings_soon=True,
        index_trend="DOWN",
        sector_third="bottom",
        stop_distance_pct=Decimal("5"),
        leader=False,
        dep_session=None,
        scoring=SCORING,
    )
    assert ep.news == Decimal("20")


def test_setup_quality_of_one_pass_and_two_warns_is_exact_decimal() -> None:
    # mean = (1 + 0.5 + 0.5) / 3 = 2/3. 40 × 2/3 = 80/3.
    scoring = require("scanner.core.scoring")
    got = scoring.setup_quality(("PASS", "WARN", "WARN"), SCORING)
    assert got == Decimal(80) / Decimal(3)
    assert isinstance(got, Decimal)
