"""verify_apis pure helpers: secrets check, report, summary, redaction (SPEC §2.3, §22, §25)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from scanner.app.setup.verify_apis import (
    REQUIRED_SECRETS,
    Check,
    build_report,
    check_secrets,
    redact,
    render_summary,
)

# SETUP.md Step 5, in order.
SETUP_SECRETS = [
    "MASSIVE_API_KEY",
    "FINNHUB_API_KEY",
    "ANTHROPIC_API_KEY",
    "ALPACA_API_KEY_ID",
    "ALPACA_API_SECRET_KEY",
    "TELEGRAM_BOT_TOKEN",
    "APPROVAL_HMAC_SECRET",
    "TELEGRAM_WEBHOOK_SECRET",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
    "GH_DISPATCH_TOKEN",
]
HMAC_64 = "Ab3" * 21 + "Z"  # 64 letters/digits (SETUP Step 2)


def _env(**over: str) -> dict[str, str]:
    env = {name: f"value-for-{name.lower()}-xyz" for name in SETUP_SECRETS}
    env["APPROVAL_HMAC_SECRET"] = HMAC_64
    env["TELEGRAM_WEBHOOK_SECRET"] = "q9" * 32
    env.update(over)
    return env


# --------------------------------------------------------------------------- check_secrets


def test_required_secrets_match_setup_step_5_in_order() -> None:
    assert list(REQUIRED_SECRETS) == SETUP_SECRETS


def test_all_present_pass_in_order() -> None:
    checks = check_secrets(_env())
    assert [c.name for c in checks] == [f"secret:{n}" for n in SETUP_SECRETS]
    assert all(c.status == "PASS" for c in checks)


@pytest.mark.parametrize("name", SETUP_SECRETS)
def test_missing_secret_fails(name: str) -> None:
    env = _env()
    del env[name]
    by = {c.name: c for c in check_secrets(env)}
    assert by[f"secret:{name}"].status == "FAIL"
    assert sum(c.status == "FAIL" for c in by.values()) == 1


@pytest.mark.parametrize("name", SETUP_SECRETS)
def test_empty_secret_fails(name: str) -> None:
    by = {c.name: c for c in check_secrets(_env(**{name: ""}))}
    assert by[f"secret:{name}"].status == "FAIL"


@pytest.mark.parametrize("name", ["APPROVAL_HMAC_SECRET", "TELEGRAM_WEBHOOK_SECRET"])
@pytest.mark.parametrize(
    ("value", "status"),
    [
        ("a" * 64, "PASS"),  # exactly 64 letters
        ("7" * 64, "PASS"),  # exactly 64 digits
        ("aB3" * 21 + "x", "PASS"),  # 64 mixed
        ("a" * 63, "FAIL"),  # just short
        ("a" * 65, "FAIL"),  # just long
        ("a" * 63 + "-", "FAIL"),  # 64 but a symbol
        ("a" * 63 + "_", "FAIL"),
        ("a" * 63 + " ", "FAIL"),
        ("a" * 63 + "é", "FAIL"),  # non-ASCII letter
    ],
)
def test_random_secrets_must_be_64_alnum(name: str, value: str, status: str) -> None:
    by = {c.name: c for c in check_secrets(_env(**{name: value}))}
    assert by[f"secret:{name}"].status == status


def test_other_secrets_have_no_length_rule() -> None:
    by = {c.name: c for c in check_secrets(_env(MASSIVE_API_KEY="x", GH_DISPATCH_TOKEN="a-b_c"))}
    assert by["secret:MASSIVE_API_KEY"].status == "PASS"
    assert by["secret:GH_DISPATCH_TOKEN"].status == "PASS"


def test_secret_detail_never_contains_value() -> None:
    env = _env(APPROVAL_HMAC_SECRET="Zz" * 31 + "Q", TELEGRAM_WEBHOOK_SECRET="Yy9" * 30)
    for check in check_secrets(env):
        for value in env.values():
            assert value not in check.detail
            assert value not in json.dumps(dict(check.data), default=str)


def test_extra_env_vars_are_ignored() -> None:
    checks = check_secrets({**_env(), "PATH": "/usr/bin", "TELEGRAM_TEST_CHAT_ID": "-100"})
    assert len(checks) == 11


# --------------------------------------------------------------------------- Check


def test_check_defaults() -> None:
    c = Check(name="x", status="PASS", detail="ok")
    assert dict(c.data) == {}


# --------------------------------------------------------------------------- build_report

ANSWERS = {
    "oto_stop_limit": True,
    "oco_on_position": False,
    "patch_oco_stop_leg": None,
    "after_hours_day_queue": True,
    "duplicate_client_order_id": "rejected_422",
}


def _checks() -> list[Check]:
    return [
        Check("secret:MASSIVE_API_KEY", "PASS", "pass-detail-1"),
        Check("massive:float", "FAIL", "HTTP 403: plan tier too low", {"status": 403}),
        Check("alpaca:after_hours_queue", "SKIP", "market open; rerun outside market hours"),
        Check("anthropic:key", "PASS", "pass-detail-2"),
    ]


def test_build_report_exact() -> None:
    report = build_report(_checks(), ANSWERS, datetime(2026, 10, 3, 14, 0, tzinfo=UTC))
    assert report == {
        "schema_version": 1,
        "generated_at": "2026-10-03T14:00:00Z",
        "ok": False,
        "summary": {"PASS": 2, "FAIL": 1, "SKIP": 1},
        "checks": [
            {"name": "secret:MASSIVE_API_KEY", "status": "PASS", "detail": "pass-detail-1",
             "data": {}},
            {"name": "massive:float", "status": "FAIL", "detail": "HTTP 403: plan tier too low",
             "data": {"status": 403}},
            {"name": "alpaca:after_hours_queue", "status": "SKIP",
             "detail": "market open; rerun outside market hours", "data": {}},
            {"name": "anthropic:key", "status": "PASS", "detail": "pass-detail-2", "data": {}},
        ],
        "alpaca_answers": ANSWERS,
    }  # fmt: skip
    json.dumps(report)  # serializable


def test_build_report_ok_when_no_fail() -> None:
    checks = [Check("a", "PASS", "x"), Check("b", "SKIP", "y")]
    report = build_report(checks, ANSWERS, datetime(2026, 10, 3, 14, 0, tzinfo=UTC))
    assert report["ok"] is True
    assert report["summary"] == {"PASS": 1, "FAIL": 0, "SKIP": 1}


def test_build_report_empty() -> None:
    report = build_report([], {}, datetime(2026, 10, 3, 14, 0, tzinfo=UTC))
    assert report["ok"] is True
    assert report["summary"] == {"PASS": 0, "FAIL": 0, "SKIP": 0}
    assert report["checks"] == []


# --------------------------------------------------------------------------- render_summary


def test_render_summary() -> None:
    report = build_report(_checks(), ANSWERS, datetime(2026, 10, 3, 14, 0, tzinfo=UTC))
    text = render_summary(report)
    lines = text.splitlines()
    assert lines[0] == "verify_apis: 2 pass · 1 fail · 1 skip"
    # one line per FAIL and SKIP check with its name and detail
    assert any("massive:float" in ln and "HTTP 403: plan tier too low" in ln for ln in lines)
    assert any(
        "alpaca:after_hours_queue" in ln and "market open; rerun outside market hours" in ln
        for ln in lines
    )
    # PASS checks are not listed
    assert "pass-detail-1" not in text
    assert "secret:MASSIVE_API_KEY" not in text
    # one line per Alpaca answer
    assert "oto_stop_limit: yes" in text
    assert "oco_on_position: no" in text
    assert "patch_oco_stop_leg: n/a" in text
    assert "after_hours_day_queue: yes" in text
    assert any("duplicate_client_order_id" in ln and "rejected_422" in ln for ln in lines)


def test_render_summary_all_pass() -> None:
    report = build_report(
        [Check("a", "PASS", "fine")],
        dict.fromkeys(ANSWERS),
        datetime(2026, 10, 3, 14, 0, tzinfo=UTC),
    )
    text = render_summary(report)
    assert text.splitlines()[0] == "verify_apis: 1 pass · 0 fail · 0 skip"
    for key in ANSWERS:
        assert f"{key}: n/a" in text


# --------------------------------------------------------------------------- redact


def test_redact_replaces_every_occurrence() -> None:
    assert redact("key=abc123 and abc123!", ["abc123"]) == "key=*** and ***!"


def test_redact_longest_first() -> None:
    # Shortest-first would leave "***def".
    assert redact("abcdef abc", ["abc", "abcdef"]) == "*** ***"


def test_redact_ignores_empty_secret() -> None:
    assert redact("hello", ["", "zzz"]) == "hello"


def test_redact_multiple_secrets() -> None:
    assert redact("t=TOKEN1 k=KEY2", ["KEY2", "TOKEN1"]) == "t=*** k=***"
