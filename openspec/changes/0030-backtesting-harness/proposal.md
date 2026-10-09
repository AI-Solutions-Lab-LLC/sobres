---
change: 0030-backtesting-harness
depends_on: [0018-pre-earnings-options-poc, 0028-daily-earnings-report, 0027-timeouts-and-index-universe, 0025-bounded-massive-options-reads]
status: implemented
---

# 0030. Deterministic backtesting harness: named strategies, statistical reports, SQLite persistence

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/192 (planning).
Predecessors: [0018](../0018-pre-earnings-options-poc/) (purged season splits, block bootstrap,
White reality check, event ledger), [0028](../0028-daily-earnings-report/) (the bracketing-call
report and its Black-Scholes target price). Prerequisite fix: issue #179 (Massive quote cache).
Open owner questions: [questions.md](questions.md).

## Outcome

One command family tests any named strategy against history, the same way every time, and
says how much money it would have made, how sure we can be, and whether we tested enough
trades to know.

```bash
$ sobres backtest strategy add strategies/bracket-call-v1.toml
$ sobres backtest run bracket-call-v1 --start 2023-10-01 --end 2026-09-30 --index sp500 \
      --optimizer optuna --trials 200 --out runs/backtest
```

First real run (2026-10-08, task D1-D3; reports in `runs/backtest/`): 440 S&P 500 names in
every sector, 5,193 confirmed events from 2023Q4 to 2026Q3, 10 selection seasons and 2 held
out, about 112,000 Massive quote requests on the first pass and none on reruns.

| | Resolved events | Mean return on debit (95% CI) | p25 / p50 / p75 / p95 | Expected profit per event |
|---|---|---|---|---|
| As-is strategy, ask in and bid out | 2,281 | -11.4% (-15.2% to -7.6%) | -49.3% / -19.5% / +17.8% / +78.7% | -$190.56 |
| As-is strategy at mid (cost sensitivity) | 2,290 | +7.4% | -35.7% / -0.4% / +39.9% / +111.8% | |
| Best of 142 Optuna trials at ask and bid | 598 | +0.1% (-5.6% to +5.9%) | -37.5% / -3.2% / +45.2% / +78.1% | +$1.50 |

The as-is trade loses about 11% of its debit per event once it pays the spread; the spread
alone is worth about 19 points. The best searched setting breaks even and fails the
reality check (p = 0.97) and the deflated Sharpe test. With sigma 53% and intraclass
correlation 0.03 (design effect 8.2), detecting a 5% edge takes about 5,800 events.



Every strategy has a **name before it is tested**. The name, a long description, the full
strategy file and up to ten named parameters with their values live in a new SQLite table,
`backtesting_strategies`. Every run, every optimizer trial (with its parameter values in ten
`param_N_name` / `param_N_value` column pairs) and every simulated trade is stored beside it,
so a result can be traced from the report to the exact trades and inputs that produced it.

The first strategy tested is **the one sobres runs today**: the 0028 daily scan-report trade.
Buy the bracketing calls (largest ITM, smallest OTM) the session after the report date, hold
them through the IV ramp, sell at the close of the session before the market reacts to
earnings. The test covers the last two to three years of earnings seasons across **all
sectors**, which needs the second part of this change: the technology-only universe goes.

## Why

0018 built a careful evaluation layer (purged splits, block bootstrap, a reality check over a
192-cell grid), but it is welded to one frozen strategy (`iv-ramp-long-call-v1`) and one
command pair (`options backtest`, `options sweep`). Three gaps keep it from answering the
owner's question, "does this make money, and how sure are we":

1. **Too few trades.** The default universe is Nasdaq-100 technology names from 2025-01-20,
   a few hundred events. Detecting a 5% edge on returns with a 70% standard deviation needs
   well over a thousand independent trades (design section 6). Technology-only plus a 2025
   start cannot get there. All sectors of the S&P 500 over 12 seasons can.
2. **No named, stored strategies.** A sweep result lives in a run record keyed by a cell id
   string. There is no table that says "strategy X, these parameters, this many trades, this
   distribution", so strategies cannot be compared over time or across versions.
3. **No distribution, no sample-size answer.** Reports give a mean and a bootstrap interval.
   The owner wants the p25/p50/p75/p95 outcome per strategy, expected profit with its
   standard deviation, and an explicit statement of how many trades are enough.

The 0028 report strategy has never been backtested at all. Its Black-Scholes target price is
a forecast with no measured error.

## What changes

### Part 1. Remove the technology-only universe

1. `core/options/universe.py`: the default sector set becomes all eleven GICS sectors.
   `DEFAULT_SECTORS = ("Information Technology",)` is replaced by `GICS_SECTORS`.
2. `SectorParams` (`cli/commands/options.py`) gains `--sectors` (multi-value filter, default
   all). `--diversifier-sector` stays accepted for one minor release as a deprecated no-op
   that warns once and names `--sectors`; its "not Information Technology" validator goes.
3. `options scan-report --all-sectors` becomes a deprecated no-op (all sectors is the default).
4. `options hedge-sector` stays as an informational report. It no longer gates the universe,
   and its help no longer says the universe is technology.
5. Help text, `README.md`, the `options-scan-report` skill, `frontend/openapi.json` and
   `frontend/src/api/schema.d.ts` (regenerated), and the 0018 / 0028 spec text that says
   "technology" are updated. A test fails the build if "Information Technology" appears as a
   default anywhere in `src/` outside the GICS name table.

### Part 2. The backtesting harness

