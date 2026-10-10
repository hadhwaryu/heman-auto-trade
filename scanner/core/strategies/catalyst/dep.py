"""DEP: delayed entry after a confirmed EP base (SPEC §7.4)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from scanner.core.strategies.base import Candidate, CheckItem, Context, Levels, Profile, ScoreInputs
from scanner.core.strategies.catalyst.catalyst_rules import dep_stop_loss
from scanner.core.strategies.catalyst.ep_detect import DepState, scan_dep
from scanner.core.strategies.catalyst.plugin_base import (
    as_of_ts,
    checklist_of,
    dep_levels,
    expiry_of,
    full_config,
    history_frame,
    records,
    score_values,
    warn_pct,
)


def _rules(state: DepState, cfg: Mapping[str, Any]) -> tuple[dict[str, object], ...]:
    dep_cfg = cfg["catalyst"]["dep"]
    return (
        {
            "code": "sessions",
            "actual": float(state.sessions_since_day1),
            "threshold": float(dep_cfg["min_sessions_since_day1"]),
        },
        {
            "code": "depth",
            "actual": state.depth_pct,
            "threshold": float(dep_cfg["max_base_depth_pct"]),
        },
        {
            "code": "contraction",
            "actual": state.contraction_actual,
            "threshold": state.contraction_threshold,
        },
        {
            "code": "below_base_high",
            "actual": state.close,
            "threshold": None if state.base_high is None else float(state.base_high),
        },
    )


class DepPlugin:
    """Stateless. Only a BASE READY confirmed EP becomes a ticket. Renewable."""

    key = "catalyst.dep"
    code = "DEP"
    pack = "Catalyst"
    version = "1.0.0"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        cfg = full_config(context)
        found = scan_dep(
            features,
            history_frame(context),
            as_of=context.as_of,
            as_of_ts=as_of_ts(context),
            cfg=cfg,
            **records(context),
        )
        expiry = expiry_of(context)
        candidates: list[Candidate] = []
        for ticker in sorted(found):
            state = found[ticker]
            if state.status != "BASE READY" or state.pivot is None or state.today_low is None:
                continue
            if state.day1_high is None or state.day1_prev_close is None:
                continue
            data = {
                "config": cfg,
                "tags": (),
                "pivot": state.pivot,
                "today_low": state.today_low,
                "day1_high": state.day1_high,
                "day1_low": state.day1_low,
                "day1_prev_close": state.day1_prev_close,
                "adr_pct": _adr(features, ticker),
                "sessions_since_day1": state.sessions_since_day1,
                "surprise_score": state.surprise_score,
                "guidance_raised": state.guidance_raised,
                "big_growth": state.big_growth,
                "rules": _rules(state, cfg),
                "expiry": expiry,
            }
            candidates.append(Candidate(ticker, self.key, context.as_of, data))
        return candidates

    def levels(self, candidate: Candidate) -> Levels:
        data = candidate.data
        stop = dep_stop_loss(data["pivot"], data["today_low"], data["adr_pct"])
        return dep_levels(
            data["pivot"],
            stop,
            data["day1_high"],
            data["day1_prev_close"],
            data["expiry"],
            data["config"],
        )

    def checklist(self, candidate: Candidate) -> list[CheckItem]:
        return checklist_of(candidate.data["rules"], warn_pct(candidate.data["config"]))

    def score_inputs(self, candidate: Candidate) -> ScoreInputs:
        return ScoreInputs(score_values(candidate.data, self.checklist(candidate)))

    def management_profile(self) -> Profile:
        return Profile(trail="ADR_SPLIT", sell_half="DAY3_OR_T1", renewable=True, max_sessions=None)


def _adr(features: pd.DataFrame, ticker: str) -> float:
    rows = features.loc[features["ticker"] == ticker]
    if rows.empty or "adr_pct" not in rows.columns:
        return 0.0
    value = rows.iloc[0]["adr_pct"]
    if value is None or (isinstance(value, float) and value != value):
        return 0.0
    return float(value)


PLUGIN = DepPlugin()
