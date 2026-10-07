"""DEMO ONLY (T0 gate demo, never merged): a weakly-asserted money module."""

from __future__ import annotations

from decimal import ROUND_FLOOR, Decimal


def demo_shares(risk_dollars: Decimal, per_share_risk: Decimal) -> int:
    if per_share_risk <= 0:
        return 0
    shares = (risk_dollars / per_share_risk).to_integral_value(rounding=ROUND_FLOOR)
    return int(shares)


def demo_cap(equity: Decimal, limit: Decimal, cap_pct: Decimal) -> int:
    if limit <= 0:
        return 0
    value = equity * cap_pct / Decimal(100) / limit
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def demo_min(*values: int) -> int:
    smallest = values[0]
    for value in values[1:]:
        if value < smallest:
            smallest = value
    return max(smallest, 0)
