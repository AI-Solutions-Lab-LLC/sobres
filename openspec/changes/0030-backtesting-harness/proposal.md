---
change: 0030-backtesting-harness
depends_on: [0018-pre-earnings-options-poc, 0028-daily-earnings-report, 0027-timeouts-and-index-universe, 0025-bounded-massive-options-reads]
status: proposed
---

# 0030. Named strategy backtesting with auditable evidence

Closes planning issue [#192](https://github.com/AI-Solutions-Lab-LLC/sobres/issues/192).
Planning PR: [#193](https://github.com/AI-Solutions-Lab-LLC/sobres/pull/193).
Implementation follows in a separate issue and one implementation PR; none of the new
commands or scenarios below are implemented by this documentation change.

## Outcome

Test the 0028 earnings bracketing-call idea against available history, show event-return
and portfolio-dollar distributions, and state when data or statistical power cannot answer
whether it makes money. Register a strategy name and immutable TOML version before testing.
Keep every attempted parameter set, execution assumption and unavailable observation auditable.

```bash
sobres backtest strategy add --file strategies/bracket-call-v1.toml
sobres backtest run bracket-call-v1 --start 2023-10-01 --index sp500 --dry-run
sobres backtest run bracket-call-v1 --start 2023-10-01 --index sp500 --seed 20261008
# Only after the baseline/capability report is useful:
sobres backtest run bracket-call-v1 --optimizer random --trials 100 --seed 20261008
# Optional adaptive exploration, never an automatic significance claim:
sobres backtest run bracket-call-v1 --optimizer optuna --trials 100 --seed 20261008
sobres backtest sample-size --run RUN_ID
sobres backtest holdout RUN_ID
```

These are proposed commands, not runnable acceptance evidence. A strict historical run may
correctly end with insufficient point-in-time earnings/universe data (exit 5). Explicit
`--data-mode retrospective` permits a biased research cohort, visibly labelled throughout;
it does not repair historical availability. Default two-quarter holdout results are
exploratory and cannot establish significance by resampling two quarters 10,000 times.

## Why

0018 already supplies contract selection, event/portfolio ledgers, calendar logic and
bootstrap primitives; 0028 supplies bracket/expiry/BS forecasting rules. What is missing is
a named, persisted experiment contract, reliable historical replay of the report idea,
distribution/power reporting and bounded reusable search. The daily report itself does not
trade and its revised-after-close membership cannot be copied into strict backtests.

All-sector eligibility increases candidate coverage, but cannot guarantee 500 resolved
events or enough independent observations. Under the original illustrative assumptions
(sigma .70, edge .05, 150 events/quarter, ICC .01), roughly 3,018 events / 21 quarters are
needed even by the normal planning approximation. Actual eligibility, historical vintages
and quote entitlements must be measured first; [research.md](research.md) records the basis.

## What changes

1. Admit all GICS sectors by default, preserving US listings and cap gates. Add `--sectors`;
   keep `--diversifier-sector` and `scan-report --all-sectors` as warning no-ops for one minor
   release. Explicit sector filters win. Daily index remains Nasdaq-100; backtests use S&P
   500. Update help, skills, generated API/UI and semantic default tests, not a text ban on
   the words Information Technology.
2. Introduce a pure `backtest_lab` strategy/view/replay boundary. Reuse existing 0018/0028
   math and accounting. The [optimizer/engine ADR](adr-001-optimizer-and-engine.md) selects
   Optuna as the adaptive search dependency, keeps simple random/grid baselines, and requires
   a small engine-reuse spike before expanding custom execution code.
3. Preflight historical quotes, expired contracts, earnings vintages, rate publication,
   dividends and warm-up coverage. Separate strict inputs from explicit retrospective
   research. Freeze manifests and bound all provider requests before any optimizer loop.
4. Specify causal entry and exit execution, fixed contract IDs, missing-exit loss bounds,
   corporate-action and quote rejection, bracket aggregation and BS forecast calibration.
   Stops observed at a close execute no earlier than the next close. Scheduled exits can
   execute at their precommitted close.
5. Store strategies, runs, attempts/trials, trades and supporting snapshots/equity/report
   revisions/exposure records behind four owned repository ports and conformance tests.
   Cache clearing cannot erase experiment evidence. Identical analytical inputs reproduce
   analytical hashes; the same stored report revision regenerates identical Markdown bytes.
6. Report mean/sd, p5/p25/p50/p75/p95, 95% season-cluster intervals when supported, an
   explicitly iid Wilson interval, risk/dollar statistics and uncertainty limitations.
   Keep event statistics separate from constrained portfolio results.
7. Compute planning power with unequal cluster sizes, selection-only pilot estimates,
   rho sensitivity and separate holdout counts. Fewer than ten quarters disables cluster
   inference under an explicit conservative product guard; no universal threshold is claimed.
8. Enforce purged/embargoed season splits and a persistent cross-run holdout exposure lock.
   Neither a renamed strategy nor a revised data fingerprint restores an already-seen test.
9. Keep trial 0 as-is. Fix ask/bid plus commissions during selection; other fills and dividend
   inclusion are sensitivity studies. Default is baseline only, then optional 100-attempt
   random search, then optional equal-budget Optuna TPE. Do not write a Bayesian optimizer.
10. Use aligned calendar portfolio returns for reality-check/DSR/PBO diagnostics. Explicitly
    label diagnostics on TPE-discovered candidates descriptive, since fixed-candidate tests
    do not calibrate adaptive search. Default output remains `research/inconclusive`.
11. Declare `backtest strategy add|list|show|retire`, `run`, `holdout`, `sample-size`, `report`,
    `runs`, `trades` in the registry. TOML names a built-in strategy; it never executes code.
12. Write collision-free versioned Markdown reports under `runs/backtest/` (or `--out`) and
    a `.claude/skills/backtest` workflow using real commands. A vault copy is only written
    when its destination is configured; otherwise the skill reports the local artifact.
13. Draw a frozen, seeded sample before expensive quotes: quarter × historical sector × cap
    strata, 150 candidate events per quarter, known inclusion probabilities and weights,
    no replacement of missing/losing events. Report frame-versus-sample coverage and restrict
    representativeness claims to that historical frame (design 14).
14. Render the checked-in [report-template.md](report-template.md) into versioned run
    directories, with Markdown sample/trial/trade appendices, indexes and read-only SQLite
    drill-down queries. SQLite and readable saved reports are both required outputs.
15. Monitor complete quarter batches and checkpoint progress. Default feasibility/futility
    stops can avoid pointless fetches; optional sequential evidence uses predeclared bounded
    betting processes on one frozen unseen candidate, never repeated ordinary p-value peeking
    or early-quarter pruning of optimizer trials (design 16).

## Defaults and delivery

[questions.md](questions.md) resolves Q1–Q6 and the additional review decisions with reasons.
[design.md](design.md) is the implementation contract;
[tasks.md](tasks.md) supplies bounded work items and proofs. The ADR documents maintained
alternatives and explicit conditions for changing the engine recommendation. Planning
estimates are in [research.md](research.md), distinguished from measured runtime/data facts.

Implementation begins with coverage and engine-fit probes, then one deterministic baseline,
then reports/storage, then optimization. Do not make a successful profitability result or a
minimum real trade count a prerequisite for declaring the software truthful and complete.
Before implementation, verify merged planning ancestry and reconcile/ archive predecessor
0018/0028 deltas so MODIFIED requirements have canonical targets.

## Non-goals

- Live/paper order routing or recommendation promotion.
- Intraday market microstructure or guaranteed fills at a stop/target level.
- Historical universe reconstruction or invented earnings vintages. Those require real data.
- Dividend-aware American pricing; inclusion alone does not supply valid IV/ramp features.
- Replacing frozen `options backtest`/`sweep` behavior or forcing a new external engine.
- Parallel/distributed optimization, custom Bayesian search, or resumable TPE state in v1.
- Calibrated significance for a complete adaptive-search procedure; nested refits/bootstrap
  replay are future work. DSR/PBO alone do not make the default small holdout conclusive.

## Risks

- Historical earnings revisions may be missing even with working credentials. Strict replay
  can have zero eligible events; a capability/coverage report must expose that early.
- Three prior ramps consume warm-up history and quote budget. A 1,500-event two-leg baseline
  needs 6,000 entry/exit contract-session lookups before other reads or cache savings.
- Many names share quarter shocks and repeat across quarters. More trades are not necessarily
  more independent information; show cluster count and dependence sensitivity.
- Local exposure records cannot detect a deleted database or unreported external experiments.
- Optional libraries evolve. Pin compatible major versions, record exact dependencies and
  test adapter conformance; do not promise seed reproducibility across versions.
