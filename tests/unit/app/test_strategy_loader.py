"""T3 config-driven plugin loading (SPEC §6.2; PROGRESS 2026-10-07 · T3).

The dummy plugin lives in tests/fixtures/plugin_pkg/ and is loaded only through config,
proving a strategy can be added with zero changes outside its folder and config.
"""

from __future__ import annotations

import copy
import sys
from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd
import pytest

from scanner.app.config import load_config
from scanner.app.strategy_loader import load_registry, plugin_config
from scanner.core.strategies.base import (
    Context,
    FeederPlugin,
    State,
    StrategyPlugin,
)
from scanner.core.strategies.registry import (
    RunResult,
    StrategyConfigError,
    allocation_input,
    journal_input,
    run_all,
    shadow_counts,
)

FIX = "tests.fixtures.plugin_pkg"
AS_OF = date(2026, 10, 6)
FEATURES = pd.DataFrame({"ticker": ["AAA", "BBB", "CCC"], "close": [5.0, 12.5, 30.0]})


def _cfg(strategies: dict[str, Any], feeders: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "strategies": strategies,
        "dummy": {"echo": {"min_close": "10"}},
        "feeders": {} if feeders is None else feeders,
    }


def _ctx_for(cfg: dict[str, Any]) -> Any:
    def ctx_for(key: str) -> Context:
        return Context(as_of=AS_OF, market={}, history=pd.DataFrame(), cfg=plugin_config(cfg, key))

    return ctx_for


@pytest.fixture(autouse=True)
def _forget_exploding() -> Any:
    sys.modules.pop(f"{FIX}.dummy.exploding", None)
    yield
    sys.modules.pop(f"{FIX}.dummy.exploding", None)


# ================================================================ Done-when 1: dummy plugin
def test_dummy_plugin_added_by_config_only_reaches_allocation() -> None:
    cfg = _cfg({"dummy.echo": {"state": "PAPER"}}, feeders={"lister": {}})
    reg = load_registry(cfg, base_package=FIX)
    assert list(reg.plugins) == ["dummy.echo"]
    assert reg.states == {"dummy.echo": State.PAPER}
    assert isinstance(reg.plugins["dummy.echo"], StrategyPlugin)
    assert reg.plugins["dummy.echo"].code == "ECHO"

    res = run_all(reg, FEATURES, _ctx_for(cfg))
    # min_close "10" from its own config section: BBB 12.5, CCC 30.0 qualify; AAA 5.0 not
    got = allocation_input(res)
    assert sorted(c.ticker for c in got) == ["BBB", "CCC"]
    assert all(c.strategy == "dummy.echo" for c in got)
    assert sorted(c.ticker for c in journal_input(res)) == ["BBB", "CCC"]

    # the full interface works on the loaded plugin
    plugin = reg.plugins["dummy.echo"]
    bbb = next(c for c in got if c.ticker == "BBB")
    assert plugin.levels(bbb).trigger == Decimal("12.5")
    assert plugin.checklist(bbb)[0].status == "PASS"
    assert plugin.management_profile().renewable is False

    # the feeder from the same fixture package ran, display-only
    (feeder_cands,) = res.feeders.values()
    assert [c.ticker for c in feeder_cands] == ["AAA", "BBB", "CCC"]


def test_dummy_plugin_in_shadow_is_journaled_not_allocated() -> None:
    cfg = _cfg({"dummy.echo": {"state": "SHADOW"}})
    reg = load_registry(cfg, base_package=FIX)
    res = run_all(reg, FEATURES, _ctx_for(cfg))
    assert allocation_input(res) == []
    assert sorted(c.ticker for c in journal_input(res)) == ["BBB", "CCC"]
    assert shadow_counts(res) == {"dummy.echo": 2}


# ======================================== Done-when 3: PARKED never imported
def test_parked_strategy_is_never_imported() -> None:
    cfg = _cfg({"dummy.echo": {"state": "PAPER"}, "dummy.exploding": {"state": "PARKED"}})
    reg = load_registry(cfg, base_package=FIX)
    assert f"{FIX}.dummy.exploding" not in sys.modules
    assert "dummy.exploding" not in reg.plugins
    assert reg.by_state(State.PARKED) == ["dummy.exploding"]
    assert reg.running() == ["dummy.echo"]
    run_all(reg, FEATURES, _ctx_for(cfg))
    assert f"{FIX}.dummy.exploding" not in sys.modules


