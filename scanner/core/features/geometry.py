"""Base geometry helpers for breakout rules (SPEC §8.1 rules 1-3)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class BaseGeometry:
    low_l: float
    low_l_index: int
    high_h: float
    high_h_index: int
    move_pct: float
    base_sessions: int
    base_low: float
    depth_pct: float


def base_geometry(
    highs: Sequence[float], lows: Sequence[float], lookback: int
) -> BaseGeometry | None:
    """L = lowest low of the last `lookback` bars (incl. today); H = highest high after L's
    bar; base = bars after H. Indices are positions in the inputs (earliest on ties)."""
    h, lo = [float(x) for x in highs], [float(x) for x in lows]
    n = len(h)
    if lookback <= 0 or n < lookback or len(lo) != n:
        return None
    start = n - lookback
    l_index = min(range(start, n), key=lambda i: (lo[i], i))
    if l_index >= n - 1:
        return None
    h_index = max(range(l_index + 1, n), key=lambda i: (h[i], -i))
    high_h = h[h_index]
    base_sessions = n - 1 - h_index
    base_low = min(lo[h_index + 1 :]) if base_sessions > 0 else lo[h_index]
    return BaseGeometry(
        low_l=lo[l_index],
        low_l_index=l_index,
        high_h=high_h,
        high_h_index=h_index,
        move_pct=(high_h / lo[l_index] - 1) * 100,
        base_sessions=base_sessions,
        base_low=base_low,
        depth_pct=(high_h - base_low) / high_h * 100,
    )
