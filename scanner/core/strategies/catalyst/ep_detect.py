"""EP detection and catalyst matching (SPEC §7.1, §7.2, §7.4). Pure: records are passed in.

`None` for a source means that call failed. A list means the call succeeded, possibly empty.
"Since the prior close": prior_session < filing_date <= as_of.
News window: as_of_ts − news_lookback_hours <= published_utc <= as_of_ts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from scanner.core.features.compare import at_least, at_most, below
from scanner.core.features.indicators import adv, ema, mean_range_pct, pct_return
from scanner.core.strategies.catalyst.catalyst_rules import (
    dep_stop_loss,
    is_big_growth,
    is_extended,
    is_neglected,
    surprise_score,
)
from scanner.ports.types import Disclosure8K, EarningsEvent, Growth, NewsItem, Text8K

_ET = ZoneInfo("America/New_York")
_EARNINGS_KINDS = frozenset({"EARNINGS", "NEWS"})


@dataclass(frozen=True)
class CatalystMatch:
    kind: str
    tags: tuple[str, ...]
    label: str | None
    guidance_raised: bool
    surprise_score: int | None
    failing_sources: tuple[str, ...]
    numbers: Mapping[str, Decimal]
    tracked: bool


@dataclass(frozen=True)
class EpResult:
    ticker: str
    status: str
    catalyst: str | None
    tags: tuple[str, ...]
    failed_rule: str | None
    surprise_score: int | None
    guidance_raised: bool
    big_growth: bool
    failing_sources: tuple[str, ...]
    label: str | None
    tracked: bool
    gap_pct: float | None
    measured: Mapping[str, float | None] = field(default_factory=dict)


@dataclass(frozen=True)
class DepState:
    ticker: str
    status: str
    sessions_since_day1: int
    pivot: Decimal | None
    stop_loss: Decimal | None
    base_high: Decimal | None
    base_low: Decimal | None
    depth_pct: float | None
    day1: date | None = None
    day1_high: Decimal | None = None
    day1_low: Decimal | None = None
    day1_prev_close: Decimal | None = None
    today_low: Decimal | None = None
    close: float | None = None
    contraction_actual: float | None = None
    contraction_threshold: float | None = None
    surprise_score: int | None = None
    guidance_raised: bool = False
    big_growth: bool = False


def _adv_threshold(adv_value: float | None, adv_mult: float) -> float | None:
    if adv_value is None:
        return None
    return adv_mult * adv_value


def _sector_name(sector: object) -> str | None:
    if sector is None or (isinstance(sector, float) and pd.isna(sector)):
        return None
    return str(sector)


def _tol(cfg: Mapping[str, Any]) -> float:
    return float(cfg["features"]["compare_rel_tol"])


def _labels(cfg: Mapping[str, Any]) -> frozenset[str]:
    return frozenset(cfg["catalyst"]["matching"]["classifier_labels"])


def _failing_sources(
    earnings: Sequence[EarningsEvent] | None,
    filings: Sequence[Text8K] | None,
    disclosures: Sequence[Disclosure8K] | None,
    news: Sequence[NewsItem] | None,
) -> tuple[str, ...]:
    failed: list[str] = []
    if earnings is None:
        failed.append("finnhub")
    if filings is None:
        failed.append("massive_8k")
    if news is None:
        failed.append("massive_news")
    if disclosures is None:
        failed.append("massive_disclosures")
    return tuple(failed)


def _in_window(filing_date: date, prior_session: date, as_of: date) -> bool:
    return prior_session < filing_date <= as_of


def _has_item_202(items_text: str, item: str) -> bool:
    return item in items_text.split()


def _earnings_hit(
    earnings: Sequence[EarningsEvent], ticker: str, as_of: date, prior_session: date
) -> EarningsEvent | None:
    for event in earnings:
        if event.symbol != ticker:
            continue
        if event.date == as_of and event.hour == "bmo":
            return event
        if event.date == prior_session and event.hour == "amc":
            return event
    return None


def _classify(
    key: str,
    classifier: Mapping[str, Mapping[str, Any]] | None,
    labels: frozenset[str],
) -> tuple[str, bool, Mapping[str, Decimal]]:
    """A missing classifier, or a label outside the config list, is `unclassified`."""
    if classifier is None:
        return "unclassified", False, {}
    entry = classifier.get(key)
    if not entry:
        return "unclassified", False, {}
    raw = entry.get("label")
    label = raw if isinstance(raw, str) and raw in labels else "unclassified"
    raised = entry.get("guidance") == "raised"
    numbers = entry.get("numbers") or {}
    return label, bool(raised), numbers


def _news_in_window(item: NewsItem, as_of_ts: datetime, hours: int) -> bool:
    start = as_of_ts - timedelta(hours=hours)
    return start <= item.published_utc <= as_of_ts


def match_catalyst(
    *,
    ticker: str,
    as_of: date,
    prior_session: date,
    as_of_ts: datetime,
    earnings: Sequence[EarningsEvent] | None,
    filings: Sequence[Text8K] | None,
    disclosures: Sequence[Disclosure8K] | None,
    news: Sequence[NewsItem] | None,
    classifier: Mapping[str, Mapping[str, Any]] | None,
    same_sector_ep: bool,
    cfg: Mapping[str, Any],
) -> CatalystMatch:
    """First match wins: EARNINGS, then NEWS, then an unverified or listed residual."""
    matching = cfg["catalyst"]["matching"]
    labels = _labels(cfg)
    failed = _failing_sources(earnings, filings, disclosures, news)
    item = str(matching["fallback_8k_item"])
    hours = int(matching["news_lookback_hours"])

    hit = None if earnings is None else _earnings_hit(earnings, ticker, as_of, prior_session)
    text_filings = [
        filing
        for filing in (filings or [])
        if filing.ticker == ticker and _in_window(filing.filing_date, prior_session, as_of)
    ]
    text_news = [
        item_n
        for item_n in (news or [])
        if ticker in item_n.tickers and _news_in_window(item_n, as_of_ts, hours)
    ]
    text_keys = [filing.accession_number for filing in text_filings]
    text_keys += [item_n.id for item_n in text_news]

    if hit is not None:
        label, raised, numbers = _guidance(text_keys, classifier, labels)
        tags = ("unclassified",) if label == "unclassified" else ()
        return CatalystMatch(
            kind="EARNINGS",
            tags=tags,
            label=label,
            guidance_raised=raised,
            surprise_score=surprise_score(hit.eps_actual, hit.eps_estimate, cfg["scoring"]),
            failing_sources=failed,
            numbers=numbers,
            tracked=True,
        )

    via = next((filing for filing in text_filings if _has_item_202(filing.items_text, item)), None)
    earnings_checked = hit is not None or filings is not None
    if via is not None and earnings_checked:
        label, raised, numbers = _guidance([via.accession_number, *text_keys], classifier, labels)
        tags_l = ["VIA 8-K"]
        if label == "unclassified":
            tags_l.append("unclassified")
        return CatalystMatch(
            kind="EARNINGS",
            tags=tuple(tags_l),
            label=label,
            guidance_raised=raised,
            surprise_score=int(cfg["scoring"]["ep_surprise_score_no_estimate"]),
            failing_sources=failed,
            numbers=numbers,
            tracked=True,
        )

    disclosure = next(
        (
            row
            for row in (disclosures or [])
            if ticker in row.tickers and _in_window(row.filing_date, prior_session, as_of)
        ),
        None,
    )
    if disclosure is not None:
        return CatalystMatch(
            kind="NEWS",
            tags=(),
            label=disclosure.primary_category,
            guidance_raised=False,
            surprise_score=int(cfg["scoring"]["ep_surprise_score_news"]),
            failing_sources=failed,
            numbers={},
            tracked=True,
        )

    headline = next(iter(text_news), None)
    if headline is not None:
        if classifier is None:
            label, raised, numbers = "unclassified", False, {}
        else:
            label, raised, numbers = _classify(headline.id, classifier, labels)
        tags = ("unclassified",) if label == "unclassified" else ()
        return CatalystMatch(
            kind="NEWS",
            tags=tags,
            label=label,
            guidance_raised=raised,
            surprise_score=int(cfg["scoring"]["ep_surprise_score_news"]),
            failing_sources=failed,
            numbers=numbers,
            tracked=True,
        )

    news_checked = disclosures is not None and news is not None
    if not earnings_checked or not news_checked:
        return CatalystMatch(
            kind="CATALYST UNVERIFIED",
            tags=(),
            label=None,
            guidance_raised=False,
            surprise_score=None,
            failing_sources=failed,
            numbers={},
            tracked=False,
        )
    kind = "SYMPATHY" if same_sector_ep else "UNEXPLAINED"
    return CatalystMatch(
        kind=kind,
        tags=(),
        label=None,
        guidance_raised=False,
        surprise_score=None,
        failing_sources=failed,
        numbers={},
        tracked=False,
    )


def _guidance(
    keys: Sequence[str],
    classifier: Mapping[str, Mapping[str, Any]] | None,
    labels: frozenset[str],
) -> tuple[str | None, bool, Mapping[str, Decimal]]:
    """Guidance from the classifier on in-window text. No text means nothing to label."""
    if not keys:
        return None, False, {}
    if classifier is None:
        return "unclassified", False, {}
    label: str | None = None
    raised = False
    numbers: Mapping[str, Decimal] = {}
    saw_text = False
    for key in keys:
        if key not in classifier:
            continue
        saw_text = True
        this_label, this_raised, this_numbers = _classify(key, classifier, labels)
        if label is None:
            label = this_label
            numbers = this_numbers
        raised = raised or this_raised
    if not saw_text:
        return None, False, {}
    return label, raised, numbers


def _dates(bars: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(bars["date"]).dt.date


def _bar_on(bars: pd.DataFrame, as_of: date) -> pd.Series | None:
    if bars.empty:
        return None
    dated = bars.loc[_dates(bars) == as_of]
    if dated.empty:
        return None
    return dated.iloc[-1]


def _price_rules(
    bars: pd.DataFrame, as_of: date, cfg: Mapping[str, Any], adv_override: float | None
) -> tuple[str | None, float | None, dict[str, float | None]]:
    """Gap, then hold, then volume. The first failure wins. Values are for a passing checklist."""
    ep_cfg = cfg["catalyst"]["ep"]
    tol = _tol(cfg)
    today = _bar_on(bars, as_of)
    if today is None:
        return "gap", None, {}
    prior = bars.loc[_dates(bars) < as_of]
    if prior.empty or float(prior.iloc[-1]["close"]) <= 0:
        return "gap", None, {}
    prev_close = float(prior.iloc[-1]["close"])
    open_ = float(today["open"])
    high = float(today["high"])
    low = float(today["low"])
    close = float(today["close"])
    volume = float(today["volume"])
    gap_pct = (open_ / prev_close - 1) * 100
    failed: str | None = None
    if not at_least(gap_pct, float(ep_cfg["min_gap_pct"]), tol):
        failed = "gap"
    hold_ratio = close / prev_close
    hold_mult = float(ep_cfg["hold_close_vs_prev_mult"])
    range_min = float(ep_cfg["hold_close_in_range_min"])
    if high <= low:
        location = None
        hold_ok = False
    else:
        location = (close - low) / (high - low)
        hold_ok = at_least(hold_ratio, hold_mult, tol) and at_least(location, range_min, tol)
    if failed is None and not hold_ok:
        failed = "hold"
    share_min = float(ep_cfg["min_volume_shares"])
    adv_mult = float(ep_cfg["min_volume_adv_mult"])
    share_ok = at_least(volume, share_min, tol)
    if adv_override is None:
        covered = bars.loc[_dates(bars) <= as_of, "volume"]
        adv_value = adv([float(v) for v in covered], int(cfg["features"]["adv_sessions"]))
    else:
        adv_value = adv_override
    adv_ok = adv_value is not None and at_least(volume, adv_mult * adv_value, tol)
    if failed is None and not (share_ok or adv_ok):
        failed = "volume"
    measured = {
        "gap": gap_pct,
        "hold_close": hold_ratio,
        "hold_range": location,
        "volume": volume,
        "prev_close": prev_close,
        "high": high,
        "low": low,
        "close": close,
        "share_min": share_min if share_ok else _adv_threshold(adv_value, adv_mult),
        "share_ok": 1.0 if share_ok else 0.0,
    }
    return failed, gap_pct, measured


def _pre_gap(bars: pd.DataFrame, as_of: date) -> pd.DataFrame:
    return bars.loc[_dates(bars) < as_of]


def evaluate_ep(
    bars: pd.DataFrame,
    *,
    ticker: str,
    as_of: date,
    earnings: Sequence[EarningsEvent] | None,
    filings: Sequence[Text8K] | None,
    disclosures: Sequence[Disclosure8K] | None,
    news: Sequence[NewsItem] | None,
    growth: Growth | None,
    classifier: Mapping[str, Mapping[str, Any]] | None,
    same_sector_ep: bool,
    cfg: Mapping[str, Any],
    as_of_ts: datetime,
    adv: float | None = None,
) -> EpResult:
    """One ticker on one session. Bars after `as_of` are ignored."""
    trimmed = bars.loc[_dates(bars) <= as_of].sort_values("date")
    failed, gap_pct, measured = _price_rules(trimmed, as_of, cfg, adv)
    prior = _pre_gap(trimmed, as_of)
    prior_session = as_of if prior.empty else pd.to_datetime(prior["date"].iloc[-1]).date()
    matched = match_catalyst(
        ticker=ticker,
        as_of=as_of,
        prior_session=prior_session,
        as_of_ts=as_of_ts,
        earnings=earnings,
        filings=filings,
        disclosures=disclosures,
        news=news,
        classifier=classifier,
        same_sector_ep=same_sector_ep,
        cfg=cfg,
    )
    tol = _tol(cfg)
    tags = list(matched.tags)
    if measured.get("share_ok"):
        tags.append("9M")
    eps = None if growth is None else growth.eps_yoy_pct
    revenue = None if growth is None else growth.revenue_yoy_pct
    big = is_big_growth(eps, revenue, cfg["catalyst"]["tags"], tol)
    if big:
        tags.append("BIG GROWTH")
    pre_closes = [float(v) for v in prior["close"]] if not prior.empty else []
    pre_volumes = [float(v) for v in prior["volume"]] if not prior.empty else []
    ema50 = ema(pre_closes, int(cfg["catalyst"]["tags"]["neglected_ema_fast"]))
    ema200 = ema(pre_closes, int(cfg["catalyst"]["tags"]["neglected_ema_slow"]))
    ema50_last = ema50[-1] if ema50 else None
    ema200_last = ema200[-1] if ema200 else None
    if is_neglected(pre_closes, pre_volumes, ema50_last, ema200_last, cfg["catalyst"]["tags"], tol):
        tags.append("NEGLECTED")
    extended = pct_return(pre_closes, int(cfg["catalyst"]["tags"]["extended_return_sessions"]))
    if is_extended(extended, cfg["catalyst"]["tags"], tol):
        tags.append("EXTENDED")
    if failed is not None:
        status = "REJECTED"
    elif matched.kind in _EARNINGS_KINDS:
        status = "CONFIRMED"
    else:
        status = "LISTED"
    return EpResult(
        ticker=ticker,
        status=status,
        catalyst=matched.kind,
        tags=tuple(tags),
        failed_rule=failed,
        surprise_score=matched.surprise_score,
        guidance_raised=matched.guidance_raised,
        big_growth=big,
        failing_sources=matched.failing_sources,
        label=matched.label,
        tracked=status == "CONFIRMED",
        gap_pct=gap_pct,
        measured=measured,
    )


def _member(row: Any) -> bool:
    flag = row.get("in_universe") if hasattr(row, "get") else None
    return flag is not None and bool(flag)


def _as_of_ts_on(day: date, clock: datetime) -> datetime:
    tz = clock.tzinfo or _ET
    return datetime(day.year, day.month, day.day, clock.hour, clock.minute, tzinfo=tz)


def scan_session(
    features: pd.DataFrame,
    history: pd.DataFrame,
    *,
    as_of: date,
    as_of_ts: datetime,
    earnings: Sequence[EarningsEvent] | None,
    filings: Sequence[Text8K] | None,
    disclosures: Sequence[Disclosure8K] | None,
    news: Sequence[NewsItem] | None,
    growth: Mapping[str, Growth],
    classifier: Mapping[str, Mapping[str, Any]] | None,
    cfg: Mapping[str, Any],
) -> dict[str, EpResult]:
    """In-universe names only. Same-sector sympathy is applied after confirmed EPs are known."""
    if features.empty or history.empty or "key" not in history.columns:
        return {}
    found: dict[str, EpResult] = {}
    sectors: dict[str, str | None] = {}
    for _, row in features.iterrows():
        if not _member(row):
            continue
        key = str(row["key"])
        ticker = str(row["ticker"])
        bars = history.loc[history["key"] == key]
        result = evaluate_ep(
            bars,
            ticker=ticker,
            as_of=as_of,
            earnings=earnings,
            filings=filings,
            disclosures=disclosures,
            news=news,
            growth=growth.get(ticker),
            classifier=classifier,
            same_sector_ep=False,
            cfg=cfg,
            as_of_ts=as_of_ts,
        )
        # No bar today: evaluate_ep reports a gap failure. That is not a scan row.
        if _bar_on(bars, as_of) is None:
            continue
        found[ticker] = result
        sector = row.get("sector")
        sectors[ticker] = _sector_name(sector)
    sponsors = {
        sectors[ticker]
        for ticker, result in found.items()
        if result.status == "CONFIRMED"
        and result.catalyst in _EARNINGS_KINDS
        and sectors.get(ticker)
    }
    for ticker, result in list(found.items()):
        sector = sectors.get(ticker)
        if (
            result.status == "LISTED"
            and result.catalyst == "UNEXPLAINED"
            and sector is not None
            and sector in sponsors
        ):
            found[ticker] = EpResult(
                ticker=result.ticker,
                status="LISTED",
                catalyst="SYMPATHY",
                tags=result.tags,
                failed_rule=None,
                surprise_score=result.surprise_score,
                guidance_raised=result.guidance_raised,
                big_growth=result.big_growth,
                failing_sources=result.failing_sources,
                label=result.label,
                tracked=False,
                gap_pct=result.gap_pct,
                measured=result.measured,
            )
    return found


def _dec(value: float) -> Decimal:
    return Decimal(str(value))


def _mean_span(frame: pd.DataFrame) -> float | None:
    if frame.empty:
        return None
    total = 0.0
    for high, low in zip(frame["high"], frame["low"], strict=True):
        if float(low) <= 0:
            return None
        total += (float(high) / float(low) - 1) * 100
    return total / len(frame)


def evaluate_dep(
    bars: pd.DataFrame,
    *,
    ticker: str,
    day1: date,
    as_of: date,
    adr_pct: float,
    cfg: Mapping[str, Any],
) -> DepState:
    """Track one confirmed EP from day 1 through as_of. Later bars are ignored."""
    dep_cfg = cfg["catalyst"]["dep"]
    tol = _tol(cfg)
    dated = bars.copy()
    dated["_d"] = _dates(bars)
    window = dated[(dated["_d"] >= day1) & (dated["_d"] <= as_of)].sort_values("_d")
    empty = DepState(ticker, "TRACKING", 0, None, None, None, None, None, day1)
    if window.empty or window.iloc[0]["_d"] != day1:
        return empty
    sessions = len(window) - 1
    day1_row = window.iloc[0]
    day1_low = float(day1_row["low"])
    later = window.iloc[1:]
    failed = any(below(float(close), day1_low, tol) for close in later["close"])
    prior = dated[dated["_d"] < day1]
    prev_close = None if prior.empty else _dec(float(prior.iloc[-1]["close"]))
    today = window.iloc[-1]
    today_low = _dec(float(today["low"]))
    close = float(today["close"])

    base_high: Decimal | None = None
    base_low: Decimal | None = None
    depth: float | None = None
    pivot: Decimal | None = None
    stop: Decimal | None = None
    contraction_actual: float | None = None
    contraction_threshold: float | None = None
    ready = False
    if not later.empty:
        closes = later["close"].astype(float).to_numpy()
        high_row = later.iloc[int(closes.argmax())]
        base = later.loc[later["_d"] > high_row["_d"]]
        base_high = _dec(float(high_row["high"]))
        pivot = base_high
        stop = dep_stop_loss(pivot, today_low, adr_pct)
        if not base.empty and float(base_high) > 0:
            base_low = _dec(float(base["low"].min()))
            depth = float((base_high - base_low) / base_high * Decimal(100))
            ref = _mean_span(window[window["_d"] <= high_row["_d"]])
            contraction_n = int(dep_cfg["contraction_sessions"])
            last3 = mean_range_pct(
                [float(v) for v in window["high"]],
                [float(v) for v in window["low"]],
                contraction_n,
            )
            mult = float(dep_cfg["contraction_mult"])
            contraction_actual = last3
            contraction_threshold = None if ref is None else mult * ref
            max_depth = float(dep_cfg["max_base_depth_pct"])
            depth_ok = depth is not None and at_most(depth, max_depth, tol)
            tight = (
                last3 is not None
                and contraction_threshold is not None
                and below(last3, contraction_threshold, tol)
            )
            under_high = below(close, float(base_high), tol)
            ready = (
                sessions >= int(dep_cfg["min_sessions_since_day1"])
                and depth_ok
                and tight
                and under_high
            )
    if failed:
        status = "FAILED"
    elif sessions > int(dep_cfg["track_sessions"]):
        status = "EXPIRED"
    elif ready:
        status = "BASE READY"
    else:
        status = "TRACKING"
    return DepState(
        ticker=ticker,
        status=status,
        sessions_since_day1=sessions,
        pivot=pivot,
        stop_loss=stop,
        base_high=base_high,
        base_low=base_low,
        depth_pct=depth,
        day1=day1,
        day1_high=_dec(float(day1_row["high"])),
        day1_low=_dec(day1_low),
        day1_prev_close=prev_close,
        today_low=today_low,
        close=close,
        contraction_actual=contraction_actual,
        contraction_threshold=contraction_threshold,
    )


def scan_dep(
    features: pd.DataFrame,
    history: pd.DataFrame,
    *,
    as_of: date,
    as_of_ts: datetime,
    earnings: Sequence[EarningsEvent] | None,
    filings: Sequence[Text8K] | None,
    disclosures: Sequence[Disclosure8K] | None,
    news: Sequence[NewsItem] | None,
    growth: Mapping[str, Growth],
    classifier: Mapping[str, Mapping[str, Any]] | None,
    cfg: Mapping[str, Any],
) -> dict[str, DepState]:
    """Confirm each past gap day with bars only up to that day, then track the latest one."""
    if features.empty or history.empty or "key" not in history.columns:
        return {}
    lookback = int(cfg["catalyst"]["dep"]["track_sessions"]) + 1
    out: dict[str, DepState] = {}
    for _, row in features.iterrows():
        if not _member(row):
            continue
        key = str(row["key"])
        ticker = str(row["ticker"])
        bars = history.loc[history["key"] == key].sort_values("date")
        bars = bars.loc[_dates(bars) <= as_of]
        if bars.empty or _dates(bars).iloc[-1] != as_of:
            continue
        window = bars.iloc[-lookback:]
        day1: date | None = None
        confirmed: EpResult | None = None
        for day in reversed(list(_dates(window))):
            clock = _as_of_ts_on(day, as_of_ts)
            result = evaluate_ep(
                bars,
                ticker=ticker,
                as_of=day,
                earnings=earnings,
                filings=filings,
                disclosures=disclosures,
                news=news,
                growth=growth.get(ticker),
                classifier=classifier,
                same_sector_ep=False,
                cfg=cfg,
                as_of_ts=clock,
            )
            if result.status == "CONFIRMED" and result.catalyst in _EARNINGS_KINDS:
                day1 = day
                confirmed = result
                break
        if day1 is None or confirmed is None:
            continue
        adr_raw = row.get("adr_pct")
        adr = (
            float(adr_raw)
            if adr_raw is not None and not (isinstance(adr_raw, float) and pd.isna(adr_raw))
            else 0.0
        )
        state = evaluate_dep(bars, ticker=ticker, day1=day1, as_of=as_of, adr_pct=adr, cfg=cfg)
        out[ticker] = DepState(
            ticker=state.ticker,
            status=state.status,
            sessions_since_day1=state.sessions_since_day1,
            pivot=state.pivot,
            stop_loss=state.stop_loss,
            base_high=state.base_high,
            base_low=state.base_low,
            depth_pct=state.depth_pct,
            day1=state.day1,
            day1_high=state.day1_high,
            day1_low=state.day1_low,
            day1_prev_close=state.day1_prev_close,
            today_low=state.today_low,
            close=state.close,
            contraction_actual=state.contraction_actual,
            contraction_threshold=state.contraction_threshold,
            surprise_score=confirmed.surprise_score,
            guidance_raised=confirmed.guidance_raised,
            big_growth=confirmed.big_growth,
        )
    return out
