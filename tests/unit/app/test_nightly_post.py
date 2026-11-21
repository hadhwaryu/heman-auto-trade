"""scanner.app.nightly_post: T10 hook with T12 stub fallback."""

from __future__ import annotations

from datetime import date

from scanner.app.config import load_config
from scanner.app.nightly_post import post_nightly_message


class _Messenger:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send(self, chat_id: str, text: str) -> None:
        self.sent.append((chat_id, text))


def test_stub_posts_placeholder() -> None:
    messenger = _Messenger()
    text = post_nightly_message(
        messenger=messenger,
        chat_id="test",
        session_day=date(2026, 3, 9),
        config=load_config(),
    )
    assert "2026-03-09" in text
    assert "placeholder" in text.lower() or "stub" in text.lower()
    assert messenger.sent == [("test", text)]


def test_render_hook_overrides_stub() -> None:
    messenger = _Messenger()
    text = post_nightly_message(
        messenger=messenger,
        chat_id="test",
        session_day=date(2026, 3, 9),
        config=load_config(),
        render=lambda session_day: f"real-{session_day.isoformat()}",
    )
    assert text == "real-2026-03-09"
    assert messenger.sent == [("test", text)]
