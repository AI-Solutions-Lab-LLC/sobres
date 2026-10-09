# backtesting-harness. delta (0030)

## ADDED Requirements

### Requirement: Strategies are named and stored before they are tested

Every strategy SHALL be added to the `backtesting_strategies` table from a strategy file
before any run. A row SHALL hold the name, version, instrument, title, description, the full
file text and its sha256, and up to ten parameters as `param_N_name` / `param_N_value`
column pairs holding the as-is values. A strategy SHALL declare at most ten parameters.

#### Scenario: BH31 A run needs a stored name
- **WHEN** `backtest run my-idea` runs and no strategy named `my-idea` exists
- **THEN** it SHALL exit 2 with a message naming `backtest strategy add`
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

The same strategy version, inputs fingerprint, seed and sobres version SHALL produce the
same trades and the same report, apart from the run id, creation time and provider request
count lines. The seed SHALL be printed in every report.

#### Scenario: BH12 Same inputs, same hash
- **WHEN** a fixture run executes twice with the same seed
- **THEN** the data fingerprints SHALL match and the reports SHALL be identical apart from the run id, time and request-count lines

#### Scenario: BH28 Optuna is reproducible
- **WHEN** the Optuna optimizer runs 20 trials twice with the same seed
- **THEN** the parameters of every trial SHALL be identical in order

### Requirement: The current strategy is the first one tested

`bracket-call` v1 SHALL implement the 0028 report trade with its as-is parameters: cutoff on
the report date (11 sessions before the reaction session), legs largest ITM and smallest OTM,
expiry `after_10bd`, exit at the close of the session before the reaction session, ask in and
bid out. The as-is parameter set SHALL be trial 0 of every run.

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
p-value for positive mean, win rate with a Wilson interval, Sharpe, Sortino, maximum
drawdown, CVaR 5%, profit factor and expected profit per trade and per season. Every number
SHALL carry its sample size.

#### Scenario: BH17 Quantiles known answer
- **WHEN** returns are -0.5, -0.2, 0.0, 0.1, 0.4, 1.2
- **THEN** p25 SHALL be -0.15, p50 0.05 and p75 0.325 (linear interpolation, type 7)

#### Scenario: BH26 Report sections in order
- **WHEN** a run's report is written
- **THEN** it SHALL be markdown with the sections of design 9 in order, and `backtest report RUN` SHALL regenerate it byte-identical from stored rows

### Requirement: Sample size is stated, not assumed

Each report SHALL state the trades required to detect edges of 2%, 5% and 10% at alpha 0.05
and power 0.80, inflated by the measured within-season design effect, beside the trades
achieved, the effective sample size and the minimum detectable edge.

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

#### Scenario: BH23 Noise is caught
- **WHEN** 100 trials of pure noise returns are evaluated
- **THEN** PBO SHALL be at least 0.4 and the verdict SHALL be `research/inconclusive`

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
commands only, save a vault-root copy of each report, and never trade or change settings.

#### Scenario: BH37 The skill names only real commands
- **WHEN** the invariant suite runs
- **THEN** every `sobres` command and flag in the skill SHALL exist in the registry
