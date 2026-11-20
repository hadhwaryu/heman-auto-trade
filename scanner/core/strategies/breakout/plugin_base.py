"""Shared plumbing for the breakout plugins: detection loop, tags, levels, checklist and
score inputs (SPEC §6.1, §8, §9, §11.3)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd

from scanner.core.strategies.base import (
    Candidate,
    CheckItem,
    Context,
    Levels,
    Profile,
    ScoreInputs,
)
from scanner.core.strategies.breakout.rules import Evaluation, RuleResult

Evaluator = Callable[[Any, pd.DataFrame, Mapping[str, Any]], Evaluation]

EARNINGS_SOON = "EARNINGS SOON"


def is_member(row: Any) -> bool:
    flag = row.get("in_universe")
    return flag is not None and bool(flag)


def key_bars(history: pd.DataFrame, key: str, as_of: date) -> pd.DataFrame:
    """One key's bars up to and including as_of (no look-ahead), oldest first."""
    rows = history[history["key"] == key]
    rows = rows[pd.to_datetime(rows["date"]).dt.date <= as_of]
    return rows.sort_values("date")


def has_bar_on(bars: pd.DataFrame, as_of: date) -> bool:
    return not bars.empty and pd.to_datetime(bars["date"]).dt.date.iloc[-1] == as_of


def earnings_soon(ticker: str, context: Context, sessions: int) -> bool:
    """Earnings on today or one of the next `sessions` sessions (in at 10, out at 11)."""
    when = context.extra.get("next_earnings", {}).get(ticker)
    if when is None:
        return False
    window: list[date] = [context.as_of, *list(context.extra["upcoming_sessions"])[:sessions]]
    return when in window


def check_status(result: RuleResult, warn_pct: float) -> str:
    """WARN when the actual is within warn_pct of the threshold (range rules: the nearer
    bound); otherwise PASS (trader decision, T4)."""
    actual, threshold = result.actual, result.threshold
    if actual is None or threshold is None:
        return "PASS"
    if isinstance(threshold, tuple):
        bound = min(threshold, key=lambda b: abs(actual - b))
    else:
        bound = threshold
    return "WARN" if abs(actual - bound) <= warn_pct / 100 * abs(bound) else "PASS"


def checklist(c: Candidate) -> list[CheckItem]:
    ev: Evaluation = c.data["evaluation"]
    warn = float(c.data["config"]["scoring"]["warn_margin_pct"])
    return [
        CheckItem(rule=r.code, actual=r.actual, threshold=r.threshold, status=check_status(r, warn))
        for r in ev.rules
    ]


def make_levels(
    pivot: Decimal, stop: Decimal, h: float | None, low: float | None, expiry: date | None,
    t2_mult: Decimal, t1_r_mult: Decimal,
) -> Levels:  # fmt: skip
    t1 = pivot + t1_r_mult * (pivot - stop)  # §11.3 ticket preview: buy stop + 2R
    t2 = (
        None
        if h is None or low is None
        else pivot + t2_mult * (Decimal(str(h)) - Decimal(str(low)))
    )
    return Levels(trigger=pivot, stop_loss=stop, t1=t1, t2=t2, expiry=expiry)


def score_inputs(c: Candidate, levels: Levels) -> ScoreInputs:
    stop_pct = (levels.trigger - levels.stop_loss) / levels.trigger * 100
    return ScoreInputs(
        values={
            "checks": [i.status for i in checklist(c)],
            "stop_distance_pct": stop_pct,
            "leader": bool(c.data.get("leader")),
            "sector_third": c.data.get("sector_third"),
            "index_trend": c.data.get("index_trend"),
            "earnings_soon": EARNINGS_SOON in c.data.get("tags", ()),
        }
    )


def pivot_of(ev: Evaluation) -> Decimal:
    """A passing evaluation always has a pivot; anything else is a programming error."""
    if ev.pivot is None:
        raise ValueError(f"{ev.strategy}: evaluation has no pivot")
    return ev.pivot


