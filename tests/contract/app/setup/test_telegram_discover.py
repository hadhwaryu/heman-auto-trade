"""scanner/app/setup/telegram_discover.py: list chat IDs from getUpdates (SPEC §25 item 2)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
import requests
import responses

from scanner.app.setup.telegram_discover import (
    WebhookActiveError,
    extract_chats,
    fetch_updates,
    main,
)

TOKEN = "555666777:AAdiscoverSecretToken_zzz"
URL = f"https://api.telegram.org/bot{TOKEN}/getUpdates"

# Recorded-shape getUpdates body: groups seen via /start, a supergroup via my_chat_member,
# a private chat, a channel post, an edited message, and a repeated chat.
UPDATES: dict[str, Any] = {
    "ok": True,
    "result": [
        {
            "update_id": 1001,
            "message": {
                "message_id": 1,
                "from": {"id": 42, "is_bot": False, "first_name": "Heman"},
                "chat": {"id": -4001, "title": "Scanner", "type": "group",
                         "all_members_are_administrators": True},
                "date": 1759500000,
                "text": "/start",
                "entities": [{"offset": 0, "length": 6, "type": "bot_command"}],
            },
        },
        {
            "update_id": 1002,
            "my_chat_member": {
                "chat": {"id": -1009001, "title": "Scanner Test", "type": "supergroup"},
                "from": {"id": 42, "is_bot": False, "first_name": "Heman"},
                "date": 1759500001,
                "old_chat_member": {"status": "left"},
                "new_chat_member": {"status": "member"},
            },
        },
        {
            "update_id": 1003,
            "message": {
                "message_id": 2,
                "chat": {"id": 42, "first_name": "Heman", "type": "private"},
                "date": 1759500002,
                "text": "/start",
            },
        },
        {
            "update_id": 1004,
            "channel_post": {
                "message_id": 3,
                "chat": {"id": -1007777, "title": "Alerts Channel", "type": "channel"},
                "date": 1759500003,
                "text": "hi",
            },
        },
        {
            "update_id": 1005,
            "edited_message": {
                "message_id": 1,
                "chat": {"id": -4001, "title": "Scanner", "type": "group"},
                "date": 1759500004,
                "text": "/start@bot",
            },
        },
        {"update_id": 1006, "callback_query": {"id": "x", "data": "y"}},
    ],
}  # fmt: skip

EXPECTED = [
    {"id": -1007777, "title": "Alerts Channel", "type": "channel"},
    {"id": 42, "title": "Heman", "type": "private"},
    {"id": -4001, "title": "Scanner", "type": "group"},
    {"id": -1009001, "title": "Scanner Test", "type": "supergroup"},
]


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


# --------------------------------------------------------------------------- extract_chats


def test_extract_chats_unique_sorted_by_title() -> None:
    assert extract_chats(UPDATES) == EXPECTED


def test_extract_chats_empty() -> None:
    assert extract_chats({"ok": True, "result": []}) == []


def test_extract_chats_ignores_updates_without_chat() -> None:
    assert extract_chats({"ok": True, "result": [{"update_id": 1, "poll": {"id": "p"}}]}) == []


# --------------------------------------------------------------------------- fetch_updates


def test_fetch_updates_returns_body(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, json=UPDATES)
    assert fetch_updates(requests.Session(), TOKEN) == UPDATES


def test_fetch_updates_409_means_webhook_active(rsps: responses.RequestsMock) -> None:
    rsps.get(
        URL,
        status=409,
        json={"ok": False, "error_code": 409,
              "description": "Conflict: can't use getUpdates method while webhook is active"},
    )  # fmt: skip
    with pytest.raises(WebhookActiveError):
        fetch_updates(requests.Session(), TOKEN)


@pytest.mark.parametrize("status", [401, 404, 500])
def test_fetch_updates_other_errors_never_leak_token(
    rsps: responses.RequestsMock, status: int
) -> None:
    rsps.get(URL, status=status, json={"ok": False, "error_code": status, "description": "x"})
    with pytest.raises(RuntimeError) as excinfo:
        fetch_updates(requests.Session(), TOKEN)
    assert TOKEN not in str(excinfo.value)


# --------------------------------------------------------------------------- main


def test_main_prints_each_chat(
    rsps: responses.RequestsMock, capsys: pytest.CaptureFixture[str]
) -> None:
    rsps.get(URL, json=UPDATES)
    rc = main([], env={"TELEGRAM_BOT_TOKEN": TOKEN}, session=requests.Session())
    out = capsys.readouterr()
    assert rc == 0
    assert "Scanner (group): -4001" in out.out
    assert "Scanner Test (supergroup): -1009001" in out.out
    assert "Heman (private): 42" in out.out
    assert "Alerts Channel (channel): -1007777" in out.out
    assert TOKEN not in out.out + out.err


def test_main_no_chats_prints_start_hint(
    rsps: responses.RequestsMock, capsys: pytest.CaptureFixture[str]
) -> None:
    rsps.get(URL, json={"ok": True, "result": []})
    rc = main([], env={"TELEGRAM_BOT_TOKEN": TOKEN}, session=requests.Session())
    out = capsys.readouterr()
    assert rc == 0
    assert "/start" in out.out + out.err
    assert TOKEN not in out.out + out.err


def test_main_webhook_active_returns_1_with_hint(
    rsps: responses.RequestsMock, capsys: pytest.CaptureFixture[str]
) -> None:
    rsps.get(URL, status=409, json={"ok": False, "error_code": 409, "description": "Conflict"})
    rc = main([], env={"TELEGRAM_BOT_TOKEN": TOKEN}, session=requests.Session())
    out = capsys.readouterr()
    assert rc == 1
    assert (out.out + out.err).strip() != ""
    assert "webhook" in (out.out + out.err).lower()
    assert TOKEN not in out.out + out.err


@pytest.mark.parametrize("env", [{}, {"TELEGRAM_BOT_TOKEN": ""}])
def test_main_missing_token_returns_1(rsps: responses.RequestsMock, env: dict[str, str]) -> None:
    assert main([], env=env, session=requests.Session()) == 1
    assert len(rsps.calls) == 0


def test_main_http_error_returns_nonzero_without_token(
    rsps: responses.RequestsMock, capsys: pytest.CaptureFixture[str]
) -> None:
    rsps.get(URL, status=401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})
    try:
        rc = main([], env={"TELEGRAM_BOT_TOKEN": TOKEN}, session=requests.Session())
    except RuntimeError as exc:  # raising is acceptable as long as the token stays hidden
        assert TOKEN not in str(exc)
        rc = 1
    out = capsys.readouterr()
    assert rc != 0
    assert TOKEN not in out.out + out.err
