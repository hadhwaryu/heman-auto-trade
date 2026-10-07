"""SPEC §20.1 gate: mutation score on money modules, from mutmut's CI/CD stats JSON.

score = (killed + timeout + segfault) / (total - skipped) x 100. `no_tests` and
`suspicious` count as not killed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from scripts.gates import GateResult, format_value, load_gates


def score(stats: Mapping[str, int]) -> float | None:
    denominator = stats["total"] - stats["skipped"]
    if denominator <= 0:
        return None
    killed = stats["killed"] + stats["timeout"] + stats["segfault"]
    return killed * 100 / denominator


def evaluate(stats: Mapping[str, int], threshold: float) -> GateResult:
    value = score(stats)
    return GateResult("mutation_money", value, threshold, value is None or value >= threshold)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stats", type=Path, default=Path("mutants/mutmut-cicd-stats.json"))
    parser.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="pass when no stats file exists (no money-module code to mutate yet)",
    )
    parser.add_argument(
        "--require-mutants",
        action="store_true",
        help="fail when the run produced no testable mutants (money code exists)",
    )
    args = parser.parse_args(argv)
    gates = load_gates(args.pyproject)
    if not args.stats.exists():
        if args.allow_missing:
            print("mutation_money: no money modules mutated: PASS")
            return 0
        print(f"mutation_money: stats file {args.stats} not found: FAIL")
        return 1
    stats = json.loads(args.stats.read_text(encoding="utf-8"))
    result = evaluate(stats, gates.mutation_score_money)
    if result.value is None and args.require_mutants:
        print("mutation_money: no testable mutants although money code exists: FAIL")
        return 1
    verdict = "PASS" if result.passed else "FAIL"
    print(
        f"mutation_money: {format_value(result.value)}% "
        f"(killed {stats['killed']}, survived {stats['survived']}, total {stats['total']}; "
        f"gate >= {result.threshold:.1f}%): {verdict}"
    )
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
