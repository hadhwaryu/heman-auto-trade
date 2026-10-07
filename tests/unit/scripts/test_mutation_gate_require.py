"""scripts/mutation_gate.py --require-mutants: fail closed once money code exists (review fix)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.mutation_gate import main
from tests.fakes.repo import write_pyproject


def _stats(tmp_path: Path, **counts: int) -> Path:
    keys = ("killed", "survived", "no_tests", "skipped", "suspicious", "timeout", "segfault")
    data = {k: counts.get(k, 0) for k in keys}
    data["total"] = sum(data.values())
    path = tmp_path / "stats.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("counts", [{}, {"skipped": 4}])
def test_zero_mutants_fail_with_require_mutants(
    tmp_path: Path, counts: dict[str, int], capsys: pytest.CaptureFixture[str]
) -> None:
    # total - skipped == 0 -> no score; with money code present this must not pass.
    stats = _stats(tmp_path, **counts)
    rc = main(["--stats", str(stats), "--pyproject", str(write_pyproject(tmp_path)),
               "--require-mutants"])  # fmt: skip
    assert rc == 1
    assert "no testable mutants" in capsys.readouterr().out


def test_require_mutants_still_scores_normally(tmp_path: Path) -> None:
    pyproject = str(write_pyproject(tmp_path))
    ok = _stats(tmp_path, killed=9, survived=1)  # 90.0% -> pass
    assert main(["--stats", str(ok), "--pyproject", pyproject, "--require-mutants"]) == 0
    low = _stats(tmp_path, killed=8, survived=2)  # 80.0% -> fail
    assert main(["--stats", str(low), "--pyproject", pyproject, "--require-mutants"]) == 1


def test_require_mutants_with_missing_stats_fails(tmp_path: Path) -> None:
    rc = main(["--stats", str(tmp_path / "none.json"),
               "--pyproject", str(write_pyproject(tmp_path)), "--require-mutants"])  # fmt: skip
    assert rc == 1
