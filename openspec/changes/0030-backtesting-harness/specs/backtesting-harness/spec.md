# backtesting-harness. delta (0030)

## ADDED Requirements

### Requirement: Strategies are named and stored before they are tested

Every strategy SHALL be added to the `backtesting_strategies` table from a strategy file
before any run. A row SHALL hold the name, version, instrument, title, description, the full
file text and its sha256, and up to ten parameters as `param_N_name` / `param_N_value`
column pairs holding the as-is values. A strategy SHALL declare at most ten parameters.

#### Scenario: BH31 A run needs a stored name
- **WHEN** `backtest run my-idea` runs and no strategy named `my-idea` exists
- **THEN** it SHALL exit 2 with a message naming `backtest strategy add --file`
- **AND** no `backtest_run` row SHALL be written

#### Scenario: BH6 Eleven parameters are refused
- **WHEN** a strategy file declares eleven parameters
- **THEN** `backtest strategy add` SHALL exit 2 naming the limit of ten
- **AND** a file with ten parameters SHALL store all ten names and values in `param_1` to `param_10`

#### Scenario: BH32 A changed file is a new version
- **WHEN** a stored strategy's file is edited and added again under the same name
- **THEN** the command SHALL exit 2 unless `--new-version` is given
- **AND** with `--new-version` the old version SHALL remain readable with its own runs

### Requirement: No information after the cutoff

Strategies SHALL read inputs only through a point-in-time view at the decision cutoff, using
each input's availability time (design 3). Every fill SHALL be at the close of a session
strictly after the cutoff it was decided on.

#### Scenario: BH8 Reading the future raises
- **WHEN** a strategy asks the view for a close, quote, earnings version or rate available after the cutoff
- **THEN** the view SHALL raise `LookaheadError` and the run SHALL fail with exit 1 naming the strategy and input

#### Scenario: BH9 Post-cutoff data cannot move a decision
- **WHEN** every observation available after a cutoff is replaced with random values
- **THEN** every entry decision at that cutoff SHALL be unchanged

#### Scenario: BH10 Fills follow the cutoff
- **WHEN** `bracket-call` decides at the close of report date D
- **THEN** the entry fill SHALL be at the close of the next session after D, never at D

### Requirement: Deterministic runs

The same strategy version, pinned inputs, calendar, seeds, dependency/code versions and
configuration SHALL produce identical canonical analytical ledger/report hashes. Runtime
IDs, paths and timestamps SHALL be stored separately. The same saved report revision SHALL
regenerate byte-identical Markdown. Every generated seed SHALL be printed.

#### Scenario: BH12 Same inputs, same hash
- **WHEN** a fixture run executes twice with seed 7, once with logging at DEBUG
- **THEN** canonical analytical ledger/report hashes SHALL match, independent of runtime IDs
- **AND** regenerating either stored report revision SHALL preserve its own Markdown sha256

#### Scenario: BH28 Optuna is reproducible
- **WHEN** the Optuna optimizer runs 20 trials twice with the same seed
- **THEN** the parameters of every trial SHALL be identical in order

### Requirement: The current strategy is the first one tested

`bracket-call` v1 SHALL implement the 0028 report trade with its as-is parameters: cutoff on
the report date (11 sessions before the reaction session), legs largest ITM and smallest OTM,
expiry `after_10bd`, exit at the close of the session before the reaction session, ask in and
bid out, with no minimum-ramp exclusion. Scheduled exits SHALL be decided before their fill;
close-observed stop/target triggers SHALL fill no earlier than the next close. The as-is
parameter set SHALL be trial 0 of every run, with fill and dividend policy fixed in search.

#### Scenario: BH13 As-is dates match the 0028 report
- **WHEN** a BO release on 2026-10-22 is replayed with the as-is parameters
- **THEN** the cutoff SHALL be 2026-10-07, the entry fill the 2026-10-08 close and the exit the 2026-10-21 close
- **AND** the trade SHALL record the Black-Scholes target price computed at the cutoff

