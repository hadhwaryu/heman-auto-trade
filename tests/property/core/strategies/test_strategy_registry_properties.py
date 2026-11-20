"""T3 properties: SHADOW never reaches tickets or allocation; one ticket per ticker (§6.2, §10)."""

from __future__ import annotations

import random
from collections import Counter
from datetime import date

import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from scanner.core.strategies.base import Candidate, State
from scanner.core.strategies.registry import (
    Registry,
    allocation_input,
    journal_input,
    resolve_conflicts,
    run_all,
    shadow_counts,
)
from tests.fakes.strategies import SpyPlugin, cand_key, make_context

FEATURES = pd.DataFrame({"ticker": ["AAA"], "close": [1.0]})
TICKERS = st.sampled_from(["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"])
RUN_STATES = st.sampled_from([State.PAPER, State.SHADOW, State.PARKED])


@st.composite
def plugin_sets(draw: st.DrawFn) -> list[tuple[str, State, list[str]]]:
    n = draw(st.integers(min_value=0, max_value=8))
    keys = draw(
        st.lists(
            st.from_regex(r"[a-z]{1,4}\.[a-z]{1,4}", fullmatch=True),
            min_size=n,
            max_size=n,
            unique=True,
        )
    )
    return [(k, draw(RUN_STATES), draw(st.lists(TICKERS, max_size=5))) for k in keys]


@given(plugin_sets())
def test_shadow_never_reaches_allocation(spec: list[tuple[str, State, list[str]]]) -> None:
    plugins = {k: SpyPlugin(k, tickers) for k, _, tickers in spec}
    states = {k: s for k, s, _ in spec}
    res = run_all(Registry(plugins=plugins, states=states), FEATURES, make_context)

    def expected(*wanted: State) -> list[tuple[str, str, date]]:
        return sorted((k, t, make_context().as_of) for k, s, ts in spec if s in wanted for t in ts)

    paper_keys = {k for k, s, _ in spec if s is State.PAPER}
    shadow_keys = {k for k, s, _ in spec if s is State.SHADOW}

    alloc = allocation_input(res)
    # allocation = exactly the PAPER plugins' candidates (multiset), nothing from SHADOW
    assert sorted(map(cand_key, alloc)) == expected(State.PAPER)
    assert all(c.strategy in paper_keys for c in alloc)
    assert not any(c.strategy in shadow_keys for c in alloc)

    # journal = PAPER + SHADOW (every alert is journaled and simulated, §18.1)
    assert sorted(map(cand_key, journal_input(res))) == expected(State.PAPER, State.SHADOW)

    # SHADOW counts per key
    want_counts = Counter({k: len(ts) for k, s, ts in spec if s is State.SHADOW})
    got_counts = shadow_counts(res)
    assert {k: v for k, v in got_counts.items() if v} == {k: v for k, v in want_counts.items() if v}
    assert set(got_counts) <= shadow_keys

    # each running plugin called exactly once; PARKED never called and contributes nothing
    for k, s, _ in spec:
        assert len(plugins[k].calls) == (0 if s is State.PARKED else 1)
    parked_keys = {k for k, s, _ in spec if s is State.PARKED}
    assert not any(c.strategy in parked_keys for c in journal_input(res))


# ---------------------------------------------------------------- resolve_conflicts
@st.composite
def conflict_sets(draw: st.DrawFn) -> tuple[list[Candidate], dict[str, int]]:
    strategies = ["a.one", "b.two", "c.three", "d.four", "e.five"]
    pairs = draw(
        st.lists(st.tuples(TICKERS, st.sampled_from(strategies)), unique=True, max_size=20)
    )
    ranks = {s: draw(st.integers(min_value=0, max_value=3)) for s in strategies}
    return [Candidate(t, s, date(2026, 10, 6)) for t, s in pairs], ranks


@given(conflict_sets(), st.randoms(use_true_random=False))
def test_resolve_one_winner_per_ticker(
    data: tuple[list[Candidate], dict[str, int]], rnd: random.Random
) -> None:
    cands, ranks = data

    def rank(c: Candidate) -> int:
        return ranks[c.strategy]

    winners, losers = resolve_conflicts(cands, rank)

    # unique tickers; every input ticker represented exactly once
    win_tickers = [w.ticker for w in winners]
    assert len(win_tickers) == len(set(win_tickers))
    assert set(win_tickers) == {c.ticker for c in cands}

    # winners ordered by first appearance of their ticker
    first_seen = list(dict.fromkeys(c.ticker for c in cands))
    assert win_tickers == first_seen

    by_ticker: dict[str, list[Candidate]] = {}
    for c in cands:
        by_ticker.setdefault(c.ticker, []).append(c)

    for w in winners:
        group = by_ticker[w.ticker]
        assert w in group
        # highest rank, ties to the smallest strategy key
        best = min(group, key=lambda c: (-rank(c), c.strategy))
        assert w.strategy == best.strategy
        others = sorted(c.strategy for c in group if c is not w)
        if others:
            assert losers[w.ticker] == others
        else:
            assert w.ticker not in losers

    assert set(losers) == {t for t, g in by_ticker.items() if len(g) > 1}

    # deterministic: the chosen winner per ticker does not depend on input order
    shuffled = list(cands)
    rnd.shuffle(shuffled)
    w2, l2 = resolve_conflicts(shuffled, rank)
    assert {w.ticker: w.strategy for w in w2} == {w.ticker: w.strategy for w in winners}
    assert l2 == losers
