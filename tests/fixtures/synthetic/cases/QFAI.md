# QFAI — synthetic fixture

**Designed case:** clean momentum breakout. **Expected:** PAPER BRK alert.

## Universe (§4)
- prior close = 119.78 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $102.50M ≥ $20M → pass
- market cap = $18.50B ≥ $0.30B → pass; type CS; exchange NASDAQ; sector Technology (SIC 3674)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 70.04 on 2026-07-15 (row 268), H = high 126.32 on 2026-09-09 (row 307); 126.32/70.04 − 1 = 80.35% ≥ 30% → pass
2. **base**: t − H = 319 − 307 = 12 sessions, in 5–30 → pass
3. **depth**: base low 109.82; (126.32 − 109.82)/126.32 = 13.06% ≤ 20% → pass
4. **contraction**: mean Range% last 5 = 2.473% / ADR 4.692% = 0.527 < 0.70 → pass
5. **trend**: close 120.53 vs EMA9 117.867 / EMA21 114.664; EMA21 114.664 vs 5 sessions ago 112.032 (Δ +2.632) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 0.473 < 1.00 → pass
7. **ADR%** = 4.692% ≥ 4 → pass
8. **RS**: score 74.43; 97.4% of the 78 universe members score lower → rank ≥ 70 → pass
9. **near pivot**: 126.32 × (1 − 1.5 × 4.692%) = 117.430 ≤ close 120.53 < pivot 126.32 → pass (4.58% below pivot)
10. **not extended**: 120.53/117.867 − 1 = 2.26% ≤ 2 × ADR = 9.38% → pass

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

