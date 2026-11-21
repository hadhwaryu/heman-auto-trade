"""DST/holiday guards for scheduled jobs (SPEC §3).

Cron triggers are UTC with both DST variants. This module decides whether the
current instant matches a configured ET slot on a valid calendar day.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from scanner.ports.calendar import Calendar

_SESSION_JOBS = frozenset({"nightly", "preopen", "reconcile"})
_WEEKLY_JOBS = frozenset({"weekly"})


def _parse_hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def _job_slots(job: str, config: Mapping[str, Any]) -> list[time]:
    schedule = config["schedule"]
    if job == "nightly":
        return [_parse_hhmm(str(schedule["nightly_et"]))]
    if job == "preopen":
        raw: Sequence[Any] = schedule["preopen_et"]
        return [_parse_hhmm(str(item)) for item in raw]
    if job == "reconcile":
        return [_parse_hhmm(str(schedule["reconcile_et"]))]
    if job == "weekly":
        # "Sat 10:00" → time only; weekday checked separately.
        token = str(schedule["weekly_et"]).split()[-1]
        return [_parse_hhmm(token)]
    raise ValueError(f"unknown job: {job}")


def _within_window(local: datetime, slot: time, window_minutes: int) -> bool:
    slot_dt = local.replace(hour=slot.hour, minute=slot.minute, second=0, microsecond=0)
    delta = local - slot_dt
    if delta < timedelta(0):
        return False
    return delta < timedelta(minutes=window_minutes)


def should_run_job(
    now: datetime,
    *,
    job: str,
    calendar: Calendar,
    config: Mapping[str, Any],
) -> bool:
    """Return True when ``now`` is the right ET slot for ``job`` on a valid day."""
    if job not in _SESSION_JOBS | _WEEKLY_JOBS:
        raise ValueError(f"unknown job: {job}")

    zone = ZoneInfo(str(config["schedule"]["timezone"]))
    local = now.astimezone(zone)
    today = local.date()
    window = int(config["schedule"]["cron_match_window_minutes"])

    if job in _SESSION_JOBS:
        if not calendar.is_session(today):
            return False
    elif job in _WEEKLY_JOBS and local.weekday() != 5:
        # weekly_et is "Sat HH:MM" — require Saturday in the configured timezone.
        return False

    return any(_within_window(local, slot, window) for slot in _job_slots(job, config))