#### Scenario: BH24 Trial zero is the as-is set
- **WHEN** any optimizer runs
- **THEN** trial 0 SHALL carry the as-is values of all ten parameters

### Requirement: Statistical report

Each run SHALL report, per trial and for the baseline: number of events and trades, mean, sd,
p5, p25, p50, p75 and p95 of return on debit, bootstrap confidence intervals, a one-sided
p-value for positive mean, win rate with an explicitly iid descriptive Wilson interval,
Sharpe, Sortino, maximum drawdown, CVaR 5%, profit factor and expected profit per trade and
per season. Availability, sampling weights and cluster guards SHALL follow design 5/14;
unsupported statistics SHALL be NULL with reasons. Every number SHALL carry its sample size.

#### Scenario: BH17 Quantiles known answer
- **WHEN** returns are -0.5, -0.2, 0.0, 0.1, 0.4, 1.2
- **THEN** p25 SHALL be -0.15, p50 0.05 and p75 0.325 (linear interpolation, type 7)

#### Scenario: BH26 Report sections in order
- **WHEN** a run's report is written
- **THEN** it SHALL follow report-template.md and design 15 with sections in order, and `backtest report RUN` SHALL regenerate that revision byte-identical from stored rows

### Requirement: Sample size is stated, not assumed

Each report SHALL state the trades required to detect edges of 2%, 5% and 10% at alpha 0.05
and power 0.80, inflated by the measured within-season design effect, beside the trades
achieved, the effective sample size and the minimum detectable edge. Planning SHALL use
selection-only estimates, unequal-cluster correction and ICC sensitivity; selection and
holdout counts SHALL NOT be pooled to claim independent-test power.

#### Scenario: BH20 Power known answer
- **WHEN** sigma is 0.70, delta 0.05, alpha 0.05 one-sided and power 0.80
- **THEN** the required events SHALL be 1,212, and with 150 events per season and intraclass correlation 0.01 they SHALL be 3,018
- **AND** a run with fewer resolved events than required SHALL be labelled `underpowered`

### Requirement: Search is honest about multiplicity

Optimizer trials SHALL be evaluated on selection seasons only. The report SHALL give the
reality-check p-value across all trials, the deflated Sharpe ratio and the probability of
backtest overfitting of the best trial, and SHALL read `research/inconclusive` with every
failing condition named until all conditions of design 7 hold.

#### Scenario: BH25 Held-out seasons are invisible to search
- **WHEN** a run with two held-out seasons completes 50 trials
- **THEN** no trial's events SHALL include a held-out season release

#### Scenario: BH23 Overfit diagnostic has a known answer
- **WHEN** a fixed matrix with independently enumerated CSCV ranks has half its valid partitions at or below the out-of-sample median
- **THEN** PBO SHALL equal 0.5 and the verdict SHALL remain `research/inconclusive`
- **AND** a random noise realization SHALL NOT be required to pass an arbitrary deterministic PBO threshold

#### Scenario: BH35 Held-out seasons open once
- **WHEN** `backtest holdout RUN` runs a second time
- **THEN** it SHALL exit 2, and with `--reopen` it SHALL proceed and stamp the run `holdout-contaminated` in every artifact

### Requirement: Persistence

Runs, trials and trades SHALL be stored through repository protocols in the shared
conformance suite. `sobres cache clear` SHALL NOT delete them.

#### Scenario: BH33 A fixture run is stored end to end
- **WHEN** a fixture run with 5 grid trials completes
- **THEN** one `backtest_run`, 5 `backtest_trial` rows with ten parameter column pairs each, and one `backtest_trade` row per trade SHALL exist

#### Scenario: BH5 Cache clear keeps backtests
- **WHEN** `sobres cache clear` runs after a backtest
- **THEN** every backtest row SHALL remain

### Requirement: The harness is not options-only

The strategy contract SHALL support equity strategies through the same engine, statistics and
storage.

#### Scenario: BH16 Buy and hold known answer
- **WHEN** `buy-and-hold` buys 10 shares at a 100.00 close and sells at 110.00 with no commission
- **THEN** net P&L SHALL be 100.00 and return 0.10

