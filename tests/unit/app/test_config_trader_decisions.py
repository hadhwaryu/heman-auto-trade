"""config.yaml: settings from the trader's 2026-10-07 answers to the T0 open questions."""

from __future__ import annotations

from decimal import Decimal

import pytest

from scanner.app.config import load_config


def _scoring() -> dict:
    return load_config()["scoring"]


def test_surprise_buckets_are_the_agreed_eps_thresholds() -> None:
    # <= 0% -> 1, (0, 10] -> 2, (10, 25] -> 3, (25, 50] -> 4, > 50% -> 5
    assert _scoring()["ep_surprise_score_buckets"] == [
        {"max_pct": 0, "score": 1},
        {"max_pct": 10, "score": 2},
        {"max_pct": 25, "score": 3},
        {"max_pct": 50, "score": 4},
    ]
    assert _scoring()["ep_surprise_score_above"] == 5


def test_surprise_buckets_are_ordered_and_cover_1_to_5() -> None:
    buckets = _scoring()["ep_surprise_score_buckets"]
    bounds = [b["max_pct"] for b in buckets]
    assert bounds == sorted(bounds)
    scores = [b["score"] for b in buckets] + [_scoring()["ep_surprise_score_above"]]
    assert scores == [1, 2, 3, 4, 5]


def test_default_scores_for_news_and_missing_estimate() -> None:
    assert _scoring()["ep_surprise_score_news"] == 3
    assert _scoring()["ep_surprise_score_no_estimate"] == 3


def test_max_catalyst_points_reachable() -> None:
    # §9: 4 x surprise_score (max 5) + 5 guidance + 5 BIG GROWTH = 30 = catalyst max.
    s = _scoring()
    top = s["ep_surprise_points_per_unit"] * s["ep_surprise_score_above"]
    assert top + s["ep_guidance_raised_points"] + s["ep_big_growth_points"] == 30
    assert s["catalyst_max_points"] == 30


def _bucket(pct: Decimal) -> int:
    """Reference lookup written from the decision text (max_pct inclusive)."""
    for b in _scoring()["ep_surprise_score_buckets"]:
        if pct <= Decimal(str(b["max_pct"])):
            return int(b["score"])
    return int(_scoring()["ep_surprise_score_above"])


@pytest.mark.parametrize(
    ("pct", "score"),
    [
        ("-5", 1), ("0", 1), ("0.01", 2), ("10", 2), ("10.01", 3), ("25", 3),
        ("25.01", 4), ("50", 4), ("50.01", 5), ("400", 5),
    ],
)  # fmt: skip
def test_bucket_boundaries(pct: str, score: int) -> None:
    assert _bucket(Decimal(pct)) == score
