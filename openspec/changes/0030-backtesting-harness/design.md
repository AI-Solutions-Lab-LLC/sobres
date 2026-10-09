# 0030 design. Backtesting harness

Read [proposal.md](proposal.md), [resolved defaults](questions.md) and
[evidence and estimates](research.md). This is a proposed contract, not shipped behavior.
Section numbers are stable for task references. Existing 0018 data fidelity, failure
accounting and reporting requirements continue to apply unless explicitly changed here.

## 1. Layout

```text
src/sobres/core/backtest_lab/      pure: no I/O, clock or logging
  strategy.py                     Strategy, ParamSpec, decisions
  view.py                         PointInTimeView, LookaheadError
  engine.py                       session replay, fills, event and equity ledgers
  strategies/bracket_call.py       0028 decision rules with executable timing
  strategies/iv_ramp_long_call.py  compatibility adapter for 0018
  strategies/buy_and_hold.py       equity contract proof
  stats.py / power.py / overfit.py inference and diagnostics
  optimize.py                     Optimizer, grid and random
  report.py                       rendering from persisted typed results
src/sobres/solvers/optuna_tpe.py    only Optuna import site
src/sobres/data/backtest_inputs.py provider/cache orchestration; no financial math
src/sobres/data/storage/base.py    repository ports
src/sobres/data/storage/adapters/sqlite_backtest.py
src/sobres/cli/commands/backtest.py registry declarations and adapter orchestration
strategies/*.toml
runs/backtest/
.claude/skills/backtest/SKILL.md
```

`core/backtest.py` remains the unrelated portfolio walk-forward implementation. Extract
reusable loading from 0018's CLI `_load` into data-layer ports; `data/` must not import
`cli/`. Reuse calendar, contract selection, fees and paper allocation helpers where their
contracts match; do not silently copy the old sweep's missing-value statistics.

## 2. Strategy contract

```python
class Strategy(Protocol):
    name: str
    version: int
    instrument: Literal["option", "equity"]
    params: tuple[ParamSpec, ...]  # <= 10, unique names, typed finite domains
    def candidates(self, view: PointInTimeView) -> Sequence[Candidate]: ...
    def decide_entry(self, c: Candidate, view: PointInTimeView, p: Params) -> Entry | Abstain: ...
    def decide_exit(self, pos: Position, view: PointInTimeView, p: Params) -> Exit | Hold: ...
```

TOML declares the built-in `kind`, slug, version, instrument, description, ordered parameter
specifications and as-is values. Parsing never imports or executes user code. Reject unknown
parameters, non-finite values, invalid defaults, more than ten parameters, and invalid
cross-parameter combinations. Adding identical bytes is idempotent. Changed bytes require
`--new-version`, allocating the next integer without modifying older versions. `run NAME`
pins the latest non-retired version at creation; `--version N` selects an explicit version.
Retirement prevents new runs, not inspection or replay. Unused parameter slots are NULL.

## 3. Point-in-time inputs, windows and splits

A decision cutoff is the actual regular NYSE close timestamp, in `America/New_York`,
including early closes and DST. Every accessor checks both observation and **availability**
timestamps; explicit future reads raise `LookaheadError`. Data unavailable at cutoff causes
an abstention with a reason, never a substituted current value. The engine alone accesses
later quotes for execution and outcomes.

| Input | Availability rule |
|---|---|
| Price/quote | Source timestamp no later than the session close; preserve retrieval time separately |
| Earnings version | Proven `available_at` at or before cutoff; a final release date or current `last_updated` does not prove a prior version |
| Rate | Recorded publication/vintage timestamp, not merely observation date; do not assume every FRED series is next-day or Ken French is exactly four weeks late |
| Dividend | Declaration known by cutoff or a labelled projection using only prior payments |
| Cap/sector/index | Historical version where supported; current snapshots are outside the strict view and explicitly bias the research cohort |

Preflight verifies entitlement to historical bid/ask, expired contract reference, calendar
vintages, rates, dividends and warm-up data before a bulk fetch. Authentication alone does
not prove those capabilities. Current Massive earnings normalization uses `last_updated`
as `available_at`; 0028 design section 11 records that superseded versions may be absent.
Never backdate that field to manufacture eligibility. With no provable events, exit 5 with
coverage and a provider/import remedy. A truthful coverage report is a valid pilot outcome.

Default `--data-mode strict` excludes unavailable inputs. Explicit `--data-mode retrospective`
may use current universe/cap/sector snapshots and final earnings schedules, outside the strict
view, with those fields named in every artifact and no validation claim. Preserve actual
availability timestamps. Historical prices/quotes are still mandatory. Strict mode must not
use the daily report's later-of-build-time-and-close earnings join (SR27).

A season is a calendar quarter of the release **as known at decision time**, not the issuer's
fiscal quarter. Default window: last 12 fully closed quarters (36 months); `--end` is the
last closed quarter's final date, with data coverage checked separately. The latest two
quarters are a locked exploratory holdout, leaving ten selection quarters. For 2026-10-08:
2023-10-01..2026-09-30, holdout 2026Q2/Q3. Partial quarters supplied explicitly are labelled
and excluded from season-based inference. Load up to 18 months before the evaluation start
for the three prior qualifying events, stopping at provider history limits. Warm-up events
never count as outcomes, power observations or selection scores; insufficient history causes
an exclusion, not a silently shifted study window.

