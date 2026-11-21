"""Shared oracles for T11 journal tests. Nothing here imports scanner.core.journal.

Contract the tests lock (keyword constructors). Money is Decimal. Thresholds
come from config (journal.slippage_bps, execution.renew_max_sessions,
positions.*, validation.*, weekly_export.leaders_min_rs_rank).

scanner.core.journal.Bar(date, open, high, low, close)  # all money Decimal
scanner.core.journal.AlertPlan(
    ticker, strategy, buy_stop, limit, stop_loss, shares, *,
    renewable, adr_pct, trail_ema=None, t2=None,
    sessions_to_earnings=None,
)
scanner.core.journal.simulate(plan, bars, *, config) -> SimResult
    SimResult fields used by tests:
      filled: bool
      expired: bool
      entry_price / entry_price_haircut: Decimal | None
      entry_session: date | None
      fills: tuple[SimFill, ...]  # chronological, before haircut on .price
      SimFill: session, kind ("entry"|"stop"|"t1"|"day3"|"trail"|"exit_earnings"),
               qty: int, price: Decimal, price_haircut: Decimal
      r_raw / r_haircut: Decimal | None  # None when never filled
      reached_t1 / reached_t2: bool
      exit_reason: str | None  # stop|t1_and_stop|t1_and_trail|day3_and_trail|
                               # day3_and_stop|exit_earnings|expired|None if open
      half_sold: bool
    Entry: first eligible session where high >= buy_stop and
           max(open, buy_stop) <= limit; fill = max(open, buy_stop).
    EP / non-renewable: one session. Renewable: 1 + renew_max_sessions.
    Stop: min(open, stop) when low <= stop (gap uses open).
    T1: half = floor(shares/2) at max(open, T1) when high >= T1 after fill
        (including the entry session). T1 after fill = avg_fill + t1_r_mult ×
        (avg_fill − stop_loss), ceiled via risk.round_price kind="t1".
    Same-bar worst case: stop before T1; entry+stop same bar → stop out.
    Breakeven stop applies from the bar AFTER T1 fills.
    Day-3 / trail / exit-before-earnings: signal on the close, fill at the
    NEXT session's open (market). Trail also applies on the entry close when
    T1 filled same bar. Day-3 = positions.sell_half_close_number closes after
    the entry session (entry excluded), close > entry, T1 not hit.
    Slippage: slippage_bps per side on market and stop fills only (not T1 limit).
      buy haircut = price × (1 + bps/10000); sell = price × (1 − bps/10000).

scanner.core.journal.apply_haircut(price, *, side, config) -> Decimal
    side "buy" | "sell".

scanner.core.journal.expectancy(r_values) -> Decimal
    Mean of the sequence. Empty → Decimal(0).

scanner.core.journal.digest_bucket_stats(trades) -> BucketStats
    trades: sequence of objects with .r_haircut (Decimal), .reached_t1, .reached_t2,
    .filled (bool). BucketStats: alerts, fills, trigger_rate, win_rate,
    avg_win_r, avg_loss_r, expectancy, expectancy_raw, pct_t1, pct_t2.
    trigger_rate = fills/alerts; win_rate among fills with r_haircut > 0;
    avg_win/loss over wins/losses only; pct_t1/t2 among fills.

scanner.core.journal.promotion_verdict(
    *, strategy_state, alert_count, expectancy_haircut,
    non_parked_strategy_count, out_of_sample_expectancy=None, config,
) -> str
    "promote" | "out_of_sample_hold" | "hold"
    SHADOW only. Needs >= validation.min_alerts and expectancy > 0.
    If non_parked_strategy_count >= out_of_sample_strategy_count, also needs
    out_of_sample_expectancy > 0 over the next out_of_sample_alerts; missing
    or non-positive → "out_of_sample_hold". Otherwise "hold".

scanner.core.journal.kill_verdict(
    *, strategy_state, alert_count, expectancy_overall,
    expectancy_full, expectancy_half, config,
) -> str
    PAPER only, after >= min_alerts.
    "keep" if overall and both FULL and HALF > 0
    "full_only" if FULL > 0 and HALF <= 0
    "park" if overall <= 0
    "hold" otherwise (e.g. too few alerts, or not PAPER)

scanner.core.journal.confidence_simplify_verdict(
    *, alert_count, expectancy_high, expectancy_medium, config,
) -> str
    "simplify_confidence" if alert_count >= confidence_check_alerts and
    expectancy_high <= expectancy_medium; else "hold".

scanner.core.journal.l2_drop_verdict(
    *, verdict_count, expectancy_skip, expectancy_confirm, config,
) -> str
    "drop_l2" if verdict_count >= l2_check_verdicts and
    expectancy_skip >= expectancy_confirm; else "hold".

scanner.core.journal.defensive_loosen_verdict(
    *, defensive_breakout_expectancy,
) -> str
    "loosen_defensive" if that expectancy > 0; else "hold".

scanner.core.journal.tradingview_watchlist(
    *, focus, forming, longs, movers, leaders, config,
) -> str
    TradingView import text. Sections in order FOCUS, FORMING, LONGS, MOVERS,
    LEADERS. Leaders filtered to rs_rank >= weekly_export.leaders_min_rs_rank.
    Each section starts with "### SECTION"; tickers one per line.

scanner.core.journal.events_csv(events) -> str
scanner.core.journal.trades_csv(trades) -> str
    CSV with header. events columns include at least:
    event_id,ts,actor,type,ticker,strategy,approval_id
    trades columns include at least:
    ticker,strategy,entry_session,exit_session,r_raw,r_haircut,exit_reason

scanner.core.journal.plan_fill_price(kind, *, open, level) -> Decimal
    Shared fill oracle used by simulation and the scenario suite:
    entry/t1 → max(open, level); stop → min(open, level); market → open.
"""

from __future__ import annotations

import importlib
from decimal import Decimal
from typing import Any

import pytest

from scanner.app.config import load_config

CFG: dict[str, Any] = load_config()


def require(module: str = "scanner.core.journal") -> Any:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        pytest.fail(f"{module} is not implemented ({exc})")


def D(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def journal() -> Any:
    return require()
