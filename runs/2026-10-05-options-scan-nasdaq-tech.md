---
date: 2026-10-05
project: jj
type: report
tags: [sobres, options, research]
---

# sobres options scan: Nasdaq-100 tech, 2026-10-05

Research run of the pre-earnings long-call strategy on sobres 2.4.0, installed with `pip install --upgrade sobres` (was 2.2.1). Paper sleeve only; the score is uncalibrated, so nothing it says is actionable yet.

## Bottom line

No candidates today. Of 9 admitted Nasdaq tech names, 4 have an earnings date close enough to show in the scan, and all 4 are ineligible. The other 5 report Oct 28-29 and enter the T-15..T-5 entry window over the next few sessions, so the next useful scan is **Wed Oct 7 or Thu Oct 8**.

## Universe (`sobres options universe`, defaults)

Defaults are already "Nasdaq tech": `--index nasdaq100`, sector Information Technology only, US listings, market cap $5B to $200B, earnings within 28 days.

- 54 Nasdaq-100 names report in the window. 35 are out on sector and 10 on the cap ceiling.
- **Admitted (9):** ADP $103B, CDNS $97B, FTNT $135B, MPWR $73B, MSTR $66B, NXPI $61B, ROP $36B, TER $69B, WDC $159B.
- **Out on the $200B ceiling:** AAPL, MSFT, ASML, INTC, KLAC, LRCX, PLTR, SNDK, STX, TXN. They hold the tightest, most crowded IV, which is why the ceiling exists. Run with `--no-cap-ceiling` to see them.

## Upcoming earnings for the 9 names

| Ticker | Release | Session | Date status | In scan today |
|---|---|---|---|---|
| ROP | Thu 10/22 | BMO | confirmed | yes, T-12 |
| CDNS | Mon 10/26 | AMC | confirmed (since 10/05 20:46 UTC) | yes, no entry |
| NXPI | Tue 10/27 | AMC | confirmed | yes, T-15 |
| TER | Tue 10/27 | AMC | estimated | yes, no entry |
| ADP | Wed 10/28 | BMO | confirmed | not yet (past T-15) |
| FTNT | Wed 10/28 | AMC | confirmed | not yet |
| MPWR | Thu 10/29 | AMC | estimated | skipped, provider error |
| MSTR | Thu 10/29 | AMC | estimated | not yet |
| WDC | Thu 10/29 | AMC | estimated | skipped, provider error |

## Scan result (`sobres options scan`, defaults)

$5,000 sleeve (5% of a $100k reference account), threshold 0.60 uncalibrated, training on the current regime since 2025-01-20.

| Ticker | Release | Entry | Status | Reason |
|---|---|---|---|---|
| ROP | 10/22 | T-12 | ineligible | insufficient_history, spread_wide |
| CDNS | 10/26 | none | ineligible | unconfirmed_at_cutoff |
| NXPI | 10/27 | T-15 | ineligible | insufficient_history, spread_wide |
| TER | 10/27 | none | ineligible | unconfirmed_at_cutoff |

What the reasons mean:
- **unconfirmed_at_cutoff:** the date was still an estimate at the data cutoff. CDNS confirmed later the same day, so it should pass this gate on the next run. TER is still an estimate.
- **spread_wide:** the call's bid-ask spread is over the $0.05 default (`--spread-max`).
- **insufficient_history:** too few prior events with usable quotes since 2025-01-20 to score the ramp.

Cost: 9,984 Massive requests and about an hour of wall time, including 15 minutes frozen while the Mac slept. MPWR and WDC were skipped as `provider_error` with no reason given; that is issue #180, below.

## Problems found and what was done

| # | Problem | Action |
|---|---|---|
| [#177](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/177) | Scan prints nothing for an hour at the default log level; looked hung, first run killed | Fixed in [PR #178](https://github.com/AI-Solutions-Lab-LLC/sobres/pull/178), **merged**. Interactive runs print `options: N%` to stderr every 10% |
| [#180](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/180) | Skipped names show `provider_error` with no error text | Fixed in [PR #181](https://github.com/AI-Solutions-Lab-LLC/sobres/pull/181), **merged** |
| [#182](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/182) | On Python 3.14, `--tickers A B` fails ("unexpected extra argument"); about 50 tests fail on 3.14, and CI never runs 3.14 | Fixed in [PR #183](https://github.com/AI-Solutions-Lab-LLC/sobres/pull/183), **merged**. 3.14 suite: 1883 passed |
| [#179](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/179) | No cache for Massive quotes: every run re-downloads all history (rerun of one name: 805 requests, 221 s) | Issue only. Needs a design for a closed-session quote cache |

Open data-API PRs at the start: none. The only open PR was Dependabot #176 (actions bump). Open data issues that predate this run: [#174](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/174) (Yahoo still needed for cap and sector with a Massive key) and [#169](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/169) (scan aborts on an adjusted OCC ticker). Neither hit this run.

## Decisions for JJ

1. **Python 3.14:** the fix is merged, but CI still does not test 3.14. Add it to the matrix, or cap `requires-python` below 3.14.
2. **Quote cache (#179):** worth doing before running the scan daily. Each run costs about 10k Massive requests.
3. **Local clone is stuck:** `My Drive/Projects/github/repos/AISL/sobres` is on a detached HEAD at `1e7fb47` with an unresolved conflict in `CHANGELOG.md`. Untouched. Resolve or reset it before the next local session there.
4. **Re-run Oct 7-8:** `sobres options scan` (run it in a terminal to get the new progress notes after the next release). Keep the Mac awake: `caffeinate -i sobres options scan`.