Freeze the cohort, search domain, quarter boundaries and purge manifest before scoring.
Use the largest information-to-exit interval allowed by the entire search domain for every
event, including the extra session for a close-triggered exit. Purge any selection event
whose interval intersects a holdout interval expanded on both sides by the maximum holding
horizon in NYSE sessions. Apply the same rule to CSCV partitions and any learned strategy's
chronological inner folds. Do not reuse 0018's calendar-day embargo constant unchecked.
Persist removed IDs and boundaries; no search-specific split may admit a previously purged
outcome. A training feature may use only completed prior outcomes available by its cutoff.

## 4. First strategy: `bracket-call` v1

The baseline reproduces 0028's price/strike/expiry rules at a historical cutoff; 0028 is a
forecast report, so this introduces explicit execution rules rather than claiming it already
has an executable track record. Given reaction session `S` from a confirmed known version:

- cutoff `c = S - entry_offset` sessions, default 11;
- choose standard 100-share USD calls at `c`, with largest strike strictly below spot and
  smallest strictly above; exact ATM uses 0028's cents comparison;
- fill the fixed contract IDs at the next session close; never reselect tomorrow's ATM;
- expiry `after_10bd` counts sessions strictly after the release through expiry, not after
  entry; `after_14d` retains 0018's definition;
- schedule exit at `S - exit_offset`, default 1, **at entry time**. It can fill on that close
  because the decision was made earlier. Reject entry/exit/expiry order violations;
- an observed close stop/target generates an exit for the **next** close, never a fill at the
  observed trigger or a guaranteed target price. A trigger cannot postpone a scheduled exit.
  Known schedule revisions update future orders causally; an already-earlier surprise
  announcement is a breach, not a hindsight change to the original entry.

| # | name | type | baseline | domain |
|---|---|---|---|---|
| 1 | `leg` | categorical | `bracket` | bracket, itm, otm, atm |
| 2 | `entry_offset` | int | 11 | 6..15 step 1 |
| 3 | `exit_offset` | int | 1 | 1..3 step 1 |
| 4 | `expiry_rule` | categorical | `after_10bd` | after_10bd, after_14d |
| 5 | `fill` | categorical | `ask_bid` | fixed during search; sensitivity only |
| 6 | `take_profit` | categorical | `none` | none, bs_target, +50%, +100% |
| 7 | `stop_loss` | categorical | `none` | none, -30%, -50% |
| 8 | `min_ramp_points` | categorical | `none` | none, 0.0..5.0 step 0.5 |
| 9 | `max_rel_spread` | categorical | `none` | none, 0.10, 0.25 |
| 10 | `dividend_policy` | categorical | `exclude` | exclude; include only in a declared sensitivity study |

The baseline has no ramp threshold: 0028 can report a negative median ramp with a valid
positive target IV. A zero threshold would silently change that baseline. The baseline uses all
sectors, sp500, the $5B-$200B cap band and three prior qualifying ramps. Today's membership
or shares cannot be described as historical without the retrospective label.

`fill` remains a stored parameter for compatibility with ten slots but is not suggested to
any optimizer. Baseline/search buy at ask and sell at bid, with $0.65 per contract per side.
Separate fixed-parameter sensitivities are `mid`, `mid_quarter_spread` (buy mid + 1/4 spread,
sell mid - 1/4 spread), and `adverse_half_spread` (ask + 1/2 spread, bid - 1/2 spread,
floored at zero). They never change ranking or search history.

Quote eligibility includes ordered nonnegative bid/ask, positive executable bid, supported
currency/multiplier/deliverable, displayed size for requested contracts, and a source quote
no more than 15 minutes before the regular close (explicit configurable research assumption,
recorded in the manifest). No after-close quote, forward fill, or aggregate close substitutes
for NBBO. Relative spread means `(ask-bid)/mid` at entry; `none` disables only that threshold.
A two-leg bracket buys one of each atomically in the simulation: either both qualify or the
whole event abstains; label the simultaneous-fill assumption and report each leg separately.

Missing exits, halts, unsupported corporate actions during a holding period and announcement
breaches stay in the ledger. Report resolved-only and full-debit-loss-bound results; they
are never zero-return skips or positive evidence. Zero liquidation value plus any already
incurred fees bounds the invested debit loss; no fabricated exit timestamp/quote is stored.

Event debit includes entry fees. Event return is total net leg P&L divided by total event
debit; two legs are **one** statistical event. Store the frozen BS forecast and compare it
to the same contract's observed target-date mid, separately from execution P&L and any early
exit. `dividend_policy=include` has no no-dividend BS target; `bs_target` with it is invalid.
Required ramp/IV inputs must still be available: inclusion does not solve 0028's missing
vendor IV for historical dividend windows.

## 5. Statistics and accounting

Describe both event returns and a separate constrained chronological paper portfolio.
Follow 0018 allocation rules (5% sleeve of $100,000 and existing per-name cap semantics),
with integer contracts, explicit idle cash, deterministic ties and bid liquidation marks.
Never scale unconstrained event profits into a claim about realizable portfolio dollars.

- Event distribution: mean, sample sd (`ddof=1`), p5/p25/p50/p75/p95 using type-7 linear
  quantiles; counts of events, legs, tickers and seasons accompany every table.
- Resample **whole season clusters**, retaining all events/legs in each sampled season.
  Circular moving blocks of two chronological quarters, B=10,000, fixed seed; use common
  draws across trials. Reuse `block_indices` on quarter indices, not the flat trade vector.
  Publish block-length 1 and 4 sensitivity when enough quarters exist.
