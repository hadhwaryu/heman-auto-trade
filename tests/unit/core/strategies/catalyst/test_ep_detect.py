"""EP detection and catalyst matching (SPEC §7.1, §7.2, §7.4). Pure: records are passed in.

Public surface (these names do not exist yet):

    match_catalyst(*, ticker, as_of, prior_session, as_of_ts, earnings, filings,
                    disclosures, news, classifier, same_sector_ep, cfg) -> CatalystMatch
        CatalystMatch: kind, tags, label, guidance_raised, surprise_score,
        failing_sources, numbers, tracked

    evaluate_ep(bars, *, ticker, as_of, earnings, filings, disclosures, news, growth,
                classifier, same_sector_ep, cfg, as_of_ts, adv=None) -> EpResult
        EpResult: ticker, status, catalyst, tags, failed_rule, surprise_score,
        guidance_raised, big_growth, failing_sources, label, tracked, gap_pct
        adv=None means compute ADV from bars up to as_of, excluding today.

    scan_session(features, history, *, as_of, as_of_ts, earnings, filings, disclosures,
                 news, growth, classifier, cfg) -> dict[str, EpResult]
        Same-sector sympathy uses the features `sector` column. In-universe only.

    evaluate_dep(bars, *, ticker, day1, as_of, adr_pct, cfg) -> DepState
        DepState: ticker, status, sessions_since_day1, pivot, stop_loss,
        base_high, base_low, depth_pct
        Assumes day 1 was already a confirmed EARNINGS/NEWS EP.

    scan_dep(...) -> dict[str, DepState]
        Same inputs as scan_session. Confirms each past gap day with bars only up to
        that day, then tracks it.

Source contract: None = the call failed; a list = the call succeeded (possibly empty).
Failing source names: "finnhub", "massive_8k", "massive_news", "massive_disclosures".
Item 2.02 is a whitespace-separated token in Text8K.items_text ("12.02" does not match).
"Since the prior close": prior_session < filing_date <= as_of.
News window: as_of_ts − news_lookback_hours <= published_utc <= as_of_ts.
Checklist codes, when a candidate is built, are gap, hold_close, hold_range, volume,
catalyst. This module's EpResult is the detection result, not the 0–100 score.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
import pytest

from scanner.core.strategies.catalyst.ep_detect import (
    evaluate_dep,
    evaluate_ep,
    match_catalyst,
    scan_dep,
    scan_session,
)
from tests.fakes.breakout import AS_OF, feature_row, features, history
from tests.fakes.catalyst import (
    AS_OF_TS,
    CFG,
    add_bar,
    disclosure,
    earn,
    gap_frame,
    growth,
    news_item,
    ohlcv,
    text_8k,
)

PRIOR = date(2026, 9, 24)
EP = CFG["catalyst"]["ep"]
TOL_GAP = float(EP["min_gap_pct"])


def match(ticker: str = "AAA", **over: object) -> object:
    base: dict[str, object] = {
        "ticker": ticker,
        "as_of": AS_OF,
        "prior_session": PRIOR,
        "as_of_ts": AS_OF_TS,
        "earnings": [],
        "filings": [],
        "disclosures": [],
        "news": [],
        "classifier": {},
        "same_sector_ep": False,
        "cfg": CFG,
    }
    base.update(over)
    return match_catalyst(**base)  # type: ignore[arg-type]


def ep(frame: pd.DataFrame, ticker: str = "AAA", **over: object) -> object:
    # An explicit as_of (the look-ahead test) must date the earnings too. Binding
    # earnings to the frame's last bar would put the report on the future session.
    as_of = over.get("as_of", frame["date"].iloc[-1])
    base: dict[str, object] = {
        "bars": frame,
        "ticker": ticker,
        "as_of": as_of,
        "earnings": [earn(ticker, as_of, "bmo")],
        "filings": [],
        "disclosures": [],
        "news": [],
        "growth": growth("0", "0"),
        "classifier": {},
        "same_sector_ep": False,
        "cfg": CFG,
        "as_of_ts": AS_OF_TS,
    }
    base.update(over)
    return evaluate_ep(**base)  # type: ignore[arg-type]


def _passing(**over: float) -> pd.DataFrame:
    # prev 100, open 110 → gap 10% ≥ 8; close 115 ≥ 105; location
    # (115 − 104) / (120 − 104) = 11/16 = 0.6875 ≥ 0.5; volume 9_000_000.
    fields = {
        "prev": 100.0,
        "open_": 110.0,
        "high": 120.0,
        "low": 104.0,
        "close": 115.0,
        "volume": 9_000_000.0,
    }
    fields.update(over)
    return gap_frame("AAA", **fields)  # type: ignore[arg-type]


# ---------------------------------------------------------------- §7.1 price rules


def test_gap_exactly_8_percent_passes_and_just_under_fails() -> None:
    # prev 100. open 108 → 108/100 − 1 = 8% exactly (config min_gap_pct). open 107.99 → 7.99%.
    assert float(EP["min_gap_pct"]) == 8
    at = ep(_passing(open_=108.0))
    under = ep(_passing(open_=107.99))
    assert at.failed_rule is None and at.status == "CONFIRMED"  # type: ignore[attr-defined]
    assert under.failed_rule == "gap" and under.status == "REJECTED"  # type: ignore[attr-defined]


def test_gap_exactly_8_percent_in_cents_is_not_failed_by_float_dust() -> None:
    # 43.20 / 40.00 − 1 = 8% in cents. The binary value is not exact; compare_rel_tol
    # must still pass it. 43.19 / 40.00 − 1 = 7.975% fails.
    at = ep(_passing(prev=40.0, open_=43.20, high=50.0, low=42.0, close=46.0))
    under = ep(_passing(prev=40.0, open_=43.19, high=50.0, low=42.0, close=46.0))
    assert at.failed_rule is None  # type: ignore[attr-defined]
    assert under.failed_rule == "gap"  # type: ignore[attr-defined]


def test_hold_close_bound_exactly_at_passes() -> None:
    # prev 100, × 1.05 = 105 exactly. close 105 with location
    # (105 − 90) / (120 − 90) = 0.5 ≥ 0.5. close 104.99 is still in the upper half
    # (14.99/30 = 0.4997) — wait, 0.4997 < 0.5, so pick a wide upper half:
    # low 90, high 110, close 105: (105−90)/(110−90) = 0.75. close 104.99 → 0.7495 ≥ 0.5
    # and 104.99 < 105, so only the close-vs-prev bound fails.
    at = ep(_passing(close=105.0, low=90.0, high=110.0, open_=110.0))
    under = ep(_passing(close=104.99, low=90.0, high=110.0, open_=110.0))
    assert at.failed_rule is None  # type: ignore[attr-defined]
    assert under.failed_rule == "hold"  # type: ignore[attr-defined]


def test_hold_range_bound_exactly_half_passes() -> None:
    # (close − low) / (high − low) = 0.5 exactly, and close still clears 1.05×.
    # low 100, high 112, close 106: (106−100)/(112−100) = 0.5, and 106 ≥ 105.
    # close 105.99: (105.99−100)/12 = 0.49917 < 0.5, and 105.99 ≥ 105.
    at = ep(_passing(low=100.0, high=112.0, close=106.0, open_=110.0))
    under = ep(_passing(low=100.0, high=112.0, close=105.99, open_=110.0))
    assert at.failed_rule is None  # type: ignore[attr-defined]
    assert under.failed_rule == "hold"  # type: ignore[attr-defined]


def test_zero_range_fails_hold_without_dividing_by_zero() -> None:
    # high == low. Close is above 1.05× prev, gap passes, volume passes. Fail closed.
    got = ep(_passing(open_=110.0, high=120.0, low=120.0, close=120.0))
    assert got.failed_rule == "hold"  # type: ignore[attr-defined]
    assert got.status == "REJECTED"  # type: ignore[attr-defined]


def test_gap_failure_wins_over_a_later_hold_failure() -> None:
    got = ep(_passing(open_=107.0, close=100.0))  # gap 7% and close == prev
    assert got.failed_rule == "gap"  # type: ignore[attr-defined]


def test_volume_share_boundary_and_9m_tag() -> None:
    # Exactly 9_000_000 passes and is tagged 9M. One share under fails when 3× ADV
    # is also out of reach (ADV 4_000_000 → 3× = 12_000_000).
    shares = float(EP["min_volume_shares"])
    assert shares == 9_000_000
    at = ep(_passing(volume=shares), adv=4_000_000.0)
    under = ep(_passing(volume=shares - 1), adv=4_000_000.0)
    assert at.failed_rule is None and "9M" in at.tags  # type: ignore[attr-defined]
    assert under.failed_rule == "volume" and "9M" not in under.tags  # type: ignore[attr-defined]


def test_volume_adv_multiple_passes_without_the_9m_tag() -> None:
    # ADV 2_000_000, 3× = 6_000_000 exactly passes. 6_000_000 < 9_000_000, so no 9M tag.
    # 5_999_999 fails both tests.
    at = ep(_passing(volume=6_000_000.0), adv=2_000_000.0)
    under = ep(_passing(volume=5_999_999.0), adv=2_000_000.0)
    assert at.failed_rule is None and "9M" not in at.tags  # type: ignore[attr-defined]
    assert under.failed_rule == "volume"  # type: ignore[attr-defined]


def test_volume_adv_excludes_today() -> None:
    # 20 prior sessions at 1_000_000 and today at 3_000_000.
    # ADV excluding today = 1_000_000, 3× = 3_000_000, so today passes.
    # ADV including today = 23_000_000/21 ≈ 1_095_238, 3× ≈ 3_285_714, so today would fail.
    # 3_000_000 < 9_000_000, so the pass is only the ADV test.
    prior = [1_000_000.0] * 20
    frame = gap_frame("AAA", prior_n=20, prior_volume=1_000_000.0, volume=3_000_000.0)
    assert list(frame["volume"].iloc[:-1]) == prior
    got = ep(frame)  # adv left None: compute from bars, excluding today
    assert got.failed_rule is None  # type: ignore[attr-defined]
    assert "9M" not in got.tags  # type: ignore[attr-defined]


def test_missing_adv_and_volume_under_9m_fails_closed() -> None:
    # One prior bar is not a 20-session ADV. Volume under 9M cannot use the ADV test.
    one = gap_frame("AAA", prior_n=1, volume=1_000_000.0)
    got = ep(one)
    assert got.failed_rule == "volume"  # type: ignore[attr-defined]


# ---------------------------------------------------------------- §7.2 matching


def test_bmo_on_scan_date_is_earnings_and_amc_on_prior_session_is_earnings() -> None:
    bmo = match(earnings=[earn("AAA", AS_OF, "bmo", "0.62", "0.45")])
    amc = match(earnings=[earn("AAA", PRIOR, "amc", "0.62", "0.45")])
    assert bmo.kind == "EARNINGS" and bmo.tracked is True  # type: ignore[attr-defined]
    assert amc.kind == "EARNINGS" and amc.tracked is True  # type: ignore[attr-defined]
    # (0.62 − 0.45) / 0.45 × 100 = 37.777…% → bucket (25, 50] → 4.
    assert bmo.surprise_score == 4  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("when", "hour"),
    [
        (AS_OF, "amc"),  # AMC on T is tomorrow's catalyst
        (PRIOR, "bmo"),  # BMO on T−1 already traded yesterday
        (AS_OF, "dmh"),  # during market hours is neither
        (AS_OF, ""),  # empty hour is neither
        (PRIOR, "dmh"),
        (PRIOR, ""),
    ],
)
def test_dmh_empty_and_swapped_sessions_are_not_earnings(when: date, hour: str) -> None:
    got = match(earnings=[earn("AAA", when, hour)])
    assert got.kind != "EARNINGS"  # type: ignore[attr-defined]
    assert got.kind == "UNEXPLAINED"  # type: ignore[attr-defined]


def test_miss_is_still_earnings_with_surprise_score_1() -> None:
    # actual 0.90 < estimate 1.00: (0.90 − 1) / 1 × 100 = −10% → score 1. Still EARNINGS.
    got = match(earnings=[earn("AAA", AS_OF, "bmo", "0.90", "1.00")])
    assert got.kind == "EARNINGS"  # type: ignore[attr-defined]
    assert got.surprise_score == 1  # type: ignore[attr-defined]


def test_equal_actual_and_estimate_scores_1() -> None:
    got = match(earnings=[earn("AAA", AS_OF, "bmo", "1.00", "1.00")])
    assert got.kind == "EARNINGS" and got.surprise_score == 1  # type: ignore[attr-defined]


def test_first_match_earnings_beats_news() -> None:
    headline = news_item("AAA", AS_OF_TS - timedelta(hours=1), item_id="n-fda")
    got = match(
        earnings=[earn("AAA", AS_OF, "bmo")],
        news=[headline],
        classifier={"n-fda": {"label": "fda", "guidance": None, "numbers": {}}},
    )
    assert got.kind == "EARNINGS"  # type: ignore[attr-defined]
    assert got.kind != "NEWS"  # type: ignore[attr-defined]


def test_guidance_raised_comes_from_the_classifier_not_from_beat_math() -> None:
    filing = text_8k("AAA", AS_OF, items="2.02 7.01", accession="acc-g")
    raised = match(
        earnings=[earn("AAA", AS_OF, "bmo", "0.62", "0.45")],
        filings=[filing],
        classifier={"acc-g": {"label": "guidance", "guidance": "raised", "numbers": {}}},
    )
    held = match(
        earnings=[earn("AAA", AS_OF, "bmo", "0.62", "0.45")],
        filings=[filing],
        classifier={"acc-g": {"label": "guidance", "guidance": "maintained", "numbers": {}}},
    )
    assert raised.guidance_raised is True  # type: ignore[attr-defined]
    assert held.guidance_raised is False and held.kind == "EARNINGS"  # type: ignore[attr-defined]
    # Finnhub already matched: the 8-K is not the fallback, so no VIA 8-K tag.
    assert "VIA 8-K" not in raised.tags  # type: ignore[attr-defined]


def test_finnhub_failure_with_item_202_is_earnings_via_8k() -> None:
    got = match(earnings=None, filings=[text_8k("AAA", AS_OF, items="2.02")])
    assert got.kind == "EARNINGS"  # type: ignore[attr-defined]
    assert "VIA 8-K" in got.tags  # type: ignore[attr-defined]
    assert got.tracked is True  # type: ignore[attr-defined]
    assert "finnhub" in got.failing_sources  # type: ignore[attr-defined]
    # No actual/estimate on the fallback: placeholder score (open question 1).
    assert got.surprise_score == int(CFG["scoring"]["ep_surprise_score_no_estimate"])  # type: ignore[attr-defined]


def test_finnhub_empty_and_item_202_is_also_via_8k() -> None:
    # "fails or has no entry" — an empty successful calendar is the same fallback.
    got = match(earnings=[], filings=[text_8k("AAA", AS_OF)])
    assert got.kind == "EARNINGS" and "VIA 8-K" in got.tags  # type: ignore[attr-defined]


def test_item_1202_is_not_item_202() -> None:
    got = match(earnings=None, filings=[text_8k("AAA", AS_OF, items="12.02")])
    assert got.kind != "EARNINGS"  # type: ignore[attr-defined]
    assert "VIA 8-K" not in got.tags  # type: ignore[attr-defined]


def test_finnhub_and_8k_both_failing_is_unverified_and_kept() -> None:
    got = match(earnings=None, filings=None, news=[], disclosures=[])
    assert got is not None
    assert got.kind == "CATALYST UNVERIFIED"  # type: ignore[attr-defined]
    assert "finnhub" in got.failing_sources  # type: ignore[attr-defined]
    assert "massive_8k" in got.failing_sources  # type: ignore[attr-defined]
    assert got.tracked is False  # type: ignore[attr-defined]
    assert got.kind != "UNEXPLAINED"  # type: ignore[attr-defined]


def test_failed_finnhub_with_a_successful_empty_8k_can_still_be_unexplained() -> None:
    # The 8-K call worked and had no Item 2.02, and news was checked and empty.
    # That is a completed check, not a silent drop. The failed source stays named.
    got = match(earnings=None, filings=[], news=[], disclosures=[])
    assert got.kind == "UNEXPLAINED"  # type: ignore[attr-defined]
    assert "finnhub" in got.failing_sources  # type: ignore[attr-defined]


def test_filing_on_the_scan_date_counts_and_the_prior_session_does_not() -> None:
    on_scan = match(earnings=[], filings=[text_8k("AAA", AS_OF)])
    on_prior = match(earnings=[], filings=[text_8k("AAA", PRIOR)])
    assert on_scan.kind == "EARNINGS" and "VIA 8-K" in on_scan.tags  # type: ignore[attr-defined]
    assert "VIA 8-K" not in on_prior.tags  # type: ignore[attr-defined]


def test_weekend_filing_between_sessions_counts_as_since_the_prior_close() -> None:
    # prior session Friday 2026-09-25, scan Monday 2026-09-28. Saturday's 8-K is after
    # the prior close and on or before the scan. A filing after the scan does not count.
    friday, monday = date(2026, 9, 25), date(2026, 9, 28)
    saturday = match(
        as_of=monday,
        prior_session=friday,
        earnings=[],
        filings=[text_8k("AAA", date(2026, 9, 26))],
    )
    after = match(
        as_of=monday,
        prior_session=friday,
        earnings=[],
        filings=[text_8k("AAA", date(2026, 9, 29))],
    )
    assert saturday.kind == "EARNINGS" and "VIA 8-K" in saturday.tags  # type: ignore[attr-defined]
    assert "VIA 8-K" not in after.tags  # type: ignore[attr-defined]


def test_news_exactly_18h_before_the_close_counts() -> None:
    hours = int(CFG["catalyst"]["matching"]["news_lookback_hours"])
    assert hours == 18
    at = AS_OF_TS - timedelta(hours=hours)
    just_older = at - timedelta(seconds=1)
    classified = {"n1": {"label": "fda", "guidance": None, "numbers": {}}}
    inside = match(news=[news_item("AAA", at)], classifier=classified)
    outside = match(news=[news_item("AAA", just_older)], classifier=classified)
    after = match(
        news=[news_item("AAA", AS_OF_TS + timedelta(minutes=1))],
        classifier=classified,
    )
    assert inside.kind == "NEWS" and inside.label == "fda"  # type: ignore[attr-defined]
    assert inside.surprise_score == int(CFG["scoring"]["ep_surprise_score_news"])  # type: ignore[attr-defined]
    assert inside.tracked is True  # type: ignore[attr-defined]
    assert outside.kind == "UNEXPLAINED"  # type: ignore[attr-defined]
    assert after.kind != "NEWS"  # type: ignore[attr-defined]


def test_disclosure_category_is_used_directly_and_beats_a_headline() -> None:
    headline = news_item("AAA", AS_OF_TS - timedelta(hours=1), item_id="n-fda")
    got = match(
        disclosures=[disclosure("AAA", AS_OF, category="contract", accession="d1")],
        news=[headline],
        classifier={"n-fda": {"label": "fda", "guidance": None, "numbers": {}}},
    )
    assert got.kind == "NEWS"  # type: ignore[attr-defined]
    assert got.label == "contract"  # type: ignore[attr-defined]


def test_news_numbers_are_only_the_ones_stated() -> None:
    item = news_item("AAA", AS_OF_TS - timedelta(hours=2), item_id="n-c")
    got = match(
        news=[item],
        classifier={
            "n-c": {
                "label": "contract",
                "guidance": None,
                "numbers": {"contract_value": Decimal("120000000")},
            }
        },
    )
    assert got.numbers == {"contract_value": Decimal("120000000")}  # type: ignore[attr-defined]
    assert got.label == "contract"  # type: ignore[attr-defined]


def test_classifier_failure_labels_unclassified_and_keeps_the_alert() -> None:
    item = news_item("AAA", AS_OF_TS - timedelta(hours=1), item_id="n-x")
    failed = match(news=[item], classifier=None)
    unknown = match(
        news=[item],
        classifier={"n-x": {"label": "not-a-real-label", "guidance": None, "numbers": {}}},
    )
    assert failed.kind == "NEWS" and failed.tracked is True  # type: ignore[attr-defined]
    assert failed.label == "unclassified"  # type: ignore[attr-defined]
    assert "unclassified" in failed.tags  # type: ignore[attr-defined]
    assert unknown.kind == "NEWS" and unknown.label == "unclassified"  # type: ignore[attr-defined]


def test_earnings_with_text_and_a_failed_classifier_stays_confirmed() -> None:
    got = match(
        earnings=[earn("AAA", AS_OF, "bmo", "1.20", "1.00")],
        filings=[text_8k("AAA", AS_OF, accession="acc-u")],
        classifier=None,
    )
    assert got.kind == "EARNINGS" and got.tracked is True  # type: ignore[attr-defined]
    assert got.label == "unclassified"  # type: ignore[attr-defined]
    assert got.guidance_raised is False  # type: ignore[attr-defined]


def test_sympathy_and_unexplained_are_listed_not_tracked() -> None:
    sympathy = match(same_sector_ep=True)
    plain = match(same_sector_ep=False)
    assert sympathy.kind == "SYMPATHY" and sympathy.tracked is False  # type: ignore[attr-defined]
    assert plain.kind == "UNEXPLAINED" and plain.tracked is False  # type: ignore[attr-defined]


def test_news_beats_sympathy() -> None:
    item = news_item("AAA", AS_OF_TS - timedelta(hours=1), item_id="n-fda")
    got = match(
        news=[item],
        same_sector_ep=True,
        classifier={"n-fda": {"label": "fda", "guidance": None, "numbers": {}}},
    )
    assert got.kind == "NEWS"  # type: ignore[attr-defined]


def test_unverified_price_pass_is_listed_not_dropped() -> None:
    got = ep(_passing(), earnings=None, filings=None, news=[], disclosures=[])
    assert got.status == "LISTED"  # type: ignore[attr-defined]
    assert got.catalyst == "CATALYST UNVERIFIED"  # type: ignore[attr-defined]
    assert got.failed_rule is None  # type: ignore[attr-defined]
    assert "finnhub" in got.failing_sources  # type: ignore[attr-defined]


# ---------------------------------------------------------------- tags on the gap day


def test_big_growth_and_9m_tags_on_a_confirmed_ep() -> None:
    got = ep(_passing(volume=9_000_000.0), growth=growth("150", "40"))
    assert got.status == "CONFIRMED"  # type: ignore[attr-defined]
    assert {"BIG GROWTH", "9M"} <= set(got.tags)  # type: ignore[attr-defined]


def test_neglected_and_extended_are_measured_before_the_gap() -> None:
    # 64 pre-gap closes: 100 … then 140. 63-session return = 140/100 − 1 = 40% ≤ 50,
    # so NOT extended. The gap day closes at 220, which would be > 50% if today were
    # included (220/100 − 1 = 120%). Volume today is 20× ADV; the prior 60 are quiet,
    # and the pre-gap return is 0% on a flat path rebuilt below for NEGLECTED.
    path = [100.0] * 63 + [140.0]
    frame = gap_frame("AAA", prior_closes=path, open_=150.0, high=230.0, low=148.0, close=220.0)
    not_extended = ep(frame)
    assert "EXTENDED" not in not_extended.tags  # type: ignore[attr-defined]

    # Flat 127 sessions at 40, then a gap day with huge volume and a close far above
    # any pre-gap EMA. 127 bars have no EMA200, so NEGLECTED needs both remaining
    # signals (return 0% in range, quiet prior volume). Today's volume must not count.
    quiet = [40.0] * 127
    neglected = ep(
        gap_frame(
            "AAA",
            prior_closes=quiet,
            open_=50.0,
            high=60.0,
            low=48.0,
            close=55.0,
            volume=50_000_000.0,
        )
    )
    assert "NEGLECTED" in neglected.tags  # type: ignore[attr-defined]
    assert neglected.status == "CONFIRMED"  # type: ignore[attr-defined]


def test_extended_exactly_50_before_the_gap_is_not_tagged() -> None:
    # 150/100 − 1 = 50% exactly on the prior close. Strict: not EXTENDED.
    path = [100.0] * 63 + [150.0]
    frame = gap_frame("AAA", prior_closes=path, open_=160.0, high=180.0, low=158.0, close=170.0)
    assert "EXTENDED" not in ep(frame).tags  # type: ignore[attr-defined]
    over = [100.0] * 63 + [150.01]
    frame_over = gap_frame(
        "AAA", prior_closes=over, open_=160.0, high=180.0, low=158.0, close=170.0
    )
    assert "EXTENDED" in ep(frame_over).tags  # type: ignore[attr-defined]


def test_evaluate_ep_ignores_bars_after_as_of() -> None:
    frame = _passing()
    as_of = frame["date"].iloc[-1]
    future = add_bar(frame, date(2026, 9, 28), 1.0, 1.0, 1.0, 1.0, volume=1.0)
    trimmed = ep(frame)
    leaked = ep(future, as_of=as_of)
    assert leaked.status == trimmed.status  # type: ignore[attr-defined]
    assert leaked.failed_rule == trimmed.failed_rule  # type: ignore[attr-defined]
    assert set(leaked.tags) == set(trimmed.tags)  # type: ignore[attr-defined]


# ---------------------------------------------------------------- sympathy scan


def test_scan_sympathy_uses_the_sector_column_and_ignores_a_failed_peer() -> None:
    # QNEG gaps and has a BMO report. PEER gaps in the same sector with no news.
    # LONE gaps in another sector. WEAK gaps but fails hold, so it does not sponsor
    # sympathy for anyone.
    def _row(ticker: str, sector: str) -> dict[str, object]:
        return feature_row(ticker, sector=sector, adv=1_000_000.0, close=115.0, prior_close=100.0)

    rows = [
        _row("QNEG", "Technology"),
        _row("PEER", "Technology"),
        _row("LONE", "Utilities"),
        _row("WEAK", "Energy"),
    ]
    qneg = _passing()
    qneg["ticker"] = "QNEG"
    qneg["key"] = "QNEG"
    peer = _passing()
    peer["ticker"] = "PEER"
    peer["key"] = "PEER"
    lone = _passing()
    lone["ticker"] = "LONE"
    lone["key"] = "LONE"
    weak = _passing(close=100.0)  # fails hold
    weak["ticker"] = "WEAK"
    weak["key"] = "WEAK"
    out = scan_session(
        features(rows),
        history(qneg, peer, lone, weak),
        as_of=AS_OF,
        as_of_ts=AS_OF_TS,
        earnings=[earn("QNEG", AS_OF, "bmo", "0.62", "0.45")],
        filings=[],
        disclosures=[],
        news=[],
        growth={},
        classifier={},
        cfg=CFG,
    )
    assert out["QNEG"].status == "CONFIRMED" and out["QNEG"].catalyst == "EARNINGS"
    assert out["PEER"].status == "LISTED" and out["PEER"].catalyst == "SYMPATHY"
    assert out["PEER"].tracked is False
    assert out["LONE"].catalyst == "UNEXPLAINED"
    assert out["WEAK"].status == "REJECTED" and out["WEAK"].failed_rule == "hold"
    # A rejected peer is not an EP, so it does not pull a same-sector name into SYMPATHY.
    # Energy has no confirmed EP.
    assert out["WEAK"].catalyst != "SYMPATHY"


def test_scan_skips_names_outside_the_universe() -> None:
    row = feature_row("AAA", in_universe=False, adv=1_000_000.0)
    out = scan_session(
        features([row]),
        history(_passing()),
        as_of=AS_OF,
        as_of_ts=AS_OF_TS,
        earnings=[earn("AAA", AS_OF, "bmo")],
        filings=[],
        disclosures=[],
        news=[],
        growth={},
        classifier={},
        cfg=CFG,
    )
    assert "AAA" not in out


# ---------------------------------------------------------------- §7.4 DEP geometry


def _dep_rows(
    *,
    n_after: int,
    after: tuple[float, float, float, float] = (112.0, 113.0, 110.0, 112.0),
    day1: tuple[float, float, float, float] = (105.0, 110.0, 100.0, 105.0),
    post: tuple[float, float, float, float] = (120.0, 120.0, 120.0, 120.0),
) -> pd.DataFrame:
    """day1, then `post` (the highest close), then `n_after - 1` copies of `after`.

    Default: day1 range (110/100 − 1) = 10%; post range 0%; mean 5%; 0.7 × 5 = 3.5%.
    `after` high 113 / low 110 → range 2.727% < 3.5. Depth (120 − 110) / 120 = 8.333% ≤ 15.
    Close 112 < base high 120. day1 low 100, later closes stay above it.
    sessions since day 1 = n_after (post counts as one).
    """
    rows = [(*day1, 1_000_000.0), (*post, 1_000_000.0)]
    rows += [(*after, 1_000_000.0)] * (n_after - 1)
    return ohlcv("DEP", rows)


def _dep(frame: pd.DataFrame, adr: float = 5.0) -> object:
    return evaluate_dep(
        frame,
        ticker="DEP",
        day1=frame["date"].iloc[0],
        as_of=frame["date"].iloc[-1],
        adr_pct=adr,
        cfg=CFG,
    )


def test_dep_base_ready_hand_values() -> None:
    # 3 sessions after day 1 (post + 2). Depth (120 − 110) / 120 = 8.333% ≤ 15.
    # Pivot = base high = high of the highest-close bar = 120. today low = 110.
    # ADR 5%: floor = 120 × 0.95 = 114, which binds over today low 110.
    state = _dep(_dep_rows(n_after=3), adr=5.0)
    assert state.status == "BASE READY"  # type: ignore[attr-defined]
    assert state.sessions_since_day1 == 3  # type: ignore[attr-defined]
    assert state.pivot == Decimal("120")  # type: ignore[attr-defined]
    assert state.base_high == Decimal("120")  # type: ignore[attr-defined]
    assert state.base_low == Decimal("110")  # type: ignore[attr-defined]
    assert state.depth_pct == pytest.approx(100 * (120 - 110) / 120)  # type: ignore[attr-defined]
    assert state.stop_loss == Decimal("114")  # type: ignore[attr-defined]


def test_dep_two_sessions_is_not_ready() -> None:
    state = _dep(_dep_rows(n_after=2))
    assert state.sessions_since_day1 == 2  # type: ignore[attr-defined]
    assert state.status == "TRACKING"  # type: ignore[attr-defined]


def test_dep_depth_exactly_15_percent_passes() -> None:
    # base high 100, base low 85: (100 − 85) / 100 = 15% exactly. 84.99 → 15.01% fails.
    # day1 low is 80 so later closes (86) are not a failure. day1 range
    # (110/80 − 1) = 37.5% and the post bar's range is 0, so 0.7 × their mean is
    # 13.125%. Base range (87/85 − 1) = 2.35%, well under that.
    day1 = (105.0, 110.0, 80.0, 105.0)
    post = (100.0, 100.0, 100.0, 100.0)
    ready = _dep_rows(n_after=3, day1=day1, post=post, after=(86.0, 87.0, 85.0, 86.0))
    tight = _dep(ready)
    assert tight.status == "BASE READY"  # type: ignore[attr-defined]
    assert tight.depth_pct == pytest.approx(15.0)  # type: ignore[attr-defined]
    fail = _dep(_dep_rows(n_after=3, day1=day1, post=post, after=(86.0, 87.0, 84.99, 86.0)))
    assert fail.status != "BASE READY"  # type: ignore[attr-defined]


def test_dep_contraction_equal_to_0_7_fails_and_just_under_passes() -> None:
    # Reference mean range = 5%. 0.7 × 5 = 3.5%. Four sessions after day 1 so the last
    # 3 bars are all base bars (they do not include the 0% post bar).
    # low 110, high 113.85 → (113.85/110 − 1) = 3.5% exactly, not strictly under.
    # high 113 → (113/110 − 1) = 2.727%, which is under. Depth (120 − 110) / 120 = 8.333%.
    equal = _dep(_dep_rows(n_after=4, after=(112.0, 113.85, 110.0, 112.0)))
    under = _dep(_dep_rows(n_after=4, after=(112.0, 113.0, 110.0, 112.0)))
    assert equal.status != "BASE READY"  # type: ignore[attr-defined]
    assert under.status == "BASE READY"  # type: ignore[attr-defined]


def test_dep_close_equal_to_base_high_is_not_ready() -> None:
    # Today closes AT the post-gap high's close, so it ties for highest close. The
    # earliest bar wins: its high is 120, not the later bar's high of 130.
    # close < base high is false either way; the high distinguishes the tie.
    tied = _dep_rows(n_after=3, after=(120.0, 130.0, 110.0, 120.0))
    state = _dep(tied)
    assert state.base_high == Decimal("120")  # type: ignore[attr-defined]
    assert state.status != "BASE READY"  # type: ignore[attr-defined]


def test_dep_base_high_is_the_high_of_the_highest_close_not_the_highest_high() -> None:
    # Earliest highest close is 50 with high 52. A later bar closes 40 but trades up to 80.
    # base_high = 52, not 80. A tie on the close uses the earlier bar (high 52, not 70).
    rows = [
        (20.0, 30.0, 18.0, 22.0, 1_000_000.0),  # day 1
        (48.0, 52.0, 47.0, 50.0, 1_000_000.0),  # highest close, high 52
        (49.0, 70.0, 46.0, 50.0, 1_000_000.0),  # same close, later, higher high: ignored
        (40.0, 80.0, 39.0, 42.0, 1_000_000.0),
        (41.0, 44.0, 40.0, 43.0, 1_000_000.0),
    ]
    state = _dep(ohlcv("DEP", rows))
    assert state.base_high == Decimal("52")  # type: ignore[attr-defined]


def test_dep_close_below_day1_low_fails_and_equal_does_not() -> None:
    # A close strictly below the day-1 low fails even if a later close recovers.
    # A close equal to the day-1 low does not fail.
    broke = [
        (20.0, 30.0, 18.0, 22.0, 1e6),
        (24.0, 26.0, 19.0, 25.0, 1e6),
        (20.0, 21.0, 17.0, 17.5, 1e6),  # 17.5 < 18
        (24.0, 28.0, 23.0, 27.0, 1e6),
    ]
    equal = [
        (20.0, 30.0, 18.0, 22.0, 1e6),
        (24.0, 26.0, 18.0, 25.0, 1e6),
        (19.0, 22.0, 18.0, 18.0, 1e6),  # close == day-1 low
        (24.0, 28.0, 23.0, 27.0, 1e6),
    ]
    assert _dep(ohlcv("DEP", broke)).status == "FAILED"  # type: ignore[attr-defined]
    assert _dep(ohlcv("DEP", equal)).status != "FAILED"  # type: ignore[attr-defined]


def test_dep_session_15_still_tracked_and_session_16_expires() -> None:
    # Flat bars after day 1 close at the base high, so the track is neither ready nor
    # failed. Session 15 stays TRACKING. Session 16 is EXPIRED (no ticket).
    flat = (11.0, 11.0, 11.0, 11.0)
    day1 = (10.0, 12.0, 9.0, 11.0)
    at_15 = _dep(_dep_rows(n_after=15, day1=day1, post=flat, after=flat))
    at_16 = _dep(_dep_rows(n_after=16, day1=day1, post=flat, after=flat))
    assert at_15.sessions_since_day1 == 15 and at_15.status == "TRACKING"  # type: ignore[attr-defined]
    assert at_16.sessions_since_day1 == 16 and at_16.status == "EXPIRED"  # type: ignore[attr-defined]


def test_evaluate_dep_ignores_a_later_failure() -> None:
    frame = _dep_rows(n_after=3)
    as_of = frame["date"].iloc[-1]
    future_day = date(2026, 10, 2)
    # A later close under the day-1 low would FAIL a scan on that later day.
    leaked = add_bar(frame, future_day, 1.0, 1.0, 1.0, 1.0)
    assert _dep(frame).status == "BASE READY"  # type: ignore[attr-defined]
    held = evaluate_dep(
        leaked, ticker="DEP", day1=frame["date"].iloc[0], as_of=as_of, adr_pct=5.0, cfg=CFG
    )
    assert held.status == "BASE READY"
    assert held.stop_loss == _dep(frame).stop_loss  # type: ignore[attr-defined]


def test_scan_dep_does_not_treat_today_as_a_delayed_base() -> None:
    # A fresh EP (0 sessions since day 1) is not a DEP base. scan_dep may omit it or
    # mark it TRACKING; it must not mark it BASE READY.
    row = feature_row("AAA", adv=1_000_000.0, adr_pct=5.0)
    out = scan_dep(
        features([row]),
        history(_passing()),
        as_of=AS_OF,
        as_of_ts=AS_OF_TS,
        earnings=[earn("AAA", AS_OF, "bmo")],
        filings=[],
        disclosures=[],
        news=[],
        growth={},
        classifier={},
        cfg=CFG,
    )
    if "AAA" in out:
        assert out["AAA"].status != "BASE READY"
