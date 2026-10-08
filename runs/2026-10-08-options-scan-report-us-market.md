---
date: 2026-10-08
project: jj
type: report
tags: [sobres, options, research, scan-report]
---

# sobres options scan-report: whole US market, 2026-10-07 report

Two full-market runs of the 2026-10-07 report (reaction session 2026-10-22, target date the
2026-10-21 close), built 2026-10-08 from the PR #188 branch with the installed keys. Research
only: nothing here is a trade.

Rows are ranked by **projected return** = Target Call Price / Call Price - 1 of each name's best
call (SR29): the change in the call's value to the 10-21 close **if the stock does not move**
and its IV rises by the name's median pre-earnings ramp. It is one scenario, not a probability
of profit.

## Bottom line

- The every-symbol run took 25 min 26 s (exit 0) for 99 confirmed events: 96 rows, 3 non-US
  names out. 48 rows rank; **2 project a gain**. Most names lose to 10 sessions of time decay.
- **MOH 2026-11-20 195 C** (+3.7%, AC 10-21): a 14.80/16.10 quote and three inverted ramps
  (+23.7, +10.7, +14.4 IV points). The only clean positive.
- **EPRT 2026-11-20 25 C** (+37.1%) is not trustworthy: its quote is 0.15 bid / 1.65 ask, so
  the 0.90 mid and its 0.24 IV are noise (the 22.5 C beside it implies 0.55), and its prior
  ramps were measured on 30-strike calls far out of the money.
- 47 rows were built on release dates published after the 10-07 close (SR27), CMCSA ended as
  `Provider Error`, and 68 events were skipped as unconfirmed.

## every US-listed symbol (`--index all --all-sectors --no-cap-ceiling --cap-min 1`)

File: [`2026-10-07-options-scan-report-all-symbols.csv`](options-scan-report/2026-10-07-options-scan-report-all-symbols.csv). Rows 96 (51 excluded: Insufficient History 39, Dividend 7, Dividend Data Unavailable 1, Provider Error 1, No Quote: Smallest OTM 3); skipped as unconfirmed 68; universe exclusions not_us_listed 3.

