# QTHN — synthetic fixture

**Designed case:** perfect breakout shape at ~$6. **Expected:** rejected by the universe for exactly `price`; no alert. ADV$ and market cap pass.

## Universe (§4)
- prior close = 6.05 < $10 → FAIL (price)
- ADV$ (rows t-20..t-1, excl. today) = $43.94M ≥ $20M → pass
- market cap = $0.85B ≥ $0.30B → pass; type CS; exchange NASDAQ; sector Health Care (SIC 2836)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 3.91 on 2026-07-21 (row 272), H = high 6.34 on 2026-09-11 (row 309); 6.34/3.91 − 1 = 62.15% ≥ 30% → pass
2. **base**: t − H = 319 − 309 = 10 sessions, in 5–30 → pass
3. **depth**: base low 5.54; (6.34 − 5.54)/6.34 = 12.62% ≤ 20% → pass
4. **contraction**: mean Range% last 5 = 2.598% / ADR 5.144% = 0.505 < 0.70 → pass
5. **trend**: close 6.11 vs EMA9 5.951 / EMA21 5.792; EMA21 5.792 vs 5 sessions ago 5.667 (Δ +0.124) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 0.450 < 1.00 → pass
7. **ADR%** = 5.144% ≥ 4 → pass
8. **RS**: not ranked (not in the universe)
9. **near pivot**: 6.34 × (1 − 1.5 × 5.144%) = 5.851 ≤ close 6.11 < pivot 6.34 → pass (3.63% below pivot)
10. **not extended**: 6.11/5.951 − 1 = 2.67% ≤ 2 × ADR = 10.29% → pass

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

