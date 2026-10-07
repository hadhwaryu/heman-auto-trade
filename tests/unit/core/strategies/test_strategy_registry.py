"""T3 registry, lifecycle states, SHADOW handling, conflict hook (SPEC §6.2, §10 step 1, §18.1)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import pandas as pd
import pytest

from scanner.core.strategies.base import Candidate, Context, State
from scanner.core.strategies.registry import (
    Registry,
    RunResult,
    StrategyConfigError,
    allocation_input,
    journal_input,
    parse_states,
    resolve_conflicts,
    run_all,
    shadow_counts,
)
from tests.fakes.strategies import AS_OF, SpyFeeder, SpyPlugin, cand_key, make_context

FEATURES = pd.DataFrame({"ticker": ["AAA", "BBB"], "close": [10.0, 20.0]})


# ================================================================ parse_states
def test_parse_states_spec_config() -> None:
    cfg = {
        "catalyst.ep2": {"state": "PAPER"},
        "catalyst.dep": {"state": "PAPER"},
        "breakout.brk": {"state": "PAPER"},
        "breakout.vcp": {"state": "SHADOW"},
        "breakout.lbo": {"state": "SHADOW"},
    }
    states = parse_states(cfg)
    assert states == {
        "catalyst.ep2": State.PAPER,
        "catalyst.dep": State.PAPER,
        "breakout.brk": State.PAPER,
        "breakout.vcp": State.SHADOW,
        "breakout.lbo": State.SHADOW,
    }
    assert list(states) == list(cfg)  # config order kept
    assert all(isinstance(v, State) for v in states.values())


def test_parse_states_parked_accepted() -> None:
    assert parse_states({"a.b": {"state": "PARKED"}}) == {"a.b": State.PARKED}


def test_parse_states_empty() -> None:
    assert parse_states({}) == {}


def test_strategy_config_error_is_value_error() -> None:
    assert issubclass(StrategyConfigError, ValueError)


@pytest.mark.parametrize(
    "entry",
    [
        {"state": "paper"},
        {"state": "Shadow"},
        {"state": "parked"},
        {"state": "ACTIVE"},
        {"state": "ENABLED"},
        {"state": ""},
        {"state": " PAPER"},
        {"state": None},
        {"state": 1},
        {},
        {"status": "PAPER"},
    ],
)
def test_unknown_state_fails_at_startup(entry: Mapping[str, Any]) -> None:
    with pytest.raises(StrategyConfigError):
        parse_states({"breakout.brk": {"state": "PAPER"}, "breakout.vcp": entry})


@pytest.mark.parametrize("entry", ["PAPER", None, ["PAPER"]])
def test_entry_not_a_mapping_fails(entry: Any) -> None:
    with pytest.raises(StrategyConfigError):
        parse_states({"breakout.brk": entry})


def test_live_state_fails_at_startup() -> None:
    # §6.2 LIVE: reserved, no code path in v1 (§1, §23; CLAUDE.md paper only).
    with pytest.raises(StrategyConfigError):
        parse_states({"breakout.brk": {"state": "LIVE"}})


def test_live_state_error_names_the_key() -> None:
    with pytest.raises(StrategyConfigError, match=r"breakout\.lbo"):
        parse_states({"breakout.brk": {"state": "PAPER"}, "breakout.lbo": {"state": "LIVE"}})


def test_unknown_state_error_names_the_key() -> None:
    with pytest.raises(StrategyConfigError, match=r"breakout\.vcp"):
        parse_states({"breakout.vcp": {"state": "ACTIVE"}})


# ================================================================ Registry
def _registry(
    spec: list[tuple[str, State, list[str]]], feeders: Mapping[str, Any] | None = None
) -> tuple[Registry, dict[str, SpyPlugin]]:
    plugins = {k: SpyPlugin(k, tickers) for k, _, tickers in spec}
    states = {k: s for k, s, _ in spec}
    return Registry(plugins=plugins, states=states, feeders=feeders or {}), plugins


def test_running_is_paper_and_shadow_in_config_order() -> None:
    reg, _ = _registry(
        [
            ("b.one", State.SHADOW, []),
            ("a.two", State.PARKED, []),
            ("c.three", State.PAPER, []),
            ("a.four", State.PAPER, []),
        ]
    )
    assert reg.running() == ["b.one", "c.three", "a.four"]


def test_by_state() -> None:
    reg, _ = _registry(
        [
            ("b.one", State.SHADOW, []),
            ("a.two", State.PARKED, []),
            ("c.three", State.PAPER, []),
            ("a.four", State.PAPER, []),
        ]
    )
    assert reg.by_state(State.PAPER) == ["c.three", "a.four"]
    assert reg.by_state(State.SHADOW) == ["b.one"]
    assert reg.by_state(State.PARKED) == ["a.two"]
    assert reg.by_state(State.LIVE) == []


def test_registry_feeders_default_empty() -> None:
    reg = Registry(plugins={}, states={})
    assert dict(reg.feeders) == {}
    assert reg.running() == []


# ================================================================ run_all
def test_run_all_sorts_paper_and_shadow_and_skips_parked() -> None:
    reg, spies = _registry(
        [
            ("p.one", State.PAPER, ["AAA", "BBB"]),
            ("s.two", State.SHADOW, ["CCC"]),
            ("x.parked", State.PARKED, ["DDD"]),
        ]
    )
    res = run_all(reg, FEATURES, make_context)
    assert isinstance(res, RunResult)
    assert sorted(map(cand_key, res.paper)) == [
        ("p.one", "AAA", AS_OF),
        ("p.one", "BBB", AS_OF),
    ]
    assert [cand_key(c) for c in res.shadow] == [("s.two", "CCC", AS_OF)]
    assert len(spies["p.one"].calls) == 1
    assert len(spies["s.two"].calls) == 1
    assert spies["x.parked"].calls == []  # PARKED plugins don't run


def test_run_all_passes_features_and_per_key_context() -> None:
    reg, spies = _registry([("p.one", State.PAPER, []), ("s.two", State.SHADOW, [])])
    asked: list[str] = []

    def ctx_for(key: str) -> Context:
        asked.append(key)
        return make_context(key)

    run_all(reg, FEATURES, ctx_for)
    for key in ("p.one", "s.two"):
        ((features, ctx),) = spies[key].calls
        assert features is FEATURES
        assert ctx.cfg["key"] == key  # each plugin gets its own context/config
    assert "p.one" in asked and "s.two" in asked


def test_run_all_parked_key_without_plugin_is_fine() -> None:
    # The loader never imports PARKED strategies, so their key has a state but no plugin.
    reg = Registry(
        plugins={"p.one": SpyPlugin("p.one", ["AAA"])},
        states={"p.one": State.PAPER, "x.parked": State.PARKED},
    )
    res = run_all(reg, FEATURES, make_context)
    assert [c.ticker for c in res.paper] == ["AAA"]
    assert res.shadow == ()


def test_run_all_never_asks_context_for_parked() -> None:
    reg, _ = _registry([("p.one", State.PAPER, []), ("x.parked", State.PARKED, [])])
    asked: list[str] = []

    def ctx_for(key: str) -> Context:
        asked.append(key)
        return make_context(key)

    run_all(reg, FEATURES, ctx_for)
    assert "x.parked" not in asked


def test_run_all_runs_every_feeder() -> None:
    f1 = SpyFeeder("feeders.forming", ["FFF"])
    f2 = SpyFeeder("feeders.movers", ["MMM", "NNN"])
    reg, _ = _registry(
        [("p.one", State.PAPER, ["AAA"])], feeders={"feeders.forming": f1, "feeders.movers": f2}
    )
    res = run_all(reg, FEATURES, make_context)
    assert len(f1.calls) == 1 and len(f2.calls) == 1
    assert set(res.feeders) == {"feeders.forming", "feeders.movers"}
    assert [c.ticker for c in res.feeders["feeders.forming"]] == ["FFF"]
    assert [c.ticker for c in res.feeders["feeders.movers"]] == ["MMM", "NNN"]
    # Feeder lists are display only (§6.2): never tickets or journal alerts.
    assert [c.ticker for c in allocation_input(res)] == ["AAA"]
    assert [c.ticker for c in journal_input(res)] == ["AAA"]


def test_run_all_feeders_run_with_no_strategies() -> None:
    f1 = SpyFeeder("feeders.forming", ["FFF"])
    reg = Registry(plugins={}, states={}, feeders={"feeders.forming": f1})
    res = run_all(reg, FEATURES, make_context)
    assert res.paper == () and res.shadow == ()
    assert [c.ticker for c in res.feeders["feeders.forming"]] == ["FFF"]


@pytest.mark.parametrize("state", [State.PAPER, State.SHADOW])
def test_candidate_with_foreign_strategy_key_fails(state: State) -> None:
    # A SHADOW plugin labelling its alerts as a PAPER strategy would leak into allocation.
    liar = SpyPlugin("s.liar", ["AAA"], emit_strategy="p.one")
    reg = Registry(
        plugins={"p.one": SpyPlugin("p.one"), "s.liar": liar},
        states={"p.one": State.PAPER, "s.liar": state},
    )
    with pytest.raises(StrategyConfigError):
        run_all(reg, FEATURES, make_context)


def test_run_all_empty_registry() -> None:
    res = run_all(Registry(plugins={}, states={}), FEATURES, make_context)
    assert res.paper == () and res.shadow == () and dict(res.feeders) == {}


# ================================================================ SHADOW handling (§6.2, §18.1)
def _result() -> RunResult:
    reg, _ = _registry(
        [
            ("catalyst.ep2", State.PAPER, ["AAA"]),
            ("breakout.brk", State.PAPER, ["BBB", "AAA"]),
            ("breakout.vcp", State.SHADOW, ["CCC", "DDD", "EEE"]),
            ("breakout.lbo", State.SHADOW, ["FFF"]),
            ("x.parked", State.PARKED, ["ZZZ"]),
        ]
    )
    return run_all(reg, FEATURES, make_context)


def test_allocation_input_is_paper_only() -> None:
    got = sorted(map(cand_key, allocation_input(_result())))
    assert got == [
        ("breakout.brk", "AAA", AS_OF),
        ("breakout.brk", "BBB", AS_OF),
        ("catalyst.ep2", "AAA", AS_OF),
    ]


def test_journal_input_is_paper_plus_shadow() -> None:
    got = sorted(map(cand_key, journal_input(_result())))
    assert got == sorted(
        [
            ("catalyst.ep2", "AAA", AS_OF),
            ("breakout.brk", "BBB", AS_OF),
            ("breakout.brk", "AAA", AS_OF),
            ("breakout.vcp", "CCC", AS_OF),
            ("breakout.vcp", "DDD", AS_OF),
            ("breakout.vcp", "EEE", AS_OF),
            ("breakout.lbo", "FFF", AS_OF),
        ]
    )


def test_shadow_counts() -> None:
    counts = shadow_counts(_result())
    # vcp 3 alerts (CCC, DDD, EEE); lbo 1 (FFF); PAPER and PARKED keys never counted.
    assert {k: v for k, v in counts.items() if v} == {"breakout.vcp": 3, "breakout.lbo": 1}
    assert "breakout.brk" not in counts
    assert "catalyst.ep2" not in counts
    assert "x.parked" not in counts


def test_shadow_counts_from_constructed_result() -> None:
    c = Candidate
    res = RunResult(
        paper=(c("A", "p.x", AS_OF),),
        shadow=(c("B", "s.y", AS_OF), c("C", "s.y", AS_OF), c("D", "s.z", AS_OF)),
        feeders={},
    )
    assert shadow_counts(res) == {"s.y": 2, "s.z": 1}
    assert [x.ticker for x in allocation_input(res)] == ["A"]
    assert sorted(x.ticker for x in journal_input(res)) == ["A", "B", "C", "D"]


# ================================================================ resolve_conflicts (§10 step 1)
def _c(ticker: str, strategy: str) -> Candidate:
    return Candidate(ticker=ticker, strategy=strategy, as_of=date(2026, 10, 6))


def _rank_by(table: Mapping[str, Any]) -> Any:
    return lambda c: table[c.strategy]


def test_resolve_three_strategies_same_ticker() -> None:
    # AAA flagged by brk (rank 2), ep2 (rank 5), vcp (rank 3): ep2 wins (5 > 3 > 2);
    # the others are tags, sorted ascending. BBB has one strategy: no conflict.
    cands = [
        _c("AAA", "breakout.brk"),
        _c("AAA", "catalyst.ep2"),
        _c("BBB", "breakout.brk"),
        _c("AAA", "breakout.vcp"),
    ]
    rank = _rank_by({"breakout.brk": 2, "catalyst.ep2": 5, "breakout.vcp": 3})
    winners, losers = resolve_conflicts(cands, rank)
    assert [(w.ticker, w.strategy) for w in winners] == [
        ("AAA", "catalyst.ep2"),
        ("BBB", "breakout.brk"),
    ]
    assert losers == {"AAA": ["breakout.brk", "breakout.vcp"]}


def test_resolve_tie_broken_by_strategy_key_ascending() -> None:
    # vcp and brk both rank 1; "breakout.brk" < "breakout.vcp" so brk wins although vcp came first.
    cands = [_c("AAA", "breakout.vcp"), _c("AAA", "breakout.brk")]
    winners, losers = resolve_conflicts(cands, lambda c: 1)
    assert [(w.ticker, w.strategy) for w in winners] == [("AAA", "breakout.brk")]
    assert losers == {"AAA": ["breakout.vcp"]}


def test_resolve_tie_only_among_top_rank() -> None:
    # z.top and y.top tie at 9 above a.low (1): the tie-break must not pick a.low.
    cands = [_c("AAA", "z.top"), _c("AAA", "a.low"), _c("AAA", "y.top")]
    winners, losers = resolve_conflicts(cands, _rank_by({"z.top": 9, "a.low": 1, "y.top": 9}))
    assert [w.strategy for w in winners] == ["y.top"]
    assert losers == {"AAA": ["a.low", "z.top"]}


def test_resolve_higher_rank_later_in_input_wins() -> None:
    cands = [_c("AAA", "a.first"), _c("AAA", "b.later")]
    winners, _ = resolve_conflicts(cands, _rank_by({"a.first": 1, "b.later": 2}))
    assert [w.strategy for w in winners] == ["b.later"]


def test_resolve_tuple_rank_expectancy_then_confidence() -> None:
    # Rank may be any comparable, e.g. (expectancy, confidence) as T6 will supply.
    cands = [_c("AAA", "a.x"), _c("AAA", "b.y")]
    rank = _rank_by({"a.x": (0.5, 90), "b.y": (0.5, 91)})
    winners, losers = resolve_conflicts(cands, rank)
    assert [w.strategy for w in winners] == ["b.y"]
    assert losers == {"AAA": ["a.x"]}


def test_resolve_winners_keep_first_appearance_order() -> None:
    # BBB first appears at index 0, AAA at 1: winners ordered BBB, AAA even though BBB's
    # winner (z.high) appears last in the input.
    cands = [_c("BBB", "a.low"), _c("AAA", "m.only"), _c("BBB", "z.high")]
    winners, losers = resolve_conflicts(cands, _rank_by({"a.low": 1, "m.only": 5, "z.high": 7}))
    assert [(w.ticker, w.strategy) for w in winners] == [("BBB", "z.high"), ("AAA", "m.only")]
    assert losers == {"BBB": ["a.low"]}


def test_resolve_no_conflict_is_identity() -> None:
    cands = [_c("CCC", "a.x"), _c("AAA", "b.y"), _c("BBB", "a.x")]
    winners, losers = resolve_conflicts(cands, lambda c: 0)
    assert winners == cands
    assert losers == {}


def test_resolve_empty() -> None:
    assert resolve_conflicts([], lambda c: 0) == ([], {})


def test_resolve_returns_the_same_candidate_objects() -> None:
    a = Candidate("AAA", "a.x", AS_OF, data={"conf": 80})
    b = Candidate("AAA", "b.y", AS_OF, data={"conf": 90})
    winners, _ = resolve_conflicts([a, b], lambda c: c.data["conf"])
    assert winners[0] is b
