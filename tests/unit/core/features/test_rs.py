"""scanner/core/features/rs.py: RS score, IBD-style percentile, LEADER (SPEC §5).

Trader decisions (PROGRESS.md 2026-10-07 · T2):
- pct = 1 + floor(98 x (r - 1)/(n - 1)), r = ascending rank (1 = weakest), ties share the
  LOWEST rank among them; n = 1 -> 99.
- rN = close_t / close_(t-N) - 1 needs N + 1 bars; "sessions of history" = bars - 1.
  < 63 -> no RS; 63-251 -> available terms reweighted to sum 1; >= 252 -> full RS.
"""

from __future__ import annotations

import pytest

from scanner.app.config import load_config
from scanner.core.features.rs import leader_tags, percentile_ranks, rs_score

CFG = load_config()
WEIGHTS = {int(k): float(v) for k, v in CFG["features"]["rs_weights"].items()}
MIN_RETURNS = int(CFG["features"]["rs_min_history_sessions"])
LABELS = {int(k): str(v) for k, v in CFG["features"]["leader_windows"].items()}
LEADER_MIN = int(CFG["features"]["leader_pct_rank"])


def test_config_values_match_spec() -> None:
    assert WEIGHTS == {63: 0.4, 126: 0.2, 189: 0.2, 252: 0.2}
    assert MIN_RETURNS == 63
    assert LABELS == {21: "1M", 63: "3M", 126: "6M"}
    assert LEADER_MIN == 98


def series_with_returns() -> list[float]:
    """253 closes; today = 200. r63 = 30%, r126 = 50%, r189 = 40%, r252 = 100%.

    close[-64] = 200/1.3, close[-127] = 200/1.5, close[-190] = 200/1.4, close[-253] = 100.
    Every other close is 1.0 (irrelevant to the score).
    """
    closes = [1.0] * 253
    closes[-1] = 200.0
    closes[-64] = 200.0 / 1.3
    closes[-127] = 200.0 / 1.5
    closes[-190] = 200.0 / 1.4
    closes[-253] = 100.0
    return closes


# ---------------------------------------------------------------- RS score


def test_rs_score_full_history_hand_computed() -> None:
    # 0.4x30 + 0.2x50 + 0.2x40 + 0.2x100 = 12 + 10 + 8 + 20 = 50
    assert rs_score(series_with_returns(), WEIGHTS, MIN_RETURNS) == pytest.approx(50.0)


def test_rs_score_252_returns_is_full() -> None:
    # 253 bars = 252 returns: r252 available
    closes = series_with_returns()
    assert len(closes) == 253
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(50.0)


def test_rs_score_251_returns_drops_r252_and_reweights() -> None:
    # 252 bars: r63, r126, r189 available; (12 + 10 + 8) / 0.8 = 37.5
    closes = series_with_returns()[1:]
    assert len(closes) == 252
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(37.5)


def test_rs_score_190_bars_has_r189() -> None:
    # 190 bars: r189 needs exactly 190 -> available; (12 + 10 + 8) / 0.8 = 37.5
    closes = series_with_returns()[-190:]
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(37.5)


def test_rs_score_189_bars_only_r63_r126() -> None:
    # 189 bars: (0.4x30 + 0.2x50) / 0.6 = 22 / 0.6 = 36.6667
    closes = series_with_returns()[-189:]
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(22.0 / 0.6)


def test_rs_score_127_bars_has_r126() -> None:
    closes = series_with_returns()[-127:]
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(22.0 / 0.6)


def test_rs_score_126_bars_only_r63() -> None:
    # 126 bars: r126 needs 127 -> only r63, reweighted to 1 -> 30
    closes = series_with_returns()[-126:]
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(30.0)


def test_rs_score_exactly_63_returns_is_computed() -> None:
    # 64 bars = 63 returns -> r63 only = 30
    closes = series_with_returns()[-64:]
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(30.0)


def test_rs_score_62_returns_is_none() -> None:
    # 63 bars = 62 returns < 63 -> no RS
    closes = series_with_returns()[-63:]
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) is None


def test_rs_score_empty_and_single_bar_none() -> None:
    assert rs_score([], WEIGHTS, MIN_RETURNS) is None
    assert rs_score([10.0], WEIGHTS, MIN_RETURNS) is None


def test_rs_score_negative_returns() -> None:
    # 64 bars, close falls 100 -> 80: r63 = -20
    closes = [100.0] + [90.0] * 62 + [80.0]
    assert rs_score(closes, WEIGHTS, MIN_RETURNS) == pytest.approx(-20.0)


def test_rs_score_uses_given_weights() -> None:
    closes = series_with_returns()
    w = {63: 1.0, 126: 0.0, 189: 0.0, 252: 0.0}
    assert rs_score(closes, w, MIN_RETURNS) == pytest.approx(30.0)


# ---------------------------------------------------------------- percentile ranks


def test_percentile_empty() -> None:
    assert percentile_ranks({}) == {}


def test_percentile_single_is_99() -> None:
    assert percentile_ranks({"A": 5.0}) == {"A": 99}


def test_percentile_two() -> None:
    assert percentile_ranks({"A": 1.0, "B": 2.0}) == {"A": 1, "B": 99}


