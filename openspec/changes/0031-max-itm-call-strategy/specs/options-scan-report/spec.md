# options-scan-report. delta (0031)

## ADDED Requirements

### Requirement: Report membership ten sessions before the reaction session

The report for run date `R` SHALL hold every universe event whose reaction session is
`R + 10` sessions (`report_date = session_before(S, 10)`), replacing 0028's eleven. The target
date SHALL stay `S-1`. The header and JSON SHALL name the entry session `S-9`.

#### Scenario: MXR1 One session later than 0028
- **WHEN** the report runs for 2026-10-07
- **THEN** it SHALL hold the BO 2026-10-21 release (reaction 10/21) and not the AC 2026-10-21 release (reaction 10/22), which SHALL be on the 2026-10-08 report
- **AND** the 2026-10-07 header SHALL name entry session 2026-10-08 and target date 2026-10-20

### Requirement: The bought contract and the spread gate on the report

Each row SHALL name the bought contract (always `Largest ITM`, the max in-the-money rule) in
the table and in JSON `buy`, with its contract, strike and target price. A failed $0.05 gate
SHALL add `Spread Wide: <group>` to Exclude Reason, after 0028's reasons, without blanking any
column. The workbook template's columns SHALL not change.

#### Scenario: MXR2 Bought group and a wide spread on the same row
- **WHEN** the close is 100.60 with strikes 100 and 101, and the 100 call quotes 2.40 / 2.48
- **THEN** JSON `buy` SHALL name the 100 call as `Largest ITM`
- **AND** Exclude Reason SHALL be `Spread Wide: Largest ITM`, and the Largest ITM columns SHALL still show its price and IVs
