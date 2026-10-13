# options-scan-report. delta (0030)

## MODIFIED Requirements

### Requirement: The whole US market on request

Every GICS sector SHALL be admitted by default, keeping the US listing gate and the cap band.
`--all-sectors` SHALL be accepted as a deprecated no-op that logs one WARNING, and SHALL no
longer be refused together with `--diversifier-sector`.
Explicit `--sectors` SHALL remain effective with either deprecated flag; default index
SHALL remain `nasdaq100`. Existing US-listing and cap-band gates SHALL remain effective.

#### Scenario: SR28 Every sector by default
- **WHEN** the report runs without sector flags on a day whose events include a Health Care name inside the cap band
- **THEN** that name SHALL be a row, and `parameters.sectors` SHALL be `all`
- **AND** `--all-sectors` SHALL produce the same rows with one deprecation WARNING
