# earnings-options. delta (0027)

## ADDED Requirements

### Requirement: The universe starts from an index

Every command that resolves the options universe (`options universe`, `scan`, `backtest`,
`sweep`, `score`) SHALL take `--index nasdaq100|sp500|all`, default `nasdaq100`. Unless
`--tickers` is given, the index members SHALL be sent to the earnings calendar as its ticker
filter and the calendar's answer SHALL be filtered to the members again, before any per-name
lookup. `all` SHALL apply no filter. Membership SHALL come from a constituents file bundled
with the package, whose date and source SHALL be printed with every result that used it.

#### Scenario: IX1 The default index narrows the universe before any lookup
- **WHEN** `options universe` runs without `--tickers` and the calendar has AAPL, NVDA, JPM, XOM and TCEHY
- **THEN** the calendar SHALL be asked for exactly the Nasdaq-100 members
- **AND** only AAPL and NVDA SHALL be looked up at Yahoo, even when the calendar ignores the ticker filter
- **AND** `parameters.index` SHALL be `nasdaq100` and a note SHALL name the constituent count and as-of date

#### Scenario: IX2 `--index all` keeps today's behavior
- **WHEN** `--index all` is given
- **THEN** the calendar SHALL be asked with no ticker filter and every calendar name SHALL be looked up
- **AND** `--index sp500` SHALL admit the S&P 500 names among them

#### Scenario: IX3 Constituents are a dated file in the package
- **WHEN** the bundled file is read
- **THEN** it SHALL carry an as-of date and a source URL per index, about 100 Nasdaq-100 and about 500 S&P 500 tickers
- **AND** `BRK-B` and `BRK.B` SHALL be the same member

#### Scenario: IX4 `--tickers` is an explicit choice the index does not narrow
- **WHEN** `options universe --tickers JPM XOM` runs with the default index
- **THEN** both names SHALL be looked up, the calendar SHALL not be read, and a note SHALL say the index was not applied

#### Scenario: IX5 `--index` is declared once for every universe-resolving command
- **WHEN** `--help` runs for `universe`, `scan`, `backtest`, `sweep` and `score`
- **THEN** each SHALL show `--index` with `Default nasdaq100`
- **AND** an unknown index SHALL be a usage error (exit 2)
