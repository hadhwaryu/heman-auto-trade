# QVOL — synthetic fixture

**Designed case:** tight base but base volume above the 50-session mean. **Expected:** BRK rejected for exactly `dry_up` (it also appears in FORMING: one missing rule).

## Universe (§4)
- prior close = 61.76 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $72.78M ≥ $20M → pass
- market cap = $5.10B ≥ $0.30B → pass; type CS; exchange NYSE; sector Energy (SIC 1311)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 38.75 on 2026-07-23 (row 274), H = high 65.29 on 2026-09-14 (row 310); 65.29/38.75 − 1 = 68.49% ≥ 30% → pass
2. **base**: t − H = 319 − 310 = 9 sessions, in 5–30 → pass
3. **depth**: base low 58.28; (65.29 − 58.28)/65.29 = 10.74% ≤ 20% → pass
4. **contraction**: mean Range% last 5 = 2.517% / ADR 5.057% = 0.498 < 0.70 → pass
5. **trend**: close 62.08 vs EMA9 61.051 / EMA21 59.202; EMA21 59.202 vs 5 sessions ago 57.959 (Δ +1.242) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 1.383 ≥ 1.00 → **FAIL**
7. **ADR%** = 5.057% ≥ 4 → pass
8. **RS**: score 61.26; 93.6% of the 78 universe members score lower → rank ≥ 70 → pass
9. **near pivot**: 65.29 × (1 − 1.5 × 5.057%) = 60.337 ≤ close 62.08 < pivot 65.29 → pass (4.92% below pivot)
10. **not extended**: 62.08/61.051 − 1 = 1.68% ≤ 2 × ADR = 10.11% → pass

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

