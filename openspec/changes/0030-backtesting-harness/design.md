# 0030 design. Backtesting harness

Read [proposal.md](proposal.md) first. Section numbers here are what `tasks.md` and the
spec delta refer to.

## 1. Layout

```text
src/sobres/core/backtest_lab/      pure: no I/O, no clock, no logging
  params.py       ParamSpec, StrategyDefinition, strategy-file parser
  view.py         PointInTimeView, LookaheadError
  trades.py       TradeRecord, EventOutcome, the 0018 cost model
  bracket_call.py the 0028 trade (first strategy under test)
  buy_and_hold.py equity, proves the contract is not options-only
  harness.py      kinds, split and embargo, the run, verdict
  stats.py        distributions, bootstrap, risk metrics
  power.py        sample size, design effect, minimum detectable edge
  overfit.py      reality check (reuses core/options/evaluation.py), DSR, PBO
  optimize.py     Optimizer protocol, GridOptimizer, RandomOptimizer
  report.py       markdown assembly from typed results
src/sobres/solvers/optuna_tpe.py   Optuna adapter, the only file importing optuna
src/sobres/data/options/quote_cache.py  close-quote cache in the observation store (#179)
src/sobres/data/storage/base.py    + 4 repository protocols
src/sobres/data/storage/adapters/sqlite_backtest.py
src/sobres/cli/commands/backtest.py registry declarations and the input loader (reuses the
                                   0028 scan-report fetch helpers and _prior_ramp)
strategies/*.toml                  checked-in strategy files
runs/backtest/                     markdown reports from repo runs
.claude/skills/backtest/SKILL.md
```

`core/backtest.py` (the portfolio walk-forward for `optimize backtest`) is unrelated and
keeps its name. The new package is `backtest_lab` to avoid the clash.

## 2. Strategy contract

```python
class ParamSpec:          # one of at most ten per strategy
    name: str             # snake_case, unique in the strategy
    kind: Literal["int", "float", "categorical"]
    default: str | int | float
    low/high/step | choices
    description: str

class Strategy(Protocol):
    name: str             # slug, matches backtesting_strategies.name
    version: int
    instrument: Literal["option", "equity"]
    params: tuple[ParamSpec, ...]          # len <= 10, enforced at registration
    def candidates(self, view: PointInTimeView) -> Sequence[Candidate]: ...
    def decide_entry(self, c: Candidate, view: PointInTimeView, p: Params) -> Entry | Abstain: ...
    def decide_exit(self, pos: Position, view: PointInTimeView, p: Params) -> Exit | Hold: ...
```

A strategy file (`strategies/<name>.toml`) carries name, version, instrument, the long
description, each parameter's spec and the as-is value. `backtest strategy add` parses it,
checks it against the built-in strategy class of the same `kind`, and stores the file text,
its sha256, and the parameters. Any change to the file under the same name needs
`--new-version`; the old version stays queryable.

## 3. Point-in-time view and the timing rule

Every decision has a **cutoff** `c`, a session close. The engine builds a
`PointInTimeView(as_of=c)` over the loaded inputs. Every accessor (closes, chains, IV,
earnings versions, fundamentals, dividends, risk-free rate) filters to observations whose
*availability time* is at or before `c`'s close. A read keyed after `c` raises
`LookaheadError`. Availability time is not the observation date:

| Input | Available at |
|---|---|
| EOD price, option quote | that session's close |
| Earnings event version | its `known_at` timestamp (0018 as-of join) |
| Risk-free rate | publication date (Ken French monthly: about 4 weeks after month end; FRED daily: next morning) |
| Dividend | declaration date when known; a projection uses only payments before `c` |
| Market cap, sector, index | today (flagged `cap-as-of-today`, `sector-as-of-today`, `index-as-of-today`) |

**Fills are strictly after the cutoff.** A decision at cutoff `c` fills no earlier than the
close of `next_session(c)`. This is not a parameter. For `bracket-call` this means the 0028
report date is the cutoff and the entry fills at the next close, which is what the owner
would do with a report read after the close.

## 4. The first strategy: `bracket-call` v1 (the 0028 trade)

Per confirmed event with a known session and reaction session `S` (0028 definition):

