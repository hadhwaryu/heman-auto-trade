"""EP2 plugin (SPEC §6.1, §7.3, §9, §11.3).

`catalyst.ep` is not a strategy key. Tickets are EP2 only; detection is shared with DEP.
SYMPATHY, UNEXPLAINED and CATALYST UNVERIFIED produce no EP2 candidate.

Candidate.data (stateless plugin; levels/checklist/score_inputs read only this):
    config, tags, day1_high, day1_low, prev_close (all prices Decimal),
    surprise_score, guidance_raised, big_growth,
    rules: sequence of {code, actual, threshold} for passed rules only
           (gap, hold_close, hold_range, volume, catalyst),
    expiry
T1 = trigger + t1_r_mult × (trigger − stop). T2 = trigger + (day-1 high − prior close).
Expiry = upcoming_sessions[0]. No 0–100 confidence in score_inputs.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from scanner.app.strategy_loader import plugin_config
from scanner.core.strategies.base import Candidate, Context, StrategyPlugin
from scanner.core.strategies.catalyst import ep2
from scanner.core.strategies.placeholder import PLACEHOLDER_VERSION
from tests.fakes.breakout import AS_OF, UPCOMING, context, feature_row, features, history
from tests.fakes.catalyst import (
    AS_OF_TS,
    CFG,
    add_bar,
    earn,
    gap_frame,
    growth,
    load_synthetic_catalyst,
)
from tests.regression.test_features_on_synthetic import history as syn_history
from tests.regression.test_features_on_synthetic import table as syn_table

RECORDS = None


def records() -> dict[str, object]:
    global RECORDS
    if RECORDS is None:
        RECORDS = load_synthetic_catalyst()
    return RECORDS


def _ctx(hist: pd.DataFrame, rows: list[dict[str, object]], **extra: object) -> Context:
    payload = {
        "earnings": [],
        "filings": [],
        "disclosures": [],
        "news": [],
        "growth": {},
        "classifier": {},
        "as_of_ts": AS_OF_TS,
    }
    payload.update(extra)
    return context("catalyst.ep2", hist, **payload)


def _candidate(**over: object) -> Candidate:
    # QNEG hand values: high 48, low 45, prior close 40.
    data: dict[str, object] = {
        "config": CFG,
        "tags": ("9M", "BIG GROWTH", "NEGLECTED"),
        "day1_high": Decimal("48"),
        "day1_low": Decimal("45"),
        "prev_close": Decimal("40"),
        "surprise_score": 4,
        "guidance_raised": True,
        "big_growth": True,
        "expiry": UPCOMING[0],
        "rules": (
            {"code": "gap", "actual": 14.0, "threshold": 8.0},
            {"code": "hold_close", "actual": 1.18, "threshold": 1.05},
            {"code": "hold_range", "actual": 0.7333, "threshold": 0.5},
            {"code": "volume", "actual": 11_093_851.0, "threshold": 9_000_000.0},
            {"code": "catalyst", "actual": None, "threshold": None},
        ),
    }
    data.update(over)
    return Candidate("QNEG", "catalyst.ep2", AS_OF, data)


# ---------------------------------------------------------------- metadata


def test_ep2_metadata_replaces_the_placeholder() -> None:
    plugin = ep2.PLUGIN
    assert isinstance(plugin, StrategyPlugin)
    assert (plugin.key, plugin.code, plugin.pack) == ("catalyst.ep2", "EP2", "Catalyst")
    assert plugin.version and plugin.version != PLACEHOLDER_VERSION
    assert "catalyst.ep" not in CFG["strategies"]
    assert "catalyst.ep2" in CFG["strategies"]


def test_ep2_profile_is_one_session_and_not_renewable() -> None:
    # §7.3 valid for the next session only. §13 trail/sell-half are the shared rules;
    # tests reuse the T4 tokens ADR_SPLIT and DAY3_OR_T1 (PROGRESS open question 11).
    profile = ep2.PLUGIN.management_profile()
    assert profile.renewable is False
    assert profile.max_sessions == 1
    assert (profile.trail, profile.sell_half) == ("ADR_SPLIT", "DAY3_OR_T1")


# ---------------------------------------------------------------- levels, checklist, score inputs


def test_ep2_levels_are_day1_high_and_low() -> None:
    # trigger 48, stop 45. T1 = 48 + 2 × (48 − 45) = 54.
    # T2 = 48 + (48 − 40) = 56. Distance (48 − 45) / 48 = 6.25% is not a wide stop.
    lv = ep2.PLUGIN.levels(_candidate())
    assert lv.trigger == Decimal("48")
    assert lv.stop_loss == Decimal("45")
    assert lv.t1 == Decimal("54")
    assert lv.t2 == Decimal("56")
    assert lv.expiry == UPCOMING[0]
    for price in (lv.trigger, lv.stop_loss, lv.t1, lv.t2):
        assert isinstance(price, Decimal)


def test_ep2_stop_is_the_day1_low_at_the_wide_boundary() -> None:
    # 100 and 90 → distance 10%, which is not a wide stop. 89.99 → 10.01%.
    # levels() itself does not invent the tag; it returns the day-1 prices either way.
    at = _candidate(day1_high=Decimal("100"), day1_low=Decimal("90"))
    wide = _candidate(day1_high=Decimal("100"), day1_low=Decimal("89.99"))
    assert ep2.PLUGIN.levels(at).stop_loss == Decimal("90")
    assert ep2.PLUGIN.levels(wide).stop_loss == Decimal("89.99")
    assert ep2.PLUGIN.levels(at).trigger == Decimal("100")


def test_checklist_exact_threshold_is_warn_and_a_clear_pass_is_pass() -> None:
    # |actual − threshold| = 0 ≤ 10% of |threshold| → WARN. Gap 14 vs 8:
    # |14 − 8| = 6 > 0.8 → PASS. A categorical catalyst rule (threshold None) is PASS.
    exact = _candidate(
        rules=(
            {"code": "gap", "actual": 8.0, "threshold": 8.0},
            {"code": "hold_close", "actual": 1.05, "threshold": 1.05},
            {"code": "hold_range", "actual": 0.5, "threshold": 0.5},
            {"code": "volume", "actual": 9_000_000.0, "threshold": 9_000_000.0},
            {"code": "catalyst", "actual": None, "threshold": None},
        )
    )
    statuses = {item.rule: item.status for item in ep2.PLUGIN.checklist(exact)}
    assert statuses["gap"] == "WARN"
    assert statuses["hold_close"] == "WARN"
    assert statuses["hold_range"] == "WARN"
    assert statuses["volume"] == "WARN"
    assert statuses["catalyst"] == "PASS"
    assert set(statuses.values()) <= {"PASS", "WARN"}
    clear = {item.rule: item.status for item in ep2.PLUGIN.checklist(_candidate())}
    assert clear["gap"] == "PASS"


def test_checklist_warn_boundary_is_10_percent_of_the_threshold() -> None:
    # threshold 10: |11 − 10| = 1 = 10% × 10 → WARN; |12 − 10| = 2 > 1 → PASS.
    warn = _candidate(rules=({"code": "gap", "actual": 11.0, "threshold": 10.0},))
    ok = _candidate(rules=({"code": "gap", "actual": 12.0, "threshold": 10.0},))
    assert ep2.PLUGIN.checklist(warn)[0].status == "WARN"
    assert ep2.PLUGIN.checklist(ok)[0].status == "PASS"


def test_score_inputs_are_the_ep_components_not_the_confidence() -> None:
    values = ep2.PLUGIN.score_inputs(_candidate()).values
    assert values["surprise_score"] == 4
    assert values["guidance_raised"] is True
    assert values["big_growth"] is True
    assert set(values["checks"]) <= {"PASS", "WARN"}
    assert "confidence" not in values


# ---------------------------------------------------------------- detect


def _detect_rows() -> tuple[pd.DataFrame, list[dict[str, object]]]:
    # prev 100, open 110 (gap 10%), close 115 ≥ 105, location (115−104)/(120−104) = 0.6875,
    # volume 9_000_000. A second name fails the gap (open 106 → 6%).
    good = gap_frame("GOOD", open_=110.0, high=120.0, low=104.0, close=115.0, volume=9_000_000.0)
    bad = gap_frame("BAD", open_=106.0, high=112.0, low=105.0, close=110.0, volume=9_000_000.0)
    rows = [
        feature_row("GOOD", adv=1_000_000.0, close=115.0, prior_close=100.0, sector="Technology"),
        feature_row("BAD", adv=1_000_000.0, close=110.0, prior_close=100.0, sector="Technology"),
    ]
    return history(good, bad), rows


def test_ep2_detects_only_a_confirmed_earnings_or_news_ep() -> None:
    hist, rows = _detect_rows()
    found = ep2.PLUGIN.detect(
        features(rows),
        _ctx(
            hist,
            rows,
            earnings=[earn("GOOD", AS_OF, "bmo", "1.25", "1.00")],
            growth={"GOOD": growth("100", "0")},
        ),
    )
    assert [c.ticker for c in found] == ["GOOD"]
    assert found[0].strategy == "catalyst.ep2"
    assert "9M" in found[0].data["tags"]
    assert "BIG GROWTH" in found[0].data["tags"]
    # (120 − 104) / 120 = 13.333% > 10 → WIDE STOP.
    assert "WIDE STOP" in found[0].data["tags"]
    lv = ep2.PLUGIN.levels(found[0])
    assert lv.trigger == Decimal("120")
    assert lv.stop_loss == Decimal("104")
    assert lv.expiry == UPCOMING[0]


def test_ep2_is_not_wide_at_exactly_10_percent() -> None:
    # prev 100, open 108 (gap 8%), high 120, low 108: (120 − 108) / 120 = 10% exactly.
    # close 114 ≥ 105 and (114 − 108) / (120 − 108) = 0.5.
    frame = gap_frame(
        "GOOD", prev=100, open_=108, high=120, low=108, close=114, volume=9_000_000
    )
    row = feature_row("GOOD", adv=1_000_000.0, close=114.0, prior_close=100.0)
    found = ep2.PLUGIN.detect(
        features([row]),
        _ctx(history(frame), [row], earnings=[earn("GOOD", AS_OF, "bmo")]),
    )
    assert len(found) == 1
    assert "WIDE STOP" not in found[0].data["tags"]
    assert ep2.PLUGIN.levels(found[0]).trigger == Decimal("120")
    assert ep2.PLUGIN.levels(found[0]).stop_loss == Decimal("108")


def test_sympathy_unexplained_and_unverified_are_not_ep2_tickets() -> None:
    good = gap_frame("GOOD")
    peer = gap_frame("PEER")
    lone = gap_frame("LONE")
    rows = [
        feature_row("GOOD", adv=1_000_000.0, sector="Technology", close=115.0, prior_close=100.0),
        feature_row("PEER", adv=1_000_000.0, sector="Technology", close=115.0, prior_close=100.0),
        feature_row("LONE", adv=1_000_000.0, sector="Utilities", close=115.0, prior_close=100.0),
    ]
    hist = history(good, peer, lone)
    found = ep2.PLUGIN.detect(
        features(rows),
        _ctx(hist, rows, earnings=[earn("GOOD", AS_OF, "bmo")]),
    )
    assert [c.ticker for c in found] == ["GOOD"]
    unverified = ep2.PLUGIN.detect(
        features(rows[:1]),
        _ctx(history(good), rows[:1], earnings=None, filings=None, news=None, disclosures=None),
    )
    assert unverified == []


def test_ep2_is_valid_only_on_the_session_after_day1() -> None:
    # Day 1 is the session before AS_OF. The ticket expires on AS_OF and is not
    # re-issued when that next session has no new gap.
    day1 = (pd.bdate_range(end=AS_OF, periods=2)[0]).date()
    gap = gap_frame("GOOD", as_of=day1, open_=110, high=120, low=104, close=115, volume=9_000_000)
    quiet = add_bar(gap, AS_OF, 115.0, 116.0, 114.0, 115.2, volume=1_000_000.0)
    row = feature_row("GOOD", adv=1_000_000.0, close=115.0, prior_close=100.0)
    day1_ctx = Context(
        as_of=day1,
        market={},
        history=quiet,
        cfg=plugin_config(CFG, "catalyst.ep2"),
        extra={
            "config": CFG,
            "upcoming_sessions": [AS_OF],
            "earnings": [earn("GOOD", day1, "bmo")],
            "filings": [],
            "disclosures": [],
            "news": [],
            "growth": {},
            "classifier": {},
            "as_of_ts": AS_OF_TS.replace(year=day1.year, month=day1.month, day=day1.day),
        },
    )
    found = ep2.PLUGIN.detect(features([row]), day1_ctx)
    assert [c.ticker for c in found] == ["GOOD"]
    assert ep2.PLUGIN.levels(found[0]).expiry == AS_OF
    later = Context(
        as_of=AS_OF,
        market={},
        history=quiet,
        cfg=plugin_config(CFG, "catalyst.ep2"),
        extra={
            "config": CFG,
            "upcoming_sessions": [AS_OF + timedelta(days=3)],
            "earnings": [earn("GOOD", day1, "bmo")],
            "filings": [],
            "disclosures": [],
            "news": [],
            "growth": {},
            "classifier": {},
            "as_of_ts": AS_OF_TS,
        },
    )
    later_row = feature_row("GOOD", adv=1_000_000.0, close=115.2, prior_close=115.0)
    assert ep2.PLUGIN.detect(features([later_row]), later) == []


def test_ep2_uses_the_prior_bar_not_a_stale_feature_prior_close() -> None:
    # The bar's prior close is 100 (gap 6% on open 106) but the feature row says 1,
    # which would be a huge gap. The bar wins: no EP2 candidate.
    frame = gap_frame("GOOD", prev=100, open_=106, high=112, low=105, close=110, volume=9_000_000)
    row = feature_row("GOOD", adv=1_000_000.0, prior_close=1.0, close=110.0)
    found = ep2.PLUGIN.detect(
        features([row]),
        _ctx(history(frame), [row], earnings=[earn("GOOD", AS_OF, "bmo")]),
    )
    assert found == []


def test_ep2_detect_ignores_a_bar_after_as_of() -> None:
    frame = gap_frame("GOOD", open_=110, high=120, low=104, close=115, volume=9_000_000)
    future = add_bar(frame, date(2026, 9, 28), 1.0, 1.0, 1.0, 1.0, volume=1.0)
    row = feature_row("GOOD", adv=1_000_000.0, close=115.0, prior_close=100.0)
    kwargs = {"earnings": [earn("GOOD", AS_OF, "bmo")]}
    with_future = ep2.PLUGIN.detect(features([row]), _ctx(history(future), [row], **kwargs))
    trimmed = ep2.PLUGIN.detect(features([row]), _ctx(history(frame), [row], **kwargs))
    assert [c.ticker for c in with_future] == [c.ticker for c in trimmed] == ["GOOD"]
    assert ep2.PLUGIN.levels(with_future[0]).trigger == ep2.PLUGIN.levels(trimmed[0]).trigger


def test_detect_is_stateless() -> None:
    hist, rows = _detect_rows()
    ctx = _ctx(hist, rows, earnings=[earn("GOOD", AS_OF, "bmo")])
    first = [c.ticker for c in ep2.PLUGIN.detect(features(rows), ctx)]
    second = [c.ticker for c in ep2.PLUGIN.detect(features(rows), ctx)]
    assert first == second == ["GOOD"]


def test_qneg_fixture_is_an_ep2_candidate_with_its_levels() -> None:
    # QNEG case: gap 45.60/40 − 1 = 14%, hold, 9M, NEGLECTED, BIG GROWTH.
    # trigger 48, stop 45, distance 6.25% not WIDE STOP.
    # (0.62 − 0.45) / 0.45 × 100 = 37.777…% → surprise score 4. Guidance raised.
    rec = records()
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
    ctx = context("catalyst.ep2", syn_history(), **extra)
    found = {c.ticker: c for c in ep2.PLUGIN.detect(syn_table(), ctx)}
    assert "QNEG" in found
    assert {"NEGLECTED", "BIG GROWTH", "9M"} <= set(found["QNEG"].data["tags"])
    assert "WIDE STOP" not in found["QNEG"].data["tags"]
    for blocked in ("QHOT", "QSYM", "QUNX", "QSML"):
        assert blocked not in found
    lv = ep2.PLUGIN.levels(found["QNEG"])
    assert lv.trigger == Decimal("48")
    assert lv.stop_loss == Decimal("45")
    # T1 = 48 + 2 × 3 = 54. T2 = 48 + (48 − 40) = 56.
    assert lv.t1 == Decimal("54")
    assert lv.t2 == Decimal("56")
    assert lv.expiry == date(2026, 9, 28)
    values = ep2.PLUGIN.score_inputs(found["QNEG"]).values
    assert values["surprise_score"] == 4
    assert values["guidance_raised"] is True
    assert values["big_growth"] is True
    assert "confidence" not in values
