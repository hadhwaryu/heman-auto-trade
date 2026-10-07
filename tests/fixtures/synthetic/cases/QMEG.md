# QMEG — synthetic fixture

**Designed case:** mega cap ($450B) with a steady +35% advance and tiny daily ranges. **Expected:** BRK rejected for exactly `adr` (ADR% < 2).

## Universe (§4)
- prior close = 416.22 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $2,582.17M ≥ $20M → pass
- market cap = $450.00B ≥ $0.30B → pass; type CS; exchange NASDAQ; sector Communication Services (SIC 7370)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 307.32 on 2026-07-15 (row 268), H = high 421.61 on 2026-09-16 (row 312); 421.61/307.32 − 1 = 37.19% ≥ 30% → pass
2. **base**: t − H = 319 − 312 = 7 sessions, in 5–30 → pass
3. **depth**: base low 408.61; (421.61 − 408.61)/421.61 = 3.08% ≤ 20% → pass
4. **contraction**: mean Range% last 5 = 0.762% / ADR 1.295% = 0.589 < 0.70 → pass
5. **trend**: close 417.48 vs EMA9 413.659 / EMA21 404.265; EMA21 404.265 vs 5 sessions ago 397.979 (Δ +6.285) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 0.510 < 1.00 → pass
7. **ADR%** = 1.295% < 4 → **FAIL**
8. **RS**: score 39.30; 89.7% of the 78 universe members score lower → rank ≥ 70 → pass
9. **near pivot**: 421.61 × (1 − 1.5 × 1.295%) = 413.420 ≤ close 417.48 < pivot 421.61 → pass (0.98% below pivot)
10. **not extended**: 417.48/413.659 − 1 = 0.92% ≤ 2 × ADR = 2.59% → pass

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

