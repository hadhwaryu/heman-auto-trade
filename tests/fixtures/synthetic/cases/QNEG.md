# QNEG — synthetic fixture

**Designed case:** neglected stock; earnings gap +14% on 11 × ADV volume; EPS beat; guidance raised. **Expected:** EP CONFIRMED, catalyst EARNINGS, tags NEGLECTED + BIG GROWTH + 9M; EP2 alert.

## Universe (§4)
- prior close = 40.00 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $40.77M ≥ $20M → pass
- market cap = $1.60B ≥ $0.30B → pass; type CS; exchange NASDAQ; sector Technology (SIC 7372)

## EP rules on the scan date (§7.1)
1. **gap** = 45.60/40.00 − 1 = 14.00% ≥ 8% → pass
2. **hold**: close 47.20 vs 40.00 × 1.05 = 42.0000 → ≥; (47.20 − 45.00)/(48.00 − 45.00) = 0.7333 ≥ 0.5 → pass
3. **volume** = 11,093,851 = 11.000 × ADV 1,008,531.9 (≥ 3 × ADV); ≥ 9M shares → pass (tag 9M)
4. **catalyst**: Finnhub earnings `bmo` on the scan date, epsActual 0.62 > epsEstimate 0.45 → EARNINGS (beat); guidance raised per classifier.json

Gap-day high 48.00 is above every high of the prior 70 sessions, so H = today for BRK/LBO/VCP (base length 0): no breakout or FORMING entry.

## Tags (§7.2)
- **9M**: 11,093,851 ≥ 9,000,000
- **BIG GROWTH**: financials.json epsGrowthQuarterlyYoy 150 ≥ 100 (and revenueGrowthQuarterlyYoy 40 ≥ 25)
- **NEGLECTED** (all three signals true, measured on t−1, so the tag holds whether or not EMA200 counts as available):
  - 126-session return = 40.00/42.42 − 1 = -5.70% in [−30%, +20%]
  - max volume/ADV over the prior 60 sessions = 1.185 ≤ 2 (vs today's ADV: 1.170)
  - close 40.00 < EMA50 40.918, and EMA50 40.918 < EMA200 43.164
- Earnings: Finnhub bmo on the scan date, EPS 0.62 > estimate 0.45 (beat); 8-K 0001900001-26-000101 (Items 2.02/7.01) → classifier guidance = raised
- EP2 levels: trigger = day-1 high 48.00, stop = day-1 low 45.00, distance = 1 − 45.00/48.00 = 6.25% ≤ 10% → no WIDE STOP
