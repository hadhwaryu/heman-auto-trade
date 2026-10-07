"""Data jobs (SPEC §2.1, §5): bootstrap ~600 sessions and the nightly incremental update.

python -m scanner.app.data_update bootstrap --root PATH
python -m scanner.app.data_update update --root PATH
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time as time_module
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.http import RetryPolicy
from scanner.adapters.market_calendar import XnysCalendar
from scanner.adapters.massive import MassiveClient
from scanner.adapters.system_clock import SystemClock
from scanner.app.config import load_config
from scanner.core.data.keys import assign_keys, stamp_ciks
from scanner.core.data.splits import adjust_for_splits
from scanner.core.data.universe import UniverseRules
from scanner.ports import Calendar, Clock, MarketData
from scanner.ports.types import Split, TickerChange, TickerInfo

ET = ZoneInfo("America/New_York")
HISTORY_COLUMNS = ["date", "key", "ticker", "open", "high", "low", "close", "volume"]
CACHE_COLUMNS = ["date", "ticker", "cik", "open", "high", "low", "close", "volume", "vwap"]


@dataclass(frozen=True)
class UpdateResult:
    fetched: list[date] = field(default_factory=list)
    skipped_reason: str | None = None


def latest_completed_session(now: datetime, calendar: Calendar, ready_et: time) -> date:
    local = now.astimezone(ET)
    today = local.date()
    if calendar.is_session(today) and local.time() >= ready_et:
        return today
    return calendar.previous_session(today)


def _ready_time(cfg: Mapping[str, Any]) -> time:
    hours, minutes = str(cfg["data"]["session_data_ready_et"]).split(":")
    return time(int(hours), int(minutes))


def _reference(tickers: Sequence[TickerInfo], previous: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for info in tickers:
        old = previous.get(info.ticker, {})
        out[info.ticker] = {
            "cik": info.cik,
            "name": info.name,
            "type": info.type,
            "exchange": info.exchange,
            "sic": info.sic,
            "market_cap": old.get("market_cap"),
            "market_cap_date": old.get("market_cap_date"),
        }
    return out


def _with_cik(bars: pd.DataFrame, reference: Mapping[str, Any]) -> pd.DataFrame:
    out = bars.copy()
    out["cik"] = [(reference.get(t) or {}).get("cik") for t in out["ticker"]]
    return out[CACHE_COLUMNS]


def _fetch_day(
    cache: BarCache, market: MarketData, day: date, reference: Mapping[str, Any]
) -> None:
    bars = market.grouped_daily(day)
    if bars.empty:
        # Never cache an empty session: the files are immutable.
        raise RuntimeError(f"no bars returned for session {day}")
    cache.write_day(day, _with_cik(bars, reference))


def _window(calendar: Calendar, end: date, n_sessions: int) -> list[date]:
    return [*calendar.sessions_before(end, n_sessions - 1), end]


def bootstrap(
    cache: BarCache, market: MarketData, calendar: Calendar, clock: Clock, n_sessions: int
) -> list[date]:
    cfg = load_config()
    latest = latest_completed_session(clock.now(), calendar, _ready_time(cfg))
    meta = cache.read_meta()
    meta["reference"] = _reference(market.list_tickers(), meta.get("reference", {}))
    window = _window(calendar, latest, n_sessions)
    staged = set(cache.staged_days())
    fetched = []
    for day in window:
        if cache.has_day(day) or day in staged:
            continue
        bars = market.grouped_daily(day)
        if bars.empty:
            raise RuntimeError(f"no bars returned for session {day}")
        # Stage first: the CIK for a historical row is only known after renames are looked up.
        cache.stage_day(day, bars)
        fetched.append(day)
    pending = [d for d in window if not cache.has_day(d)]
    if pending:
        # Renames inside the window: tickers that first appear after the window starts.
        _record_changes(meta, market, _new_tickers(cache, window))
        changes = [_change_from_dict(c) for c in meta.get("ticker_changes", [])]
        ciks = {t: (ref or {}).get("cik") for t, ref in meta["reference"].items()}
        for day in pending:
            bars = cache.read_staged(day)
            bars["cik"] = stamp_ciks(bars, ciks, changes)
            cache.write_day(day, bars[CACHE_COLUMNS])
            cache.unstage(day)
    cache.write_meta(meta)
    return fetched


def _split_to_dict(s: Split) -> dict[str, str]:
    return {
        "id": s.id,
        "ticker": s.ticker,
        "execution_date": s.execution_date.isoformat(),
        "split_from": str(s.split_from),
        "split_to": str(s.split_to),
    }


def _split_from_dict(d: Mapping[str, Any]) -> Split:
    return Split(
        id=str(d["id"]),
        ticker=str(d["ticker"]),
        execution_date=date.fromisoformat(str(d["execution_date"])),
        split_from=Decimal(str(d["split_from"])),
        split_to=Decimal(str(d["split_to"])),
    )


def _change_to_dict(c: TickerChange) -> dict[str, Any]:
    return {
        "cik": c.cik,
        "old_ticker": c.old_ticker,
        "new_ticker": c.new_ticker,
        "date": c.date.isoformat(),
    }


def _change_from_dict(d: Mapping[str, Any]) -> TickerChange:
    return TickerChange(
        cik=d.get("cik"),
        old_ticker=str(d["old_ticker"]),
        new_ticker=str(d["new_ticker"]),
        date=date.fromisoformat(str(d["date"])),
    )


def _new_tickers(cache: BarCache, days: Sequence[date]) -> list[str]:
    """Tickers that appear on a day but not on the day before it, over consecutive days."""
    new: set[str] = set()
    for previous, current in pairwise(days):
        new |= cache.day_tickers(current) - cache.day_tickers(previous)
    return sorted(new)


def _record_changes(meta: dict[str, Any], market: MarketData, tickers: Sequence[str]) -> None:
    records = meta.setdefault("ticker_changes", [])
    seen = {(c["old_ticker"], c["new_ticker"], c["date"]) for c in records}
    for ticker in tickers:
        for change in market.ticker_changes(ticker):
            record = _change_to_dict(change)
            marker = (record["old_ticker"], record["new_ticker"], record["date"])
            if marker not in seen:
                records.append(record)
                seen.add(marker)


def update(cache: BarCache, market: MarketData, calendar: Calendar, clock: Clock) -> UpdateResult:
    cfg = load_config()
    now = clock.now()
    today = now.astimezone(ET).date()
    if not calendar.is_session(today):
        return UpdateResult([], "not a session")
    cached = cache.cached_days()
    if not cached:
        return UpdateResult([], "cache is empty; run bootstrap first")
    latest = latest_completed_session(now, calendar, _ready_time(cfg))
    missing = calendar.sessions(cached[-1] + timedelta(days=1), latest)

    meta = cache.read_meta()
    meta["reference"] = _reference(market.list_tickers(), meta.get("reference", {}))
    for day in missing:
        _fetch_day(cache, market, day, meta["reference"])

    since_raw = meta.get("last_split_check")
    since = date.fromisoformat(since_raw) if since_raw else cached[0]
    known = {s["id"] for s in meta.get("splits", [])}
    for split in market.splits(since):
        if split.id not in known:
            meta.setdefault("splits", []).append(_split_to_dict(split))
            known.add(split.id)
    meta["last_split_check"] = latest.isoformat()

    if missing:
        # Look up renames for tickers that first appear on any newly fetched day.
        _record_changes(meta, market, _new_tickers(cache, [cached[-1], *missing]))
    cache.write_meta(meta)
    return UpdateResult(list(missing), None)


def refresh_market_caps(
    cache: BarCache, market: MarketData, clock: Clock, tickers: Sequence[str], max_age_days: int
) -> int:
    """Refresh market caps older than max_age_days (Ticker Overview). Returns calls made."""
    meta = cache.read_meta()
    reference = meta.setdefault("reference", {})
    today = clock.now().astimezone(ET).date()
    calls = 0
    for ticker in tickers:
        entry = reference.setdefault(ticker, {})
        stamped = entry.get("market_cap_date")
        if stamped and (today - date.fromisoformat(stamped)).days < max_age_days:
            continue
        info = market.ticker_overview(ticker)
        calls += 1
        if info is not None:
            entry["market_cap"] = None if info.market_cap is None else str(info.market_cap)
            entry["market_cap_date"] = today.isoformat()
    cache.write_meta(meta)
    return calls


def _split_owner(bars: pd.DataFrame, split: Split) -> str | None:
    """The key that held the split's ticker on its execution date: the first row of that
    ticker on or after the date, else the last row before it (e.g. a halt)."""
    rows = bars[bars["ticker"] == split.ticker]
    if rows.empty:
        return None
    dates = pd.to_datetime(rows["date"]).dt.date
    on_or_after = rows[dates >= split.execution_date]
    if not on_or_after.empty:
        return str(on_or_after.sort_values("date").iloc[0]["key"])
    return str(rows.sort_values("date").iloc[-1]["key"])


def eligible_tickers(reference: Mapping[str, Any], rules: UniverseRules) -> list[str]:
    """Reference tickers whose type and exchange can enter the universe (§4): only these
    need a market cap."""
    return sorted(
        t
        for t, ref in reference.items()
        if (ref or {}).get("type") in rules.include_types
        and (ref or {}).get("exchange") in rules.exchanges
    )


def load_history(cache: BarCache, calendar: Calendar, as_of: date, n_sessions: int) -> pd.DataFrame:
    """Split-adjusted history for the n sessions ending at as_of. Never reads a later day.
    Raises FileNotFoundError if any session in the window is not cached."""
    days = _window(calendar, as_of, n_sessions)
    meta = cache.read_meta()
    # Fail closed: a missing session is a hole in the data, not a shorter history.
    bars = cache.read_days(days)
    changes = [_change_from_dict(c) for c in meta.get("ticker_changes", [])]
    splits = [_split_from_dict(s) for s in meta.get("splits", [])]
    bars["key"] = assign_keys(bars, changes)
    owners = {s.id: _split_owner(bars, s) for s in splits}
    frames = []
    for key, group in bars.groupby("key", sort=True):
        own = [s for s in splits if owners[s.id] == key]
        frames.append(adjust_for_splits(group.sort_values("date"), own, as_of))
    out = pd.concat(frames, ignore_index=True)
    return out[HISTORY_COLUMNS].reset_index(drop=True)


def _massive(cfg: Mapping[str, Any], session: requests.Session, api_key: str) -> MassiveClient:
    return MassiveClient(
        session,
        api_key,
        policy=RetryPolicy.from_config(cfg),
        sleep=time_module.sleep,
        rng=random.Random(),  # noqa: S311 - retry jitter, not security
        timeout=float(cfg["data"]["http_timeout_seconds"]),
        page_limit=int(cfg["data"]["massive_page_limit"]),
    )


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    session: requests.Session | None = None,
    clock: Clock | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="SPEC §2.1 data jobs")
    parser.add_argument("command", choices=["bootstrap", "update"])
    parser.add_argument("--root", type=Path, default=Path())
    args = parser.parse_args(argv)
    env = os.environ if env is None else env
    api_key = env.get("MASSIVE_API_KEY", "")
    if not api_key:
        print("MASSIVE_API_KEY is not set", file=sys.stderr)
        return 1
    cfg = load_config()
    market = _massive(cfg, requests.Session() if session is None else session, api_key)
    cache = BarCache(args.root)
    calendar = XnysCalendar()
    clock = SystemClock() if clock is None else clock
    if args.command == "bootstrap":
        fetched = bootstrap(
            cache, market, calendar, clock, int(cfg["schedule"]["bootstrap_sessions"])
        )
        print(f"bootstrap: fetched {len(fetched)} sessions")
        return 0
    result = update(cache, market, calendar, clock)
    if result.skipped_reason:
        print(f"update skipped: {result.skipped_reason}")
        return 0
    print(f"update: fetched {len(result.fetched)} sessions")
    calls = refresh_market_caps(
        cache,
        market,
        clock,
        eligible_tickers(cache.read_meta()["reference"], UniverseRules.from_config(cfg)),
        int(cfg["data"]["market_cap_refresh_days"]),
    )
    print(f"update: refreshed {calls} market caps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
