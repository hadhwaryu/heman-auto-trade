"""Oracles for T10 position-management tests (SPEC §13, §11.1).

These helpers do not import the management module. They restate the spec so a
wrong implementation fails against the formula, not against itself.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from scanner.app.config import load_config
from scanner.core.risk import round_price

CFG: dict[str, Any] = load_config()

RULES = frozenset(
    {
        "raise_stop",
        "t1_half_sell",
        "day3_sell_half",
        "trail_exit",
        "exit_before_earnings",
    }
)


def D(text: str) -> Decimal:
    return Decimal(text)


def breakeven_stop(avg_fill: Decimal, config: dict[str, Any]) -> Decimal:
    """§11.1: breakeven ceilings to the nearest tick at or above the average fill."""
    return round_price(avg_fill, kind="breakeven", config=config)


def raised_stop(
    *,
    entry_low: Decimal,
    last_close: Decimal,
    stop: Decimal,
    config: dict[str, Any],
) -> Decimal | None:
    """§13 raise-stop target, or None when the rule does not fire.

    Condition: entry-day low > current stop.
    Target: min(entry-day low − offset, last close − offset), rounded up (§11.1).
    The target must be strictly above the current stop.
    """
    offset = Decimal(str(config["positions"]["stop_offset"]))
    if entry_low <= stop:
        return None
    raw = min(entry_low - offset, last_close - offset)
    new = round_price(raw, kind="stop_loss", config=config)
    if new <= stop:
        return None
    return new


def trail_period(adr_pct: Decimal, config: dict[str, Any]) -> int:
    """EMA9 when ADR% >= trail_adr_split, otherwise EMA21. Both come from config."""
    split = Decimal(str(config["positions"]["trail_adr_split"]))
    fast = int(config["positions"]["trail_fast_ema"])
    slow = int(config["positions"]["trail_slow_ema"])
    return fast if adr_pct >= split else slow


def quiet_position(**overrides: Any) -> dict[str, Any]:
    """A position on which no §13 rule fires until a test changes one input."""
    base: dict[str, Any] = {
        "ticker": "QFAI",
        "strategy": "BRK",
        "qty": 100,
        "avg_fill": D("50"),
        "stop": D("48"),
        "t1": D("56"),
        "entry_low": D("47"),
        "last_close": D("50"),
        "session_high": D("51"),
        "half_sold": False,
        "closes_after_entry": 0,
        "adr_pct_at_entry": D("4"),
        "ema9_at_entry": D("40"),
        "ema21_at_entry": D("30"),
        "sessions_to_earnings": None,
    }
    base.update(overrides)
    return base