- Mean/quantile intervals: 95% percentile intervals; mean test against zero one-sided,
  centered bootstrap `p=(1 + count(mean_star - mean >= mean))/(B+1)`. A cluster-robust
  intercept t-statistic uses `G-1` degrees of freedom and reports G, not trade-count df.
- At fewer than 10 complete quarters, cluster inference and season DSR/PBO are unavailable,
  with `too_few_seasons`; descriptive figures remain. Ten is an explicit minimum engineering
  guard, not a theorem that ten clusters suffice. Even above it, label inference exploratory,
  discuss repeated issuers and serial dependence, and show sensitivity. Two held-out quarters
  cannot earn a significance verdict regardless of event count or number of resamples.
- Win rate: Wilson 95% interval labelled **iid descriptive**, plus season-cluster bootstrap
  interval when available. Never use Wilson's event-independence assumption as validation.
- Dollar summaries: per contract, per event, per $1,000 debit and actual portfolio per
  quarter. Sharpe/Sortino use daily portfolio excess returns and `PERIODS_PER_YEAR['daily']`;
  season ratios use `['quarterly']` and are separately labelled. Maximum drawdown uses the
  daily equity path, not quarter endpoints. Missing marks make the affected risk statistic
  unavailable; do not interpolate a low drawdown.
- Expected shortfall/CVaR 5% is the mean of the bottom 5% **probability mass**, with fractional
  weight on the boundary observation. State negative-return versus positive-loss convention.
  Profit factor uses sums of positive/absolute-negative net P&L. Zero denominators, constant
  returns, empty samples and fewer than two events yield reasoned NULLs, never NaN/Infinity
  in JSON. Mark the no-loss profit-factor case as unbounded in prose with a NULL value.
- A hypothetical year uses consecutive four-quarter blocks of portfolio returns and compounds
  `(1+r1)...(1+r4)-1` against fixed starting capital; never sum incompatible reinvested P&Ls.
  Label it a historical resampling scenario, not a prediction interval for next year.

## 6. Sample size and power

For one-sided alpha .05, power .80, event-return sd `sigma`, detectable edge `delta`:

```text
z = Phi^-1(1-alpha) + Phi^-1(power)
n_iid = (z * sigma / delta)^2
m_star = sum(m_g^2) / sum(m_g)
DE = max(1, 1 + (m_star - 1) * max(0, rho))
n_required = ceil(n_iid * DE)
n_eff = n / DE
MDE = z * sigma * sqrt(DE/n)
```

Unequal quarter sizes require `m_star`, not the arithmetic mean size. Use a one-way
random-effects ANOVA moment ICC: `rho_raw=(MS_between-MS_within)/
(MS_between+(m0-1)*MS_within)`, where
`m0=(N-sum(m_g^2)/N)/(G-1)`; clip negative ICC to zero for planning, keep the raw estimate
visible. Undefined variance/ICC stays unavailable. Estimate sigma/ICC from the baseline's
**selection** data only, never the locked holdout, and always show rho 0/.005/.01/.02
sensitivity; fewer than ten seasons cannot supply a trusted fitted ICC.

Known answer (unrounded normal quantiles): sigma .70, delta .05 gives 1,211.7812 iid,
rounded up to **1,212** events. With 150 events/quarter and rho .01, DE=2.49 and the
answer is **3,018**, or roughly **21 quarters** at that event rate. At rho .02 the answer
is 4,823 / 33 quarters. These are assumptions for planning, not observed strategy estimates.
Do not promise that twelve quarters of wider membership will meet them.

Report edges .02/.05/.10, achieved n/n_eff, season count and MDE separately for selection
and opened holdout. Never add selection and holdout counts to establish independent-test
power. `underpowered` applies below the target; `power_unavailable` covers missing inputs.
Meeting this normal approximation does not override few-cluster, bias or contamination
flags. Selection multiplicity and a future confirmatory test require separate calibration.

## 7. Search diagnostics and holdout integrity

Build a common calendar-quarter by trial matrix of portfolio **excess returns** under
identical capital/cost conventions. Genuine strategy abstentions remain cash. Missing
outcomes are not abstentions: retain conservative loss bounds, flag the cell/run, and prohibit
an affirmative evidence label. Do not intersect away losing or difficult observations.
Per-event traded-only distributions remain descriptive, separate from this aligned matrix.

- White reality check: centered maximum mean of the aligned cash-excess matrix, resampling
  identical season blocks across every completed distinct candidate. It tests this mean
  statistic, not whichever alternative objective chose the displayed winner. Include all
  attempts and reasons in the manifest. The existing `run_sweep` drops NaNs and bootstraps
  event rows; reuse primitives only after satisfying this contract.
- DSR: use unannualized quarter Sharpe, sample length in quarters, skew and **non-excess**
  kurtosis consistently. Disclose trial count and dependence assumptions; use distinct
  evaluated candidates as a conservative count and report correlations. Undefined moments,
  fewer than ten seasons or a single candidate produce NULL + reason.
