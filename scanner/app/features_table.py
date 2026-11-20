"""The nightly features table (one row per ticker per day) and market row (SPEC §4, §5).

Pure computation over a split-adjusted history frame (`load_history` shape) and the T1
reference data; only rows dated on or before `as_of` are used (no look-ahead).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd

from scanner.core.data.universe import UniverseRow, UniverseRules, rejection_reasons
from scanner.core.features.indicators import (
    adr_pct,
    adv,
    adv_dollars,
    ema,
    ema_status,
    mean_range_pct,
    mean_volume,
    pct_return,
    prior_close,
    rising,
)
from scanner.core.features.market import (
    BreadthInput,
    breadth50,
    breadth_flag,
    exposure_level,
    index_trend,
)
from scanner.core.features.rs import leader_tags, percentile_ranks, rs_score
from scanner.core.features.sectors import cap_tag, sector_for_sic, sector_medians, sector_thirds


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _upto(history: pd.DataFrame, as_of: date) -> pd.DataFrame:
    dates = pd.to_datetime(history["date"]).dt.date
    return history[dates <= as_of].assign(_d=dates[dates <= as_of]).sort_values(["key", "_d"])


def _ticker_row(
    key: str, bars: pd.DataFrame, reference: Mapping[str, Mapping[str, Any]], cfg: Mapping[str, Any]
) -> dict[str, Any]:
    f = cfg["features"]
    closes = bars["close"].astype(float).tolist()
    highs = bars["high"].astype(float).tolist()
    lows = bars["low"].astype(float).tolist()
    volumes = bars["volume"].astype(float).tolist()
    ticker = str(bars["ticker"].iloc[-1])
    ref = reference.get(ticker) or {}
    n_bars = len(closes)

    row: dict[str, Any] = {
        "key": key,
        "ticker": ticker,
        "date": bars["_d"].iloc[-1],
        "bars": n_bars,
        "close": closes[-1],
        "prior_close": prior_close(closes),
        "adr_pct": adr_pct(highs, lows, int(f["adr_sessions"])),
        "adv": adv(volumes, int(f["adv_sessions"])),
        "adv_dollars": adv_dollars(closes, volumes, int(f["adv_sessions"])),
    }
    brk = cfg["breakout"]["brk"]
    row["mean_range_short"] = mean_range_pct(highs, lows, int(brk["contraction_short_sessions"]))
    row["mean_range_long"] = mean_range_pct(highs, lows, int(brk["contraction_long_sessions"]))
    row["mean_volume_short"] = mean_volume(volumes, int(brk["dryup_short_sessions"]))
    row["mean_volume_long"] = mean_volume(volumes, int(brk["dryup_long_sessions"]))
    flags = []
    for period in f["ema_periods"]:
        status = ema_status(n_bars, int(period), int(f["ema_valid_mult"]))
        series = ema(closes, int(period))
        row[f"ema{period}"] = series[-1] if status != "NONE" else None
        if status == "SHORT":
            flags.append(int(period))
        if int(period) == int(cfg["breakout"]["brk"]["trend_rising_ema"]):
            row["ema21_rising"] = (
                rising(series, int(f["rising_lookback_sessions"])) if status != "NONE" else None
            )
    row["ema_flags"] = tuple(sorted(flags))
    row["rs_score"] = rs_score(
        closes, {int(k): float(v) for k, v in f["rs_weights"].items()},
        int(f["rs_min_history_sessions"]),
    )  # fmt: skip
    row["_returns"] = {int(w): pct_return(closes, int(w)) for w in f["leader_windows"]}
    row["sector"] = sector_for_sic(ref.get("sic"), f["sic_sectors"])
    market_cap = _dec(ref.get("market_cap"))
    row["market_cap"] = market_cap
    row["cap_tag"] = cap_tag(
        market_cap, Decimal(str(f["cap_small_max"])), Decimal(str(f["cap_large_min"]))
    )
    universe_row = UniverseRow(
        ticker=ticker,
        prior_close=_dec(row["prior_close"]) or Decimal(0),
        adv_dollars=_dec(row["adv_dollars"]),
        market_cap=market_cap,
        type=str(ref.get("type") or ""),
        exchange=ref.get("exchange"),
    )
    reasons = rejection_reasons(universe_row, UniverseRules.from_config(cfg))
    row["universe_reasons"] = reasons
    row["in_universe"] = not reasons
    return row


def _check_rs_config(f: Mapping[str, Any]) -> None:
    """features.rs_full_history_sessions documents the longest RS window (§5: 252); the
    score itself is driven by rs_weights, so the two must agree."""
    longest = max(int(w) for w in f["rs_weights"])
    if longest != int(f["rs_full_history_sessions"]):
        raise ValueError(
            f"rs_full_history_sessions ({f['rs_full_history_sessions']}) must equal the "
            f"longest rs_weights window ({longest})"
        )


def build_features(
    history: pd.DataFrame,
    as_of: date,
    reference: Mapping[str, Mapping[str, Any]],
    cfg: Mapping[str, Any],
) -> pd.DataFrame:
    f = cfg["features"]
    _check_rs_config(f)
    rows = [
        _ticker_row(str(key), bars, reference, cfg)
        for key, bars in _upto(history, as_of).groupby("key", sort=True)
        if bars["_d"].iloc[-1] == as_of
    ]
    members = [r for r in rows if r["in_universe"]]

    scores = {r["key"]: r["rs_score"] for r in members if r["rs_score"] is not None}
    lo, hi = int(f["rs_rank_min"]), int(f["rs_rank_max"])
    ranks = percentile_ranks(scores, lo, hi)
    windows = {
        int(w): {
            r["key"]: r["_returns"][int(w)] for r in members if r["_returns"][int(w)] is not None
        }
        for w in f["leader_windows"]
    }
    leaders = leader_tags(
        windows,
        {int(w): str(lbl) for w, lbl in f["leader_windows"].items()},
        int(f["leader_pct_rank"]),
        lo,
        hi,
    )
    thirds = sector_thirds(sector_medians(scores, {r["key"]: r["sector"] for r in members}))

    for r in rows:
        r["rs_rank"] = ranks.get(r["key"])
        r["leader"] = leaders.get(r["key"])
        r["sector_third"] = thirds.get(r["sector"]) if r["sector"] else None
        del r["_returns"]
    table = pd.DataFrame(rows)
    if table.empty:
        return table
    # Keep ranks as int 1-99 (pandas would turn a column with missing values into floats).
    table["rs_rank"] = pd.Series([r["rs_rank"] for r in rows], dtype="object")
    return table.reset_index(drop=True)


def build_market_row(
    features: pd.DataFrame,
    history: pd.DataFrame,
    as_of: date,
    uptrend: Decimal | None,
    cfg: Mapping[str, Any],
) -> dict[str, Any]:
    f, market = cfg["features"], cfg["market"]
    members = features[features["in_universe"].astype(bool)]
    breadth_rows = [
        BreadthInput(
            bars=int(r["bars"]),
            close=float(r["close"]),
            ema50=None
            if pd.isna(r[f"ema{f['breadth_ema_period']}"])
            else float(r[f"ema{f['breadth_ema_period']}"]),
        )
        for _, r in members.iterrows()
    ]
    breadth = breadth50(breadth_rows, int(f["breadth_min_history_sessions"]))
    if breadth is None:
        # Trader decision (T2): no breadth -> fail closed at the configured level.
        level = str(market["breadth_unavailable_level"])
        multiplier = Decimal(str(market["level_multiplier"][level]))
        flag: str | None = "breadth n/a"
    else:
        level, multiplier = exposure_level(breadth, market)
        flag = breadth_flag(level, uptrend, market)

    upto = _upto(history, as_of)
    index_closes = upto[upto["ticker"] == f["index_ticker"]]["close"].astype(float).tolist()
    trend = index_trend(
        index_closes, int(f["index_trend_fast_ema"]), int(f["index_trend_slow_ema"]),
        int(f["rising_lookback_sessions"]),
    )  # fmt: skip
    medians = sector_medians(
        {
            r["key"]: float(r["rs_score"])
            for _, r in members.iterrows()
            if not pd.isna(r["rs_score"])
        },
        {r["key"]: r["sector"] for _, r in members.iterrows()},
    )
    return {
        "date": as_of,
        "breadth50": breadth,
        "level": level,
        "multiplier": multiplier,
        "index_trend": trend,
        "uptrend": uptrend,
        "breadth_flag": flag,
        "sector_thirds": sector_thirds(medians),
    }
