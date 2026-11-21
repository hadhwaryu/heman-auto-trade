"""scripts/coverage_gate.py: line/branch coverage gates, overall and money (SPEC §20.1)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from scripts.coverage_gate import GateResult, evaluate, main
from scripts.gates import Gates, load_gates
from tests.fakes.repo import write_pyproject

NAMES = ["line_overall", "branch_overall", "line_money", "branch_money"]


def _summary(stmts: int, covered: int, branches: int, cbranches: int) -> dict[str, int]:
    return {
        "num_statements": stmts,
        "covered_lines": covered,
        "num_branches": branches,
        "covered_branches": cbranches,
    }


def _coverage(files: dict[str, tuple[int, int, int, int]]) -> dict[str, Any]:
    """coverage.py JSON shape with totals = sum of files (consistent, as coverage writes it)."""
    totals = [0, 0, 0, 0]
    out: dict[str, Any] = {}
    for path, nums in files.items():
        out[path] = {"summary": _summary(*nums)}
        totals = [a + b for a, b in zip(totals, nums, strict=True)]
    return {"files": out, "totals": _summary(*totals)}


@pytest.fixture
def gates(tmp_path: Path) -> Gates:
    return load_gates(write_pyproject(tmp_path))


def _by_name(results: list[GateResult]) -> dict[str, GateResult]:
    return {r.name: r for r in results}


def test_results_in_spec_order(gates: Gates) -> None:
    cov = _coverage({"scanner/core/risk/r.py": (10, 10, 4, 4)})
    assert [r.name for r in evaluate(cov, gates)] == NAMES


def test_hand_computed_mixed_repo(gates: Gates) -> None:
    cov = _coverage(
        {
            "scanner/core/features/a.py": (100, 96, 40, 36),
            "scanner/core/risk/r.py": (20, 20, 10, 10),
        }
    )
    res = _by_name(evaluate(cov, gates))
    # line overall = (96 + 20) / (100 + 20) = 116 / 120 = 96.666...% >= 95
    assert res["line_overall"].value == pytest.approx(116 / 120 * 100)
    assert res["line_overall"].threshold == 95.0
    assert res["line_overall"].passed is True
    # branch overall = (36 + 10) / (40 + 10) = 46 / 50 = 92.0% >= 90
    assert res["branch_overall"].value == pytest.approx(92.0)
    assert res["branch_overall"].threshold == 90.0
    assert res["branch_overall"].passed is True
    # money = risk only: 20/20 lines, 10/10 branches = 100%
    assert res["line_money"].value == pytest.approx(100.0)
    assert res["line_money"].threshold == 100.0
    assert res["line_money"].passed is True
    assert res["branch_money"].value == pytest.approx(100.0)
    assert res["branch_money"].threshold == 100.0
    assert res["branch_money"].passed is True


def test_money_sums_over_all_money_files_and_ignores_lookalikes(gates: Gates) -> None:
    cov = _coverage(
        {
            "scanner/core/risk/sizing.py": (30, 30, 10, 10),
            "scanner/core/execution/approvals.py": (10, 9, 10, 8),
            "scanner/adapters/alpaca_paper.py": (10, 10, 0, 0),
            "scanner/core/riskmodel/x.py": (50, 0, 20, 0),  # not money (prefix lookalike)
            "scanner/adapters/alpaca_paper_v2.py": (50, 0, 20, 0),  # not money
            "scanner/core/features/f.py": (100, 100, 20, 20),
        }
    )
    res = _by_name(evaluate(cov, gates))
    # line money = (30 + 9 + 10) / (30 + 10 + 10) = 49 / 50 = 98.0% < 100 -> fail
    assert res["line_money"].value == pytest.approx(98.0)
    assert res["line_money"].passed is False
    # branch money = (10 + 8 + 0) / (10 + 10 + 0) = 18 / 20 = 90.0% < 100 -> fail
    assert res["branch_money"].value == pytest.approx(90.0)
    assert res["branch_money"].passed is False
    # line overall = (30+9+10+0+0+100) / (30+10+10+50+50+100) = 149 / 250 = 59.6%
    assert res["line_overall"].value == pytest.approx(59.6)
    assert res["line_overall"].passed is False
    # branch overall = (10+8+0+0+0+20) / (10+10+0+20+20+20) = 38 / 80 = 47.5%
    assert res["branch_overall"].value == pytest.approx(47.5)
    assert res["branch_overall"].passed is False


@pytest.mark.parametrize(
    ("covered", "expected", "passed"),
    [
        (190, 95.0, True),  # 190/200 = 95.0% exactly at gate -> pass
        (189, 94.5, False),  # 189/200 = 94.5% -> fail
        (191, 95.5, True),  # just above
    ],
)
def test_line_overall_boundary(gates: Gates, covered: int, expected: float, passed: bool) -> None:
    cov = _coverage({"scanner/core/features/a.py": (200, covered, 10, 10)})
    res = _by_name(evaluate(cov, gates))["line_overall"]
    assert res.value == pytest.approx(expected)
    assert res.passed is passed


@pytest.mark.parametrize(
    ("covered", "expected", "passed"),
    [
        (9, 90.0, True),  # 9/10 = 90.0% exactly -> pass
        (8999, 89.99, False),  # 8999/10000 = 89.99% -> fail
    ],
)
def test_branch_overall_boundary(gates: Gates, covered: int, expected: float, passed: bool) -> None:
    total = 10 if covered == 9 else 10000
    cov = _coverage({"scanner/core/features/a.py": (10, 10, total, covered)})
    res = _by_name(evaluate(cov, gates))["branch_overall"]
    assert res.value == pytest.approx(expected)
    assert res.passed is passed


def test_money_line_99_99_fails(gates: Gates) -> None:
    # 9999 / 10000 = 99.99% < 100 -> fail (no rounding up to 100)
    cov = _coverage({"scanner/core/positions/p.py": (10000, 9999, 2, 2)})
    res = _by_name(evaluate(cov, gates))
    assert res["line_money"].value == pytest.approx(99.99)
    assert res["line_money"].passed is False
    assert res["branch_money"].passed is True


def test_money_branch_99_99_fails(gates: Gates) -> None:
    cov = _coverage({"scanner/core/allocation/a.py": (5, 5, 10000, 9999)})
    res = _by_name(evaluate(cov, gates))
    assert res["branch_money"].value == pytest.approx(99.99)
    assert res["branch_money"].passed is False


def test_zero_totals_count_as_100(gates: Gates) -> None:
    # No branches anywhere: 0/0 -> 100.0 (passes); empty statements too.
    cov = _coverage(
        {
            "scanner/core/risk/r.py": (0, 0, 0, 0),
            "scanner/core/features/f.py": (0, 0, 0, 0),
        }
    )
    res = _by_name(evaluate(cov, gates))
    for name in NAMES:
        assert res[name].value == pytest.approx(100.0)
        assert res[name].passed is True


def test_no_money_files_gives_none_and_passes(gates: Gates) -> None:
    cov = _coverage({"scanner/core/features/f.py": (10, 10, 2, 2)})
    res = _by_name(evaluate(cov, gates))
    assert res["line_money"].value is None
    assert res["line_money"].passed is True
    assert res["branch_money"].value is None
    assert res["branch_money"].passed is True


def test_thresholds_come_from_gates(tmp_path: Path) -> None:
    custom = load_gates(write_pyproject(tmp_path, line_coverage_overall=50.0))
    cov = _coverage({"scanner/core/features/f.py": (10, 5, 0, 0)})
    res = _by_name(evaluate(cov, custom))["line_overall"]
    assert res.threshold == 50.0
    assert res.passed is True  # 5/10 = 50.0% == 50 gate


def test_gate_result_shape() -> None:
    r = GateResult(name="line_overall", value=95.0, threshold=95.0, passed=True)
    assert (r.name, r.value, r.threshold, r.passed) == ("line_overall", 95.0, 95.0, True)


# --------------------------------------------------------------------------- main


def _write_cov(tmp_path: Path, files: dict[str, tuple[int, int, int, int]]) -> Path:
    path = tmp_path / "coverage.json"
    path.write_text(json.dumps(_coverage(files)), encoding="utf-8")
    return path


def test_main_passes_when_all_gates_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cov = _write_cov(tmp_path, {"scanner/core/risk/r.py": (10, 10, 4, 4)})
    pyproject = write_pyproject(tmp_path)
    assert main(["--coverage", str(cov), "--pyproject", str(pyproject)]) == 0
    out = capsys.readouterr().out
    for name in NAMES:
        assert name in out


def test_main_fails_when_money_line_is_99_99(tmp_path: Path) -> None:
    cov = _write_cov(tmp_path, {"scanner/core/risk/r.py": (10000, 9999, 4, 4)})
    pyproject = write_pyproject(tmp_path)
    assert main(["--coverage", str(cov), "--pyproject", str(pyproject)]) == 1


def test_main_fails_when_overall_branch_low(tmp_path: Path) -> None:
    cov = _write_cov(tmp_path, {"scanner/core/features/f.py": (10, 10, 10, 8)})  # 80%
    pyproject = write_pyproject(tmp_path)
    assert main(["--coverage", str(cov), "--pyproject", str(pyproject)]) == 1


def test_main_defaults_to_cwd_files(tmp_path: Path) -> None:
    _write_cov(tmp_path, {"scanner/core/features/f.py": (10, 9, 10, 9)})  # 90% lines -> fail
    write_pyproject(tmp_path)
    # Prefer os.chdir over monkeypatch.chdir: mutmut may replace the process cwd
    # (mutants/) while the suite runs, and monkeypatch.chdir calls getcwd() first.
    try:
        previous = Path.cwd()
    except FileNotFoundError:
        previous = None
    os.chdir(tmp_path)
    try:
        assert main([]) == 1
    finally:
        if previous is not None and previous.exists():
            os.chdir(previous)
