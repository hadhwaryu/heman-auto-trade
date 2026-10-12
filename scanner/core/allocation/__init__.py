"""Which PAPER candidates become tickets (SPEC §10), in the spec's step order.

A name removed at a step does not consume a later sector seat, budget, sleeve, or slot.
SHADOW names are omitted entirely. Shares are not trimmed to fit a cap.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

_BLOCKING = ("EARNINGS SOON", "SYMPATHY", "UNEXPLAINED", "CATALYST UNVERIFIED")
_EP_STRATEGIES = frozenset({"catalyst.ep2", "catalyst.dep"})


@dataclass(frozen=True)
class JournalStats:
    alerts: int
    expectancy: Decimal


@dataclass(frozen=True)
class CandidateInput:
    ticker: str
    strategy: str
    pack: str
    state: str
    confidence: Decimal
    sector: str
    sector_third: str
    tags: tuple[str, ...]
    failing_sources: tuple[str, ...]
    limit: Decimal
    stop_loss: Decimal
    shares: int
    ticket_risk: Decimal
    sizing_tag: str | None
    binding: str


@dataclass(frozen=True)
class Position:
    ticker: str
    sector: str
    avg_entry: Decimal
    current_stop: Decimal
    qty: int


@dataclass(frozen=True)
class Pending:
    ticker: str
    sector: str
    strategy: str
    limit: Decimal
    stop_loss: Decimal
    shares: int


@dataclass(frozen=True)
class Ticket:
    ticker: str
    strategy: str
    tier: str
    tags: tuple[str, ...]
    ticket_risk: Decimal
    shares: int
    binding: str


@dataclass(frozen=True)
class WatchItem:
    ticker: str
    strategy: str
    reasons: tuple[str, ...]
    binding: str | None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class AllocationResult:
    tickets: tuple[Ticket, ...]
    watch: tuple[WatchItem, ...]


def _paper(config: Mapping[str, Any]) -> tuple[str, ...]:
    return tuple(
        key for key, row in config["strategies"].items() if row["state"] == "PAPER"
    )


def sleeve_weights(
    strategies: Sequence[str],
    stats: Mapping[str, JournalStats],
    config: Mapping[str, Any],
) -> dict[str, Decimal]:
    """Equal until every named strategy has sleeve_min_alerts; then expectancy shares.

    The clamp-and-renormalize loop, mixed alert counts, and an all-zero expectancy
    book are open (PROGRESS question 14). This returns equal weights when any
    strategy is under the alert minimum, or when the expectancy sum is 0.
    """
    names = tuple(strategies)
    if not names:
        return {}
    minimum = int(config["allocation"]["sleeve_min_alerts"])
    if any(stats[name].alerts < minimum for name in names):
        count = Decimal(len(names))
        share = Decimal(1) / count
        weights = {name: share for name in names[:-1]}
        weights[names[-1]] = Decimal(1) - share * (count - 1)
        return weights
    raw = {name: max(stats[name].expectancy, Decimal(0)) for name in names}
    total = sum(raw.values(), Decimal(0))
    if total == 0:
        weight = Decimal(1) / Decimal(len(names))
        return {name: weight for name in names}
    return {name: raw[name] / total for name in names}


def open_risk(positions: Sequence[Position], pending: Sequence[Pending]) -> Decimal:
    """max(0, (avg_entry − stop) × qty) plus each pending (limit − stop) × shares."""
    live = Decimal(0)
    for row in positions:
        live += max(Decimal(0), (row.avg_entry - row.current_stop) * Decimal(row.qty))
    working = sum(
        ((row.limit - row.stop_loss) * Decimal(row.shares) for row in pending),
        Decimal(0),
    )
    return live + working


def risk_budget(*, equity: Decimal, level: str, config: Mapping[str, Any]) -> Decimal:
    """equity × max_open_risk_pct × the exposure-level multiplier."""
    pct = Decimal(str(config["allocation"]["max_open_risk_pct"]))
    mult = Decimal(str(config["market"]["level_multiplier"][level]))
    return equity * pct / Decimal(100) * mult


def _pack_index(pack: str, config: Mapping[str, Any]) -> int:
    order = list(config["allocation"]["tie_break_pack_order"])
    try:
        return order.index(pack)
    except ValueError:
        return len(order)


def _beats(
    left: CandidateInput,
    right: CandidateInput,
    stats: Mapping[str, JournalStats],
    config: Mapping[str, Any],
) -> bool:
    """True when left outranks right. Expectancy only when both have the alert minimum."""
    minimum = int(config["allocation"]["strategy_rank_min_alerts"])
    left_stats = stats[left.strategy]
    right_stats = stats[right.strategy]
    if left_stats.alerts >= minimum and right_stats.alerts >= minimum:
        if left_stats.expectancy != right_stats.expectancy:
            return left_stats.expectancy > right_stats.expectancy
    elif left.confidence != right.confidence:
        return left.confidence > right.confidence
    return _pack_index(left.pack, config) < _pack_index(right.pack, config)


def _watch(row: CandidateInput, reasons: tuple[str, ...]) -> WatchItem:
    return WatchItem(row.ticker, row.strategy, reasons, row.binding, row.tags)


def _blocking(
    row: CandidateInput, held: set[str], config: Mapping[str, Any]
) -> tuple[str, ...] | None:
    low = Decimal(str(config["scoring"]["label_medium_min"]))
    if row.confidence < low:
        return ("Low confidence",)
    for tag in _BLOCKING:
        if tag in row.tags:
            if tag == "CATALYST UNVERIFIED" and row.failing_sources:
                return (tag, *row.failing_sources)
            return (tag,)
    if row.ticker in held:
        return ("already holding",)
    return None


def _exposure(row: CandidateInput, level: str, config: Mapping[str, Any]) -> tuple[str, ...] | None:
    """HALF Medium is EXPOSURE. Other step-3 rejects stay Watch rows.

    The tag for a HALF breakout outside the top third, and for a DEFENSIVE
    name that is not a High EP2/DEP, is open (PROGRESS question 12). Those
    rows use EXPOSURE so they are not dropped.
    """
    high = Decimal(str(config["scoring"]["label_high_min"]))
    if level == "HALF":
        if row.confidence < high:
            return ("EXPOSURE",)
        if row.pack != "Catalyst" and row.sector_third != "top":
            return ("EXPOSURE",)
    if level == "DEFENSIVE" and (
        row.strategy not in _EP_STRATEGIES or row.confidence < high
    ):
        return ("EXPOSURE",)
    return None


def allocate(
    candidates: Sequence[CandidateInput],
    *,
    stats: Mapping[str, JournalStats],
    positions: Sequence[Position],
    pending: Sequence[Pending],
    equity: Decimal,
    level: str,
    config: Mapping[str, Any],
) -> AllocationResult:
    """Steps 1–7. Sizing (step 8) has already stamped shares and ticket_risk."""
    paper = [row for row in candidates if row.state == "PAPER"]
    by_ticker: dict[str, list[CandidateInput]] = {}
    for row in paper:
        by_ticker.setdefault(row.ticker, []).append(row)

    winners: list[CandidateInput] = []
    for group in by_ticker.values():
        winner = group[0]
        for other in group[1:]:
            if _beats(other, winner, stats, config):
                winner = other
        lost = tuple(other.strategy for other in group if other is not winner)
        winners.append(
            CandidateInput(
                ticker=winner.ticker,
                strategy=winner.strategy,
                pack=winner.pack,
                state=winner.state,
                confidence=winner.confidence,
                sector=winner.sector,
                sector_third=winner.sector_third,
                tags=(*winner.tags, *lost),
                failing_sources=winner.failing_sources,
                limit=winner.limit,
                stop_loss=winner.stop_loss,
                shares=winner.shares,
                ticket_risk=winner.ticket_risk,
                sizing_tag=winner.sizing_tag,
                binding=winner.binding,
            )
        )

    held = {pos.ticker for pos in positions}
    sector_count: dict[str, int] = {}
    for pos in positions:
        sector_count[pos.sector] = sector_count.get(pos.sector, 0) + 1
    for order in pending:
        sector_count[order.sector] = sector_count.get(order.sector, 0) + 1
    sector_cap = int(config["allocation"]["max_positions_per_sector"])

    rank_alerts = int(config["allocation"]["strategy_rank_min_alerts"])

    def _order(row: CandidateInput) -> tuple[Decimal, Decimal, int, str]:
        # Strategy rank, then confidence. Expectancy is the rank once that
        # strategy has the alert minimum; otherwise confidence decides.
        book = stats.get(row.strategy)
        if book is not None and book.alerts >= rank_alerts:
            expectancy = book.expectancy
        else:
            expectancy = Decimal(0)
        return (-expectancy, -row.confidence, _pack_index(row.pack, config), row.ticker)

    ordered = sorted(winners, key=_order)
    budget = risk_budget(equity=equity, level=level, config=config)
    weights = sleeve_weights(_paper(config), stats, config)
    used_risk = open_risk(positions, pending)
    used_sleeve: dict[str, Decimal] = {}
    watch: list[WatchItem] = []
    seated: list[CandidateInput] = []
    for row in ordered:
        blocked = _blocking(row, held, config)
        if blocked is not None:
            watch.append(_watch(row, blocked))
            continue
        exposed = _exposure(row, level, config)
        if exposed is not None:
            watch.append(_watch(row, exposed))
            continue
        if sector_count.get(row.sector, 0) >= sector_cap:
            watch.append(_watch(row, ("SECTOR FULL",)))
            continue
        if row.shares == 0:
            tag = row.sizing_tag if row.sizing_tag is not None else "TOO SMALL"
            watch.append(_watch(row, (tag,)))
            continue
        weight = weights.get(row.strategy, Decimal(0))
        sleeve_cap = budget * weight
        sleeve_used = used_sleeve.get(row.strategy, Decimal(0))
        over_budget = row.ticket_risk > budget or used_risk + row.ticket_risk > budget
        over_sleeve = row.ticket_risk > sleeve_cap or sleeve_used + row.ticket_risk > sleeve_cap
        # A ticket bigger than the whole budget is NO RISK ROOM. A ticket that
        # fits the budget but not its sleeve is NO SLEEVE ROOM, even when an
        # earlier ticket has also used the remaining budget.
        if over_budget and row.ticket_risk > budget:
            watch.append(_watch(row, ("NO RISK ROOM",)))
            continue
        if over_sleeve:
            watch.append(_watch(row, ("NO SLEEVE ROOM",)))
            continue
        if over_budget:
            watch.append(_watch(row, ("NO RISK ROOM",)))
            continue
        used_risk += row.ticket_risk
        used_sleeve[row.strategy] = sleeve_used + row.ticket_risk
        sector_count[row.sector] = sector_count.get(row.sector, 0) + 1
        seated.append(row)

    high_min = Decimal(str(config["scoring"]["label_high_min"]))
    focus_cap = int(config["allocation"]["max_new_entries"])
    per_sector = int(config["allocation"]["max_new_entries_per_sector"])
    shown = int(config["allocation"]["max_tickets_shown"])
    focus_n = 0
    focus_in_sector: dict[str, int] = {}
    tickets: list[Ticket] = []
    for row in seated:
        tier: str | None = None
        sector_focus = focus_in_sector.get(row.sector, 0)
        if row.confidence >= high_min and focus_n < focus_cap and sector_focus < per_sector:
            tier = "FOCUS"
            focus_n += 1
            focus_in_sector[row.sector] = sector_focus + 1
        elif len(tickets) < shown:
            tier = "TIER2"
        if tier is None:
            watch.append(_watch(row, ("NO SLOT",)))
            continue
        tickets.append(
            Ticket(
                ticker=row.ticker,
                strategy=row.strategy,
                tier=tier,
                tags=row.tags,
                ticket_risk=row.ticket_risk,
                shares=row.shares,
                binding=row.binding,
            )
        )
    return AllocationResult(tuple(tickets), tuple(watch))
