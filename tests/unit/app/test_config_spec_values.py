"""scanner/config.yaml holds every SPEC-named threshold with the SPEC value (TASKS T0).

Values are taken from the SPEC text, not from config.yaml. Percent convention: `*_pct` keys
hold percents (8 means 8%). Money is a YAML string so it parses exactly as Decimal.
These tests read the YAML directly so they check the file independently of the loader.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

CONFIG_PATH = Path(__file__).resolve().parents[3] / "scanner" / "config.yaml"


@pytest.fixture(scope="module")
def cfg() -> dict[str, Any]:
    data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _get(cfg: dict[str, Any], dotted: str) -> Any:
    node: Any = cfg
    for part in dotted.split("."):
        assert isinstance(node, dict), f"{dotted}: {part!r} parent is not a mapping"
        assert part in node, f"config.yaml lacks {dotted}"
        node = node[part]
    return node


def _num(value: Any) -> Decimal:
    assert not isinstance(value, bool), "expected a number, got a bool"
    assert isinstance(value, int | float | str), f"expected a number, got {value!r}"
    return Decimal(str(value))


# ------------------------------------------------------------------ SPEC-named keys (explicit)

# (dotted key, SPEC value, SPEC section)
SPEC_NAMED_SCALARS: list[tuple[str, str, str]] = [
    ("universe.min_price", "10", "§4 prior close >= $10"),
    ("universe.min_adv_dollars", "20000000", "§4 ADV$ >= $20M"),
    ("universe.min_market_cap", "300000000", "§4 market cap >= $300M"),
    ("market.breadth_full", "50", "§5 breadth_full 50%"),
    ("market.breadth_half", "30", "§5 breadth_half 30%"),
    ("market.uptrend_low", "15", "§5 uptrend_low 15%"),
    ("market.uptrend_high", "35", "§5 uptrend_high 35%"),
    ("breakout.brk.max_ext_adr", "2", "§8.1 rule 10: 2 x ADR%"),
    ("breakout.brk.earnings_soon_sessions", "10", "§8.1 EARNINGS SOON within 10 sessions"),
    ("allocation.max_positions_per_sector", "2", "§10.4"),
    ("allocation.max_open_risk_pct", "4", "§10.5 4%"),
    ("allocation.sleeve_min", "0.15", "§10.6"),
    ("allocation.sleeve_max", "0.50", "§10.6"),
    ("allocation.max_new_entries", "2", "§10.7"),
    ("allocation.max_tickets_shown", "4", "§10.7"),
    ("risk.limit_adr_mult", "0.5", "§11.1 default 0.5"),
    ("execution.renew_max_sessions", "3", "§12.5"),
    ("positions.trail_adr_split", "6", "§13 EMA9 if ADR% >= 6"),
    ("journal.slippage_bps", "10", "§18.1 default 10"),
]


@pytest.mark.parametrize(("key", "value", "where"), SPEC_NAMED_SCALARS)
def test_spec_named_threshold(cfg: dict[str, Any], key: str, value: str, where: str) -> None:
    assert _num(_get(cfg, key)) == Decimal(value), where


def test_ema_periods_exact(cfg: dict[str, Any]) -> None:
    # §5: EMAs only, periods 9, 21, 50, 150, 200 (config `ema_periods`)
    assert _get(cfg, "features.ema_periods") == [9, 21, 50, 150, 200]


def test_sleeve_borrow_is_false(cfg: dict[str, Any]) -> None:
    # §10.6: no borrowing in v1 (`sleeve_borrow: false`)
    assert _get(cfg, "allocation.sleeve_borrow") is False


def test_notify_fills_default_true(cfg: dict[str, Any]) -> None:
    # §16.2: notify_fills: true by default
    assert _get(cfg, "telegram.notify_fills") is True


def test_account_size_present_and_decimal(cfg: dict[str, Any]) -> None:
    # §26: account_size = paper starting equity (trader sets it); must be positive money.
    value = _get(cfg, "account.account_size")
    assert isinstance(value, str)
    assert Decimal(value) > 0


def test_strategies_block_equals_spec_6_2(cfg: dict[str, Any]) -> None:
    assert cfg["strategies"] == {
        "catalyst.ep2": {"state": "PAPER"},
        "catalyst.dep": {"state": "PAPER"},
        "breakout.brk": {"state": "PAPER"},
        "breakout.vcp": {"state": "SHADOW"},
        "breakout.lbo": {"state": "SHADOW"},
    }


# ------------------------------------------------------------------ money as strings

MONEY_KEYS = [
    "universe.min_price",
    "universe.min_adv_dollars",
    "universe.min_market_cap",
    "account.account_size",
    "allocation.max_open_risk_pct",
    "risk.base_risk_pct",
    "risk.min_risk_pct",
    "risk.position_cap_pct",
    "risk.exposure_cap_pct",
    "risk.brake_mtd_pnl_pct",
    "features.cap_small_max",
    "features.cap_large_min",
]


@pytest.mark.parametrize("key", MONEY_KEYS)
def test_money_values_are_yaml_strings_parsing_as_decimal(cfg: dict[str, Any], key: str) -> None:
    value = _get(cfg, key)
    assert isinstance(value, str), f"{key} must be a YAML string, got {type(value).__name__}"
    d = Decimal(value)
    assert d.is_finite()
    assert str(d) == value.strip()


# ------------------------------------------------------------------ other SPEC thresholds

# Every other numeric threshold in §3, §5, §7–§13, §16, §18–§19, looked up from the SPEC text.
OTHER_SPEC_THRESHOLDS: list[tuple[str, str, str]] = [
    # §5 definitions
    ("features.adv_sessions", "20", "§5 ADV prior 20 sessions"),
    ("features.adr_sessions", "20", "§5 ADR% over 20 sessions"),
    ("features.ema_valid_mult", "3", "§5 EMA valid after 3 x n"),
    ("features.rising_lookback_sessions", "5", "§5 Rising vs 5 sessions ago"),
    ("features.rs_full_history_sessions", "252", "§5 RS needs 252 sessions"),
    ("features.rs_min_history_sessions", "63", "§5 under 63: no RS rank"),
    ("features.rs_rank_min", "1", "§5 RS rank 1-99"),
    ("features.rs_rank_max", "99", "§5 RS rank 1-99"),
    ("features.leader_pct_rank", "98", "§5 LEADER >= 98"),
    ("features.breadth_min_history_sessions", "50", "§5 breadth50 >= 50 sessions"),
    ("features.breadth_ema_period", "50", "§5 close > EMA50"),
    ("features.cap_small_max", "2000000000", "§5 SMALL < $2B"),
    ("features.cap_large_min", "10000000000", "§5 LARGE > $10B"),
    ("features.index_trend_fast_ema", "9", "§5 QQQ EMA9"),
    ("features.index_trend_slow_ema", "21", "§5 QQQ EMA21"),
    ("market.level_multiplier.FULL", "1.0", "§5 FULL 1.0"),
    ("market.level_multiplier.HALF", "0.5", "§5 HALF 0.5"),
    ("market.level_multiplier.DEFENSIVE", "0.25", "§5 DEFENSIVE 0.25"),
    # §7.1 EP detection
    ("catalyst.ep.min_gap_pct", "8", "§7.1 gap >= 8%"),
    ("catalyst.ep.hold_close_vs_prev_mult", "1.05", "§7.1 close >= prev x 1.05"),
    ("catalyst.ep.hold_close_in_range_min", "0.5", "§7.1 (close-low)/(high-low) >= 0.5"),
    ("catalyst.ep.min_volume_shares", "9000000", "§7.1 >= 9M shares"),
    ("catalyst.ep.min_volume_adv_mult", "3", "§7.1 or >= 3 x ADV"),
    # §7.2 matching and tags
    ("catalyst.matching.earnings_amc_offset_sessions", "1", "§7.2 AMC on T-1"),
    ("catalyst.matching.fallback_8k_item", "2.02", "§7.2 Item 2.02"),
    ("catalyst.matching.news_lookback_hours", "18", "§7.2 headline in last 18h"),
    ("catalyst.matching.classifier_temperature", "0", "§2.1 temperature 0"),
    ("catalyst.tags.big_growth_eps_yoy_pct", "100", "§7.2 EPS YoY >= 100%"),
    ("catalyst.tags.big_growth_revenue_yoy_pct", "25", "§7.2 revenue YoY >= 25%"),
    ("catalyst.tags.neglected_min_signals", "2", "§7.2 >= 2 of 3"),
    ("catalyst.tags.neglected_return_sessions", "126", "§7.2 126-session return"),
    ("catalyst.tags.neglected_return_min_pct", "-30", "§7.2 between -30% ..."),
    ("catalyst.tags.neglected_return_max_pct", "20", "§7.2 ... and +20%"),
    ("catalyst.tags.neglected_volume_lookback_sessions", "60", "§7.2 prior 60"),
    ("catalyst.tags.neglected_volume_adv_mult", "2", "§7.2 volume > 2x ADV"),
    ("catalyst.tags.neglected_ema_fast", "50", "§7.2 EMA50"),
    ("catalyst.tags.neglected_ema_slow", "200", "§7.2 EMA200"),
    ("catalyst.tags.extended_return_sessions", "63", "§7.2 63-session return"),
    ("catalyst.tags.extended_return_pct", "50", "§7.2 > +50%"),
    # §7.3 EP2
    ("catalyst.ep2.wide_stop_pct", "10", "§7.3 WIDE STOP > 10%"),
    ("catalyst.ep2.valid_sessions", "1", "§7.3 next session only"),
    # §7.4 DEP
    ("catalyst.dep.track_sessions", "15", "§7.4 15 sessions"),
    ("catalyst.dep.min_sessions_since_day1", "3", "§7.4 >= 3 sessions"),
    ("catalyst.dep.max_base_depth_pct", "15", "§7.4 depth <= 15%"),
    ("catalyst.dep.contraction_sessions", "3", "§7.4 last 3 sessions"),
    ("catalyst.dep.contraction_mult", "0.7", "§7.4 < 0.7x"),
    # §8.1 BRK
    ("breakout.brk.move_lookback_sessions", "60", "§8.1.1 last 60 sessions"),
    ("breakout.brk.min_move_pct", "30", "§8.1.1 H/L-1 >= 30%"),
    ("breakout.brk.base_min_sessions", "5", "§8.1.2 5-30"),
    ("breakout.brk.base_max_sessions", "30", "§8.1.2 5-30"),
    ("breakout.brk.max_depth_pct", "20", "§8.1.3 <= 20%"),
    ("breakout.brk.contraction_short_sessions", "5", "§8.1.4 5 sessions"),
    ("breakout.brk.contraction_long_sessions", "20", "§8.1.4 over 20"),
    ("breakout.brk.contraction_mult", "0.7", "§8.1.4 < 0.7x"),
    ("breakout.brk.trend_rising_ema", "21", "§8.1.5 EMA21 rising"),
    ("breakout.brk.dryup_short_sessions", "5", "§8.1.6 5 sessions"),
    ("breakout.brk.dryup_long_sessions", "50", "§8.1.6 over 50"),
    ("breakout.brk.min_adr_pct", "4", "§8.1.7 ADR% >= 4"),
    ("breakout.brk.min_rs_rank", "70", "§8.1.8 RS >= 70"),
    ("breakout.brk.near_pivot_adr_mult", "1.5", "§8.1.9 1.5 x ADR%"),
    # §8.2 LBO
    ("breakout.lbo.base_min_sessions", "31", "§8.2.1 31-65"),
    ("breakout.lbo.base_max_sessions", "65", "§8.2.1 31-65"),
    ("breakout.lbo.high_lookback_sessions", "65", "§8.2.1 last 65 sessions"),
    ("breakout.lbo.max_depth_pct", "30", "§8.2.2 <= 30%"),
    ("breakout.lbo.near_52w_high_mult", "0.85", "§8.2.3 0.85 x 52w high"),
    ("breakout.lbo.prior_return_sessions", "126", "§8.2.4 126-session return"),
    ("breakout.lbo.min_prior_return_pct", "30", "§8.2.4 >= 30%"),
    # §8.3 VCP
    ("breakout.vcp.ema200_rising_lookback_sessions", "20", "§8.3.1 twenty sessions ago"),
    ("breakout.vcp.min_above_52w_low_mult", "1.30", "§8.3.2 1.30 x 52w low"),
    ("breakout.vcp.min_vs_52w_high_mult", "0.75", "§8.3.2 0.75 x 52w high"),
    ("breakout.vcp.min_rs_rank", "70", "§8.3.3 RS >= 70"),
    ("breakout.vcp.min_adr_pct", "3", "§8.3.3 ADR% >= 3"),
    ("breakout.vcp.base_min_sessions", "15", "§8.3 15-65"),
    ("breakout.vcp.base_max_sessions", "65", "§8.3 15-65"),
    ("breakout.vcp.zigzag_min_swing_pct", "3", "§8.3.4 max(3%, ...)"),
    ("breakout.vcp.zigzag_adr_mult", "1", "§8.3.4 1 x ADR%"),
    ("breakout.vcp.min_contractions", "2", "§8.3.5 2-4"),
    ("breakout.vcp.max_contractions", "4", "§8.3.5 2-4"),
    ("breakout.vcp.contraction_ratio_max", "0.75", "§8.3.5 <= 0.75x previous"),
    ("breakout.vcp.first_contraction_max_pct", "35", "§8.3.6 first <= 35%"),
    ("breakout.vcp.final_contraction_max_pct", "10", "§8.3.6 final <= 10%"),
    ("breakout.vcp.final_volume_mult", "0.6", "§8.3.7 < 0.6x"),
    ("breakout.vcp.final_volume_long_sessions", "50", "§8.3.7 50-session mean"),
    ("breakout.vcp.stop_cap_pct", "8", "§8.3 capped at 8% below pivot"),
    ("breakout.vcp.t2_low_lookback_sessions", "126", "§8.3 L in 126 sessions before H"),
    # §8.4 feeders
    ("feeders.forming.min_missing", "1", "§8.4 fails one ..."),
    ("feeders.forming.max_missing", "2", "§8.4 ... or two"),
    ("feeders.forming.max_shown", "5", "§8.4 Max 5"),
    ("feeders.forming.mover_lookback_sessions", "20", "§8.4 MOVERS in last 20 sessions"),
    ("feeders.movers.min_day_change_pct", "4", "§8.4 day change >= 4%"),
    ("feeders.movers.min_volume_adv_mult", "2", "§8.4 volume >= 2 x ADV"),
    ("feeders.movers.min_rs_rank", "70", "§8.4 RS >= 70"),
    ("feeders.movers.max_shown", "5", "§8.4 Max 5 in message"),
    # §9 checklist and confidence
    ("scoring.warn_margin_pct", "10", "§9 within 10% of threshold"),
    ("scoring.news_lookback_days", "7", "§9 news over last 7 days"),
    ("catalyst.matching.news_summary_max_words", "12", "§9 <= 12 words"),
    ("scoring.setup_max_points", "40", "§9 setup 0-40"),
    ("scoring.setup_pass_value", "1", "§9 pass = 1"),
    ("scoring.setup_warn_value", "0.5", "§9 warn = 0.5"),
    ("scoring.catalyst_max_points", "30", "§9 catalyst 0-30"),
    ("scoring.ep_surprise_points_per_unit", "4", "§9 4 x surprise_score"),
    ("scoring.ep_guidance_raised_points", "5", "§9 +5 guidance raised"),
    ("scoring.ep_big_growth_points", "5", "§9 +5 BIG GROWTH"),
    ("scoring.breakout_news_points.positive", "20", "§9 positive 20"),
    ("scoring.breakout_news_points.neutral", "15", "§9 neutral 15"),
    ("scoring.breakout_news_points.none", "15", "§9 none 15"),
    ("scoring.breakout_news_points.negative", "5", "§9 negative 5"),
    ("scoring.earnings_soon_penalty", "10", "§9 -10 EARNINGS SOON"),
    ("scoring.index_up_points", "10", "§9 index UP 10"),
    ("scoring.index_down_points", "0", "§9 DOWN 0"),
    ("scoring.sector_third_points.top", "10", "§9 top third 10"),
    ("scoring.sector_third_points.middle", "5", "§9 middle 5"),
    ("scoring.sector_third_points.bottom", "0", "§9 bottom 0"),
    ("scoring.risk_points_else", "0", "§9 else 0"),
    ("scoring.leader_bonus", "10", "§9 +10 LEADER"),
    ("scoring.dep_decay_after_session", "5", "§9 after day 5"),
    ("scoring.dep_decay_per_session", "2", "§9 -2 per session"),
    ("scoring.max_confidence", "100", "§9 cap 100"),
    ("scoring.label_high_min", "75", "§9 High >= 75"),
    ("scoring.label_medium_min", "55", "§9 Medium 55-74"),
    ("scoring.history_min_alerts", "30", "§9 after >= 30 alerts"),
    ("scoring.history_target_r", "2", "§9 reached 2R"),
    # §10 allocation
    ("allocation.sleeve_min_alerts", "30", "§10.6 equal weights until >= 30"),
    ("allocation.strategy_rank_min_alerts", "30", "§10.1 both >= 30 alerts"),
    ("allocation.max_new_entries_per_sector", "1", "§10.7 at most 1 per sector"),
    # §11 execution math
    ("risk.base_risk_pct", "0.5", "§11.2 0.5%"),
    ("risk.min_risk_pct", "0.125", "§11.2 floor 0.125%"),
    ("risk.position_cap_pct", "20", "§11.2 0.20 x equity"),
    ("risk.exposure_cap_pct", "100", "§11.2 exposure cap 100%"),
    ("risk.price_tick", "0.01", "§11.1 $0.01"),
    ("risk.t1_r_mult", "2", "§11.3 T1 = buy_stop + 2R"),
    ("risk.t2_range_mult", "0.5", "§11.3 T2 = pivot + 0.5 x (H-L)"),
    ("risk.brake_multiplier", "0.5", "§11.2 brake 0.5"),
    ("risk.brake_losing_streak", "3", "§11.2 3 consecutive losers"),
    ("risk.brake_mtd_pnl_pct", "-5", "§11.2 MTD <= -5%"),
    # §12 execution
    ("execution.client_order_id_hash_chars", "24", "§12.6 sha256[:24]"),
    # §13 position management
    ("positions.stop_offset", "0.01", "§13 low - $0.01"),
    ("positions.sell_half_close_number", "3", "§13 third close"),
    ("positions.trail_fast_ema", "9", "§13 EMA9"),
    ("positions.trail_slow_ema", "21", "§13 EMA21"),
    ("positions.exit_before_earnings_sessions", "2", "§13 within 2 sessions"),
    # §16 telegram
    ("telegram.max_message_chars", "4096", "§16.1 4,096 characters"),
    ("telegram.table_max_width", "36", "§16.1 <= 36 wide"),
    ("telegram.focus_ep_max", "3", "§16.1 FOCUS EP max 3"),
    ("telegram.focus_breakout_max", "4", "§16.1 FOCUS breakouts max 4"),
    ("telegram.forming_max", "5", "§16.1 FORMING max 5"),
    ("telegram.followup_sessions", "5", "§16.1 last 5 sessions"),
    ("telegram.followup_max", "5", "§16.1 max 5"),
    # §19 validation
    ("validation.min_alerts", "30", "§19 >= 30 simulated alerts"),
    ("validation.out_of_sample_strategy_count", "10", "§19 >= 10 strategies"),
    ("validation.out_of_sample_alerts", "20", "§19 next 20 alerts"),
    ("validation.confidence_check_alerts", "60", "§19 after 60 alerts"),
    ("validation.l2_check_verdicts", "30", "§19 after 30 verdicts"),
    # §3 schedule
    ("schedule.bootstrap_sessions", "600", "§3 ~600 sessions"),
]


@pytest.mark.parametrize(("key", "value", "where"), OTHER_SPEC_THRESHOLDS)
def test_other_spec_threshold(cfg: dict[str, Any], key: str, value: str, where: str) -> None:
    assert _num(_get(cfg, key)) == Decimal(value), where


def test_rs_weights_spec_5(cfg: dict[str, Any]) -> None:
    # §5: RS score = 0.4 r63 + 0.2 r126 + 0.2 r189 + 0.2 r252
    weights = {int(k): _num(v) for k, v in _get(cfg, "features.rs_weights").items()}
    assert weights == {
        63: Decimal("0.4"),
        126: Decimal("0.2"),
        189: Decimal("0.2"),
        252: Decimal("0.2"),
    }
    assert sum(weights.values()) == Decimal("1.0")


def test_leader_windows_spec_5(cfg: dict[str, Any]) -> None:
    # §5: LEADER on the 21-, 63- or 126-session return, e.g. `LEADER 1M·3M`
    windows = {int(k): str(v) for k, v in _get(cfg, "features.leader_windows").items()}
    assert windows == {21: "1M", 63: "3M", 126: "6M"}


def test_index_ticker_is_qqq(cfg: dict[str, Any]) -> None:
    assert _get(cfg, "features.index_ticker") == "QQQ"


def test_brk_trend_emas(cfg: dict[str, Any]) -> None:
    # §8.1.5: close > EMA9 or EMA21
    assert _get(cfg, "breakout.brk.trend_emas") == [9, 21]


def test_vcp_ema_stack(cfg: dict[str, Any]) -> None:
    # §8.3.1: close > EMA50 > EMA150 > EMA200
    assert _get(cfg, "breakout.vcp.ema_stack") == [50, 150, 200]


def test_risk_points_bands(cfg: dict[str, Any]) -> None:
    # §9: stop distance <= 5% = 10, <= 8% = 5, else 0
    bands = [(_num(b["max_pct"]), _num(b["points"])) for b in _get(cfg, "scoring.risk_points")]
    assert bands == [(Decimal(5), Decimal(10)), (Decimal(8), Decimal(5))]


def test_classifier_labels(cfg: dict[str, Any]) -> None:
    # §7.2: guidance, fda, contract, m_and_a, analyst, other
    assert _get(cfg, "catalyst.matching.classifier_labels") == [
        "guidance",
        "fda",
        "contract",
        "m_and_a",
        "analyst",
        "other",
    ]


@pytest.mark.parametrize(
    ("key", "renewable"),
    [
        ("catalyst.ep2.renewable", False),  # §7.3 not renewable; §12.5 EP2 never
        ("catalyst.dep.renewable", True),  # §7.4 Renewable
        ("breakout.brk.renewable", True),  # §8.1 Renewable
        ("breakout.lbo.renewable", True),  # §8.2 Renewable
        ("breakout.vcp.renewable", True),  # §8.3 Renewable
    ],
)
def test_renewable_flags(cfg: dict[str, Any], key: str, renewable: bool) -> None:
    assert _get(cfg, key) is renewable


def test_universe_exchanges_and_types(cfg: dict[str, Any]) -> None:
    # §4: NYSE, Nasdaq, NYSE American; ADRs included; excludes ETFs, OTC, warrants,
    # units, rights, preferreds.
    assert set(_get(cfg, "universe.exchanges")) == {"NYSE", "NASDAQ", "NYSE_AMERICAN"}
    include = set(_get(cfg, "universe.include_types"))
    exclude = set(_get(cfg, "universe.exclude_types"))
    assert "CS" in include
    assert any(t.startswith("ADR") for t in include)
    for t in ("ETF", "OTC", "WARRANT", "UNIT", "RIGHT", "PFD"):
        assert t in exclude
    assert include.isdisjoint(exclude)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("schedule.timezone", "America/New_York"),  # §3 ET
        ("schedule.reconcile_et", "16:30"),  # §3
        ("schedule.nightly_et", "18:00"),  # §3
        ("schedule.weekly_et", "Sat 10:00"),  # §3
        ("schedule.deadman_et", "19:00"),  # §3 Worker cron 19:00 ET
        ("execution.expiry_time_et", "09:25"),  # §12.4
        ("execution.client_order_id_prefix", "ms-"),  # §12.6
    ],
)
def test_schedule_and_execution_strings(cfg: dict[str, Any], key: str, value: str) -> None:
    assert _get(cfg, key) == value


def test_preopen_times(cfg: dict[str, Any]) -> None:
    # §3: preopen.yml 08:30, 09:00 ET
    assert _get(cfg, "schedule.preopen_et") == ["08:30", "09:00"]


def test_cron_match_window_minutes(cfg: dict[str, Any]) -> None:
    # §3 dual UTC crons: local ET must fall inside this window of the ET slot.
    assert _get(cfg, "schedule.cron_match_window_minutes") == 30


def test_pct_keys_hold_percents_not_fractions(cfg: dict[str, Any]) -> None:
    # Convention: every *_pct key is a percent. Spot-check the ones whose SPEC value is a
    # whole percent: none may be written as a fraction (e.g. 0.08 instead of 8).
    for key in (
        "catalyst.ep.min_gap_pct",
        "breakout.brk.max_depth_pct",
        "breakout.lbo.max_depth_pct",
        "allocation.max_open_risk_pct",
        "risk.position_cap_pct",
        "risk.exposure_cap_pct",
    ):
        assert _num(_get(cfg, key)) >= 1, key
