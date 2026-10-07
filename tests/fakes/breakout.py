"""Hand-built bars, feature rows and contexts for the T4 breakout tests (SPEC §8, §9).

Bars are zero-range (open = high = low = close = the path value) unless a test overrides a
bar, so every high/low is a number written in the test. Paths are linear between anchors
and rounded to cents, so every price has an exact short decimal form.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

import pandas as pd

from scanner.app.config import load_config
from scanner.app.strategy_loader import plugin_config
from scanner.core.features.indicators import ema
from scanner.core.strategies.base import Context

CFG = load_config()
AS_OF = date(2026, 9, 25)  # a Friday
# Next sessions after AS_OF (weekdays; a context only needs some ordered list of sessions).
UPCOMING: list[date] = [d.date() for d in pd.bdate_range(AS_OF + timedelta(days=1), periods=15)]
MARKET: dict[str, Any] = {"date": AS_OF, "level": "FULL", "index_trend": "UP"}


def path(anchors: Sequence[tuple[int, float]]) -> list[float]:
    """Linear interpolation between (index, price) anchors, rounded to cents."""
    out: list[float] = []
    for (i0, p0), (i1, p1) in itertools.pairwise(anchors):
        for i in range(i0, i1):
            out.append(round(p0 + (p1 - p0) * (i - i0) / (i1 - i0), 2))
    out.append(float(anchors[-1][1]))
    return out


def bars(
    ticker: str,
    closes: Sequence[float],
    *,
    highs: Sequence[float] | None = None,
    lows: Sequence[float] | None = None,
    volumes: Sequence[float] | None = None,
    as_of: date = AS_OF,
) -> pd.DataFrame:
    n = len(closes)
    dates = [d.date() for d in pd.bdate_range(end=as_of, periods=n)]
    return pd.DataFrame(
        {
            "date": dates,
            "key": ticker,
            "ticker": ticker,
            "open": list(closes),
            "high": list(highs) if highs is not None else list(closes),
            "low": list(lows) if lows is not None else list(closes),
            "close": list(closes),
            "volume": list(volumes) if volumes is not None else [1_000_000.0] * n,
        }
    )


def with_today(frame: pd.DataFrame, *, high: float, low: float, close: float) -> pd.DataFrame:
    """Override today's (last) bar."""
    out = frame.copy()
    i = out.index[-1]
    out.loc[i, ["high", "low", "close"]] = [high, low, close]
    return out


def feature_row(ticker: str, **over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "key": ticker,
        "ticker": ticker,
        "date": AS_OF,
        "bars": 300,
        "close": 76.0,
        "prior_close": 75.5,
        "adr_pct": 5.5,
        "adv": 1_000_000.0,
        "adv_dollars": 76_000_000.0,
        "ema9": 75.0,
        "ema21": 74.0,
        "ema50": 70.0,
        "ema150": 60.0,
        "ema200": 55.0,
        "ema21_rising": True,
        "rs_score": 50.0,
        "rs_rank": 85,
        "leader": None,
        "sector": "Technology",
        "sector_third": "top",
        "mean_range_short": 2.75,  # / 5.5 = 0.5 < 0.7
        "mean_range_long": 5.5,
        "mean_volume_short": 500_000.0,  # / 1M = 0.5 < 1
        "mean_volume_long": 1_000_000.0,
        "in_universe": True,
    }
    row.update(over)
    return row


def ema_row(ticker: str, closes: Sequence[float], **over: Any) -> dict[str, Any]:
    """A feature row whose close and EMAs are computed from `closes` (for VCP)."""
    row = feature_row(
        ticker,
        bars=len(closes),
        close=closes[-1],
        prior_close=closes[-2],
        ema9=ema(closes, 9)[-1],
        ema21=ema(closes, 21)[-1],
        ema50=ema(closes, 50)[-1],
        ema150=ema(closes, 150)[-1],
        ema200=ema(closes, 200)[-1],
    )
    row.update(over)
    return row


