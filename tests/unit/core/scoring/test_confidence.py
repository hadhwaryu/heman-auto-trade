"""Confidence components, labels and the 100 cap (SPEC §9).

T6 consumes surprise_score; it does not bucket EPS surprises (that is T5).
Points are read from the loaded scoring config. Comments show the SPEC numbers
config.yaml already holds.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, D, require

SCORING = CFG["scoring"]


def _scoring():
    return require("scanner.core.scoring")


def test_ep_news_points_hand_computed_and_capped() -> None:
    # 4 × surprise + 5 guidance + 5 BIG GROWTH, then min(raw, catalyst max 30).
    # 4×5 + 5 + 5 = 30, which sits on the cap.
    # 4×4 + 5 + 5 = 26, under the cap.
    # 4×1 + 0 + 0 = 4.
    # 4×5 + 0 + 0 = 20.
    scoring = _scoring()
    per = D(SCORING["ep_surprise_points_per_unit"])
    guide = D(SCORING["ep_guidance_raised_points"])
    growth = D(SCORING["ep_big_growth_points"])
    cap = D(SCORING["catalyst_max_points"])
    assert (per, guide, growth, cap) == (Decimal("4"), Decimal("5"), Decimal("5"), Decimal("30"))

    def points(surprise: int, guidance: bool, big: bool) -> Decimal:
        return scoring.ep_news_points(
            surprise_score=surprise,
            guidance_raised=guidance,
            big_growth=big,
            scoring=SCORING,
        )

    assert points(5, True, True) == Decimal("30")
    assert points(4, True, True) == Decimal("26")
    assert points(1, False, False) == Decimal("4")
    assert points(5, False, False) == Decimal("20")
    assert points(1, True, True) == Decimal("14")


def test_breakout_news_points_and_earnings_soon_penalty() -> None:
    # positive 20, none 15, neutral 15, negative 5.
    # EARNINGS SOON subtracts 10: 20 − 10 = 10, 15 − 10 = 5.
    # negative + EARNINGS SOON is open (5 − 10 vs a floor at 0) and is not asserted.
    scoring = _scoring()
    table = SCORING["breakout_news_points"]
    penalty = D(SCORING["earnings_soon_penalty"])
    assert penalty == Decimal("10")
    assert D(table["positive"]) == Decimal("20")
    assert D(table["neutral"]) == Decimal("15")
    assert D(table["none"]) == Decimal("15")
    assert D(table["negative"]) == Decimal("5")

    def points(sentiment: str, soon: bool) -> Decimal:
        return scoring.breakout_news_points(
            sentiment=sentiment, earnings_soon=soon, scoring=SCORING
        )

    assert points("positive", False) == Decimal("20")
    assert points("neutral", False) == Decimal("15")
    assert points("none", False) == Decimal("15")
    assert points("negative", False) == Decimal("5")
    assert points("positive", True) == Decimal("10")
    assert points("neutral", True) == Decimal("5")
    assert points("none", True) == Decimal("5")


def test_market_points_index_and_sector_third() -> None:
    # UP 10 / DOWN 0, plus top 10 / middle 5 / bottom 0.
    scoring = _scoring()
    up = D(SCORING["index_up_points"])
    down = D(SCORING["index_down_points"])
    third = SCORING["sector_third_points"]
    assert (up, down) == (Decimal("10"), Decimal("0"))
    assert (D(third["top"]), D(third["middle"]), D(third["bottom"])) == (
        Decimal("10"),
        Decimal("5"),
        Decimal("0"),
    )

    def points(index: str, sector: str) -> Decimal:
        return scoring.market_points(index_trend=index, sector_third=sector, scoring=SCORING)

    assert points("UP", "top") == Decimal("20")
    assert points("UP", "middle") == Decimal("15")
    assert points("UP", "bottom") == Decimal("10")
    assert points("DOWN", "top") == Decimal("10")
    assert points("DOWN", "middle") == Decimal("5")
    assert points("DOWN", "bottom") == Decimal("0")


def test_stop_risk_points_at_five_and_eight_percent() -> None:
    # ≤ 5% → 10, ≤ 8% → 5, else 0. The edges are inclusive.
    scoring = _scoring()
    buckets = SCORING["risk_points"]
    five = D(buckets[0]["max_pct"])
    eight = D(buckets[1]["max_pct"])
    assert five == Decimal("5")
    assert eight == Decimal("8")
    assert D(buckets[0]["points"]) == Decimal("10")
    assert D(buckets[1]["points"]) == Decimal("5")
    assert D(SCORING["risk_points_else"]) == Decimal("0")

    def points(distance: str) -> Decimal:
        return scoring.stop_risk_points(Decimal(distance), SCORING)

    assert points("4.99") == Decimal("10")
    assert points("5") == Decimal("10")
    assert points("5.01") == Decimal("5")
    assert points("7.99") == Decimal("5")
    assert points("8") == Decimal("5")
    assert points("8.01") == Decimal("0")
    assert points("0") == Decimal("10")


def test_leader_bonus_is_breakouts_only() -> None:
    # +10 LEADER on a breakout. The same flag on EP or DEP adds nothing.
    scoring = _scoring()
    bonus = D(SCORING["leader_bonus"])
    assert bonus == Decimal("10")

    def adj(kind: str, leader: bool, session: int | None = None) -> Decimal:
        return scoring.adjustment_points(
            kind=kind, leader=leader, dep_session=session, scoring=SCORING
        )

    assert adj("breakout", True) == Decimal("10")
    assert adj("breakout", False) == Decimal("0")
    assert adj("ep", True) == Decimal("0")
    assert adj("dep", True, 5) == Decimal("0")


def test_dep_decay_starts_the_session_after_day_five() -> None:
    # session 5 is not decayed. session 6 is −2. session 7 is −4. session 9 is −8.
    # EP does not decay. A breakout does not decay.
    scoring = _scoring()
    after = int(SCORING["dep_decay_after_session"])
    per = D(SCORING["dep_decay_per_session"])
    assert after == 5
    assert per == Decimal("2")

    def adj(kind: str, session: int) -> Decimal:
        return scoring.adjustment_points(
            kind=kind, leader=False, dep_session=session, scoring=SCORING
        )

    assert adj("dep", 1) == Decimal("0")
    assert adj("dep", 5) == Decimal("0")
    assert adj("dep", 6) == Decimal("-2")
    assert adj("dep", 7) == Decimal("-4")
    assert adj("dep", 9) == Decimal("-8")
    assert adj("ep", 9) == Decimal("0")
    assert adj("breakout", 9) == Decimal("0")


def test_confidence_label_boundaries() -> None:
    # High ≥ 75, Medium 55–74, Low < 55.
    # 74.9 is not rounded up into High: 74.9 < 75.
    scoring = _scoring()
    high = D(SCORING["label_high_min"])
    medium = D(SCORING["label_medium_min"])
    assert high == Decimal("75")
    assert medium == Decimal("55")
    assert scoring.confidence_label(high, SCORING) == "High"
    assert scoring.confidence_label(high - Decimal("1"), SCORING) == "Medium"
    assert scoring.confidence_label(high - Decimal("0.1"), SCORING) == "Medium"
    assert scoring.confidence_label(medium, SCORING) == "Medium"
    assert scoring.confidence_label(medium - Decimal("1"), SCORING) == "Low"
    assert scoring.confidence_label(Decimal("0"), SCORING) == "Low"
    assert scoring.confidence_label(D(SCORING["max_confidence"]), SCORING) == "High"


def test_confidence_cap_cuts_a_total_above_100() -> None:
    scoring = _scoring()
    cap = D(SCORING["max_confidence"])
    assert cap == Decimal("100")
    assert scoring.apply_confidence_cap(Decimal("110"), SCORING) == Decimal("100")
    assert scoring.apply_confidence_cap(Decimal("100"), SCORING) == Decimal("100")
    assert scoring.apply_confidence_cap(Decimal("100.5"), SCORING) == Decimal("100")
    assert scoring.apply_confidence_cap(Decimal("99"), SCORING) == Decimal("99")


def test_perfect_breakout_with_leader_lands_on_the_cap() -> None:
    # setup 40 (one PASS) + positive news 20 + UP/top 20 + stop ≤ 5% → 10 + LEADER 10
    # = 100. The cap leaves it at 100.
    scoring = _scoring()
    got = scoring.score_confidence(
        statuses=("PASS",),
        kind="breakout",
        surprise_score=None,
        guidance_raised=False,
        big_growth=False,
        news_sentiment="positive",
        earnings_soon=False,
        index_trend="UP",
        sector_third="top",
        stop_distance_pct=Decimal("5"),
        leader=True,
        dep_session=None,
        scoring=SCORING,
    )
    assert got.setup == Decimal("40")
    assert got.news == Decimal("20")
    assert got.market == Decimal("20")
    assert got.risk == Decimal("10")
    assert got.adjustment == Decimal("10")
    assert got.total == Decimal("100")
    assert got.label == "High"
    assert got.checks == "checks 1/1 · conf 100"


def test_perfect_ep_does_not_receive_the_leader_bonus() -> None:
    # setup 40 + (4×5 + 5 + 5 = 30) + UP/top 20 + stop ≤ 5% → 10 = 100.
    # leader=True must not push the raw total to 110 before the cap.
    scoring = _scoring()
    got = scoring.score_confidence(
        statuses=("PASS",),
        kind="ep",
        surprise_score=5,
        guidance_raised=True,
        big_growth=True,
        news_sentiment=None,
        earnings_soon=False,
        index_trend="UP",
        sector_third="top",
        stop_distance_pct=Decimal("4.99"),
        leader=True,
        dep_session=None,
        scoring=SCORING,
    )
    assert got.setup == Decimal("40")
    assert got.news == Decimal("30")
    assert got.market == Decimal("20")
    assert got.risk == Decimal("10")
    assert got.adjustment == Decimal("0")
    assert got.total == Decimal("100")
    assert got.label == "High"


def test_score_exactly_75_is_high_and_exactly_55_is_medium() -> None:
    # High: PASS+WARN → setup (1+0.5)/2 × 40 = 30; positive news 20; UP/top 20;
    # stop exactly 8% → 5. 30+20+20+5 = 75 → High. checks 2/2.
    # Medium: one WARN → setup 20; none-news 15; UP/middle 15; stop exactly 8% → 5.
    # 20+15+15+5 = 55 → Medium.
    scoring = _scoring()
    high = scoring.score_confidence(
        statuses=("PASS", "WARN"),
        kind="breakout",
        surprise_score=None,
        guidance_raised=False,
        big_growth=False,
        news_sentiment="positive",
        earnings_soon=False,
        index_trend="UP",
        sector_third="top",
        stop_distance_pct=Decimal("8"),
        leader=False,
        dep_session=None,
        scoring=SCORING,
    )
    assert high.total == Decimal("75")
    assert high.label == "High"
    assert high.checks == "checks 2/2 · conf 75"

    medium = scoring.score_confidence(
        statuses=("WARN",),
        kind="breakout",
        surprise_score=None,
        guidance_raised=False,
        big_growth=False,
        news_sentiment="none",
        earnings_soon=False,
        index_trend="UP",
        sector_third="middle",
        stop_distance_pct=Decimal("8"),
        leader=False,
        dep_session=None,
        scoring=SCORING,
    )
    assert medium.setup == Decimal("20")
    assert medium.news == Decimal("15")
    assert medium.market == Decimal("15")
    assert medium.risk == Decimal("5")
    assert medium.total == Decimal("55")
    assert medium.label == "Medium"
    assert medium.checks == "checks 1/1 · conf 55"
