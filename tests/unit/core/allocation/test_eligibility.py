"""Watch-only tags, exposure levels, sector cap, shadow (SPEC §10 steps 2–4, §6.2).

A candidate removed at a step does not consume a later sector seat or slot.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import (
    CFG,
    D,
    allocate,
    cand,
    pending,
    position,
    require,
    ticket_for,
    watch_for,
)


def _alloc():
    return require("scanner.core.allocation")


def _reasons(item: object) -> tuple[str, ...]:
    return tuple(item.reasons)


def test_watch_low_confidence() -> None:
    alloc = _alloc()
    low = D(CFG["scoring"]["label_medium_min"]) - Decimal("1")
    assert low == Decimal("54")
    result = allocate(alloc, [cand(alloc, ticker="LOW", confidence=low)])
    assert result.tickets == () or all(t.ticker != "LOW" for t in result.tickets)
    assert _reasons(watch_for(result, "LOW")) == ("Low confidence",)


def test_watch_earnings_soon() -> None:
    alloc = _alloc()
    result = allocate(alloc, [cand(alloc, ticker="ERN", tags=("EARNINGS SOON",))])
    assert _reasons(watch_for(result, "ERN")) == ("EARNINGS SOON",)


def test_watch_sympathy() -> None:
    alloc = _alloc()
    result = allocate(alloc, [cand(alloc, ticker="SYM", tags=("SYMPATHY",))])
    assert _reasons(watch_for(result, "SYM")) == ("SYMPATHY",)


def test_watch_unexplained() -> None:
    alloc = _alloc()
    result = allocate(alloc, [cand(alloc, ticker="UNX", tags=("UNEXPLAINED",))])
    assert _reasons(watch_for(result, "UNX")) == ("UNEXPLAINED",)


def test_watch_catalyst_unverified_names_the_source() -> None:
    alloc = _alloc()
    result = allocate(
        alloc,
        [
            cand(
                alloc,
                ticker="UNV",
                strategy="catalyst.ep2",
                pack="Catalyst",
                tags=("CATALYST UNVERIFIED",),
                failing_sources=("finnhub",),
            )
        ],
    )
    reasons = _reasons(watch_for(result, "UNV"))
    assert "CATALYST UNVERIFIED" in " ".join(reasons)
    assert any("finnhub" in reason for reason in reasons)
    assert all(t.ticker != "UNV" for t in result.tickets)


def test_watch_already_holding() -> None:
    alloc = _alloc()
    held = position(alloc, ticker="HELD", sector="Energy")
    result = allocate(
        alloc,
        [cand(alloc, ticker="HELD", sector="Energy", confidence=Decimal("90"))],
        positions=(held,),
    )
    assert _reasons(watch_for(result, "HELD")) == ("already holding",)


def test_low_confidence_beats_a_later_sizing_tag() -> None:
    # Step 2 runs before sizing tags. The row is Low confidence, not TOO SMALL.
    alloc = _alloc()
    result = allocate(
        alloc,
        [
            cand(
                alloc,
                ticker="LOW",
                confidence=Decimal("54"),
                shares=0,
                ticket_risk=Decimal("0"),
                sizing_tag="TOO SMALL",
                binding="risk",
            )
        ],
    )
    assert _reasons(watch_for(result, "LOW")) == ("Low confidence",)


def test_half_medium_is_exposure_and_full_keeps_medium_as_tier_2() -> None:
    alloc = _alloc()
    medium = D(CFG["scoring"]["label_medium_min"])
    high = D(CFG["scoring"]["label_high_min"])
    assert medium == Decimal("55")
    assert high == Decimal("75")
    # Exactly 74 is still Medium. Top-third sector, so the only HALF block is the label.
    at_half = allocate(
        alloc,
        [cand(alloc, ticker="MED", confidence=high - Decimal("1"), sector_third="top")],
        level="HALF",
    )
    assert _reasons(watch_for(at_half, "MED")) == ("EXPOSURE",)
    # Exactly 55 is eligible at FULL (not Low) but not FOCUS. It is Tier 2.
    at_full = allocate(
        alloc,
        [
            cand(
                alloc,
                ticker="MED",
                confidence=medium,
                sector="Health Care",
                sector_third="bottom",
            ),
            cand(alloc, ticker="HI", confidence=high, sector="Industrials"),
        ],
    )
    assert ticket_for(at_full, "HI").tier == "FOCUS"
    assert ticket_for(at_full, "MED").tier == "TIER2"


def test_half_breakout_needs_top_third_sector_rs() -> None:
    # A High breakout in the middle third is not a ticket. The watch tag for
    # this step-3 case is not named in §10 (only HALF Medium is tagged
    # EXPOSURE), so the test checks that the row is kept and not ticketed.
    alloc = _alloc()
    blocked = allocate(
        alloc,
        [cand(alloc, ticker="MID", confidence=Decimal("80"), sector_third="middle")],
        level="HALF",
    )
    assert all(t.ticker != "MID" for t in blocked.tickets)
    assert _reasons(watch_for(blocked, "MID"))
    kept = allocate(
        alloc,
        [cand(alloc, ticker="TOP", confidence=Decimal("80"), sector_third="top")],
        level="HALF",
    )
    assert ticket_for(kept, "TOP").tier == "FOCUS"


def test_defensive_keeps_only_high_ep2_and_dep() -> None:
    alloc = _alloc()
    ep2 = cand(
        alloc,
        ticker="EP2",
        strategy="catalyst.ep2",
        pack="Catalyst",
        confidence=Decimal("90"),
        sector="Technology",
    )
    dep = cand(
        alloc,
        ticker="DEP",
        strategy="catalyst.dep",
        pack="Catalyst",
        confidence=Decimal("88"),
        sector="Health Care",
    )
    brk = cand(
        alloc,
        ticker="BRK",
        confidence=Decimal("95"),
        sector="Industrials",
        sector_third="top",
    )
    medium_ep = cand(
        alloc,
        ticker="MEP",
        strategy="catalyst.ep2",
        pack="Catalyst",
        confidence=Decimal("70"),
        sector="Energy",
    )
    result = allocate(alloc, [brk, medium_ep, dep, ep2], level="DEFENSIVE")
    assert {t.ticker for t in result.tickets} == {"EP2", "DEP"}
    assert all(t.tier == "FOCUS" for t in result.tickets)
    # §10 names EXPOSURE only for HALF Medium. DEFENSIVE rejects are Watch rows;
    # the tag string is open question 12.
    for ticker in ("BRK", "MEP"):
        assert _reasons(watch_for(result, ticker))


def test_shadow_never_becomes_a_ticket_or_a_watch_row() -> None:
    # breakout.vcp is SHADOW in config.yaml. No ticket and no message row.
    alloc = _alloc()
    assert CFG["strategies"]["breakout.vcp"]["state"] == "SHADOW"
    shadow = cand(
        alloc,
        ticker="SHD",
        strategy="breakout.vcp",
        pack="Base Breakout",
        state="SHADOW",
        confidence=Decimal("99"),
        sector="Materials",
    )
    paper = cand(alloc, ticker="PAP", confidence=Decimal("80"), sector="Energy")
    result = allocate(alloc, [shadow, paper])
    assert all(t.ticker != "SHD" for t in result.tickets)
    assert all(w.ticker != "SHD" for w in result.watch)
    assert ticket_for(result, "PAP").tier == "FOCUS"


def test_sector_cap_blocks_when_two_are_already_open() -> None:
    alloc = _alloc()
    assert int(CFG["allocation"]["max_positions_per_sector"]) == 2
    held = (
        position(alloc, ticker="H1", sector="Technology"),
        position(
            alloc,
            ticker="H2",
            sector="Technology",
            avg_entry=Decimal("20"),
            current_stop=Decimal("19"),
            qty=10,
        ),
    )
    blocked = cand(alloc, ticker="NEW", sector="Technology", confidence=Decimal("90"))
    free = cand(alloc, ticker="OTH", sector="Energy", confidence=Decimal("80"))
    result = allocate(alloc, [blocked, free], positions=held)
    assert _reasons(watch_for(result, "NEW")) == ("SECTOR FULL",)
    assert ticket_for(result, "OTH").tier == "FOCUS"


def test_one_open_seat_still_allows_a_new_ticket() -> None:
    alloc = _alloc()
    held = position(alloc, ticker="H1", sector="Technology")
    result = allocate(
        alloc,
        [cand(alloc, ticker="NEW", sector="Technology", confidence=Decimal("90"))],
        positions=(held,),
    )
    assert ticket_for(result, "NEW")


def test_pending_entry_counts_toward_the_sector_cap() -> None:
    alloc = _alloc()
    held = position(alloc, ticker="H1", sector="Technology")
    waiting = pending(alloc, ticker="PEND", sector="Technology")
    blocked = allocate(
        alloc,
        [cand(alloc, ticker="NEW", sector="Technology", confidence=Decimal("90"))],
        positions=(held,),
        pending=(waiting,),
    )
    assert _reasons(watch_for(blocked, "NEW")) == ("SECTOR FULL",)
    one_pending = allocate(
        alloc,
        [cand(alloc, ticker="NEW", sector="Technology", confidence=Decimal("90"))],
        pending=(waiting,),
    )
    assert ticket_for(one_pending, "NEW")


def test_sector_cap_allows_two_and_focus_keeps_one_per_sector() -> None:
    # Cap is 2, so both names are tickets. FOCUS allows 1 per sector, so the
    # higher confidence is FOCUS and the other is Tier 2, not SECTOR FULL.
    alloc = _alloc()
    assert int(CFG["allocation"]["max_new_entries_per_sector"]) == 1
    first = cand(alloc, ticker="A", sector="Technology", confidence=Decimal("90"))
    second = cand(alloc, ticker="B", sector="Technology", confidence=Decimal("80"))
    result = allocate(alloc, [second, first])
    assert ticket_for(result, "A").tier == "FOCUS"
    assert ticket_for(result, "B").tier == "TIER2"
    assert all(w.ticker not in {"A", "B"} for w in result.watch)


def test_low_confidence_does_not_consume_the_last_sector_seat() -> None:
    # One Technology seat is left. The Low name is removed at step 2, so the
    # High name in that sector still gets the seat.
    alloc = _alloc()
    held = position(alloc, ticker="H1", sector="Technology")
    low = cand(
        alloc,
        ticker="LOW",
        confidence=Decimal("54"),
        sector="Technology",
        ticket_risk=Decimal("5000"),
        shares=5000,
        limit=Decimal("2"),
        stop_loss=Decimal("1"),
    )
    high = cand(alloc, ticker="HIGH", confidence=Decimal("90"), sector="Technology")
    result = allocate(alloc, [low, high], positions=(held,))
    assert _reasons(watch_for(result, "LOW")) == ("Low confidence",)
    assert ticket_for(result, "HIGH")
