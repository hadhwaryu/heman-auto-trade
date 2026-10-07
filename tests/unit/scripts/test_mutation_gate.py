"""scripts/mutation_gate.py: mutmut score gate for money modules (SPEC §20.1)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.mutation_gate import evaluate, main, score
from tests.fakes.repo import write_pyproject


def _stats(
    killed: int = 0,
    survived: int = 0,
    no_tests: int = 0,
    skipped: int = 0,
    suspicious: int = 0,
    timeout: int = 0,
    segfault: int = 0,
) -> dict[str, int]:
    total = killed + survived + no_tests + skipped + suspicious + timeout + segfault
    return {
        "killed": killed,
        "survived": survived,
        "total": total,
        "no_tests": no_tests,
        "skipped": skipped,
        "suspicious": suspicious,
        "timeout": timeout,
        "segfault": segfault,
    }


def test_score_hand_computed() -> None:
    s = _stats(killed=45, survived=3, no_tests=1, skipped=2, timeout=1)
    assert s["total"] == 52
    # (45 + 1 + 0) / (52 - 2) * 100 = 46 / 50 * 100 = 92.0
    assert score(s) == pytest.approx(92.0)


def test_timeout_and_segfault_count_as_killed() -> None:
    # (7 + 1 + 2) / 10 = 100%
    assert score(_stats(killed=7, timeout=1, segfault=2)) == pytest.approx(100.0)


def test_no_tests_counts_as_not_killed() -> None:
    # 9 / 10 = 90.0, not 100
    assert score(_stats(killed=9, no_tests=1)) == pytest.approx(90.0)


def test_suspicious_counts_as_not_killed() -> None:
    # 8 / 10 = 80.0
    assert score(_stats(killed=8, suspicious=2)) == pytest.approx(80.0)


def test_skipped_is_removed_from_denominator() -> None:
    # 9 / (15 - 5) = 90.0
    assert score(_stats(killed=9, survived=1, skipped=5)) == pytest.approx(90.0)


def test_zero_denominator_is_none() -> None:
    assert score(_stats(skipped=3)) is None
    assert score(_stats()) is None


def test_score_uses_total_field_not_a_recomputed_sum() -> None:
    # mutmut's 'total' is authoritative: (6) / (10 - 0) = 60.0
    s = {
        "killed": 6,
        "survived": 1,
        "total": 10,
        "no_tests": 0,
        "skipped": 0,
        "suspicious": 0,
        "timeout": 0,
        "segfault": 0,
    }
    assert score(s) == pytest.approx(60.0)


@pytest.mark.parametrize(
    ("stats", "passed", "value"),
    [
        (_stats(killed=9, survived=1), True, 90.0),  # exactly 90 -> pass
        (_stats(killed=8999, survived=1001), False, 89.99),  # 89.99 -> fail
        (_stats(killed=9001, survived=999), True, 90.01),  # just above
    ],
)
def test_evaluate_boundary(stats: dict[str, int], passed: bool, value: float) -> None:
    res = evaluate(stats, 90.0)
    assert res.name == "mutation_money"
    assert res.threshold == 90.0
    assert res.value == pytest.approx(value)
    assert res.passed is passed


def test_evaluate_none_passes() -> None:
    res = evaluate(_stats(), 90.0)
    assert res.value is None
    assert res.passed is True


# --------------------------------------------------------------------------- main


def _write_stats(tmp_path: Path, stats: dict[str, int]) -> Path:
    path = tmp_path / "mutants" / "mutmut-cicd-stats.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(stats), encoding="utf-8")
    return path


def test_mutant_surviving_demo_is_blocked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # TASKS T0 Done-when: a mutant-surviving demo is blocked. 8 / 10 = 80% < 90%.
    stats = _write_stats(tmp_path, _stats(killed=8, survived=2))
    pyproject = write_pyproject(tmp_path)
    assert main(["--stats", str(stats), "--pyproject", str(pyproject)]) == 1
    assert "80" in capsys.readouterr().out


def test_main_exactly_90_passes(tmp_path: Path) -> None:
    stats = _write_stats(tmp_path, _stats(killed=9, survived=1))
    pyproject = write_pyproject(tmp_path)
    assert main(["--stats", str(stats), "--pyproject", str(pyproject)]) == 0


def test_main_89_99_fails(tmp_path: Path) -> None:
    stats = _write_stats(tmp_path, _stats(killed=8999, survived=1001))
    pyproject = write_pyproject(tmp_path)
    assert main(["--stats", str(stats), "--pyproject", str(pyproject)]) == 1


def test_main_threshold_comes_from_pyproject(tmp_path: Path) -> None:
    stats = _write_stats(tmp_path, _stats(killed=85, survived=15))  # 85%
    pyproject = write_pyproject(tmp_path, mutation_score_money=80.0)
    assert main(["--stats", str(stats), "--pyproject", str(pyproject)]) == 0


def test_missing_stats_file_fails_closed(tmp_path: Path) -> None:
    pyproject = write_pyproject(tmp_path)
    missing = tmp_path / "mutants" / "mutmut-cicd-stats.json"
    assert main(["--stats", str(missing), "--pyproject", str(pyproject)]) == 1


def test_missing_stats_file_allowed_only_with_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pyproject = write_pyproject(tmp_path)
    missing = tmp_path / "mutants" / "mutmut-cicd-stats.json"
    rc = main(["--stats", str(missing), "--pyproject", str(pyproject), "--allow-missing"])
    assert rc == 0
    assert "no money modules mutated" in capsys.readouterr().out


def test_allow_missing_does_not_excuse_a_low_score(tmp_path: Path) -> None:
    stats = _write_stats(tmp_path, _stats(killed=1, survived=9))
    pyproject = write_pyproject(tmp_path)
    rc = main(["--stats", str(stats), "--pyproject", str(pyproject), "--allow-missing"])
    assert rc == 1


def test_main_zero_denominator_passes(tmp_path: Path) -> None:
    stats = _write_stats(tmp_path, _stats(skipped=4))
    pyproject = write_pyproject(tmp_path)
    assert main(["--stats", str(stats), "--pyproject", str(pyproject)]) == 0