| Rank | Ticker | Release | Best call | Mid | Target | Projected return | Call IV → Target IV |
|---|---|---|---|---|---|---|---|
| 1 | EPRT | AC 2026-10-21 | EPRT 2026-11-20 25 C | 0.90 | 1.23 | +37.1% | 0.243 → 0.413 |
| 2 | MOH | AC 2026-10-21 | MOH 2026-11-20 195 C | 15.45 | 16.03 | +3.7% | 0.545 → 0.689 |
| 3 | CBRE | BO 2026-10-22 | CBRE 2026-11-20 130 C | 5.75 | 5.71 | -0.6% | 0.362 → 0.440 |
| 4 | IIIN | BO 2026-10-22 | IIIN 2026-11-20 25 C | 5.10 | 5.03 | -1.4% | 0.483 → 0.563 |
| 5 | FULT | AC 2026-10-21 | FULT 2026-11-20 20 C | 2.38 | 2.34 | -1.4% | 0.298 → 0.355 |
| 6 | VLY | BO 2026-10-22 | VLY 2026-11-20 13 C | 0.30 | 0.29 | -2.5% | 0.274 → 0.330 |
| 7 | ORI | BO 2026-10-22 | ORI 2026-11-20 35 C | 3.20 | 3.11 | -2.8% | 0.245 → 0.280 |
| 8 | MEDP | AC 2026-10-21 | MEDP 2026-11-20 600 C | 48.55 | 46.80 | -3.6% | 0.525 → 0.615 |
| 9 | BPOP | BO 2026-10-22 | BPOP 2026-11-20 155 C | 6.65 | 6.33 | -4.8% | 0.271 → 0.317 |
| 10 | NTST | AC 2026-10-21 | NTST 2026-11-20 15 C | 2.95 | 2.80 | -5.1% | 0.679 → 0.733 |
| 11 | EGP | AC 2026-10-21 | EGP 2026-11-20 190 C | 6.65 | 6.26 | -5.9% | 0.217 → 0.251 |
| 12 | PKG | AC 2026-10-21 | PKG 2026-11-20 220 C | 14.30 | 13.41 | -6.2% | 0.301 → 0.335 |
| 13 | OII | AC 2026-10-21 | OII 2026-11-20 40 C | 5.55 | 5.19 | -6.5% | 0.545 → 0.584 |
| 14 | ESI | AC 2026-10-21 | ESI 2026-11-20 38 C | 1.88 | 1.74 | -7.1% | 0.409 → 0.469 |
| 15 | GSBC | AC 2026-10-21 | GSBC 2026-11-20 75 C | 5.00 | 4.64 | -7.2% | 0.292 → 0.318 |
| 16 | FR | AC 2026-10-21 | FR 2026-11-20 55 C | 4.35 | 4.03 | -7.4% | 0.274 → 0.282 |
| 17 | ROP | BO 2026-10-22 | ROP 2026-11-20 350 C | 20.35 | 18.79 | -7.6% | 0.290 → 0.320 |
| 18 | BCS | BO 2026-10-22 | BCS 2026-11-20 22 C | 1.80 | 1.65 | -8.4% | 0.364 → 0.386 |
| 19 | KNX | AC 2026-10-21 | KNX 2026-11-20 62.5 C | 4.45 | 4.07 | -8.5% | 0.412 → 0.453 |
| 20 | BFH | BO 2026-10-22 | BFH 2026-11-20 97.5 C | 6.10 | 5.58 | -8.5% | 0.418 → 0.465 |
| 21 | BMI | BO 2026-10-22 | BMI 2026-11-20 120 C | 10.55 | 9.58 | -9.2% | 0.462 → 0.495 |
| 22 | HBAN | BO 2026-10-22 | HBAN 2026-11-20 15 C | 0.85 | 0.77 | -9.6% | 0.337 → 0.367 |
| 23 | CASH | AC 2026-10-21 | CASH 2026-11-20 70 C | 5.05 | 4.54 | -10.1% | 0.426 → 0.459 |
| 24 | DOV | BO 2026-10-22 | DOV 2026-11-20 185 C | 9.85 | 8.81 | -10.6% | 0.285 → 0.303 |
| 25 | SPOT | BO 2026-10-22 | SPOT 2026-11-06 510 C | 33.52 | 29.97 | -10.6% | 0.517 → 0.629 |
| 26 | LOB | AC 2026-10-21 | LOB 2026-11-20 30 C | 5.40 | 4.82 | -10.8% | 0.578 → 0.499 |
| 27 | WH | AC 2026-10-21 | WH 2026-11-20 70 C | 4.95 | 4.41 | -10.9% | 0.347 → 0.360 |
| 28 | PCG | BO 2026-10-22 | PCG 2026-11-06 12.5 C | 0.78 | 0.69 | -11.0% | 0.399 → 0.471 |
| 29 | HON | BO 2026-10-22 | HON 2026-11-06 205 C | 10.55 | 9.36 | -11.2% | 0.350 → 0.417 |
| 30 | FAF | AC 2026-10-21 | FAF 2026-11-20 60 C | 3.55 | 3.14 | -11.6% | 0.311 → 0.324 |
| 31 | CSX | AC 2026-10-21 | CSX 2026-11-06 46 C | 2.17 | 1.92 | -11.6% | 0.301 → 0.354 |
| 32 | CCI | AC 2026-10-21 | CCI 2026-11-20 67.5 C | 4.20 | 3.70 | -11.8% | 0.329 → 0.341 |
| 33 | GL | AC 2026-10-21 | GL 2026-11-20 160 C | 8.60 | 7.55 | -12.2% | 0.273 → 0.280 |
| 34 | GTY | AC 2026-10-21 | GTY 2026-11-20 27.5 C | 2.70 | 2.36 | -12.5% | 0.669 → 0.707 |
| 35 | ARGX | BO 2026-10-22 | ARGX 2026-11-20 920 C | 56.85 | 49.52 | -12.9% | 0.382 → 0.399 |
| 36 | LMT | BO 2026-10-22 | LMT 2026-11-06 495 C | 21.60 | 18.49 | -14.4% | 0.316 → 0.365 |
| 37 | LRCX | AC 2026-10-21 | LRCX 2026-11-06 325 C | 24.12 | 20.53 | -14.9% | 0.551 → 0.627 |
| 38 | LBRT | AC 2026-10-21 | LBRT 2026-11-20 19 C | 2.00 | 1.69 | -15.3% | 0.638 → 0.639 |
| 39 | FSV | BO 2026-10-22 | FSV 2026-11-20 125 C | 6.95 | 5.88 | -15.4% | 0.314 → 0.313 |
| 40 | WSBC | AC 2026-10-21 | WSBC 2026-11-20 35 C | 2.90 | 2.45 | -15.4% | 0.388 → 0.363 |
| 41 | LUV | AC 2026-10-21 | LUV 2026-11-06 41 C | 2.81 | 2.33 | -17.1% | 0.484 → 0.529 |
| 42 | TCBI | AC 2026-10-21 | TCBI 2026-11-20 90 C | 4.25 | 3.51 | -17.5% | 0.290 → 0.286 |
| 43 | NDAQ | BO 2026-10-22 | NDAQ 2026-11-06 91 C | 3.65 | 2.96 | -19.0% | 0.277 → 0.297 |
| 44 | UNP | BO 2026-10-22 | UNP 2026-11-06 270 C | 12.45 | 10.05 | -19.3% | 0.292 → 0.302 |
| 45 | AAL | BO 2026-10-22 | AAL 2026-11-06 12.5 C | 0.92 | 0.74 | -19.8% | 0.477 → 0.485 |
| 46 | PHM | BO 2026-10-22 | PHM 2026-11-06 112 C | 5.70 | 4.45 | -22.0% | 0.404 → 0.428 |
| 47 | TSLA | AC 2026-10-21 | TSLA 2026-11-06 375 C | 20.80 | 16.22 | -22.0% | 0.422 → 0.440 |
| 48 | DOW | BO 2026-10-22 | DOW 2026-11-06 27 C | 1.90 | 1.31 | -31.3% | 0.444 → 0.350 |

