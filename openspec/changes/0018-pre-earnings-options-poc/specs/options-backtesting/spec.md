# options-backtesting — delta (0018)

## ADDED Requirements

### Requirement: Executable returns and failure accounting

Backtests SHALL produce an auditable event ledger and a chronological cash and
position ledger with observed quotes, commissions, spreads, missingness and the
per-name cap, and SHALL attribute each event's P&L to its Greeks.

#### Scenario: OB1 Independently known P&L
- **WHEN** two calls enter at an ask of 2.40, exit at a bid of 3.10, have multiplier 100 and commission $0.65 per contract-side
- **THEN** conservative gross P&L SHALL be $140.00, net $137.40, committed debit $481.30 and return on debit 0.2855
- **AND** with a $0.05 quoted spread at entry and exit, half-spread stress SHALL yield $127.40 net without charging the baseline spread twice

#### Scenario: OB2 Missing exit or halted position
- **WHEN** an entered call lacks an executable pre-event exit, including a halt or unexpected announcement
- **THEN** the run SHALL retain that event as unresolved/breached, include its full-debit-loss downside bound and exclude it from any promotable summary
- **AND** it SHALL not delete the loss, forward-fill a fictional execution, or substitute a post-announcement price as a successful pre-event exit

#### Scenario: OB3 Portfolio layer and cost comparisons
- **WHEN** multiple events compete for paper cash under the sleeve and cap, or the report compares midpoint, ask-to-bid and adverse half-spread fills
- **THEN** each result SHALL identify its execution and cost assumptions and apply the same deterministic allocation and fee rules appropriate to that variant
- **AND** portfolio returns and drawdown SHALL include idle cash, open liquidation values at bids and unaffordable candidates, separate from the equal-unit event ledger

#### Scenario: OB9 Greeks attribution of event P&L
- **WHEN** an event enters with vega 0.11, delta 0.52, theta −0.06 per session and gamma 0.04, IV rises 3 points, the underlying rises 1.50 over 6 sessions, and the observed gross per contract is $1.02
- **THEN** the attribution SHALL report vega $0.33, delta $0.78, theta −$0.36, gamma $0.045 and residual $0.225 per share, summing to the observed gross
- **AND** the report SHALL state the share of aggregate net P&L explained by the vega term by season and label a result whose profit is mostly delta as directional

#### Scenario: OB10 Close-evaluated stops and targets
- **WHEN** a −50% stop is configured and a call bought at 2.00 closes at a bid of 0.60 before any close at or below 1.00
- **THEN** the exit SHALL be recorded at 0.60 with rule `stop`, level 1.00 and overshoot 0.40, labelled close-evaluated
- **AND** `iv_no_expansion` SHALL exit at the first close on or after T-3 at which the held call's IV is at or below its entry IV, recording that IV pair

### Requirement: Leakage-resistant evaluation and pre-registered sweeps

Every strategy version, score version, overlay or learned model SHALL have
chronological out-of-sample evaluation with fixed trial records, uncertainty
estimates and multiplicity accounting for every cell tried.

#### Scenario: OB4 Purged season evaluation
- **WHEN** entry day, exit day, stop, target, expiry rule, spread threshold, score weights or ridge penalties are chosen
- **THEN** selection SHALL use training and inner-validation data only, purge overlapping holding intervals, apply the declared embargo and preserve an untouched final block
- **AND** all attempted variants and train/validation/test boundaries SHALL be persisted

#### Scenario: OB5 Overlay fails to add value
- **WHEN** an overlay is redundant, unavailable, unstable across two seasons or fails the same-event conservative comparison
- **THEN** the report SHALL retain its failed result and prohibit presenting it as an improvement
- **AND** no sentiment or regression output SHALL override timing, liquidity, universe, cap or event-confirmation gates

#### Scenario: OB6 Insufficient or negative evidence
- **WHEN** the held-out block is a single season, the resolved event count is below the candidate rule's minimum, unresolved exits remain, or the candidate promotion rule fails
- **THEN** the evidence SHALL be published as research/inconclusive with the failing conditions named in words beside every number
- **AND** actionable recommendation publication SHALL remain disabled for that version, while research views stay usable

#### Scenario: OB11 Pre-registered grid with multiplicity accounting
- **WHEN** `options sweep` runs the default grid
- **THEN** it SHALL evaluate every cell on identical events, report every cell, state the number of cells, and report a multiplicity-adjusted p-value for the best cell from a seeded block bootstrap of the maximum statistic across the grid
- **AND** a run with `--exploration` SHALL be labelled exploration in every artifact and SHALL be refused as evidence for a threshold or a promotion

#### Scenario: OB12 Regime window versus pre-regime training
- **WHEN** a run passes `--training pre-regime`
- **THEN** fitting and cell selection SHALL use only events before the regime start (default 20 January 2025, overridable with `--regime-start`), the regime window SHALL be scored once as the held-out block, and regime-only figures SHALL be shown beside the combined ones
- **AND** a run with `--training current-regime` SHALL use no observation before the regime start for any purpose

#### Scenario: OB13 Pre-regime training is opt-in
- **WHEN** `options backtest`, `sweep` or `score` runs without `--training`
- **THEN** the run SHALL use `current-regime`, and its help SHALL say that pre-regime data may describe a different volatility environment and needs history back to March 2022
- **AND** a `pre-regime` run whose provider cannot supply history back to the requested start SHALL report the missing capability rather than silently shortening the training block

### Requirement: Reproducible complete reporting

Reports SHALL expose sample exclusions, uncertainty, baselines, drawdowns,
attribution and worst events, rather than only favorable summary returns.

#### Scenario: OB7 Complete evidence and replay
- **WHEN** a backtest finishes or is replayed with its pinned manifest and seed
- **THEN** it SHALL provide the same numerical ledgers, uncertainty calculations and evaluation partitions, with runtime metadata separated
- **AND** include attempted/eligible/filled/resolved counts, exclusion reasons, the cash baseline, conservative/mid/stress and T-1/T-2 comparisons, universe size at each spread and cap threshold, the calibration table, worst ten events and season/sector/IV-rank/entry-day segments with sample sizes

#### Scenario: OB8 Correct annualization and learning labels
- **WHEN** annualized portfolio statistics or learned return forecasts are displayed
- **THEN** annualization SHALL use daily equity and shared conventions, and forecasts SHALL show held-out error, calibration and prediction uncertainty
- **AND** training performance, synthetic fixtures, exploration sweeps and retrospective event discovery SHALL never be labelled validated, live or out-of-sample evidence
