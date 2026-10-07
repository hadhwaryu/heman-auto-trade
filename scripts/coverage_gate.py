"""SPEC §20.1 gate: line and branch coverage, for the whole repo and for money modules.

Reads coverage.py's JSON report (`coverage json`). A total of zero counts as 100%.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.gates import GateResult, Gates, format_value, is_money_source, load_gates

__all__ = ["GateResult", "evaluate", "main"]


def _percent(covered: int, total: int) -> float:
    return 100.0 if total == 0 else covered * 100 / total


def _result(name: str, value: float | None, threshold: float) -> GateResult:
    return GateResult(name, value, threshold, value is None or value >= threshold)


def evaluate(coverage: Mapping[str, Any], gates: Gates) -> list[GateResult]:
    totals = coverage["totals"]
    money = [
        entry["summary"]
        for path, entry in coverage["files"].items()
        if is_money_source(Path(path).as_posix(), gates.money_modules)
    ]
    line_money: float | None = None
    branch_money: float | None = None
    if money:
        line_money = _percent(
            sum(s["covered_lines"] for s in money), sum(s["num_statements"] for s in money)
        )
        branch_money = _percent(
            sum(s["covered_branches"] for s in money), sum(s["num_branches"] for s in money)
        )
    return [
        _result(
            "line_overall",
            _percent(totals["covered_lines"], totals["num_statements"]),
            gates.line_coverage_overall,
        ),
        _result(
            "branch_overall",
            _percent(totals["covered_branches"], totals["num_branches"]),
            gates.branch_coverage_overall,
        ),
        _result("line_money", line_money, gates.line_coverage_money),
        _result("branch_money", branch_money, gates.branch_coverage_money),
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, default=Path("coverage.json"))
    parser.add_argument("--pyproject", type=Path, default=Path("pyproject.toml"))
    args = parser.parse_args(argv)
    gates = load_gates(args.pyproject)
    coverage = json.loads(args.coverage.read_text(encoding="utf-8"))
    results = evaluate(coverage, gates)
    for r in results:
        verdict = "PASS" if r.passed else "FAIL"
        print(f"{r.name}: {format_value(r.value)}% (gate >= {r.threshold:.1f}%): {verdict}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
