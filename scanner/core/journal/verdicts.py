"""Promotion and kill recommendations (SPEC §19). Pure."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any


def promotion_verdict(
    *,
    strategy_state: str,
    alert_count: int,
    expectancy_haircut: Decimal,
    non_parked_strategy_count: int,
    config: Mapping[str, Any],
    out_of_sample_expectancy: Decimal | None = None,
) -> str:
    if strategy_state != "SHADOW":
        return "hold"
    minimum = int(config["validation"]["min_alerts"])
    if alert_count < minimum or expectancy_haircut <= 0:
        return "hold"
    oos_n = int(config["validation"]["out_of_sample_strategy_count"])
    if non_parked_strategy_count >= oos_n and (
        out_of_sample_expectancy is None or out_of_sample_expectancy <= 0
    ):
        return "out_of_sample_hold"
    return "promote"


def kill_verdict(
    *,
    strategy_state: str,
    alert_count: int,
    expectancy_overall: Decimal,
    expectancy_full: Decimal,
    expectancy_half: Decimal,
    config: Mapping[str, Any],
) -> str:
    if strategy_state != "PAPER":
        return "hold"
    if alert_count < int(config["validation"]["min_alerts"]):
        return "hold"
    if expectancy_overall <= 0:
        return "park"
    if expectancy_full > 0 and expectancy_half > 0:
        return "keep"
    if expectancy_full > 0 and expectancy_half <= 0:
        return "full_only"
    return "park"


def confidence_simplify_verdict(
    *,
    alert_count: int,
    expectancy_high: Decimal,
    expectancy_medium: Decimal,
    config: Mapping[str, Any],
) -> str:
    if alert_count < int(config["validation"]["confidence_check_alerts"]):
        return "hold"
    if expectancy_high <= expectancy_medium:
        return "simplify_confidence"
    return "hold"


def l2_drop_verdict(
    *,
    verdict_count: int,
    expectancy_skip: Decimal,
    expectancy_confirm: Decimal,
    config: Mapping[str, Any],
) -> str:
    if verdict_count < int(config["validation"]["l2_check_verdicts"]):
        return "hold"
    if expectancy_skip >= expectancy_confirm:
        return "drop_l2"
    return "hold"


def defensive_loosen_verdict(*, defensive_breakout_expectancy: Decimal) -> str:
    if defensive_breakout_expectancy > 0:
        return "loosen_defensive"
    return "hold"
