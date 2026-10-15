# earnings-options. delta (0031)

## ADDED Requirements

### Requirement: The NYSE and NASDAQ universe

`--index` SHALL accept `nyse-nasdaq`: a bundled, dated list of every common stock whose primary
listing is NASDAQ or the NYSE (exchange code `N`), without ETFs, test issues, warrants, rights,
units or preferreds. It SHALL be the default index of `options scan-report`, `options check`,
`options liquid-universe` and the `max-itm-call` strategy, and those commands SHALL apply no
market-cap band unless `--cap-min` or `--cap-max` is given. Every result SHALL print the
snapshot's date and source.

#### Scenario: MX1 Membership from the symbol directory
- **WHEN** the refresh script runs on recorded copies of `nasdaqlisted.txt` and `otherlisted.txt` holding a NASDAQ stock, an NYSE stock (`N`), an NYSE American stock (`A`), an NYSE Arca ETF (`P`, ETF `Y`), a NASDAQ test issue and an NYSE warrant
- **THEN** `nyse-nasdaq` SHALL hold the NASDAQ stock and the NYSE stock only
- **AND** the bundled document SHALL record the snapshot's `as_of` and source, and `sobres doctor` SHALL warn when it is older than 90 days, naming the refresh script

#### Scenario: MX2 No cap band by default
- **WHEN** `options scan-report` runs with no cap flags over a fixture holding names with market caps of $300M, $40B and $900B
- **THEN** all three SHALL be admitted and `parameters` SHALL record no cap band
- **AND** `--cap-min 1e9` SHALL exclude the $300M name with reason `cap_below_band`

### Requirement: The max in-the-money call

On the `after_10bd` expiry, the contract bought SHALL always be the highest strike strictly
below the scan date's close (0028's `Largest ITM`), compared in cents. A strike equal to the
close SHALL NOT be bought. With no strike below the close, nothing SHALL be bought. No other
contract, leg or expiry SHALL be bought.

#### Scenario: MX3 Always the highest in-the-money strike
- **WHEN** the close is 101.30 with strikes 95, 100, 102.5 and 105; or 100.60 with 100 and 101; or 100.00 with 99, 100 and 101
- **THEN** the bought contract SHALL be the 100, the 100 and the 99 strike respectively
- **AND** with a close of 94.00 and strikes 95 and 100, nothing SHALL be bought and the row SHALL carry `No Strike: Largest ITM`
- **AND** when the `after_10bd` bracket fails the spread gate, no other expiry SHALL be tried

### Requirement: The $0.05 spread gate

A name SHALL be bought only when the Largest ITM, the Smallest OTM and the bought contract each
have a valid quote with `round(100·ask) − round(100·bid) ≤ 5` on the report day's closing NBBO,
which is also the entry (D13). A missing group SHALL fail the gate.

#### Scenario: MX4 Gate on the bracket at the report close
- **WHEN** at the report-day close the Largest ITM quotes 3.10 / 3.15 and the Smallest OTM 1.20 / 1.26
- **THEN** the row SHALL carry the Exclude Reason `Spread Wide: Smallest OTM`, its option columns SHALL stay filled, and it SHALL not be an entry candidate
- **AND** with the Smallest OTM missing, JSON `buy` SHALL list it as a gate failure and the row SHALL not be a candidate

### Requirement: Entry at the close of the report day

The scan report SHALL list an event on 0028's report day, `S-11` with `S` its reaction session
(T-11 for a release before the open, T-10 after the close), and the call SHALL be bought at
that day's close at the closing mid the report priced (D13). Sessions SHALL be counted on the
NYSE session calendar.

#### Scenario: MX5 BO and AC dates
- **WHEN** one company reports before the open on Wednesday 2026-10-21 and another after the close the same day
- **THEN** the BO company SHALL be on the 2026-10-06 report and bought at the 2026-10-06 close, and the AC company on the 2026-10-07 report and bought at the 2026-10-07 close
- **AND** their time exits SHALL be 15:00 ET on 2026-10-20 and 2026-10-21

### Requirement: Exits fixed at entry

At entry the strategy SHALL fix the target (0028's Target Call Price of the bought contract),
the entry price `P0`, the max projected profit `M = target − P0`, the take-profit level
`P0 + 0.75·M` and the stop level `0.70·P0`, and SHALL never recompute them. At each check after
entry it SHALL exit on the first of: price at or above the take-profit level, price at or below
the stop level, or the 15:00 ET check on `S-1`. An entry with `M ≤ 0` SHALL not be taken.

#### Scenario: MX6 Take profit at 75% of the projected profit
- **WHEN** the target is 6.00, the entry mid is 4.00, and the mids at the following checks are 4.30, 5.10 and 5.50
- **THEN** the levels SHALL be 5.50 and 2.80, and the decision at the third check SHALL be `take_profit`
- **AND** the earlier checks SHALL be `hold`

#### Scenario: MX7 Stop at a 30% loss
- **WHEN** the same position shows a mid of 2.80 at its second check, or gaps to 2.50
- **THEN** the decision SHALL be `stop_loss`, and with 2.50 the overshoot of 0.30 below the level SHALL be recorded

#### Scenario: MX8 No projected profit
- **WHEN** the target is 3.90 and the closing mid is 4.00 (0028's SR8 row: target 4.93 against a 6.20 mid)
- **THEN** the report's JSON `buy` SHALL not be a candidate, with reason `no_projected_profit`, and no levels SHALL be proposed

#### Scenario: MX9 Time exit on S-1
- **WHEN** no level is reached through the 12:00 check on `S-1`
- **THEN** the 15:00 ET check on `S-1` SHALL return `time_exit` whatever the price
- **AND** for an AC release that check SHALL be on the release day, before the after-close print
