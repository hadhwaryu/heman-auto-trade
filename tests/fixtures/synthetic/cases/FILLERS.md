# FILLERS — synthetic fixture

64 filler stocks (`F???`). Each is a deterministic mean-reverting random walk (AR(1) on log price, phi 0.965, daily shock sd 0.6–1.0% clipped at ±2.5%, small drift), prices $15–$300, ADV$ $30M–$150M, spread over 11 sectors. They must produce zero alerts and appear in no FORMING, MOVERS, EP or DEP output.

The generator checks each filler with these independent bounds and reseeds deterministically (seed = crc32(ticker) + 7919 × attempt) until all hold:

- `max_abs_day_change_pct`: max |close/prev close − 1| < 3.5% (MOVERS needs ≥ 4%)
- `max_abs_gap_pct`: max |open/prev close − 1| < 3.5% (EP needs ≥ 8%; no DEP day 1)
- `hl_move_61_pct`: max high / min low over the last 61 rows − 1 < 22% (BRK/FORMING run-up needs ≥ 30%)
- `max_ret126_at_high_pct`: for every row i in the last 66: max(high, close)[i] / min(close[i−126], close[i−127]) − 1 < 22% (LBO run-up needs ≥ 30%)
- `close_vs_52w_low`: close / min low of the last 253 rows < 1.25 (VCP Stage 2 needs ≥ 1.30)
- `max_vol_adv`: max volume / ADV over all rows < 1.8 (MOVERS needs ≥ 2 × ADV)
- `rs_score`: RS score < 12.0 (breakout-shaped stocks score far higher)
- prior close ≥ $12 and ADV$ ≥ $25M (universe members)

