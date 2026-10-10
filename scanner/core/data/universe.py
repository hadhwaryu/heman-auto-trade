"""Universe filter (SPEC §4): common stocks and ADRs on NYSE, Nasdaq, NYSE American with
prior close >= $10, ADV$ >= $20M and market cap >= $300M."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class UniverseRow:
    ticker: str
    prior_close: Decimal
    adv_dollars: Decimal | None
    market_cap: Decimal | None
    type: str
    exchange: str | None


@dataclass(frozen=True)
class UniverseRules:
    min_price: Decimal
    min_adv_dollars: Decimal
    min_market_cap: Decimal
    include_types: frozenset[str]
    exchanges: frozenset[str]

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any]) -> UniverseRules:
        u = cfg["universe"]
        return cls(
            min_price=Decimal(str(u["min_price"])),
            min_adv_dollars=Decimal(str(u["min_adv_dollars"])),
            min_market_cap=Decimal(str(u["min_market_cap"])),
            include_types=frozenset(u["include_types"]),
            # Allowed MICs: those whose mapped exchange name is listed in `exchanges`.
            exchanges=frozenset(
                mic for mic, name in u["exchange_mics"].items() if name in set(u["exchanges"])
            ),
        )


@dataclass(frozen=True)
class UniverseResult:
    members: tuple[str, ...]
    rejected: Mapping[str, tuple[str, ...]]


def rejection_reasons(row: UniverseRow, rules: UniverseRules) -> tuple[str, ...]:
    reasons: list[str] = []
    if row.type not in rules.include_types:
        reasons.append("type")
    if row.exchange not in rules.exchanges:
        reasons.append("exchange")
    if row.prior_close < rules.min_price:
        reasons.append("price")
    if row.adv_dollars is None or row.adv_dollars < rules.min_adv_dollars:
        reasons.append("adv_dollars")
    if row.market_cap is None or row.market_cap < rules.min_market_cap:
        reasons.append("market_cap")
    return tuple(reasons)


def filter_universe(rows: Iterable[UniverseRow], rules: UniverseRules) -> UniverseResult:
    members: list[str] = []
    rejected: dict[str, tuple[str, ...]] = {}
    for row in rows:
        reasons = rejection_reasons(row, rules)
        if reasons:
            rejected[row.ticker] = reasons
        else:
            members.append(row.ticker)
    return UniverseResult(tuple(members), rejected)
