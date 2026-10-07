"""config.yaml: one key per setting, and the §27 / §8.3 thresholds (review fixes)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from scanner.app.config import load_config


def _leaf_keys(node: Any, prefix: str = "") -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaf_keys(value, f"{prefix}.{key}" if prefix else str(key))
    else:
        yield prefix


def test_week52_window_is_shared_in_features() -> None:
    cfg = load_config()
    # §8.2 rule 3 and §8.3 rules 2-3 both use the 52-week high/low: one shared key.
    assert cfg["features"]["week52_sessions"] == 252
    assert "week52_sessions" not in cfg["breakout"]["lbo"]
    assert "week52_sessions" not in cfg["breakout"]["vcp"]


def test_leaders_export_threshold_spec_27() -> None:
    # §27: weekly export LEADERS section, "LEADERS with RS >= 90".
    assert load_config()["weekly_export"]["leaders_min_rs_rank"] == 90


def test_news_line_window_has_a_single_key() -> None:
    cfg = load_config()
    # §9 news line: last 7 days. Exactly one key holds it.
    assert cfg["scoring"]["news_lookback_days"] == 7
    keys = [k for k in _leaf_keys(cfg) if k.endswith("news_line_lookback_days")]
    assert keys == []
