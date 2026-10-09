# options-position-tracker. delta (0029)

## ADDED Requirements

### Requirement: The tracker lists the paper positions open at the run date

`options position tracker` SHALL list every paper position with entry on or before `R` that is
not closed on or before `R`, overdue ones included. `R` SHALL follow the scan report's
run-date rule. Rows SHALL be sorted by earnings date, then ticker, then entry session.

#### Scenario: PT1 Open, closed and future positions
- **WHEN** `R` is 2026-10-21 and the store holds positions entered 10/07 (open), 10/09 (closed 10/20), 10/22 (future) and 10/01 (open, overdue)
- **THEN** the rows SHALL be the 10/07 and 10/01 positions only
- **AND** with no `--as-of` on Saturday 2026-10-24, `R` SHALL be 2026-10-23

### Requirement: Tracker columns follow the template

The workbook SHALL be `<R> - Position Tracker.xlsx` from the bundled template, with data from
row 2. The columns SHALL be: Ticker; underlying close at `R`; earnings date and BO/AC from the
event version current at `R`; Call Description; Purchase Price; IV at Purchase; Target IV;
closing mid at `R`; and its inverted IV.

#### Scenario: PT2 Worked row, hand-computed from the closed form
- **WHEN** a position in the 100 call expiring 2026-11-06 was recorded at 6.20 on 2026-10-07 (close 101.30, 4.00% rate, prior ramps +3.1, -0.4, +2.2), and on 2026-10-21 the underlying closes at 103.10 with the call's mid at 5.40
- **THEN** row 2 SHALL hold Last Closing Price 103.10, Purchase Price 6.20, IV at Purchase 0.4511, Target IV 0.4731, Current Price 5.40 and Current IV 0.3981 (T = 12/252)
- **AND** E2 SHALL be `<TICKER> 2026-11-06 100 C`

### Requirement: IV at Purchase and Target IV are saved when a position is recorded

`options position record` SHALL compute IV at Purchase by inverting the entry price at the
entry session, and Target IV by adding the event's median prior ramp. It SHALL store both with
the position. A failure to compute SHALL store empty values and the reason, and SHALL NOT
block recording.

#### Scenario: PT3 Saved at record, shown by list
- **WHEN** the PT2 position is recorded
- **THEN** the stored position SHALL carry IV at Purchase 0.4511 and Target IV 0.4731 with source `recorded`, and `position list` SHALL show them
- **AND** recording a position whose name has a dividend before expiry SHALL succeed, with both empty and the reason `Dividend`

### Requirement: Older positions are computed, never rewritten

A position recorded before 0029, with no saved IVs, SHALL have IV at Purchase and Target IV
computed at its entry session by the tracker. They SHALL be labelled `computed` in JSON and
SHALL NOT be written back to the store.

#### Scenario: PT4 Pre-0029 position
- **WHEN** the tracker runs over a position whose saved IVs are NULL
- **THEN** G and H SHALL hold the computed values, and JSON SHALL mark them `computed`
- **AND** the stored position SHALL be unchanged after the run

### Requirement: Missing values are empty cells with a reason

A value the tracker cannot fill SHALL be an empty cell. Its reason, from the scan report's
vocabulary, SHALL be in the row's JSON `notes` and in the table.

#### Scenario: PT5 No quote today
- **WHEN** the held contract has no valid quote at `R`
- **THEN** I and J SHALL be empty and the row's notes SHALL say `No Quote`
- **AND** the other columns SHALL be filled

### Requirement: No open positions is a file, not an error

With no open positions at `R`, the command SHALL exit 0, write the template with no data
rows, and say there are no open positions.

#### Scenario: PT6 Nothing open
- **WHEN** every stored position is closed
- **THEN** the command SHALL exit 0, and the workbook SHALL have row 1 only filled

### Requirement: The tracker is a registry command

`options position tracker` SHALL be a registry declaration (`options.position.tracker`) with
`--as-of`, `--out`, `--overwrite` and `--refresh`, a typed result and `--format
table|json|csv`. `--overwrite` SHALL require `--out`. It SHALL share the workbook writer's
naming, atomic write and overwrite rules.

#### Scenario: PT7 Parity and help
- **WHEN** the CLI/API parity suite runs and `sobres options position tracker --help` is shown
- **THEN** the command SHALL have a route and a form, and help SHALL show `--as-of`, `--out` and `--overwrite` with their defaults
- **AND** `--overwrite` without `--out` SHALL exit 2
