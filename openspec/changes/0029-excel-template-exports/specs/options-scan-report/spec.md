# options-scan-report. delta (0029)

## MODIFIED Requirements

### Requirement: The dated file matches the owner's sheet

`--out DIR` SHALL write `DIR/<R> - Options Scanner.xlsx` from the bundled Options Scanner
template, creating `DIR` if needed, and SHALL NOT write a CSV file. Data SHALL start at row 3,
in columns A to U as the template's row 2 names them, in the order of the projected-return
requirement.

#### Scenario: XL9 The Options Scanner workbook
- **WHEN** the 2026-10-08 report is written with `--out`
- **THEN** the file SHALL be `2026-10-08 - Options Scanner.xlsx` and no `.csv` SHALL be written
- **AND** row 3 SHALL hold the first-ranked row, with Ticker in A, Market Cap in B, Earnings Date in D, the ATM group in F to J, Largest ITM in K to O, Smallest OTM in P to T and Exclude Reason in U
- **AND** the tickers in column A from row 3 SHALL be in the same order as the JSON rows

### Requirement: Stdout CSV is flat and only the table carries the disclaimer

`--format csv` on stdout SHALL be a single-header document with group-prefixed column
names. Neither the stdout CSV nor the workbook SHALL carry the disclaimer. The table output
SHALL carry it.

#### Scenario: SR26 Flat CSV on stdout
- **WHEN** the report runs with `--format csv`
- **THEN** stdout SHALL have one header row, with names such as `ATM Call Description` and `Smallest OTM Target Call Price`, and SHALL parse with `csv.DictReader`
- **AND** neither stdout CSV nor any cell of the workbook SHALL contain the disclaimer, and `--format table` SHALL end with it

### Requirement: An empty day is a file, not an error

When no universe event has its reaction session at `R + 11`, the command SHALL exit 0, write
the template with no data rows, and say the report is empty.

#### Scenario: SR20 An empty day is a file, not an error
- **WHEN** no universe event has its reaction session at `R + 11`
- **THEN** the command SHALL exit 0, write the workbook with rows 1 and 2 only filled, and say the report is empty
- **AND** `--format json` SHALL be one parseable document with `rows: []` at any log level

### Requirement: The report is reproducible

The same inputs, cache and `--as-of` SHALL give byte-identical stdout and workbook, at any log
level.

#### Scenario: SR21 Reproducible
- **WHEN** the command runs twice on the same fixture cache and `--as-of`
- **THEN** stdout and the written workbook SHALL be byte-identical across runs and across log levels
