# Implementation status — reviewed follow-up for #194

The runtime now implements representative **retrospective** candidate sampling and durable
reports. This is still not completion of all amended 0030 requirements. The proposal's
requirements remain the target; no unchecked task is considered done merely because a
similarly named test exists. Historical evidence below is preserved for comparison.

| Capability | Implemented behavior and proof |
|---|---|
| BH59/BH60 candidate sample | `sampling.py`: deterministic SHA256 ordering, minimum two/cell, largest remainder, frozen IDs/pi/weights; independent (100,50,10)->(11,6,3) test |
| BH62 weights | weighted mean, inverse weighted CDF (type 7 for equal weights), weight-effective n, fractional-mass CVaR; .10/.30 with weights 2/1 gives 1/6 |
| BH46 dependence | circular whole-quarter bootstrap block 2, common seed/quarter axis, NULL inference below ten resolved quarters; replication of events within quarters does not narrow intervals |
| BH47 planning | m*=sum(n_q²)/N, ICC sensitivity table; 50/150 gives m*=125 and DE=2.24 at rho=.01 |
| BH44/BH42 execution | atomic bracket entry, missing entry abstains, missing triggered exit remains unresolved, funded unresolved debit retained beside realized legs |
| Quote timing | Massive uses the calendar's early close; new quote cache entries retain observed quote/ingestion timestamps and size; legacy timestamps explicitly unverified |
| Optimizers | Optuna >=5,<6; explicit 20 startup trials, independent TPE, NopPruner; fixed cost/dividend domains, grid truncation refused, duplicate attempts recorded, insufficient evidence unranked |
| BH25 holdout | selection loader does not fetch holdout option paths; regression spies on each constructed event |
| BH53/BH54 reservation | transactional SQLite write lock before exposure read; reserve chosen candidate before fetching, conservatively match observed quarters across run/name/hash; reopened exposures remain contaminated |
| BH56 retained inputs | normalized selection snapshots in the user run record; `--replay-run` reads them without providers and preserves sample/split; legacy rows without snapshots refused |
| BH57/BH64/BH65 reports | exact revision bytes committed before file writes; bundle index/sample/trials/SQL and <=500-row trade shards; deleted bundle repair tested byte for byte |
| BH68 feasibility | quarter callbacks, impossible event target and quote budget stop, saved partial report, no partial ranking or fixed-horizon inference |
| BH69 math | log-space mixture e-process and rational 463/456 known answer; eligibility/minimum quarters/unique checkpoints tested |

## Remaining gates (not claimed implemented)

- Current providers supply revised earnings and current frames. Strict mode refuses them;
  no point-in-time historical-data adapter, delisted frame or vintage archive was invented.
- Statistical success/futility monitoring is **not connected to collection**: a validated
  funded daily portfolio/quarter-return series, error-family/exposure ledger and resumable
  transactional checkpoints must come first. Neither event means nor bootstrap p-values
  substitute for that endpoint. `--monitor both` cannot make an early-success claim today.
- Metadata/Yahoo requests are not covered by the quote-request budget. A full transport-level
  shared request cap, estimate and interruption/resume remain open.
- Cross-run matching is conservative quarter overlap, not ticker/interval-level exposure;
  crashed holdout reservations stay spent (no clean reset), but explicit same-candidate
  recovery and distributed PostgreSQL/DuckDB reservation conformance remain open.
- Portfolio Sharpe/drawdown and aligned RC/DSR/PBO are now NULL instead of misleading event
  proxies. This keeps the evidence verdict inconclusive. The LEAN/Nautilus parity spike,
  funded daily ledgers and engine adoption decision are still open.
- Existing stored bracket v1/v2 keep their **entry-fill** offset convention (10), fixed
  S-11 contract, existing expiry rule and parameter space. The amended cutoff-offset 11,
  ATM/alternate-expiry/domain-envelope extension needs a new strategy kind/version; silently
  reinterpreting already stored strategies would invalidate prior runs.
- Survey nonresponse coverage is flagged at >10% weighted loss in the available frame;
  full issuer/sector/cap marginal diagnostics and historical-vintage representation are open.
- Snapshots and report revisions use JSON on `backtest_run.summary` (already user data,
  preserved by backup/cache clearing), rather than new normalized artifact tables/four ports.
- Reports retain the existing eleven analytical sections plus monitoring and reproducibility;
  final heading parity with the planning template remains a presentation task.

## Earlier implementation record (historical, superseded where stated above)


The spec documents in this change are the owner-amended plan of 2026-10-08 (commit
`e8409a5`, review in `docs/reviews/pr-193/`). A first implementation slice was built on
this branch at the same time, against the original plan (`a23a5ae`), and then corrected
for the two review findings it could fix cheaply. This file maps that slice to the amended
scenarios, so nobody reads the boxes in `tasks.md` (all still open) as wrong, or the code
as more than it is. `proposal.md` stays `status: proposed`.