### Requirement: Backtest skill

`.claude/skills/backtest/SKILL.md` SHALL add, run and report strategies through the
commands only, save Markdown artifacts under design 15, copy to a vault destination when
configured, and never trade or change settings. A missing vault path SHALL preserve and link
the local result without guessing a destination.

#### Scenario: BH37 The skill names only real commands
- **WHEN** the invariant suite runs
- **THEN** every `sobres` command and flag in the skill SHALL exist in the registry

### Requirement: Historical capability and sampling frame are verified

Preflight SHALL verify historical data capabilities and frame provenance before bulk quote
fetching. Strict availability and explicit retrospective research SHALL follow design 3/14.
A final earnings calendar or current universe SHALL NOT establish historical membership or
confirmation. Provider timestamps SHALL NOT be backdated to satisfy the cutoff.

#### Scenario: BH38 Revised-only earnings cannot establish a historical decision
- **WHEN** the only event version is available after the entry cutoff
- **THEN** strict mode SHALL exclude it with `unavailable_at_cutoff`, and zero usable events SHALL produce exit 5 and a coverage report
- **AND** explicit retrospective mode SHALL identify the substitution and retain an inconclusive research label

#### Scenario: BH39 Warm-up does not inflate the sample
- **WHEN** a 12-quarter evaluation needs three prior ramps
- **THEN** up to 18 months of available warm-up SHALL be separately loaded and budgeted, never counted as outcome events
- **AND** missing history SHALL be counted without silently changing the evaluation start

#### Scenario: BH40 Current universe metadata cannot pass the strict view
- **WHEN** an old cutoff has only current membership, sector or shares available
- **THEN** strict mode SHALL mark the historical frame unavailable rather than expose current data as if known then
- **AND** retrospective mode SHALL name the affected fields and survivor-cohort limitation

### Requirement: Execution preserves causality and unresolved loss exposure

The engine SHALL enforce design 4's scheduled versus observed exit distinction, fixed
contract IDs, fee-inclusive event debit, quote quality, and explicit unresolved loss bounds.
The baseline SHALL preserve the actual 0028 decision rules rather than add an unrequested
positive-ramp gate.

#### Scenario: BH41 Scheduled exit and observed trigger have different cutoffs
- **WHEN** a position entered Oct 8, 2026 has a precommitted Oct 21 exit, and its stop is first observed at the Oct 12 close
- **THEN** the stop order SHALL fill no earlier than Oct 13 at the observed executable bid, not at the stop level or Oct 12 quote
- **AND** without the trigger the precommitted exit MAY fill Oct 21 because its decision predates that close

#### Scenario: BH42 Missing exit remains economically visible
- **WHEN** one leg of an entered bracket has no executable pre-event exit
- **THEN** the event SHALL remain unresolved with full-debit-loss-bound reporting and SHALL NOT become an abstention, disappear, or get a fabricated exit quote
- **AND** the trial SHALL be ineligible for optimization and affirmative evidence

#### Scenario: BH43 Negative ramp is valid in the original baseline
- **WHEN** three prior events have a negative median ramp but the resulting target IV remains positive
- **THEN** baseline `min_ramp_points=none` SHALL retain the event if other gates pass
- **AND** an explicitly selected zero threshold SHALL be recorded as a different candidate

#### Scenario: BH44 Quote quality and atomic brackets
- **WHEN** either bracket leg has a stale, after-close, crossed, zero executable bid, insufficient size or unsupported contract quote
- **THEN** the bracket entry SHALL abstain as a whole with the exact reason
- **AND** an eligible bracket SHALL keep the cutoff-selected IDs after tomorrow's spot changes

#### Scenario: BH45 Forecast accuracy uses the forecast horizon
- **WHEN** a trade exits before its frozen BS target date
- **THEN** calibration SHALL compare the frozen forecast with that contract's target-date observed mid, separately from execution P&L
- **AND** missing target quotes or unsupported dividend pricing SHALL remain unavailable

### Requirement: Dependence and adaptive search limits are explicit

