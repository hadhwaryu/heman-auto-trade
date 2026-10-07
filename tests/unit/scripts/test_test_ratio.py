"""scripts/test_ratio.py: test LOC / source LOC gate (SPEC §20.1, TASKS T0 'Done when')."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from scripts import test_ratio as tr
from tests.fakes.repo import SPEC_GATES, write_code, write_pyproject

MONEY = tuple(SPEC_GATES["money_modules"])


# --------------------------------------------------------------------------- count_loc


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_count_loc_python_skips_blank_and_comment_only_lines(tmp_path: Path) -> None:
    src = _write(
        tmp_path / "a.py",
        "# leading comment\n"
        "import os\n"  # code 1
        "\n"
        "    # indented comment\n"
        "\t\n"
        "x = 1  # trailing comment still code\n"  # code 2
        '"""doc\n'  # code 3 (docstrings count)
        'string"""\n'  # code 4
        "   \n",
    )
    # 4 code lines: import os, x = 1, two docstring lines.
    assert tr.count_loc(src) == 4


def test_count_loc_python_shebang_is_a_comment(tmp_path: Path) -> None:
    src = _write(tmp_path / "s.py", "#!/usr/bin/env python\nprint('x')\n")
    assert tr.count_loc(src) == 1


def test_count_loc_typescript_comment_forms(tmp_path: Path) -> None:
    src = _write(
        tmp_path / "w.ts",
        "// line comment\n"
        "/* block start\n"
        " * middle\n"
        " */\n"
        "const a = 1;\n"  # code 1
        "\n"
        "   // indented line comment\n"
        "export { a };\n",  # code 2
    )
    assert tr.count_loc(src) == 2


def test_count_loc_js_uses_ts_comment_rules(tmp_path: Path) -> None:
    src = _write(tmp_path / "w.js", "// c\nconst b = 2;\n# not a js comment\n")
    # '#' is not a comment marker in JS, so 2 code lines.
    assert tr.count_loc(src) == 2


def test_count_loc_hash_is_not_a_ts_comment_and_slashes_are_not_py_comments(
    tmp_path: Path,
) -> None:
    py = _write(tmp_path / "p.py", "// floor division would be code\nx = 3 // 2\n")
    assert tr.count_loc(py) == 2


def test_count_loc_empty_file_is_zero(tmp_path: Path) -> None:
    assert tr.count_loc(_write(tmp_path / "__init__.py", "")) == 0


def test_count_loc_helper_file_counts_only_code(tmp_path: Path) -> None:
    # write_code emits n code lines interleaved with n comments and n blanks.
    assert tr.count_loc(write_code(tmp_path, "scanner/a.py", 7)) == 7
    assert tr.count_loc(write_code(tmp_path, "worker/src/a.ts", 5)) == 5


# --------------------------------------------------------------------------- compute


def _build_mixed_repo(root: Path) -> None:
    # ---- source (scanner/**, scripts/**, worker/src/** excluding *.test.ts / *.spec.ts)
    write_code(root, "scanner/core/features/a.py", 10)
    write_code(root, "scanner/core/risk/r.py", 4)  # money (dir module)
    write_code(root, "scanner/core/riskmodel/m.py", 2)  # NOT money: prefix lookalike
    write_code(root, "scanner/adapters/alpaca_paper.py", 3)  # money (file module)
    write_code(root, "scanner/adapters/alpaca_paper_v2.py", 1)  # NOT money: lookalike file
    write_code(root, "scanner/__init__.py", 0)
    write_code(root, "scripts/s.py", 2)
    write_code(root, "worker/src/index.ts", 5)  # money (worker/src)
    # ---- tests
    write_code(root, "tests/unit/core/features/test_a.py", 20)
    write_code(root, "tests/unit/core/risk/test_r.py", 8)  # money
    write_code(root, "tests/property/core/risk/test_r_props.py", 4)  # money
    write_code(root, "tests/unit/core/riskmodel/test_m.py", 3)  # NOT money
    write_code(root, "tests/unit/adapters/test_alpaca_paper.py", 5)  # money: test_Y*.py
    write_code(root, "tests/unit/adapters/test_alpaca_paper_extra.py", 2)  # money: test_Y*.py
    write_code(root, "tests/contract/adapters/alpaca_paper/test_orders.py", 3)  # money: dir
    write_code(root, "tests/unit/adapters/test_massive.py", 7)  # NOT money
    write_code(root, "tests/conftest.py", 1)  # test, not money
    write_code(root, "worker/src/index.test.ts", 6)  # worker test, money
    write_code(root, "worker/src/util.spec.ts", 1)  # worker test, money
    write_code(root, "worker/test/a.test.ts", 4)  # worker test, money
    # ---- ignored
    write_code(root, "tests/fixtures/synthetic/big.py", 100)  # fixtures excluded
    write_code(root, "tests/.venv/lib/site.py", 50)
    write_code(root, "worker/src/node_modules/lib/index.ts", 50)
    write_code(root, "worker/node_modules/pkg/index.ts", 50)
    write_code(root, "mutants/scanner/core/risk/r.py", 40)
    _write(root / "scanner/config.yaml", "a: 1\nb: 2\n")
    _write(root / "README.md", "# readme\ntext\n")


