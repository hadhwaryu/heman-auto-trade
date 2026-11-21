"""Simulation, digest stats, promotion/kill verdicts, and exports (SPEC §18–§19).

Pure. No network, clock, or filesystem. Money is Decimal.
"""

from __future__ import annotations

from scanner.core.journal.export import events_csv, trades_csv, tradingview_watchlist
from scanner.core.journal.replay import replay_universe_report
from scanner.core.journal.simulation import (
    AlertPlan,
    Bar,
    SimFill,
    SimResult,
    apply_haircut,
    plan_fill_price,
    simulate,
)
from scanner.core.journal.stats import BucketStats, digest_bucket_stats, expectancy
from scanner.core.journal.verdicts import (
    confidence_simplify_verdict,
    defensive_loosen_verdict,
    kill_verdict,
    l2_drop_verdict,
    promotion_verdict,
)

__all__ = [
    "AlertPlan",
    "Bar",
    "BucketStats",
    "SimFill",
    "SimResult",
    "apply_haircut",
    "confidence_simplify_verdict",
    "defensive_loosen_verdict",
    "digest_bucket_stats",
    "events_csv",
    "expectancy",
    "kill_verdict",
    "l2_drop_verdict",
    "plan_fill_price",
    "promotion_verdict",
    "replay_universe_report",
    "simulate",
    "trades_csv",
    "tradingview_watchlist",
]
