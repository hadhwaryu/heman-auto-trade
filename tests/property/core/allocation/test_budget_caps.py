"""Allocation never exceeds the risk budget or a sleeve (SPEC §10 steps 5–6, §11.4.4).

Candidates are already sized. A set that fits the budget, both sleeves, the
sector cap and max_tickets_shown is ticketed in full. A set that does not fit
may drop any subset, but the tickets that remain stay inside every cap and
keep the risk they were sized at (shares are not trimmed to squeeze in).

Which name wins when two candidates each fit alone but not together is open;
this test does not pick one.
"""

from __future__ import annotations

from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from tests.fakes.t6 import (
    allocate,
    cand,
    config_with_strategies,
    joined,
    position,
    require,
)

EQUITY = Decimal("100000")
PAIR = config_with_strategies({"breakout.brk": "PAPER", "catalyst.ep2": "PAPER"})
STRATEGIES = ("breakout.brk", "catalyst.ep2")
PACKS = {"breakout.brk": "Base Breakout", "catalyst.ep2": "Catalyst"}
_DROP = ("NO RISK ROOM", "NO SLEEVE ROOM", "NO SLOT", "SECTOR FULL")


@st.composite
def _books(draw):
    open_risk = Decimal(draw(st.sampled_from([0, 500, 1000, 2000, 3000, 3500, 4000])))
    n = draw(st.integers(min_value=1, max_value=4))
    rows = []
    for i in range(n):
        shares = draw(st.integers(min_value=50, max_value=1500))
        strategy = draw(st.sampled_from(STRATEGIES))
        rows.append(
            {
                "ticker": f"T{i}",
                "strategy": strategy,
                "pack": PACKS[strategy],
                "sector": f"S{i}",
                "confidence": Decimal(90 - i),
                "shares": shares,
                "ticket_risk": Decimal(shares),
            }
        )
    return open_risk, rows


@given(_books())
def test_allocation_never_exceeds_budget_or_sleeve(
    book: tuple[Decimal, list[dict[str, object]]],
) -> None:
    alloc = require("scanner.core.allocation")
    open_risk, rows = book
    budget = alloc.risk_budget(equity=EQUITY, level="FULL", config=PAIR)
    assert budget == Decimal("4000")
    sleeve = budget / Decimal(2)
    candidates = [
        cand(
            alloc,
            ticker=row["ticker"],
            strategy=row["strategy"],
            pack=row["pack"],
            sector=row["sector"],
            sector_third="top",
            confidence=row["confidence"],
            limit=Decimal("10"),
            stop_loss=Decimal("9"),
            shares=row["shares"],
            ticket_risk=row["ticket_risk"],
        )
        for row in rows
    ]
    positions = ()
    if open_risk > 0:
        positions = (
            position(
                alloc,
                ticker="HELD",
                sector="Utilities",
                avg_entry=open_risk + Decimal("1"),
                current_stop=Decimal("1"),
                qty=1,
            ),
        )
    result = allocate(
        alloc, candidates, positions=positions, equity=EQUITY, level="FULL", config=PAIR
    )
    by_ticker = {row["ticker"]: row for row in rows}
    accepted: dict[str, Decimal] = {}
    focus_sectors: list[str] = []
    for ticket in result.tickets:
        row = by_ticker[ticket.ticker]
        assert ticket.ticket_risk == row["ticket_risk"]
        assert ticket.shares == row["shares"]
        assert ticket.tier in {"FOCUS", "TIER2"}
        accepted[ticket.strategy] = accepted.get(ticket.strategy, Decimal("0")) + ticket.ticket_risk
        if ticket.tier == "FOCUS":
            focus_sectors.append(by_ticker[ticket.ticker]["sector"])
    assert sum(accepted.values(), Decimal("0")) + open_risk <= budget
    assert all(total <= sleeve for total in accepted.values())
    assert len(result.tickets) <= 4
    assert len(focus_sectors) <= 2
    assert len(focus_sectors) == len(set(focus_sectors))

    ticketed = {ticket.ticker for ticket in result.tickets}
    per_strategy: dict[str, Decimal] = {}
    for row in rows:
        so_far = per_strategy.get(row["strategy"], Decimal("0"))
        per_strategy[row["strategy"]] = so_far + row["ticket_risk"]
    total = sum((row["ticket_risk"] for row in rows), Decimal("0"))
    fits = total + open_risk <= budget and all(value <= sleeve for value in per_strategy.values())
    if fits:
        assert ticketed == {row["ticker"] for row in rows}
    else:
        dropped = [row for row in rows if row["ticker"] not in ticketed]
        assert dropped
        for row in dropped:
            hits = [w for w in result.watch if w.ticker == row["ticker"]]
            assert len(hits) == 1
            assert any(tag in joined(hits[0].reasons) for tag in _DROP)
