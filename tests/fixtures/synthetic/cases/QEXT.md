# QEXT — synthetic fixture

**Designed case:** valid base, then a 2-session low-volume ramp that puts the close far above EMA9 while still below the pivot. **Expected:** BRK rejected for exactly `not_extended`.

## Universe (§4)
- prior close = 36.80 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $44.42M ≥ $20M → pass
- market cap = $3.40B ≥ $0.30B → pass; type CS; exchange NYSE; sector Materials (SIC 2800)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 24.25 on 2026-07-21 (row 272), H = high 40.53 on 2026-09-08 (row 306); 40.53/24.25 − 1 = 67.13% ≥ 30% → pass
2. **base**: t − H = 319 − 306 = 13 sessions, in 5–30 → pass
3. **depth**: base low 33.44; (40.53 − 33.44)/40.53 = 17.49% ≤ 20% → pass
4. **contraction**: mean Range% last 5 = 2.732% / ADR 4.434% = 0.616 < 0.70 → pass
5. **trend**: close 39.60 vs EMA9 35.802 / EMA21 35.148; EMA21 35.148 vs 5 sessions ago 34.652 (Δ +0.496) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 0.480 < 1.00 → pass
7. **ADR%** = 4.434% ≥ 4 → pass
8. **RS**: score 64.40; 96.2% of the 78 universe members score lower → rank ≥ 70 → pass
9. **near pivot**: 40.53 × (1 − 1.5 × 4.434%) = 37.834 ≤ close 39.60 < pivot 40.53 → pass (2.29% below pivot)
10. **not extended**: 39.60/35.802 − 1 = 10.61% > 2 × ADR = 8.87% → **FAIL**

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

