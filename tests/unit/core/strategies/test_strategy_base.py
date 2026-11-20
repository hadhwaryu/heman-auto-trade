"""T3 plugin interface types (SPEC §6.1; Decimal money §11; ✅/⚠️ only §9)."""

from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd
import pytest

from scanner.core.strategies.base import (
    Candidate,
    CheckItem,
    Context,
    FeederPlugin,
    Levels,
    Profile,
    ScoreInputs,
    State,
    StrategyPlugin,
)

D = date(2026, 10, 6)


# ---------------------------------------------------------------- State (§6.2)
def test_state_has_exactly_the_four_spec_states() -> None:
    assert {s.name for s in State} == {"SHADOW", "PAPER", "LIVE", "PARKED"}


@pytest.mark.parametrize("name", ["SHADOW", "PAPER", "LIVE", "PARKED"])
def test_state_value_equals_its_config_spelling(name: str) -> None:
    assert State(name) == name
    assert State[name].value == name


# ---------------------------------------------------------------- Candidate
def test_candidate_fields_and_default_data() -> None:
    c = Candidate(ticker="QBRK", strategy="breakout.brk", as_of=D)
    assert (c.ticker, c.strategy, c.as_of) == ("QBRK", "breakout.brk", D)
    assert dict(c.data) == {}


def test_candidate_default_data_not_shared_mutable() -> None:
    a = Candidate(ticker="A", strategy="x.y", as_of=D)
    b = Candidate(ticker="B", strategy="x.y", as_of=D)
    assert dict(a.data) == {} and dict(b.data) == {}
    if isinstance(a.data, dict):
        a.data["k"] = 1  # a mutable default must not leak into other instances
        assert dict(b.data) == {}


def test_candidate_is_frozen() -> None:
    c = Candidate(ticker="A", strategy="x.y", as_of=D)
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.ticker = "B"  # type: ignore[misc]


# ---------------------------------------------------------------- Levels (money is Decimal)
def _levels(**over: Any) -> Levels:
    kw: dict[str, Any] = {
        "trigger": Decimal("58.18"),
        "stop_loss": Decimal("55.52"),
        "t1": Decimal("63.50"),
        "t2": Decimal("69.75"),
        "expiry": date(2026, 10, 9),
    }
    kw.update(over)
    return Levels(**kw)


def test_levels_accepts_decimals() -> None:
    lv = _levels()
    assert lv.trigger == Decimal("58.18")
    assert lv.stop_loss == Decimal("55.52")
    assert lv.t1 == Decimal("63.50")
    assert lv.t2 == Decimal("69.75")
    assert lv.expiry == date(2026, 10, 9)


def test_levels_targets_and_expiry_may_be_none() -> None:
    lv = _levels(t1=None, t2=None, expiry=None)
    assert lv.t1 is None and lv.t2 is None and lv.expiry is None


@pytest.mark.parametrize("field", ["trigger", "stop_loss", "t1", "t2"])
def test_levels_float_price_raises_type_error(field: str) -> None:
    with pytest.raises(TypeError):
        _levels(**{field: 58.18})


@pytest.mark.parametrize("field", ["trigger", "stop_loss"])
def test_levels_required_prices_cannot_be_none(field: str) -> None:
    with pytest.raises(TypeError):
        _levels(**{field: None})


def test_levels_is_frozen() -> None:
    lv = _levels()
    with pytest.raises(dataclasses.FrozenInstanceError):
        lv.trigger = Decimal("1")  # type: ignore[misc]


# ---------------------------------------------------------------- CheckItem (✅/⚠️ only)
@pytest.mark.parametrize("status", ["PASS", "WARN"])
def test_checkitem_accepts_pass_and_warn(status: str) -> None:
    item = CheckItem(rule="ADR%", actual=Decimal("4.0"), threshold=Decimal("4"), status=status)
    assert item.status == status
    assert item.rule == "ADR%"


@pytest.mark.parametrize("status", ["FAIL", "pass", "warn", "", "❌", "✅", "OK", "REJECT"])
def test_checkitem_rejects_other_status(status: str) -> None:
    with pytest.raises(ValueError):
        CheckItem(rule="ADR%", actual=1, threshold=2, status=status)


# ---------------------------------------------------------------- ScoreInputs / Profile / Context
def test_score_inputs_default_empty() -> None:
    assert dict(ScoreInputs().values) == {}
    assert dict(ScoreInputs(values={"rs_rank": 91}).values) == {"rs_rank": 91}


def test_profile_fields() -> None:
    p = Profile(trail="EMA21", sell_half="DAY3", renewable=True, max_sessions=None)
    assert (p.trail, p.sell_half, p.renewable, p.max_sessions) == ("EMA21", "DAY3", True, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.renewable = False  # type: ignore[misc]


def test_context_fields_and_default_extra() -> None:
    hist = pd.DataFrame({"close": [1.0]})
    ctx = Context(as_of=D, market={"level": "FULL"}, history=hist, cfg={"min_adr_pct": 4})
    assert ctx.as_of == D
    assert ctx.market["level"] == "FULL"
    assert ctx.history is hist
    assert ctx.cfg["min_adr_pct"] == 4
    assert dict(ctx.extra) == {}


# ---------------------------------------------------------------- Protocols (runtime checkable)
class _Full:
    key = "x.full"
    code = "FULL"
    pack = "X"
    version = "1"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        return []

    def levels(self, candidate: Candidate) -> Levels:
        return _levels()

    def checklist(self, candidate: Candidate) -> list[CheckItem]:
        return []

    def score_inputs(self, candidate: Candidate) -> ScoreInputs:
        return ScoreInputs()

    def management_profile(self) -> Profile:
        return Profile(trail="EMA9", sell_half="T1", renewable=False, max_sessions=1)


class _NoLevels:
    key = "x.nolevels"
    code = "NL"
    pack = "X"
    version = "1"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        return []


class _Feeder:
    key = "feeders.f"
    code = "F"

    def detect(self, features: pd.DataFrame, context: Context) -> list[Candidate]:
        return []


def test_full_plugin_satisfies_strategy_protocol() -> None:
    assert isinstance(_Full(), StrategyPlugin)


def test_missing_methods_fail_strategy_protocol() -> None:
    assert not isinstance(_NoLevels(), StrategyPlugin)


@pytest.mark.parametrize("missing", ["key", "code", "pack", "version"])
def test_missing_metadata_fails_strategy_protocol(missing: str) -> None:
    cls = type("Partial", (), {k: v for k, v in vars(_Full).items() if k != missing})
    assert not isinstance(cls(), StrategyPlugin)


def test_feeder_protocol() -> None:
    assert isinstance(_Feeder(), FeederPlugin)
    assert isinstance(_Full(), FeederPlugin)  # a strategy also has key/code/detect
    assert not isinstance(object(), FeederPlugin)
