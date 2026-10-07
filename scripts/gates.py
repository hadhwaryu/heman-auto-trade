"""SPEC §20.1 gate values, read from ``[tool.gates]`` in pyproject.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Gates:
    ratio_overall: float
    ratio_money: float
    line_coverage_overall: float
    branch_coverage_overall: float
    line_coverage_money: float
    branch_coverage_money: float
    mutation_score_money: float
    money_modules: tuple[str, ...]


@dataclass(frozen=True)
class GateResult:
    name: str
    value: float | None
    threshold: float
    passed: bool


_FLOAT_KEYS = (
    "ratio_overall",
    "ratio_money",
    "line_coverage_overall",
    "branch_coverage_overall",
    "line_coverage_money",
    "branch_coverage_money",
    "mutation_score_money",
)


def load_gates(pyproject: Path) -> Gates:
    """Read the gates; a missing table or key raises KeyError (fail closed)."""
    with pyproject.open("rb") as fh:
        data = tomllib.load(fh)
    table = data["tool"]["gates"]
    values = {key: float(table[key]) for key in _FLOAT_KEYS}
    modules = table["money_modules"]
    if not isinstance(modules, list):
        raise ValueError("money_modules must be a list")
    return Gates(**values, money_modules=tuple(str(m) for m in modules))


def is_money_source(rel: str, money_modules: tuple[str, ...] | list[str]) -> bool:
    """True if the repo-relative POSIX path is a money module file or lies under one."""
    for module in money_modules:
        if module.endswith(".py"):
            if rel == module:
                return True
        elif rel.startswith(module.rstrip("/") + "/"):
            return True
    return False


def format_value(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"
