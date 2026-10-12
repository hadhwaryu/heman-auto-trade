"""Audit edges for budget, sleeves, exposure and rank (SPEC §10)."""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import (
    CFG,
    allocate,
    cand,
    config_with_strategies,
    jstat,
    paper_names,
    pending,
    position,
    require,
    ticket_for,
    watch_for,
)


def test_empty_sleeve_set_and_all_zero_expectancy_stay_equal() -> None:
    # No strategies → no weights. Every expectancy ≤ 0 (open question 14's
    # current reading) falls back to equal weights that sum to 1.
    alloc = require("scanner.core.allocation")
    assert alloc.sleeve_weights((), {}, CFG) == {}
    names = ("a", "b")
    stats = {name: jstat(alloc, alerts=30, expectancy="0") for name in names}
    zero = {name: jstat(alloc, alerts=30, expectancy="-1") for name in names}
    assert alloc.sleeve_weights(names, stats, CFG) == {
        "a": Decimal("0.5"),
        "b": Decimal("0.5"),
    }
    assert alloc.sleeve_weights(names, zero, CFG) == {
        "a": Decimal("0.5"),
        "b": Decimal("0.5"),
    }


def test_an_unknown_pack_loses_a_tie_to_a_configured_pack() -> None:
    alloc = require("scanner.core.allocation")
    known = cand(
        alloc, ticker="AAA", strategy="catalyst.ep2", pack="Catalyst", confidence=Decimal("70")
    )
    other = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.brk",
        pack="Not A Pack",
        confidence=Decimal("70"),
    )
    result = allocate(alloc, [other, known])
    assert ticket_for(result, "AAA").strategy == "catalyst.ep2"


def test_open_risk_adds_every_live_position() -> None:
    alloc = require("scanner.core.allocation")
    first = position(
        alloc, ticker="A", sector="S0", avg_entry=Decimal("21"), current_stop=Decimal("1"), qty=100
    )
    second = position(
        alloc, ticker="B", sector="S1", avg_entry=Decimal("21"), current_stop=Decimal("1"), qty=100
    )
    fresh = cand(
        alloc, ticker="NEW", sector="S2", confidence=Decimal("90"), ticket_risk=Decimal("50")
    )
    result = allocate(alloc, [fresh], positions=(first, second))
    assert tuple(watch_for(result, "NEW").reasons) == ("NO RISK ROOM",)


def test_pending_orders_add_to_open_risk() -> None:
    alloc = require("scanner.core.allocation")
    first = pending(
        alloc, ticker="P1", sector="S0", limit=Decimal("3.50"), stop_loss=Decimal("1"), shares=1000
    )
    second = pending(
        alloc, ticker="P2", sector="S1", limit=Decimal("2.50"), stop_loss=Decimal("1"), shares=1000
    )
    fresh = cand(
        alloc, ticker="NEW", sector="S2", confidence=Decimal("90"), ticket_risk=Decimal("50")
    )
    result = allocate(alloc, [fresh], pending=(first, second))
    assert tuple(watch_for(result, "NEW").reasons) == ("NO RISK ROOM",)


def test_three_equal_sleeves_sum_to_one_and_the_third_is_the_cap() -> None:
    alloc = require("scanner.core.allocation")
    names = ("a", "b", "c")
    stats = {name: jstat(alloc) for name in names}
    weights = alloc.sleeve_weights(names, stats, CFG)
    assert sum(weights.values(), Decimal(0)) == Decimal(1)
    budget = Decimal(4000)
    share = budget / Decimal(3)
    # breakout.brk is the last PAPER strategy, so it holds any rounding remainder.
    fit = cand(
        alloc,
        ticker="FIT",
        confidence=Decimal("90"),
        sector="S0",
        ticket_risk=share,
        shares=1,
        limit=share + Decimal("1"),
        stop_loss=Decimal("1"),
    )
    over = cand(
        alloc,
        ticker="OVER",
        confidence=Decimal("80"),
        sector="S1",
        ticket_risk=share + Decimal("0.01"),
        shares=1,
        limit=share + Decimal("1.01"),
        stop_loss=Decimal("1"),
    )
    held = allocate(alloc, [fit])
    assert ticket_for(held, "FIT")
    blocked = allocate(alloc, [over])
    assert tuple(watch_for(blocked, "OVER").reasons) == ("NO SLEEVE ROOM",)


