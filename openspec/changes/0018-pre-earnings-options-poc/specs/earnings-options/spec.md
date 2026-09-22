# earnings-options — delta (0018)

## ADDED Requirements

### Requirement: Explicit pre-announcement strategy

The initial strategy SHALL use the frozen ATM-straddle algorithm in `design.md`,
version every timing/selection/threshold change, and prohibit planned exposure
through earnings. Alternative structures SHALL remain unavailable until specified
and independently validated.

#### Scenario: EO1 Baseline entry and exit
- **WHEN** a confirmed event and standard pair pass every baseline data, IV, historical ramp, liquidity and macro gate
- **THEN** the simulation SHALL select the deterministic pair from pre-session information, enter T-10 at valid regular-session closing asks and schedule T-2 exit
- **AND** no same-close or later-published feature SHALL influence that entry decision

#### Scenario: EO2 Calendar boundaries
- **WHEN** the release is Tuesday BMO or AMC, Monday is a holiday, or a relevant session closes early
- **THEN** T offsets SHALL count actual exchange sessions strictly before the release's New York date
- **AND** T-1 SHALL be the preceding eligible session, closing fills SHALL honor the early close, and all scheduled exits SHALL precede the earliest plausible release

#### Scenario: EO3 Calendar revision after entry
- **WHEN** a release is moved earlier or a macro red day conflicts with a held pair's exit
- **THEN** the current recommendation SHALL be invalidated or moved to an earlier feasible exit with a recorded revision
- **AND** an impossible or already-missed exit SHALL be recorded as a breach/exit-unconfirmed state, never a retroactive safe fill

#### Scenario: EO4 No qualifying setup or no ramp
- **WHEN** entry inputs fail a gate or held-contract IV has not expanded by T-3
- **THEN** entry SHALL abstain with reason counts or the held trade SHALL retain an executable pre-event exit with a no-ramp reason
- **AND** neither condition SHALL cause a late entry, roll through earnings or directional/short-premium substitution

### Requirement: Comparable IV statistics

Rank/percentile and moving-average entry gates SHALL use the specified consistent
30-day ATM feature series; event-expiry IV SHALL remain separately identified.

#### Scenario: EO5 Rank, percentile and missing warmup
- **WHEN** trailing min/max are 0.20/0.60 and current IV is 0.30
- **THEN** IV rank SHALL be 25 and percentile SHALL be computed independently from the trailing empirical observations
- **AND** zero trailing range, insufficient 252-session history or missing expiry brackets SHALL make the rank gate unavailable, not eligible by default

### Requirement: Reserve-first, concurrent debit limits

The system SHALL enforce explicit sleeve cash, reserve, cohort, per-name and sector
limits for open positions and pending allocations, using whole contract quantities.

#### Scenario: EO6 Reserve and whole-pair sizing
- **WHEN** the sleeve is $50,000, reserve 20%, Week-2 weight 25%, per-name cap 25%, pair ask debit $1,200 and entry fee $1.30 per pair
- **THEN** cohort capacity SHALL be $10,000, per-name capacity $2,500 and quantity at most two pairs, further reduced by remaining cash/sector/global limits

#### Scenario: EO7 Competing reservations and overlapping weeks
- **WHEN** two workers reserve the same remaining capacity or a new earnings week starts with positions still open
- **THEN** allocation SHALL be atomic and keep every existing debit/reservation against its original cohort and global cash limit
- **AND** exited losses SHALL reduce reusable cash rather than reset the initial sleeve

### Requirement: Kelly-fractional position sizing

Position size SHALL be the lesser of a fractional Kelly budget and the reserve,
cohort, per-name, sector and cash limits. The first Kelly estimator SHALL derive
its win probability and payoff odds from the replayed historical IV ramp of the
name's last three to four confirmed quarterly events, using the frozen entry and
exit rule and executable quotes net of fees. Kelly SHALL only reduce size.

#### Scenario: EO9 Kelly fraction from replayed prior quarters
- **WHEN** four prior confirmed quarterly events replay to per-dollar debit returns of +0.40, +0.25, -0.60 and +0.15 with a configured Kelly fraction of 0.25 and a $50,000 sleeve
- **THEN** the Laplace-smoothed win probability SHALL be 4/6, the payoff odds SHALL be the mean win divided by the mean absolute loss, and the reported Kelly fraction SHALL be one quarter of `p - (1-p)/b`, clipped below at zero
- **AND** the resulting dollar budget SHALL be capped by the cohort, per-name, sector and cash limits before whole-contract rounding

#### Scenario: EO10 Kelly never raises a cap
- **WHEN** the Kelly budget exceeds the candidate's remaining cohort, per-name, sector or cash capacity
- **THEN** the binding limit SHALL be the smallest of those capacities, exactly as without Kelly
- **AND** no configured Kelly fraction SHALL authorize a debit above any limit in the reserve-first requirement

#### Scenario: EO11 Unavailable or non-positive edge
- **WHEN** fewer than three prior events replay cleanly, no prior return is positive, the mean absolute loss is zero, or the Kelly fraction is not positive
- **THEN** the candidate SHALL abstain with an unavailable-Kelly reason recorded in the failure counts
- **AND** sizing SHALL NOT fall back to the cohort cap or to a default single contract

#### Scenario: EO12 Reported and reproducible sizing inputs
- **WHEN** a recommendation or backtest row is published
- **THEN** it SHALL carry the win probability, payoff odds, raw and applied Kelly fractions, the event count, and each prior event's replayed return
- **AND** an estimate built on fewer than four prior events SHALL log at WARNING and SHALL be labelled as a small-sample sizing input, never as an expected growth rate

### Requirement: Observed paper state

Recommendations SHALL not be represented as executed trades or confirmed exits.

#### Scenario: EO8 Exit deadline without confirmation
- **WHEN** the system recommends an exit but the user has not recorded paper closure by the deadline
- **THEN** the paper position SHALL remain open/overdue and continue to consume capacity
- **AND** the UI SHALL not claim that the account is flat or that a broker order was sent
