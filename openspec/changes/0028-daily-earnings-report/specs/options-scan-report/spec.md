# options-scan-report. delta (0028)

## ADDED Requirements

### Requirement: One report per session, each company on exactly one report

`options scan-report` SHALL build the report for run date `R`, an NYSE session from 0018's
`SessionCalendar`. By default `R` SHALL be the most recent session whose regular close has
passed in New York. The report SHALL contain every universe event whose reaction session
is `R + 11` sessions. The reaction session SHALL be the release date for a BMO release on a
session, and otherwise the first session after the release date. Only `confirmed` event
versions with a known session, as available at `R`'s close, SHALL become rows. The others
SHALL be counted in the header.

#### Scenario: SR1 BO 11 sessions out and AC 10 sessions out share one report
- **WHEN** the report runs for 2026-10-07 and the calendar has BO 2026-10-21, AC 2026-10-21, BO 2026-10-22 and AC 2026-10-22, all confirmed and in the universe
- **THEN** the report SHALL contain AC 2026-10-21 and BO 2026-10-22 only
- **AND** the 2026-10-06 report SHALL contain BO 2026-10-21, and the 2026-10-08 report SHALL contain AC 2026-10-22

#### Scenario: SR2 Holidays, weekends and the default run date
- **WHEN** a BO release is on Monday 2026-11-30 (Thanksgiving 2026-11-26 is closed) and an AC release is on Friday 2026-10-23
- **THEN** the BO release SHALL be on the 2026-11-12 report, and the AC release SHALL be on the 2026-10-09 report with reaction session 2026-10-26
- **AND** a BO release on Friday 2026-10-23 SHALL be on the 2026-10-08 report, one report before the AC release on the same date
- **AND** with no `--as-of`, a run at 10:00 New York on 2026-10-07 SHALL build the 2026-10-06 report, and a run on Saturday 2026-10-10 SHALL build the 2026-10-09 report
- **AND** `--as-of 2026-10-10` SHALL exit 2 naming the date as not a session

#### Scenario: SR3 Unconfirmed and session-unknown events are counted, not listed
- **WHEN** an event at the report's reaction session is `estimated`, `unknown` or `time_uncertain`
- **THEN** it SHALL NOT be a row
- **AND** `coverage.skipped_unconfirmed` or `coverage.skipped_session_unknown` SHALL count it

### Requirement: The 0018 universe, unchanged

The command SHALL resolve its universe exactly as `options scan` does: `--index` default
`nasdaq100`, sector with optional `--diversifier-sector`, the cap band and the US listing
gate. It SHALL use the same `SectorParams` declaration, so the flags, defaults and help
text are identical. Names the universe rejects SHALL NOT be rows and SHALL be counted by
reason in `coverage`.

#### Scenario: SR4 Universe parity with options scan
- **WHEN** `options scan-report` and `options scan` run on the same fixture day without `--tickers`
- **THEN** the universe exclusions by reason SHALL be identical, and every report row SHALL be an admitted name
- **AND** `--help` for both SHALL show `--index` with `Default nasdaq100`, and the same `--cap-min`, `--cap-max` and `--diversifier-sector` defaults

### Requirement: Expiry 10 or more business days after earnings

The contract expiry SHALL be the earliest listed expiry of standard 100-share USD calls
(weeklies included) with at least 10 NYSE sessions strictly after the earnings date, up to
and including the expiry. When none is listed, the row SHALL be excluded with `No Expiry`.

#### Scenario: SR5 Ten sessions qualifies, six does not
- **WHEN** expiries 2026-10-30, 2026-11-06 and 2026-11-20 are listed
- **THEN** releases on 2026-10-22 (6 and 11 sessions), 2026-10-21 (7 and 12) and 2026-10-23 (5 and exactly 10) SHALL all select 2026-11-06
- **AND** a release whose listed expiries all fall within 9 sessions SHALL be `No Expiry`, with every option field blank

### Requirement: Largest ITM, Smallest OTM and exact ATM

On the selected expiry, with `S` the run date's close, the Largest ITM call SHALL be the
highest strike strictly below `S` and the Smallest OTM call SHALL be the lowest strike
strictly above `S`. The ATM group SHALL be filled only when a strike equals `S` to the
cent. Otherwise it SHALL be blank and SHALL add no Exclude Reason. A side with no strike
SHALL be blank with `No Strike: <group>`.

#### Scenario: SR6 Bracketing strikes with and without an exact match
- **WHEN** the close is 101.30 and strikes 95, 100, 105 and 110 are listed
- **THEN** Largest ITM SHALL be 100, Smallest OTM SHALL be 105, and ATM SHALL be blank with no reason
- **AND** with a close of 100.00, ATM SHALL be 100, Largest ITM 95 and Smallest OTM 105
- **AND** with a close of 94.00, Largest ITM SHALL be blank with `No Strike: Largest ITM`

### Requirement: Black-Scholes price and IV for American calls, Act/252