def test_percentile_three() -> None:
    # r=2: 1 + floor(98 x 1/2) = 50
    assert percentile_ranks({"C": 3.0, "A": 1.0, "B": 2.0}) == {"A": 1, "B": 50, "C": 99}


def test_percentile_ties_share_lowest_rank() -> None:
    # sorted: A=1, B=1 (rank 1), C=2 (rank 3), D=3 (rank 4); n = 4
    # C: 1 + floor(98 x 2/3) = 1 + 65 = 66; D: 99
    assert percentile_ranks({"A": 1.0, "B": 1.0, "C": 2.0, "D": 3.0}) == {
        "A": 1,
        "B": 1,
        "C": 66,
        "D": 99,
    }


def test_percentile_tied_top_shares_lower_rank() -> None:
    # A=1 rank1, B=C=5 rank 2 -> 1 + floor(98 x 1/2) = 50 (neither gets 99)
    assert percentile_ranks({"A": 1.0, "B": 5.0, "C": 5.0}) == {"A": 1, "B": 50, "C": 50}


def test_percentile_all_tied() -> None:
    assert percentile_ranks({"A": 2.0, "B": 2.0, "C": 2.0}) == {"A": 1, "B": 1, "C": 1}


def test_percentile_n101() -> None:
    scores = {f"T{i:03d}": float(i) for i in range(101)}
    pct = percentile_ranks(scores)
    # rank r = i + 1; pct = 1 + floor(98 x i / 100)
    assert pct["T000"] == 1
    assert pct["T001"] == 1  # 1 + floor(0.98) = 1
    assert pct["T002"] == 2  # 1 + floor(1.96)
    assert pct["T050"] == 50  # 1 + floor(49.0)
    assert pct["T098"] == 97  # 1 + floor(96.04)
    assert pct["T099"] == 98  # 1 + floor(97.02)
    assert pct["T100"] == 99


def test_percentile_n78_matches_fixture_derivation() -> None:
    # 78 members; the member with 72 strictly lower scores has rank 73:
    # 1 + floor(98 x 72 / 77) = 1 + floor(91.636) = 92
    scores = {f"T{i:02d}": float(i) for i in range(78)}
    assert percentile_ranks(scores)["T72"] == 92


# ---------------------------------------------------------------- LEADER


def leader_universe() -> dict[int, dict[str, float]]:
    """101 tickers. 1M return = i, 3M return = 100 - i, 6M return = i.

    pct 99 for the best, 98 for second best, 97 for third (see test_percentile_n101).
    """
    names = [f"T{i:03d}" for i in range(101)]
    return {
        21: {n: float(i) for i, n in enumerate(names)},
        63: {n: float(100 - i) for i, n in enumerate(names)},
        126: {n: float(i) for i, n in enumerate(names)},
    }


def test_leader_tags_lists_windows_in_ascending_order() -> None:
    tags = leader_tags(leader_universe(), LABELS, LEADER_MIN)
    assert tags["T100"] == "LEADER 1M·6M"
    assert tags["T099"] == "LEADER 1M·6M"  # pct exactly 98 qualifies
    assert tags["T000"] == "LEADER 3M"
    assert tags["T001"] == "LEADER 3M"  # pct 98 on 3M


def test_leader_pct_97_does_not_qualify() -> None:
    tags = leader_tags(leader_universe(), LABELS, LEADER_MIN)
    assert "T098" not in tags  # 97 on 1M and 6M
    assert "T002" not in tags  # 97 on 3M


def test_leader_non_qualifying_absent() -> None:
    tags = leader_tags(leader_universe(), LABELS, LEADER_MIN)
    assert set(tags) == {"T000", "T001", "T099", "T100"}


def test_leader_label_order_independent_of_mapping_order() -> None:
    labels = {126: "6M", 21: "1M", 63: "3M"}
    rets = dict(reversed(list(leader_universe().items())))
    tags = leader_tags(rets, labels, LEADER_MIN)
    assert tags["T100"] == "LEADER 1M·6M"


def test_leader_all_three_windows() -> None:
    rets = {w: {"A": 10.0, "B": 1.0, "C": 0.0} for w in (21, 63, 126)}
    assert leader_tags(rets, LABELS, LEADER_MIN) == {"A": "LEADER 1M·3M·6M"}


def test_leader_threshold_parameter_is_used() -> None:
    rets = {21: {"A": 0.0, "B": 1.0, "C": 2.0}}  # pct 1, 50, 99
    assert leader_tags(rets, LABELS, 50) == {"B": "LEADER 1M", "C": "LEADER 1M"}
    assert leader_tags(rets, LABELS, 51) == {"C": "LEADER 1M"}


def test_leader_ticker_missing_from_a_window() -> None:
    # "S" has no 6M return (short history); it can still lead on 1M
    rets = {
        21: {"A": 0.0, "B": 1.0, "S": 9.0},
        126: {"A": 0.0, "B": 1.0},
    }
    assert leader_tags(rets, LABELS, LEADER_MIN) == {"S": "LEADER 1M", "B": "LEADER 6M"}


def test_leader_empty() -> None:
    assert leader_tags({}, LABELS, LEADER_MIN) == {}