def features(rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(list(rows))
    frame["rs_rank"] = pd.Series([r.get("rs_rank") for r in rows], dtype="object")
    return frame


def history(*frames: pd.DataFrame) -> pd.DataFrame:
    return pd.concat(frames, ignore_index=True)


def context(
    key: str,
    hist: pd.DataFrame,
    *,
    market: Mapping[str, Any] | None = None,
    **extra: Any,
) -> Context:
    base: dict[str, Any] = {
        "config": CFG,
        "upcoming_sessions": list(UPCOMING),
        "next_earnings": {},
        "ep_today": frozenset(),
        "recent_movers": frozenset(),
    }
    base.update(extra)
    return Context(
        as_of=AS_OF,
        market=dict(market if market is not None else MARKET),
        history=hist,
        cfg=plugin_config(CFG, key),
        extra=base,
    )


# ---------------------------------------------------------------- reference shapes
# BRK (70 bars, today = 69): L = 50 @20 (lowest of the last 60), H = 80 @55 (move 60%),
# base 14 sessions, base low 70 @60 (depth 12.5%), close 76.
BRK_ANCHORS = [(0, 55.0), (20, 50.0), (55, 80.0), (60, 70.0), (69, 76.0)]


def brk_bars(ticker: str, *, today_low: float = 75.0, close: float = 76.0) -> pd.DataFrame:
    return with_today(bars(ticker, path(BRK_ANCHORS)), high=close + 0.5, low=today_low, close=close)


def brk_shape(
    ticker: str,
    *,
    l_idx: int = 20,
    low: float = 50.0,
    h_idx: int = 55,
    high: float = 80.0,
    base_low: float = 70.0,
    close: float = 76.0,
    n: int = 70,
) -> pd.DataFrame:
    """L at l_idx, H at h_idx (base = n - 1 - h_idx sessions), base low between H and today."""
    last = n - 1
    mid = h_idx + max(1, (last - h_idx) // 2)
    anchors = [(0, low + 5.0), (l_idx, low), (h_idx, high)]
    if mid < last:
        anchors += [(mid, base_low), (last, close)]
    else:
        anchors += [(last, base_low)]
    return bars(ticker, path(anchors))


# LBO (300 bars, today = 299): close 126 sessions before H = 60.0 @128, H = 100 @254
# (45 sessions of base), base low 78 @270 (depth 22%), close 95 (5% below the 52w high).
LBO_ANCHORS = [(0, 47.2), (128, 60.0), (254, 100.0), (270, 78.0), (299, 95.0)]
# Both BRK and LBO: LBO H = 100 @254 (45 sessions); BRK L = 75 @269, BRK H = 98 @289
# (move 30.67%, base 10, base low 92 -> depth 6.1%); close 95.
BOTH_ANCHORS = [(0, 47.2), (128, 60.0), (254, 100.0), (269, 75.0), (289, 98.0), (292, 92.0),
                (299, 95.0)]  # fmt: skip
# 40% below the 52-week high: 160 @100, then the same 45-session base under H = 100 @254.
LBO_FAR_ANCHORS = [(0, 120.0), (100, 160.0), (200, 90.0), (254, 100.0), (270, 78.0), (299, 95.0)]

# VCP (300 bars, today = 299): uptrend 40 -> H = 100 @250 (49 sessions of base), then
# contractions 100->82 (18%), 97->88.27 (9%), 95->91.2 (4%, still forming), close 93.5.
VCP_TREND = [(0, 40.0), (250, 100.0)]
VCP_PASS = [*VCP_TREND, (262, 82.0), (272, 97.0), (280, 88.27), (287, 95.0), (293, 91.2),
                        (299, 93.5)]  # fmt: skip
VCP_LOOSE = [
    *VCP_TREND,
    (262, 82.0),
    (272, 95.0),
    (280, 80.75),
    (287, 92.0),
    (293, 80.96),
    (299, 82.5),
]  # fmt: skip  (18 -> 15 -> 12%)
VCP_WIDE = [
    *VCP_TREND,
    (262, 76.0),
    (272, 97.0),
    (280, 82.45),
    (287, 95.0),
    (293, 86.45),
    (299, 91.0),
]  # fmt: skip  (24 -> 15 -> 9%)
VCP_BELOW_200 = [(0, 200.0), (250, 100.0), *VCP_PASS[2:]]
VCP_FINAL_HIGH_IDX = 287


def vcp_volumes(quiet_from: int = VCP_FINAL_HIGH_IDX, n: int = 300) -> list[float]:
    """1M per session; 300k from the final contraction's high to today."""
    return [300_000.0 if i >= quiet_from else 1_000_000.0 for i in range(n)]
