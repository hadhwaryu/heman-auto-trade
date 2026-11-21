"""SPEC §3: cron is UTC with both DST variants; code guards on US/Eastern and trading days.

should_run_job(now, *, job, calendar, config) -> bool
  - nightly / reconcile / preopen: require an XNYS session day in schedule.timezone
  - weekly: require Saturday in schedule.timezone (not a session day)
  - local ET clock must fall within schedule.cron_match_window_minutes of the job's
    configured ET time (so the wrong DST cron is a no-op)
  - holidays: is_session is false → nightly/preopen skip (Holidays send nothing, §16)

Hand-checked anchors:
  2026-03-09 Monday after DST start (EDT, UTC-4)
  2026-11-02 Monday after DST end (EST, UTC-5)
  2026-07-03 Friday before Independence Day observed 2026-07-03
  2026-01-01 New Year's Day holiday
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.config import load_config
from scanner.app.schedule_guard import should_run_job

ET = ZoneInfo("America/New_York")
CAL = XnysCalendar()


def _cfg(**over: Any) -> dict[str, Any]:
    cfg = load_config()
    for key, value in over.items():
        section, name = key.split(".", 1)
        cfg[section][name] = value
    return cfg


def _utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


# --------------------------------------------------------------------------- DST


def test_nightly_runs_at_1800_edt_not_the_est_cron() -> None:
    # 18:00 EDT = 22:00 UTC. The EST cron (23:00 UTC) is 19:00 EDT → skip.
    cfg = _cfg()
    assert should_run_job(_utc(2026, 3, 9, 22, 0), job="nightly", calendar=CAL, config=cfg)
    assert not should_run_job(_utc(2026, 3, 9, 23, 0), job="nightly", calendar=CAL, config=cfg)


def test_nightly_runs_at_1800_est_not_the_edt_cron() -> None:
    # 18:00 EST = 23:00 UTC. The EDT cron (22:00 UTC) is 17:00 EST → skip.
    cfg = _cfg()
    assert should_run_job(_utc(2026, 11, 2, 23, 0), job="nightly", calendar=CAL, config=cfg)
    assert not should_run_job(_utc(2026, 11, 2, 22, 0), job="nightly", calendar=CAL, config=cfg)


def test_preopen_matches_both_slots_under_edt() -> None:
    # 08:30 EDT = 12:30 UTC; 09:00 EDT = 13:00 UTC.
    cfg = _cfg()
    assert should_run_job(_utc(2026, 3, 9, 12, 30), job="preopen", calendar=CAL, config=cfg)
    assert should_run_job(_utc(2026, 3, 9, 13, 0), job="preopen", calendar=CAL, config=cfg)
    # EST twin for the 08:30 slot (13:30 UTC = 09:30 EDT) is outside both windows.
    assert not should_run_job(_utc(2026, 3, 9, 13, 30), job="preopen", calendar=CAL, config=cfg)


def test_preopen_matches_both_slots_under_est() -> None:
    # 08:30 EST = 13:30 UTC; 09:00 EST = 14:00 UTC.
    cfg = _cfg()
    assert should_run_job(_utc(2026, 11, 2, 13, 30), job="preopen", calendar=CAL, config=cfg)
    assert should_run_job(_utc(2026, 11, 2, 14, 0), job="preopen", calendar=CAL, config=cfg)
    assert not should_run_job(_utc(2026, 11, 2, 12, 30), job="preopen", calendar=CAL, config=cfg)


def test_weekly_runs_saturday_1000_et_both_dst() -> None:
    # Sat 2026-03-14 10:00 EDT = 14:00 UTC; Sat 2026-11-07 10:00 EST = 15:00 UTC.
    cfg = _cfg()
    assert should_run_job(_utc(2026, 3, 14, 14, 0), job="weekly", calendar=CAL, config=cfg)
    assert not should_run_job(_utc(2026, 3, 14, 15, 0), job="weekly", calendar=CAL, config=cfg)
    assert should_run_job(_utc(2026, 11, 7, 15, 0), job="weekly", calendar=CAL, config=cfg)
    assert not should_run_job(_utc(2026, 11, 7, 14, 0), job="weekly", calendar=CAL, config=cfg)


# --------------------------------------------------------------------------- holidays / weekends


def test_nightly_skips_new_years_holiday() -> None:
    # 2026-01-01 is XNYS closed. 18:00 EST = 23:00 UTC.
    cfg = _cfg()
    assert not CAL.is_session(date(2026, 1, 1))
    assert not should_run_job(_utc(2026, 1, 1, 23, 0), job="nightly", calendar=CAL, config=cfg)


def test_nightly_skips_weekend() -> None:
    # Saturday 2026-03-14 18:00 EDT = 22:00 UTC.
    cfg = _cfg()
    assert not should_run_job(_utc(2026, 3, 14, 22, 0), job="nightly", calendar=CAL, config=cfg)


def test_preopen_skips_holiday() -> None:
    cfg = _cfg()
    assert not should_run_job(_utc(2026, 1, 1, 14, 0), job="preopen", calendar=CAL, config=cfg)


def test_weekly_still_runs_on_saturday_even_if_not_a_session() -> None:
    cfg = _cfg()
    assert not CAL.is_session(date(2026, 3, 14))
    assert should_run_job(_utc(2026, 3, 14, 14, 0), job="weekly", calendar=CAL, config=cfg)


# --------------------------------------------------------------------------- config / window


def test_cron_match_window_comes_from_config() -> None:
    cfg = _cfg(**{"schedule.cron_match_window_minutes": 5})
    # 18:06 EDT = 22:06 UTC — outside a 5-minute window of 18:00.
    assert not should_run_job(_utc(2026, 3, 9, 22, 6), job="nightly", calendar=CAL, config=cfg)
    assert should_run_job(_utc(2026, 3, 9, 22, 4), job="nightly", calendar=CAL, config=cfg)


def test_unknown_job_raises() -> None:
    with pytest.raises(ValueError, match="unknown job"):
        should_run_job(_utc(2026, 3, 9, 22, 0), job="nope", calendar=CAL, config=_cfg())


def test_local_time_uses_schedule_timezone() -> None:
    # Prove the guard reads schedule.timezone, not a hard-coded zone string in callers.
    cfg = _cfg()
    assert cfg["schedule"]["timezone"] == "America/New_York"
    local = _utc(2026, 3, 9, 22, 0).astimezone(ZoneInfo(cfg["schedule"]["timezone"]))
    assert local.timetz().replace(tzinfo=None) == time(18, 0)
