"""SPEC §2.2/§20.3: all time comes from the Clock port; core never reads the wall clock.

import-linter forbids the `time` module in core, but `datetime.now()` / `date.today()`
would slip through, so scan the source (review fix).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3] / "scanner" / "core"
FORBIDDEN = re.compile(r"\b(datetime\.(now|utcnow|today)|date\.today)\s*\(")
FILES = sorted(CORE.rglob("*.py"))


def test_core_has_python_files() -> None:
    assert FILES


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(CORE)))
def test_no_wall_clock_reads_in_core(path: Path) -> None:
    hits = [
        f"{path.name}:{n}: {line.strip()}"
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if FORBIDDEN.search(line)
    ]
    assert not hits, hits


@pytest.mark.parametrize(
    "line", ["x = datetime.now(UTC)", "d = date.today()", "t = datetime.utcnow()"]
)
def test_pattern_catches_wall_clock_reads(line: str) -> None:
    assert FORBIDDEN.search(line)
