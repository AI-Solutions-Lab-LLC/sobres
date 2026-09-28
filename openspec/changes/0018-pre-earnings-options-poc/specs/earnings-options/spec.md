# earnings-options — delta (0018)

## ADDED Requirements

### Requirement: Long-call pre-announcement strategy

The initial strategy SHALL be the frozen `iv-ramp-long-call-v1` algorithm in
`design.md`: one long call per confirmed earnings event, entered during the
pre-announcement window and exited strictly before the release. Every timing,
selection and threshold change SHALL create a new version. Straddles, strangles,
spreads, 25-delta calls and any position held through the announcement SHALL
remain unavailable until specified and independently validated.

#### Scenario: EO1 Baseline entry and exit
- **WHEN** a confirmed event and a standard call pass every data, universe, liquidity, ramp-history and macro gate for an entry day `E` and exit day `X` of the frozen version
- **THEN** the simulation SHALL select the deterministic contract from pre-session information, enter at the close of `E` at a valid regular-session ask and schedule the exit at the close of `X`
- **AND** no same-close or later-published feature SHALL influence that entry decision

#### Scenario: EO2 Calendar boundaries
- **WHEN** the release is Tuesday BMO or AMC, Monday is a holiday, or a relevant session closes early
- **THEN** T offsets SHALL count actual exchange sessions strictly before the release's New York date
- **AND** T-1 SHALL be the preceding eligible session, closing fills SHALL honor the early close, and every scheduled exit SHALL precede the earliest plausible release

#### Scenario: EO3 Calendar revision after entry
- **WHEN** a release is moved earlier or a macro red day conflicts with a held call's exit
- **THEN** the current recommendation SHALL be invalidated or moved to an earlier feasible exit with a recorded revision
- **AND** an impossible or already-missed exit SHALL be recorded as a breach/exit-unconfirmed state, never a retroactive safe fill

#### Scenario: EO4 No qualifying setup or stop hit
- **WHEN** entry inputs fail a gate, or a held call's close-evaluated bid crosses the configured stop, target or IV-no-expansion rule
- **THEN** entry SHALL abstain with reason counts, or the held call SHALL exit at the next eligible close with the rule named and the overshoot beyond the level recorded
- **AND** neither condition SHALL cause a late entry, a roll through earnings, or substitution of another structure

#### Scenario: EO12 Contract selection by delta and expiry rule
- **WHEN** the underlying closes at 101.30 on the cutoff, the release date is a Thursday, standard expiries fall on the next Friday and the Friday fifteen days after the release, and vendor deltas are 0.56 for the 100 strike and 0.47 for the 105 strike on the later expiry
- **THEN** rule `after_14d` SHALL select the later expiry and the 105 call, rule `first_after` SHALL select the next Friday, and both SHALL hold that contract unchanged to exit
- **AND** with no delta available the 100 strike SHALL be chosen as nearest the underlying with the event flagged `delta_unavailable`

#### Scenario: EO13 Universe by market cap, sector and study window
- **WHEN** a name is outside the $5B–$200B band at the cutoff, outside the technology or recorded diversifier sector, or its prior events fall before 20 January 2025
- **THEN** it SHALL be excluded with the specific reason and counted in coverage
- **AND** a cutoff using only current shares outstanding or current sector SHALL flag the run `cap-as-of-today` or `sector-as-of-today` and report how many names would change band

#### Scenario: EO14 Absolute spread gate with sensitivity
- **WHEN** the selected call quotes 2.35 bid / 2.40 ask on one name and 2.30 / 2.45 on another at the cutoff
- **THEN** the first SHALL pass the $0.05 gate and the second SHALL fail it with reason `spread_wide`, both recording relative spread 2.1% and 6.3%
- **AND** the universe report SHALL show the eligible count at each pre-registered threshold ($0.05, $0.10, $0.20, 10% of mid)

#### Scenario: EO15 Ramp history over three prior events
- **WHEN** a name's last three in-window events show IV changes of +3.1, −0.4 and +2.2 points from `E` to `X` under the frozen contract rule
- **THEN** the ramp count SHALL be 2 and the median ramp +2.2, computed without changing contracts within each prior event
- **AND** a name with two in-window prior events SHALL be `insufficient_history`, not scored

