# QERN — synthetic fixture

**Designed case:** clean breakout with earnings 4 sessions after the scan date. **Expected:** PAPER BRK alert tagged `EARNINGS SOON`, sorted after QBRK and QFAI.

## Universe (§4)
- prior close = 71.63 ≥ $10 → pass
- ADV$ (rows t-20..t-1, excl. today) = $93.97M ≥ $20M → pass
- market cap = $7.80B ≥ $0.30B → pass; type CS; exchange NYSE; sector Technology (SIC 7372)

## BRK rules on the scan date (§8.1)
Values for the `incl` reading (windows end today); the `excl` reading (windows end yesterday, base low from the bar after H) gives the same pass/fail and is listed in expected.json.

1. **move**: L = low 44.23 on 2026-07-28 (row 277), H = high 75.63 on 2026-09-14 (row 310); 75.63/44.23 − 1 = 70.99% ≥ 30% → pass
2. **base**: t − H = 319 − 310 = 9 sessions, in 5–30 → pass
3. **depth**: base low 67.52; (75.63 − 67.52)/75.63 = 10.72% ≤ 20% → pass
4. **contraction**: mean Range% last 5 = 2.452% / ADR 5.087% = 0.482 < 0.70 → pass
5. **trend**: close 72.15 vs EMA9 70.871 / EMA21 68.212; EMA21 68.212 vs 5 sessions ago 66.440 (Δ +1.773) → pass
6. **dry-up**: mean vol 5 / mean vol 50 = 0.407 < 1.00 → pass
7. **ADR%** = 5.087% ≥ 4 → pass
8. **RS**: score 63.00; 94.9% of the 78 universe members score lower → rank ≥ 70 → pass
9. **near pivot**: 75.63 × (1 − 1.5 × 5.087%) = 69.859 ≤ close 72.15 < pivot 75.63 → pass (4.60% below pivot)
10. **not extended**: 72.15/70.871 − 1 = 1.80% ≤ 2 × ADR = 10.17% → pass

## Other strategies
- **VCP**: needs 15–65 sessions in the base; this base is ≤ 13 sessions (and is a single pullback, not a 2–4 step contraction sequence) → does not qualify.
- **LBO**: needs 31–65 sessions since H (H = highest high of the last 65 sessions, the same H) → does not qualify.
- **EP/DEP**: no gap ≥ 8% anywhere in the series → not an EP, nothing to track.
- **MOVERS**: today's volume < 2 × ADV → not a mover.

## Earnings
Finnhub entry 2026-10-01 (amc) = session +4 after 2026-09-25 (2026-09-28, 2026-09-29, 2026-09-30, 2026-10-01); 4 ≤ 10 → `EARNINGS SOON`; sorted last among the breakout alerts.

