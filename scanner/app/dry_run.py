"""Fixture dry-run scan (TASKS T0/T4/T5 contract; SPEC §4, §7, §8).

``run_dry_run(fixture_dir)`` builds features from the synthetic CSVs, runs PAPER
and SHADOW plugins plus feeders, and returns the contract dict used by
``tests/regression/test_dry_run.py``. No network.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, cast

from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.config import load_config
from scanner.app.features_table import build_features, build_market_row
from scanner.app.fixture_load import (
    as_of_ts,
    load_bars,
    load_catalyst_records,
    load_reference,
    scan_date,
)
from scanner.app.strategy_loader import load_registry, plugin_config
from scanner.core.strategies.base import Candidate, Context, State
from scanner.core.strategies.breakout.rules import evaluate_brk
from scanner.core.strategies.catalyst.ep_detect import scan_dep, scan_session
from scanner.core.strategies.registry import run_all
from scanner.ports.types import Disclosure8K, EarningsEvent, Growth, NewsItem, Text8K

_DISPLAY = {
    "breakout.brk": "BRK",
    "breakout.lbo": "LBO",
    "breakout.vcp": "VCP",
    "catalyst.ep2": "EP2",
    "catalyst.dep": "DEP",
}


def _tags(candidate: Candidate) -> list[str]:
    raw = candidate.data.get("tags", ())
    return list(raw) if raw else []


def _next_earnings(fixture_dir: Path, as_of: date) -> dict[str, date]:
    earnings: dict[str, date] = {}
    for row in json.loads((fixture_dir / "earnings.json").read_text(encoding="utf-8")):
        day = date.fromisoformat(row["date"])
        symbol = str(row["symbol"])
        if day >= as_of and (symbol not in earnings or day < earnings[symbol]):
            earnings[symbol] = day
    return earnings


def run_dry_run(fixture_dir: Path) -> dict[str, Any]:
    cfg = load_config()
    as_of = scan_date(fixture_dir)
    history = load_bars(fixture_dir)
    reference = load_reference(fixture_dir, cfg)
    features = build_features(history, as_of, reference, cfg)
    market = build_market_row(features, history, as_of, None, cfg)
    records = load_catalyst_records(fixture_dir)
    upcoming = XnysCalendar().next_sessions(as_of, 15)
    next_earnings = _next_earnings(fixture_dir, as_of)

    earnings = cast(list[EarningsEvent], records["earnings"])
    filings = cast(list[Text8K], records["filings"])
    disclosures = cast(list[Disclosure8K], records["disclosures"])
    news = cast(list[NewsItem], records["news"])
    growth = cast(dict[str, Growth], records["growth"])
    classifier = cast(dict[str, dict[str, object]], records["classifier"])

    ep_map = scan_session(
        features,
        history,
        as_of=as_of,
        as_of_ts=as_of_ts(as_of),
        earnings=earnings,
        filings=filings,
        disclosures=disclosures,
        news=news,
        growth=growth,
        classifier=classifier,
        cfg=cfg,
    )
    dep_map = scan_dep(
        features,
        history,
        as_of=as_of,
        as_of_ts=as_of_ts(as_of),
        earnings=earnings,
        filings=filings,
        disclosures=disclosures,
        news=news,
        growth=growth,
        classifier=classifier,
        cfg=cfg,
    )
    ep_today = frozenset(
        ticker
        for ticker, found in ep_map.items()
        if getattr(found, "status", None) == "CONFIRMED"
    )

    registry = load_registry(cfg)

    def context_for(key: str) -> Context:
        extra: dict[str, Any] = {
            "config": cfg,
            "upcoming_sessions": upcoming,
            "next_earnings": next_earnings,
            "ep_today": ep_today,
            "recent_movers": frozenset(),
            "earnings": earnings,
            "filings": filings,
            "disclosures": disclosures,
            "news": news,
            "growth": growth,
            "classifier": classifier,
            "as_of_ts": as_of_ts(as_of),
        }
        return Context(
            as_of=as_of,
            market=market,
            history=history,
            cfg=plugin_config(cfg, key),
            extra=extra,
        )

    result = run_all(registry, features, context_for)

    alerts: list[dict[str, Any]] = []
    for candidate, state in (
        *((c, State.PAPER.value) for c in result.paper),
        *((c, State.SHADOW.value) for c in result.shadow),
    ):
        alerts.append(
            {
                "ticker": candidate.ticker,
                "strategy": _DISPLAY.get(candidate.strategy, candidate.strategy),
                "state": state,
                "tags": _tags(candidate),
            }
        )

    rejected: dict[str, dict[str, list[str]]] = {}
    for _, row in features.iterrows():
        ticker = str(row["ticker"])
        reasons = tuple(row.get("universe_reasons") or ())
        if reasons:
            rejected.setdefault(ticker, {})["UNIVERSE"] = list(reasons)

    for _, row in features.iterrows():
        ticker = str(row["ticker"])
        if not bool(row.get("in_universe")):
            continue
        bars = history[history["key"] == ticker]
        failed = list(evaluate_brk(row, bars, cfg).failed)
        if failed:
            rejected.setdefault(ticker, {})["BRK"] = failed

    forming = [c.ticker for c in result.feeders.get("feeders.forming", ())]
    movers = [c.ticker for c in result.feeders.get("feeders.movers", ())]

    # EP scan returns a row per universe member; contract output only keeps
    # tickers that appear in catalyst inputs (earnings / news / 8-K / growth).
    involved: set[str] = {event.symbol for event in earnings}
    for item in news:
        involved.update(item.tickers)
    for filing in filings:
        involved.add(filing.ticker)
    for disclosure in disclosures:
        involved.update(disclosure.tickers)
    involved.update(growth)
    involved.update(classifier)

    ep_out: dict[str, Any] = {}
    for ticker, found in ep_map.items():
        if ticker not in involved:
            continue
        ep_out[ticker] = {
            "status": found.status,
            "catalyst": getattr(found, "catalyst", None),
            "tags": list(getattr(found, "tags", ()) or ()),
            "failed_rule": getattr(found, "failed_rule", None),
        }

    dep_out: dict[str, Any] = {
        ticker: found.status for ticker, found in dep_map.items()
    }

    return {
        "scan_date": as_of.isoformat(),
        "alerts": alerts,
        "rejected": rejected,
        "forming": forming,
        "movers": movers,
        "ep": ep_out,
        "dep": dep_out,
    }