def test_two_names_in_one_call_fill_the_sector_cap() -> None:
    alloc = require("scanner.core.allocation")
    rows = [
        cand(
            alloc,
            ticker=name,
            sector="Technology",
            confidence=Decimal(conf),
            ticket_risk=Decimal("50"),
        )
        for name, conf in (("A", "90"), ("B", "80"), ("C", "70"))
    ]
    result = allocate(alloc, rows)
    assert ticket_for(result, "A").tier == "FOCUS"
    assert ticket_for(result, "B").tier == "TIER2"
    assert tuple(watch_for(result, "C").reasons) == ("SECTOR FULL",)


def test_half_and_defensive_boundaries_at_exactly_75() -> None:
    alloc = require("scanner.core.allocation")
    top = allocate(
        alloc,
        [cand(alloc, ticker="TOP", confidence=Decimal("75"), sector_third="top")],
        level="HALF",
    )
    assert ticket_for(top, "TOP").tier == "FOCUS"
    catalyst = allocate(
        alloc,
        [
            cand(
                alloc,
                ticker="EP",
                strategy="catalyst.ep2",
                pack="Catalyst",
                confidence=Decimal("75"),
                sector_third="bottom",
            )
        ],
        level="HALF",
    )
    assert ticket_for(catalyst, "EP").tier == "FOCUS"
    medium = allocate(
        alloc,
        [
            cand(
                alloc,
                ticker="MED",
                strategy="catalyst.ep2",
                pack="Catalyst",
                confidence=Decimal("74.9"),
                sector_third="top",
            )
        ],
        level="HALF",
    )
    assert tuple(watch_for(medium, "MED").reasons) == ("EXPOSURE",)
    defensive = allocate(
        alloc,
        [
            cand(
                alloc,
                ticker="DEP",
                strategy="catalyst.ep2",
                pack="Catalyst",
                confidence=Decimal("75"),
                sector="Health Care",
            )
        ],
        level="DEFENSIVE",
    )
    assert ticket_for(defensive, "DEP").tier == "FOCUS"
    under = allocate(
        alloc,
        [
            cand(
                alloc,
                ticker="LOW",
                strategy="catalyst.ep2",
                pack="Catalyst",
                confidence=Decimal("74.9"),
                sector="Energy",
            )
        ],
        level="DEFENSIVE",
    )
    assert all(t.ticker != "LOW" for t in under.tickets)
    assert watch_for(under, "LOW")


def test_focus_seats_follow_expectancy_once_every_strategy_has_30_alerts() -> None:
    alloc = require("scanner.core.allocation")
    minimum = int(CFG["allocation"]["strategy_rank_min_alerts"])
    stats = {name: jstat(alloc) for name in paper_names()}
    stats["catalyst.ep2"] = jstat(alloc, alerts=minimum, expectancy="4")
    stats["catalyst.dep"] = jstat(alloc, alerts=minimum, expectancy="3")
    stats["breakout.brk"] = jstat(alloc, alerts=minimum, expectancy="2")
    rows = [
        cand(
            alloc,
            ticker="LOW",
            strategy="breakout.brk",
            pack="Base Breakout",
            confidence=Decimal("95"),
            sector="S2",
            ticket_risk=Decimal("50"),
        ),
        cand(
            alloc,
            ticker="MID",
            strategy="catalyst.dep",
            pack="Catalyst",
            confidence=Decimal("90"),
            sector="S1",
            ticket_risk=Decimal("50"),
        ),
        cand(
            alloc,
            ticker="RANK",
            strategy="catalyst.ep2",
            pack="Catalyst",
            confidence=Decimal("80"),
            sector="S0",
            ticket_risk=Decimal("50"),
        ),
    ]
    result = allocate(alloc, rows, stats=stats)
    focus = {t.ticker for t in result.tickets if t.tier == "FOCUS"}
    assert focus == {"RANK", "MID"}
    assert ticket_for(result, "LOW").tier == "TIER2"


def test_negative_expectancy_still_ranks_the_higher_number() -> None:
    alloc = require("scanner.core.allocation")
    minimum = int(CFG["allocation"]["strategy_rank_min_alerts"])
    stats = {name: jstat(alloc) for name in paper_names()}
    stats["catalyst.dep"] = jstat(alloc, alerts=minimum, expectancy="-1")
    stats["breakout.brk"] = jstat(alloc, alerts=minimum, expectancy="-3")
    dep = cand(
        alloc,
        ticker="AAA",
        strategy="catalyst.dep",
        pack="Catalyst",
        confidence=Decimal("60"),
    )
    brk = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.brk",
        pack="Base Breakout",
        confidence=Decimal("90"),
    )
    result = allocate(alloc, [brk, dep], stats=stats)
    assert ticket_for(result, "AAA").strategy == "catalyst.dep"


