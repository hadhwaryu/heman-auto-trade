"""Build NightlyView + ReportDraft from a fixture scan (SPEC §16 glue)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.features_table import build_features, build_market_row
from scanner.app.fixture_load import (
    as_of_ts,
    load_bars,
    load_catalyst_records,
    load_reference,
    scan_date,
)
from scanner.app.strategy_loader import load_registry, plugin_config
from scanner.core.allocation import CandidateInput, JournalStats, allocate
from scanner.core.reporting.render import (
    BreakoutFocus,
    EpFocus,
    FormingLine,
    HeaderView,
    MoverLine,
    NightlyView,
    RenderedMessage,
    WatchLine,
    render_nightly,
)
from scanner.core.reporting.schema import ReportDraft, ReportTicket
from scanner.core.risk import preview_targets, risk_percent, round_levels, size_position
from scanner.core.scoring import score_confidence
from scanner.core.strategies.base import Candidate, Context, State, StrategyPlugin
from scanner.core.strategies.registry import RunResult, run_all, shadow_counts

_BLOCKING = frozenset({"EARNINGS SOON", "SYMPATHY", "UNEXPLAINED", "CATALYST UNVERIFIED"})
_EP = frozenset({"catalyst.ep2", "catalyst.dep"})


@dataclass(frozen=True)
class _Prepared:
    candidate: Candidate
    plugin: StrategyPlugin
    levels: Any
    conf: Any
    sized: Any
    rounded: Any


def _next_earnings(fixture_dir: Path, as_of: date) -> dict[str, date]:
    out: dict[str, date] = {}
    for row in json.loads((fixture_dir / "earnings.json").read_text(encoding="utf-8")):
        day = date.fromisoformat(row["date"])
        symbol = str(row["symbol"])
        if day >= as_of and (symbol not in out or day < out[symbol]):
            out[symbol] = day
    return out


def _dec(value: object) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _thirds_lists(sector_to_third: Mapping[str, str]) -> tuple[tuple[str, ...], ...]:
    top = tuple(sorted(s for s, t in sector_to_third.items() if t == "top"))
    middle = tuple(sorted(s for s, t in sector_to_third.items() if t == "middle"))
    bottom = tuple(sorted(s for s, t in sector_to_third.items() if t == "bottom"))
    return top, middle, bottom


def _scan(
    fixture_dir: Path, cfg: Mapping[str, Any]
) -> tuple[date, dict[str, Any], RunResult, Any]:
    as_of = scan_date(fixture_dir)
    history = load_bars(fixture_dir)
    reference = load_reference(fixture_dir, dict(cfg))
    features = build_features(history, as_of, reference, cfg)
    market = build_market_row(features, history, as_of, None, cfg)
    records = load_catalyst_records(fixture_dir)
    upcoming = XnysCalendar().next_sessions(as_of, 15)
    next_earnings = _next_earnings(fixture_dir, as_of)
    registry = load_registry(cfg)

    def context_for(key: str, *, ep_today: frozenset[str]) -> Context:
        return Context(
            as_of=as_of,
            market=market,
            history=history,
            cfg=plugin_config(cfg, key),
            extra={
                "config": cfg,
                "upcoming_sessions": upcoming,
                "next_earnings": next_earnings,
                "ep_today": ep_today,
                "recent_movers": frozenset(),
                "earnings": records["earnings"],
                "filings": records["filings"],
                "disclosures": records["disclosures"],
                "news": records["news"],
                "growth": records["growth"],
                "classifier": records["classifier"],
                "as_of_ts": as_of_ts(as_of),
            },
        )

    first = run_all(
        registry, features, lambda key: context_for(key, ep_today=frozenset())
    )
    ep_today = frozenset(c.ticker for c in first.paper if c.strategy == "catalyst.ep2")
    result = run_all(
        registry, features, lambda key: context_for(key, ep_today=ep_today)
    )
    return as_of, market, result, registry


def _score_kind(strategy: str) -> str:
    if strategy == "catalyst.ep2":
        return "ep"
    if strategy == "catalyst.dep":
        return "dep"
    return "breakout"


def _confidence(
    candidate: Candidate, plugin: StrategyPlugin, cfg: Mapping[str, Any]
) -> Any:
    inputs = plugin.score_inputs(candidate).values
    statuses = tuple(inputs.get("checks") or ("PASS",))
    return score_confidence(
        statuses=statuses,
        kind=_score_kind(candidate.strategy),
        surprise_score=inputs.get("surprise_score"),
        guidance_raised=bool(inputs.get("guidance_raised", False)),
        big_growth=bool(inputs.get("big_growth", False)),
        news_sentiment=inputs.get("news_sentiment"),
        earnings_soon=bool(inputs.get("earnings_soon", False)),
        index_trend=str(inputs.get("index_trend") or "UP"),
        sector_third=str(inputs.get("sector_third") or "middle"),
        stop_distance_pct=_dec(inputs.get("stop_distance_pct") or "5"),
        leader=bool(inputs.get("leader", False)),
        dep_session=inputs.get("dep_session"),
        scoring=cfg["scoring"],
    )


def _size(
    *,
    levels: Any,
    equity: Decimal,
    level: str,
    cfg: Mapping[str, Any],
    adr_pct: Decimal,
) -> tuple[Any, Any]:
    rounded = round_levels(
        pivot=levels.trigger,
        stop_loss=levels.stop_loss,
        adr_pct=adr_pct,
        t1=levels.t1,
        config=cfg,
    )
    risk_pct = risk_percent(level=level, brake_on=False, config=cfg)
    sized = size_position(
        equity=equity,
        buy_stop=rounded.buy_stop,
        stop_loss=rounded.stop_loss,
        limit=rounded.limit,
        risk_pct=risk_pct,
        open_exposure=Decimal("0"),
        buying_power=equity,
        config=cfg,
    )
    return sized, rounded


def assemble_fixture_nightly(
    fixture_dir: Path,
    *,
    config: Mapping[str, Any],
    hmac_secret: str,
) -> tuple[NightlyView, ReportDraft, tuple[RenderedMessage, ...]]:
    """Scan synthetic fixtures into a renderable nightly view + report draft."""
    as_of, market, result, registry = _scan(fixture_dir, config)
    equity = Decimal(str(config["account"]["account_size"]))
    level = str(market["level"])

    inputs: list[CandidateInput] = []
    prepared: list[_Prepared] = []
    for candidate in result.paper:
        tags = tuple(candidate.data.get("tags") or ())
        if _BLOCKING & set(tags):
            continue
        plugin = registry.plugins[candidate.strategy]
        levels = plugin.levels(candidate)
        conf = _confidence(candidate, plugin, config)
        adr = _dec(candidate.data.get("adr_pct") or "5")
        sized, rounded = _size(
            levels=levels, equity=equity, level=level, cfg=config, adr_pct=adr
        )
        if sized.shares <= 0:
            continue
        sector = str(candidate.data.get("sector") or "Unknown")
        inputs.append(
            CandidateInput(
                ticker=candidate.ticker,
                strategy=candidate.strategy,
                pack="catalyst" if candidate.strategy in _EP else "breakout",
                state=State.PAPER.value,
                confidence=conf.total,
                sector=sector,
                sector_third=str(candidate.data.get("sector_third") or "middle"),
                tags=tags,
                failing_sources=(),
                limit=rounded.limit,
                stop_loss=rounded.stop_loss,
                shares=sized.shares,
                ticket_risk=sized.ticket_risk,
                sizing_tag=sized.tag,
                binding=sized.binding,
            )
        )
        prepared.append(
            _Prepared(candidate, plugin, levels, conf, sized, rounded)
        )

    paper_keys = [
        key for key, row in config["strategies"].items() if row["state"] == "PAPER"
    ]
    stats = {key: JournalStats(alerts=0, expectancy=Decimal("0")) for key in paper_keys}
    allocation = allocate(
        inputs,
        stats=stats,
        positions=(),
        pending=(),
        equity=equity,
        level=level,
        config=config,
    )
    prepared_by_key = {
        (row.candidate.ticker, row.candidate.strategy): row for row in prepared
    }

    episodic: list[EpFocus] = []
    breakouts: list[BreakoutFocus] = []
    report_tickets: list[ReportTicket] = []

    for ticket in allocation.tickets:
        row = prepared_by_key.get((ticket.ticker, ticket.strategy))
        if row is None:
            continue
        candidate, plugin, levels, conf, sized, rounded = (
            row.candidate,
            row.plugin,
            row.levels,
            row.conf,
            row.sized,
            row.rounded,
        )
        approval_id = f"{as_of.isoformat()}-{ticket.ticker}-{plugin.code}".lower()
        kind = "breakout" if candidate.strategy not in _EP else "ep"
        targets = preview_targets(
            kind=kind,
            buy_stop=rounded.buy_stop,
            stop_loss=rounded.stop_loss,
            high_minus_low=None,
            day1_high=None,
            prior_close=None,
            config=config,
        )
        t1 = levels.t1 if levels.t1 is not None else (rounded.t1 or rounded.buy_stop)
        t2 = levels.t2 if levels.t2 is not None else targets.t2
        rr = targets.reward_to_risk
        checks = plugin.checklist(candidate)
        passed = sum(1 for item in checks if item.status == "PASS")
        expiry = levels.expiry or as_of
        if candidate.strategy in _EP:
            episodic.append(
                EpFocus(
                    ticker=candidate.ticker,
                    tier=ticket.tier,
                    strategy=plugin.code,
                    checks_passed=passed,
                    checks_total=max(len(checks), 1),
                    confidence=int(conf.total),
                    prior_close=rounded.buy_stop,
                    open_price=rounded.buy_stop,
                    close=rounded.buy_stop,
                    gap_pct=Decimal("0"),
                    day_pct=Decimal("0"),
                    range_location="n/a",
                    timeline="",
                    volume_multiple=Decimal("1"),
                    volume_rule="",
                    news="",
                    news_source="",
                    news_age="",
                    news_sentiment="neutral",
                    buy_stop=rounded.buy_stop,
                    limit=rounded.limit,
                    stop_loss=rounded.stop_loss,
                    shares=sized.shares,
                    risk_dollars=sized.ticket_risk,
                    t1=t1,
                    t2=t2,
                    reward_to_risk=rr,
                    binding=sized.binding,
                    expiry=expiry,
                    approval_id=approval_id,
                )
            )
        else:
            breakouts.append(
                BreakoutFocus(
                    ticker=candidate.ticker,
                    type_code=plugin.code,
                    tier_letter=ticket.tier,
                    strategy=plugin.code,
                    leader=None,
                    checks_passed=passed,
                    checks_total=max(len(checks), 1),
                    confidence=int(conf.total),
                    what_happened="",
                    timeline="",
                    volume_multiple=Decimal("1"),
                    volume_rule="",
                    tightening="",
                    news="none",
                    news_source="none",
                    news_age="n/a",
                    news_sentiment="neutral",
                    buy_stop=rounded.buy_stop,
                    limit=rounded.limit,
                    stop_loss=rounded.stop_loss,
                    shares=sized.shares,
                    risk_dollars=sized.ticket_risk,
                    t1=t1,
                    t2=t2,
                    reward_to_risk=rr,
                    binding=sized.binding,
                    expiry=expiry,
                    approval_id=approval_id,
                )
            )
        report_tickets.append(
            ReportTicket(
                ticker=candidate.ticker,
                strategy=plugin.code,
                pivot=levels.trigger,
                tier=ticket.tier,
                checklist=tuple((item.rule, item.status == "PASS") for item in checks),
                confidence_total=conf.total,
                confidence_parts=(
                    ("setup", conf.setup),
                    ("news", conf.news),
                    ("market", conf.market),
                    ("risk", conf.risk),
                ),
                buy_stop=rounded.buy_stop,
                limit=rounded.limit,
                stop_loss=rounded.stop_loss,
                t1=t1,
                t2=t2,
                reward_to_risk=rr,
                catalyst="",
                headlines=(),
                finnhub_actual=Decimal("0"),
                finnhub_estimate=Decimal("0"),
                finnhub_growth=None,
            )
        )

    watch = tuple(
        WatchLine(ticker=w.ticker, reason="+".join(w.reasons) or w.strategy)
        for w in allocation.watch
    )
    forming = tuple(
        FormingLine(
            ticker=c.ticker,
            strategy=str(c.data.get("route") or "BRK"),
            missing=tuple(c.data.get("missing") or ()),
        )
        for c in result.feeders.get("feeders.forming", ())
    )
    movers = tuple(
        MoverLine(
            ticker=c.ticker,
            change=f"{float(c.data.get('day_change_pct', 0)):+.0f}%",
        )
        for c in result.feeders.get("feeders.movers", ())
    )

    sector_to_third = market.get("sector_thirds") or {}
    top, middle, bottom = _thirds_lists(sector_to_third)
    counts: dict[str, int] = {}
    for ticket in allocation.tickets:
        code = registry.plugins[ticket.strategy].code
        counts[code] = counts.get(code, 0) + 1

    header = HeaderView(
        session_date=as_of,
        breadth50=_dec(market["breadth50"]),
        level=level,
        uptrend_ratio=None if market.get("uptrend") is None else _dec(market["uptrend"]),
        breadth_disagree=market.get("breadth_flag") == "BREADTH DISAGREE",
        index_trend=str(market["index_trend"]),
        invested_pct=Decimal("0"),
        open_risk=Decimal("0"),
        risk_budget=equity
        * risk_percent(level=level, brake_on=False, config=config)
        / 100,
        brake_on=False,
        act_now=tuple(t.ticker for t in allocation.tickets),
        position_action_count=0,
        strategy_counts=tuple(sorted(counts.items())),
        sector_clusters=0,
        top_third_sectors=top,
    )
    view = NightlyView(
        header=header,
        episodic=tuple(episodic),
        breakouts=tuple(breakouts),
        longs=(),
        forming=forming,
        followups=(),
        watch=watch,
        movers=movers,
        shadow_count=sum(shadow_counts(result).values()),
    )
    draft = ReportDraft(
        session_date=as_of,
        breadth50=header.breadth50,
        level=level,
        uptrend_ratio=header.uptrend_ratio,
        index_trend=header.index_trend,
        sector_top=top,
        sector_middle=middle,
        sector_bottom=bottom,
        open_risk=header.open_risk,
        risk_budget=header.risk_budget,
        tickets=tuple(report_tickets),
        forming=tuple((f.ticker, f.strategy, f.missing) for f in forming),
        movers=tuple(
            (m.ticker, Decimal(m.change.rstrip("%").lstrip("+"))) for m in movers
        ),
        positions=(),
        actions=(),
        shadow_tonight=view.shadow_count,
    )
    messages = render_nightly(view, config=dict(config), hmac_secret=hmac_secret)
    return view, draft, messages
