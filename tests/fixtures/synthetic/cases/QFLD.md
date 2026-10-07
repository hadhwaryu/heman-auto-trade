# QFLD — synthetic fixture

**Designed case:** earnings EP 8 sessions ago, then the scan-date close falls below the day-1 low. **Expected:** DEP FAILED, no DEP alert.

## Universe (§4)
- prior close = 49.00 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $66.63M ≥ $20M → pass
- market cap = $3.00B ≥ $0.30B → pass; type CS; exchange NYSE; sector Financials (SIC 6022)

## Day 1 = 2026-09-15 (row 311, t-8) — confirmed EARNINGS EP (§7.1)
- gap = 49.50/45.00 − 1 = 10.00% ≥ 8%
- hold: close 50.40 ≥ 45.00 × 1.05 = 47.2500; (50.40 − 48.80)/(51.00 − 48.80) = 0.7273 ≥ 0.5
- volume 4,337,973 = 4.000 × ADV 1,084,493.2 ≥ 3 × ADV
- catalyst: Finnhub earnings bmo on 2026-09-15 (beat) → EARNINGS
- 8 sessions since day 1 (≤ 15: still tracked)

## FAILED on the scan date (§7.4)
- day-1 low = 48.80; closes after day 1 stay ≥ 49.00 until the scan date
- first close below the day-1 low: 48.20 < 48.80 on 2026-09-25 (the scan date) → FAILED, dropped, no DEP alert

## Other strategies
BRK move: 52.30/43.67 − 1 = 19.76% < 30% (fails run-up, so neither BRK nor FORMING); LBO needs 31–65 sessions since H (here 6); VCP needs a 15–65-session base. Today's day change is small and volume < 2 × ADV: not a MOVER. No gap today: not an EP.
