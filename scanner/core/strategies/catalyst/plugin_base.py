"""Shared plumbing for the catalyst plugins (SPEC §6.1, §7, §9, §11.3)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast
from zoneinfo import ZoneInfo

import pandas as pd

from scanner.core.strategies.base import CheckItem, Context, Levels
from scanner.core.strategies.catalyst.catalyst_rules import rule_status

_ET = ZoneInfo("America/New_York")


def full_config(context: Context) -> Mapping[str, Any]:
    return cast(Mapping[str, Any], context.extra["config"])


def as_of_ts(context: Context) -> datetime:
    stamp = context.extra.get("as_of_ts")
    if isinstance(stamp, datetime):
        return stamp
    return datetime(
        context.as_of.year, context.as_of.month, context.as_of.day, 16, 0, tzinfo=_ET
    )


def expiry_of(context: Context) -> date | None:
    upcoming = context.extra.get("upcoming_sessions") or []
    return next(iter(upcoming), None)


def checklist_of(rules: Sequence[Mapping[str, Any]], warn_pct: float) -> list[CheckItem]:
    return [
        CheckItem(
            rule=str(rule["code"]),
            actual=rule["actual"],
            threshold=rule["threshold"],
            status=rule_status(rule["actual"], rule["threshold"], warn_pct),
        )
        for rule in rules
    ]


def warn_pct(cfg: Mapping[str, Any]) -> float:
    return float(cfg["scoring"]["warn_margin_pct"])


def r_mult(cfg: Mapping[str, Any]) -> Decimal:
    return Decimal(str(cfg["risk"]["t1_r_mult"]))


def money(value: float) -> Decimal:
    return Decimal(str(value))


def ep_levels(
    trigger: Decimal,
    stop: Decimal,
    prev_close: Decimal,
    expiry: date | None,
    cfg: Mapping[str, Any],
) -> Levels:
    """T1 = trigger + R × (trigger − stop). T2 = trigger + (day-1 high − prior close)."""
    multiple = r_mult(cfg)
    return Levels(
        trigger=trigger,
        stop_loss=stop,
        t1=trigger + multiple * (trigger - stop),
        t2=trigger + (trigger - prev_close),
        expiry=expiry,
    )


def dep_levels(
    trigger: Decimal,
    stop: Decimal,
    day1_high: Decimal,
    day1_prev_close: Decimal,
    expiry: date | None,
    cfg: Mapping[str, Any],
) -> Levels:
    """T2 uses the EP formula: trigger + (day-1 high − close before day 1)."""
    multiple = r_mult(cfg)
    return Levels(
        trigger=trigger,
        stop_loss=stop,
        t1=trigger + multiple * (trigger - stop),
        t2=trigger + (day1_high - day1_prev_close),
        expiry=expiry,
    )


def records(context: Context) -> dict[str, Any]:
    extra = context.extra
    return {
        "earnings": extra.get("earnings", []),
        "filings": extra.get("filings", []),
        "disclosures": extra.get("disclosures", []),
        "news": extra.get("news", []),
        "growth": extra.get("growth") or {},
        "classifier": extra.get("classifier", {}),
    }


def score_values(data: Mapping[str, Any], checks: Sequence[CheckItem]) -> dict[str, Any]:
    return {
        "surprise_score": data["surprise_score"],
        "guidance_raised": data["guidance_raised"],
        "big_growth": data["big_growth"],
        "checks": [item.status for item in checks],
    }


def history_frame(context: Context) -> pd.DataFrame:
    history = context.history
    if history.empty or "key" not in history.columns:
        return history.iloc[0:0]
    return history
