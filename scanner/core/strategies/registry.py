"""Strategy registry and lifecycle (SPEC §6.2). Pure: plugins are passed in."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from scanner.core.strategies.base import Candidate, Context, FeederPlugin, State, StrategyPlugin

RUNNING_STATES = (State.PAPER, State.SHADOW)


class StrategyConfigError(ValueError):
    """The strategies config or a plugin is invalid; the system refuses to start."""


def parse_states(cfg_strategies: Mapping[str, Any]) -> dict[str, State]:
    states: dict[str, State] = {}
    for key, entry in cfg_strategies.items():
        if not isinstance(entry, Mapping) or "state" not in entry:
            raise StrategyConfigError(f"strategy {key}: entry must be {{state: <STATE>}}")
        raw = entry["state"]
        if not isinstance(raw, str) or raw not in State.__members__:
            raise StrategyConfigError(f"strategy {key}: unknown state {raw!r}")
        state = State(raw)
        if state is State.LIVE:
            raise StrategyConfigError(f"strategy {key}: LIVE has no code path in v1")
        states[str(key)] = state
    return states


@dataclass(frozen=True)
class Registry:
    plugins: Mapping[str, StrategyPlugin]
    states: Mapping[str, State]
    feeders: Mapping[str, FeederPlugin] = field(default_factory=dict)

    def running(self) -> list[str]:
        return [k for k, s in self.states.items() if s in RUNNING_STATES]

    def by_state(self, state: State) -> list[str]:
        return [k for k, s in self.states.items() if s is state]


@dataclass(frozen=True)
class RunResult:
    paper: tuple[Candidate, ...]
    shadow: tuple[Candidate, ...]
    feeders: Mapping[str, tuple[Candidate, ...]]


def run_all(
    registry: Registry, features: pd.DataFrame, context_for: Callable[[str], Context]
) -> RunResult:
    """Run every PAPER and SHADOW plugin once and every feeder; PARKED never runs."""
    paper: list[Candidate] = []
    shadow: list[Candidate] = []
    for key in registry.running():
        found = registry.plugins[key].detect(features, context_for(key))
        foreign = [c for c in found if c.strategy != key]
        if foreign:
            raise StrategyConfigError(
                f"strategy {key} emitted candidates labelled {foreign[0].strategy!r}"
            )
        (paper if registry.states[key] is State.PAPER else shadow).extend(found)
    feeders = {
        key: tuple(feeder.detect(features, context_for(key)))
        for key, feeder in registry.feeders.items()
    }
    return RunResult(tuple(paper), tuple(shadow), feeders)


def allocation_input(result: RunResult) -> list[Candidate]:
    """PAPER candidates only: SHADOW never reaches tickets or allocation (§6.2)."""
    return list(result.paper)


def journal_input(result: RunResult) -> list[Candidate]:
    """Every PAPER and SHADOW alert is journaled and simulated (§6.2, §18.1)."""
    return [*result.paper, *result.shadow]


def shadow_counts(result: RunResult) -> dict[str, int]:
    counts: dict[str, int] = {}
    for c in result.shadow:
        counts[c.strategy] = counts.get(c.strategy, 0) + 1
    return counts


def resolve_conflicts(
    candidates: Sequence[Candidate], rank: Callable[[Candidate], Any]
) -> tuple[list[Candidate], dict[str, list[str]]]:
    """One candidate per ticker (§10 step 1): the highest rank wins, ties go to the
    strategy key that sorts first. The others are returned as tags per ticker."""
    by_ticker: dict[str, list[Candidate]] = {}
    for c in candidates:
        by_ticker.setdefault(c.ticker, []).append(c)
    winners: list[Candidate] = []
    losers: dict[str, list[str]] = {}
    for ticker, group in by_ticker.items():
        best = group[0]
        for c in group[1:]:
            if rank(c) > rank(best) or (rank(c) == rank(best) and c.strategy < best.strategy):
                best = c
        winners.append(best)
        others = sorted(c.strategy for c in group if c is not best)
        if others:
            losers[ticker] = others
    return winners, losers


def pack_priority(packs: Mapping[str, str], order: Sequence[str]) -> Callable[[Candidate], int]:
    """Rank component for equal strategy ranks (trader decision, T3): a pack earlier in
    `order` scores higher. `packs` maps strategy key -> pack label. T6's strategy rank is
    (rank, pack_priority) so a catalyst/breakout tie never falls back to key order."""
    positions = {pack: len(order) - i for i, pack in enumerate(order)}

    def priority(candidate: Candidate) -> int:
        pack = packs.get(candidate.strategy)
        if pack not in positions:
            raise StrategyConfigError(
                f"strategy {candidate.strategy}: pack {pack!r} is not in tie_break_pack_order"
            )
        return positions[pack]

    return priority
