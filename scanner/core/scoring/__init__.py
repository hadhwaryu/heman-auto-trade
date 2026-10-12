"""Checklist margin, confidence and the history line (SPEC §9).

No AI in the arithmetic. Points and the warn band come from the scoring config.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any


def _d(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def margin_status(actual: Decimal, threshold: Decimal, *, warn_margin_pct: Decimal) -> str:
    """WARN when |actual − threshold| is within warn_margin_pct of |threshold|."""
    band = abs(threshold) * warn_margin_pct / Decimal(100)
    if abs(actual - threshold) <= band:
        return "WARN"
    return "PASS"


def range_margin_status(
    actual: Decimal, low: Decimal, high: Decimal, *, warn_margin_pct: Decimal
) -> str:
    """Same band, measured against the nearer bound of a range rule."""
    bound = min((low, high), key=lambda item: abs(actual - item))
    return margin_status(actual, bound, warn_margin_pct=warn_margin_pct)


def setup_quality(statuses: Sequence[str], scoring: Mapping[str, Any]) -> Decimal:
    """setup_max × mean of checklist items (PASS = 1, WARN = 0.5)."""
    if not statuses:
        return Decimal(0)
    pass_value = _d(scoring["setup_pass_value"])
    warn_value = _d(scoring["setup_warn_value"])
    total = sum((pass_value if status == "PASS" else warn_value) for status in statuses)
    mean = total / Decimal(len(statuses))
    return _d(scoring["setup_max_points"]) * mean


def ep_news_points(
    *,
    surprise_score: int,
    guidance_raised: bool,
    big_growth: bool,
    scoring: Mapping[str, Any],
) -> Decimal:
    """4 × surprise_score + guidance + BIG GROWTH, capped at the catalyst maximum."""
    raw = _d(scoring["ep_surprise_points_per_unit"]) * Decimal(surprise_score)
    if guidance_raised:
        raw += _d(scoring["ep_guidance_raised_points"])
    if big_growth:
        raw += _d(scoring["ep_big_growth_points"])
    return min(raw, _d(scoring["catalyst_max_points"]))


def breakout_news_points(
    *, sentiment: str, earnings_soon: bool, scoring: Mapping[str, Any]
) -> Decimal:
    """News points for a breakout, minus the EARNINGS SOON penalty when it applies."""
    raw = _d(scoring["breakout_news_points"][sentiment])
    if earnings_soon:
        raw -= _d(scoring["earnings_soon_penalty"])
    return raw


def market_points(
    *, index_trend: str, sector_third: str, scoring: Mapping[str, Any]
) -> Decimal:
    """Index trend plus the sector-RS third."""
    index = _d(scoring["index_up_points"] if index_trend == "UP" else scoring["index_down_points"])
    return index + _d(scoring["sector_third_points"][sector_third])


def stop_risk_points(stop_distance_pct: Decimal, scoring: Mapping[str, Any]) -> Decimal:
    """First config bucket whose max_pct is ≥ the distance; otherwise the else points."""
    for bucket in scoring["risk_points"]:
        if stop_distance_pct <= _d(bucket["max_pct"]):
            return _d(bucket["points"])
    return _d(scoring["risk_points_else"])


def adjustment_points(
    *,
    kind: str,
    leader: bool,
    dep_session: int | None,
    scoring: Mapping[str, Any],
) -> Decimal:
    """LEADER bonus on breakouts only. DEP loses points for each session after day 5."""
    total = Decimal(0)
    if kind == "breakout" and leader:
        total += _d(scoring["leader_bonus"])
    if kind == "dep" and dep_session is not None:
        after = int(scoring["dep_decay_after_session"])
        if dep_session > after:
            total -= _d(scoring["dep_decay_per_session"]) * Decimal(dep_session - after)
    return total


def apply_confidence_cap(total: Decimal, scoring: Mapping[str, Any]) -> Decimal:
    return min(total, _d(scoring["max_confidence"]))


def confidence_label(total: Decimal, scoring: Mapping[str, Any]) -> str:
    if total >= _d(scoring["label_high_min"]):
        return "High"
    if total >= _d(scoring["label_medium_min"]):
        return "Medium"
    return "Low"


def _number(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


@dataclass(frozen=True)
class Confidence:
    total: Decimal
    label: str
    setup: Decimal
    news: Decimal
    market: Decimal
    risk: Decimal
    adjustment: Decimal
    checks: str


def score_confidence(
    *,
    statuses: Sequence[str],
    kind: str,
    surprise_score: int | None,
    guidance_raised: bool,
    big_growth: bool,
    news_sentiment: str | None,
    earnings_soon: bool,
    index_trend: str,
    sector_third: str,
    stop_distance_pct: Decimal,
    leader: bool,
    dep_session: int | None,
    scoring: Mapping[str, Any],
) -> Confidence:
    """Sum the four components and the adjustment, then cap at 100."""
    setup = setup_quality(statuses, scoring)
    if kind in {"ep", "dep"}:
        news = ep_news_points(
            surprise_score=0 if surprise_score is None else surprise_score,
            guidance_raised=guidance_raised,
            big_growth=big_growth,
            scoring=scoring,
        )
    else:
        news = breakout_news_points(
            sentiment="none" if news_sentiment is None else news_sentiment,
            earnings_soon=earnings_soon,
            scoring=scoring,
        )
    market = market_points(index_trend=index_trend, sector_third=sector_third, scoring=scoring)
    risk = stop_risk_points(stop_distance_pct, scoring)
    adjustment = adjustment_points(
        kind=kind, leader=leader, dep_session=dep_session, scoring=scoring
    )
    total = apply_confidence_cap(setup + news + market + risk + adjustment, scoring)
    label = confidence_label(total, scoring)
    count = len(statuses)
    checks = f"checks {count}/{count} · conf {_number(total)}"
    return Confidence(total, label, setup, news, market, risk, adjustment, checks)


def history_line(
    *,
    journaled_alerts: int,
    reached_target: int,
    measured: int,
    median_best_r: Decimal,
    scoring: Mapping[str, Any],
) -> str | None:
    """The SPEC sentence, only after history_min_alerts for that strategy and label."""
    if journaled_alerts < int(scoring["history_min_alerts"]) or measured <= 0:
        return None
    pct = (Decimal(reached_target) / Decimal(measured) * Decimal(100)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    target = int(scoring["history_target_r"])
    return (
        f"Similar: {reached_target} of {measured} reached {target}R "
        f"({pct}%), median best {_number(median_best_r)}R."
    )
