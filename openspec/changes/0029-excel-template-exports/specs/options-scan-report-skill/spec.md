# options-scan-report-skill. delta (0029)

## MODIFIED Requirements

### Requirement: The skill verifies the file and summarizes it

After the report, the skill SHALL open `<R> - Options Scanner.xlsx` and confirm that its
header cells match the template and that its Ticker cells from row 3 equal the JSON row count.
It SHALL summarize the run date, target date, rate, rows, exclusions by reason, and the
`Dividend` and `Insufficient History` names, ending with the disclaimer.

#### Scenario: SK6 Verification and summary steps are in the skill
- **WHEN** the skill's text is read
- **THEN** it SHALL instruct opening the `.xlsx`, the header-cell check and the row-count check, and SHALL NOT mention a `.csv` file
- **AND** it SHALL list the summary fields above and end with the disclaimer

#### Scenario: SK4 Failures map to the documented exit codes
- **WHEN** the skill's text is read
- **THEN** it SHALL map exit 2 to a usage fix (`--overwrite`, a non-session `--as-of`), 3 to configuring the Massive key through `sobres init` or `sobres config`, 4 to waiting or narrowing `--index`/`--tickers`, and 5 to the data or rate message
- **AND** it SHALL tell Claude to quote the command's own hint rather than paraphrase it

## ADDED Requirements

### Requirement: The skill also writes the Position Tracker

After the report, the skill SHALL run `sobres options position tracker --out <dir>` into the
same directory. It SHALL report the open positions and those whose earnings date is within
two sessions. It SHALL NOT record, close or change a position, and SHALL NOT send email.

#### Scenario: SK8 Tracker step and limits
- **WHEN** the skill's text is read
- **THEN** it SHALL instruct the tracker command with the same `--out` directory, and the summary of open and near-earnings positions
- **AND** it SHALL contain no `options position record`, `options position close` or email-sending step
