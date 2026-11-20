"""T5 replaced the last placeholders. No configured strategy may still pretend it cannot scan."""

from __future__ import annotations

from scanner.app.config import load_config
from scanner.app.strategy_loader import load_registry
from scanner.core.strategies.base import Profile, StrategyPlugin
from scanner.core.strategies.placeholder import PLACEHOLDER_VERSION

REG = load_registry(load_config())


def test_no_configured_strategy_is_still_a_placeholder() -> None:
    assert REG.plugins
    for key, plugin in REG.plugins.items():
        assert isinstance(plugin, StrategyPlugin)
        assert plugin.version != PLACEHOLDER_VERSION, key
        profile = plugin.management_profile()
        assert isinstance(profile, Profile)
        assert profile.trail
        assert profile.sell_half
