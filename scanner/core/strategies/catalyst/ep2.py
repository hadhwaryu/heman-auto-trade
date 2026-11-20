"""EP2: day-2 entry on a confirmed earnings or news EP (SPEC §7.3)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from scanner.core.strategies.base import Candidate, CheckItem, Context, Levels, Profile, ScoreInputs
from scanner.core.strategies.catalyst.catalyst_rules import is_wide_stop
from scanner.core.strategies.catalyst.ep_detect import EpResult, scan_session
from scanner.core.strategies.catalyst.plugin_base import (
    as_of_ts,
    checklist_of,
    ep_levels,
    expiry_of,
    full_config,
    history_frame,
    money,
    records,
    score_values,
    warn_pct,
)

_CONFIRMED = frozenset({"EARNINGS", "NEWS"})


def _required(measured: Mapping[str, float | None], key: str) -> float:
    value = measured[key]
    if value is None:
        raise ValueError(f"confirmed EP is missing {key}")
    return value


def _rules(result: EpResult, cfg: Mapping[str, Any]) -> tuple[dict[str, object], ...]:
    ep_cfg = cfg["catalyst"]["ep"]
    measured = result.measured
    share_ok = bool(measured.get("share_ok"))
    if share_ok:
        volume_threshold: float | None = float(ep_cfg["min_volume_shares"])
    else:
        volume_threshold = measured.get("share_min")
    return (
        {"code": "gap", "actual": measured.get("gap"), "threshold": float(ep_cfg["min_gap_pct"])},
        {
            "code": "hold_close",
            "actual": measured.get("hold_close"),
            "threshold": float(ep_cfg["hold_close_vs_prev_mult"]),
        },
        {
            "code": "hold_range",
            "actual": measured.get("hold_range"),
            "threshold": float(ep_cfg["hold_close_in_range_min"]),
        },
        {"code": "volume", "actual": measured.get("volume"), "threshold": volume_threshold},
        {"code": "catalyst", "actual": None, "threshold": None},
    )


class Ep2Plugin:
    """Stateless. A candidate is a confirmed EP on the scan date; it expires the next session."""

    key = "catalyst.ep2"
    code = "EP2"
    pack = "Catalyst"
    version = "1.0.0"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        cfg = full_config(context)
        found = scan_session(
            features,
            history_frame(context),
            as_of=context.as_of,
            as_of_ts=as_of_ts(context),
            cfg=cfg,
            **records(context),
        )
        expiry = expiry_of(context)
        tol = float(cfg["features"]["compare_rel_tol"])
        wide_pct = float(cfg["catalyst"]["ep2"]["wide_stop_pct"])
        candidates: list[Candidate] = []
        for ticker in sorted(found):
            result = found[ticker]
            if result.status != "CONFIRMED" or result.catalyst not in _CONFIRMED:
                continue
            measured = result.measured
            high = money(_required(measured, "high"))
            low = money(_required(measured, "low"))
            prev = money(_required(measured, "prev_close"))
            tags = list(result.tags)
            if is_wide_stop(high, low, wide_pct, tol):
                tags.append("WIDE STOP")
            data = {
                "config": cfg,
                "tags": tuple(tags),
                "day1_high": high,
                "day1_low": low,
                "prev_close": prev,
                "surprise_score": result.surprise_score,
                "guidance_raised": result.guidance_raised,
                "big_growth": result.big_growth,
                "rules": _rules(result, cfg),
                "expiry": expiry,
            }
            candidates.append(Candidate(ticker, self.key, context.as_of, data))
        return candidates

    def levels(self, candidate: Candidate) -> Levels:
        return ep_levels(
            candidate.data["day1_high"],
            candidate.data["day1_low"],
            candidate.data["prev_close"],
            candidate.data["expiry"],
            candidate.data["config"],
        )

    def checklist(self, candidate: Candidate) -> list[CheckItem]:
        cfg = candidate.data["config"]
        return checklist_of(candidate.data["rules"], warn_pct(cfg))

    def score_inputs(self, candidate: Candidate) -> ScoreInputs:
        checks = self.checklist(candidate)
        return ScoreInputs(score_values(candidate.data, checks))

    def management_profile(self) -> Profile:
        return Profile(trail="ADR_SPLIT", sell_half="DAY3_OR_T1", renewable=False, max_sessions=1)


PLUGIN = Ep2Plugin()
