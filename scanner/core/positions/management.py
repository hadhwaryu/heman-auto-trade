"""SPEC §13 position management rules (pure core)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from scanner.core.risk import round_price

_PRICE_FIELDS = (
    "avg_fill",
    "stop",
    "t1",
    "entry_low",
    "last_close",
    "session_high",
    "adr_pct_at_entry",
    "ema9_at_entry",
    "ema21_at_entry",
)


@dataclass(frozen=True)
class ManagedPosition:
    ticker: str
    strategy: str
    qty: int
    avg_fill: Decimal
    stop: Decimal
    t1: Decimal
    entry_low: Decimal
    last_close: Decimal
    session_high: Decimal
    half_sold: bool
    closes_after_entry: int
    adr_pct_at_entry: Decimal
    ema9_at_entry: Decimal
    ema21_at_entry: Decimal
    sessions_to_earnings: int | None

    def __post_init__(self) -> None:
        for name in _PRICE_FIELDS:
            value = getattr(self, name)
            if not isinstance(value, Decimal):
                raise TypeError(f"{name} must be Decimal, got {value!r}")


@dataclass(frozen=True)
class ManagementAction:
    rule: str
    approval: str
    new_stop: Decimal | None
    sell_qty: int
    protect_qty: int
    broker_step: str
    trail_period: int | None = None
    trail_ema: Decimal | None = None


def _breakeven(avg_fill: Decimal, config: dict[str, Any]) -> Decimal:
    return round_price(avg_fill, kind="breakeven", config=config)


def _raised_stop(
    pos: ManagedPosition, config: dict[str, Any]
) -> ManagementAction | None:
    offset = Decimal(str(config["positions"]["stop_offset"]))
    if pos.entry_low <= pos.stop:
        return None
    raw = min(pos.entry_low - offset, pos.last_close - offset)
    new = round_price(raw, kind="stop_loss", config=config)
    if new <= pos.stop:
        return None
    return ManagementAction(
        rule="raise_stop",
        approval="tap",
        new_stop=new,
        sell_qty=0,
        protect_qty=pos.qty,
        broker_step="patch_stops",
    )


def _t1_half(pos: ManagedPosition, config: dict[str, Any]) -> ManagementAction | None:
    if pos.half_sold or pos.qty < 2:
        return None
    if pos.session_high < pos.t1:
        return None
    half = pos.qty // 2
    return ManagementAction(
        rule="t1_half_sell",
        approval="plan",
        new_stop=_breakeven(pos.avg_fill, config),
        sell_qty=half,
        protect_qty=pos.qty - half,
        broker_step="oco_breakeven",
    )


def _day3_half(pos: ManagedPosition, config: dict[str, Any]) -> ManagementAction | None:
    need = int(config["positions"]["sell_half_close_number"])
    if pos.half_sold or pos.qty < 2:
        return None
    if pos.closes_after_entry != need:
        return None
    if pos.last_close <= pos.avg_fill:
        return None
    if pos.session_high >= pos.t1:
        return None
    half = pos.qty // 2
    return ManagementAction(
        rule="day3_sell_half",
        approval="tap",
        new_stop=_breakeven(pos.avg_fill, config),
        sell_qty=half,
        protect_qty=pos.qty - half,
        broker_step="day3_sell_half",
    )


def _trail_period(pos: ManagedPosition, config: dict[str, Any]) -> int:
    split = Decimal(str(config["positions"]["trail_adr_split"]))
    if pos.adr_pct_at_entry >= split:
        return int(config["positions"]["trail_fast_ema"])
    return int(config["positions"]["trail_slow_ema"])


def _trail_exit(
    pos: ManagedPosition,
    config: dict[str, Any],
    *,
    t1_fired: bool,
) -> ManagementAction | None:
    if not pos.half_sold and not t1_fired:
        return None
    period = _trail_period(pos, config)
    fast = int(config["positions"]["trail_fast_ema"])
    ema = pos.ema9_at_entry if period == fast else pos.ema21_at_entry
    if pos.last_close >= ema:
        return None
    # SPEC §13: exit the remainder. Same-night T1 still holds full qty in state,
    # so subtract the planned half-sell; after half_sold, qty is already the remainder.
    sell_qty = pos.qty if pos.half_sold else pos.qty - (pos.qty // 2)
    return ManagementAction(
        rule="trail_exit",
        approval="tap",
        new_stop=None,
        sell_qty=sell_qty,
        protect_qty=0,
        broker_step="market_exit",
        trail_period=period,
        trail_ema=ema,
    )


def _exit_earnings(pos: ManagedPosition, config: dict[str, Any]) -> ManagementAction | None:
    if pos.sessions_to_earnings is None:
        return None
    window = int(config["positions"]["exit_before_earnings_sessions"])
    if pos.sessions_to_earnings > window:
        return None
    be = _breakeven(pos.avg_fill, config)
    if pos.half_sold and pos.stop >= be:
        return None
    return ManagementAction(
        rule="exit_before_earnings",
        approval="tap",
        new_stop=None,
        sell_qty=pos.qty,
        protect_qty=0,
        broker_step="market_exit",
    )


def evaluate_management(
    position: ManagedPosition, *, config: dict[str, Any]
) -> tuple[ManagementAction, ...]:
    if position.qty < 0:
        raise ValueError("qty must be non-negative")
    if position.qty == 0:
        return ()

    actions: list[ManagementAction] = []

    raised = _raised_stop(position, config)
    if raised is not None:
        actions.append(raised)

    t1 = _t1_half(position, config)
    day3 = _day3_half(position, config)
    if t1 is not None:
        actions.append(t1)
    elif day3 is not None:
        actions.append(day3)

    trail = _trail_exit(position, config, t1_fired=t1 is not None)
    if trail is not None:
        actions.append(trail)

    earn = _exit_earnings(position, config)
    if earn is not None:
        actions.append(earn)

    return tuple(actions)
