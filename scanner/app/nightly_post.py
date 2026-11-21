"""Nightly Telegram post entrypoint (SPEC §16).

T10 owns the real HTML message + report JSON. Until that lands on main, this
stub posts a short placeholder so a manual ``workflow_dispatch`` of nightly.yml
can prove delivery to the test chat (T12 Done-when).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, Protocol


class _Messenger(Protocol):
    def send(self, chat_id: str, text: str) -> None: ...


def post_nightly_message(
    *,
    messenger: _Messenger,
    chat_id: str,
    session_day: date,
    config: Mapping[str, Any],
    render: Callable[..., str] | None = None,
) -> str:
    """Post the nightly message. ``render`` is the T10 hook when provided."""
    del config  # thresholds live in config; stub does not read them yet
    if render is not None:
        text = render(session_day=session_day)
    else:
        text = (
            f"⚠️ Nightly stub {session_day.isoformat()} "
            "(T10 nightly message not merged yet)"
        )
    messenger.send(chat_id, text)
    return text