Call Price SHALL be the closing mid. Call IV SHALL be the Black-Scholes volatility that
reproduces the mid. Target Call Price SHALL be the Black-Scholes call at the Target IV,
valued at target date `V = R + 10` sessions (the last close before the announcement), with
spot held at `S`. Time SHALL be the count of sessions after the valuation date up to and
including the expiry, divided by `PERIODS_PER_YEAR["daily"]`. The rate SHALL be 0015's
risk-free proxy on or before `R`, converted to continuous compounding as `ln(1 + y)`. A
missing rate SHALL be exit 5, never zero. Black-Scholes SHALL be used only for contracts
with no ex-dividend date before expiry. The pricer SHALL refuse a contract flagged with a
dividend before expiry.

#### Scenario: SR7 Known answer: Hull's example
- **WHEN** S = 42, K = 40, r = 0.10, σ = 0.20 and the expiry is 126 sessions away
- **THEN** T SHALL be 0.5 and the call SHALL price at 4.76 (Hull, ch. 15, closed form 4.7594)
- **AND** the inversion of 4.7594 under the same inputs SHALL return σ = 0.2000 to 4 decimals

#### Scenario: SR8 Worked row, hand-computed from the closed form
- **WHEN** the report runs for 2026-10-07 on a BO 2026-10-22 name with close 101.30, expiry 2026-11-06, mids 6.20 (100 strike) and 3.85 (105 strike), a 4.00% annual rate, and prior ramps of +3.1, -0.4 and +2.2 IV points
- **THEN** today's T SHALL be 22/252, the target T SHALL be 12/252, and r SHALL be 0.039221
- **AND** Largest ITM SHALL show Call IV 0.4511, Target IV 0.4731 and Target Call Price 4.93
- **AND** Smallest OTM SHALL show Call IV 0.4416, Target IV 0.4636 and Target Call Price 2.64

#### Scenario: SR9 The IV reproduces the price, and an impossible price is named
- **WHEN** any priced group is re-priced at its Call IV with today's T
- **THEN** the result SHALL equal its Call Price within 1e-6
- **AND** a mid below `S - K e^{-rT}` SHALL leave that group's IV, Target IV and Target Call Price blank with `IV Unavailable: <group>`
- **AND** a missing, zero-bid or crossed quote SHALL give `No Quote: <group>`

#### Scenario: SR10 Every row of a report shares one target date
- **WHEN** a report holds AC 2026-10-21 and BO 2026-10-22
- **THEN** both SHALL be valued at the 2026-10-21 close, and the header SHALL print target date 2026-10-21
- **AND** the header SHALL state that the target price holds the spot at today's close and uses the mid

#### Scenario: SR11 The rate is sourced, dated and never zero
- **WHEN** no FRED key is configured and the latest Ken French RF observation is 50 days before `R`
- **THEN** the header and JSON SHALL name the source, the observation date, the annual yield and the continuous rate
- **AND** a WARNING SHALL be logged on stderr, and stdout SHALL be byte-identical to a run at `--log-level error`
- **AND** with no rate available, the command SHALL exit 5 naming `--risk-free` and the FRED key

### Requirement: Target IV from 0018's ramp

Target IV SHALL be Call IV plus the median ramp, divided by 100, of 0018's `ramp_history`.
The ramp SHALL be taken over the name's last three confirmed prior events since
`--regime-start`, each measured from 11 sessions to 1 session before that event's reaction
session, on that event's rule-selected contract held unchanged. The same ramp SHALL apply
to every group of the row. Fewer than three qualifying events SHALL blank every option
field with `Insufficient History`. A target IV at or below zero SHALL blank that group's
Target IV and Target Call Price with `Invalid Target IV: <group>`.

#### Scenario: SR12 Ramp offsets follow the reaction session
- **WHEN** a name's prior events were BO 2026-07-21 and AC 2026-04-23, and an earlier AC 2026-01-27
- **THEN** each prior ramp SHALL be measured from 11 sessions before to 1 session before its reaction session (the release date for BO, the next session for AC)
- **AND** JSON SHALL carry the three ramps, their median and each event's IV source (`inverted` or `vendor`)

#### Scenario: SR13 Insufficient history
- **WHEN** a name has two qualifying prior events since 2025-01-20
- **THEN** Ticker, Market Cap, Last Closing Price, Earnings Date and Before Open/ After Close SHALL be filled
- **AND** all fifteen option fields SHALL be blank, and Exclude Reason SHALL be exactly `Insufficient History`

#### Scenario: SR14 A non-positive target IV is guarded
- **WHEN** a group's Call IV is 0.05 and the median ramp is -6.0 points
- **THEN** that group's Call Description, Call Price and Call IV SHALL be filled, and its Target IV and Target Call Price SHALL be blank with `Invalid Target IV: <group>`

### Requirement: Dividends before expiry exclude the option data