Statistical inference SHALL follow design 5–8, retaining whole-quarter clusters, shared
resamples and aligned portfolio comparisons. Fixed-candidate diagnostics SHALL NOT be
presented as calibration of adaptively selected candidates. Search validity constraints
SHALL be applied before scoring, and incomplete evidence SHALL remain inconclusive.

#### Scenario: BH46 Two quarters cannot imply statistical confirmation
- **WHEN** a held-out run has two complete quarters and 1,000 event rows
- **THEN** the report SHALL show G=2 and `too_few_seasons`, with cluster inference unavailable and `research/inconclusive`
- **AND** duplicating event or leg rows SHALL NOT increase the quarter count

#### Scenario: BH47 Weighted cluster-size planning
- **WHEN** quarter sizes are 50 and 150 for a planning example with rho .01
- **THEN** m_star SHALL be 125 and DE SHALL be 2.24, not 1.99 from the arithmetic mean size
- **AND** the two-quarter pilot SHALL NOT claim its fitted ICC is reliable

#### Scenario: BH48 Common matrix distinguishes abstentions from failures
- **WHEN** a candidate skips an event by its declared rule and another entered event lacks an exit
- **THEN** the former SHALL remain cash in the common calendar portfolio and the latter SHALL retain a loss bound and failure flag
- **AND** neither case SHALL be removed by a cross-trial complete-case intersection

#### Scenario: BH49 Adaptive diagnostics are descriptive
- **WHEN** Optuna TPE selected candidates using the selection returns
- **THEN** reality-check, DSR and PBO output SHALL carry `adaptive-search/descriptive` and SHALL NOT certify the adaptive procedure

#### Scenario: BH50 Fills are not optimized and budgets include baseline
- **WHEN** a 100-attempt Optuna or random search starts
- **THEN** trial 0 SHALL be baseline, every search candidate SHALL use ask/bid and fixed commissions, and sensitivities SHALL NOT affect ranking
- **AND** duplicates/invalid attempts SHALL consume the declared attempt budget without inflating unique candidate or event counts

#### Scenario: BH51 CLI and grid budgets agree
- **WHEN** `--optimizer none --trials 200` is supplied, or exhaustive grid cardinality exceeds its trial budget
- **THEN** the command SHALL exit 2 before scoring with an actionable correction

#### Scenario: BH52 Unavailable metric is not fabricated
- **WHEN** a sample is empty, has constant returns, an undefined denominator or insufficient clusters
- **THEN** affected statistics SHALL serialize as NULL with specific reasons rather than NaN, Infinity or a favorable zero
- **AND** the report SHALL state which sample size and convention each available number uses

### Requirement: Holdout exposure survives retries and renamed runs

An experiment manifest and chosen candidate SHALL be frozen before a transactional exposure
reservation and outcome load. The shared exposure registry SHALL match overlapping outcome
intervals independently of strategy name, run ID and data fingerprint, as in design 7/10.

#### Scenario: BH53 New run IDs cannot reset a used test
- **WHEN** a second run changes its name, parameters or data hash but overlaps previously opened holdout event outcomes
- **THEN** clean opening SHALL be refused with exit 2; explicit `--reopen` SHALL stamp affected reports and exports contaminated

#### Scenario: BH54 Concurrent or interrupted openings
- **WHEN** two processes try to open the same holdout, or one crashes after outcomes are loaded
- **THEN** at most one reservation SHALL succeed, and recovery SHALL retain the exposure and frozen candidate
- **AND** a read-only report regeneration SHALL use persisted results without evaluating another candidate

#### Scenario: BH55 Purge follows the whole search domain
- **WHEN** one parameter candidate can hold across a split boundary although baseline does not
- **THEN** the frozen maximum-horizon purge/embargo SHALL remove the overlapping selection event for all candidates and record its ID
- **AND** changing held-out outcomes SHALL change no selection decision, score, sample choice or pilot power estimate

### Requirement: Evidence persists beyond cache clearing and output failures

