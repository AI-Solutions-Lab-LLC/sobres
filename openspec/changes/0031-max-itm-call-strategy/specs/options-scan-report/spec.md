# options-scan-report. delta (0031)

## ADDED Requirements

### Requirement: The report is that day's buy list

The report SHALL keep 0028's membership (reaction session `R + 11` sessions) and its ramp
window (`S-11` to `S-1`). It SHALL be the list of that day's purchases, bought at the run
date's close (D13): the header and JSON SHALL name the run date as the entry session, and the
target date SHALL stay `S-1`.

#### Scenario: MXR1 The report is the day's buy list
- **WHEN** the report runs for 2026-10-07
- **THEN** it SHALL hold the AC 2026-10-21 and BO 2026-10-22 releases (reaction 10/22), as 0028's SR1 does
- **AND** the header SHALL say to buy at the 2026-10-07 close, and name target date 2026-10-21

### Requirement: The bought contract and the spread gate on the report

Each row SHALL name the bought contract (always `Largest ITM`, the max in-the-money rule) in
JSON `buy`, with its contract, strike and target price. A failed $0.05 gate SHALL add
`Spread Wide: <group>` to Exclude Reason, after 0028's reasons, without blanking any column.
The workbook template's columns SHALL not change.

#### Scenario: MXR2 Bought group and a wide spread on the same row
- **WHEN** the close is 100.60 with strikes 100 and 101, and the 100 call quotes 2.40 / 2.48
- **THEN** JSON `buy` SHALL name the 100 call as `Largest ITM`
- **AND** Exclude Reason SHALL be `Spread Wide: Largest ITM`, and the Largest ITM columns SHALL still show its price and IVs

### Requirement: The entry decision at the report close

JSON `buy` SHALL say whether the row is a candidate and why not: `excluded` (a row reason),
`no_quote`, `spread_wide` or `no_projected_profit`. A candidate SHALL carry its entry price,
the Largest ITM's closing mid, and the take-profit and stop levels fixed from it (D7, D13).

#### Scenario: MXR3 A candidate is bought at the closing mid
- **WHEN** both bracket calls quote within $0.05, the Largest ITM's closing mid is 6.20 and its target is above 6.20
- **THEN** `buy` SHALL be a candidate with entry price 6.20, a take-profit above 6.20 and a stop of 0.70 × 6.20 = 4.34
- **AND** a row with `Insufficient History` SHALL have reason `excluded`
