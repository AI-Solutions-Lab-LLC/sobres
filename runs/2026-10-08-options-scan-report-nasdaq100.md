---
date: 2026-10-08
project: jj
type: report
tags: [sobres, options, research, scan-report]
---

# sobres options scan-report: Nasdaq-100, 2026-10-07 report

First live run of `options scan-report` (0028), from the PR #188 branch at sobres 2.5.0, with
the Massive and FRED keys of the pip-installed sobres and a scratch database. Built on
Thu 2026-10-08 at about 10:10 New York, before that day's close, so the default run date is
the last closed session, **Tue 2026-10-07**. Research only: nothing here is a trade.

## Bottom line

One row. **ROP** (Roper, BO Thu 2026-10-22) is priced on both sides of the money; no strike
equals the 358.57 close, so ATM is blank by rule. The file matched the owners' `Book1.csv`
header rows byte for byte, held as many rows as the JSON, and every price and IV matched an
independent SciPy recomputation to 1e-6.

| Ticker | Release | Close | Expiry | Largest ITM (mid, IV, target IV, target) | Smallest OTM (mid, IV, target IV, target) |
|---|---|---|---|---|---|
| ROP | BO 2026-10-22 | 358.57 | 2026-11-20 | 350 C: 20.35, 0.2904, 0.3197, 18.79 | 360 C: 16.75, 0.3248, 0.3541, 14.88 |

Target date 2026-10-21 close (the session before the 10-22 reaction session). Rate: FRED DTB3
observed 2026-10-06, 4.14% simple, 4.06% continuous. ROP's ramp is the median of +2.92, +5.03
and +1.88 IV points (Oct 2025, Jan 2026, Apr 2026 releases, IVs inverted from Massive mids);
its July 2026 window held an ex-dividend date, so it needed a vendor IV Massive does not send
and was skipped. ROP's next ex-date projects to 2027-01-03, after expiry, so no `Dividend`.

## Commands

```bash
sobres --version                       # 2.5.0 (editable install of the PR branch)
sobres doctor                          # every options, Massive, FRED and yfinance line ok
sobres options scan-report --out <dir> --format json          # the default run
sobres options scan-report --as-of 2026-10-07 --out <dir>     # exit 2: file exists, names --overwrite
sobres options scan-report --as-of 2026-10-07 --no-cap-ceiling --out <dir> --format json
sobres options scan-report --as-of 2026-10-07 --index sp500 --no-cap-ceiling --out <dir> --format json
```

Defaults: `--index nasdaq100`, Information Technology, US listings, cap $5B to $200B,
`--regime-start 2025-01-20`. Wall time 20 s for the default run, about 30 s for the wider ones.

## Universe and coverage (default run)

Nasdaq-100 events whose reaction session is 2026-10-22 (releases window 10-16 to 11-01, then
filtered by report date): 7 names. Out on sector: 4 (CMCSA, CSX, HON, TSLA). Out on
the $200B ceiling: LRCX and TXN (both AC 2026-10-21). No event was skipped as unconfirmed or
session-unknown.

## Wider runs

- `--no-cap-ceiling`: adds LRCX (325 C and 330 C priced; IV 0.5505 and 0.5595; median ramp
  +7.68 points) and TXN (`Insufficient History`: every one of its last seven earnings windows
  held an ex-dividend date, and Massive quotes carry no vendor IV, so no prior event can be
  measured).
- `--index sp500 --no-cap-ceiling`: the same two IT rows; six names out on sector and four
  events skipped as unconfirmed.

## Problems found and fixed in the PR

- **ROP was missing from the first run.** Massive keeps one version per event and re-stamped
  ROP's `available_at` to 19:30 New York on 10-07, after that day's close. A cutoff at the run
  date's close would have dropped ROP from every report. The report now takes release dates
  as known when it is built (never earlier than the close), names such rows in
  `coverage.revised_after_close` and the header, and the spec carries this as SR27.
- **Half-cent mids.** 24.125 printed as 24.12 (round half to even). File prices and IVs now
  round half up: 24.13.
- **yfinance's declared ex-date is a day early** (MSFT 2026-08-20 reads as 2026-08-19 in
  `Ticker.calendar`). A declared date also covers the day after it.

## Next

Run after 16:30 New York each weekday (`docs/INSTALLATION.md`, "The daily report"). The
10-08 report needs the 10-08 close. TXN-style dividend payers will stay on
`Insufficient History` until a vendor IV or a dividend-aware pricer exists (design section 11).