Owned repositories SHALL retain immutable input/report revisions, attempt histories, daily
portfolio records and exposure records in addition to strategy/trial/trade rows. Supporting
records MAY use additional physical tables. Retention limits SHALL be explicit.

#### Scenario: BH56 Revised source and cleared cache
- **WHEN** the provider revises observations after a completed run and the observation cache is cleared
- **THEN** replay SHALL resolve retained run inputs and reproduce analytical hashes without fetching revised data
- **AND** a retention restriction SHALL mark the run non-replayable instead of treating a content hash as recoverable input

#### Scenario: BH57 Output failure is repairable
- **WHEN** SQLite commit succeeds but Markdown file writing fails
- **THEN** the run SHALL record `artifact_pending` and `backtest report RUN` SHALL repair the artifacts without fetching data or rerunning search
- **AND** revisions and independent runs SHALL never overwrite each other's artifacts

#### Scenario: BH58 Request budget is a hard shared ceiling
- **WHEN** quotes, contracts, pagination, retries and warm-up exhaust the configured request budget
- **THEN** fetching SHALL checkpoint with `budget_exhausted` and exit 5, never silently exceed the cap or present partial data as complete
- **AND** optimizer trials SHALL perform no provider calls

### Requirement: Sampling represents a declared historical population

Sampling SHALL follow design 14 before expensive outcome collection: seeded stratified
sampling without replacement by quarter, GICS sector and cap band, historical frame
provenance, inclusion probabilities, weights, immutable IDs and honest coverage limitations.
Default sample size SHALL be 150 candidate events per quarter, not a requirement to fetch
the whole market or to obtain 150 successful trades. Sampling SHALL be independent of future
returns, quote success and optimization results.

#### Scenario: BH59 Stratified draw and weights are reproducible
- **WHEN** a quarter has three strata of 100, 50 and 10 candidates and a budget of 20
- **THEN** the two-per-nonempty-cell plus largest-remainder rule SHALL allocate 11, 6 and 3 events respectively
- **AND** their inclusion probabilities SHALL be 11/100, 6/50 and 3/10, with inverse weights persisted
- **AND** the same seed/frame SHALL select the same IDs regardless of provider row ordering

#### Scenario: BH60 Missing observations do not trigger replacement
- **WHEN** a sampled event lacks quotes or its later outcome is unfavorable
- **THEN** it SHALL remain in sample accounting without substitution; every candidate SHALL see the same frozen sampled IDs
- **AND** changed post-cutoff outcomes SHALL change no sampled ID or inclusion probability

#### Scenario: BH61 Representation is audited over time
- **WHEN** a historical universe contains a subsequently delisted member or an old sector classification
- **THEN** strict frame construction SHALL use the historical record and preserve its eligibility independently of today's membership
- **AND** unavailable historical records SHALL produce explicit frame gaps, never a whole-market representative claim

#### Scenario: BH62 Weights and scope appear beside results
- **WHEN** sampled strata have different inclusion probabilities
- **THEN** the report SHALL show weighted and unweighted event statistics, raw n, weight-effective n, sector/cap/quarter coverage and missingness
- **AND** weights SHALL NOT multiply cash or contracts in the executable sampled portfolio
- **AND** weighted mean of returns .10 and .30 with weights 2 and 1 SHALL be 1/6, while unweighted mean SHALL be .20

#### Scenario: BH63 Small budgets and coverage gaps are explicit
- **WHEN** a requested sample budget is below the sum of stratum minima
- **THEN** sampling SHALL exit 2 naming the minimum rather than dropping a sector
- **AND** subsequent empty observed strata or a >10 percentage-point weighted marginal loss SHALL flag `coverage_imbalance` without silently changing weights

### Requirement: Reports have a durable template and database drill-down

Every completed run SHALL save the Markdown bundle defined in design 15 and render the
checked-in report-template.md with meaningful titles, versioned collision-free paths,
linked sample/trial/trade appendices, and read-only SQL tied to the persisted run ID.

