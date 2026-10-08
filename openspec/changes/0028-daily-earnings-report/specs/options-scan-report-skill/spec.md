# options-scan-report-skill. delta (0028)

## ADDED Requirements

### Requirement: A Claude Code skill runs the daily report

The repository SHALL ship a Claude Code skill at
`.claude/skills/options-scan-report/SKILL.md`. Its frontmatter SHALL have `name:
options-scan-report` and a `description` that says when to use it (run, check or summarize
the daily pre-earnings options report) and that it is research only. `AGENTS.md` SHALL link
to it. The skill SHALL run `sobres options scan-report` with `--out` and `--format json`,
and SHALL take the run date from the JSON result, not from the clock.

#### Scenario: SK1 The skill is discoverable and well-formed
- **WHEN** the repository is loaded
- **THEN** `.claude/skills/options-scan-report/SKILL.md` SHALL exist, its YAML frontmatter SHALL parse, `name` SHALL be `options-scan-report`, and `description` SHALL be under 1024 characters and contain `research only`
- **AND** `AGENTS.md` SHALL contain a link to that path

#### Scenario: SK2 Every command the skill names exists
- **WHEN** the `sobres ...` commands in the skill's fenced code blocks are parsed
- **THEN** each SHALL resolve to a registered command, and each `--flag` SHALL be a parameter of that command
- **AND** renaming or removing `options scan-report`, `--out`, `--overwrite` or `--format` SHALL fail this test

### Requirement: The skill checks before it runs and verifies what it wrote

Before the report, the skill SHALL run `sobres --version` and `sobres doctor`, and SHALL
stop on a failing options, Massive or yfinance line, quoting that line's fix. After the
report, it SHALL confirm that the day's file exists, that it has the two header rows, and
that its data-row count equals the JSON row count. It SHALL then summarize: run date,
target date, rate and its date, rows, excluded rows by reason, and the names on `Dividend`
and `Insufficient History`. It SHALL end with the research-only disclaimer.

#### Scenario: SK3 Pre-flight and verification steps are in the skill
- **WHEN** the skill's text is read
- **THEN** it SHALL instruct `sobres --version` and `sobres doctor` before the report, and SHALL say to stop and quote the fix on a failing line
- **AND** it SHALL instruct the file and row-count check and the summary fields listed above, ending with the disclaimer

#### Scenario: SK4 Failures map to the documented exit codes
- **WHEN** the skill's text is read
- **THEN** it SHALL map exit 2 to a usage fix (`--overwrite`, a non-session `--as-of`), 3 to configuring the Massive key through `sobres init` or `sobres config`, 4 to waiting or narrowing `--index`/`--tickers`, and 5 to the data or rate message
- **AND** it SHALL tell Claude to quote the command's own hint rather than paraphrase it

### Requirement: The skill never acts beyond the report

The skill SHALL NOT pass `--overwrite` unless the user asks. It SHALL NOT place or record
orders or positions (`trade`, `options position`), edit settings, write or print keys, or
delete reports. It SHALL describe daily automation as a local scheduler running the
command itself after 16:30 New York. It SHALL state that a cloud routine has no access to
the local Massive key and is out of scope (0021).

#### Scenario: SK5 Guardrails are stated and enforced by text checks
- **WHEN** the skill's text is read
- **THEN** it SHALL contain no `sobres trade`, `options position`, `config set`, `init` invocation inside a fenced command block, and no `--overwrite` outside a step that says the user asked
- **AND** it SHALL name cron or launchd and Windows Task Scheduler as the daily route, and SHALL state that cloud routines are out of scope