def test_shadow_on_the_same_ticker_does_not_take_the_rank() -> None:
    alloc = require("scanner.core.allocation")
    shadow = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.vcp",
        pack="Base Breakout",
        state="SHADOW",
        confidence=Decimal("99"),
    )
    paper = cand(alloc, ticker="AAA", confidence=Decimal("70"))
    result = allocate(alloc, [shadow, paper])
    assert ticket_for(result, "AAA").strategy == "breakout.brk"
    assert all(w.ticker != "AAA" or w.strategy != "breakout.vcp" for w in result.watch)
    assert all(t.strategy != "breakout.vcp" for t in result.tickets)


def test_shadow_does_not_consume_the_last_sector_seat() -> None:
    alloc = require("scanner.core.allocation")
    held = position(alloc, ticker="H1", sector="Technology")
    shadow = cand(
        alloc,
        ticker="SHD",
        strategy="breakout.vcp",
        pack="Base Breakout",
        state="SHADOW",
        sector="Technology",
        confidence=Decimal("99"),
    )
    paper = cand(alloc, ticker="PAP", sector="Technology", confidence=Decimal("80"))
    result = allocate(alloc, [shadow, paper], positions=(held,))
    assert ticket_for(result, "PAP")
    assert all(item.ticker != "SHD" for item in (*result.tickets, *result.watch))


def test_an_earlier_step_wins_when_two_tags_could_apply() -> None:
    alloc = require("scanner.core.allocation")
    full = (
        position(alloc, ticker="H1", sector="Technology"),
        position(
            alloc,
            ticker="H2",
            sector="Technology",
            avg_entry=Decimal("10"),
            current_stop=Decimal("9"),
            qty=1,
        ),
    )
    low = cand(alloc, ticker="LOW", confidence=Decimal("54"), sector="Technology")
    assert tuple(watch_for(allocate(alloc, [low], positions=full), "LOW").reasons) == (
        "Low confidence",
    )
    soon = cand(
        alloc,
        ticker="SOON",
        confidence=Decimal("70"),
        tags=("EARNINGS SOON",),
        sector_third="top",
    )
    half = allocate(alloc, [soon], level="HALF")
    assert tuple(watch_for(half, "SOON").reasons) == ("EARNINGS SOON",)
    huge = cand(
        alloc,
        ticker="HUGE",
        sector="Technology",
        confidence=Decimal("90"),
        ticket_risk=Decimal("5000"),
        shares=5000,
        limit=Decimal("2"),
        stop_loss=Decimal("1"),
    )
    assert tuple(watch_for(allocate(alloc, [huge], positions=full), "HUGE").reasons) == (
        "SECTOR FULL",
    )
    tiny = cand(
        alloc,
        ticker="TINY",
        sector="Technology",
        confidence=Decimal("90"),
        shares=0,
        ticket_risk=Decimal("0"),
        sizing_tag="TOO SMALL",
        binding="risk",
    )
    assert tuple(watch_for(allocate(alloc, [tiny], positions=full), "TINY").reasons) == (
        "SECTOR FULL",
    )
    only = config_with_strategies({"breakout.brk": "PAPER"})
    blocked = cand(
        alloc,
        ticker="MID",
        confidence=Decimal("90"),
        sector="Technology",
        sector_third="middle",
        ticket_risk=Decimal("2500"),
        shares=2500,
        limit=Decimal("2"),
        stop_loss=Decimal("1"),
    )
    kept = cand(
        alloc,
        ticker="TOP",
        confidence=Decimal("80"),
        sector="Technology",
        sector_third="top",
        ticket_risk=Decimal("2000"),
        shares=2000,
        limit=Decimal("2"),
        stop_loss=Decimal("1"),
    )
    # Stop above entry so this seat adds no open risk. HALF budget is $2000.
    held_one = position(
        alloc,
        ticker="H1",
        sector="Technology",
        avg_entry=Decimal("10"),
        current_stop=Decimal("11"),
        qty=1,
    )
    result = allocate(
        alloc, [blocked, kept], positions=(held_one,), level="HALF", config=only
    )
    assert ticket_for(result, "TOP")
    assert all(t.ticker != "MID" for t in result.tickets)
