"""Sizing, the drawdown brake, and targets (SPEC §11.2–§11.3).

Money is Decimal. §11.1 rounding is T7: prices here are already on the cent grid.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any


def _money(name: str, value: object) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal, got {value!r}")
    return value


def _floor(numer: Decimal, denom: Decimal) -> int:
    if denom <= 0:
        return 0
    return int((numer / denom).to_integral_value(rounding=ROUND_FLOOR))


def risk_percent(*, level: str, brake_on: bool, config: Mapping[str, Any]) -> Decimal:
    """max(min_risk_pct, base × level multiplier × brake multiplier). Percent units."""
    risk = config["risk"]
    base = _money("base_risk_pct", Decimal(str(risk["base_risk_pct"])))
    floor = _money("min_risk_pct", Decimal(str(risk["min_risk_pct"])))
    level_mult = Decimal(str(config["market"]["level_multiplier"][level]))
    brake = Decimal(str(risk["brake_multiplier"])) if brake_on else Decimal(1)
    return max(floor, base * level_mult * brake)


def drawdown_brake(
    *, losing_streak: int, mtd_pnl_pct: Decimal, config: Mapping[str, Any]
) -> bool:
    """On after the losing-streak count, or when month-to-date P&L is at or below the line."""
    risk = config["risk"]
    streak_on = losing_streak >= int(risk["brake_losing_streak"])
    pnl_on = mtd_pnl_pct <= Decimal(str(risk["brake_mtd_pnl_pct"]))
    return streak_on or pnl_on


def next_losing_streak(prior: int, *, won: bool) -> int:
    """A win clears the streak. A loss adds one."""
    if won:
        return 0
    return prior + 1


@dataclass(frozen=True)
class SizeResult:
    shares: int
    risk_pct: Decimal
    risk_dollars: Decimal
    per_share_risk: Decimal
    ticket_risk: Decimal
    binding: str
    tag: str | None
    buy_stop: Decimal
    stop_loss: Decimal
    limit: Decimal


def size_position(
    *,
    equity: Decimal,
    buy_stop: Decimal,
    stop_loss: Decimal,
    limit: Decimal,
    risk_pct: Decimal,
    open_exposure: Decimal,
    buying_power: Decimal,
    config: Mapping[str, Any],
) -> SizeResult:
    """shares = max(0, min of the four floors). The binding floor names a zero-share tag."""
    equity = _money("equity", equity)
    buy_stop = _money("buy_stop", buy_stop)
    stop_loss = _money("stop_loss", stop_loss)
    limit = _money("limit", limit)
    risk_pct = _money("risk_pct", risk_pct)
    open_exposure = _money("open_exposure", open_exposure)
    buying_power = _money("buying_power", buying_power)
    risk_cfg = config["risk"]
    per_share = limit - stop_loss
    risk_dollars = equity * risk_pct / Decimal(100)
    position_dollars = equity * Decimal(str(risk_cfg["position_cap_pct"])) / Decimal(100)
    room_dollars = (
        equity * Decimal(str(risk_cfg["exposure_cap_pct"])) / Decimal(100) - open_exposure
    )
    floors = {
        "risk": _floor(risk_dollars, per_share),
        "position_cap": _floor(position_dollars, limit),
        "exposure": _floor(room_dollars, limit),
        "buying_power": _floor(buying_power, limit),
    }
    raw = min(floors.values())
    binding = next(name for name, value in floors.items() if value == raw)
    shares = max(0, raw)
    tag: str | None = None
    if shares == 0:
        if binding == "risk":
            tag = "TOO SMALL"
        elif binding == "buying_power":
            tag = "NO BP"
        else:
            tag = "NO ROOM"
    return SizeResult(
        shares=shares,
        risk_pct=risk_pct,
        risk_dollars=risk_dollars,
        per_share_risk=per_share,
        ticket_risk=Decimal(shares) * per_share,
        binding=binding,
        tag=tag,
        buy_stop=buy_stop,
        stop_loss=stop_loss,
        limit=limit,
    )


@dataclass(frozen=True)
class Targets:
    planning_r: Decimal
    t1: Decimal
    t2: Decimal
    reward_to_risk: Decimal


def preview_targets(
    *,
    kind: str,
    buy_stop: Decimal,
    stop_loss: Decimal,
    high_minus_low: Decimal | None,
    day1_high: Decimal | None,
    prior_close: Decimal | None,
    config: Mapping[str, Any],
) -> Targets:
    """Planning R is buy_stop − stop_loss. R:R is one decimal, half up."""
    risk = config["risk"]
    planning_r = buy_stop - stop_loss
    t1 = buy_stop + Decimal(str(risk["t1_r_mult"])) * planning_r
    if kind == "breakout":
        span = Decimal(0) if high_minus_low is None else high_minus_low
        t2 = buy_stop + Decimal(str(risk["t2_range_mult"])) * span
    else:
        high = Decimal(0) if day1_high is None else day1_high
        prior = Decimal(0) if prior_close is None else prior_close
        t2 = buy_stop + (high - prior)
    reward = (t2 - buy_stop) / planning_r
    return Targets(
        planning_r=planning_r,
        t1=t1,
        t2=t2,
        reward_to_risk=reward.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP),
    )


def t1_after_fill(*, avg_fill: Decimal, stop_loss: Decimal, config: Mapping[str, Any]) -> Decimal:
    """T1 = avg_fill + t1_r_mult × (avg_fill − stop_loss). Already on the grid in T6."""
    r_real = avg_fill - stop_loss
    return avg_fill + Decimal(str(config["risk"]["t1_r_mult"])) * r_real


def round_price(price: Decimal, *, kind: str, config: Mapping[str, Any]) -> Decimal:
    """§11.1. Limit floors to the tick. Every other kind ceilings. On-tick stays."""
    if not isinstance(price, Decimal):
        raise TypeError(f"price must be a Decimal, got {price!r}")
    step = Decimal(str(config["risk"]["price_tick"]))
    rounding = ROUND_FLOOR if kind == "limit" else ROUND_CEILING
    units = (price / step).to_integral_value(rounding=rounding)
    return units * step


@dataclass(frozen=True)
class RoundedLevels:
    buy_stop: Decimal
    limit: Decimal
    stop_loss: Decimal
    t1: Decimal | None
    valid: bool
    reason: str | None


def round_levels(
    *,
    pivot: Decimal,
    stop_loss: Decimal,
    adr_pct: Decimal,
    t1: Decimal | None,
    config: Mapping[str, Any],
) -> RoundedLevels:
    """Limit uses the unrounded pivot. INVALID LEVELS keeps the rounded prices."""
    mult = Decimal(str(config["risk"]["limit_adr_mult"]))
    raw_limit = pivot * (1 + mult * adr_pct / Decimal(100))
    buy = round_price(pivot, kind="buy_stop", config=config)
    limit = round_price(raw_limit, kind="limit", config=config)
    stop = round_price(stop_loss, kind="stop_loss", config=config)
    rounded_t1 = None if t1 is None else round_price(t1, kind="t1", config=config)
    tick = Decimal(str(config["risk"]["price_tick"]))
    ordered = stop < buy <= limit and buy - stop >= tick
    return RoundedLevels(
        buy_stop=buy,
        limit=limit,
        stop_loss=stop,
        t1=rounded_t1,
        valid=ordered,
        reason=None if ordered else "INVALID LEVELS",
    )


def trade_result_r(
    *, entry_value: Decimal, exit_value: Decimal, entry_qty: int, r_real: Decimal
) -> Decimal:
    """(exit_value − entry_value) / (entry_qty × R_real). Partials are weighted by quantity."""
    return (exit_value - entry_value) / (Decimal(entry_qty) * r_real)