- PBO: CSCV on ten chronological selection blocks gives 252 partitions. For more than ten
  quarters, distribute contiguous quarters as evenly as possible into ten blocks; fewer
  than ten makes it unavailable. Apply interval purge/embargo for each partition, preserve
  event membership and recompute portfolio results rather than slicing contaminated quarter
  aggregates. Require at least four retained quarters on each side, use the frozen objective
  on each side, stable trial-number tie breaks, midpoint ranks for tied OOS scores, and
  count OOS rank at/below median as overfit. For this descriptive diagnostic only, compute
  the score on the smaller halves without reapplying the full-run ten-quarter eligibility
  gate. Report valid/total partitions; below 80% valid,
  PBO is NULL. These thresholds are declared engineering guards.
- TPE discovers candidates using selection returns, so a fixed-candidate reality check,
  DSR or CSCV applied afterward does **not** correct the adaptive search procedure. Label
  these diagnostics `adaptive-search/descriptive`. Pre-generated random/grid candidates
  avoid that particular adaptivity but still do not prove profitability. Full nested search
  or search-within-bootstrap calibration is deferred, with no inferential claim of equivalence.

Holdout is an experiment-level lock, not only a timestamp on a run. Persist an immutable
manifest of universe, window, partition, objective, costs, search budget and chosen trial
before opening; reserve access in one transaction before loading outcomes. Maintain an
exposure registry in the owned storage ports, matching overlapping security/event outcome
intervals across run IDs, strategy names, parameter changes and revised input fingerprints.
An identical frozen run may resume after a crash with the same chosen trial; a changed
candidate or overlapping new experiment is refused unless `--reopen`. Record contamination
in every affected run/export. A new database or undisclosed external analysis cannot be
policed: document that limit rather than promise cryptographic blindness.

`holdout` evaluates exactly the frozen winner and baseline (only once if they are identical).
A second read via `report` reads persisted results without consuming new data. No holdout
returns, coverage by outcome, fitted power inputs, or previews enter search/report selection
paths before opening. An empty eligible search cannot choose a winner.

All outputs remain research. The default two-quarter holdout is **exploratory confirmation**
and the verdict remains `research/inconclusive`. A stronger research label
`research/evidence-thresholds-met` requires at least ten untouched complete holdout quarters,
adequate holdout planning power, positive 95% mean lower bound, complete executable outcomes,
strict inputs, no exposure contamination, and valid pre-registered (nonadaptive) diagnostics:
reality-check p < .05, DSR > .95 and PBO < .5. This is a conservative product rule, not a
calibrated joint test or investment recommendation. Every unavailable/failing condition is
named; baseline-only runs mark search diagnostics not applicable and stay descriptive.
The stronger fixed-horizon label is unavailable after a data-dependent early stop. Such
runs report their sequential monitor result separately; their ordinary bootstrap CI and
p-values are descriptive at the stopping time, not fixed-horizon significance evidence.

## 8. Optimizer: Optuna is optional, validation is separate

Use an owned ask/tell protocol with an opaque trial token, Params and explicit terminal state
(`complete`, `invalid`, `too_few_trades`, `duplicate`, `failed`). Only finite completed
objectives inform the sampler. Keep provider/internal failures distinct from invalid strategy
parameters; unexpected failures abort/checkpoint rather than being converted into poor scores.

Defaults: `--optimizer none` is one baseline; explicitly requesting random/optuna permits
100 total attempts **including trial 0** unless overridden. Supplying `--trials > 1` with
`none` is exit 2. Trial 0 is always the as-is set. Grid cardinality is printed before work;
refuse an exhaustive grid larger than `--trials`, never silently call a truncated grid full.
Random samples distinct finite-domain candidates up front with numpy `default_rng(seed)`.
TPE duplicates reuse cached results, retain an attempt record and consume budget; they do not
inflate the number of independent candidates or events. Report attempts versus unique counts.

Recommended progression: baseline -> 100 pre-generated random attempts -> optional equal-budget
TPE comparison on the same selection inputs -> freeze one choice -> open holdout once.
The original ten-axis grid is 570,240 combinations; fixing fill and excluding dividend
sensitivity and adding the missing no-ramp-filter baseline leaves 103,680 before validity
checks. Grid is suitable only for an explicitly
reduced confirmatory domain, not the default broad search.

Optuna TPE fits mixed categorical/integer/discrete spaces and is a reasonable optional
sequential optimizer. It is not proven best for these returns. Start with explicit
`TPESampler(seed=seed, n_startup_trials=20, multivariate=False, group=False)`, an in-memory
study, `n_jobs=1`, and `NopPruner`. Pruning on early quarters would favor particular regimes.
Keep multivariate/group experiments optional until an equal-budget benchmark supports them.
Pin the tested compatible Optuna major in the extra during implementation (candidate
`optuna>=5,<6`, per ADR-001); record exact
Optuna/Python/numpy/scipy versions and sampler settings in each manifest. A seed alone cannot
promise cross-version reproduction. Missing extra: doctor/exit 3 names `sobres[backtest]`.

Default objective remains `mean_return_lcb`: 10th percentile of the bootstrap mean **event**
return on debit on selection data. This is a 90% one-sided lower-bound ranking heuristic,
not a guarantee against overfitting or the 95% report CI. Require >=200 resolved events,
>=10 complete selection quarters, and no unresolved held positions for eligibility; otherwise
objective is NULL. All candidates use the same frozen bootstrap draws. Alternatives
`mean_return`, `sharpe` and `expected_pnl` must name their units (event mean, daily portfolio
Sharpe, portfolio dollars) and are frozen before search. Ties prefer baseline, then lower
trial number. Report aligned portfolio improvement and event coverage alongside this score
so narrow high-return subsets are not mistaken for better capital outcomes.