| ticker | sector | type | attempt | prior close | ADV$ (M) | max day % | max gap % | H/L 61 % | ret126@H % | close/52w low | max vol/ADV | RS score |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| FAAA | Technology | CS | 0 | 23.34 | 132.8 | 2.07 | 0.77 | 17.34 | 11.45 | 1.131 | 1.336 | 8.98 |
| FAAB | Health Care | CS | 0 | 182.91 | 71.6 | 2.60 | 0.75 | 7.84 | -0.58 | 1.101 | 1.370 | -1.13 |
| FAAC | Financials | CS | 0 | 31.09 | 153.0 | 2.54 | 0.75 | 13.34 | 8.49 | 1.120 | 1.349 | -0.61 |
| FAAD | Industrials | CS | 0 | 35.67 | 65.9 | 2.54 | 0.76 | 7.90 | 6.22 | 1.118 | 1.366 | 0.73 |
| FAAE | Consumer Discretionary | CS | 0 | 41.34 | 131.0 | 2.47 | 0.76 | 7.52 | 7.78 | 1.056 | 1.331 | -0.38 |
| FAAF | Consumer Staples | ADRC | 0 | 290.34 | 75.1 | 2.38 | 0.75 | 11.96 | 14.46 | 1.076 | 1.316 | -1.10 |
| FAAG | Energy | CS | 0 | 121.21 | 145.2 | 2.02 | 0.75 | 9.39 | 9.81 | 1.168 | 1.298 | 9.24 |
| FAAH | Utilities | CS | 0 | 28.60 | 153.0 | 1.90 | 0.77 | 8.49 | 11.90 | 1.098 | 1.306 | 2.25 |
| FAAJ | Materials | CS | 0 | 274.64 | 78.3 | 2.00 | 0.75 | 14.02 | 8.26 | 1.044 | 1.426 | -1.78 |
| FAAK | Communication Services | CS | 0 | 34.73 | 101.2 | 2.68 | 0.76 | 17.56 | 10.87 | 1.117 | 1.334 | 5.27 |
| FAAL | Real Estate | CS | 0 | 96.46 | 41.4 | 2.71 | 0.75 | 14.05 | 12.45 | 1.079 | 1.368 | -3.00 |
| FAAM | Technology | CS | 0 | 14.68 | 135.9 | 2.48 | 0.78 | 12.47 | 7.91 | 1.040 | 1.353 | -5.03 |
| FAAN | Health Care | CS | 0 | 279.85 | 99.7 | 2.60 | 0.75 | 15.90 | 8.89 | 1.099 | 1.343 | -0.04 |
| FAAP | Financials | CS | 0 | 123.39 | 144.6 | 2.50 | 0.75 | 15.83 | 12.51 | 1.172 | 1.366 | 10.07 |
| FAAR | Industrials | CS | 0 | 16.89 | 132.7 | 2.54 | 0.73 | 11.12 | 5.53 | 1.013 | 1.394 | -5.39 |
| FAAS | Consumer Discretionary | CS | 0 | 109.02 | 89.4 | 2.54 | 0.75 | 16.38 | 11.74 | 1.018 | 1.366 | -5.61 |
| FAAT | Consumer Staples | CS | 0 | 257.88 | 60.4 | 2.65 | 0.75 | 12.63 | 10.24 | 1.123 | 1.331 | 7.67 |
| FAAU | Energy | CS | 0 | 58.79 | 49.2 | 2.48 | 0.76 | 14.16 | 8.80 | 1.050 | 1.309 | -3.83 |
| FAAV | Utilities | CS | 0 | 26.57 | 122.4 | 2.66 | 0.76 | 10.93 | 16.23 | 1.169 | 1.362 | 7.00 |
| FAAW | Materials | CS | 0 | 43.86 | 74.3 | 2.53 | 0.76 | 12.46 | 5.91 | 1.218 | 1.308 | 6.52 |
| FAAX | Communication Services | CS | 0 | 38.42 | 49.6 | 2.21 | 0.76 | 14.96 | 6.68 | 1.131 | 1.311 | 3.80 |
| FAAY | Real Estate | ADRC | 0 | 20.03 | 125.2 | 2.37 | 0.74 | 9.44 | 1.53 | 1.048 | 1.318 | -2.97 |
| FAAZ | Technology | CS | 0 | 43.61 | 103.2 | 2.20 | 0.75 | 8.99 | 14.49 | 1.117 | 1.329 | 1.45 |
| FABA | Health Care | CS | 0 | 16.24 | 70.8 | 2.29 | 0.77 | 10.96 | 7.46 | 1.080 | 1.361 | 2.23 |
| FABB | Financials | CS | 0 | 97.23 | 140.6 | 2.36 | 0.75 | 9.06 | 6.28 | 1.123 | 1.347 | 1.70 |
| FABC | Industrials | CS | 0 | 19.08 | 96.5 | 2.80 | 0.77 | 9.69 | 13.30 | 1.129 | 1.334 | 7.77 |
| FABD | Consumer Discretionary | CS | 0 | 29.12 | 81.7 | 2.58 | 0.75 | 10.32 | 11.46 | 1.108 | 1.322 | 4.47 |
| FABE | Consumer Staples | CS | 0 | 99.28 | 111.6 | 2.16 | 0.75 | 8.58 | 4.75 | 1.032 | 1.305 | -2.72 |
| FABF | Energy | CS | 0 | 145.47 | 64.4 | 2.14 | 0.75 | 11.29 | 13.55 | 1.179 | 1.313 | 8.90 |
| FABG | Utilities | CS | 0 | 15.88 | 34.5 | 2.19 | 0.76 | 9.58 | 10.36 | 1.069 | 1.368 | 1.35 |
| FABH | Materials | CS | 0 | 27.55 | 113.0 | 2.69 | 0.76 | 6.50 | 4.13 | 1.049 | 1.291 | -1.14 |
| FABJ | Communication Services | CS | 0 | 165.53 | 115.9 | 2.29 | 0.75 | 13.74 | 11.98 | 1.213 | 1.345 | 11.63 |
| FABK | Real Estate | CS | 0 | 273.41 | 83.3 | 2.19 | 0.75 | 10.33 | 7.79 | 1.143 | 1.302 | 3.03 |
| FABL | Technology | CS | 0 | 32.85 | 123.4 | 1.77 | 0.77 | 8.92 | 9.86 | 1.095 | 1.389 | 2.45 |
| FABM | Health Care | CS | 0 | 28.42 | 126.6 | 2.13 | 0.76 | 7.83 | 5.79 | 1.029 | 1.299 | -1.38 |
| FABN | Financials | CS | 0 | 55.63 | 135.5 | 2.49 | 0.76 | 8.95 | 11.08 | 1.094 | 1.306 | 0.49 |
| FABP | Industrials | CS | 0 | 36.15 | 154.2 | 2.67 | 0.76 | 15.33 | 9.73 | 1.149 | 1.349 | 8.62 |
| FABR | Consumer Discretionary | ADRC | 0 | 291.92 | 32.4 | 2.16 | 0.75 | 6.90 | 2.66 | 1.050 | 1.305 | -2.25 |
| FABS | Consumer Staples | CS | 0 | 20.78 | 55.7 | 2.17 | 0.74 | 8.20 | 13.05 | 1.129 | 1.329 | 3.60 |
| FABT | Energy | CS | 0 | 39.39 | 65.5 | 1.75 | 0.76 | 9.04 | 12.12 | 1.168 | 1.345 | 6.27 |
| FABU | Utilities | CS | 0 | 183.75 | 88.7 | 2.31 | 0.75 | 10.47 | 13.95 | 1.176 | 1.344 | 7.82 |
| FABV | Materials | CS | 0 | 224.99 | 37.3 | 2.58 | 0.75 | 20.27 | 5.68 | 1.172 | 1.332 | 8.40 |
| FABW | Communication Services | CS | 0 | 207.21 | 113.2 | 1.76 | 0.75 | 13.76 | 9.79 | 1.096 | 1.322 | 5.98 |
| FABX | Real Estate | CS | 0 | 17.71 | 114.1 | 2.80 | 0.76 | 6.99 | 9.60 | 1.166 | 1.355 | 5.72 |
| FABY | Technology | CS | 0 | 99.40 | 34.5 | 2.56 | 0.75 | 5.88 | 7.22 | 1.109 | 1.355 | 2.91 |
| FABZ | Health Care | CS | 0 | 80.71 | 57.6 | 2.52 | 0.75 | 6.73 | 10.50 | 1.092 | 1.353 | 2.77 |
| FACA | Financials | CS | 0 | 30.83 | 116.3 | 2.56 | 0.76 | 12.85 | 5.51 | 1.140 | 1.352 | 4.49 |
| FACB | Industrials | CS | 0 | 51.32 | 122.7 | 2.24 | 0.76 | 8.74 | 12.08 | 1.111 | 1.332 | 2.27 |
| FACC | Consumer Discretionary | CS | 0 | 119.01 | 87.3 | 2.08 | 0.75 | 9.47 | 3.60 | 1.021 | 1.303 | -4.23 |
| FACD | Consumer Staples | CS | 0 | 25.32 | 70.4 | 2.63 | 0.77 | 16.55 | 13.33 | 1.104 | 1.346 | 0.17 |
| FACE | Energy | CS | 0 | 50.62 | 84.7 | 2.54 | 0.76 | 8.15 | 4.21 | 1.058 | 1.339 | -2.00 |
| FACF | Utilities | CS | 0 | 195.90 | 126.2 | 2.08 | 0.75 | 8.05 | 3.41 | 1.040 | 1.346 | -3.18 |
| FACG | Materials | CS | 0 | 42.37 | 109.7 | 2.53 | 0.76 | 11.66 | 2.81 | 1.095 | 1.297 | 0.28 |
| FACH | Communication Services | ADRC | 1 | 46.58 | 139.7 | 2.30 | 0.76 | 10.91 | 5.18 | 1.064 | 1.337 | 0.19 |
| FACJ | Real Estate | CS | 0 | 288.83 | 42.2 | 2.53 | 0.75 | 7.65 | 4.08 | 1.094 | 1.327 | 0.18 |
| FACK | Technology | CS | 0 | 85.56 | 56.6 | 2.70 | 0.76 | 10.18 | 8.11 | 1.097 | 1.318 | -0.15 |
| FACL | Health Care | CS | 0 | 167.74 | 79.0 | 2.55 | 0.75 | 10.72 | 8.94 | 1.110 | 1.298 | 5.38 |
| FACM | Financials | CS | 0 | 23.23 | 72.7 | 2.39 | 0.77 | 9.45 | 6.61 | 1.128 | 1.333 | 6.07 |
| FACN | Industrials | CS | 0 | 84.16 | 77.6 | 2.29 | 0.75 | 10.88 | 7.48 | 1.043 | 1.346 | -1.29 |
| FACP | Consumer Discretionary | CS | 0 | 43.62 | 74.3 | 2.29 | 0.76 | 5.83 | 15.15 | 1.156 | 1.350 | 5.30 |
| FACR | Consumer Staples | CS | 0 | 278.22 | 49.4 | 2.34 | 0.75 | 9.31 | 11.06 | 1.127 | 1.354 | 5.06 |
| FACS | Energy | CS | 0 | 101.58 | 113.5 | 2.43 | 0.75 | 8.08 | 11.60 | 1.099 | 1.339 | 0.90 |
| FACT | Utilities | CS | 0 | 50.51 | 48.5 | 2.18 | 0.75 | 7.25 | 1.49 | 1.049 | 1.330 | -3.53 |
| FACU | Materials | CS | 0 | 46.71 | 45.8 | 2.33 | 0.76 | 7.19 | 9.72 | 1.124 | 1.383 | 4.16 |

No filler has news, 8-K filings, earnings entries or financials, so no filler can be a catalyst EP. QQQ is an ETF (index trend only) and is excluded from the universe.