For the window from the run date to the selected expiry, a declared ex-dividend date in
the window SHALL exclude the row with `Dividend`. With none declared, a next ex-date
projected as the last ex-date plus the median interval between the last four ex-dates SHALL exclude the
row with `Dividend` when the window meets the projection ±7 days. Dividend data that cannot
be read or projected for a payer SHALL exclude the row with `Dividend Data Unavailable`. A
name SHALL never be assumed to pay no dividend. Each of these SHALL blank all fifteen
option fields.

#### Scenario: SR15 Declared, projected, after expiry, unavailable
- **WHEN** the run date is 2026-10-07 and the expiry is 2026-11-06
- **THEN** a declared ex-date of 2026-11-02 SHALL give `Dividend`, with `dividend_basis` `declared`
- **AND** a declared ex-date of 2026-11-09 SHALL not exclude the row
- **AND** no declared date with past ex-dates 2025-11-07, 2026-02-06, 2026-05-08 and 2026-08-07 (median interval 91 days, projection 2026-11-06) SHALL give `Dividend`, with `dividend_basis` `projected`
- **AND** a dividend read that raises a provider error SHALL give `Dividend Data Unavailable`, and a name with no ex-dates in 24 months SHALL not be excluded

### Requirement: Exclude Reason is a fixed vocabulary

Exclude Reason SHALL use only these spellings, in this order, joined by `; `:
`Insufficient History`, `Dividend`, `Dividend Data Unavailable`, `No Expiry`,
`Provider Error`, `No Strike: <group>`, `No Quote: <group>`, `IV Unavailable: <group>`,
`Invalid Target IV: <group>`. `<group>` SHALL be `ATM`, `Largest ITM` or `Smallest OTM`. A
row-level reason SHALL stop further evaluation of that row. A blank ATM group because no
strike equals the close SHALL NOT be a reason.

#### Scenario: SR16 Vocabulary and combination
- **WHEN** a row has no OTM quote and an impossible ITM price
- **THEN** Exclude Reason SHALL be `No Quote: Smallest OTM; IV Unavailable: Largest ITM`
- **AND** a test SHALL fail on any reason string outside the vocabulary

#### Scenario: SR17 One name's provider failure does not end the report
- **WHEN** the chain read for one admitted name fails after 0027's retries
- **THEN** that row SHALL keep its first five columns with `Provider Error`, and the other rows SHALL be complete
- **AND** the command SHALL exit 4 only when every admitted name failed

### Requirement: The dated file in the owner's layout

`--out DIR` SHALL write `DIR/<R>-options-scan-report.csv` in UTF-8 with LF line endings,
creating `DIR` if needed. Row 1 SHALL carry the group labels of `Book1.csv` above their
first columns, byte for byte. Row 2 SHALL carry `Book1.csv`'s column names followed by
`Exclude Reason`. Rows SHALL follow, sorted by earnings date, then ticker. An existing file
SHALL be replaced only with `--overwrite`. The write SHALL be atomic. `--format csv` on
stdout SHALL be a single-header document with group-prefixed column names. Neither CSV
SHALL carry the disclaimer, and the table output SHALL.

#### Scenario: SR18 Header rows match the owner's sheet
- **WHEN** the 2026-10-07 report is written with `--out`
- **THEN** the file SHALL be `2026-10-07-options-scan-report.csv`, and its first two lines SHALL equal `Book1.csv`'s two lines, each extended by one field (empty on row 1, `Exclude Reason` on row 2)
- **AND** each data row SHALL have 21 fields, with prices at 2 decimals, IVs at 4, ISO dates and `BO`/`AC`

#### Scenario: SR19 Re-running a day
- **WHEN** the file for the run date already exists
- **THEN** the command SHALL exit 2 naming `--overwrite` and leave the file unchanged
- **AND** `--overwrite` without `--out` SHALL be a usage error, and a run that fails after fetching SHALL leave no partial file

#### Scenario: SR20 An empty day is a file, not an error
- **WHEN** no universe event has its reaction session at `R + 11`
- **THEN** the command SHALL exit 0, write the two header rows only, and say the report is empty
- **AND** `--format json` SHALL be one parseable document with `rows: []` at any log level

#### Scenario: SR21 Reproducible
- **WHEN** the command runs twice on the same fixture cache and `--as-of`
- **THEN** stdout and the written file SHALL be byte-identical across runs and across log levels

### Requirement: Registry declaration and parity

`options scan-report` SHALL be a registry declaration (`options.scan_report`) with a
pydantic parameter model and a typed result. The CLI, API route and UI form SHALL derive
from it. Cross-field rules SHALL be model validators. Every parameter's help SHALL state
its default.

#### Scenario: SR22 Parity and help
- **WHEN** the CLI/API parity suite and the OpenAPI document are generated
- **THEN** `options scan-report` SHALL have a route and a form, and the generated client SHALL include it
- **AND** `sobres options scan-report --help` SHALL show `--out`, `--overwrite`, `--as-of` and `--regime-start` with their defaults
