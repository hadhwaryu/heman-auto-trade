"""verify_apis.main: end-to-end with every service faked (SPEC §25 item 1, §2.3/§22 secrets).

Results go to state/verify_report.json and the test chat; no secret value may appear in the
written file, stdout/stderr, logs or the Telegram text.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import requests
import responses

from scanner.app.setup.verify_apis import main, render_summary
from tests.fakes.alpaca_http import FakeAlpaca
from tests.fakes.clock import FrozenClock

HMAC = "H" * 32 + "7" * 32
WEBHOOK = "w1" * 32
ENV: dict[str, str] = {
    "MASSIVE_API_KEY": "msvSecretKey_9f8e7d6c5b",
    "FINNHUB_API_KEY": "fhSecretKey_1a2b3c4d5e",
    "ANTHROPIC_API_KEY": "sk-ant-secret-0a1b2c3d4e",
    "ALPACA_API_KEY_ID": "PKSECRETKEYID12345678",
    "ALPACA_API_SECRET_KEY": "alpacaSecretValue_zyxwvutsrq",
    "TELEGRAM_BOT_TOKEN": "987654321:AAsecretTelegramToken_qwerty",
    "APPROVAL_HMAC_SECRET": HMAC,
    "TELEGRAM_WEBHOOK_SECRET": WEBHOOK,
    "CLOUDFLARE_API_TOKEN": "cfSecretToken_5566778899",
    "CLOUDFLARE_ACCOUNT_ID": "acc0secret0id0aabbccddeeff00112",
    "GH_DISPATCH_TOKEN": "github_pat_SECRET_00998877",
    "TELEGRAM_TEST_CHAT_ID": "-1009876543210",
    "GITHUB_REPOSITORY": "hadhwaryu/heman_scan_auto",
}
SECRET_NAMES = [
    "MASSIVE_API_KEY", "FINNHUB_API_KEY", "ANTHROPIC_API_KEY", "ALPACA_API_KEY_ID",
    "ALPACA_API_SECRET_KEY", "TELEGRAM_BOT_TOKEN", "APPROVAL_HMAC_SECRET",
    "TELEGRAM_WEBHOOK_SECRET", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID",
    "GH_DISPATCH_TOKEN",
]  # fmt: skip
NOW = datetime(2026, 10, 3, 14, 0, tzinfo=UTC)
TG = "https://api.telegram.org"


class Services:
    """Fakes for every non-Alpaca service; `fail=True` makes each one echo secrets in errors."""

    def __init__(self, rsps: responses.RequestsMock, env: dict[str, str], fail: bool) -> None:
        self.sent: list[dict[str, Any]] = []
        token = env.get("TELEGRAM_BOT_TOKEN", "")
        if fail:
            rsps.get(
                re.compile(r"https://api\.massive\.com/.*"),
                status=500,
                body=f"internal error for apiKey={env['MASSIVE_API_KEY']}",
            )
            rsps.get(
                re.compile(r"https://finnhub\.io/api/v1/.*"),
                body=requests.ConnectionError(
                    f"Max retries exceeded: /calendar/earnings?token={env['FINNHUB_API_KEY']}"
                ),
            )
            rsps.get(
                "https://api.anthropic.com/v1/models",
                status=401,
                json={"type": "error", "error": {"type": "authentication_error",
                      "message": f"invalid x-api-key: {env['ANTHROPIC_API_KEY']}"}},
            )  # fmt: skip
            rsps.get(
                f"{TG}/bot{token}/getMe",
                status=401,
                json={"ok": False, "description": f"Unauthorized bot{token}"},
            )
            rsps.get(
                re.compile(r"https://api\.cloudflare\.com/client/v4/.*"),
                status=403,
                json={"success": False, "errors": [{"message": (
                    f"token {env['CLOUDFLARE_API_TOKEN']} has no access to "
                    f"account {env['CLOUDFLARE_ACCOUNT_ID']}")}]},
            )  # fmt: skip
            # A non-HTTP exception escaping a section, carrying a secret in its message.
            rsps.get(
                re.compile(r"https://api\.github\.com/.*"),
                body=RuntimeError(f"proxy failure for Bearer {env['GH_DISPATCH_TOKEN']}"),
            )
        else:
            rsps.get(
                re.compile(r"https://api\.massive\.com/.*"),
                json={"status": "OK", "request_id": "r1", "results": []},
            )
            rsps.get(
                re.compile(r"https://finnhub\.io/api/v1/calendar/earnings.*"),
                json={"earningsCalendar": []},
            )
            rsps.get(
                re.compile(r"https://finnhub\.io/api/v1/stock/metric.*"),
                json={"metric": {"epsGrowthQuarterlyYoy": 10.0,
                                 "revenueGrowthQuarterlyYoy": 20.0}, "symbol": "AAPL"},
            )  # fmt: skip
            rsps.get("https://api.anthropic.com/v1/models", json={"data": []})
            rsps.get(
                f"{TG}/bot{token}/getMe",
                json={"ok": True, "result": {"id": 1, "is_bot": True, "username": "scan_bot"}},
            )
            rsps.get(
                "https://api.cloudflare.com/client/v4/user/tokens/verify",
                json={"result": {"status": "active"}, "success": True},
            )
            rsps.get(
                re.compile(r"https://api\.cloudflare\.com/client/v4/accounts/.*/workers/scripts"),
                json={"result": [], "success": True},
            )
            rsps.get(re.compile(r"https://api\.github\.com/repos/.*"), json={"id": 1})
        rsps.add_callback(responses.POST, f"{TG}/bot{token}/sendMessage", callback=self._send)

    def _send(self, request: Any) -> tuple[int, dict[str, str], str]:
        self.sent.append(json.loads(request.body))
        return 200, {"Content-Type": "application/json"}, '{"ok": true, "result": {}}'


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def _main(tmp_path: Path, env: dict[str, str], extra: list[str] | None = None) -> tuple[int, Path]:
    out = tmp_path / "nested" / "dir" / "verify_report.json"
    rc = main(
        ["--out", str(out), *(extra or [])],
        env=env,
        session=requests.Session(),
        clock=FrozenClock(NOW),
        sleep=lambda _s: None,
    )
    return rc, out


def test_all_green_writes_report_posts_summary_and_returns_0(
    rsps: responses.RequestsMock, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    services = Services(rsps, ENV, fail=False)
    alpaca = FakeAlpaca(symbol="SPY", is_open=False)  # config setup.verify_probe_symbol = SPY
    alpaca.register(rsps)

    rc, out = _main(tmp_path, ENV)

    assert rc == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["schema_version"] == 1
    assert report["generated_at"] == "2026-10-03T14:00:00Z"
    assert report["ok"] is True
    names = [c["name"] for c in report["checks"]]
    for expected in (
        *[f"secret:{n}" for n in SECRET_NAMES],
        "massive:grouped_daily", "massive:plan",
        "finnhub:earnings_calendar", "finnhub:basic_financials",
        "anthropic:key", "telegram:bot", "cloudflare:token", "cloudflare:workers",
        "github:dispatch_token",
        "alpaca:paper_account", "alpaca:oto_stop_limit", "alpaca:duplicate_client_order_id",
        "alpaca:after_hours_queue", "alpaca:oco_on_position", "alpaca:patch_oco_stop_leg",
    ):  # fmt: skip
        assert expected in names, expected
    statuses = [c["status"] for c in report["checks"]]
    assert report["summary"] == {s: statuses.count(s) for s in ("PASS", "FAIL", "SKIP")}
    assert report["summary"]["FAIL"] == 0
    assert report["alpaca_answers"] == {
        "oto_stop_limit": True,
        "oco_on_position": None,
        "patch_oco_stop_leg": None,
        "after_hours_day_queue": True,
        "duplicate_client_order_id": "rejected_422",
    }
    # the summary goes to the test chat and stdout
    assert len(services.sent) == 1
    assert str(services.sent[0]["chat_id"]) == "-1009876543210"
    assert services.sent[0]["text"] == render_summary(report)
    assert render_summary(report).splitlines()[0] in capsys.readouterr().out


def test_probe_settings_come_from_config(rsps: responses.RequestsMock, tmp_path: Path) -> None:
    Services(rsps, ENV, fail=False)
    alpaca = FakeAlpaca(symbol="SPY")
    alpaca.register(rsps)
    _main(tmp_path, ENV)
    # far_mult "2" from config: 571.234 x 2 -> 1142.47 (ceil), 571.234 / 2 -> 285.61 (floor)
    oto = alpaca.posts("-oto")[0].body
    assert oto["symbol"] == "SPY"
    assert oto["stop_price"] == "1142.47"
    assert oto["stop_loss"] == {"stop_price": "285.61"}
    assert oto["client_order_id"].startswith("ms-verify-")
    # reference ticker AAPL from config for Massive per-ticker calls
    massive_urls = [c.request.url for c in rsps.calls if "api.massive.com" in c.request.url]
    assert any("/v3/reference/tickers/AAPL" in u for u in massive_urls)


def test_run_id_is_derived_from_the_clock(rsps: responses.RequestsMock, tmp_path: Path) -> None:
    Services(rsps, ENV, fail=False)
    alpaca = FakeAlpaca()
    alpaca.register(rsps)
    _main(tmp_path, ENV)
    first = alpaca.posts("-oto")[0].body["client_order_id"]
    alpaca.calls.clear()
    main(
        ["--out", str(tmp_path / "r2.json")],
        env=ENV,
        session=requests.Session(),
        clock=FrozenClock(datetime(2026, 10, 4, 15, 30, 5, tzinfo=UTC)),
        sleep=lambda _s: None,
    )
    second = alpaca.posts("-oto")[0].body["client_order_id"]
    assert first != second


def test_secrets_never_leak_anywhere(
    rsps: responses.RequestsMock,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    env = {**ENV, "APPROVAL_HMAC_SECRET": "bad-" + "x" * 30}  # malformed -> FAIL detail path
    services = Services(rsps, env, fail=True)
    alpaca = FakeAlpaca(
        account_http=403,
        account_error_body={
            "code": 40310000,
            "message": f"key {env['ALPACA_API_KEY_ID']} secret {env['ALPACA_API_SECRET_KEY']}",
        },
    )
    alpaca.register(rsps)

    rc, out = _main(tmp_path, env)

    assert rc == 1
    written = out.read_text(encoding="utf-8")
    captured = capsys.readouterr()
    sent = json.dumps(services.sent)
    assert services.sent, "summary should still be posted to the test chat"
    for name in SECRET_NAMES:
        value = env[name]
        assert value not in written, f"{name} leaked into the report"
        assert value not in captured.out, f"{name} leaked to stdout"
        assert value not in captured.err, f"{name} leaked to stderr"
        assert value not in caplog.text, f"{name} leaked to logs"
        assert value not in sent, f"{name} leaked into the Telegram text"
    report = json.loads(written)
    assert report["ok"] is False
    by = {c["name"]: c for c in report["checks"]}
    assert by["secret:APPROVAL_HMAC_SECRET"]["status"] == "FAIL"
    assert by["alpaca:paper_account"]["status"] == "FAIL"
    assert by["anthropic:key"]["status"] == "FAIL"
    assert by["telegram:bot"]["status"] == "FAIL"
    assert any(n.startswith("github") and c["status"] == "FAIL" for n, c in by.items())
    assert alpaca.mutating() == []  # guard failed -> no orders


def test_missing_section_secret_skips_that_section(
    rsps: responses.RequestsMock, tmp_path: Path
) -> None:
    env = {k: v for k, v in ENV.items() if k != "MASSIVE_API_KEY"}
    Services(rsps, env, fail=False)
    FakeAlpaca().register(rsps)
    rc, out = _main(tmp_path, env)
    assert rc == 1
    assert not any("api.massive.com" in c.request.url for c in rsps.calls)
    report = json.loads(out.read_text(encoding="utf-8"))
    by = {c["name"]: c for c in report["checks"]}
    assert by["secret:MASSIVE_API_KEY"]["status"] == "FAIL"
    assert not any(n.startswith("massive:") and c["status"] == "PASS" for n, c in by.items())


def test_missing_alpaca_secret_places_no_orders(
    rsps: responses.RequestsMock, tmp_path: Path
) -> None:
    env = {k: v for k, v in ENV.items() if k != "ALPACA_API_SECRET_KEY"}
    Services(rsps, env, fail=False)
    alpaca = FakeAlpaca()
    alpaca.register(rsps)
    rc, _ = _main(tmp_path, env)
    assert rc == 1
    assert alpaca.calls == []


def test_no_test_chat_id_means_no_post(
    rsps: responses.RequestsMock, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = {k: v for k, v in ENV.items() if k != "TELEGRAM_TEST_CHAT_ID"}
    services = Services(rsps, env, fail=False)
    FakeAlpaca().register(rsps)
    rc, out = _main(tmp_path, env)
    assert rc == 0  # the chat ID is added after T0 (SETUP Step 8); its absence is not a FAIL
    assert services.sent == []
    assert out.exists()
    assert capsys.readouterr().out.strip() != ""


def test_exception_inside_a_section_becomes_a_fail(
    rsps: responses.RequestsMock, tmp_path: Path
) -> None:
    Services(rsps, ENV, fail=False)
    FakeAlpaca().register(rsps)
    # Replace getMe with a malformed body so the telegram section raises internally.
    rsps.replace(
        responses.GET,
        f"{TG}/bot{ENV['TELEGRAM_BOT_TOKEN']}/getMe",
        body="<html>not json</html>",
        status=200,
    )
    rc, out = _main(tmp_path, ENV)
    assert rc == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    tg = [c for c in report["checks"] if c["name"].startswith("telegram")]
    assert tg
    assert any(c["status"] == "FAIL" for c in tg)
    assert ENV["TELEGRAM_BOT_TOKEN"] not in out.read_text(encoding="utf-8")
    # other sections still ran
    assert any(c["name"] == "anthropic:key" and c["status"] == "PASS" for c in report["checks"])


def test_default_out_path(
    rsps: responses.RequestsMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    Services(rsps, ENV, fail=False)
    FakeAlpaca().register(rsps)
    monkeypatch.chdir(tmp_path)
    rc = main([], env=ENV, session=requests.Session(), clock=FrozenClock(NOW),
              sleep=lambda _s: None)  # fmt: skip
    assert rc == 0
    assert json.loads((tmp_path / "state" / "verify_report.json").read_text())["ok"] is True
