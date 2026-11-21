"""SPEC §3 / §16 / §21: nightly job orchestration.

run_nightly(...):
  - holiday/DST guard (unless force=True for workflow_dispatch tests)
  - claim run key once per job per day
  - call nightly_post (T10) when available; else stub posts to the chat
  - on failure → SCAN FAILED: nightly <reason>

Done-when: manual workflow_dispatch of the nightly job posts to the test chat
(covered here by force=True + Messenger fake; workflow YAML wires TELEGRAM_TEST_CHAT_ID).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from scanner.app.config import load_config
from scanner.app.failure_notice import format_scan_failed
from scanner.app.nightly import run_nightly
from scanner.app.run_keys import claim_run_key


class _Cal:
    def __init__(self, sessions: set[date]) -> None:
        self._sessions = sessions

    def is_session(self, d: date) -> bool:
        return d in self._sessions


class _Messenger:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, chat_id: str, text: str) -> None:
        self.sent.append((chat_id, text))


def _cfg() -> dict[str, Any]:
    return load_config()


def test_holiday_skips_without_posting(tmp_path: Path) -> None:
    messenger = _Messenger()
    result = run_nightly(
        state_root=tmp_path,
        calendar=_Cal(set()),
        config=_cfg(),
        now_utc=datetime(2026, 1, 1, 23, 0, tzinfo=UTC),
        messenger=messenger,
        chat_id="test-chat",
        force=False,
        post=lambda **_: "posted",
    )
    assert result.skipped_reason == "not_a_session"
    assert messenger.sent == []


def test_duplicate_run_key_skips_second_post(tmp_path: Path) -> None:
    day = date(2026, 3, 9)
    assert claim_run_key(tmp_path, "nightly", day) is True
    messenger = _Messenger()
    result = run_nightly(
        state_root=tmp_path,
        calendar=_Cal({day}),
        config=_cfg(),
        now_utc=datetime(2026, 3, 9, 22, 0, tzinfo=UTC),
        messenger=messenger,
        chat_id="test-chat",
        force=False,
        post=lambda **_: "posted",
    )
    assert result.skipped_reason == "duplicate_run_key"
    assert messenger.sent == []


def test_force_posts_to_chat_even_outside_window(tmp_path: Path) -> None:
    day = date(2026, 3, 9)
    messenger = _Messenger()
    posts: list[str] = []

    def _post(**_: Any) -> str:
        posts.append("ok")
        messenger.send("test-chat", "nightly stub")
        return "ok"

    result = run_nightly(
        state_root=tmp_path,
        calendar=_Cal({day}),
        config=_cfg(),
        now_utc=datetime(2026, 3, 9, 12, 0, tzinfo=UTC),  # not 18:00 ET
        messenger=messenger,
        chat_id="test-chat",
        force=True,
        post=_post,
    )
    assert result.skipped_reason is None
    assert posts == ["ok"]
    assert messenger.sent == [("test-chat", "nightly stub")]


def test_failure_sends_scan_failed_notice(tmp_path: Path) -> None:
    day = date(2026, 3, 9)
    messenger = _Messenger()

    def _boom(**_: Any) -> str:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        run_nightly(
            state_root=tmp_path,
            calendar=_Cal({day}),
            config=_cfg(),
            now_utc=datetime(2026, 3, 9, 22, 0, tzinfo=UTC),
            messenger=messenger,
            chat_id="test-chat",
            force=False,
            post=_boom,
        )
    assert messenger.sent == [("test-chat", format_scan_failed("nightly", "boom"))]
