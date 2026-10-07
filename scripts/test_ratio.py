"""SPEC §20.1 gate: test LOC ÷ source LOC, for the whole repo and for money modules.

LOC = non-blank lines that are not comment-only. Source: scanner/, scripts/, worker/src
(excluding *.test.ts / *.spec.ts). Tests: tests/ (excluding tests/fixtures/) and the
Worker's .ts tests. A test belongs to a money module when it mirrors the module path
under its test-type directory, e.g. tests/unit/core/risk/... for scanner/core/risk.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from scripts.gates import format_value, is_money_source, load_gates

_IGNORED_DIRS = {".venv", "node_modules", "mutants", "__pycache__"}
_TS_SUFFIXES = {".ts", ".js"}
_TS_COMMENT_PREFIXES = ("//", "/*", "*", "*/")
_TS_TEST_SUFFIXES = (".test.ts", ".spec.ts")


@dataclass(frozen=True)
class RatioReport:
    source_loc: int
    test_loc: int
    money_source_loc: int
    money_test_loc: int

    @property
    def ratio(self) -> float | None:
        return None if self.source_loc == 0 else self.test_loc / self.source_loc

    @property
    def money_ratio(self) -> float | None:
        if self.money_source_loc == 0:
            return None
        return self.money_test_loc / self.money_source_loc


def count_loc(path: Path) -> int:
    prefixes: tuple[str, ...] = (
        _TS_COMMENT_PREFIXES if path.suffix in _TS_SUFFIXES else ("#",)
    )
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith(prefixes):
            count += 1
    return count


def _is_ts_test(rel: str) -> bool:
    return rel.endswith(_TS_TEST_SUFFIXES)


def _is_source(rel: str) -> bool:
    if rel.startswith(("scanner/", "scripts/")):
        return rel.endswith(".py")
    if rel.startswith("worker/src/"):
        return rel.endswith(".ts") and not _is_ts_test(rel)
    return False


def _is_test(rel: str) -> bool:
    if rel.startswith("tests/"):
        return rel.endswith(".py") and not rel.startswith("tests/fixtures/")
    if rel.startswith("worker/test/"):
        return rel.endswith(".ts")
    if rel.startswith("worker/src/"):
        return _is_ts_test(rel)
    return False


def _is_money_test(rel: str, money_modules: Sequence[str]) -> bool:
    if rel.startswith("worker/"):
        return "worker/src" in money_modules
    parts = rel.split("/")
    if len(parts) < 3:  # tests/<type>/<...>
        return False
    mirrored = "/".join(parts[2:])
    for module in money_modules:
        if not module.startswith("scanner/"):
            continue
        inner = module.removeprefix("scanner/")
        if inner.endswith(".py"):
            stem = inner.removesuffix(".py")
            parent, _, name = stem.rpartition("/")
            test_dir, _, test_file = mirrored.rpartition("/")
            if mirrored.startswith(stem + "/"):
                return True
            if test_dir == parent and test_file.startswith(f"test_{name}"):
                return True
        elif mirrored.startswith(inner.rstrip("/") + "/"):
            return True
    return False


def compute(root: Path, money_modules: Sequence[str]) -> RatioReport:
    modules = tuple(money_modules)
    source = test = money_source = money_test = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if _IGNORED_DIRS.intersection(rel_parts):
            continue
        rel = "/".join(rel_parts)
        if _is_source(rel):
            loc = count_loc(path)
            source += loc
            if is_money_source(rel, modules):
                money_source += loc
        elif _is_test(rel):
            loc = count_loc(path)
            test += loc
            if _is_money_test(rel, modules):
                money_test += loc
    return RatioReport(source, test, money_source, money_test)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    root: Path = args.root
    gates = load_gates(root / "pyproject.toml")
    report = compute(root, gates.money_modules)

    overall_ok = report.ratio is None or report.ratio >= gates.ratio_overall
    money_ok = report.money_ratio is None or report.money_ratio >= gates.ratio_money
    print(
        f"test ratio overall: {format_value(report.ratio)} "
        f"({report.test_loc} test / {report.source_loc} source LOC), "
        f"gate >= {gates.ratio_overall:.1f}: {'PASS' if overall_ok else 'FAIL'}"
    )
    print(
        f"test ratio money:   {format_value(report.money_ratio)} "
        f"({report.money_test_loc} test / {report.money_source_loc} source LOC), "
        f"gate >= {gates.ratio_money:.1f}: {'PASS' if money_ok else 'FAIL'}"
    )
    return 0 if overall_ok and money_ok else 1


if __name__ == "__main__":
    sys.exit(main())
