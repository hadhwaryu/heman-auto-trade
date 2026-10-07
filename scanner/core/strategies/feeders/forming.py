"""FORMING feeder list (SPEC §8.4). Display only; no tickets, no state.

A universe member that passes the run-up and base-length rules of BRK (move, base), LBO
(base, prior_return) or VCP (stage2_trend, stage2_range, base) and fails one or two of
{contraction, dry_up, near_pivot} (agent reading, PROGRESS 2026-10-07 · T4).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from scanner.core.strategies.base import Candidate, Context
from scanner.core.strategies.breakout.plugin_base import is_member, key_bars
from scanner.core.strategies.breakout.rules import (
    Evaluation,
    RuleResult,
    evaluate_brk,
    evaluate_common,
    evaluate_lbo,
    evaluate_vcp,
)

WATCHED = ("contraction", "dry_up", "near_pivot")
RUN_UP = {
    "breakout.brk": ("move", "base"),
    "breakout.lbo": ("base", "prior_return"),
    "breakout.vcp": ("stage2_trend", "stage2_range", "base"),
}
MOVER = "MOVER"


def _line(r: RuleResult) -> str:
    if r.code == "contraction":
        return f"needs tighter range: {r.actual or 0:.2f} vs {r.threshold:.2f}"
    if r.code == "dry_up":
        return f"needs volume dry-up: {r.actual or 0:.2f} vs {r.threshold:.2f}"
    low, pivot = r.threshold if isinstance(r.threshold, tuple) else (None, None)
    if r.actual is None or low is None or pivot is None:
        return "needs a pivot"
    if r.actual >= pivot:
        return f"above pivot: {r.actual:.2f} vs {pivot:.2f}"
    return f"needs to be near pivot: {r.actual:.2f} vs {low:.2f}"


def _route(ev: Evaluation, row: Any, cfg: Mapping[str, Any]) -> list[RuleResult] | None:
    """The watched rules that failed for this route, or None if run-up/base fail."""
    passed = {r.code: r.passed for r in ev.rules}
    if not all(passed.get(code, False) for code in RUN_UP[ev.strategy]):
        return None
    pivot = None if ev.pivot is None else float(ev.pivot)
    common = {r.code: r for r in evaluate_common(row, pivot, cfg)}
    return [common[c] for c in WATCHED if not common[c].passed]


class FormingFeeder:
    key = "feeders.forming"
    code = "FORMING"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        cfg = context.extra["config"]
        recent = context.extra.get("recent_movers", frozenset())
        ranked: list[tuple[int, float, str, Candidate]] = []
        for _, row in features.iterrows():
            if not is_member(row):
                continue
            bars = key_bars(context.history, str(row["key"]))
            if bars.empty:
                continue
            routes = []
            for ev in (evaluate_brk(row, bars, cfg), evaluate_lbo(row, bars, cfg),
                       evaluate_vcp(row, bars, cfg)):  # fmt: skip
                missing = _route(ev, row, cfg)
                if missing is not None:
                    routes.append((ev, missing))
            if not routes or any(not m for _, m in routes):
                continue  # no run-up, or already a full setup on these rules
            ev, missing = min(routes, key=lambda t: len(t[1]))
            if len(missing) > 2:
                continue
            common = {r.code: r for r in evaluate_common(row, None if ev.pivot is None else
                                                         float(ev.pivot), cfg)}  # fmt: skip
            tight = common["contraction"].actual
            close = float(row["close"])
            pivot = None if ev.pivot is None else float(ev.pivot)
            ticker = str(row["ticker"])
            data = {
                "route": ev.strategy,
                "missing": tuple(_line(r) for r in missing),
                "days_in_base": ev.values.get("base_sessions"),
                "depth_pct": ev.values.get("depth_pct"),
                "tightening_ratio": tight,
                "volume_ratio": common["dry_up"].actual,
                "pct_below_pivot": None if not pivot else (1 - close / pivot) * 100,
                "tags": (MOVER,) if ticker in recent else (),
            }
            ranked.append((len(missing), tight if tight is not None else float("inf"), ticker,
                           Candidate(ticker, self.key, context.as_of, data)))  # fmt: skip
        ranked.sort(key=lambda t: (t[0], t[1], t[2]))
        limit = int(cfg["feeders"]["forming"]["max_shown"])
        return [c for *_, c in ranked[:limit]]


PLUGIN = FormingFeeder()