## What exists

`sobres backtest strategy add|list|show|retire`, `run`, `holdout`, `sample-size`, `report`,
`runs`, `trades`; the `backtesting_strategies`, `backtest_run`, `backtest_trial` and
`backtest_trade` tables (migration 5, ten `param_N_name` / `param_N_value` pairs); the
pure harness under `src/sobres/core/backtest_lab/`; the Optuna adapter
(`src/sobres/solvers/optuna_tpe.py`, extra `sobres[backtest]`); the close-quote cache
(`src/sobres/data/options/quote_cache.py`, #179); the skill
`.claude/skills/backtest/SKILL.md`; and the all-sector universe.

## Scenario map

| Scenario | Status | Proof or gap |
|---|---|---|
| BH1, BH2, BH3, SR28 | done | `tests/cli/test_options.py::test_bh1_*`, `::test_bh2_*`, `tests/architecture/test_no_tech_default.py`, `tests/cli/test_options_scan_report.py::test_sr28_*`. BH3 is still a literal check outside the GICS and ETF tables; the amended spec prefers behavior tests. |
| BH5, BH6, BH31, BH32, BH33 | done | conformance suite, `tests/core/test_backtest_lab.py`, `tests/cli/test_backtest.py` |
| BH8, BH9, BH10, BH13, BH16, BH17, BH20, BH24, BH25, BH26, BH28, BH37 | done for the original wording | same test files; BH12 as "same analytical content, ids and times differ" |
| BH35 | partial | opens once per run; not shared across runs or renamed strategies (BH53, BH54 open) |
| BH41 | done | a stop or take-profit seen at a close fills at the next close (`test_take_profit_and_stop_are_close_evaluated`) |
| BH43 | done | as-is `min_ramp_points = none` (`test_as_is_keeps_negative_ramps_like_the_daily_report`) |
| BH42 | partial | unresolved events are counted and the report gives the all-debit-lost mean; no full loss-bound ledger |
| BH50 | partial | the search holds `fill` at ask/bid unless `--vary-costs`; only ask/bid trials rank best or enter the diagnostics; the as-is strategy is rescored at each other fill as `cost_sensitivity` |
| BH23, BH49 | partial | reality check, deflated Sharpe, PBO computed; not yet labelled descriptive for adaptive search |
| BH38, BH39, BH40 | not done | earnings use the calendar's latest version; cap, sector and index are today's (flagged `earnings-latest-version`, `index-as-of-today`, `cap-as-of-today`, `sector-as-of-today` in every report). This is the explicit retrospective mode, not strict mode. |
| BH44-BH48, BH51-BH72 | not done | stratified sampling, report bundles and SQL drill-down, sequential monitoring, shared holdout exposure, hard request ceiling, engine spike |

## Earlier real run (retrospective mode; old inferential numbers are superseded)

S&P 500 as of today, every sector, $5B-$200B, 2023-10-01 to 2026-09-30, 440 names, 5,193
confirmed events, 10 selection quarters and 2 held out (not opened). About 112,000 Massive
quote requests on the first pass; the v2 rerun made almost none (quote cache).

Strategy file v2 (`min_ramp_points = none`, triggers filled at the next close), run
`c7cb7f89a5c4`, report `runs/backtest/2026-09-30-bracket-call-v1-c7cb7f89.md`:

| | Resolved events | Mean return on debit (95% CI) | p25 / p50 / p75 / p95 | Per event |
|---|---|---|---|---|
| As-is, ask in, bid out | 2,476 | -12.5% (-16.3% to -8.7%) | -50.8% / -20.1% / +16.4% / +78.3% | -$207.42 |
| As-is at mid, cost sensitivity | 2,476 | +6.6% | -37.6% / -2.0% / +39.5% / +112.2% | |
| Best of 145 Optuna trials at ask and bid (#99) | 791 | -2.5% (-6.4% to +1.5%) | -25.7% / -5.4% / +16.8% / +62.0% | -$50.87 |

**Do not use the following old event-based diagnostics as valid evidence.**
Reality-check p 1.00, deflated Sharpe 0.00, PBO 0.37. Pilot sigma 53.5%, intraclass
correlation 0.036, design effect 9.8: 6,931 events for a 5% edge (1,733 for 10%); minimum detectable
edge at n = 2,476 is 8.4%. The spread is worth about 19 points per event.

Superseded reports, kept as history: `-58a4c826` and `-a367b8a9` (v1: zero ramp gate and
same-close triggers; the +50% take-profit edge there came from filling at the close that
revealed it) and `-94332e5d` (fill allowed to vary; the evidence for BH50).