- the bracket is always chosen on the report date `S-11` (the daily report's own choice);
  `entry_offset` (as-is 10) is the entry fill session `S - entry_offset`, and the decision
  cutoff is the session before it. Later entries (6..9) hold the report-date bracket, which
  uses only earlier information. Entries before the report date would need other contracts
  loaded and are out of v1.
- legs: `leg` parameter (as-is `bracket` = largest ITM and smallest OTM; or `itm`, `otm`)
- expiry `after_10bd` (the 0028 rule; fixed in v1)
- exit at the close of `S - exit_offset` (as-is 1, the 0028 target date), or earlier on a
  take-profit at the Black-Scholes target price or a stop
- universe: all sectors, `--index` (default `sp500` for backtests), $5B to $200B at the cutoff,
  US listed, at least three prior events for the ramp

Parameters (ten, the maximum):

| # | name | kind | as-is | search space |
|---|---|---|---|---|
| 1 | `leg` | categorical | `bracket` | bracket, itm, otm |
| 2 | `entry_offset` | int | 10 | 6..10 |
| 3 | `exit_offset` | int | 1 | 1..3 |
| 4 | `fill` | categorical | `ask_bid` | ask_bid, mid, mid_quarter_spread |
| 5 | `take_profit` | categorical | `none` | none, bs_target, +50%, +100% |
| 6 | `stop_loss` | categorical | `none` | none, -30%, -50% |
| 7 | `min_ramp_points` | float | 0.0 | 0.0..5.0 step 1.0 |
| 8 | `max_rel_spread` | categorical | `none` | none, 0.10, 0.25 |
| 9 | `dividend_policy` | categorical | `exclude` | exclude, include |
| 10 | `expiry_rule` | categorical | `after_10bd` | after_10bd (fixed in v1) |

`fill` is a cost assumption, not a strategy choice. The optimizer may vary it to show
sensitivity, but the report ranks trials on `ask_bid` only (the honest default).

For every trade, the ledger also records 0028's Black-Scholes target call price computed at
the cutoff, so the report can state the target's forecast error (bias, MAE, share of trades
whose exit beat the target).

**Unit of analysis.** A bracket event has two legs. Statistics are computed per event (the
average return on debit across its legs, weighted by debit) and per leg, clustered by event.
Sample-size targets count events.

## 5. Statistics

`r_i` is net return on debit for trade i after commissions ($0.65 per contract side, 0018).
`pnl_i` is net dollars per contract.

- Location and spread: mean, sd, median.
- Quantiles p5, p25, p50, p75, p95, numpy `linear` method (Hyndman and Fan 1996, type 7).
- Intervals: circular moving-block bootstrap over events in entry-date order (Politis and
  Romano 1992, reusing `block_indices` from 0018), block length `n ** (1/3)` capped at 20
  (Hall, Horowitz and Jing 1995), B = 10,000, fixed seed. Season-level clustering is handled
  by the design effect in section 6 rather than by resampling whole seasons, because 10
  seasons are too few clusters for a stable season bootstrap.
- `p` for H0: mean <= 0, one-sided, from the same bootstrap after centering:
  `p = (1 + #{mean*_b - mean >= mean}) / (B + 1)`. A season-clustered t-statistic is printed
  beside it as a cross-check.
- Win rate with a Wilson score interval (Wilson 1927).
- Expected profit: `E[pnl]` per contract, per $1,000 of debit, and per season under the 0018
  paper portfolio layer (sleeve 5% of $100,000, 5% per name, `run_portfolio`).
- Risk: sd, downside deviation, Sharpe and Sortino of season returns (annualized with
  `PERIODS_PER_YEAR`, never a bare literal), maximum drawdown of portfolio equity, CVaR 5%
  (mean of the worst 5% of trades), worst season, profit factor (gross wins / gross losses).
- Outcome distribution of a year: bootstrap four seasons with replacement, sum portfolio
  P&L, report p5/p25/p50/p75/p95 of that annual total.

## 6. Sample size and power

For a one-sided test of mean return `> 0` at level `alpha` with power `1 - beta` against a
true edge `delta`, with per-event sd `sigma` (normal approximation, Cohen 1988):

```
n_iid = ((z_{1-alpha} + z_{1-beta}) * sigma / delta)^2
```

Earnings trades in one season share market moves. With `m` events per season and
intra-season correlation `rho` (one-way ANOVA estimator of the intraclass correlation over
seasons), the design effect (Kish 1965) is `DE = 1 + (m - 1) * rho` and

```
n_required = n_iid * DE,    n_eff = n / DE,
MDE = (z_{1-alpha} + z_{1-beta}) * sigma * sqrt(DE / n)
```

Worked known answer (tests/core/test_backtest_power.py): `sigma = 0.70`, `delta = 0.05`,
`alpha = 0.05`, power 0.80: `z = 1.6449 + 0.8416 = 2.4865`, `n_iid = (2.4865 * 14)^2 = 1,211.8`,
so 1,212 events. With `m = 150`, `rho = 0.01`: `DE = 2.49`, `n_required = 3,018`.

