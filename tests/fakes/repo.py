"""Helpers that build tiny fake repositories in tmp_path for the CI gate scripts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

# SPEC §20.1 gate values; tests override single keys to prove nothing is hard-coded.
SPEC_GATES: dict[str, Any] = {
    "ratio_overall": 2.0,
    "ratio_money": 3.0,
    "line_coverage_overall": 95.0,
    "branch_coverage_overall": 90.0,
    "line_coverage_money": 100.0,
    "branch_coverage_money": 100.0,
    "mutation_score_money": 90.0,
    "money_modules": [
        "scanner/core/risk",
        "scanner/core/allocation",
        "scanner/core/execution",
        "scanner/core/positions",
        "scanner/adapters/alpaca_paper.py",
        "worker/src",
    ],
}


def _toml_value(value: Any) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(f'"{v}"' for v in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    return repr(value)


def write_pyproject(root: Path, drop: tuple[str, ...] = (), **overrides: Any) -> Path:
    """Write <root>/pyproject.toml with a [tool.gates] table (SPEC values unless overridden)."""
    gates = {**SPEC_GATES, **overrides}
    lines = ["[project]", 'name = "fake"', "", "[tool.gates]"]
    for key, value in gates.items():
        if key in drop:
            continue
        lines.append(f"{key} = {_toml_value(value)}")
    path = root / "pyproject.toml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_code(root: Path, rel: str, n: int) -> Path:
    """Write a file with exactly ``n`` counted code lines.

    Every code line is followed by a comment-only line and a blank line, so a counter
    that counts comments or blanks gets 3n instead of n.
    """
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".py":
        body = [f"x_{i} = {i}\n    # comment {i}\n\n" for i in range(n)]
    else:
        body = [f"const x{i} = {i};\n  // comment {i}\n\n" for i in range(n)]
    path.write_text("".join(body), encoding="utf-8")
    return path