class BreakoutPlugin:
    """A breakout strategy: evaluator + level rules. Stateless; each candidate carries the
    config and its evaluation. Breakouts are renewable (§8.1-§8.3)."""

    pack = "Base Breakout"
    version = "1.0.0"
    renewable = True

    def __init__(self, key: str, code: str, evaluator: Evaluator) -> None:
        self.key = key
        self.code = code
        self._evaluator = evaluator

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        return detect_with(self.key, self._evaluator, features, context)

    def stop_loss(self, c: Candidate) -> Decimal:
        """Default (BRK, LBO): max(today_low, pivot x (1 - ADR%))."""
        ev: Evaluation = c.data["evaluation"]
        adr = Decimal(str(c.data["adr_pct"]))
        return max(Decimal(str(ev.values["today_low"])), pivot_of(ev) * (1 - adr / 100))

    def t2_low(self, c: Candidate) -> float | None:
        return c.data["evaluation"].values.get("L")  # type: ignore[no-any-return]

    def levels(self, c: Candidate) -> Levels:
        ev: Evaluation = c.data["evaluation"]
        risk = c.data["config"]["risk"]
        mult = Decimal(str(risk["t2_range_mult"]))
        r_mult = Decimal(str(risk["t1_r_mult"]))
        return make_levels(pivot_of(ev), self.stop_loss(c), ev.values.get("H"), self.t2_low(c),
                           c.data["expiry"], mult, r_mult)  # fmt: skip

    def checklist(self, c: Candidate) -> list[CheckItem]:
        return checklist(c)

    def score_inputs(self, c: Candidate) -> ScoreInputs:
        return score_inputs(c, self.levels(c))

    def management_profile(self) -> Profile:
        return Profile(trail="ADR_SPLIT", sell_half="DAY3_OR_T1", renewable=self.renewable,
                       max_sessions=None)  # fmt: skip


def _nan_to_none(value: Any) -> Any:
    try:
        return None if pd.isna(value) else value
    except (TypeError, ValueError):
        return value


def detect_with(
    key: str,
    evaluator: Evaluator,
    features: pd.DataFrame,
    context: Context,
    *,
    exclude: Callable[[Any, pd.DataFrame], bool] | None = None,
    extra_tags: Callable[[Evaluation], list[str]] | None = None,
) -> list[Candidate]:
    cfg = context.extra["config"]
    soon_n = int(cfg["breakout"]["brk"]["earnings_soon_sessions"])
    found: list[tuple[bool, str, Candidate]] = []
    for _, row in features.iterrows():
        if not is_member(row):
            continue
        bars = key_bars(context.history, str(row["key"]), context.as_of)
        if not has_bar_on(bars, context.as_of):
            continue  # no bar today: never use yesterday's low or volume
        ev = evaluator(row, bars, cfg)
        if not ev.passed or (exclude is not None and exclude(row, bars)):
            continue
        ticker = str(row["ticker"])
        tags: list[str] = []
        soon = earnings_soon(ticker, context, soon_n)
        if soon:
            tags.append(EARNINGS_SOON)
        leader = _nan_to_none(row.get("leader"))
        if leader:
            tags.append(str(leader))
        if extra_tags is not None:
            tags += extra_tags(ev)
        data = {
            "config": cfg,
            "evaluation": ev,
            "tags": tuple(tags),
            "adr_pct": float(row["adr_pct"]),
            "leader": leader,
            "sector_third": _nan_to_none(row.get("sector_third")),
            "index_trend": context.market.get("index_trend"),
            "expiry": next(iter(context.extra.get("upcoming_sessions", [])), None),
        }
        found.append((soon, ticker, Candidate(ticker, key, context.as_of, data)))
    # EARNINGS SOON sorts last (§8.1, TASKS T4); otherwise ticker order.
    return [c for _, _, c in sorted(found, key=lambda t: (t[0], t[1]))]
