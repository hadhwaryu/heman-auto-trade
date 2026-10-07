"""scripts/gates.py: [tool.gates] loader (SPEC §20.1)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from scripts.gates import Gates, load_gates
from tests.fakes.repo import write_pyproject

REPO_ROOT = Path(__file__).resolve().parents[3]

# SPEC §20.1 table, money-module column, mapped onto repo paths (§2.2 layout).
SPEC_MONEY_MODULES = (
    "scanner/core/risk",
    "scanner/core/allocation",
    "scanner/core/execution",
    "scanner/core/positions",
    "scanner/adapters/alpaca_paper.py",
    "worker/src",
)


def test_real_pyproject_gates_equal_spec_20_1() -> None:
    gates = load_gates(REPO_ROOT / "pyproject.toml")
    assert gates.ratio_overall == 2.0
    assert gates.ratio_money == 3.0
    assert gates.line_coverage_overall == 95.0
    assert gates.branch_coverage_overall == 90.0
    assert gates.line_coverage_money == 100.0
    assert gates.branch_coverage_money == 100.0
    assert gates.mutation_score_money == 90.0


def test_real_pyproject_money_modules_are_exactly_spec_list() -> None:
    gates = load_gates(REPO_ROOT / "pyproject.toml")
    assert isinstance(gates.money_modules, tuple)
    assert gates.money_modules == SPEC_MONEY_MODULES


def test_gates_is_frozen_dataclass(tmp_path: Path) -> None:
    gates = load_gates(write_pyproject(tmp_path))
    assert dataclasses.is_dataclass(gates)
    with pytest.raises(dataclasses.FrozenInstanceError):
        gates.ratio_overall = 0.0  # type: ignore[misc]


def test_load_gates_reads_overridden_values(tmp_path: Path) -> None:
    path = write_pyproject(
        tmp_path,
        ratio_overall=1.5,
        ratio_money=2.5,
        line_coverage_overall=80.0,
        branch_coverage_overall=70.0,
        line_coverage_money=99.0,
        branch_coverage_money=98.0,
        mutation_score_money=85.0,
        money_modules=["scanner/core/risk"],
    )
    assert load_gates(path) == Gates(
        ratio_overall=1.5,
        ratio_money=2.5,
        line_coverage_overall=80.0,
        branch_coverage_overall=70.0,
        line_coverage_money=99.0,
        branch_coverage_money=98.0,
        mutation_score_money=85.0,
        money_modules=("scanner/core/risk",),
    )


@pytest.mark.parametrize(
    "missing",
    [
        "ratio_overall",
        "ratio_money",
        "line_coverage_overall",
        "branch_coverage_overall",
        "line_coverage_money",
        "branch_coverage_money",
        "mutation_score_money",
        "money_modules",
    ],
)
def test_missing_gate_key_fails_closed(tmp_path: Path, missing: str) -> None:
    path = write_pyproject(tmp_path, drop=(missing,))
    with pytest.raises((KeyError, ValueError)):
        load_gates(path)


def test_missing_tool_gates_table_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text('[project]\nname = "x"\n', encoding="utf-8")
    with pytest.raises((KeyError, ValueError)):
        load_gates(path)
