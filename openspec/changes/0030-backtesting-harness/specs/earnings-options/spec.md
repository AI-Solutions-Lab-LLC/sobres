# earnings-options. delta (0030)

## MODIFIED Requirements

### Requirement: Diversifier sector by measured beta

The universe SHALL admit every GICS sector by default. `--sectors` SHALL filter it.
`--diversifier-sector` SHALL be accepted as a deprecated no-op for one minor release that
logs one WARNING naming `--sectors`. `options hedge-sector` SHALL remain an informational
report of sector betas to the technology proxy and SHALL NOT gate the universe.
An explicit `--sectors` filter SHALL take precedence over deprecated no-op flags. Tests
SHALL check defaults and behavior, not ban legitimate sector-name literals in source.

#### Scenario: BH1 Every sector by default
- **WHEN** `options universe` runs on a fixture with Information Technology, Health Care and Energy names inside the cap band
- **THEN** all three SHALL be admitted and none SHALL be excluded as `sector_excluded`
- **AND** `--sectors "Health Care"` SHALL admit only the Health Care name

#### Scenario: BH2 Deprecated sector flags
- **WHEN** `options scan --diversifier-sector energy` or `options scan-report --all-sectors` runs
- **THEN** the universe SHALL equal the default universe and one WARNING SHALL name the deprecation
- **AND** when `--sectors "Health Care"` is also supplied, that explicit filter SHALL remain effective

#### Scenario: BH3 No technology default left
- **WHEN** the architecture suite runs
- **THEN** no file in `src/` outside the GICS name table SHALL use `"Information Technology"` as a default or a required sector