Unranked (48): BANR (Insufficient History), BBT (Insufficient History), BDN (Dividend), CVBF (Insufficient History), EGBN (Insufficient History), FRME (Insufficient History), GGG (Insufficient History), HBNC (Insufficient History), HXL (Insufficient History), IBM (Insufficient History), KALU (Insufficient History), MMLP (Insufficient History), OSBC (Insufficient History), PNFP (Insufficient History), ROL (Insufficient History), RS (Insufficient History), SAP (Dividend Data Unavailable), SEIC (Dividend), SLG (Insufficient History), SON (Insufficient History), SSB (Insufficient History), TCBX (Insufficient History), TXN (Insufficient History), URI (Dividend), WCN (Insufficient History), WDFC (Insufficient History), WFRD (Insufficient History), AMBP (Insufficient History), BX (Insufficient History), CIVB (Insufficient History), CMCSA (Provider Error), CNOB (Insufficient History), CRS (Insufficient History), DGX (Insufficient History), FBP (Insufficient History), HFWA (Insufficient History), KRNY (Insufficient History), LAZ (Insufficient History), LNN (Dividend), MSM (Insufficient History), NOK (Insufficient History), NSC (Insufficient History), PG (Insufficient History), R (Dividend), SBFG (Insufficient History), SNA (Dividend), STBA (Insufficient History), VLO (Dividend).

## the whole earnings calendar, default universe (`--index all`)

File: [`2026-10-07-options-scan-report-index-all.csv`](options-scan-report/2026-10-07-options-scan-report-index-all.csv). Rows 2 (1 excluded: Insufficient History 1); skipped as unconfirmed 71; universe exclusions sector_excluded 89, cap_below_band 1, cap_above_band 4, not_us_listed 3.

| Rank | Ticker | Release | Best call | Mid | Target | Projected return | Call IV → Target IV |
|---|---|---|---|---|---|---|---|
| 1 | ROP | BO 2026-10-22 | ROP 2026-11-20 350 C | 20.35 | 18.79 | -7.6% | 0.290 → 0.320 |

Unranked (1): NOK (Insufficient History).
