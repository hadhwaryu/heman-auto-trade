# QHOT — synthetic fixture

**Designed case:** extended stock (+> 50% in 63 sessions) gaps on FDA news but closes in the bottom 25% of the day range. **Expected:** EP REJECTED, failed rule `hold`, tag EXTENDED.

## Universe (§4)
- prior close = 37.00 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $50.58M ≥ $20M → pass
- market cap = $2.90B ≥ $0.30B → pass; type CS; exchange NASDAQ; sector Health Care (SIC 2834)

## EP rules on the scan date (§7.1)
1. **gap** = 40.70/37.00 − 1 = 10.00% ≥ 8% → pass
2. **hold**: close 39.30 vs 37.00 × 1.05 = 38.8500 → ≥; (39.30 − 38.90)/(41.50 − 38.90) = 0.1538 < 0.5 → **FAIL**
3. **volume** = 5,963,791 = 4.000 × ADV 1,490,947.9 (≥ 3 × ADV); < 9M shares → pass
4. **catalyst**: Massive news `news-qhot-20260925` published 2026-09-25T12:10Z (FDA approval) → NEWS (classifier label fda)

Gap-day high 41.50 is above every high of the prior 70 sessions, so H = today for BRK/LBO/VCP (base length 0): no breakout or FORMING entry.

## Tags (§7.2)
- **EXTENDED**: 63-session return before the gap = 37.00/20.00 − 1 = 85.00% > 50%