For optimizer comparison use a predeclared five-seed equal-attempt-budget benchmark
on selection data, log *all* attempts and include their union in search history. Compare best
objective, baseline improvement, stability by quarter, duplicate rate and elapsed CPU time.
Do not select an optimizer or seed by holdout performance. Retain random as the reference;
no claim that TPE wins until this workload is measured. GP/CMA-ES are not initial dependencies
because this space is mainly discrete/categorical; other frameworks are not rejected on
unsupported claims that they are unmaintained or lack ask/tell.

## 9. Report and reproducibility

Fixed order: (1) manifest/header, (2) verdict and reasons, (3) sample/coverage/purge counts,
(4) baseline, (5) power, (6) trials/top ten and selection score, (7) diagnostics and caveats,
(8) holdout or not opened, (9) season/leg/sector/cap segments, (10) frozen BS calibration,
(11) leakage controls, (12) data/execution caveats, (13) research disclaimer.

Control status is `verified`, `failed`, `unavailable`, or `not_applicable`, tied to this
run's inputs; a test name alone cannot establish live data availability. Every statistic
has a defined sample size and unavailable reason. Parameter importance is descriptive and
optional, never a causal explanation; do not add fANOVA dependencies to the base install.

Canonical ledger and analytical report payloads exclude execution ID, wall clock, absolute
paths and elapsed time. Hash their sorted, versioned serialization with declared precision
and NULLs. A Markdown report includes separately persisted runtime metadata: byte-identical
regeneration applies to the **same stored run and report revision**; independent identical
runs share analytical hashes, not necessarily the Markdown hash. Opening holdout creates a
new immutable report revision. Use the run-directory layout and checked-in template in
section 15; independent runs and report revisions never overwrite each other.

## 10. Storage and replay

Allocate the next unused forward-only migration at implementation time; the OpenSpec number
is not a schema sequence. Portable types, application IDs, UTC timestamps and JSON as text.

- `backtesting_strategies`: immutable name/version, kind/instrument, title/description,
  original TOML/hash, ordered `param_1_name/value` through `param_10_name/value`, domain JSON,
  created/retired times. Unique `(name, version)`.
- `backtest_run`: strategy version, state/times, experiment manifest/hash, selection/holdout
  boundaries, purge IDs, universe/input revision refs, flags, seed, optimizer config and
  dependency versions, budget counters, chosen trial, contamination and report revision refs.
- `backtest_trial`: unique `(run_id, number, split)`, typed state/reason, attempt token,
  ten parameter pairs plus canonical params JSON, counts, objective and nullable metrics.
- `backtest_trade`: trial/event/security/contract identity, leg, currency/multiplier/quantity,
  cutoff and decision/fill timestamps, quote/input revision refs, prices, fees/debit/P&L,
  status/reason, exit rule and frozen target. No artificial price for unresolved trades.
- Supporting records under those ports: daily cash/positions/marks, immutable report bytes
  and revisions, retained normalized input snapshots, and shared holdout exposures. These
  are required records, not a constraint to exactly four physical tables.

Public SQL columns SHALL include `backtest_run(id, strategy_id, status)`,
`backtest_trial(id, run_id, number, split, state, params_json, n_events, mean_return, objective)`
and `backtest_trade(id, trial_id, event_id, contract, leg, entry_date, exit_date, net_pnl,
return_on_debit, status, reason)` in addition to the full fields described above. This pins
the checked-in report template's drill-down queries to the migration contract.

Four repository protocols cover these records and transactions; all enter conformance tests.
Run-owned normalized input snapshots live in the same database, survive observation cache
clear, and obey vendor retention rights. If entitlement forbids retaining needed data, the
run is labelled non-replayable; a hash alone is never proof that old inputs can be recovered.
Failed/partial runs and attempted variants remain visible. Publish completed reports only
after ledger/metrics commit; write files atomically and regenerate from persisted bytes if a
write fails. Exposures cannot roll back after outcomes have been seen. Test crash recovery,
concurrent holdout reservations and WAL-safe backup/restore.

Default retains every trial's trades. `--keep-trades best` may discard other leg details only
after final ranking, while retaining baseline/winner/holdout, all parameters/metrics, aligned
quarter matrix, attempt history and input manifest. It cannot erase inconvenient attempts
or make diagnostics irreproducible. State the reduced audit depth.

## 11. Commands, cost and runtime budgets

| Command | Purpose |
|---|---|
| `backtest strategy add --file F [--new-version]` | validate/store TOML |
| `backtest strategy list|show NAME|retire NAME` | browse/manage immutable versions |
| `backtest run NAME [--version N --start --end --index --sectors --data-mode strict\|retrospective --holdout-seasons 2 --optimizer none\|grid\|random\|optuna --trials --objective --seed --min-trades 200 --max-requests --out DIR --keep-trades all\|best --dry-run]` | baseline/search and manifest/report |
| `backtest holdout RUN [--trial N] [--reopen]` | reserve and score frozen choice |
| `backtest sample-size NAME` or `backtest sample-size --run RUN [--delta --alpha --power]` | latest completed baseline pilot or explicit run, never fetch a new pilot silently |
| `backtest report RUN [--out DIR]` | regenerate saved report revision |
| `backtest runs [NAME]` / `backtest trades RUN [--trial N]` | inspect table/json/csv |

