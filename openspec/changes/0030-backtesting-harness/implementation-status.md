# 0030 implementation status (first slice)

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

## First real run (retrospective mode)

S&P 500 as of today, every sector, $5B-$200B, 2023-10-01 to 2026-09-30, 440 names, 5,193
confirmed events, 10 selection quarters and 2 held out (not opened). About 112,000 Massive
quote requests on the first pass. Reports: `runs/backtest/2026-09-30-bracket-call-v1-*.md`.
These ran before the BH41 and BH43 fixes; rerun with version 2 of the strategy file.

| | Resolved events | Mean return on debit (95% CI) | p25 / p50 / p75 / p95 |
|---|---|---|---|
| As-is, ask in, bid out (`-58a4c826`) | 2,281 | -11.4% (-15.2% to -7.6%) | -49.3% / -19.5% / +17.8% / +78.7% |
| As-is at mid, cost sensitivity (`-a367b8a9`) | 2,290 | +7.4% | -35.7% / -0.4% / +39.9% / +111.8% |
| Best of 142 Optuna trials at ask and bid (`-a367b8a9`) | 598 | +0.1% (-5.6% to +5.9%) | -37.5% / -3.2% / +45.2% / +78.1% |

Pilot sigma 53.4%, intraclass correlation 0.032 over 10 quarters, design effect 8.2: about
5,800 events for a 5% edge. The earlier search report `-94332e5d` let the fill vary and is
kept only as the evidence for BH50.
