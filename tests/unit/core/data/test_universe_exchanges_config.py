"""universe.exchanges is honored: removing a name drops its MIC (review finding 1, SPEC §4)."""

from __future__ import annotations

import copy
from decimal import Decimal

from scanner.app.config import load_config
from scanner.core.data.universe import UniverseRow, UniverseRules, filter_universe


def _row(exchange: str) -> UniverseRow:
    return UniverseRow("AAA", Decimal("50"), Decimal("1e9"), Decimal("1e10"), "CS", exchange)


def test_default_config_allows_the_three_spec_exchanges() -> None:
    rules = UniverseRules.from_config(load_config())
    assert rules.exchanges == frozenset({"XNYS", "XNAS", "XASE"})


def test_removing_an_exchange_name_alone_excludes_its_mic() -> None:
    cfg = copy.deepcopy(load_config())
    cfg["universe"]["exchanges"] = ["NYSE", "NASDAQ"]  # NYSE_AMERICAN removed; MIC map unchanged
    rules = UniverseRules.from_config(cfg)
    assert rules.exchanges == frozenset({"XNYS", "XNAS"})
    result = filter_universe([_row("XASE")], rules)
    assert result.rejected["AAA"] == ("exchange",)