Declare `long_running=True` and typed results/validation in the registry. Keep daily commands'
Nasdaq-100 default and backtests' S&P 500 default. Errors follow repository codes: usage 2,
config/entitlement 3, provider 4, insufficient data 5, unexpected internal failure 1.

`--dry-run` produces a cache-aware request range, snapshot/ledger size estimate, unique trial
count and CPU estimate from a bounded fixture/cached pilot; no bulk requests or outcomes.
Use configured request budget, default 1,000, as a hard ceiling across pagination, retries,
quotes, contracts and warm-up. Never prompt to exceed it or silently increase it. Uncertain
estimates show assumptions; exhaustion checkpoints coverage with exit 5 and `budget_exhausted`.
Resume fetching from retained observations under an explicit subsequent budget; optimizer
resume is not promised in v1 (restart deterministically from retained inputs).

Trials never call providers. Prefetch the selection-domain union into a pinned snapshot and
load holdout outcomes only after reservation. On a hypothetical 1,500-event two-leg baseline,
entry plus exit alone needs 6,000 contract/session quote lookups; cutoff/prior ramps,
mark-to-market, stops, pagination and retries add more. Cache reuse determines actual calls.
Measure before extending to `--index all`; no fixed '4x cost' or '500 trades guaranteed' claim.

Prefetch is quarter-batched when monitoring is enabled: collect the required union for the
current sampled quarter, checkpoint/monitor, then fetch the next. Start optimization only
once its fixed selection dataset is complete. Design 14 sampling and design 16 monitoring
flags belong to the same registry command models; holdout accepts the sequential-monitor
configuration frozen in its run manifest, never a new endpoint chosen after seeing results.

## 12. All-sector default and compatibility

`UniverseConfig.sectors` defaults to `GICS_SECTORS`; `SectorParams.sectors=None` means all.
Validate requested names against the GICS table. Explicit `--sectors` takes precedence over
both deprecated no-op flags. Warn once per invocation when either old flag is supplied;
never mutate an explicitly requested sector filter. Keep `hedge-sector`'s XLK beta proxy as
an informational benchmark and allow legitimate Information Technology filter/label literals.
Test behavior across core defaults, registry/CLI/API models, help and generated frontend;
do not ban every occurrence of a legitimate sector name in source. These intentional default
changes do not rewrite historical 0018 run manifests. `options backtest`/`sweep` retain their
command and frozen strategy semantics; 0030's close-trigger delay is scoped to this harness.

## 13. Delivery boundaries

No routing or live recommendation promotion. Ship one implementation PR after planning
ancestry is merged, in ~two-hour tasks with the capability gate first. The default twelve
quarters support an exploratory pilot, not a promise of significance. Strict historical
coverage, actual optimizer superiority and live request/runtime estimates remain empirical
questions; report failure/insufficiency honestly rather than widening data until a result wins.

## 14. Representative sampling before expensive data collection

The population is a declared **historical candidate frame**, not 'the stock market'. Default:
US-listed common-stock issuer/earnings events within the point-in-time S&P 500, all GICS
sectors, $5B–$200B cap, in the stated calendar quarters. Generalization is limited to that
frame and to the strategy's availability/eligibility rules. `--index all` changes the frame,
not the requirement to download all option chains. A complete cheap metadata frame is needed
to draw a probability sample; expensive contract/quote histories are fetched only for sampled
events plus their warm-up. State metadata coverage/cost separately from quote cost.

Build historical frame membership and strata using data available by the earliest allowed
decision cutoff for that event in the declared search space. Preserve stable issuer IDs,
listing/delisting dates, membership effective intervals, point-in-time sectors/cap and event
vintages. Today's survivors cannot represent historical membership. Without those inputs,
strict sampling reports unavailable coverage (exit 5 if no usable frame); retrospective mode
may sample today's cohort with explicitly limited inference. Never silently claim the latter
is representative of historical US equities. A frame defined using earliest-cutoff knowledge
is deliberately narrower than events first confirmed later; count that exclusion.

Default `--sampling stratified --events-per-season 150 --sample-seed SEED`. If sample seed
is omitted, derive it from the printed run seed with a versioned domain separator. Each
calendar-quarter × GICS-sector × market-cap-band is a stratum, using bands
`[5B,25B)`, `[25B,100B)`, `[100B,200B]`. In each quarter:

1. Let `N_h` be candidate events in each nonempty stratum; allocate `min(2,N_h)` to each.
2. Allocate the remaining budget proportionally to remaining `N_h - allocated_h`, using
   largest remainders, capped at `N_h`, ties by stable stratum ID, until reaching
   `min(150, sum(N_h))`. If an explicit budget cannot meet all stratum minima, exit 2 and
   print the minimum; do not silently omit sectors. Singletons are census cells with flags.
3. Uniformly sample without replacement within each stratum using a recorded seeded RNG,
   canonical sorted issuer/event IDs and a versioned algorithm. Persist the selected and
   unselected IDs, population counts, allocation, seed, probability `pi_i=n_h/N_h`, weight
   `w_i=1/pi_i`, frame/input hashes and split in owned storage **before fetching outcomes**.
4. Freeze the same sampled IDs for all candidate strategies and sensitivity runs. Separate
   selection/holdout metadata manifests may be stored, but holdout outcomes stay unread.
   Every trial must account for every sampled event: filled, strategy abstention, data
   unavailable, purged or unresolved. Do not replace missing quotes or poor outcomes with
   'better' names. A new seed/window is a new recorded experiment, not a clean unseen sample.

