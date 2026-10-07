# QBRK — synthetic fixture

**Designed case:** clean momentum breakout. **Expected:** PAPER BRK alert.

## Universe (§4)
- prior close = 50.39 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $76.78M ≥ $20M → pass
- market cap = $4.20B ≥ $0.30B → pass; type CS; exchange NASDAQ; sector Industrials (SIC 3559)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 32.36 on 2026-07-21 (row 272), H = high 53.07 on 2026-09-11 (row 309); 53.07/32.36 − 1 = 64.00% ≥ 30% → pass
2. **base**: t − H = 319 − 309 = 10 sessions, in 5–30 → pass
3. **depth**: base low 46.27; (53.07 − 46.27)/53.07 = 12.81% ≤ 20% → pass
4. **contraction**: mean Range% last 5 = 2.463% / ADR 4.990% = 0.494 < 0.70 → pass
5. **trend**: close 50.91 vs EMA9 49.601 / EMA21 48.283; EMA21 48.283 vs 5 sessions ago 47.261 (Δ +1.022) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 0.425 < 1.00 → pass
7. **ADR%** = 4.990% ≥ 4 → pass
8. **RS**: score 56.91; 92.3% of the 78 universe members score lower → rank ≥ 70 → pass
9. **near pivot**: 53.07 × (1 − 1.5 × 4.990%) = 49.097 ≤ close 50.91 < pivot 53.07 → pass (4.07% below pivot)
10. **not extended**: 50.91/49.601 − 1 = 2.64% ≤ 2 × ADR = 9.98% → pass

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

