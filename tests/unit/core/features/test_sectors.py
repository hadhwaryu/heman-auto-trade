"""scanner/core/features/sectors.py: SIC -> sector, sector RS thirds, cap tag (SPEC §5).

Trader decisions (PROGRESS.md 2026-10-07 · T2): sector from `features.sic_sectors`
(inclusive SIC ranges, first match wins); thirds: top = best ceil(n/3), bottom = worst
floor(n/3), middle = the rest; ties broken by sector name ascending.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from scanner.app.config import load_config
from scanner.core.features.sectors import cap_tag, sector_for_sic, sector_medians, sector_thirds

CFG = load_config()
TABLE = CFG["features"]["sic_sectors"]
SMALL_MAX = Decimal(str(CFG["features"]["cap_small_max"]))
LARGE_MIN = Decimal(str(CFG["features"]["cap_large_min"]))
UNIVERSE_JSON = (
    Path(__file__).resolve().parents[4] / "tests" / "fixtures" / "synthetic" / "universe.json"
)


# ---------------------------------------------------------------- SIC -> sector


def fixture_pairs() -> list[tuple[str, str]]:
    rows = json.loads(UNIVERSE_JSON.read_text())
    return sorted({(r["sic"], r["sector"]) for r in rows if r["sic"] is not None})


@pytest.mark.parametrize(("sic", "sector"), fixture_pairs())
def test_every_fixture_sic_maps_to_fixture_sector(sic: str, sector: str) -> None:
    assert sector_for_sic(sic, TABLE) == sector


@pytest.mark.parametrize(
    ("sic", "sector"),
    [
        (7370, "Communication Services"),  # specific row before 7371-7379
        (7371, "Technology"),
        (7369, "Industrials"),  # 7300-7369 business services
        (6798, "Real Estate"),  # REITs row comes before 6000-6799
        (6799, "Financials"),
        (6000, "Financials"),
        (6553, "Real Estate"),
        (6554, "Financials"),
        (2836, "Health Care"),
        (2837, "Materials"),  # falls to 2800-2899 chemicals
        (2830, "Health Care"),
        (2829, "Materials"),
        (3599, "Industrials"),
        (3600, "Technology"),
        (3699, "Technology"),
        (3700, "Industrials"),
        (3710, "Consumer Discretionary"),  # autos row comes before 3700-3799
        (3716, "Consumer Discretionary"),
        (3717, "Industrials"),
        (4911, "Utilities"),
        (5912, "Consumer Staples"),  # drug stores before 5200-5999 retail
        (5913, "Consumer Discretionary"),
    ],
)
def test_sector_boundaries_and_first_match_wins(sic: int, sector: str) -> None:
    assert sector_for_sic(sic, TABLE) == sector


def test_sector_accepts_str_and_int() -> None:
    assert sector_for_sic("7372", TABLE) == sector_for_sic(7372, TABLE) == "Technology"


def test_sector_none_when_sic_none() -> None:
    assert sector_for_sic(None, TABLE) is None


@pytest.mark.parametrize("sic", ["", "abc", "73x2"])
def test_sector_none_when_sic_unparsable(sic: str) -> None:
    assert sector_for_sic(sic, TABLE) is None


@pytest.mark.parametrize("sic", [100, 9999, 9100, 8800])
def test_sector_none_when_no_row_matches(sic: int) -> None:
    assert sector_for_sic(sic, TABLE) is None


def test_sector_first_matching_row_wins_on_custom_table() -> None:
    table = [
        {"from": 10, "to": 10, "sector": "Special"},
        {"from": 1, "to": 20, "sector": "Broad"},
    ]
    assert sector_for_sic(10, table) == "Special"
    assert sector_for_sic(9, table) == "Broad"
    assert sector_for_sic(1, table) == "Broad"  # inclusive lower bound
    assert sector_for_sic(20, table) == "Broad"  # inclusive upper bound
    assert sector_for_sic(21, table) is None


# ---------------------------------------------------------------- sector medians


def test_sector_medians_even_count_is_mean_of_middle_two() -> None:
    scores = {"A": 1.0, "B": 3.0, "C": 10.0, "D": 2.0}
    sectors = {"A": "X", "B": "X", "C": "Y", "D": None, "E": "Z"}
    # X: median(1, 3) = 2.0; Y: 10.0; D has no sector; E has no score -> Z absent
    assert sector_medians(scores, sectors) == {"X": pytest.approx(2.0), "Y": pytest.approx(10.0)}


def test_sector_medians_odd_count() -> None:
    scores = {"A": 1.0, "B": 100.0, "C": 5.0}
    sectors = {"A": "X", "B": "X", "C": "X"}
    assert sector_medians(scores, sectors) == {"X": pytest.approx(5.0)}


def test_sector_medians_ignores_ticker_missing_from_sector_map() -> None:
    assert sector_medians({"A": 1.0, "Q": 50.0}, {"A": "X"}) == {"X": pytest.approx(1.0)}


def test_sector_medians_empty() -> None:
    assert sector_medians({}, {}) == {}


# ---------------------------------------------------------------- sector thirds


def test_thirds_eleven_sectors_4_4_3() -> None:
    medians = {f"S{i:02d}": float(100 - i) for i in range(1, 12)}  # S01 best ... S11 worst
    thirds = sector_thirds(medians)
    assert [thirds[f"S{i:02d}"] for i in range(1, 12)] == (
        ["top"] * 4 + ["middle"] * 4 + ["bottom"] * 3
    )


def test_thirds_three_sectors_1_1_1() -> None:
    assert sector_thirds({"A": 3.0, "B": 2.0, "C": 1.0}) == {
        "A": "top",
        "B": "middle",
        "C": "bottom",
    }


def test_thirds_one_sector_is_top() -> None:
    assert sector_thirds({"A": -5.0}) == {"A": "top"}


def test_thirds_two_sectors_top_middle() -> None:
    # ceil(2/3) = 1 top, floor(2/3) = 0 bottom
    assert sector_thirds({"A": 1.0, "B": 2.0}) == {"B": "top", "A": "middle"}


@pytest.mark.parametrize(
    ("n", "top", "middle", "bottom"),
    [(4, 2, 1, 1), (5, 2, 2, 1), (6, 2, 2, 2), (7, 3, 2, 2), (10, 4, 3, 3), (12, 4, 4, 4)],
)
def test_thirds_counts(n: int, top: int, middle: int, bottom: int) -> None:
    thirds = sector_thirds({f"S{i:02d}": float(-i) for i in range(n)})
    values = list(thirds.values())
    assert (values.count("top"), values.count("middle"), values.count("bottom")) == (
        top,
        middle,
        bottom,
    )


def test_thirds_rank_by_median_descending() -> None:
    thirds = sector_thirds({"Low": -10.0, "High": 40.0, "Mid": 5.0})
    assert thirds == {"High": "top", "Mid": "middle", "Low": "bottom"}


def test_thirds_ties_broken_by_name_ascending() -> None:
    assert sector_thirds({"Beta": 5.0, "Alpha": 5.0, "Gamma": 1.0}) == {
        "Alpha": "top",
        "Beta": "middle",
        "Gamma": "bottom",
    }


def test_thirds_empty() -> None:
    assert sector_thirds({}) == {}


# ---------------------------------------------------------------- cap tag


@pytest.mark.parametrize(
    ("cap", "tag"),
    [
        ("1999999999", "SMALL"),
        ("2000000000", "MID"),  # exactly $2B is MID
        ("2000000001", "MID"),
        ("9999999999", "MID"),
        ("10000000000", "MID"),  # exactly $10B is MID
        ("10000000001", "LARGE"),
        ("300000000", "SMALL"),
        ("450000000000", "LARGE"),
        ("1999999999.99", "SMALL"),
        ("10000000000.01", "LARGE"),
    ],
)
def test_cap_tag_boundaries(cap: str, tag: str) -> None:
    assert cap_tag(Decimal(cap), SMALL_MAX, LARGE_MIN) == tag


def test_cap_tag_none() -> None:
    assert cap_tag(None, SMALL_MAX, LARGE_MIN) is None


def test_cap_config_values() -> None:
    assert Decimal("2000000000") == SMALL_MAX
    assert Decimal("10000000000") == LARGE_MIN
