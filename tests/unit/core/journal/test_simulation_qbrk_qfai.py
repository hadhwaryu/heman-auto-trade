"""Hand-computed simulation for QBRK and QFAI fixture levels (SPEC §18.1, TASKS T11).

Fixture bars end on the scan date (2026-09-25). Forward sessions are constructed
here so the trade path is deterministic. Levels match BRK stop/limit rounding
from the case files (pivot, ADR%, scan-day low).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from tests.fakes.t11 import CFG, D, journal

# ---------------------------------------------------------------------------
# QBRK levels (case file + §11.1)
# pivot 53.07, ADR% 4.990393, today_low 50.04
# raw_stop = max(50.04, 53.07 × (1 − 4.990393/100)) = 50.4215984349 → 50.43
# limit = floor(53.07 × (1 + 0.5 × 4.990393/100)) = floor(54.3942…) = 54.39
# R_plan = 53.07 − 50.43 = 2.64; T1_preview = 53.07 + 2 × 2.64 = 58.35
# ---------------------------------------------------------------------------
QBRK_BUY = D("53.07")
QBRK_LIMIT = D("54.39")
QBRK_STOP = D("50.43")
QBRK_ADR = D("4.990393")

# ---------------------------------------------------------------------------
# QFAI levels
# pivot 126.32, ADR% 4.691688, today_low 118.43
# raw_stop = max(118.43, 126.32 × (1 − 4.691688/100)) = 120.3934597184 → 120.40
# limit = floor(126.32 × (1 + 0.5 × 4.691688/100)) = floor(129.283…) = 129.28
# R_plan = 126.32 − 120.40 = 5.92; T1_preview = 126.32 + 2 × 5.92 = 138.16
# ---------------------------------------------------------------------------
QFAI_BUY = D("126.32")
QFAI_LIMIT = D("129.28")
QFAI_STOP = D("120.40")
QFAI_ADR = D("4.691688")

BPS = D(CFG["journal"]["slippage_bps"])  # 10


def _bar(day: date, o: str, h: str, low: str, c: str):
    j = journal()
    return j.Bar(date=day, open=D(o), high=D(h), low=D(low), close=D(c))


def _qbrk_plan(**over: object):
    j = journal()
    fields = {
        "ticker": "QBRK",
        "strategy": "breakout.brk",
        "buy_stop": QBRK_BUY,
        "limit": QBRK_LIMIT,
        "stop_loss": QBRK_STOP,
        "shares": 100,
        "renewable": True,
        "adr_pct": QBRK_ADR,
    }
    fields.update(over)
    return j.AlertPlan(**fields)


def _qfai_plan(**over: object):
    j = journal()
    fields = {
        "ticker": "QFAI",
        "strategy": "breakout.brk",
        "buy_stop": QFAI_BUY,
        "limit": QFAI_LIMIT,
        "stop_loss": QFAI_STOP,
        "shares": 100,
        "renewable": True,
        "adr_pct": QFAI_ADR,
    }
    fields.update(over)
    return j.AlertPlan(**fields)


def test_qbrk_levels_match_fixture_rounding() -> None:
    """Lock the hand numbers the stop-out case uses."""
    assert D("53.07") == QBRK_BUY
    assert D("54.39") == QBRK_LIMIT
    assert D("50.43") == QBRK_STOP
    assert D("2.64") == QBRK_BUY - QBRK_STOP


def test_qfai_levels_match_fixture_rounding() -> None:
    assert D("126.32") == QFAI_BUY
    assert D("129.28") == QFAI_LIMIT
    assert D("120.40") == QFAI_STOP
    assert D("5.92") == QFAI_BUY - QFAI_STOP


def test_qbrk_gap_stop_out_hand_computed() -> None:
    """QBRK: enter then gap through the stop.

    Entry session 2026-09-28: O=53.50 H=54.00 L=52.00 C=53.80
      fill = max(53.50, 53.07) = 53.50 ≤ 54.39
      R_real = 53.50 − 50.43 = 3.07
      T1 = 53.50 + 2 × 3.07 = 59.64 (already on the cent)
      low 52.00 > stop; high 54.00 < T1 → hold
    Stop session 2026-09-29: O=49.80 H=50.20 L=49.00 C=49.50
      stop fill = min(49.80, 50.43) = 49.80

    Raw: entry_value = 5350, exit = 4980
         R = (4980 − 5350) / (100 × 3.07) = −370/307 = −1.2052117263843648…
    Haircut 10 bps on entry (stop fill) and stop exit:
         entry = 53.50 × 1.001 = 53.5535 → value 5355.35
         exit  = 49.80 × 0.999 = 49.7502 → value 4975.02
         R = (4975.02 − 5355.35) / 307 = −380.33/307 = −1.2388599348534202…
    """
    j = journal()
    bars = [
        _bar(date(2026, 9, 28), "53.50", "54.00", "52.00", "53.80"),
        _bar(date(2026, 9, 29), "49.80", "50.20", "49.00", "49.50"),
    ]
    got = j.simulate(_qbrk_plan(), bars, config=CFG)
    assert got.filled is True
    assert got.entry_price == D("53.50")
    assert got.entry_price_haircut == D("53.5535")
    assert got.exit_reason == "stop"
    assert len(got.fills) == 2
    assert got.fills[0].kind == "entry" and got.fills[0].price == D("53.50")
    assert got.fills[1].kind == "stop" and got.fills[1].price == D("49.80")
    assert got.fills[1].qty == 100
    assert got.r_raw == D("-370") / D("307")
    assert got.r_haircut == D("-380.33") / D("307")
    assert got.reached_t1 is False
    for money in (got.r_raw, got.r_haircut, got.entry_price, got.entry_price_haircut):
        assert isinstance(money, Decimal)


def test_qfai_t1_half_then_stop_hand_computed() -> None:
    """QFAI: T1 half (limit, no haircut) then stop the remainder.

    Entry 2026-09-28: O=126.32 H=128.00 L=125.00 C=127.00
      fill = 126.32; R_real = 126.32 − 120.40 = 5.92
      T1 = 126.32 + 2 × 5.92 = 138.16
    T1 bar 2026-09-29: O=137.00 H=140.00 L=136.00 C=139.00
      half = floor(100/2) = 50 at max(137.00, 138.16) = 138.16 (limit → no haircut)
      breakeven applies from the NEXT bar
    Stop bar 2026-09-30: O=125.00 H=126.00 L=124.00 C=125.00
      remaining 50 stop at min(125.00, 126.32) = 125.00 (breakeven = entry 126.32)

    Raw: entry 12632; exits 138.16×50 + 125×50 = 6908 + 6250 = 13158
         R = (13158 − 12632) / (100 × 5.92) = 526/592 = 0.8885135135135135…
    Haircut: entry 126.32×1.001 = 126.44632 → 12644.632
             T1 unchanged 6908; stop 125×0.999 = 124.875 → 6243.75
             exit total 13151.75
             R = (13151.75 − 12644.632) / 592 = 507.118/592 = 0.8566182432432432…
    """
    j = journal()
    bars = [
        _bar(date(2026, 9, 28), "126.32", "128.00", "125.00", "127.00"),
        _bar(date(2026, 9, 29), "137.00", "140.00", "136.00", "139.00"),
        _bar(date(2026, 9, 30), "125.00", "126.00", "124.00", "125.00"),
    ]
    got = j.simulate(_qfai_plan(), bars, config=CFG)
    assert got.filled is True
    assert got.entry_price == D("126.32")
    assert got.reached_t1 is True
    assert got.half_sold is True
    assert got.exit_reason == "t1_and_stop"
    kinds = [f.kind for f in got.fills]
    assert kinds == ["entry", "t1", "stop"]
    assert got.fills[1].qty == 50 and got.fills[1].price == D("138.16")
    assert got.fills[1].price_haircut == D("138.16")  # limit: no haircut
    assert got.fills[2].qty == 50 and got.fills[2].price == D("125.00")
    assert got.r_raw == D("526") / D("592")
    assert got.r_haircut == D("507.118") / D("592")


def test_slippage_bps_comes_from_config() -> None:
    assert D("10") == BPS
    j = journal()
    assert j.apply_haircut(D("100"), side="buy", config=CFG) == D("100.10")
    assert j.apply_haircut(D("100"), side="sell", config=CFG) == D("99.90")
