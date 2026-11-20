"""Sectors, sector RS thirds and cap tags (SPEC §5)."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any


def sector_for_sic(sic: str | int | None, table: Sequence[Mapping[str, Any]]) -> str | None:
    """First table row with from <= sic <= to wins; None when nothing matches."""
    if sic is None:
        return None
    try:
        code = int(str(sic).strip())
    except ValueError:
        return None
    for row in table:
        if int(row["from"]) <= code <= int(row["to"]):
            return str(row["sector"])
    return None


def sector_medians(
    rs_scores: Mapping[str, float], sectors: Mapping[str, str | None]
) -> dict[str, float]:
    grouped: dict[str, list[float]] = {}
    for key, score in rs_scores.items():
        sector = sectors.get(key)
        if sector is None or score is None:
            continue
        grouped.setdefault(sector, []).append(float(score))
    return {sector: float(statistics.median(values)) for sector, values in grouped.items()}


def sector_thirds(medians: Mapping[str, float]) -> dict[str, str]:
    """Top = best ceil(n/3), bottom = worst floor(n/3), middle = the rest (trader decision)."""
    ordered = sorted(medians, key=lambda s: (-medians[s], s))
    n = len(ordered)
    top, bottom = math.ceil(n / 3), math.floor(n / 3)
    out: dict[str, str] = {}
    for i, sector in enumerate(ordered):
        if i < top:
            out[sector] = "top"
        elif i >= n - bottom:
            out[sector] = "bottom"
        else:
            out[sector] = "middle"
    return out


def cap_tag(market_cap: Decimal | None, small_max: Decimal, large_min: Decimal) -> str | None:
    """SMALL < $2B, MID $2-10B, LARGE > $10B."""
    if market_cap is None:
        return None
    if market_cap < small_max:
        return "SMALL"
    if market_cap > large_min:
        return "LARGE"
    return "MID"
