"""Risk budget, sleeves and tiers (SPEC §10 steps 5–7). Invariant 4.

ticket_risk = (limit − stop_loss) × shares, computed by sizing and passed in.
A ticket that does not fit is rejected whole; shares are not trimmed to fit.
sleeve_borrow is false. Equal weights until every strategy in the weight set
has ≥ sleeve_min_alerts; after that, weights follow expectancy when the raw
weights already lie inside [sleeve_min, sleeve_max].
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import (
    CFG,
    D,
    allocate,
    cand,
    config_with_strategies,
    jstat,
    pending,
    position,
    require,
    ticket_for,
    watch_for,
)

EQUITY = Decimal("100000")
PAIR = config_with_strategies({"breakout.brk": "PAPER", "catalyst.ep2": "PAPER"})


def _alloc():
    return require("scanner.core.allocation")


def test_open_risk_hand_computed() -> None:
    # Live position: max(0, (50 − 48) × 100) = 200
    # Locked winner: max(0, (50 − 51) × 100) = 0
    # Pending: (59.52 − 55.52) × 10 = 40
    # open_risk = 240
    alloc = _alloc()
    live = position(
        alloc, ticker="LIVE", avg_entry=Decimal("50"), current_stop=Decimal("48"), qty=100
    )
    locked = position(
        alloc,
        ticker="LOCK",
        sector="Health Care",
        avg_entry=Decimal("50"),
        current_stop=Decimal("51"),
        qty=100,
    )
    pend = pending(alloc)
    assert alloc.open_risk((live, locked), (pend,)) == Decimal("240")
    assert alloc.open_risk((), ()) == Decimal("0")


def test_risk_budget_scales_with_the_level_multiplier() -> None:
    # $100k × 4% × {1, 0.5, 0.25} = 4000, 2000, 1000.
    alloc = _alloc()
    pct = D(CFG["allocation"]["max_open_risk_pct"])
    assert pct == Decimal("4")
    for level, mult, dollars in (
        ("FULL", "1.0", "4000"),
        ("HALF", "0.5", "2000"),
        ("DEFENSIVE", "0.25", "1000"),
    ):
        assert D(CFG["market"]["level_multiplier"][level]) == Decimal(mult)
        assert alloc.risk_budget(equity=EQUITY, level=level, config=CFG) == Decimal(dollars)


def test_ticket_on_the_risk_budget_is_allowed_and_one_cent_over_is_not() -> None:
    # open_risk 3900. Remaining room = 4000 − 3900 = 100.
    # A 100 ticket is on the line (≤). 100.01 is NO RISK ROOM.
    # Each ticket is under the breakout sleeve (4000 / 3), so the tag is the budget.
    alloc = _alloc()
    held = position(
        alloc,
        ticker="HELD",
        sector="Utilities",
        avg_entry=Decimal("40"),
        current_stop=Decimal("1"),
        qty=100,
    )
    # (40 − 1) × 100 = 3900
    fit = cand(
        alloc,
        ticker="FIT",
        confidence=Decimal("90"),
        sector="Technology",
        limit=Decimal("10"),
        stop_loss=Decimal("9"),
        shares=100,
        ticket_risk=Decimal("100"),
    )
    over = cand(
        alloc,
        ticker="OVER",
        confidence=Decimal("80"),
        sector="Energy",
        limit=Decimal("10.01"),
        stop_loss=Decimal("10"),
        shares=10001,
        ticket_risk=Decimal("100.01"),
    )
    result = allocate(alloc, [over, fit], positions=(held,))
    assert ticket_for(result, "FIT").ticket_risk == Decimal("100")
    assert tuple(watch_for(result, "OVER").reasons) == ("NO RISK ROOM",)


def test_half_and_defensive_budgets_use_the_level_multiplier() -> None:
    # Two PAPER strategies, so each sleeve is half the budget and is not the binding cap.
    # HALF budget 2000. open 1900. ticket 100 fits; 100.01 does not.
    # DEFENSIVE budget 1000. open 900. ticket 100 fits; 100.01 does not.
    alloc = _alloc()
    fit = cand(
        alloc,
        ticker="FIT",
        confidence=Decimal("90"),
        sector="Technology",
        limit=Decimal("10"),
        stop_loss=Decimal("9"),
        shares=100,
        ticket_risk=Decimal("100"),
    )
    over = cand(
        alloc,
        ticker="OVER",
        confidence=Decimal("80"),
        sector="Energy",
        limit=Decimal("10.01"),
        stop_loss=Decimal("10"),
        shares=10001,
        ticket_risk=Decimal("100.01"),
    )
    half_open = position(
        alloc,
        ticker="HELD",
        sector="Utilities",
        avg_entry=Decimal("20"),
        current_stop=Decimal("1"),
        qty=100,
    )
    # (20 − 1) × 100 = 1900
    half = allocate(alloc, [fit, over], positions=(half_open,), level="HALF", config=PAIR)
    assert ticket_for(half, "FIT")
    assert tuple(watch_for(half, "OVER").reasons) == ("NO RISK ROOM",)

    def_open = position(
        alloc,
        ticker="HELD",
        sector="Utilities",
        avg_entry=Decimal("10"),
        current_stop=Decimal("1"),
        qty=100,
    )
    # (10 − 1) × 100 = 900.
    # DEFENSIVE keeps only High EP2/DEP (§10 step 3), so this leg is EP2.
    # A breakout here would be Watch-only before the budget is consulted.
    ep_fit = cand(
        alloc,
        ticker="FIT",
        strategy="catalyst.ep2",
        pack="Catalyst",
        confidence=Decimal("90"),
        sector="Technology",
        limit=Decimal("10"),
        stop_loss=Decimal("9"),
        shares=100,
        ticket_risk=Decimal("100"),
    )
    ep_over = cand(
        alloc,
        ticker="OVER",
        strategy="catalyst.ep2",
        pack="Catalyst",
        confidence=Decimal("80"),
        sector="Energy",
        limit=Decimal("10.01"),
        stop_loss=Decimal("10"),
        shares=10001,
        ticket_risk=Decimal("100.01"),
    )
    defensive = allocate(
        alloc, [ep_fit, ep_over], positions=(def_open,), level="DEFENSIVE", config=PAIR
    )
    assert ticket_for(defensive, "FIT")
    assert tuple(watch_for(defensive, "OVER").reasons) == ("NO RISK ROOM",)


def test_sleeves_are_equal_until_every_strategy_has_30_alerts() -> None:
    # Four strategies, expectancies 3, 3, 2, 2. Below the minimum, weights are
    # equal 0.25. At the minimum, w ∝ expectancy: 0.30, 0.30, 0.20, 0.20,
    # all inside [0.15, 0.50], so the clamp does not move them.
    alloc = _alloc()
    minimum = int(CFG["allocation"]["sleeve_min_alerts"])
    assert minimum == 30
    assert D(CFG["allocation"]["sleeve_min"]) == Decimal("0.15")
    assert D(CFG["allocation"]["sleeve_max"]) == Decimal("0.50")
    names = ("a", "b", "c", "d")
    expect = {"a": "3", "b": "3", "c": "2", "d": "2"}
    below = {name: jstat(alloc, alerts=minimum - 1, expectancy=expect[name]) for name in names}
    even = alloc.sleeve_weights(names, below, CFG)
    assert even == {name: Decimal("0.25") for name in names}
    ready = {name: jstat(alloc, alerts=minimum, expectancy=expect[name]) for name in names}
    weighted = alloc.sleeve_weights(names, ready, CFG)
    assert weighted == {
        "a": Decimal("0.3"),
        "b": Decimal("0.3"),
        "c": Decimal("0.2"),
        "d": Decimal("0.2"),
    }


def test_no_sleeve_room_does_not_borrow() -> None:
    # Two strategies, equal sleeves of 2000 on a 4000 budget.
    # 2000 fits. 2000.01 does not, even though the other sleeve is unused.
    alloc = _alloc()
    assert CFG["allocation"]["sleeve_borrow"] is False
    fit = cand(
        alloc,
        ticker="FIT",
        confidence=Decimal("90"),
        sector="Technology",
        limit=Decimal("1.01"),
        stop_loss=Decimal("1.00"),
        shares=200000,
        ticket_risk=Decimal("2000"),
    )
    over = cand(
        alloc,
        ticker="OVER",
        confidence=Decimal("80"),
        sector="Energy",
        limit=Decimal("1.01"),
        stop_loss=Decimal("1.00"),
        shares=200001,
        ticket_risk=Decimal("2000.01"),
    )
    # per share = 0.01. 200000 × 0.01 = 2000 exactly. 200001 × 0.01 = 2000.01.
    result = allocate(alloc, [over, fit], config=PAIR)
    assert ticket_for(result, "FIT").ticket_risk == Decimal("2000")
    assert tuple(watch_for(result, "OVER").reasons) == ("NO SLEEVE ROOM",)


def test_focus_stops_at_max_new_entries_and_the_next_high_is_tier_2() -> None:
    alloc = _alloc()
    assert int(CFG["allocation"]["max_new_entries"]) == 2
    names = [
        cand(alloc, ticker="A", confidence=Decimal("90"), sector="S0"),
        cand(alloc, ticker="B", confidence=Decimal("88"), sector="S1"),
        cand(alloc, ticker="C", confidence=Decimal("86"), sector="S2"),
    ]
    result = allocate(alloc, names)
    focus = {t.ticker for t in result.tickets if t.tier == "FOCUS"}
    tier2 = {t.ticker for t in result.tickets if t.tier == "TIER2"}
    assert focus == {"A", "B"}
    assert tier2 == {"C"}
    assert result.watch == () or all(w.ticker != "C" for w in result.watch)


def test_max_tickets_shown_keeps_four_and_the_fifth_is_no_slot() -> None:
    alloc = _alloc()
    assert int(CFG["allocation"]["max_tickets_shown"]) == 4
    four = [
        cand(alloc, ticker=f"T{i}", confidence=Decimal(str(90 - 2 * i)), sector=f"S{i}")
        for i in range(4)
    ]
    filled = allocate(alloc, four)
    assert {t.ticker for t in filled.tickets} == {"T0", "T1", "T2", "T3"}
    assert {t.ticker for t in filled.tickets if t.tier == "FOCUS"} == {"T0", "T1"}
    assert all(w.ticker not in {"T0", "T1", "T2", "T3"} for w in filled.watch)

    five = [*four, cand(alloc, ticker="T4", confidence=Decimal("82"), sector="S4")]
    capped = allocate(alloc, five)
    assert {t.ticker for t in capped.tickets} == {"T0", "T1", "T2", "T3"}
    assert tuple(watch_for(capped, "T4").reasons) == ("NO SLOT",)


def test_zero_share_candidate_does_not_consume_a_slot() -> None:
    alloc = _alloc()
    tiny = cand(
        alloc,
        ticker="TINY",
        confidence=Decimal("95"),
        sector="S0",
        shares=0,
        ticket_risk=Decimal("0"),
        sizing_tag="TOO SMALL",
        binding="risk",
    )
    first = cand(alloc, ticker="A", confidence=Decimal("90"), sector="S1")
    second = cand(alloc, ticker="B", confidence=Decimal("85"), sector="S2")
    result = allocate(alloc, [tiny, first, second])
    assert {t.ticker for t in result.tickets if t.tier == "FOCUS"} == {"A", "B"}
    watched = watch_for(result, "TINY")
    assert tuple(watched.reasons) == ("TOO SMALL",)
    assert watched.binding == "risk"


def test_no_room_and_no_bp_tags_keep_the_binding_constraint() -> None:
    alloc = _alloc()
    room = cand(
        alloc,
        ticker="ROOM",
        confidence=Decimal("90"),
        sector="S0",
        shares=0,
        ticket_risk=Decimal("0"),
        sizing_tag="NO ROOM",
        binding="exposure",
    )
    cap = cand(
        alloc,
        ticker="CAP",
        confidence=Decimal("88"),
        sector="S1",
        shares=0,
        ticket_risk=Decimal("0"),
        sizing_tag="NO ROOM",
        binding="position_cap",
    )
    bp = cand(
        alloc,
        ticker="BP",
        confidence=Decimal("86"),
        sector="S2",
        shares=0,
        ticket_risk=Decimal("0"),
        sizing_tag="NO BP",
        binding="buying_power",
    )
    kept = cand(alloc, ticker="OK", confidence=Decimal("80"), sector="S3")
    result = allocate(alloc, [room, cap, bp, kept])
    assert tuple(watch_for(result, "ROOM").reasons) == ("NO ROOM",)
    assert watch_for(result, "ROOM").binding == "exposure"
    assert tuple(watch_for(result, "CAP").reasons) == ("NO ROOM",)
    assert watch_for(result, "CAP").binding == "position_cap"
    assert tuple(watch_for(result, "BP").reasons) == ("NO BP",)
    assert watch_for(result, "BP").binding == "buying_power"
    assert ticket_for(result, "OK").tier == "FOCUS"


def test_no_risk_room_does_not_consume_a_focus_slot() -> None:
    # 5000 is over the whole 4000 budget, so it never fits. The two small
    # High names still take both FOCUS seats.
    alloc = _alloc()
    huge = cand(
        alloc,
        ticker="HUGE",
        confidence=Decimal("95"),
        sector="S0",
        limit=Decimal("2"),
        stop_loss=Decimal("1"),
        shares=5000,
        ticket_risk=Decimal("5000"),
    )
    first = cand(alloc, ticker="A", confidence=Decimal("90"), sector="S1")
    second = cand(alloc, ticker="B", confidence=Decimal("85"), sector="S2")
    result = allocate(alloc, [huge, first, second])
    assert tuple(watch_for(result, "HUGE").reasons) == ("NO RISK ROOM",)
    assert {t.ticker for t in result.tickets if t.tier == "FOCUS"} == {"A", "B"}