#### Scenario: BH64 A complete report bundle is saved
- **WHEN** two runs of the same strategy finish on one date
- **THEN** each SHALL have a separate dated/versioned/run-ID directory under `runs/backtest/` (or the explicit output root), a report revision, sample.md, trials.md, retained trade shards and queries.sql
- **AND** no unresolved template placeholders SHALL remain; indexes SHALL link both runs

#### Scenario: BH65 SQL matches the report
- **WHEN** the template's bound read-only queries execute against the migrated fixture database
- **THEN** they SHALL return exactly one matching run and the expected trial/trade counts with deterministic ordering
- **AND** the queries SHALL contain no data mutations, secret URLs or reads of unpersisted holdout outcomes

#### Scenario: BH66 Artifact detail and reduced retention are explicit
- **WHEN** a run has more than 500 retained trade rows or uses `--keep-trades best`
- **THEN** linked Markdown shards SHALL preserve all retained normalized trade rows, and discarded trial details SHALL be identified in trials.md
- **AND** report/sample/parameter/attempt summaries SHALL remain in both SQLite and the Markdown bundle

### Requirement: Reuse decisions are proven before engine expansion

Implementation SHALL follow ADR-001: reuse maintained Optuna rather than implement Bayesian
search, reuse existing 0018/0028 math, and complete the bounded LEAN/Nautilus compatibility
spike before expanding execution machinery. Tool maintenance facts SHALL be version-dated.

#### Scenario: BH67 Engine adoption needs comparable evidence
- **WHEN** a candidate external engine is assessed
- **THEN** the spike SHALL report the same known-answer ledger, timing, missing-exit, early-close and replay cases, adapter effort, version/platform support and storage impact
- **AND** only an adapter that preserves the contract and reduces expected maintenance SHALL replace the existing replay path

### Requirement: Progress and stopping respect sequential error control

The harness SHALL implement design 16's predeclared monitor, emit progress/checkpoints after
complete quarter batches, and stop further outcome fetching when a registered boundary is
reached. It SHALL distinguish budget/capability/feasibility stops, statistical futility and
eligible sequential evidence. Partial trials SHALL NOT compete with fully evaluated trials.

#### Scenario: BH68 A feasibility stop saves further fetches
- **WHEN** resolved events plus every remaining sampled candidate cannot reach the declared minimum
- **THEN** default monitoring SHALL checkpoint `stopped_futility` with the arithmetic reason and issue no remaining quarter requests
- **AND** a partial Markdown report SHALL still include spent requests, remaining sample and inconclusive status

#### Scenario: BH69 Betting processes have independent known answers
- **WHEN** the first bounded quarter return is zero and delta is .05
- **THEN** E_success SHALL equal 1 and E_futility SHALL equal 463/456 under the three declared equal-mixture bets
- **AND** zero processed quarters SHALL initialize both processes to 1, each threshold SHALL be 40 at family alpha .05, and factors SHALL remain nonnegative for all Z in [-1,1]

#### Scenario: BH70 Early success has prerequisites
- **WHEN** the registered success process crosses its boundary after the minimum complete quarters on a fixed untouched candidate
- **THEN** sequential mode SHALL record `stopped_success`, stop requests, preserve the exposure/error ledger and state the conditional null and capped quarterly endpoint
- **AND** retrospective, contaminated, selection-only or two-quarter runs SHALL NOT receive an early-success claim

#### Scenario: BH71 No ordinary-p-value peeking or regime pruning
- **WHEN** a bootstrap p-value temporarily falls below .05, or an optimizer candidate loses in its first quarter
- **THEN** neither SHALL trigger an early-success declaration or an ordinary fully ranked trial from partial data
- **AND** any statistical stop SHALL name the predeclared sequential boundary, while descriptive metrics at random stopping time SHALL be labelled as such

#### Scenario: BH72 Monitoring resumes without resetting error budgets
- **WHEN** a process restarts after a completed-quarter checkpoint
- **THEN** replay SHALL restore cumulative products, maxima, consumed exposure, sample and alpha without double-counting a quarter
- **AND** if both success and futility histories cross, the result SHALL be `stopped_conflict` and inconclusive