@pytest.mark.parametrize("state", ["PAPER", "SHADOW"])
def test_exploding_module_really_explodes_when_running(state: str) -> None:
    # Control for the test above: the module does fail when imported.
    with pytest.raises(Exception):  # noqa: B017 - any import failure proves the import happened
        load_registry(_cfg({"dummy.exploding": {"state": state}}), base_package=FIX)


def test_parked_missing_module_is_fine() -> None:
    # PARKED keeps its journal history but needs no code (§6.2).
    cfg = _cfg({"dummy.echo": {"state": "PAPER"}, "gone.away": {"state": "PARKED"}})
    reg = load_registry(cfg, base_package=FIX)
    assert reg.by_state(State.PARKED) == ["gone.away"]


# ======================================== Done-when 4: unknown states fail at startup
@pytest.mark.parametrize("state", ["paper", "ACTIVE", "", "Parked", None, "LIVE"])
def test_unknown_or_live_state_fails_before_any_import(state: Any) -> None:
    # dummy.exploding would raise RuntimeError if imported: the state check must come first.
    cfg = _cfg({"dummy.exploding": {"state": "PAPER"}, "dummy.echo": {"state": state}})
    with pytest.raises(StrategyConfigError):
        load_registry(cfg, base_package=FIX)
    assert f"{FIX}.dummy.exploding" not in sys.modules


def test_missing_state_key_fails_at_startup() -> None:
    with pytest.raises(StrategyConfigError):
        load_registry(_cfg({"dummy.echo": {}}), base_package=FIX)


def test_real_config_with_live_state_fails() -> None:
    cfg = copy.deepcopy(load_config())
    cfg["strategies"]["breakout.vcp"] = {"state": "LIVE"}
    with pytest.raises(StrategyConfigError):
        load_registry(cfg)


def test_real_config_with_unknown_state_fails() -> None:
    cfg = copy.deepcopy(load_config())
    cfg["strategies"]["breakout.brk"] = {"state": "ON"}
    with pytest.raises(StrategyConfigError):
        load_registry(cfg)


# ================================================================ loader failure paths
def test_missing_module_fails_naming_key() -> None:
    with pytest.raises(StrategyConfigError, match=r"dummy\.nosuch"):
        load_registry(_cfg({"dummy.nosuch": {"state": "PAPER"}}), base_package=FIX)


def test_missing_pack_fails_naming_key() -> None:
    with pytest.raises(StrategyConfigError, match=r"nopack\.echo"):
        load_registry(_cfg({"nopack.echo": {"state": "SHADOW"}}), base_package=FIX)


def test_module_without_plugin_fails_naming_key() -> None:
    with pytest.raises(StrategyConfigError, match=r"dummy\.noplugin"):
        load_registry(_cfg({"dummy.noplugin": {"state": "PAPER"}}), base_package=FIX)


def test_plugin_key_mismatch_fails() -> None:
    with pytest.raises(StrategyConfigError, match=r"dummy\.wrongkey"):
        load_registry(_cfg({"dummy.wrongkey": {"state": "PAPER"}}), base_package=FIX)


def test_plugin_not_satisfying_protocol_fails() -> None:
    with pytest.raises(StrategyConfigError, match=r"dummy\.incomplete"):
        load_registry(_cfg({"dummy.incomplete": {"state": "SHADOW"}}), base_package=FIX)


def test_feeder_not_satisfying_protocol_fails() -> None:
    with pytest.raises(StrategyConfigError, match="notfeeder"):
        load_registry(_cfg({}, feeders={"notfeeder": {}}), base_package=FIX)


def test_feeder_missing_plugin_fails() -> None:
    with pytest.raises(StrategyConfigError, match="noplugin"):
        load_registry(_cfg({}, feeders={"noplugin": {}}), base_package=FIX)


def test_feeder_missing_module_fails() -> None:
    with pytest.raises(StrategyConfigError, match="nosuchfeeder"):
        load_registry(_cfg({}, feeders={"nosuchfeeder": {}}), base_package=FIX)


