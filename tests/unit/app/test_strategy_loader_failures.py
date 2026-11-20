"""Loader startup failures not covered by the first tests (T3 review finding 2)."""

from __future__ import annotations

import pytest

from scanner.app.strategy_loader import load_registry, plugin_config
from scanner.core.strategies.registry import StrategyConfigError


def test_strategy_key_without_pack_fails_at_startup() -> None:
    cfg = {"strategies": {"brk": {"state": "PAPER"}}, "feeders": {}}
    with pytest.raises(StrategyConfigError, match="brk"):
        load_registry(cfg, base_package="tests.fixtures.plugin_pkg")


def test_config_section_that_is_not_a_mapping_fails() -> None:
    with pytest.raises(StrategyConfigError, match=r"dummy\.echo"):
        plugin_config({"dummy": {"echo": 5}}, "dummy.echo")