def test_compute_mixed_repo_hand_counted(tmp_path: Path) -> None:
    _build_mixed_repo(tmp_path)
    report = tr.compute(tmp_path, MONEY)
    # source = 10 + 4 + 2 + 3 + 1 + 0 + 2 + 5 = 27
    assert report.source_loc == 27
    # money source = risk 4 + alpaca_paper.py 3 + worker/src 5 = 12
    assert report.money_source_loc == 12
    # tests = 20 + 8 + 4 + 3 + 5 + 2 + 3 + 7 + 1 + 6 + 1 + 4 = 64
    assert report.test_loc == 64
    # money tests = 8 + 4 (risk) + 5 + 2 + 3 (alpaca_paper) + 6 + 1 + 4 (worker) = 33
    assert report.money_test_loc == 33
    # ratio = 64 / 27 = 2.370370...; money = 33 / 12 = 2.75
    assert report.ratio == pytest.approx(64 / 27)
    assert report.money_ratio == pytest.approx(2.75)


def test_compute_only_counts_money_modules_passed_in(tmp_path: Path) -> None:
    _build_mixed_repo(tmp_path)
    report = tr.compute(tmp_path, ("scanner/core/risk",))
    assert report.money_source_loc == 4
    assert report.money_test_loc == 12  # 8 + 4
    assert report.money_ratio == pytest.approx(3.0)


def test_fixtures_are_excluded_from_tests(tmp_path: Path) -> None:
    write_code(tmp_path, "scanner/a.py", 10)
    write_code(tmp_path, "tests/unit/test_a.py", 5)
    write_code(tmp_path, "tests/fixtures/synthetic/qbrk.py", 1000)
    report = tr.compute(tmp_path, MONEY)
    assert report.test_loc == 5


def test_worker_test_files_are_not_source(tmp_path: Path) -> None:
    write_code(tmp_path, "worker/src/a.ts", 3)
    write_code(tmp_path, "worker/src/a.test.ts", 9)
    write_code(tmp_path, "worker/src/b.spec.ts", 2)
    report = tr.compute(tmp_path, MONEY)
    assert report.source_loc == 3
    assert report.test_loc == 11
    assert report.money_source_loc == 3
    assert report.money_test_loc == 11


def test_non_code_files_outside_globs_are_ignored(tmp_path: Path) -> None:
    write_code(tmp_path, "scanner/a.py", 2)
    write_code(tmp_path, "other/b.py", 50)  # not under scanner/, scripts/ or worker/src
    write_code(tmp_path, "worker/test/helper.py", 50)  # worker tests are .ts only
    _write(tmp_path / "tests/unit/data.json", '{"a": 1}\n')
    report = tr.compute(tmp_path, MONEY)
    assert report.source_loc == 2
    assert report.test_loc == 0


def test_ratio_none_without_source_and_money_ratio_none_without_money_source(
    tmp_path: Path,
) -> None:
    write_code(tmp_path, "tests/unit/test_a.py", 5)
    report = tr.compute(tmp_path, MONEY)
    assert report.source_loc == 0
    assert report.ratio is None
    assert report.money_ratio is None


def test_report_is_frozen_and_properties_compute_from_fields() -> None:
    report = tr.RatioReport(source_loc=8, test_loc=20, money_source_loc=4, money_test_loc=13)
    assert report.ratio == pytest.approx(2.5)  # 20 / 8
    assert report.money_ratio == pytest.approx(3.25)  # 13 / 4
    with pytest.raises(dataclasses.FrozenInstanceError):
        report.test_loc = 0  # type: ignore[misc]
    assert tr.RatioReport(0, 5, 0, 0).ratio is None
    assert tr.RatioReport(3, 5, 0, 0).money_ratio is None