### Requirement: Comparable IV statistics

Rank, percentile and moving-average features SHALL use the specified consistent
30-day ATM feature series; event-expiry IV SHALL remain separately identified.

#### Scenario: EO5 Rank, percentile and missing warmup
- **WHEN** trailing min/max are 0.20/0.60 and current IV is 0.30
- **THEN** IV rank SHALL be 25 and percentile SHALL be computed independently from the trailing empirical observations
- **AND** zero trailing range, insufficient 252-session history or missing expiry brackets SHALL make the feature unavailable, never zero and never eligible by default

### Requirement: Explicit sleeve and per-name cap

The portfolio layer SHALL resolve the sleeve from `--sleeve` (a fraction of
`--account-equity`, default 0.05 of $100,000) or `--sleeve-usd`, cap any one
name at a configurable share of it defaulting to 5% and refusing above 10%,
buy whole contracts only, print the resolved sleeve, and never size real money.

#### Scenario: EO6 Whole-contract sizing under the per-name cap
- **WHEN** the sleeve is $5,000, the cap is 5%, and the selected calls cost $2.20 and $3.10 at the ask plus $0.65 commission
- **THEN** the first SHALL be sized at one contract ($220.65 committed) and the second SHALL be `cap_exceeded` with zero contracts
- **AND** the report SHALL state how many candidates were unaffordable at that sleeve and print the sleeve

#### Scenario: EO7 Cap validation and cash accounting
- **WHEN** `--per-name-cap 0.12` is passed, or two events compete for the last $300 of paper cash
- **THEN** the first SHALL be a usage error naming the 10% limit, and the second SHALL allocate in deterministic date-then-score order without spending the same cash twice
- **AND** exited losses SHALL reduce reusable cash rather than reset the sleeve

### Requirement: Optional Kelly sizing inside the per-name cap

The portfolio layer SHALL offer a fractional Kelly sizing mode, disabled by
default, whose win probability and payoff odds come from replaying the name's
last three to four in-window prior events under the active contract, entry and
exit rule. The mode SHALL only reduce size below the per-name cap, SHALL never
size real money, and SHALL NOT make a candidate actionable.

#### Scenario: EO17 Kelly fraction from replayed prior events
- **WHEN** `--sizing kelly --kelly-fraction 0.25` runs on a name whose last four in-window events replay to net returns on debit of +0.60, +0.30, -0.70 and -0.10, against a $5,000 sleeve with a 5% per-name cap and a $0.60 call
- **THEN** the smoothed win probability SHALL be 3/6, the payoff odds SHALL be 0.45/0.40, the raw Kelly fraction SHALL be 0.0556 and the applied fraction 0.0139, giving a $69.44 budget
- **AND** that budget SHALL bind below the $250 cap and SHALL round down to one contract at $60.65 including commission

#### Scenario: EO18 Kelly never raises the cap and never sizes real money
- **WHEN** the Kelly budget exceeds the per-name cap or the remaining paper cash
- **THEN** the binding limit SHALL be the cap or the cash exactly as in `fixed-cap` mode, and the deterministic date-then-score ordering SHALL be unchanged
- **AND** no `--kelly-fraction` value SHALL authorize a position above the cap, and the result SHALL still print the sleeve and state that it sizes paper only

#### Scenario: EO19 Unavailable or non-positive edge
- **WHEN** fewer than three prior events replay, no replayed return is positive, the mean absolute loss is zero, or the Kelly fraction is not positive
- **THEN** the candidate SHALL be `kelly_unavailable` with zero contracts in Kelly mode and SHALL be unchanged in `fixed-cap` mode
- **AND** sizing SHALL NOT fall back to the per-name cap, and the report SHALL count both outcomes separately

#### Scenario: EO20 Reported sizing inputs and small samples
- **WHEN** a Kelly-sized row is written to a report or a recommendation
- **THEN** it SHALL carry the win probability, payoff odds, raw and applied Kelly fractions, the prior-event count and each replayed return
- **AND** a three-event estimate SHALL log at WARNING and SHALL be labelled a small-sample sizing input, never an expected growth rate or evidence of an edge

### Requirement: Observed paper state

Recommendations SHALL not be represented as executed trades or confirmed exits.

