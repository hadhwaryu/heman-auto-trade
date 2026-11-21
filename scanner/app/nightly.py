"""Nightly job orchestration (SPEC §3, §4–§13, §16, §21).

Runs the schedule guard, claims the daily run key, then posts via
``scanner.app.nightly_post`` (T10 body or stub). Failures notify
``SCAN FAILED: nightly <reason>``.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import requests

from scanner.adapters.market_calendar import XnysCalendar
from scanner.adapters.system_clock import SystemClock
from scanner.app.config import load_config
from scanner.app.failure_notice import format_scan_failed
from scanner.app.nightly_post import post_nightly_message
from scanner.app.run_keys import claim_run_key
from scanner.app.schedule_guard import should_run_job
from scanner.app.telegram_send import send_message
from scanner.ports.calendar import Calendar


class _Messenger(Protocol):
    def send(self, chat_id: str, text: str) -> None: ...


@dataclass(frozen=True)
class NightlyResult:
    skipped_reason: str | None = None
    posted: bool = False


def run_nightly(
    *,
    state_root: Path,
    calendar: Calendar,
    config: Mapping[str, Any],
    now_utc: datetime,
    messenger: _Messenger,
    chat_id: str,
    force: bool = False,
    post: Callable[..., str] | None = None,
) -> NightlyResult:
    zone = ZoneInfo(str(config["schedule"]["timezone"]))
    local_day = now_utc.astimezone(zone).date()

    if not force and not should_run_job(
        now_utc, job="nightly", calendar=calendar, config=config
    ):
        if not calendar.is_session(local_day):
            return NightlyResult(skipped_reason="not_a_session")
        return NightlyResult(skipped_reason="outside_schedule_window")

    if not force and not calendar.is_session(local_day):
        return NightlyResult(skipped_reason="not_a_session")

    if not claim_run_key(state_root, "nightly", local_day):
        return NightlyResult(skipped_reason="duplicate_run_key")

    post_fn = post or (
        lambda **kwargs: post_nightly_message(
            messenger=messenger,
            chat_id=chat_id,
            session_day=local_day,
            config=config,
        )
    )
    try:
        post_fn(
            messenger=messenger,
            chat_id=chat_id,
            session_day=local_day,
            config=config,
        )
    except Exception as exc:
        messenger.send(chat_id, format_scan_failed("nightly", str(exc)))
        raise
    return NightlyResult(posted=True)


class _EnvMessenger:
    def __init__(
        self, session: requests.Session, token: str, timeout: float
    ) -> None:
        self._session = session
        self._token = token
        self._timeout = timeout

    def send(self, chat_id: str, text: str) -> None:
        send_message(
            self._session,
            token=self._token,
            chat_id=chat_id,
            text=text,
            timeout=self._timeout,
        )


def _fixture_post(
    *,
    messenger: _Messenger,
    chat_id: str,
    session_day: object,
    config: Mapping[str, Any],
) -> str:
    """Build fixture NightlyView, write report, post HTML via ``post_nightly``."""
    del messenger, chat_id, session_day  # chat comes from TELEGRAM_* env for post_nightly
    fixture_dir = Path(os.environ["NIGHTLY_FIXTURE_DIR"])
    secret = os.environ.get("APPROVAL_HMAC_SECRET", "")
    if not secret:
        raise RuntimeError("APPROVAL_HMAC_SECRET required for fixture nightly")
    from scanner.app.nightly_assemble import assemble_fixture_nightly
    from scanner.app.nightly_pipeline import publish_nightly
    from scanner.app.nightly_post import post_nightly

    view, draft, messages = assemble_fixture_nightly(
        fixture_dir, config=config, hmac_secret=secret
    )
    # STATE_WT is the state-branch worktree root; reports/ lives beside state/.
    if os.environ.get("STATE_WT"):
        worktree = Path(os.environ["STATE_WT"])
    else:
        worktree = Path(os.environ.get("STATE_ROOT", "state")).parent
    dry_run = os.environ.get("NIGHTLY_DRY_RUN", "1").lower() in {"1", "true", "yes"}
    session = requests.Session()

    def poster(rendered: tuple[Any, ...]) -> int:
        return post_nightly(
            rendered,
            dry_run=dry_run,
            is_session=True,
            session=session,
        )

    publish_nightly(
        worktree_root=worktree,
        view=view,
        draft=draft,
        messages=messages,
        is_session=True,
        poster=poster,
    )
    return messages[0].text if messages else ""


def main(argv: list[str] | None = None) -> int:
    del argv  # reserved for future flags
    cfg = load_config()
    force = os.environ.get("NIGHTLY_FORCE", "").lower() in {"1", "true", "yes"}
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get(
        "TELEGRAM_TEST_CHAT_ID", ""
    )
    if not token or not chat_id:
        print("missing TELEGRAM_BOT_TOKEN or chat id", file=sys.stderr)
        return 1

    state_root = Path(os.environ.get("STATE_ROOT", "state"))
    timeout = float(cfg["data"]["http_timeout_seconds"])
    session = requests.Session()
    messenger = _EnvMessenger(session, token, timeout)
    clock = SystemClock()
    post = _fixture_post if os.environ.get("NIGHTLY_FIXTURE_DIR") else None
    result = run_nightly(
        state_root=state_root,
        calendar=XnysCalendar(),
        config=cfg,
        now_utc=clock.now(),
        messenger=messenger,
        chat_id=chat_id,
        force=force,
        post=post,
    )
    if result.skipped_reason:
        print(f"nightly skipped: {result.skipped_reason}")
        return 0
    print("nightly posted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
