# Bracket-call strategy assessment — 10 October 2026 UTC

**The available evidence is unfavorable at ask/bid execution costs. It does not establish a profitable strategy.** The new sampled run is incomplete; the larger historical ledger also loses money. Neither result is independent confirmation.

Implementation: `012be3d` on PR #193. Original reviewed implementation: `806ea805767149937e8d7bbe51ad64cbe806115e`. Strategy: stored `bracket-call-v1` version 2, no minimum-ramp gate, both bracket calls, S-11 report/contract selection, S-10 entry fill, S-1 scheduled exit, dividends excluded, one contract per leg, $0.65 per contract side. Existing stored versions retain their entry-fill-offset convention.

## Completed historical ledger audit

Command: `sobres backtest report c7cb7f89a5c4 --out /tmp/sobres-0030-audit --format json`.
This recalculates statistics from previously stored trades; it does **not** re-execute those trades against newly verified historical quotes. The original database was copied with SQLite's online backup API; the owner's database was not changed.

| Measure | Result |
|---|---:|
| Selection quarters | 10 |
| Candidate events / resolved / unresolved / excluded | 4,291 / 2,476 / 60 / 1,755 |
| Baseline mean return on debit, ask in / bid out | **−12.5%** |
| Exploratory 95% interval, whole-quarter blocks of length 2 | **−18.4% to −7.1%** |
| Median / p25 / p75 / p95 | −20.1% / −50.8% / +16.4% / +78.3% |
| Unweighted win rate | 35.7% |
| Average profit per resolved event | **−$207.42** |
| Profit factor | 0.60 |
| Same baseline at midpoint, a cost sensitivity | **+6.6%** |
| Best eligible stored trial under the corrected ranking, #83 | **−3.6%**, 848 resolved events |
| #83 exploratory interval / average dollars | −7.1% to −0.2% / −$67.82 |

The spread/cost assumption changes the baseline mean by about **19.1 percentage points**. Midpoint profitability is not evidence that those fills were executable. The corrected eligibility gate disqualifies trials with unresolved events; the earlier report's winner #99 is no longer the eligible winner. Re-ranking an adaptive search is descriptive and is not an out-of-sample test.

The old event-level confidence intervals and RC/DSR/PBO numbers should not be used as inferential evidence. The new interval is wider because whole earnings quarters move together. Portfolio Sharpe, drawdown and multiplicity diagnostics are unavailable without funded, aligned daily portfolio returns. These are event-debit returns, not returns on a trading account.

Planning from the baseline gives approximately 6,972 events for a 5% mean edge under its fitted ICC/design effect, versus 2,476 resolved. That is an approximate planning calculation, with an unstable ICC from only ten quarters; the report also shows assumed-ICC sensitivities. The two untouched quarters cannot satisfy the ten-quarter inference guard.

## New representative-sample CLI run

```bash
sobres backtest run bracket-call-v1 --version 2 \
  --start 2023-10-01 --end 2026-09-30 \
  --data-mode retrospective --sample-per-quarter 150 \
  --max-requests 1000 --resamples 10000 --out runs/backtest --format json
```

The loader selected 150 candidates per selection quarter before inspecting option outcomes, with quarter/sector/cap allocation and recorded probabilities. It stopped at **exactly 1,000 option quote requests**, after attempting 225 candidates. The 8,109 quote-cache hits did not spend the quote budget. Metadata/Yahoo requests are outside this cap and are not claimed to be zero or bounded by it. Collection took approximately 14 minutes 44 seconds including metadata/warm-up.

- Source run: [681d56ce9503](2026-10-10--bracket-call-v1--v2--681d56ce9503/README.md), collected while the follow-up was in progress.
- Replay during verification: [bc1f6288e588](2026-10-10--bracket-call-v1--v2--bc1f6288e588/README.md).
- Replay at committed implementation `012be3d`: [2875cc792b60](2026-10-10--bracket-call-v1--v2--2875cc792b60/README.md), **zero provider requests**, identical event means/counts.

| Measure | Partial result |
|---|---:|
| Predeclared selection sample | 1,500 candidates |
| Candidates after embargo purge | 1,494 |
| Resolved / unresolved / excluded or uncollected | 126 / 1 / 1,367 |
| Weighted / unweighted mean return on debit | **−21.0% / −21.2%** |
| Weighted average profit per resolved event | −$248.88 |
| Weighted resolved-frame coverage | 8.5% |
| Confidence interval, p-value, ranking objective | **Unavailable** |
| Status / verdict | `request_budget_exhausted` / `research/inconclusive` |

Only the first quarter completed before the second quarter exhausted the budget. **Do not generalize −21.0% to the full planned period**: most of the sample is still uncollected. The report retains those candidates rather than replacing them with easy-to-fetch names. Missing pre-listing history and an adjusted DHR contract parsing failure remain exclusions. No holdout was opened.

## What this says about the strategy

The larger historical ledger is unfavorable under the stated executable-price assumption, and the partial new run does not contradict it. The evidence does not justify treating the strategy as profitable. Validate quote freshness, contract adjustments and achievable spreads before spending more on parameter search. Keep midpoint fills as a sensitivity rather than choosing them to make results profitable.

Historical index/cap/sector vintages and earnings revisions remain unavailable from the current loader. Current membership introduces survivorship bias; survey weights cannot fix absent historical names. Legacy quote timestamps cannot be audited. The fresh run's retained inputs were collected before the timestamp-cache follow-up, so its replay remains explicitly unverified on that dimension. Strict mode refuses this evidence instead of labeling it point-in-time.

Feasibility and quote-budget stopping work and save partial reports. The tested anytime-valid e-process is **not yet connected to live collection**: it requires a funded quarterly portfolio endpoint, error/exposure ledger and checkpoint recovery. Ordinary p-values never trigger stopping. See the [implementation status](../../openspec/changes/0030-backtesting-harness/implementation-status.md) for all remaining gates; the complete amended OpenSpec is not finished.

## Reproduce without another download

With the isolated database retained at `/tmp/sobres-0030-live.db`:

```bash
SOBRES_DB_URL=sqlite:////tmp/sobres-0030-live.db sobres backtest run bracket-call-v1 \
  --version 2 --replay-run 681d56ce9503 --data-mode retrospective \
  --resamples 10000 --out runs/backtest --format json
SOBRES_DB_URL=sqlite:////tmp/sobres-0030-live.db sobres backtest report 2875cc792b60
```

The database is local and is not committed. Each bundle includes `queries.sql` with read-only, bound-run/trial queries. Full historical audit output, including the 147-trial ledger export, is retained locally under `/tmp/sobres-0030-audit/`; that 184 MB legacy export is not duplicated in Git.

Research only. No orders, portfolio positions, settings, merge or release were changed.