`backtest sample-size` reads `sigma` and `rho` from a pilot run (the baseline trial) and
prints `n_required` for `delta` in {0.02, 0.05, 0.10}, `n` and `n_eff` achieved, and the
MDE. The report's verdict says `underpowered` when `n < n_required` at `delta = 0.05`. The
owner's 500 to 1,000 trades target is checked against this number, not assumed sufficient.

Multiplicity changes the alpha a single best trial must clear; section 7 handles it rather
than a Bonferroni-shrunk alpha here.

## 7. Overfitting controls

- **Reality check** (White 2000), reused from `core/options/evaluation.py::run_sweep` logic:
  every trial evaluated on identical selection events; p-value of the best trial from the
  bootstrap of the centered maximum.
- **Deflated Sharpe ratio** (Bailey and Lopez de Prado 2014): the best trial's Sharpe
  against the expected maximum of `N` trial Sharpes with their measured variance, adjusted
  for skew and kurtosis of returns. Reported as a probability.
- **Probability of backtest overfitting** (Bailey, Borwein, Lopez de Prado and Zhu 2017) by
  CSCV: split selection seasons into `S` blocks (S = 10 seasons gives C(10,5) = 252
  combinations), pick the best trial in-sample, record its out-of-sample rank, PBO is the
  share of combinations where that rank is below the median.
- **Held-out seasons.** The last `--holdout-seasons` (default 2) are never loaded into the
  optimizer's evaluation set. `backtest holdout RUN` evaluates exactly one trial (default
  the best by objective) and the baseline on them, once, and writes `holdout_opened_at`.

The verdict line is `research/inconclusive` unless: held-out mean > 0 with its bootstrap
lower bound > 0, reality-check p < 0.05, DSR > 0.95, PBO < 0.5, `n >= n_required`. Each
failing condition is named.

## 8. Optimizer

```python
class Optimizer(Protocol):
    def ask(self) -> Params: ...
    def tell(self, params: Params, objective: float | None) -> None: ...
```

- `GridOptimizer`: full product of declared choices (int/float ranges by `step`).
- `RandomOptimizer(seed)`: Python `random.Random(seed)` over each parameter's grid.
- `OptunaTPE(seed)` in `solvers/optuna_tpe.py`: `TPESampler(seed=seed)`, in-memory study,
  `n_jobs=1`, ask/tell interface. Trial 0 is the as-is parameter set via
  `study.enqueue_trial`. Optional extra `backtest = ["optuna>=4.0"]`; doctor check names
  `pip install "sobres[backtest]"` when the flag is used without it.

Objective (default `mean_return_lcb`): the 10th percentile of the bootstrap distribution of
mean return on debit over selection seasons, so a trial with few trades and a high mean does
not win. Alternatives: `mean_return`, `sharpe`, `expected_pnl`. A trial with fewer than
`--min-trades` (default 200) events gets objective `None` and is recorded as `too_few_trades`.

Rejected: Optuna's own RDB storage in our SQLite file (a second schema we don't migrate,
and an import of a DB driver outside `adapters/`); scikit-optimize (unmaintained);
hyperopt (TPE too, older, no ask/tell).

## 9. Report (markdown)

Fixed section order, every number with its `n`:

1. Header: strategy name, version, spec sha256, run id, window, seasons (selection / held
   out), universe and its flags, data fingerprint, seed, optimizer, sobres version and git sha.
2. Verdict line and the failing conditions in words.
3. Sample: events attempted, eligible, filled, resolved, unresolved, by exclusion reason.
4. Baseline (as-is parameters): the statistics of section 5 as one table.
5. Sample size and power (section 6).
6. Optimizer: number of trials, top 10 trials with all ten parameter columns and their
   statistics, parameter importance (Optuna fANOVA when available).
7. Overfitting diagnostics (section 7).
8. Held-out result, or "not opened".
9. By season, by leg, by sector, by cap band.
10. Black-Scholes target accuracy (bracket-call only).
11. Leakage checklist: each control of section 3 and section 7, pass or fail, with the test
    that proves it.
12. Data caveats: survivorship (index membership as of today), as-of-today flags, EOD fills.
13. Disclaimer: research only, not investment advice.

## 10. Storage

Migration `0030` (forward-only), portable types, application-generated ids, UTC timestamps,
JSON as text.

`backtesting_strategies`: `id`, `name`, `version`, `instrument`, `title`, `description`,
`spec_text`, `spec_sha256`, `param_1_name`, `param_1_value`, ... `param_10_name`,
`param_10_value`, `param_space_json`, `created_at`, `retired_at`. Unique `(name, version)`.

