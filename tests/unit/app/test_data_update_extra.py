"""data_update: market-cap refresh and the CLI (added after implementation for coverage)."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import requests
import responses

from scanner.adapters.bar_cache import BarCache
from scanner.app.data_update import main, refresh_market_caps
from tests.fakes.clock import FrozenClock
from tests.fakes.market import FakeMarket, info

NOW = datetime(2026, 9, 25, 22, 0, tzinfo=UTC)  # Fri 18:00 ET


def _market() -> FakeMarket:
    return FakeMarket(
        tickers=[
            replace(info("AAA", "0000000001"), market_cap=Decimal("450000000")),
            info("BBB", "0000000002"),  # overview has no market cap
        ]
    )


def test_refresh_stores_caps_as_strings_with_date(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    calls = refresh_market_caps(cache, _market(), FrozenClock(NOW), ["AAA", "BBB", "ZZZ"], 7)
    assert calls == 3
    ref = cache.read_meta()["reference"]
    assert ref["AAA"]["market_cap"] == "450000000"
    assert ref["AAA"]["market_cap_date"] == "2026-09-25"
    assert ref["BBB"]["market_cap"] is None
    assert "market_cap" not in ref["ZZZ"]  # unknown ticker: overview returned None


@pytest.mark.parametrize(("age_days", "refreshed"), [(6, False), (7, True)])
def test_refresh_respects_max_age(tmp_path: Path, age_days: int, refreshed: bool) -> None:
    cache = BarCache(tmp_path)
    market = _market()
    refresh_market_caps(cache, market, FrozenClock(NOW), ["AAA"], 7)
    later = FrozenClock(NOW)
    later.advance(timedelta(days=age_days))
    calls = refresh_market_caps(cache, market, later, ["AAA"], 7)
    assert calls == (1 if refreshed else 0)


def test_cli_missing_key_makes_no_request(tmp_path: Path) -> None:
    with responses.RequestsMock() as rsps:
        rc = main(["update", "--root", str(tmp_path)], env={}, session=requests.Session())
        assert rc == 1
        assert len(rsps.calls) == 0


def test_cli_update_on_holiday_skips(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    thanksgiving = FrozenClock(datetime(2026, 11, 26, 23, 0, tzinfo=UTC))
    with responses.RequestsMock() as rsps:
        rc = main(
            ["update", "--root", str(tmp_path)],
            env={"MASSIVE_API_KEY": "k-secret"},
            session=requests.Session(),
            clock=thanksgiving,
        )
        assert len(rsps.calls) == 0
    assert rc == 0
    assert "not a session" in capsys.readouterr().out


def test_cli_bootstrap_fetches_through_massive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Bootstrap 2 sessions (config value patched) through the real MassiveClient + responses.
    import scanner.app.data_update as du

    real = du.load_config

    def small() -> dict:
        cfg = real()
        cfg["schedule"]["bootstrap_sessions"] = 2
        return cfg

    monkeypatch.setattr(du, "load_config", small)
    grouped = {
        "status": "OK",
        "resultsCount": 1,
        "results": [{"T": "AAA", "o": 10, "h": 11, "l": 9.5, "c": 10.5, "v": 1000, "vw": 10.4}],
    }
    with responses.RequestsMock() as rsps:
        rsps.get(re.compile(r"https://api\.massive\.com/v3/reference/tickers.*"),
                 json={"status": "OK", "results": [
                     {"ticker": "AAA", "name": "A", "type": "CS", "primary_exchange": "XNAS",
                      "cik": "0000000001", "active": True}]})  # fmt: skip
        rsps.get(re.compile(r"https://api\.massive\.com/v2/aggs/grouped/.*"), json=grouped)
        rc = main(
            ["bootstrap", "--root", str(tmp_path)],
            env={"MASSIVE_API_KEY": "k-secret"},
            session=requests.Session(),
            clock=FrozenClock(NOW),
        )
        for call in rsps.calls:
            assert "k-secret" not in call.request.url
    assert rc == 0
    assert "fetched 2 sessions" in capsys.readouterr().out
    assert len(BarCache(tmp_path).cached_days()) == 2
    meta = json.loads((tmp_path / "cache" / "meta.json").read_text())
    assert meta["reference"]["AAA"]["cik"] == "0000000001"


def test_cli_update_fetches_new_session(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import pandas as pd

    from scanner.adapters.market_calendar import XnysCalendar

    cache = BarCache(tmp_path)
    prev = XnysCalendar().previous_session(NOW.date())
    row = {
        "date": [prev],
        "ticker": ["AAA"],
        "cik": ["0000000001"],
        "open": [10.0],
        "high": [11.0],
        "low": [9.5],
        "close": [10.5],
        "volume": [1000],
        "vwap": [10.4],
    }
    cache.write_day(prev, pd.DataFrame(row))
    grouped = {"status": "OK", "results": [
        {"T": "AAA", "o": 10, "h": 11, "l": 9.5, "c": 10.5, "v": 1000, "vw": 10.4}]}  # fmt: skip
    with responses.RequestsMock() as rsps:
        rsps.get(
            re.compile(r"https://api\.massive\.com/v3/reference/tickers.*"),
            json={"status": "OK", "results": []},
        )
        rsps.get(re.compile(r"https://api\.massive\.com/v2/aggs/grouped/.*"), json=grouped)
        rsps.get(re.compile(r"https://api\.massive\.com/stocks/v1/splits.*"),
                 json={"status": "OK", "results": []})  # fmt: skip
        rc = main(
            ["update", "--root", str(tmp_path)],
            env={"MASSIVE_API_KEY": "k-secret"},
            session=requests.Session(),
            clock=FrozenClock(NOW),
        )
    assert rc == 0
    assert "fetched 1 sessions" in capsys.readouterr().out
    assert NOW.date() in cache.cached_days()


def test_eligible_tickers_need_type_and_exchange() -> None:
    from scanner.app.config import load_config
    from scanner.app.data_update import eligible_tickers
    from scanner.core.data.universe import UniverseRules

    reference = {
        "AAA": {"type": "CS", "exchange": "XNAS"},
        "ETF1": {"type": "ETF", "exchange": "ARCX"},
        "OTC1": {"type": "CS", "exchange": None},
        "ADR1": {"type": "ADRC", "exchange": "XNYS"},
        "NULL": None,
    }
    assert eligible_tickers(reference, UniverseRules.from_config(load_config())) == [
        "AAA",
        "ADR1",
    ]


def test_cli_update_refreshes_market_caps_with_the_configured_age(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pandas as pd

    import scanner.app.data_update as du
    from scanner.adapters.market_calendar import XnysCalendar

    seen: dict[str, object] = {}

    def fake_refresh(cache, market, clock, tickers, max_age_days):  # type: ignore[no-untyped-def]
        seen["tickers"] = list(tickers)
        seen["age"] = max_age_days
        return 0

    real = du.load_config

    def cfg_with_age() -> dict:
        cfg = real()
        cfg["data"]["market_cap_refresh_days"] = 3
        return cfg

    monkeypatch.setattr(du, "refresh_market_caps", fake_refresh)
    monkeypatch.setattr(du, "load_config", cfg_with_age)
    cache = BarCache(tmp_path)
    prev = XnysCalendar().previous_session(NOW.date())
    row = {"date": [prev], "ticker": ["AAA"], "cik": ["1"], "open": [10.0], "high": [11.0],
           "low": [9.5], "close": [10.5], "volume": [1000], "vwap": [10.4]}  # fmt: skip
    cache.write_day(prev, pd.DataFrame(row))
    with responses.RequestsMock() as rsps:
        rsps.get(re.compile(r"https://api\.massive\.com/v3/reference/tickers.*"),
                 json={"status": "OK", "results": [
                     {"ticker": "AAA", "type": "CS", "primary_exchange": "XNAS", "cik": "1"},
                     {"ticker": "SPY", "type": "ETF", "primary_exchange": "ARCX"}]})  # fmt: skip
        rsps.get(re.compile(r"https://api\.massive\.com/v2/aggs/grouped/.*"),
                 json={"status": "OK", "results": [
                     {"T": "AAA", "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}]})  # fmt: skip
        rsps.get(re.compile(r"https://api\.massive\.com/stocks/v1/splits.*"),
                 json={"status": "OK", "results": []})  # fmt: skip
        rc = du.main(["update", "--root", str(tmp_path)], env={"MASSIVE_API_KEY": "k"},
                     session=requests.Session(), clock=FrozenClock(NOW))  # fmt: skip
    assert rc == 0
    assert seen == {"tickers": ["AAA"], "age": 3}
