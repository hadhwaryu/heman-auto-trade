"""One ticket per ticker (SPEC §10 step 1).

Strategy rank is higher expectancy once BOTH strategies have ≥ strategy_rank_min_alerts,
otherwise higher confidence. An equal rank across packs follows
allocation.tie_break_pack_order (Catalyst before Base Breakout).

Intra-pack ties (DEP vs EP2, BRK vs LBO) are open question 6 and are not asserted.
A candidate removed here does not consume the risk budget.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, allocate, cand, jstat, paper_names, require, ticket_for, watch_for


def _rank_stats(alloc: object, **by_strategy: tuple[int, str]) -> dict[str, object]:
    stats = {name: jstat(alloc) for name in paper_names()}
    for strategy, (alerts, expectancy) in by_strategy.items():
        stats[strategy] = jstat(alloc, alerts=alerts, expectancy=expectancy)
    return stats


def test_a_losing_strategy_stays_listed_when_the_winner_is_watch_only() -> None:
    # Step 1 lists the other strategy as a tag. If that winner is then blocked,
    # the loser is still not a ticket, so the tag has to travel with the watch row.
    alloc = require("scanner.core.allocation")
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
        tags=("EARNINGS SOON",),
    )
    result = allocate(alloc, [dep, brk])
    assert result.tickets == () or all(t.ticker != "AAA" for t in result.tickets)
    watched = watch_for(result, "AAA", "breakout.brk")
    assert watched.reasons == ("EARNINGS SOON",)
    assert "catalyst.dep" in watched.tags
    assert all(w.strategy != "catalyst.dep" for w in result.watch)


def test_before_30_alerts_higher_confidence_wins_the_ticker() -> None:
    # Neither strategy has 30 alerts. Breakout confidence 90 beats catalyst 60
    # even though the catalyst's expectancy is higher. The catalyst is a tag.
    alloc = require("scanner.core.allocation")
    minimum = int(CFG["allocation"]["strategy_rank_min_alerts"])
    assert minimum == 30
    dep = cand(
        alloc,
        ticker="AAA",
        strategy="catalyst.dep",
        pack="Catalyst",
        confidence=Decimal("60"),
        ticket_risk=Decimal("5000"),
        shares=5000,
        limit=Decimal("2"),
        stop_loss=Decimal("1"),
    )
    brk = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.brk",
        pack="Base Breakout",
        confidence=Decimal("90"),
        ticket_risk=Decimal("50"),
    )
    result = allocate(
        alloc,
        [dep, brk],
        stats=_rank_stats(
            alloc,
            **{"catalyst.dep": (minimum - 1, "9"), "breakout.brk": (minimum - 1, "0")},
        ),
    )
    winner = ticket_for(result, "AAA")
    assert winner.strategy == "breakout.brk"
    assert "catalyst.dep" in winner.tags
    assert winner.ticket_risk == Decimal("50")


def test_after_both_have_30_alerts_higher_expectancy_wins_the_ticker() -> None:
    # Both are at the alert minimum. Expectancy 2 beats expectancy 1 even though
    # the catalyst's confidence is higher.
    alloc = require("scanner.core.allocation")
    minimum = int(CFG["allocation"]["strategy_rank_min_alerts"])
    dep = cand(
        alloc,
        ticker="AAA",
        strategy="catalyst.dep",
        pack="Catalyst",
        confidence=Decimal("90"),
    )
    brk = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.brk",
        pack="Base Breakout",
        confidence=Decimal("60"),
    )
    result = allocate(
        alloc,
        [brk, dep],
        stats=_rank_stats(
            alloc,
            **{"catalyst.dep": (minimum, "1"), "breakout.brk": (minimum, "2")},
        ),
    )
    winner = ticket_for(result, "AAA")
    assert winner.strategy == "breakout.brk"
    assert "catalyst.dep" in winner.tags


def test_one_strategy_below_30_alerts_still_uses_confidence() -> None:
    # "Both" have not reached 30. Confidence decides, so the 29-alert name
    # with confidence 90 beats the 30-alert name with confidence 60 and a
    # much higher expectancy.
    alloc = require("scanner.core.allocation")
    minimum = int(CFG["allocation"]["strategy_rank_min_alerts"])
    dep = cand(
        alloc,
        ticker="AAA",
        strategy="catalyst.dep",
        pack="Catalyst",
        confidence=Decimal("90"),
    )
    brk = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.brk",
        pack="Base Breakout",
        confidence=Decimal("60"),
    )
    result = allocate(
        alloc,
        [brk, dep],
        stats=_rank_stats(
            alloc,
            **{"catalyst.dep": (minimum - 1, "0"), "breakout.brk": (minimum, "9")},
        ),
    )
    assert ticket_for(result, "AAA").strategy == "catalyst.dep"


def test_equal_confidence_catalyst_beats_breakout_before_30_alerts() -> None:
    alloc = require("scanner.core.allocation")
    assert list(CFG["allocation"]["tie_break_pack_order"]) == ["Catalyst", "Base Breakout"]
    minimum = int(CFG["allocation"]["strategy_rank_min_alerts"])
    dep = cand(
        alloc,
        ticker="AAA",
        strategy="catalyst.dep",
        pack="Catalyst",
        confidence=Decimal("70"),
    )
    brk = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.brk",
        pack="Base Breakout",
        confidence=Decimal("70"),
    )
    result = allocate(
        alloc,
        [brk, dep],
        stats=_rank_stats(
            alloc,
            **{"catalyst.dep": (minimum - 1, "0"), "breakout.brk": (minimum - 1, "0")},
        ),
    )
    winner = ticket_for(result, "AAA")
    assert winner.strategy == "catalyst.dep"
    assert "breakout.brk" in winner.tags


def test_equal_expectancy_catalyst_beats_breakout_after_30_alerts() -> None:
    alloc = require("scanner.core.allocation")
    minimum = int(CFG["allocation"]["strategy_rank_min_alerts"])
    dep = cand(
        alloc,
        ticker="AAA",
        strategy="catalyst.dep",
        pack="Catalyst",
        confidence=Decimal("70"),
    )
    brk = cand(
        alloc,
        ticker="AAA",
        strategy="breakout.brk",
        pack="Base Breakout",
        confidence=Decimal("90"),
    )
    result = allocate(
        alloc,
        [brk, dep],
        stats=_rank_stats(
            alloc,
            **{"catalyst.dep": (minimum, "1"), "breakout.brk": (minimum, "1")},
        ),
    )
    winner = ticket_for(result, "AAA")
    assert winner.strategy == "catalyst.dep"
    assert "breakout.brk" in winner.tags