150 is a **candidate request-budget default**, not 150 resolved or independent trades.
Twelve quarters cap the initial draw at 1,800 candidates before exclusions, with at most
1,500 selection candidates and 300 holdout candidates. Three prior ramps, repeated issuers,
quote gaps and purge lower usable information. Power determines whether future additional
quarters or a larger predeclared sample is warranted; adding optimizer trials adds no data.
`--sampling census` is explicit for small frames or a deliberately funded full-frame run.

Representation audit: by quarter, sector, cap band, BO/AC release, exchange and issuer, show
frame N, sampled n, weighted share, eligible/filled/resolved n and weighted coverage. Compare
sample/frame marginal shares, flag absent cells, report unique issuers, largest issuer weight
and reasons for historical-frame gaps. Break down missingness by the same strata; no high
coverage percentage proves missing observations are ignorable. A >10 percentage-point loss
in weighted representation in a sector/cap marginal or an empty nonempty-frame cell raises
`coverage_imbalance` (declared diagnostic threshold, not a statistical test). Historical
survivorship/revision gaps independently force the research-only limitation.

Publish unweighted event statistics and design-weighted estimates side by side. Weighted
mean is `sum(w_i*r_i)/sum(w_i)` on the stated resolved domain; weighted quantiles use inverse
weighted empirical CDF (smallest return reaching the requested cumulative weight), explicitly
different from unweighted type-7 interpolation. Weighted sample dispersion uses denominator
`sum(w)-sum(w^2)/sum(w)`. The default objective uses this weighted event mean when sampling
is stratified; census weights reduce to one. Carry weights through common season resamples.
Missing outcomes do not disappear from coverage or loss-bound summaries, and a resolved-only
estimate is labelled conditional on observed execution, not an unbiased full-frame estimate.
Do not invent nonresponse weights without a justified missingness model.

Keep the realizable paper portfolio of **sampled trades** separate: survey weights do not
buy fractional contracts or multiply portfolio cash into hypothetical whole-market profits.
Report sampling-weight effective size `n_weight=(sum(w))^2/sum(w^2)` beside raw n. A planning
sensitivity may use `n_weight/DE` but must label the separable weighting/cluster approximation;
it is not extra evidence and cannot increase n. Also show issuer-cluster sensitivity for
repeated names; if quarter/issuer inference disagree, retain an inconclusive verdict. The
bootstrap is an exploratory superpopulation quarter model, not an exact design-based survey
variance estimator; exact two-stage survey inference is outside v1's claims.

## 15. Markdown artifacts and SQLite drill-down

The checked-in template is [report-template.md](report-template.md). It is a required renderer
contract, with `template_version=1`, not a prose sketch left for implementation. Store outputs:

```text
runs/backtest/
  README.md                                      index of locally saved runs
  YYYY-MM-DD--strategy-slug--vN--run-id/
    README.md                                    stable run index, latest revision links
    report-r001.md                               human report; never overwritten
    report-r002.md                               only when holdout/revision is added
    sample.md                                    frame, strata, probabilities and exclusions
    trials.md                                    all attempts/parameters/metrics, not only top ten
    trades/trial-0000-selection-0001.md            retained trades, <=500 rows per shard
    trades/trial-0000-holdout-0001.md              written only after opening
    queries.sql                                  read-only SQLite drill-down examples
```

Titles name strategy/version, window, run ID, baseline/optimized state and verdict. Markdown
contains actual sampled IDs/weights, aggregate coverage, parameters, scalar results and all
retained normalized trade rows, with links between report and appendices. Very large sample
appendices can use <=500-row shards linked from sample.md. Do not publish licensed raw
vendor payloads or secret DB URLs; numeric experiment results follow data retention rights.
`--keep-trades best` explicitly marks discarded trial details in trials.md and retains all
attempt summaries. A run saved twice regenerates its existing revision; another run never
clobbers it. The root/run indexes update atomically after artifacts exist.

SQLite remains authoritative. Persist template version, normalized report inputs, Markdown
bytes/path/hash and companion artifact hashes under repository ports. File-write failure
leaves a completed database result with `artifact_pending`; `backtest report RUN` repairs it
without data fetch or re-optimization. The chosen output root defaults to `runs/backtest/`
and `--out` substitutes that root while preserving the layout. The skill copies the report
(and linked appendices when requested) to a configured vault destination; no guessed path.

Provide both `sobres backtest trades RUN --trial 0 --format csv` and portable read-only SQL
using named `:run_id`/`:trial_number` bindings. The template includes SELECTs against
`backtest_run`, `backtest_trial`, `backtest_trade` (defined columns, deterministic ordering).
`queries.sql` contains only SELECT/WITH statements and comments, never mutation statements.
The CLI reports a redacted/local DB location or `sobres db info` instructions; it does not
paste credential-bearing connection URLs. A SQLite user can inspect with
`sqlite3 -readonly /path/to/sobres.db`, set `.parameter` values, and `.read queries.sql`.
Validate queries against the migrated fixture database and report their expected counts.

## 16. Monitoring and early stopping without repeated-p-value bias

