"""Market rows (SPEC §5): breadth50, exposure level, uptrend cross-check, index trend."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from scanner.core.features.indicators import ema, rising


@dataclass(frozen=True)
class BreadthInput:
    bars: int
    close: float
    ema50: float | None


def breadth50(rows: Iterable[BreadthInput], min_history: int) -> float | None:
    """% of stocks with >= min_history sessions whose close > EMA50."""
    eligible = above = 0
    for row in rows:
        if row.bars < min_history or row.ema50 is None:
            continue
        eligible += 1
        if row.close > row.ema50:
            above += 1
    return None if eligible == 0 else above * 100 / eligible


def exposure_level(breadth: float, cfg_market: Mapping[str, Any]) -> tuple[str, Decimal]:
    """FULL above breadth_full; HALF from breadth_half to breadth_full; DEFENSIVE below."""
    if breadth > float(cfg_market["breadth_full"]):
        level = "FULL"
    elif breadth >= float(cfg_market["breadth_half"]):
        level = "HALF"
    else:
        level = "DEFENSIVE"
    return level, Decimal(str(cfg_market["level_multiplier"][level]))


def breadth_flag(level: str, uptrend: Decimal | None, cfg_market: Mapping[str, Any]) -> str | None:
    if uptrend is None:
        return "uptrend n/a"
    if level == "FULL" and uptrend < Decimal(str(cfg_market["uptrend_low"])):
        return "BREADTH DISAGREE"
    if level == "DEFENSIVE" and uptrend > Decimal(str(cfg_market["uptrend_high"])):
        return "BREADTH DISAGREE"
    return None


def index_trend(closes: Sequence[float], fast: int, slow: int, lookback: int) -> str:
    """UP if EMA_fast > EMA_slow and both are rising; otherwise DOWN."""
    fast_ema, slow_ema = ema(closes, fast), ema(closes, slow)
    if not fast_ema or fast_ema[-1] is None or slow_ema[-1] is None:
        return "DOWN"
    both_rising = rising(fast_ema, lookback) is True and rising(slow_ema, lookback) is True
    return "UP" if fast_ema[-1] > slow_ema[-1] and both_rising else "DOWN"
