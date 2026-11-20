"""Shared builders for T6 tests.

The modules under test do not exist yet. Importing them is the expected failure.
Nothing here reads scanner.core.scoring, allocation, or risk.

Contract the tests lock (keyword constructors):

scoring.margin_status(actual, threshold, *, warn_margin_pct) -> "PASS" | "WARN"
scoring.range_margin_status(actual, low, high, *, warn_margin_pct) -> "PASS" | "WARN"
scoring.setup_quality(statuses, scoring) -> Decimal
scoring.ep_news_points(*, surprise_score, guidance_raised, big_growth, scoring) -> Decimal
scoring.breakout_news_points(*, sentiment, earnings_soon, scoring) -> Decimal
scoring.market_points(*, index_trend, sector_third, scoring) -> Decimal
scoring.stop_risk_points(stop_distance_pct, scoring) -> Decimal
scoring.adjustment_points(*, kind, leader, dep_session, scoring) -> Decimal
scoring.apply_confidence_cap(total, scoring) -> Decimal
scoring.confidence_label(total, scoring) -> "High" | "Medium" | "Low"
scoring.score_confidence(*, statuses, kind, surprise_score, guidance_raised, big_growth,
    news_sentiment, earnings_soon, index_trend, sector_third, stop_distance_pct,
    leader, dep_session, scoring) -> Confidence
    Confidence fields: total, label, setup, news, market, risk, adjustment, checks
scoring.history_line(*, journaled_alerts, reached_target, measured, median_best_r, scoring)
    -> str | None

risk.risk_percent(*, level, brake_on, config) -> Decimal   # percent units, 0.5 means 0.5%
risk.drawdown_brake(*, losing_streak, mtd_pnl_pct, config) -> bool
risk.next_losing_streak(prior, *, won) -> int
risk.size_position(*, equity, buy_stop, stop_loss, limit, risk_pct, open_exposure,
    buying_power, config) -> SizeResult
    SizeResult fields: shares, risk_pct, risk_dollars, per_share_risk, ticket_risk,
    binding ("risk"|"position_cap"|"exposure"|"buying_power"), tag (None or
    "TOO SMALL"|"NO ROOM"|"NO BP"), buy_stop, stop_loss, limit
risk.preview_targets(*, kind, buy_stop, stop_loss, high_minus_low, day1_high,
    prior_close, config) -> Targets
    Targets fields: planning_r, t1, t2, reward_to_risk
risk.t1_after_fill(*, avg_fill, stop_loss, config) -> Decimal
risk.trade_result_r(*, entry_value, exit_value, entry_qty, r_real) -> Decimal

allocation.JournalStats(alerts, expectancy)
allocation.CandidateInput(ticker, strategy, pack, state, confidence, sector, sector_third,
    tags, failing_sources, limit, stop_loss, shares, ticket_risk, sizing_tag, binding)
allocation.Position(ticker, sector, avg_entry, current_stop, qty)
allocation.Pending(ticker, sector, strategy, limit, stop_loss, shares)
allocation.sleeve_weights(strategies, stats, config) -> dict[str, Decimal]
allocation.open_risk(positions, pending) -> Decimal
allocation.risk_budget(*, equity, level, config) -> Decimal
allocation.allocate(candidates, *, stats, positions, pending, equity, level, config)
    -> AllocationResult
    AllocationResult.tickets: Ticket(ticker, strategy, tier "FOCUS"|"TIER2", tags,
        ticket_risk, shares, binding)
    AllocationResult.watch: WatchItem(ticker, strategy, reasons, binding)
"""

from __future__ import annotations

import copy
import importlib
from decimal import Decimal
from typing import Any

import pytest

from scanner.app.config import load_config

CFG: dict[str, Any] = load_config()


def require(module: str) -> Any:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        pytest.fail(f"{module} is not implemented ({exc})")


def D(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def paper_names(config: dict[str, Any] | None = None) -> tuple[str, ...]:
    cfg = CFG if config is None else config
    return tuple(k for k, v in cfg["strategies"].items() if v["state"] == "PAPER")


def config_with_strategies(states: dict[str, str]) -> dict[str, Any]:
    """Copy of the loaded config whose strategy table is exactly `states`."""
    cfg = copy.deepcopy(CFG)
    cfg["strategies"] = {key: {"state": state} for key, state in states.items()}
    return cfg


def cand(alloc: Any, **over: Any) -> Any:
    fields: dict[str, Any] = {
        "ticker": "AAA",
        "strategy": "breakout.brk",
        "pack": "Base Breakout",
        "state": "PAPER",
        "confidence": Decimal("80"),
        "sector": "Technology",
        "sector_third": "top",
        "tags": (),
        "failing_sources": (),
        "limit": Decimal("100"),
        "stop_loss": Decimal("95"),
        "shares": 10,
        "ticket_risk": Decimal("50"),
        "sizing_tag": None,
        "binding": "risk",
    }
    fields.update(over)
    return alloc.CandidateInput(**fields)


def jstat(alloc: Any, alerts: int = 0, expectancy: str = "0") -> Any:
    return alloc.JournalStats(alerts=alerts, expectancy=D(expectancy))


def position(alloc: Any, **over: Any) -> Any:
    fields: dict[str, Any] = {
        "ticker": "HELD",
        "sector": "Energy",
        "avg_entry": Decimal("50"),
        "current_stop": Decimal("48"),
        "qty": 100,
    }
    fields.update(over)
    return alloc.Position(**fields)


def pending(alloc: Any, **over: Any) -> Any:
    fields: dict[str, Any] = {
        "ticker": "PEND",
        "sector": "Energy",
        "strategy": "breakout.brk",
        "limit": Decimal("59.52"),
        "stop_loss": Decimal("55.52"),
        "shares": 10,
    }
    fields.update(over)
    return alloc.Pending(**fields)


def allocate(alloc: Any, candidates: list[Any], **kw: Any) -> Any:
    config = kw.get("config", CFG)
    names = paper_names(config)
    stats = kw.get("stats")
    if stats is None:
        stats = {name: jstat(alloc) for name in names}
        for c in candidates:
            stats.setdefault(c.strategy, jstat(alloc))
    return alloc.allocate(
        candidates,
        stats=stats,
        positions=kw.get("positions", ()),
        pending=kw.get("pending", ()),
        equity=kw.get("equity", Decimal("100000")),
        level=kw.get("level", "FULL"),
        config=config,
    )


def ticket_for(result: Any, ticker: str) -> Any:
    hits = [t for t in result.tickets if t.ticker == ticker]
    assert len(hits) == 1, [(t.ticker, t.strategy, t.tier) for t in result.tickets]
    return hits[0]


def watch_for(result: Any, ticker: str, strategy: str | None = None) -> Any:
    hits = [
        w
        for w in result.watch
        if w.ticker == ticker and (strategy is None or w.strategy == strategy)
    ]
    assert len(hits) == 1, [(w.ticker, w.strategy, w.reasons) for w in result.watch]
    return hits[0]


def joined(reasons: Any) -> str:
    return " ".join(str(r) for r in reasons)