6. **A generic strategy contract** (`core/backtest_lab/strategy.py`): a `Strategy` protocol
   with a name, a version, a declared parameter space of at most ten parameters, and pure
   `candidates`, `decide_entry` and `decide_exit` functions over a point-in-time view. Options
   and equity strategies implement the same protocol.
7. **A deterministic event engine** (`core/backtest_lab/engine.py`): replays sessions in time
   order, enforces that every fill happens strictly after the information cutoff it was
   decided on, prices fills with a declared fill model, and produces a trade ledger. Same
   inputs, same seed, same code version: byte-identical ledger and report hash.
8. **A lookahead guard** (`core/backtest_lab/view.py`): strategies read data only through a
   `PointInTimeView` that raises `LookaheadError` on any read after the cutoff. Property
   tests perturb post-cutoff data and assert decisions do not change.
9. **Built-in strategies**: `bracket-call` (the 0028 trade, the first one tested),
   `iv-ramp-long-call` (an adapter over 0018's frozen strategy, so both can be compared on the
   same events) and `buy-and-hold` (equity, to prove the contract is not options-only).
10. **Statistics** (`core/backtest_lab/stats.py`): per-trade and per-season distributions
    (mean, sd, p5, p25, p50, p75, p95), season-block bootstrap confidence intervals, a
    one-sided p-value for positive mean, win rate with a Wilson interval, Sharpe, Sortino,
    maximum drawdown, CVaR 5%, profit factor, expected profit per trade and per season.
11. **Sample-size and power analysis** (`core/backtest_lab/power.py`): required trades for a
    target edge at a chosen alpha and power, inflated by the measured within-season
    correlation (design effect), and the minimum detectable edge at the trades we have.
12. **Overfitting controls** (`core/backtest_lab/overfit.py`): White's reality check reused
    from 0018 across all optimizer trials, the deflated Sharpe ratio, and the probability of
    backtest overfitting by combinatorially symmetric cross-validation over season blocks.
13. **Hyperparameter search** behind an `Optimizer` protocol: an in-house grid and seeded
    random search with no new dependency, and an Optuna TPE adapter
    (`solvers/optuna_tpe.py`, new optional extra `sobres[backtest]`). The as-is parameter set
    is always trial 0. The optimizer sees selection seasons only.
14. **Held-out seasons, opened once**: the last two seasons are locked. `backtest holdout`
    evaluates the chosen trial on them once and records that in the database. A second
    opening is refused unless `--reopen`, which stamps the run `holdout-contaminated` in every
    artifact.
15. **Storage**: one forward-only migration adding `backtesting_strategies`, `backtest_run`,
    `backtest_trial` and `backtest_trade`, four repository protocols in `data/storage/base.py`
    and their SQLite adapters, all in the shared conformance suite. `sobres cache clear`
    never touches them.
16. **Commands** (registry declarations, so CLI, API and UI derive from them):
    `backtest strategy add|list|show|retire`, `backtest run`, `backtest holdout`,
    `backtest sample-size`, `backtest report`, `backtest runs`, `backtest trades`.
    `backtest run NAME` refuses a name that is not in `backtesting_strategies`.
17. **Markdown reports** written to `runs/backtest/<date>-<strategy>.md` (and wherever `--out`
    points), with a fixed section order (design section 9).
18. **A Claude skill**, `.claude/skills/backtest/SKILL.md`: add a strategy from a description,
    run it, read the report back, and save a copy at the vault root as
    `jj-YYYY-MM-DD-sobres-backtest-<strategy>.md`. It never trades and never changes settings.
    An invariant test checks every command and flag it names exists in the registry.

## Non-goals

- Live or paper order routing. Nothing here places an order or feeds `options recommendations`.
- Intraday fills. The data is end-of-day quotes; every fill is a close quote, and every report
  says so.
- Survivorship-free index history. Index membership is today's list. The report counts and
  states this bias; it does not claim to correct it.
- Pricing American calls with dividends. `bracket-call` keeps 0028's `Dividend` exclusion by
  default; the `dividend_policy=include` parameter trades them and skips only the target-price
  comparison.
- Distributed or parallel optimization. Trials run sequentially so a seed reproduces them.
- Replacing `options backtest` / `options sweep`. They keep working; their logic is reused,
  and a later change may make them thin wrappers over this harness.

## Risks

- **Request cost.** About 1,500 eligible events over 12 seasons, each needing chain reads on
  two sessions plus three prior events for the ramp. Without #179's quote cache every run
  re-downloads tens of thousands of quotes. Wave A makes the cache a prerequisite, and
  `backtest run` prints a request estimate and asks before going over `--max-requests`.
- **Within-season correlation.** Earnings trades in one season share market moves, so 1,300
  trades may carry the information of far fewer. The power analysis uses the measured design
  effect, and the report states effective sample size beside raw counts.
- **Optimizer overfitting.** 200 trials on ten seasons will find something. The reality-check
  p-value, deflated Sharpe and PBO are printed next to the best trial, and the report reads
  `research/inconclusive` until the held-out seasons agree.
- **Point-in-time gaps.** Market cap, sector and index membership come from today's data
  (0018 OD13 flags). A cap band at the cutoff is approximated from today's shares
  outstanding. The flags print in every report header.
- **Optuna determinism.** TPE is reproducible with a fixed seed only when trials run in one
  process, in order. The adapter forces `n_jobs=1` and in-memory storage; our tables are the
  record. A test runs the same 20-trial study twice and compares trial parameters.
