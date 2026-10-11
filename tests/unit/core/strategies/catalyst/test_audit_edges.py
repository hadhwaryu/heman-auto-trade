"""Audit edges the T5 suite did not pin (SPEC §7). Each case fails if a classic
off-by-one, wrong inequality, or wrong source-order bug is introduced.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pandas as pd

from scanner.core.strategies.catalyst import dep
from scanner.core.strategies.catalyst.catalyst_rules import is_neglected
from scanner.core.strategies.catalyst.ep_detect import scan_dep
from tests.fakes.breakout import AS_OF, feature_row, features, history
from tests.fakes.catalyst import (
    AS_OF_TS,
    CFG,
    disclosure,
    earn,
    gap_frame,
    news_item,
    ohlcv,
    text_8k,
)
from tests.unit.core.strategies.catalyst.test_dep_plugin import _ctx
from tests.unit.core.strategies.catalyst.test_ep_detect import _dep, match

TAGS = CFG["catalyst"]["tags"]
TOL = float(CFG["features"]["compare_rel_tol"])


def _flat(
    n: int, price: float = 100.0, volume: float = 1_000_000.0
) -> tuple[list[float], list[float]]:
    return [price] * n, [volume] * n


# ---------------------------------------------------------------- NEGLECTED windows


def test_neglected_volume_window_is_60_sessions_not_59() -> None:
    # 127 flat closes: 126-session return is 0% (inside). Trend is false.
    # A 3_000_000 bar on the oldest of the prior 60 is > 2× its own 1_000_000 ADV.
    # The same bar one session earlier is outside the window.
    closes, quiet = _flat(127)
    loud_inside = list(quiet)
    loud_inside[-60] = 3_000_000.0
    loud_outside = list(quiet)
    loud_outside[-61] = 3_000_000.0
    assert is_neglected(closes, loud_inside, 1.0, 1.0, TAGS, TOL) is False
    assert is_neglected(closes, loud_outside, 1.0, 1.0, TAGS, TOL) is True


def test_neglected_volume_uses_each_sessions_own_adv() -> None:
    # The oldest of the 60 prints 3_000_000, but one of the 20 bars before it is
    # 100_000_000, so that session's own ADV is 5_950_000 and 3M is not > 2×.
    # Every other judged bar is 1_000_000. A single end-of-series ADV of 1M would
    # treat 3M as loud and drop NEGLECTED.
    closes, volumes = _flat(127)
    volumes[-60] = 3_000_000.0
    volumes[-80] = 100_000_000.0  # oldest of the 20 sessions before that bar
    assert is_neglected(closes, volumes, 1.0, 1.0, TAGS, TOL) is True


def test_neglected_return_window_is_126_sessions_not_125() -> None:
    # 127 closes: [50] + [100]×125 + [120]. The 126-session return is 120/50 − 1 = 140%,
    # outside [−30, +20]. A 125-session window is 120/100 − 1 = 20%, which is inside.
    # Volume is quiet and the trend is false, so only the return signal can fail the tag.
    closes = [50.0] + [100.0] * 125 + [120.0]
    volumes = [1_000_000.0] * 127
    assert is_neglected(closes, volumes, 1.0, 1.0, TAGS, TOL) is False


def test_extended_window_is_63_sessions_before_the_gap() -> None:
    # Pre-gap: [100] + [200]×62 + [151]. 63-session return = 151/100 − 1 = 51% → EXTENDED.
    # A 62-session window is 151/200 − 1 = −24.5% and would not tag it.
    path = [100.0] + [200.0] * 62 + [151.0]
    frame = gap_frame(
        "AAA",
        prior_closes=path,
        open_=170.0,
        high=190.0,
        low=165.0,
        close=180.0,
        volume=9_000_000.0,
    )
    from tests.unit.core.strategies.catalyst.test_ep_detect import ep

    got = ep(frame)
    assert "EXTENDED" in got.tags  # type: ignore[attr-defined]


# ---------------------------------------------------------------- catalyst matching


def test_news_published_at_the_scan_instant_counts() -> None:
    classified = {"n-close": {"label": "fda", "guidance": None, "numbers": {}}}
    got = match(
        news=[news_item("AAA", AS_OF_TS, item_id="n-close")],
        classifier=classified,
    )
    assert got.kind == "NEWS"  # type: ignore[attr-defined]
    assert got.tracked is True  # type: ignore[attr-defined]
    assert got.label == "fda"  # type: ignore[attr-defined]


def test_wrong_hour_finnhub_row_does_not_block_the_8k_fallback() -> None:
    # AMC on the scan date is not a BMO-on-T hit. Item 2.02 still counts.
    got = match(
        earnings=[earn("AAA", AS_OF, "amc")],
        filings=[text_8k("AAA", AS_OF, items="2.02")],
    )
    assert got.kind == "EARNINGS"  # type: ignore[attr-defined]
    assert "VIA 8-K" in got.tags  # type: ignore[attr-defined]


def test_item_202_beats_a_headline() -> None:
    headline = news_item("AAA", AS_OF_TS - timedelta(hours=1), item_id="n-fda")
    got = match(
        earnings=[],
        filings=[text_8k("AAA", AS_OF, items="2.02")],
        news=[headline],
        classifier={"n-fda": {"label": "fda", "guidance": None, "numbers": {}}},
    )
    assert got.kind == "EARNINGS"  # type: ignore[attr-defined]
    assert "VIA 8-K" in got.tags  # type: ignore[attr-defined]
    assert got.kind != "NEWS"  # type: ignore[attr-defined]


def test_unverified_beats_sympathy_when_a_source_failed() -> None:
    got = match(earnings=None, filings=None, news=[], disclosures=[], same_sector_ep=True)
    assert got.kind == "CATALYST UNVERIFIED"  # type: ignore[attr-defined]
    assert got.tracked is False  # type: ignore[attr-defined]
    assert "finnhub" in got.failing_sources  # type: ignore[attr-defined]
    assert "massive_8k" in got.failing_sources  # type: ignore[attr-defined]


def test_empty_finnhub_with_a_failed_8k_is_unverified() -> None:
    # An empty calendar does not finish the earnings path when the 8-K call failed.
    got = match(earnings=[], filings=None, news=[], disclosures=[])
    assert got.kind == "CATALYST UNVERIFIED"  # type: ignore[attr-defined]
    assert "massive_8k" in got.failing_sources  # type: ignore[attr-defined]


def test_a_failed_headline_source_does_not_veto_a_disclosure() -> None:
    got = match(
        earnings=[],
        filings=[],
        disclosures=[disclosure("AAA", AS_OF, category="contract")],
        news=None,
    )
    assert got.kind == "NEWS"  # type: ignore[attr-defined]
    assert got.label == "contract"  # type: ignore[attr-defined]
    assert got.tracked is True  # type: ignore[attr-defined]


def test_a_failed_disclosure_source_is_not_no_news() -> None:
    got = match(earnings=[], filings=[], disclosures=None, news=[])
    assert got.kind == "CATALYST UNVERIFIED"  # type: ignore[attr-defined]
    assert "massive_disclosures" in got.failing_sources  # type: ignore[attr-defined]


def test_another_tickers_earnings_do_not_count() -> None:
    got = match(earnings=[earn("BBB", AS_OF, "bmo")], filings=[], news=[], disclosures=[])
    assert got.kind == "UNEXPLAINED"  # type: ignore[attr-defined]


def test_a_missing_classifier_key_keeps_the_headline() -> None:
    item = news_item("AAA", AS_OF_TS - timedelta(hours=1), item_id="n-x")
    got = match(news=[item], classifier={})
    assert got.kind == "NEWS"  # type: ignore[attr-defined]
    assert got.tracked is True  # type: ignore[attr-defined]
    assert got.label == "unclassified"  # type: ignore[attr-defined]


# ---------------------------------------------------------------- DEP geometry


def test_dep_base_low_excludes_the_pivot_bar() -> None:
    # The post-gap bar's low is 50. Lows after it are 110. Depth uses 110, not 50.
    day1 = (100.0, 110.0, 90.0, 100.0, 1_000_000.0)
    post = (120.0, 120.0, 50.0, 120.0, 1_000_000.0)
    later = (112.0, 113.0, 110.0, 112.0, 1_000_000.0)
    state = _dep(ohlcv("DEP", [day1, post, later, later]))
    assert state.base_low == Decimal("110")  # type: ignore[attr-defined]
    assert state.status == "BASE READY"  # type: ignore[attr-defined]


def test_a_wick_under_the_day1_low_is_not_a_failure() -> None:
    rows = [
        (20.0, 30.0, 18.0, 22.0, 1_000_000.0),
        (24.0, 26.0, 10.0, 25.0, 1_000_000.0),  # low 10 < day-1 low 18; close 25 is not
        (24.0, 28.0, 23.0, 27.0, 1_000_000.0),
    ]
    assert _dep(ohlcv("DEP", rows)).status != "FAILED"  # type: ignore[attr-defined]


def test_dep_ready_when_the_pivot_high_is_above_the_highest_close() -> None:
    # Highest close is 50 on a bar whose high is 52. Today also closes 50, so a
    # comparison against the highest close stays TRACKING. close < that bar's high
    # is ready. Depth uses lows after the pivot bar.
    rows = [
        (30.0, 40.0, 20.0, 30.0, 1_000_000.0),
        (50.0, 52.0, 50.0, 50.0, 1_000_000.0),
        (49.0, 50.0, 48.0, 49.0, 1_000_000.0),
        (49.0, 50.0, 48.0, 49.0, 1_000_000.0),
        (49.0, 50.5, 48.0, 50.0, 1_000_000.0),
    ]
    state = _dep(ohlcv("DEP", rows))
    assert state.base_high == Decimal("52")  # type: ignore[attr-defined]
    assert state.pivot == Decimal("52")  # type: ignore[attr-defined]
    assert state.status == "BASE READY"  # type: ignore[attr-defined]


def test_dep_contraction_uses_the_last_3_sessions_not_the_last_2() -> None:
    # Day-1 range 10% and a 0% post-gap bar: 0.7 × their mean is 3.5%.
    # Base ranges 5%, 2.75%, 2.75%. The last-3 mean is 3.5% (not strictly under).
    # The last-2 mean is 2.75%, which would be BASE READY.
    # Lows stay at or above 102 so depth is exactly 15% and does not decide this.
    day1 = (105.0, 110.0, 100.0, 105.0, 1_000_000.0)
    post = (120.0, 120.0, 120.0, 120.0, 1_000_000.0)
    wide = (105.0, 107.1, 102.0, 105.0, 1_000_000.0)  # 107.1/102 − 1 = 5%
    tight = (112.0, 113.025, 110.0, 112.0, 1_000_000.0)  # 113.025/110 − 1 = 2.75%
    state = _dep(ohlcv("DEP", [day1, post, wide, tight, tight]))
    assert state.status != "BASE READY"  # type: ignore[attr-defined]


def test_a_day1_low_break_on_session_16_is_failed_not_expired() -> None:
    day1 = (105.0, 110.0, 100.0, 105.0, 1_000_000.0)
    flat = (112.0, 113.0, 110.0, 112.0, 1_000_000.0)
    broke = (100.0, 101.0, 90.0, 99.0, 1_000_000.0)  # close 99 < day-1 low 100
    rows = [day1, *([flat] * 15), broke]
    state = _dep(ohlcv("DEP", rows))
    assert state.sessions_since_day1 == 16  # type: ignore[attr-defined]
    assert state.status == "FAILED"  # type: ignore[attr-defined]


def _gap_then_base(ticker: str, n_after: int) -> pd.DataFrame:
    """Quiet 90s, a price-valid gap, then a base that is ready once n_after ≥ 4."""
    quiet = [(90.0, 90.0, 90.0, 90.0, 1_000_000.0)] * 25
    day1 = (105.0, 110.0, 100.0, 105.0, 5_000_000.0)
    post = (120.0, 120.0, 120.0, 120.0, 1_000_000.0)
    base = (112.0, 113.0, 110.0, 112.0, 1_000_000.0)
    return ohlcv(ticker, [*quiet, day1, post, *([base] * (n_after - 1))])


def test_scan_dep_still_sees_day1_on_session_15() -> None:
    frame = _gap_then_base("HELD", 15)
    day1 = frame["date"].iloc[25]
    row = feature_row("HELD", adv=1_000_000.0, adr_pct=5.0, close=112.0)
    kwargs = {
        "as_of": AS_OF,
        "as_of_ts": AS_OF_TS,
        "earnings": [earn("HELD", day1, "bmo")],
        "filings": [],
        "disclosures": [],
        "news": [],
        "growth": {},
        "classifier": {},
        "cfg": CFG,
    }
    found = scan_dep(features([row]), history(frame), **kwargs)
    assert found["HELD"].status == "BASE READY"
    assert found["HELD"].sessions_since_day1 == 15
    candidates = dep.PLUGIN.detect(
        features([row]),
        _ctx(history(frame), earnings=[earn("HELD", day1, "bmo")]),
    )
    assert [c.ticker for c in candidates] == ["HELD"]


def test_a_catalyst_after_day1_does_not_confirm_that_day() -> None:
    # The gap is four sessions before the scan. The only Item 2.02 (and the only
    # BMO row, in the second case) is dated the scan date, so day 1 has no catalyst.
    frame = _gap_then_base("LATE", 4)
    row = feature_row("LATE", adv=1_000_000.0, adr_pct=5.0, close=112.0)
    table = features([row])
    bars = history(frame)
    via_later = scan_dep(
        table,
        bars,
        as_of=AS_OF,
        as_of_ts=AS_OF_TS,
        earnings=[],
        filings=[text_8k("LATE", AS_OF, items="2.02")],
        disclosures=[],
        news=[],
        growth={},
        classifier={},
        cfg=CFG,
    )
    bmo_later = scan_dep(
        table,
        bars,
        as_of=AS_OF,
        as_of_ts=AS_OF_TS,
        earnings=[earn("LATE", AS_OF, "bmo")],
        filings=[],
        disclosures=[],
        news=[],
        growth={},
        classifier={},
        cfg=CFG,
    )
    assert all(state.status != "BASE READY" for state in via_later.values())
    assert all(state.status != "BASE READY" for state in bmo_later.values())
