"""DEP plugin (SPEC §6.1, §7.4, §9, §11.3).

Only a BASE READY confirmed EARNINGS/NEWS EP becomes a candidate. FAILED, EXPIRED,
TRACKING, SYMPATHY, UNEXPLAINED and a fresh same-day EP do not.

Candidate.data:
    config, tags, pivot (base high, Decimal), today_low, day1_high, day1_low,
    day1_prev_close (all Decimal), adr_pct (float), sessions_since_day1,
    surprise_score, guidance_raised, big_growth,
    rules for the passed base rules (sessions, depth, contraction, below_base_high),
    expiry
Stop = max(today_low, pivot × (1 − ADR%/100)) as Decimal.
T2 uses the EP formula: trigger + (day-1 high − close before day 1).
Renewable, max_sessions None (the renew cap is execution's, applied in T7).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pandas as pd

from scanner.core.strategies.base import Candidate, Context, StrategyPlugin
from scanner.core.strategies.catalyst import dep
from scanner.core.strategies.placeholder import PLACEHOLDER_VERSION
from tests.fakes.breakout import AS_OF, UPCOMING, context, feature_row, features, history
from tests.fakes.catalyst import AS_OF_TS, CFG, earn, gap_frame, load_synthetic_catalyst, ohlcv
from tests.regression.test_features_on_synthetic import history as syn_history
from tests.regression.test_features_on_synthetic import row as syn_row
from tests.regression.test_features_on_synthetic import table as syn_table


def records() -> dict[str, object]:
    return load_synthetic_catalyst()


def _candidate(**over: object) -> Candidate:
    data: dict[str, object] = {
        "config": CFG,
        "tags": (),
        "pivot": Decimal("36"),
        "today_low": Decimal("35.10"),
        "day1_high": Decimal("34.50"),
        "day1_low": Decimal("32.60"),
        "day1_prev_close": Decimal("30"),
        "adr_pct": 4.37,
        "sessions_since_day1": 9,
        "surprise_score": 3,
        "guidance_raised": False,
        "big_growth": False,
        "expiry": UPCOMING[0],
        "rules": (
            {"code": "sessions", "actual": 9.0, "threshold": 3.0},
            {"code": "depth", "actual": 3.06, "threshold": 15.0},
            {"code": "contraction", "actual": 1.284, "threshold": 2.694},
            {"code": "below_base_high", "actual": 35.20, "threshold": 36.0},
        ),
    }
    data.update(over)
    return Candidate("QDEL", "catalyst.dep", AS_OF, data)


def _ctx(hist: pd.DataFrame, **extra: object) -> Context:
    payload: dict[str, object] = {
        "earnings": [],
        "filings": [],
        "disclosures": [],
        "news": [],
        "growth": {},
        "classifier": {},
        "as_of_ts": AS_OF_TS,
    }
    payload.update(extra)
    return context("catalyst.dep", hist, **payload)


def test_dep_metadata_replaces_the_placeholder() -> None:
    plugin = dep.PLUGIN
    assert isinstance(plugin, StrategyPlugin)
    assert (plugin.key, plugin.code, plugin.pack) == ("catalyst.dep", "DEP", "Catalyst")
    assert plugin.version and plugin.version != PLACEHOLDER_VERSION


def test_dep_profile_is_renewable() -> None:
    profile = dep.PLUGIN.management_profile()
    assert profile.renewable is True
    assert profile.max_sessions is None
    assert (profile.trail, profile.sell_half) == ("ADR_SPLIT", "DAY3_OR_T1")


def test_dep_stop_today_low_binds_over_a_deeper_adr_floor() -> None:
    # pivot 36, today low 35.10, ADR 2%: floor = 36 × 0.98 = 35.28, so the floor binds.
    # T1 = 36 + 2 × (36 − 35.28) = 37.44. T2 = 36 + (34.50 − 30) = 40.50.
    lv = dep.PLUGIN.levels(_candidate(adr_pct=2.0, today_low=Decimal("35.10")))
    assert lv.trigger == Decimal("36")
    assert lv.stop_loss == Decimal("35.28")
    assert lv.t1 == Decimal("37.44")
    assert lv.t2 == Decimal("40.50")
    assert lv.expiry == UPCOMING[0]
    assert isinstance(lv.stop_loss, Decimal)


def test_dep_stop_adr_floor_uses_exact_decimal() -> None:
    # ADR 4.37%: 36 × (1 − 0.0437) = 34.4268, under today low 35.10, so today low binds.
    lv = dep.PLUGIN.levels(_candidate(adr_pct=4.37, today_low=Decimal("35.10")))
    assert lv.stop_loss == Decimal("35.10")
    # And a low floor with a small today_low: 100 × (1 − 0.0437) = 95.63.
    low = _candidate(
        pivot=Decimal("100"),
        today_low=Decimal("30"),
        day1_high=Decimal("80"),
        day1_prev_close=Decimal("70"),
        adr_pct=4.37,
    )
    assert dep.PLUGIN.levels(low).stop_loss == Decimal("95.63")


def test_dep_score_inputs_do_not_include_confidence() -> None:
    values = dep.PLUGIN.score_inputs(_candidate()).values
    assert values["surprise_score"] == 3
    assert values["guidance_raised"] is False
    assert values["big_growth"] is False
    assert set(values["checks"]) <= {"PASS", "WARN"}
    assert "confidence" not in values


def test_dep_depth_exactly_15_percent_is_warn() -> None:
    # |15 − 15| = 0 ≤ 10% of 15 → WARN. A depth of 5 vs 15 is |10| > 1.5 → PASS.
    exact = _candidate(rules=({"code": "depth", "actual": 15.0, "threshold": 15.0},))
    clear = _candidate(rules=({"code": "depth", "actual": 5.0, "threshold": 15.0},))
    assert dep.PLUGIN.checklist(exact)[0].status == "WARN"
    assert dep.PLUGIN.checklist(clear)[0].status == "PASS"


# Quiet sessions before day 1 so the gap has a prior close and a 20-session ADV.
PRIOR_N = 25


def _priced(
    ticker: str,
    rows: list[tuple[float, float, float, float, float]],
    quiet_price: float = 90.0,
) -> pd.DataFrame:
    quiet = [(quiet_price, quiet_price, quiet_price, quiet_price, 1_000_000.0)] * PRIOR_N
    return ohlcv(ticker, quiet + rows)


def _ready_frame() -> pd.DataFrame:
    """Prior flat 90s, then a gap day and a base that is ready on AS_OF.

    Day-1 open 105 / prior 90 − 1 = 16.67% ≥ 8. Close 105 ≥ 94.5.
    (105 − 100) / (110 − 100) = 0.5. Volume 5_000_000 ≥ 3 × ADV 1_000_000.
    Post-gap high close 120, three base bars at (113/110 − 1) = 2.727% < 0.7 × 5%.
    Depth (120 − 110) / 120 = 8.333% ≤ 15. Sessions after day 1 = 4 ≥ 3.
    """
    day1 = (105.0, 110.0, 100.0, 105.0, 5_000_000.0)
    post = (120.0, 120.0, 120.0, 120.0, 1_000_000.0)
    base = (112.0, 113.0, 110.0, 112.0, 1_000_000.0)
    return _priced("READY", [day1, post, base, base, base])


def _day1(frame: pd.DataFrame) -> date:
    return frame["date"].iloc[PRIOR_N]


def test_dep_detects_a_base_ready_earnings_ep_and_skips_a_failure() -> None:
    ready = _ready_frame()
    day1 = _day1(ready)
    # A second name gaps (open 24 vs the quiet 90s is not right — give it its own
    # prior path inside _priced, which is flat 90s). Day-1 open 100 / 90 − 1 = 11.1%.
    # The scan-date close 10 is under the day-1 low 80.
    broke = _priced(
        "BROKE",
        [
            (100.0, 110.0, 80.0, 105.0, 5_000_000.0),
            (100.0, 108.0, 90.0, 100.0, 1_000_000.0),
            (100.0, 108.0, 90.0, 100.0, 1_000_000.0),
            (100.0, 108.0, 90.0, 100.0, 1_000_000.0),
            (20.0, 22.0, 9.0, 10.0, 1_000_000.0),  # 10 < day-1 low 80
        ],
    )
    rows = [
        feature_row("READY", adv=1_000_000.0, adr_pct=5.0, close=112.0),
        feature_row("BROKE", adv=1_000_000.0, adr_pct=5.0, close=10.0),
    ]
    found = dep.PLUGIN.detect(
        features(rows),
        _ctx(
            history(ready, broke),
            earnings=[earn("READY", day1, "bmo"), earn("BROKE", _day1(broke), "bmo")],
        ),
    )
    assert [c.ticker for c in found] == ["READY"]
    lv = dep.PLUGIN.levels(found[0])
    # pivot 120, today low 110, ADR 5% → floor 120 × 0.95 = 114, which binds.
    assert lv.trigger == Decimal("120")
    assert lv.stop_loss == Decimal("114")


def test_session_16_is_not_a_dep_alert() -> None:
    # 16 flat sessions after day 1: expired, and the close equals the base high so it
    # was never BASE READY. No candidate.
    # Quiet close 10, day-1 open 12 → gap 20%. Close 13 ≥ 10.5 and the bar holds.
    # Then 16 flat sessions at 11 (above the day-1 low 9, and not a base): expired.
    day1 = (12.0, 14.0, 9.0, 13.0, 5_000_000.0)
    flat = (11.0, 11.0, 11.0, 11.0, 1_000_000.0)
    frame = _priced("OLD", [day1, *([flat] * 16)], quiet_price=10.0)
    row = feature_row("OLD", adv=1_000_000.0, adr_pct=5.0, close=11.0)
    found = dep.PLUGIN.detect(
        features([row]),
        _ctx(history(frame), earnings=[earn("OLD", _day1(frame), "bmo")]),
    )
    assert found == []


def test_a_fresh_ep_is_not_also_a_dep_ticket() -> None:
    frame = gap_frame("FRESH", open_=110, high=120, low=104, close=115, volume=9_000_000)
    row = feature_row("FRESH", adv=1_000_000.0, adr_pct=5.0, close=115.0, prior_close=100.0)
    found = dep.PLUGIN.detect(
        features([row]),
        _ctx(history(frame), earnings=[earn("FRESH", AS_OF, "bmo")]),
    )
    assert found == []


def test_qdel_fixture_is_base_ready_and_qfld_is_not() -> None:
    # QDEL: day 1 2026-09-14, highest close 35.60 on 2026-09-18, that bar's high 36.00
    # is the pivot. today low 35.10. 9 sessions since day 1. QFLD closes 48.20 < day-1
    # low 48.80 on the scan date → FAILED, no alert. QNEG is a fresh EP, not a DEP ticket.
    rec = records()
    table = syn_table()
    extra = {
        "earnings": rec["earnings"],
        "filings": rec["filings"],
        "disclosures": rec["disclosures"],
        "news": rec["news"],
        "growth": rec["growth"],
        "classifier": rec["classifier"],
        "as_of_ts": AS_OF_TS,
        "upcoming_sessions": [date(2026, 9, 28)],
    }
    found = {
        c.ticker: c
        for c in dep.PLUGIN.detect(table, context("catalyst.dep", syn_history(), **extra))
    }
    assert "QDEL" in found
    assert "QFLD" not in found
    assert "QNEG" not in found
    lv = dep.PLUGIN.levels(found["QDEL"])
    adr = Decimal(str(syn_row(table, "QDEL")["adr_pct"]))
    pivot = Decimal("36")
    today_low = Decimal("35.10")
    assert lv.trigger == pivot
    assert lv.stop_loss == max(today_low, pivot * (1 - adr / Decimal(100)))
    # T2 = 36 + (day-1 high 34.50 − prior close 30) = 40.50.
    assert lv.t2 == Decimal("40.50")
    assert lv.expiry == date(2026, 9, 28)
    assert isinstance(lv.stop_loss, Decimal)


def test_dep_detect_ignores_a_later_close_under_the_day1_low() -> None:
    ready = _ready_frame()
    day1 = _day1(ready)
    future = ready.iloc[-1].to_dict()
    future["date"] = date(2026, 10, 2)
    future["close"] = 1.0
    future["low"] = 1.0
    leaked = pd.concat([ready, pd.DataFrame([future])], ignore_index=True)
    row = feature_row("READY", adv=1_000_000.0, adr_pct=5.0, close=112.0)
    kwargs = {"earnings": [earn("READY", day1, "bmo")]}
    held = dep.PLUGIN.detect(features([row]), _ctx(history(leaked), **kwargs))
    trimmed = dep.PLUGIN.detect(features([row]), _ctx(history(ready), **kwargs))
    assert [c.ticker for c in held] == [c.ticker for c in trimmed] == ["READY"]
    assert dep.PLUGIN.levels(held[0]).stop_loss == dep.PLUGIN.levels(trimmed[0]).stop_loss
