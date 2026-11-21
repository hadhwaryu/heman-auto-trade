"""Digest statistics (SPEC §18.4). Pure. Money is Decimal."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol


class TradeLike(Protocol):
    r_raw: Decimal
    r_haircut: Decimal
    reached_t1: bool
    reached_t2: bool
    filled: bool


@dataclass(frozen=True)
class BucketStats:
    alerts: int
    fills: int
    trigger_rate: Decimal
    win_rate: Decimal
    avg_win_r: Decimal
    avg_loss_r: Decimal
    expectancy: Decimal
    expectancy_raw: Decimal
    pct_t1: Decimal
    pct_t2: Decimal


def expectancy(r_values: Sequence[Decimal]) -> Decimal:
    if not r_values:
        return Decimal(0)
    return sum(r_values, Decimal(0)) / Decimal(len(r_values))


def digest_bucket_stats(trades: Sequence[Any]) -> BucketStats:
    alerts = len(trades)
    fills_list = [t for t in trades if t.filled]
    fills = len(fills_list)
    zero = Decimal(0)
    if alerts == 0:
        return BucketStats(
            alerts=0,
            fills=0,
            trigger_rate=zero,
            win_rate=zero,
            avg_win_r=zero,
            avg_loss_r=zero,
            expectancy=zero,
            expectancy_raw=zero,
            pct_t1=zero,
            pct_t2=zero,
        )
    rs = [t.r_haircut for t in fills_list]
    rs_raw = [t.r_raw for t in fills_list]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    trigger = Decimal(fills) / Decimal(alerts) if alerts else zero
    win_rate = Decimal(len(wins)) / Decimal(fills) if fills else zero
    avg_win = expectancy(wins) if wins else zero
    avg_loss = expectancy(losses) if losses else zero
    t1 = sum(1 for t in fills_list if t.reached_t1)
    t2 = sum(1 for t in fills_list if t.reached_t2)
    return BucketStats(
        alerts=alerts,
        fills=fills,
        trigger_rate=trigger,
        win_rate=win_rate,
        avg_win_r=avg_win,
        avg_loss_r=avg_loss,
        expectancy=expectancy(rs),
        expectancy_raw=expectancy(rs_raw),
        pct_t1=Decimal(t1) / Decimal(fills) if fills else zero,
        pct_t2=Decimal(t2) / Decimal(fills) if fills else zero,
    )
