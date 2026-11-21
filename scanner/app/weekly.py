"""Weekly digest job orchestration (SPEC §3, §18, §21)."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from scanner.adapters.market_calendar import XnysCalendar
from scanner.adapters.system_clock import SystemClock
from scanner.app.config import load_config
from scanner.app.run_keys import claim_run_key
from scanner.app.schedule_guard import should_run_job
from scanner.ports.calendar import Calendar


@dataclass(frozen=True)
class WeeklyResult:
    skipped_reason: str | None = None
    digest: str | None = None


def _default_digest(*, state_root: Path, config: Mapping[str, Any]) -> str:
    """Thin weekly stub: T11 journal helpers are pure; report assembly stays here.

    Full digest/export wiring (reports/*.json → TradingView CSV) lands once T10
    writes nightly reports the weekly job can read.
    """
    del state_root, config
    return "weekly digest stub (awaiting nightly reports from T10)"


def run_weekly(
    *,
    state_root: Path,
    calendar: Calendar,
    config: Mapping[str, Any],
    now_utc: datetime,
    force: bool = False,
    digest: Callable[..., str] | None = None,
) -> WeeklyResult:
    zone = ZoneInfo(str(config["schedule"]["timezone"]))
    local = now_utc.astimezone(zone)

    if not force:
        if local.weekday() != 5:
            return WeeklyResult(skipped_reason="not_saturday")
        if not should_run_job(
            now_utc, job="weekly", calendar=calendar, config=config
        ):
            return WeeklyResult(skipped_reason="outside_schedule_window")

    day = local.date()
    if not claim_run_key(state_root, "weekly", day):
        return WeeklyResult(skipped_reason="duplicate_run_key")

    digest_fn = digest or (
        lambda **kwargs: _default_digest(state_root=state_root, config=config)
    )
    text = digest_fn(state_root=state_root, config=config)
    return WeeklyResult(digest=text)


def main(argv: list[str] | None = None) -> int:
    del argv
    cfg = load_config()
    force = os.environ.get("WEEKLY_FORCE", "").lower() in {"1", "true", "yes"}
    state_root = Path(os.environ.get("STATE_ROOT", "state"))
    result = run_weekly(
        state_root=state_root,
        calendar=XnysCalendar(),
        config=cfg,
        now_utc=SystemClock().now(),
        force=force,
    )
    if result.skipped_reason:
        print(f"weekly skipped: {result.skipped_reason}")
        return 0
    print(result.digest or "weekly done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