Determinism (BH12): the same inputs and seed give the same report apart from the run id,
creation time and provider request count lines (a second run reads the quote cache).

`backtest_run`: `id`, `strategy_id`, `started_at`, `finished_at`, `status`, `window_start`,
`window_end`, `selection_seasons_json`, `holdout_seasons_json`, `universe_json`,
`flags_json`, `data_fingerprint`, `seed`, `optimizer`, `objective`, `n_trials`,
`sobres_version`, `git_sha`, `report_path`, `report_sha256`, `holdout_opened_at`,
`holdout_trial_id`, `holdout_contaminated`.

`backtest_trial`: `id`, `run_id`, `number`, `split` (`selection` | `holdout`), `state`,
`param_1_name` ... `param_10_value`, `params_json`, `n_events`, `n_trades`, `mean_return`,
`sd_return`, `p05`, `p25`, `p50`, `p75`, `p95`, `ci_low`, `ci_high`, `p_value`, `win_rate`,
`sharpe`, `max_drawdown`, `cvar05`, `expected_pnl`, `objective`, `metrics_json`.

`backtest_trade`: `id`, `trial_id`, `event_id`, `ticker`, `release_date`, `season`, `leg`,
`contract`, `cutoff_date`, `entry_date`, `exit_date`, `entry_price`, `exit_price`, `fees`,
`net_pnl`, `return_on_debit`, `exit_rule`, `status`, `reason`, `bs_target_price`.
Trades are stored for every trial by default (about 1,500 rows per trial);
`--keep-trades best` keeps baseline, best and held-out only.

Port (`data/storage/base.py`): one `BacktestRepository` over the four tables (add, get,
list and retire strategies; save, update, get and list runs; add and read trials and
trades), phrased in domain terms, in the shared conformance suite (`BacktestConformance`).
An event excluded before any leg is traded is stored as one `backtest_trade` row with
leg `-` and its reason, so `backtest report` can rebuild every count from stored rows.
`backtest_trade` also stores `sector` and `debit`.

Run ids are 12 hex characters: sha256 of the strategy hash, data fingerprint, seed,
optimizer, trials, objective, held-out seasons and the strategy's run count.

## 11. Commands

| Command | Does |
|---|---|
| `backtest strategy add F [--new-version]` | validate and store a strategy file |
| `backtest strategy list` / `show NAME [--version N]` / `retire NAME` | browse |
| `backtest run NAME [--start --end --index --sectors --holdout-seasons 2 --optimizer none\|grid\|random\|optuna --trials 100 --objective --seed --min-trades 200 --max-requests --out DIR --keep-trades]` | baseline + search, writes report |
| `backtest holdout RUN [--trial N] [--reopen]` | open the held-out seasons once |
| `backtest sample-size (NAME \| --run RUN) [--delta --alpha --power]` | section 6 |
| `backtest report RUN [--out DIR]` | regenerate the markdown from stored rows |
| `backtest runs [NAME]` / `backtest trades RUN [--trial N]` | inspect with `--format table\|json\|csv` |

Defaults for `backtest run`: `--start` 36 months before the last closed season, `--index
sp500`, all sectors, `--optimizer none` (baseline only, the as-is strategy), seed printed
even when generated. `long_running=True` in the registry.

## 12. Removing the technology-only universe

`UniverseConfig.sectors` defaults to `GICS_SECTORS`. `SectorParams` adds
`sectors: list[str] | None` (None = all) and keeps `diversifier_sector` as deprecated:
a value other than `none` logs one WARNING ("--diversifier-sector is deprecated; every sector
is admitted; use --sectors to filter") and changes nothing. `options scan-report
--all-sectors` likewise. The `TECH` validator in `options.py` goes. `hedge-sector` keeps its
XLK proxy as a report. The universe default index for `options scan` and `scan-report` stays
`nasdaq100` (request budget, 0027) until the owner answers Q2; with all sectors that still
admits the non-technology Nasdaq-100 names. A test greps `src/` for
`"Information Technology"` outside `data/universe.py`'s GICS table and fails on a hit.

## 13. Rejected

- Vectorized backtesting (vectorbt, backtesting.py, zipline): built for bar-based equity
  signals, no notion of option contracts held by id, chain gaps, or as-of earnings versions.
  0018's event replay already handles those.
- One table per strategy kind: one strategies table with ten parameter column pairs, as the
  owner asked, plus `params_json` for anything richer.
- Storing reports only in the database: markdown in `runs/backtest/` is what the owner reads;
  the database stores its path and sha256.