#### Scenario: EO8 Exit deadline without confirmation
- **WHEN** the system recommends an exit but the user has not recorded paper closure by the deadline
- **THEN** the paper position SHALL remain open/overdue and continue to consume capacity
- **AND** the UI SHALL not claim that the account is flat or that a broker order was sent

### Requirement: Pre-registered score before any pass/fail rule

Candidates SHALL be ordered by a versioned score on a 0–1 scale whose
components, directions and weights are recorded before the held-out block is
scored. A `--threshold` parameter (default 0.60) SHALL mark candidates at or
above it, and no candidate SHALL be labelled actionable or validated until the
score version has a held-out calibration table.

#### Scenario: EO9 Score components and calibration table
- **WHEN** version 1 scores an event with ramp count 2 of 3, relative spread 2.1%, IV rank 38 and price above both moving averages
- **THEN** each component SHALL be normalized to 0–1 in its declared direction and combined with the version's recorded weights into one score
- **AND** the report SHALL include a calibration table of score deciles against realized net return on debit, hit rate and event count on the held-out block only

#### Scenario: EO10 No calibration table means no actionable candidate
- **WHEN** the current score version has no held-out calibration table and a candidate scores at or above the threshold in effect
- **THEN** every scan and recommendation row SHALL carry the research label, the candidate SHALL be marked `above_threshold` and `uncalibrated`, and none SHALL be marked actionable
- **AND** `options threshold set` SHALL be terminal-only, record actor, reason and score version, and create one model-change event

#### Scenario: EO11 Weights fitted only on training seasons
- **WHEN** a challenger refits score weights
- **THEN** the fit SHALL use purged training folds only, record the events it saw and the penalty chosen, and leave the held-out block untouched
- **AND** a version whose weights were touched after the held-out block was scored SHALL be rejected as a new version requiring fresh evaluation data

### Requirement: Diversifier sector by measured beta

A second sector SHALL enter the universe only through the `--diversifier-sector`
parameter, default none, informed by a rolling-beta report, and SHALL be called
a hedge only when its measured beta to technology is negative over the report
window.

#### Scenario: EO16 Sector beta report and naming
- **WHEN** `options hedge-sector` runs over a window in which every sector ETF's beta to the technology proxy is positive
- **THEN** it SHALL rank sectors by beta and correlation with sample sizes, state that no sector had a negative beta, and label every sector a diversifier
- **AND** the universe SHALL remain technology-only unless `--diversifier-sector` names a sector

### Requirement: Documented parameter defaults

The sleeve, per-name cap, training window, regime start, diversifier sector,
score threshold and sizing mode SHALL be typed parameters declared through the
command registry, each with a default, bounds and a reason stated in its help
text, and every result SHALL print the values that produced it.

#### Scenario: EO21 Defaults are documented in help
- **WHEN** a user runs `sobres options backtest --help`, `options scan --help` or `options recommendations --help`
- **THEN** the help for each of `--sleeve`, `--account-equity`, `--per-name-cap`, `--training`, `--regime-start`, `--diversifier-sector`, `--threshold`, `--sizing` and `--kelly-fraction` the command accepts SHALL state its default and the reason for it
- **AND** the `--threshold` help SHALL say the default is uncalibrated until the held-out calibration table exists

#### Scenario: EO22 Sleeve above the ceiling is refused
- **WHEN** `--sleeve 0.30` is passed without `--allow-large-sleeve`, or `--sleeve-usd 30000` with `--account-equity 100000`, or `--sleeve` and `--sleeve-usd` together
- **THEN** the command SHALL exit 2 with a usage error naming the 0.25 ceiling or the conflicting flags, before any fetch
- **AND** with `--allow-large-sleeve` the same sleeve SHALL run and the result SHALL print the sleeve and that the override was used

#### Scenario: EO23 Default parameters are printed with every result
- **WHEN** `options backtest` runs with no sizing or universe flags
- **THEN** the result SHALL print a $5,000 sleeve from 0.05 of $100,000, a 5% per-name cap, `current-regime` training from 2025-01-20, diversifier sector none and threshold 0.60 uncalibrated
- **AND** the same values SHALL appear in the JSON output and the saved run manifest
