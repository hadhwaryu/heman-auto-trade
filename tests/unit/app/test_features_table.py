"""scanner/app/features_table.py: the nightly features table and market row (SPEC §4, §5).

Hand-built histories (shape of `load_history`: date, key, ticker, open, high, low, close,
volume). Every bar has high = close x 1.01, low = close x 0.99, so Range% is
1.01/0.99 - 1 = 2.0202...% on every bar.

Universe (§4) uses prior close and ADV$ from the features, type/exchange/market cap from the
T1 reference (exchange as MIC). RS rank and LEADER are computed among universe members only.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pandas as pd
import pytest

from scanner.app.config import load_config
from scanner.app.features_table import build_features, build_market_row

CFG = load_config()
AS_OF = date(2026, 9, 25)
RANGE = (1.01 / 0.99 - 1) * 100


def sessions_ending(as_of: date, n: int) -> list[date]:
    days = pd.bdate_range(end=pd.Timestamp(as_of), periods=n)
    return [d.date() for d in days]


def frame(
    ticker: str, closes: list[float], volumes: list[float], as_of: date = AS_OF
) -> pd.DataFrame:
    days = sessions_ending(as_of, len(closes))
    return pd.DataFrame(
        {
            "date": days,
            "key": [ticker] * len(closes),
            "ticker": [ticker] * len(closes),
            "open": closes,
            "high": [c * 1.01 for c in closes],
            "low": [c * 0.99 for c in closes],
            "close": closes,
            "volume": volumes,
        }
    )


def ref(
    sic: str | None = "7372", cap: str | None = "5000000000", type_: str = "CS"
) -> dict[str, Any]:
    return {
        "cik": "0000000001",
        "type": type_,
        "exchange": "XNAS",
        "sic": sic,
        "market_cap": cap,
    }


# A: 64 bars, r63 = +10% (20 -> 22); today's volume 9M, prior volumes 2M
A = frame("AAA", [20.0] * 63 + [22.0], [2_000_000.0] * 63 + [9_000_000.0])
# B: 64 bars, r63 = +20%
B = frame("BBB", [20.0] * 63 + [24.0], [2_000_000.0] * 64)
# C: 64 bars, r63 = +50%
C = frame("CCC", [20.0] * 63 + [30.0], [2_000_000.0] * 64)
# D: 62 bars (61 returns: no RS); falls today -> below EMA50
D = frame("DDD", [20.0] * 61 + [19.0], [2_000_000.0] * 62)
# N: non-member (prior close $5); best return (+100%)
N = frame("NNN", [5.0] * 63 + [10.0], [10_000_000.0] * 64)
# E: 40 bars, rising today; member (ADV$ exists) but < 50 sessions for breadth
E = frame("EEE", [20.0] * 39 + [25.0], [2_000_000.0] * 40)
# QQQ: index ETF, steady rise -> index trend UP
QQQ = frame("QQQ", [100.0 + i for i in range(80)], [50_000_000.0] * 80)

HISTORY = pd.concat([A, B, C, D, N, E, QQQ], ignore_index=True)
REFERENCE = {
    "AAA": ref("7372"),  # Technology
    "BBB": ref("7372"),  # Technology
    "CCC": ref("3559", cap="12000000000"),  # Industrials, LARGE
    "DDD": ref("2836", cap="1500000000"),  # Health Care, SMALL
    "NNN": ref("4911"),  # Utilities (non-member)
    "EEE": ref("4911"),  # Utilities
    "QQQ": ref(None, cap=None, type_="ETF"),
}


@pytest.fixture(scope="module")
def table() -> pd.DataFrame:
    return build_features(HISTORY, AS_OF, REFERENCE, CFG)


def missing(value: Any) -> bool:
    """None, or a pandas missing marker (NaN/NA) if the column is numeric."""
    return value is None or bool(pd.isna(value))


def row(table: pd.DataFrame, key: str) -> pd.Series:
    rows = table[table["key"] == key]
    assert len(rows) == 1, f"expected one row for {key}"
    return rows.iloc[0]


REQUIRED_COLUMNS = {
    "key",
    "ticker",
    "date",
    "bars",
    "close",
    "prior_close",
    "adr_pct",
    "adv",
    "adv_dollars",
    "ema9",
    "ema21",
    "ema50",
    "ema150",
    "ema200",
    "ema_flags",
    "ema21_rising",
    "rs_score",
    "rs_rank",
    "leader",
    "sector",
    "sector_third",
    "cap_tag",
    "market_cap",
    "in_universe",
    "universe_reasons",
}


# ---------------------------------------------------------------- shape


def test_columns_present(table: pd.DataFrame) -> None:
    assert set(table.columns) >= REQUIRED_COLUMNS


def test_one_row_per_key_with_bar_on_as_of(table: pd.DataFrame) -> None:
    assert sorted(table["key"]) == ["AAA", "BBB", "CCC", "DDD", "EEE", "NNN", "QQQ"]
    assert all(d == AS_OF for d in table["date"])


def test_key_without_bar_on_as_of_has_no_row() -> None:
    stale = frame("OLD", [20.0] * 70, [2_000_000.0] * 70, as_of=AS_OF - timedelta(days=7))
    t = build_features(pd.concat([HISTORY, stale]), AS_OF, {**REFERENCE, "OLD": ref()}, CFG)
    assert "OLD" not in set(t["key"])


def test_bars_counts_history(table: pd.DataFrame) -> None:
    assert row(table, "AAA")["bars"] == 64
    assert row(table, "DDD")["bars"] == 62
    assert row(table, "EEE")["bars"] == 40


# ---------------------------------------------------------------- per-ticker metrics


def test_close_and_prior_close(table: pd.DataFrame) -> None:
    a = row(table, "AAA")
    assert a["close"] == pytest.approx(22.0)
    assert a["prior_close"] == pytest.approx(20.0)


def test_adv_excludes_today(table: pd.DataFrame) -> None:
    a = row(table, "AAA")
    # prior 20 sessions all 2M; today's 9M must not count (with today: 2.35M)
    assert a["adv"] == pytest.approx(2_000_000.0)
    # ADV$ = mean(close x volume) over prior 20 = 20 x 2M = 40M
    assert a["adv_dollars"] == pytest.approx(40_000_000.0)


def test_adr_pct(table: pd.DataFrame) -> None:
    assert row(table, "AAA")["adr_pct"] == pytest.approx(RANGE)


def test_ema_values_hand_computed(table: pd.DataFrame) -> None:
    a = row(table, "AAA")
    # seed 20 for every period; one jump to 22 today: 20 + 2 x 2/(n+1)
    assert a["ema9"] == pytest.approx(20.0 + 2.0 * 2 / 10)  # 20.4
    assert a["ema21"] == pytest.approx(20.0 + 2.0 * 2 / 22)  # 20.1818
    assert a["ema50"] == pytest.approx(20.0 + 2.0 * 2 / 51)  # 20.0784


def test_ema_none_when_status_none(table: pd.DataFrame) -> None:
    # 64 bars < 150 and < 200 sessions: status NONE -> no value
    a = row(table, "AAA")
    assert missing(a["ema150"])
    assert missing(a["ema200"])
    assert not missing(a["ema50"])


def test_ema_flags_short(table: pd.DataFrame) -> None:
    # 64 bars: EMA9 VALID (27), EMA21 VALID (63 <= 64), EMA50 SHORT, 150/200 NONE
    assert tuple(row(table, "AAA")["ema_flags"]) == (50,)
    # 62 bars: EMA21 SHORT (62 < 63), EMA50 SHORT
    assert tuple(row(table, "DDD")["ema_flags"]) == (21, 50)
    # 40 bars: EMA21 SHORT (40 < 63), EMA50 NONE
    assert tuple(row(table, "EEE")["ema_flags"]) == (21,)
    # 80 bars QQQ: EMA21 VALID, EMA50 SHORT (80 < 150), 150/200 NONE
    assert tuple(row(table, "QQQ")["ema_flags"]) == (50,)


def test_ema_none_below_n_sessions(table: pd.DataFrame) -> None:
    e = row(table, "EEE")
    assert missing(e["ema50"])  # 40 < 50
    assert not missing(e["ema21"])  # 40 >= 21 (SHORT, still used)


def test_ema21_rising(table: pd.DataFrame) -> None:
    # A: EMA21 20.18 today vs 20.00 five sessions ago
    assert bool(row(table, "AAA")["ema21_rising"]) is True
    # D falls today: EMA21 today < 5 sessions ago
    assert bool(row(table, "DDD")["ema21_rising"]) is False


# ---------------------------------------------------------------- universe


def test_universe_membership(table: pd.DataFrame) -> None:
    members = set(table.loc[table["in_universe"].astype(bool), "key"])
    assert members == {"AAA", "BBB", "CCC", "DDD", "EEE"}


def test_non_member_reasons(table: pd.DataFrame) -> None:
    assert tuple(row(table, "NNN")["universe_reasons"]) == ("price",)
    qqq = tuple(row(table, "QQQ")["universe_reasons"])
    assert "type" in qqq
    assert tuple(row(table, "AAA")["universe_reasons"]) == ()


def test_short_adv_history_excluded() -> None:
    # 20 bars = 19 prior sessions: no ADV$ -> reason adv_dollars (T1 trader decision)
    young = frame("YNG", [30.0] * 20, [5_000_000.0] * 20)
    t = build_features(pd.concat([HISTORY, young]), AS_OF, {**REFERENCE, "YNG": ref()}, CFG)
    y = row(t, "YNG")
    assert missing(y["adv_dollars"])
    assert "adv_dollars" in tuple(y["universe_reasons"])
    assert not bool(y["in_universe"])


def test_market_cap_is_decimal_and_cap_tag(table: pd.DataFrame) -> None:
    a = row(table, "AAA")
    assert a["market_cap"] == Decimal("5000000000")
    assert isinstance(a["market_cap"], Decimal)
    assert a["cap_tag"] == "MID"
    assert row(table, "CCC")["cap_tag"] == "LARGE"
    assert row(table, "DDD")["cap_tag"] == "SMALL"
    assert missing(row(table, "QQQ")["cap_tag"])
    assert missing(row(table, "QQQ")["market_cap"])


def test_market_cap_drives_universe() -> None:
    reference = {**REFERENCE, "AAA": ref(cap="299999999.99")}
    t = build_features(HISTORY, AS_OF, reference, CFG)
    assert tuple(row(t, "AAA")["universe_reasons"]) == ("market_cap",)


# ---------------------------------------------------------------- RS among members


def test_rs_score_short_history_reweighted(table: pd.DataFrame) -> None:
    # 64 bars: only r63 available, weight renormalized to 1
    assert row(table, "AAA")["rs_score"] == pytest.approx(10.0)
    assert row(table, "BBB")["rs_score"] == pytest.approx(20.0)
    assert row(table, "CCC")["rs_score"] == pytest.approx(50.0)


def test_rs_none_under_63_returns(table: pd.DataFrame) -> None:
    d = row(table, "DDD")
    assert missing(d["rs_score"])
    assert missing(d["rs_rank"])


def test_rs_rank_among_members_only(table: pd.DataFrame) -> None:
    # scored members: A 10, B 20, C 50 -> 1, 50, 99. N (+100%) is not a member.
    assert row(table, "AAA")["rs_rank"] == 1
    assert row(table, "BBB")["rs_rank"] == 50
    assert row(table, "CCC")["rs_rank"] == 99
    assert missing(row(table, "NNN")["rs_rank"])
    assert missing(row(table, "QQQ")["rs_rank"])


def test_leader_members_only(table: pd.DataFrame) -> None:
    # 21-session returns among members with 22 bars: A 10, B 20, C 50, D -5, E 25.
    # C is best on 1M (pct 99) and 3M (only A, B, C have r63: 99). No member has r126.
    assert row(table, "CCC")["leader"] == "LEADER 1M·3M"
    assert missing(row(table, "NNN")["leader"])  # non-member, though best on 1M and 3M
    assert missing(row(table, "AAA")["leader"])


# ---------------------------------------------------------------- sectors


def test_sector_and_thirds(table: pd.DataFrame) -> None:
    assert row(table, "AAA")["sector"] == "Technology"
    assert row(table, "CCC")["sector"] == "Industrials"
    assert missing(row(table, "QQQ")["sector"])
    # medians over scored members: Industrials 50 (C), Technology 15 (A 10, B 20).
    # Health Care (D, no score) and Utilities (E, no score) have no median. N (Utilities,
    # score 100) is not a member: counting it would make Utilities top (3 sectors).
    # 2 sectors: ceil(2/3) = 1 top, 0 bottom -> Industrials top, Technology middle
    assert row(table, "CCC")["sector_third"] == "top"
    assert row(table, "AAA")["sector_third"] == "middle"
    assert row(table, "BBB")["sector_third"] == "middle"
    assert missing(row(table, "DDD")["sector_third"])
    assert missing(row(table, "EEE")["sector_third"])


# ---------------------------------------------------------------- no look-ahead


def test_later_rows_change_nothing() -> None:
    later_day = AS_OF + timedelta(days=3)  # Monday after
    later = pd.concat(
        [
            frame(k, [999.0] * 3, [1.0] * 3, as_of=later_day).iloc[-1:]
            for k in ["AAA", "BBB", "CCC", "DDD", "NNN", "EEE", "QQQ"]
        ],
        ignore_index=True,
    )
    base = build_features(HISTORY, AS_OF, REFERENCE, CFG)
    with_future = build_features(
        pd.concat([HISTORY, later], ignore_index=True), AS_OF, REFERENCE, CFG
    )
    pd.testing.assert_frame_equal(
        base.sort_values("key").reset_index(drop=True),
        with_future.sort_values("key").reset_index(drop=True),
    )


def test_as_of_earlier_day_uses_only_rows_up_to_it() -> None:
    prev = sessions_ending(AS_OF, 2)[0]
    t = build_features(HISTORY, prev, REFERENCE, CFG)
    a = row(t, "AAA")
    assert a["date"] == prev
    assert a["close"] == pytest.approx(20.0)
    assert a["bars"] == 63


# ---------------------------------------------------------------- market row


def test_market_row(table: pd.DataFrame) -> None:
    m = build_market_row(table, HISTORY, AS_OF, Decimal("14.99"), CFG)
    assert set(m) >= {
        "date",
        "breadth50",
        "level",
        "multiplier",
        "index_trend",
        "uptrend",
        "breadth_flag",
        "sector_thirds",
    }
    assert m["date"] == AS_OF
    # members with >= 50 sessions: A, B, C (above EMA50), D (below). E (40) and N, QQQ
    # (non-members) are excluded -> 3/4 = 75%
    assert m["breadth50"] == pytest.approx(75.0)
    assert m["level"] == "FULL"
    assert m["multiplier"] == Decimal("1.0")
    assert m["index_trend"] == "UP"
    assert m["uptrend"] == Decimal("14.99")
    assert m["breadth_flag"] == "BREADTH DISAGREE"
    assert m["sector_thirds"] == {"Industrials": "top", "Technology": "middle"}


def test_market_row_uptrend_na(table: pd.DataFrame) -> None:
    m = build_market_row(table, HISTORY, AS_OF, None, CFG)
    assert m["uptrend"] is None
    assert m["breadth_flag"] == "uptrend n/a"


def test_market_row_half_at_exactly_50() -> None:
    # members with >= 50 sessions: A (above), D (below) -> 50% exactly -> HALF
    hist = pd.concat([A, D, E, QQQ], ignore_index=True)
    t = build_features(hist, AS_OF, REFERENCE, CFG)
    m = build_market_row(t, hist, AS_OF, Decimal("20"), CFG)
    assert m["breadth50"] == pytest.approx(50.0)
    assert m["level"] == "HALF"
    assert m["multiplier"] == Decimal("0.5")
    assert m["breadth_flag"] is None


def test_market_row_index_down_and_missing() -> None:
    falling = frame("QQQ", [200.0 - i for i in range(80)], [50_000_000.0] * 80)
    hist = pd.concat([A, B, C, D, falling], ignore_index=True)
    t = build_features(hist, AS_OF, REFERENCE, CFG)
    assert build_market_row(t, hist, AS_OF, None, CFG)["index_trend"] == "DOWN"
    no_qqq = pd.concat([A, B, C, D], ignore_index=True)
    t2 = build_features(no_qqq, AS_OF, REFERENCE, CFG)
    assert build_market_row(t2, no_qqq, AS_OF, None, CFG)["index_trend"] == "DOWN"


def test_market_row_index_trend_no_look_ahead() -> None:
    # QQQ rows after as_of crash; the trend on as_of must still be UP
    crash = frame("QQQ", [1.0] * 10, [1.0] * 10, as_of=AS_OF + timedelta(days=14)).iloc[-8:]
    hist = pd.concat([HISTORY, crash], ignore_index=True)
    t = build_features(hist, AS_OF, REFERENCE, CFG)
    assert build_market_row(t, hist, AS_OF, None, CFG)["index_trend"] == "UP"
