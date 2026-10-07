"""Property tests for the CI gate scripts (SPEC §20.1, §20.2)."""

from __future__ import annotations

import tempfile
from fractions import Fraction
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from scripts import test_ratio as tr
from scripts.coverage_gate import evaluate
from scripts.gates import load_gates
from scripts.mutation_gate import score
from tests.fakes.repo import write_pyproject

_ident = st.from_regex(r"[a-z][a-z0-9_]{0,8}", fullmatch=True)
_py_code = _ident.map(lambda n: f"{n} = 1")
_py_comment = st.text(alphabet="abc #", max_size=10).map(lambda t: "#" + t)
_ws = st.sampled_from(["", " ", "    ", "\t"])
_kind = st.sampled_from(["code", "comment", "blank"])


@given(st.lists(st.tuples(_kind, _ws, _py_code, _py_comment), max_size=40))
def test_count_loc_py_counts_exactly_the_code_lines(
    lines: list[tuple[str, str, str, str]],
) -> None:
    text_lines: list[str] = []
    expected = 0
    for kind, ws, code, comment in lines:
        if kind == "code":
            text_lines.append(ws + code)
            expected += 1
        elif kind == "comment":
            text_lines.append(ws + comment)
        else:
            text_lines.append(ws)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "m.py"
        path.write_text("\n".join(text_lines) + "\n", encoding="utf-8")
        assert tr.count_loc(path) == expected


_ts_comment = st.sampled_from(["// c", "/* c", "* c", "*/", "/** doc */"])


@given(st.lists(st.tuples(_kind, _ws, _ident, _ts_comment), max_size=40))
def test_count_loc_ts_counts_exactly_the_code_lines(
    lines: list[tuple[str, str, str, str]],
) -> None:
    text_lines: list[str] = []
    expected = 0
    for kind, ws, name, comment in lines:
        if kind == "code":
            text_lines.append(f"{ws}const {name} = 1;")
            expected += 1
        elif kind == "comment":
            text_lines.append(ws + comment)
        else:
            text_lines.append(ws)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "m.ts"
        path.write_text("\n".join(text_lines) + "\n", encoding="utf-8")
        assert tr.count_loc(path) == expected


@given(
    st.integers(0, 10_000),
    st.integers(0, 10_000),
    st.integers(0, 10_000),
    st.integers(0, 10_000),
)
def test_ratio_report_ratios(src: int, tests: int, msrc: int, mtests: int) -> None:
    r = tr.RatioReport(source_loc=src, test_loc=tests, money_source_loc=msrc, money_test_loc=mtests)
    if src == 0:
        assert r.ratio is None
    else:
        assert r.ratio == tests / src
    if msrc == 0:
        assert r.money_ratio is None
    else:
        assert r.money_ratio == mtests / msrc


_counts = st.integers(0, 10_000)


@given(
    killed=_counts,
    survived=_counts,
    no_tests=_counts,
    skipped=_counts,
    suspicious=_counts,
    timeout=_counts,
    segfault=_counts,
)
def test_mutation_score_is_a_percentage_and_never_counts_survivors(
    killed: int,
    survived: int,
    no_tests: int,
    skipped: int,
    suspicious: int,
    timeout: int,
    segfault: int,
) -> None:
    total = killed + survived + no_tests + skipped + suspicious + timeout + segfault
    stats = {
        "killed": killed,
        "survived": survived,
        "total": total,
        "no_tests": no_tests,
        "skipped": skipped,
        "suspicious": suspicious,
        "timeout": timeout,
        "segfault": segfault,
    }
    s = score(stats)
    denom = total - skipped
    if denom == 0:
        assert s is None
        return
    assert s is not None
    assert 0.0 <= s <= 100.0
    assert abs(s - (killed + timeout + segfault) / denom * 100) < 1e-9
    if survived + no_tests + suspicious > 0:
        assert s < 100.0


_cov_file = (
    st.integers(0, 500)
    .flatmap(lambda n: st.tuples(st.just(n), st.integers(0, n)))
    .flatmap(
        lambda lc: st.integers(0, 200).flatmap(
            lambda b: st.tuples(st.just(lc[0]), st.just(lc[1]), st.just(b), st.integers(0, b))
        )
    )
)


@given(st.lists(_cov_file, min_size=1, max_size=6), st.lists(_cov_file, max_size=6))
def test_coverage_values_are_percentages_and_pass_iff_at_or_above_threshold(
    money_files: list[tuple[int, int, int, int]],
    other_files: list[tuple[int, int, int, int]],
) -> None:
    files: dict[str, dict[str, dict[str, int]]] = {}
    totals = [0, 0, 0, 0]
    money = [0, 0, 0, 0]
    for i, nums in enumerate(money_files):
        files[f"scanner/core/risk/m{i}.py"] = {"summary": _summary(nums)}
        money = [a + b for a, b in zip(money, nums, strict=True)]
        totals = [a + b for a, b in zip(totals, nums, strict=True)]
    for i, nums in enumerate(other_files):
        files[f"scanner/core/features/f{i}.py"] = {"summary": _summary(nums)}
        totals = [a + b for a, b in zip(totals, nums, strict=True)]
    coverage = {"files": files, "totals": _summary(tuple(totals))}
    with tempfile.TemporaryDirectory() as d:
        gates = load_gates(write_pyproject(Path(d)))
    results = {r.name: r for r in evaluate(coverage, gates)}

    def pct(covered: int, total: int) -> Fraction:
        return Fraction(100) if total == 0 else Fraction(covered * 100, total)

    expected = {
        "line_overall": pct(totals[1], totals[0]),
        "branch_overall": pct(totals[3], totals[2]),
        "line_money": pct(money[1], money[0]),
        "branch_money": pct(money[3], money[2]),
    }
    for name, exact in expected.items():
        r = results[name]
        assert r.value is not None
        assert 0.0 <= r.value <= 100.0
        assert abs(r.value - float(exact)) < 1e-9
        # pass/fail is decided on the exact percentage: exactly-at-threshold passes
        assert r.passed is (exact >= Fraction(r.threshold))


def _summary(nums: tuple[int, ...]) -> dict[str, int]:
    return {
        "num_statements": nums[0],
        "covered_lines": nums[1],
        "num_branches": nums[2],
        "covered_branches": nums[3],
    }
