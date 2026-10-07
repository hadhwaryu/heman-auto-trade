"""Per-ticker indicators (SPEC §5). Inputs run oldest -> newest; the last value is today.

Windows include today unless noted (trader decision, T0); ADV and ADV$ exclude today (§5).
A window without enough bars returns None, never a partial mean.
"""

from __future__ import annotations

from collections.abc import Sequence


def _floats(values: Sequence[float]) -> list[float]:
    return [float(v) for v in values]


def range_pct(high: float, low: float) -> float:
    return (high / low - 1) * 100


def mean_range_pct(highs: Sequence[float], lows: Sequence[float], n: int) -> float | None:
    """Mean Range% of the last n bars, including today."""
    h, lo = _floats(highs), _floats(lows)
    if n <= 0 or len(h) < n or len(lo) < n:
        return None
    return sum(range_pct(a, b) for a, b in zip(h[-n:], lo[-n:], strict=True)) / n


def adr_pct(highs: Sequence[float], lows: Sequence[float], n: int) -> float | None:
    """ADR% = mean Range% over n sessions, including today."""
    return mean_range_pct(highs, lows, n)


def adv(volumes: Sequence[float], n: int) -> float | None:
    """Mean volume of the n sessions before today (today excluded)."""
    v = _floats(volumes)
    if n <= 0 or len(v) < n + 1:
        return None
    return sum(v[-n - 1 : -1]) / n


def adv_dollars(closes: Sequence[float], volumes: Sequence[float], n: int) -> float | None:
    """Mean of close x volume over the n sessions before today (today excluded)."""
    c, v = _floats(closes), _floats(volumes)
    if n <= 0 or len(c) < n + 1 or len(v) < n + 1:
        return None
    return sum(a * b for a, b in zip(c[-n - 1 : -1], v[-n - 1 : -1], strict=True)) / n


def mean_volume(volumes: Sequence[float], n: int) -> float | None:
    """Mean volume of the last n bars, including today."""
    v = _floats(volumes)
    if n <= 0 or len(v) < n:
        return None
    return sum(v[-n:]) / n


def pct_return(closes: Sequence[float], n: int) -> float | None:
    """(close_t / close_(t-n) - 1) x 100; needs n + 1 bars."""
    c = _floats(closes)
    if n <= 0 or len(c) < n + 1:
        return None
    return (c[-1] / c[-1 - n] - 1) * 100


def ema(closes: Sequence[float], n: int) -> list[float | None]:
    """SPEC §5: k = 2/(n+1), seeded with the SMA of the first n closes at index n-1."""
    c = _floats(closes)
    out: list[float | None] = [None] * len(c)
    if n <= 0 or len(c) < n:
        return out
    k = 2 / (n + 1)
    value = sum(c[:n]) / n
    out[n - 1] = value
    for i in range(n, len(c)):
        value = c[i] * k + value * (1 - k)
        out[i] = value
    return out


def ema_status(bars: int, n: int, valid_mult: int) -> str:
    """VALID after valid_mult x n sessions; SHORT (usable, flagged) after n; else NONE."""
    if bars >= valid_mult * n:
        return "VALID"
    if bars >= n:
        return "SHORT"
    return "NONE"


def rising(values: Sequence[float | None], lookback: int) -> bool | None:
    """Today's value > the value `lookback` sessions earlier."""
    if lookback <= 0 or len(values) < lookback + 1:
        return None
    today, before = values[-1], values[-1 - lookback]
    if today is None or before is None:
        return None
    return float(today) > float(before)


def prior_close(closes: Sequence[float]) -> float | None:
    """The previous session's close (trader decision, T1)."""
    c = _floats(closes)
    return c[-2] if len(c) >= 2 else None