# --------------------------------------------------------------------------- main


def _repo(tmp_path: Path, src: int, tests: int, **gates: object) -> Path:
    write_pyproject(tmp_path, **gates)
    write_code(tmp_path, "scanner/core/features/a.py", src)
    write_code(tmp_path, "tests/unit/core/features/test_a.py", tests)
    return tmp_path


def test_demo_under_tested_pr_is_blocked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # TASKS T0 Done-when: deliberately under-tested demo. 15 / 10 = 1.5 < 2.0 -> blocked.
    root = _repo(tmp_path, src=10, tests=15)
    assert tr.main(["--root", str(root)]) == 1
    out = capsys.readouterr().out
    assert "1.5" in out
    assert "2.0" in out


def test_overall_ratio_exactly_at_gate_passes(tmp_path: Path) -> None:
    # 20 / 10 = 2.0 == gate -> pass (boundary: exactly equal passes)
    assert tr.main(["--root", str(_repo(tmp_path, src=10, tests=20))]) == 0


def test_overall_ratio_just_below_gate_fails(tmp_path: Path) -> None:
    # 199 / 100 = 1.99 < 2.0 -> fail
    assert tr.main(["--root", str(_repo(tmp_path, src=100, tests=199))]) == 1


def test_overall_ratio_just_above_gate_passes(tmp_path: Path) -> None:
    # 201 / 100 = 2.01 -> pass
    assert tr.main(["--root", str(_repo(tmp_path, src=100, tests=201))]) == 0


def _money_repo(tmp_path: Path, money_tests: int) -> Path:
    write_pyproject(tmp_path)
    write_code(tmp_path, "scanner/core/features/a.py", 10)
    write_code(tmp_path, "tests/unit/core/features/test_a.py", 40)
    write_code(tmp_path, "scanner/core/risk/sizing.py", 10)
    write_code(tmp_path, "tests/unit/core/risk/test_sizing.py", money_tests)
    return tmp_path


def test_under_tested_money_module_is_blocked(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # overall = (40 + 29) / (10 + 10) = 3.45 >= 2.0 (fine); money = 29 / 10 = 2.9 < 3.0 -> blocked
    root = _money_repo(tmp_path, money_tests=29)
    assert tr.main(["--root", str(root)]) == 1
    out = capsys.readouterr().out
    assert "2.9" in out
    assert "3.0" in out


def test_money_ratio_exactly_at_gate_passes(tmp_path: Path) -> None:
    # money = 30 / 10 = 3.0 == gate -> pass; overall = 70 / 20 = 3.5
    assert tr.main(["--root", str(_money_repo(tmp_path, money_tests=30))]) == 0


def test_no_money_source_does_not_block(tmp_path: Path) -> None:
    # money_ratio None -> money gate passes; overall 2.0 passes.
    assert tr.main(["--root", str(_repo(tmp_path, src=5, tests=10))]) == 0


def test_no_source_at_all_passes(tmp_path: Path) -> None:
    write_pyproject(tmp_path)
    write_code(tmp_path, "tests/unit/test_x.py", 3)
    assert tr.main(["--root", str(tmp_path)]) == 0


def test_main_reads_gate_from_root_pyproject(tmp_path: Path) -> None:
    # Same 1.5 demo passes when the repo's own gate is 1.5: proves no hard-coded 2.0.
    root = _repo(tmp_path, src=10, tests=15, ratio_overall=1.5)
    assert tr.main(["--root", str(root)]) == 0


def test_main_reads_money_gate_from_root_pyproject(tmp_path: Path) -> None:
    root = _money_repo(tmp_path, money_tests=29)
    write_pyproject(root, ratio_money=2.9)
    assert tr.main(["--root", str(root)]) == 0


def test_main_reads_money_modules_from_root_pyproject(tmp_path: Path) -> None:
    # With no money modules configured, the 2.9 money dir is ordinary code -> pass.
    root = _money_repo(tmp_path, money_tests=29)
    write_pyproject(root, money_modules=[])
    assert tr.main(["--root", str(root)]) == 0


def test_main_defaults_root_to_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path, src=10, tests=15)
    monkeypatch.chdir(root)
    assert tr.main([]) == 1
