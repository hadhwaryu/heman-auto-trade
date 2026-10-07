# QSML — synthetic fixture

**Designed case:** 6% gap with a news catalyst, passes hold and volume. **Expected:** EP REJECTED, failed rule `gap`.

## Universe (§4)
- prior close = 25.00 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $37.26M ≥ $20M → pass
- market cap = $1.30B ≥ $0.30B → pass; type CS; exchange NYSE; sector Industrials (SIC 3560)

## EP rules on the scan date (§7.1)
1. **gap** = 26.50/25.00 − 1 = 6.00% < 8% → **FAIL**
2. **hold**: close 27.10 vs 25.00 × 1.05 = 26.2500 → ≥; (27.10 − 26.30)/(27.40 − 26.30) = 0.7273 ≥ 0.5 → pass
3. **volume** = 5,963,435 = 4.000 × ADV 1,490,858.7 (≥ 3 × ADV); < 9M shares → pass
4. **catalyst**: Massive news `news-qsml-20260925` published 2026-09-25T11:45Z ($120M contract) → NEWS (classifier label contract)

Gap-day high 27.40 is above every high of the prior 70 sessions, so H = today for BRK/LBO/VCP (base length 0): no breakout or FORMING entry.
