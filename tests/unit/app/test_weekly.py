"""SPEC §3 / §18: weekly digest job orchestration (guards + run key)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from scanner.app.config import load_config
from scanner.app.weekly import run_weekly


class _Cal:
    def is_session(self, d: date) -> bool:
        return False


def test_weekly_skips_non_saturday(tmp_path: Path) -> None:
    # Monday 2026-03-09 10:00 EDT = 14:00 UTC
    result = run_weekly(
        state_root=tmp_path,
        calendar=_Cal(),
        config=load_config(),
        now_utc=datetime(2026, 3, 9, 14, 0, tzinfo=UTC),
        force=False,
        digest=lambda **_: "ok",
    )
    assert result.skipped_reason == "not_saturday"


def test_weekly_force_runs_digest(tmp_path: Path) -> None:
    calls: list[str] = []

    def _digest(**_: Any) -> str:
        calls.append("ok")
        return "ok"

    result = run_weekly(
        state_root=tmp_path,
        calendar=_Cal(),
        config=load_config(),
        now_utc=datetime(2026, 3, 9, 14, 0, tzinfo=UTC),
        force=True,
        digest=_digest,
    )
    assert result.skipped_reason is None
    assert calls == ["ok"]
