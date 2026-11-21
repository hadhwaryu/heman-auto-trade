"""Point-in-time replay universe helpers (SPEC §18.3). Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any


def replay_universe_report(
    *,
    session: date,
    members: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
) -> dict[str, Any]:
    """Filter one session's grouped members with that day's price and ADV$.

    Market-cap uses the supplied (current) values and is labeled
    non-point-in-time in the report.
    """
    min_price = Decimal(str(config["universe"]["min_price"]))
    min_adv = Decimal(str(config["universe"]["min_adv_dollars"]))
    min_cap = Decimal(str(config["universe"]["min_market_cap"]))
    kept: list[dict[str, Any]] = []
    for row in members:
        prior = Decimal(str(row["prior_close"]))
        adv = Decimal(str(row["adv_dollars"]))
        cap = Decimal(str(row["market_cap"]))
        if prior < min_price:
            continue
        if adv < min_adv:
            continue
        if cap < min_cap:
            continue
        kept.append(dict(row))
    return {
        "session": session,
        "members": kept,
        "market_cap_filter": "non-point-in-time",
    }