Monitoring is an outer experiment/data-collection policy, not Optuna pruning. Freeze its
endpoint, strategy, sample, look schedule, error budget and stop rules before outcomes are
read. Flags: `--monitor off|futility|sequential` (default `futility`),
`--monitor-min-seasons 10`, `--monitor-edge 0.05`, `--monitor-alpha 0.05`.
Collect/evaluate complete chronological quarters, sharing cached inputs. A progress callback
emits quarter/counts, requests spent/remaining, data failures, eligible events, descriptive
P&L, monitor state and next planned look. CLI renders progress on stderr; API jobs use the
existing event channel. Append a checkpoint to storage after each complete quarter, not just
at the end. Never expose unopened holdout outcomes through monitoring.

**Default futility mode** monitors the frozen baseline on selection quarters. It may stop
on an exhausted hard request budget, an unrecoverable capability gap, or an upper feasibility
bound showing that even all remaining sampled candidates cannot reach the minimum required
event/season count. It does not stop merely because the first few trades lose. After ten
complete quarters it may also use the bounded-endpoint futility e-process below; that stop
means 'this conservative research endpoint did not justify continuing', not proof that the
uncapped strategy loses money. Search does not begin on an incomplete baseline dataset.
No automatic sample enlargement or new seed occurs after a stop.

**Optional sequential evidence mode** applies to one predeclared fixed strategy on previously
unseen confirmation quarters, with baseline comparison descriptive. It is incompatible with
adaptive candidate changes, reopened/overlapping outcomes, retrospective inputs, unresolved
positions or a non-replayable run. For an optimized candidate, freeze it and reserve the
complete confirmation manifest before the first outcome read. Early stopping consumes the
experiment's confirmation lock; unused quarters are not recycled to try a different winner
under that experiment. Two default holdout quarters are insufficient: print
`monitor_unavailable: too_few_seasons` and keep descriptive/budget progress.

Statistical endpoint is deliberately bounded: `Z_g = min(R_g, 1)`, where `R_g >= -1` is the
complete quarter's net return on the fixed, cash-funded long-option **sleeve**, including idle
cash and commissions. No leverage/borrowing is allowed for this monitor; invalid lower bounds
or missing marks disable evidence. The gain cap of +100% per quarter and the risk denominator
are frozen and printed; raw uncapped returns remain in the main report. A 5% edge here is a
**quarterly sleeve return**, not the 5% event-return power target. These endpoints must never
share an unlabeled number. Weights do not multiply portfolio cash.

Use a simple predeclared nonnegative betting e-process (Ville's maximal inequality; see
research.md). It tests explicit **conditional** hypotheses across ordered quarters, not an
iid trade-mean t-test. Let alpha=.05 split equally into success/futility budgets, so each
boundary is `1/(alpha/2)=40`. With three fixed betting fractions b in {1/8,1/4,1/2}:

```text
E_success(t) = mean_b product_{g<=t} (1 + b * Z_g)
E_futility(t) = mean_b product_{g<=t} (1 + b/(1-delta) * (delta-Z_g))
```

Here `0 < delta < 1` (default .05). Under H0-success:
`E[Z_g | information before g] <= 0`, each factor has conditional expectation <=1 and is
nonnegative; the mixture starts at 1. Under H0-futility:
`E[Z_g | information before g] >= delta`, the corresponding futility process has the same
property. Therefore each has probability at most its allocated alpha of ever crossing its
boundary **under that stated null**, even with continuous checking. Dependence within a
quarter is absorbed in its portfolio return; across-quarter conditional hypotheses are
stronger/different than a claim about the unconditional average of historical quarters.
Do not describe this as a generic p-value for the event mean or a forecast of future profits.

Update in log space; persist products, running maxima and endpoint observations for exact
resume. An anytime p-bound for each stated null is `min(1, 1/running_max(E))`, labelled with
its own hypothesis and spent family budget. At/after the minimum ten complete quarters:

- success crossing in eligible sequential confirmation mode -> `stopped_success`, meaning
  sequential evidence against the specified nonpositive conditional-mean null;
- futility crossing -> `stopped_futility`, meaning evidence against the stated persistent
  minimum conditional edge in the **capped** metric, not proof about uncapped expected profit;
- both running maxima crossed, e.g. because regimes changed -> `stopped_conflict`, inconclusive;
- no crossing -> continue until fixed horizon/budget, then complete with no invented result.

The ten-quarter floor is an engineering guard, not needed for the e-process inequality and
not a promise that the procedure will stop quickly. It may be very conservative for modest
returns. Report this cost/power tradeoff; don't promise to save money on every run. A capped
mean above zero is a conservative positive signal about uncapped returns, while capped
futility does not establish uncapped futility. Further confirmation remains separate from
selection; early success does not override any of design 7's independent reporting gates or
authorize trades. Success is unavailable in default selection-only monitoring.

All candidate/sampler experiments sharing a confirmation dataset must share the frozen
error budget. V1 permits just one sequential candidate per exposure manifest; multiple
candidate evidence requires a new preregistered family allocation, not alpha .05 per trial.
No ordinary bootstrap/Wilson p-value triggers an early-success stop. Complete each scored
optimizer trial on the same fixed selection dataset; partial trials are `stopped`/unranked.
Provider fetching stops at a checkpoint and issues no requests for remaining quarters after
an early stop. Final Markdown is still mandatory, with stop reason/time/look, alpha, endpoint,
observed/remaining quarters, requests spent/avoided estimate and links to the full history.
Remaining request savings are estimates, not billed-dollar savings unless prices are known.