# ================================================================ plugin_config
def test_plugin_config_returns_dotted_section() -> None:
    cfg = load_config()
    assert plugin_config(cfg, "breakout.brk") == cfg["breakout"]["brk"]
    assert plugin_config(cfg, "catalyst.ep2") == cfg["catalyst"]["ep2"]
    assert plugin_config(cfg, "feeders.movers") == cfg["feeders"]["movers"]
    assert plugin_config(_cfg({}), "dummy.echo") == {"min_close": "10"}


@pytest.mark.parametrize("key", ["breakout.nosuch", "nosuch.brk", "dummy.echo.extra.deep"])
def test_plugin_config_missing_fails(key: str) -> None:
    cfg = load_config()
    with pytest.raises(StrategyConfigError):
        plugin_config(cfg, key)


# ================================================================ real config + placeholders
STRATEGY_PLACEHOLDERS = [
    ("catalyst.ep2", "EP2", "Catalyst"),
    ("catalyst.dep", "DEP", "Catalyst"),
    ("breakout.brk", "BRK", "Base Breakout"),
    ("breakout.vcp", "VCP", "Base Breakout"),
    ("breakout.lbo", "LBO", "Base Breakout"),
]
FEEDER_PLACEHOLDERS = [("feeders.forming", "FORMING"), ("feeders.movers", "MOVERS")]
# Trader-pattern from T4 (T5 replaces catalyst placeholders by design): catalyst.ep2 and
# catalyst.dep are real plugins, so detect must not raise. Breakout metadata assertions
# in this file are unchanged. The T4 "still placeholders" raise-list is empty.


def test_real_config_loads_with_spec_states() -> None:
    reg = load_registry(load_config())
    assert reg.states == {
        "catalyst.ep2": State.PAPER,
        "catalyst.dep": State.PAPER,
        "breakout.brk": State.PAPER,
        "breakout.vcp": State.SHADOW,
        "breakout.lbo": State.SHADOW,
    }
    assert reg.by_state(State.PAPER) == ["catalyst.ep2", "catalyst.dep", "breakout.brk"]
    assert reg.by_state(State.SHADOW) == ["breakout.vcp", "breakout.lbo"]
    assert set(reg.plugins) == {k for k, _, _ in STRATEGY_PLACEHOLDERS}
    assert len(reg.feeders) == 2
    assert sorted(f.key for f in reg.feeders.values()) == ["feeders.forming", "feeders.movers"]
    assert all(isinstance(f, FeederPlugin) for f in reg.feeders.values())


@pytest.mark.parametrize(("key", "code", "pack"), STRATEGY_PLACEHOLDERS)
def test_strategy_placeholder_metadata(key: str, code: str, pack: str) -> None:
    plugin = load_registry(load_config()).plugins[key]
    assert isinstance(plugin, StrategyPlugin)
    assert (plugin.key, plugin.code, plugin.pack) == (key, code, pack)
    assert isinstance(plugin.version, str) and plugin.version


@pytest.mark.parametrize(("key", "code"), FEEDER_PLACEHOLDERS)
def test_feeder_placeholder(key: str, code: str) -> None:
    cfg = load_config()
    feeder = next(f for f in load_registry(cfg).feeders.values() if f.key == key)
    assert feeder.code == code


def test_real_registry_does_not_silently_scan() -> None:
    """Trader-pattern from T4 (T5 replaces catalyst placeholders by design).

    Running the real registry must not raise. This frame has no `in_universe` flag and
    no bars, so nothing qualifies; the point is that catalyst.ep2 and catalyst.dep scan
    for real instead of raising NotImplementedError.
    """
    cfg = load_config()
    extra = {
        "config": cfg,
        "upcoming_sessions": [],
        "earnings": [],
        "filings": [],
        "disclosures": [],
        "news": [],
        "growth": {},
        "classifier": {},
        "next_earnings": {},
        "ep_today": frozenset(),
        "recent_movers": frozenset(),
    }

    def ctx_for(key: str) -> Context:
        return Context(
            as_of=AS_OF,
            market={},
            history=pd.DataFrame(
                columns=["date", "key", "ticker", "open", "high", "low", "close", "volume"]
            ),
            cfg=plugin_config(cfg, key),
            extra=extra,
        )

    result = run_all(load_registry(cfg), FEATURES, ctx_for)
    assert isinstance(result, RunResult)
