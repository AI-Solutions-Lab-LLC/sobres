# options-scan-report. delta (0032)

## ADDED Requirements

### Requirement: Opt-in 8-K event screen

`options scan-report --event-screen` SHALL screen each row's 8-K filings with `available_at`
in the 10 sessions up to the run date's close, using the item-code rules and the `events@1`
questions of design §5, one item section or exhibit per text. Each flag SHALL cite the form,
accession number, item and `available_at`. Without the option, no filing SHALL be read.

#### Scenario: EV1 Pending acquisition flagged with its source
- **WHEN** the report runs for 2026-10-21 with `--event-screen`, and ACME filed an 8-K on 2026-10-20 whose Item 8.01 announces a definitive agreement to be acquired for cash, with the fake classifier answering `deal_pending` 0.94 against a fitted threshold of 0.80
- **THEN** ACME's JSON `events.flags` SHALL hold `deal_pending` with p 0.94 and that filing's accession number, item and `available_at`, and the table SHALL show `deal_pending (0.94)`
- **AND** an 8-K disseminated after the 2026-10-21 close SHALL not be read for that run

#### Scenario: EV2 Item codes need no classifier
- **WHEN** BETA filed an 8-K with Item 4.02 in the window and the classifier setting is `off`
- **THEN** BETA SHALL carry `restatement` from the item code, and the free-text flags SHALL be `unscreened: classifier_off`
- **AND** the run SHALL log one WARNING naming how many rows were not fully screened

### Requirement: The screen is advisory and never shown as clean when it did not run

An event flag SHALL NOT change `buy`, SHALL add nothing to Exclude Reason and SHALL NOT change
the workbook template's columns. A row whose filings could not be fetched or parsed SHALL show
`unscreened: <reason>`, never an empty flag list. The table footer SHALL name the labeller, its
revision, the question-set version and the study's date and coverage, and SHALL say that the
screen is advisory.

#### Scenario: EV3 Advisory and honest about gaps
- **WHEN** ACME carries `deal_pending` and GAMA's only 8-K exhibit fails to parse
- **THEN** ACME's `buy` and Exclude Reason SHALL be what they are without `--event-screen`, and the workbook SHALL have the 0029 columns unchanged
- **AND** GAMA SHALL show `unscreened: no_text`, and stdout SHALL be byte-identical at every log level
