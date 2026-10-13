---
date: 2026-10-13
project: jj
type: report
tags: [sobres, options, research, scan-report]
---

# sobres options scan-report: whole US market, 2026-10-12 report

The 2026-10-12 report (reaction session 2026-10-27, target date the 2026-10-26 close), built
2026-10-13 before the open from the 0029 branch (PR #191, sobres 2.7.0), so the result is the
new Options Scanner workbook rather than the CSV. Same scope as the 2026-10-07 run: every
US-listed symbol on the calendar. Research only: nothing here is a trade.

Rows are ranked by **projected return** = Target Call Price / Call Price - 1 of each name's best
call: the change in the call's value to the 10-26 close **if the stock does not move** and its
IV rises by the name's median pre-earnings ramp. It is one scenario, not a probability of profit.

## Bottom line

- 36 min 41 s, exit 0. 82 rows (4 more names were out as not US-listed), 268
  events skipped as unconfirmed, 12 rows built on release dates published after the 10-12 close.
- 45 rows rank; **7 project a gain**. As on 10-07, most names lose to ten sessions of decay.
- The cleanest positive is **ITRI 2026-11-20 90 C** (+17.6%, BO 10-27): a 3.60/4.10 quote and
  three inverted ramps (+31.8, +19.1, -0.4 IV points, median 19.1).
- **CNC 2026-11-13 68 C** leads at +47.0% on a 3.30/4.10 quote, but its median ramp is 43.5 IV
  points (ramps +43.5, +50.0, +4.0), which pushes the target IV to 0.92. One very large prior
  ramp drives most of it.
- CLW (0.10/1.20), RMBS (6.30/10.50), DORM (3.80/7.50), SPGI (9.00/17.50) and CTS (1.90/6.00)
  rank on wide quotes. Their mids, and so their IVs and projected returns, are noise.
- AGYS and BLX ended as `Provider Error` after Massive 502s that retries did not clear.

## Command

```bash
SOBRES_DB_URL=sqlite:///<copy of the local db> sobres options scan-report \
  --index all --all-sectors --no-cap-ceiling --cap-min 1 --out <dir> --format json
sobres options position tracker --out <dir> --format json
```

The run used a copy of the local database so the 2.7.0 migration (schema 6) did not touch the
installed 2.5.0's file. Rate: FRED DTB3 observed 2026-10-08, 4.06% continuous.

Files: [`2026-10-12 - Options Scanner - all-symbols.xlsx`](options-scan-report/2026-10-12%20-%20Options%20Scanner%20-%20all-symbols.xlsx)
and its JSON; [`2026-10-12 - Position Tracker.xlsx`](options-scan-report/2026-10-12%20-%20Position%20Tracker.xlsx)
(no open paper positions, so headers only).

## Coverage

Rows 82. Excluded 42: Insufficient History 28, Dividend 6 (GLW, HLT, SHW, TRU, UPS, XYL),
Dividend Data Unavailable 1 (NVS), Provider Error 2 (AGYS, BLX), No Quote: Smallest OTM 5
(CTS, BRX, VLRS, CTOS, CBU, which still rank on their Largest ITM call). Universe exclusions:
not_us_listed 4.

## Top 15 by projected return

| Rank | Ticker | Release | Best call | Bid/Ask | Mid | Target | Projected return | Call IV → Target IV |
|---|---|---|---|---|---|---|---|---|
| 1 | CNC | BO 2026-10-27 | CNC 2026-11-13 68 C | 3.30/4.10 | 3.70 | 5.44 | +47.0% | 0.489 → 0.923 |
| 2 | CLW | AC 2026-10-26 | CLW 2026-11-20 20 C | 0.10/1.20 | 0.65 | 0.81 | +25.0% | 0.447 → 0.641 |
| 3 | RMBS | AC 2026-10-26 | RMBS 2026-11-20 105 C | 6.30/10.50 | 8.40 | 10.32 | +22.8% | 0.724 → 1.073 |
| 4 | ITRI | BO 2026-10-27 | ITRI 2026-11-20 90 C | 3.60/4.10 | 3.85 | 4.53 | +17.6% | 0.476 → 0.667 |
| 5 | DORM | AC 2026-10-26 | DORM 2026-11-20 125 C | 3.80/7.50 | 5.65 | 6.19 | +9.5% | 0.408 → 0.550 |
| 6 | SPGI | BO 2026-10-27 | SPGI 2026-11-13 415 C | 9.00/17.50 | 13.25 | 14.51 | +9.5% | 0.273 → 0.397 |
| 7 | CTS | BO 2026-10-27 | CTS 2026-11-20 55 C | 1.90/6.00 | 3.95 | 4.02 | +1.8% | 0.418 → 0.537 |
| 8 | BRX | AC 2026-10-26 | BRX 2026-11-20 25 C | 2.00/3.20 | 2.60 | 2.60 | -0.2% | 0.195 → 0.270 |
| 9 | PYPL | BO 2026-10-27 | PYPL 2026-11-13 56 C | 2.05/4.25 | 3.15 | 3.08 | -2.2% | 0.438 → 0.569 |
| 10 | VLRS | AC 2026-10-26 | VLRS 2026-11-20 5 C | 0.95/1.70 | 1.32 | 1.30 | -2.2% | 0.564 → 0.616 |
| 11 | CINF | AC 2026-10-26 | CINF 2026-11-20 165 C | 5.10/6.80 | 5.95 | 5.80 | -2.5% | 0.236 → 0.291 |
| 12 | CDNS | AC 2026-10-26 | CDNS 2026-11-13 345 C | 19.40/23.10 | 21.25 | 20.69 | -2.6% | 0.441 → 0.569 |
| 13 | LECO | BO 2026-10-27 | LECO 2026-11-20 250 C | 16.40/19.70 | 18.05 | 17.53 | -2.9% | 0.344 → 0.415 |
| 14 | CTOS | AC 2026-10-26 | CTOS 2026-11-20 7.5 C | 1.00/2.85 | 1.93 | 1.85 | -3.9% | 0.658 → 0.692 |
| 15 | MRP | BO 2026-10-27 | MRP 2026-11-20 20 C | 2.10/3.30 | 2.70 | 2.58 | -4.5% | 0.401 → 0.433 |

## Problems hit

- Massive answered 502 on several reads. Retries cleared all but AGYS and BLX.
- The workbook's IV columns are 7.2 to 8.6 characters wide, sized by the owner for the old
  `0.45` display. In LibreOffice, `48.85%` and anything over 100% shows as `###` at that
  width. The 0029 spec keeps the widths as designed (owner decision X6), so this needs the
  owner's call: widen H, I, M, N, R and S to about 9.5 in the template, or keep them.

## Next

- Merge PR #191, then the installed sobres writes these workbooks for daily runs.
- Rerun after the 10-13 close for the 10-13 report.
