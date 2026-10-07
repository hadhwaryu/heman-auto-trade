# QLSE — synthetic fixture

**Designed case:** loose ~25%-deep base. **Expected:** BRK rejected (depth; it also fails contraction) → listed in FORMING (passes run-up and base length, fails one of contraction/dry-up/near-pivot).

## Universe (§4)
- prior close = 44.40 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $72.78M ≥ $20M → pass
- market cap = $2.30B ≥ $0.30B → pass; type CS; exchange NYSE; sector Consumer Discretionary (SIC 5651)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 29.39 on 2026-07-20 (row 271), H = high 48.57 on 2026-09-09 (row 307); 48.57/29.39 − 1 = 65.26% ≥ 30% → pass
2. **base**: t − H = 319 − 307 = 12 sessions, in 5–30 → pass
3. **depth**: base low 36.33; (48.57 − 36.33)/48.57 = 25.20% > 20% → **FAIL**
4. **contraction**: mean Range% last 5 = 6.522% / ADR 6.427% = 1.015 ≥ 0.70 → **FAIL**
5. **trend**: close 44.88 vs EMA9 42.824 / EMA21 42.161; EMA21 42.161 vs 5 sessions ago 41.283 (Δ +0.877) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 0.483 < 1.00 → pass
7. **ADR%** = 6.427% ≥ 4 → pass
8. **RS**: score 54.48; 91.0% of the 78 universe members score lower → rank ≥ 70 → pass
9. **near pivot**: 48.57 × (1 − 1.5 × 6.427%) = 43.888 ≤ close 44.88 < pivot 48.57 → pass (7.60% below pivot)
10. **not extended**: 44.88/42.824 − 1 = 4.80% ≤ 2 × ADR = 12.85% → pass

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

