# earnings-options. delta (0026)

## MODIFIED Requirements

### Requirement: The universe admits US-listed names only

The universe (EO13) SHALL admit a name only when its primary listing is a US exchange
(Nasdaq GS/GM/CM, NYSE, NYSE American, NYSE Arca, Cboe BZX). A name on an OTC venue or a
foreign exchange SHALL be excluded with reason `not_us_listed`; a name whose venue the source
does not report SHALL be excluded with reason `listing_unknown`. The listing test SHALL run
before the sector and cap tests. The venue SHALL come from the same fundamentals read that
supplies market cap and sector, and `--market any` SHALL disable the listing test.

#### Scenario: UL1 Only US-listed names are admitted
- **WHEN** the universe resolves a Nasdaq name, an NYSE name, an OTC name and a Swiss-listed name, all inside the cap band and the admitted sectors
- **THEN** the Nasdaq and NYSE names SHALL be included
- **AND** the OTC and Swiss names SHALL be excluded with reason `not_us_listed`
- **AND** `coverage` SHALL count `not_us_listed` as 2

#### Scenario: UL2 An unknown venue is excluded and counted
- **WHEN** a member carries no venue (`us_listed` is `None`)
- **THEN** it SHALL be excluded with reason `listing_unknown`
- **AND** a foreign name outside the admitted sectors SHALL still be reported `not_us_listed`, the listing gate coming first

#### Scenario: UL3 The venue comes with the fundamentals
- **WHEN** the yfinance source reads `info` for a name
- **THEN** `Fundamentals.exchange` SHALL be the vendor's `exchange` code and `exchange_name` its `fullExchangeName`
- **AND** the universe member SHALL carry that code and `us_listed` true for `NMS`, `NGM`, `NCM`, `NYQ`, `ASE`, `PCX` and `BTS`, false for any other code, and `None` when the code is absent
- **AND** no request beyond the fundamentals read SHALL be made

#### Scenario: UL4 `--market any` admits every venue
- **WHEN** a universe-resolving command runs with `--market any`
- **THEN** the listing test SHALL not run and an OTC or foreign name SHALL be admitted when it passes sector and cap
- **AND** `parameters.market` SHALL record `any`

#### Scenario: UL5 `options universe` names the venue and the listing reason
- **WHEN** `options universe` runs on names from more than one venue
- **THEN** each row SHALL show the `exchange` code the source reported
- **AND** a non-US row SHALL show status `excluded` and reason `not_us_listed`
- **AND** the default `market` SHALL be `us` and the help text SHALL say so
