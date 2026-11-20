"""T2 review fixes: contraction/dry-up window columns and the RS config consistency check."""

from __future__ import annotations

import copy

import pytest

from scanner.app.config import load_config
from scanner.app.features_table import build_features
from tests.unit.app.test_features_table import AS_OF, HISTORY, RANGE, REFERENCE, row

CFG = load_config()


def test_window_columns() -> None:
    a = row(build_features(HISTORY, AS_OF, REFERENCE, CFG), "AAA")
    # every bar's Range% is RANGE, so both contraction windows equal it
    assert a["mean_range_short"] == pytest.approx(RANGE)
    assert a["mean_range_long"] == pytest.approx(RANGE)
    # volumes: 2M x 63 then 9M today -> 5-bar mean (4 x 2M + 9M)/5 = 3.4M; 50-bar 2.14M
    assert a["mean_volume_short"] == pytest.approx(3_400_000.0)
    assert a["mean_volume_long"] == pytest.approx((49 * 2_000_000.0 + 9_000_000.0) / 50)


def test_rs_rank_range_from_config() -> None:
    cfg = copy.deepcopy(CFG)
    cfg["features"]["rs_rank_min"], cfg["features"]["rs_rank_max"] = 0, 100
    t = build_features(HISTORY, AS_OF, REFERENCE, cfg)
    # scored members A, B, C -> 0, 50, 100 on a 0-100 scale
    assert [row(t, k)["rs_rank"] for k in ("AAA", "BBB", "CCC")] == [0, 50, 100]


def test_inconsistent_rs_config_is_rejected() -> None:
    cfg = copy.deepcopy(CFG)
    cfg["features"]["rs_full_history_sessions"] = 200
    with pytest.raises(ValueError, match="rs_full_history_sessions"):
        build_features(HISTORY, AS_OF, REFERENCE, cfg)
