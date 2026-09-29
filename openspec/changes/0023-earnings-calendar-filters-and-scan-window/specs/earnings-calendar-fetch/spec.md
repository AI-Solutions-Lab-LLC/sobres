# earnings-calendar-fetch. delta (0023)

## ADDED Requirements

### Requirement: The earnings calendar port accepts a ticker filter

`EarningsCalendarSource.events(start, end, *, tickers=None)` SHALL return every
retained version of events with a release date in `[start, end]`, restricted to
`tickers` when given. An adapter that can filter server-side SHALL send the
filter on the request; one that cannot SHALL filter its own result. Callers
SHALL NOT filter tickers in Python after an unfiltered fetch.

#### Scenario: EC1 Filtered events keep every version
- **WHEN** a source holds two versions each for `JPM` and `BAC` and one for `WFC`, and `events(start, end, tickers=["JPM", "BAC"])` is called
- **THEN** the result SHALL contain exactly the four `JPM` and `BAC` versions, numbered as in the unfiltered result, and no `WFC` row
- **AND** the fake, fixture and Massive adapters SHALL all pass this case in the conformance suite

### Requirement: The Massive earnings adapter asks a narrow question

`MassiveBenzingaEarnings.events()` SHALL send `date.gte`, `date.lte`,
`limit=10000` and `sort=date.asc`, and when `tickers` is given SHALL send
`ticker.any_of` as a comma-separated list in chunks of at most 50 tickers per
request, merging the pages of every chunk. Contract and quote requests SHALL
keep their own page size (1000, the contracts endpoint's documented maximum).

#### Scenario: EC2 The ticker filter is on the request
- **WHEN** `events(start, end, tickers=["JPM", "BAC", "C"])` runs against the recorded transport
- **THEN** the transport SHALL have received one request whose query carries `ticker.any_of=BAC,C,JPM`, `limit=10000` and `sort=date.asc`
- **AND** the assertion SHALL be on the recorded request, not on the rows returned

#### Scenario: EC3 Fifty-one tickers are two requests
- **WHEN** `tickers` has 51 distinct names
- **THEN** the adapter SHALL make two requests, with 50 and 1 tickers, and the merged result SHALL number versions per event exactly as one request would

#### Scenario: EC4 Multi-page responses are followed to the end
- **WHEN** the recorded fixture answers a request with three pages linked by `next_url`
- **THEN** `pages()` SHALL return every row from all three pages and spend three requests from the budget

### Requirement: The page guard says what it fetched and how to narrow it

`pages()` SHALL stop after `max_pages` (default 20) and raise `ProviderError`
whose message names the rows fetched, the pages fetched, the requested window
and whether a ticker filter was sent, and whose hint names `--horizon-days`,
`--from/--to` and `--tickers`. The bare message
`earnings calendar has more than 20 pages` SHALL NOT appear.

#### Scenario: EC5 Guard message is specific
- **WHEN** a transport answers 21 pages of 10,000 rows for the window 2025-01-20 to 2026-10-24 with no ticker filter
- **THEN** the error SHALL contain `200,000 rows`, `20 pages`, `2025-01-20..2026-10-24`, `all tickers` and all three flag names
- **AND** the command SHALL exit 4

### Requirement: Scan fetches a forward window and a per-name history window

`sobres options scan` SHALL fetch the calendar in two steps: first the forward
window `[as_of + 1, as_of + horizon]` (or the explicit `--from/--to` window)
for the whole market or for `--tickers`; then, after the universe is resolved,
the history window `[history_start, as_of]` for the admitted names only, sent
with the ticker filter. History SHALL NOT be fetched for names the universe
excluded. `backtest` and `sweep` SHALL keep their single stored-artifact path.

#### Scenario: EC6 Two fetches, history only for admitted names
- **WHEN** `scan --as-of 2026-09-29 --tickers JPM,BAC,C` runs and the universe admits `C` only
- **THEN** the earnings source SHALL receive exactly two `events()` calls: `(2026-09-30, 2026-10-27, tickers=[BAC, C, JPM])` and `(2025-01-20, 2026-09-29, tickers=[C])`
- **AND** `JPM` and `BAC` SHALL appear in the exclusion counts with their reasons, as today

#### Scenario: EC7 Backtest is unchanged
- **WHEN** `backtest` runs on the synthetic world
- **THEN** it SHALL make the same single `events()` call it makes today

### Requirement: The scan window is a documented, bounded parameter

`scan` SHALL declare `--horizon-days` (integer, 8 to 60, default 28) and
`--from`/`--to` (dates, given together) as registry parameters, so the CLI,
API and UI derive them and the parity test covers them. `--from/--to` and
`--horizon-days` SHALL exclude each other by model validator. The default
SHALL be defined once in `core/options/pipeline.py` beside the entry window it
derives from, and the CLI module SHALL carry no horizon constant of its own.
`universe --window-days` SHALL default to the same 28 days.

#### Scenario: EC8 Range and exclusivity are usage errors
- **WHEN** `scan --horizon-days 7`, `scan --horizon-days 61`, `scan --from 2026-10-01`, or `scan --from 2026-10-01 --to 2026-10-20 --horizon-days 25` is given
- **THEN** each SHALL be a usage error (exit 2) whose message names the rule that failed (the 8 to 60 range, the pairing, or the exclusivity)

#### Scenario: EC9 Default horizon covers the entry window with slack
- **WHEN** no window flags are given
- **THEN** the forward window SHALL end 28 calendar days after `--as-of`, and 28 SHALL exceed the calendar distance from `--as-of` to the furthest release that still has entry offset T-15, for every `as_of` in the NYSE calendar for 2025 and 2026 (the worst case, around holidays, is 27 days)

#### Scenario: EC10 A wide explicit window warns once
- **WHEN** `scan --from 2026-10-01 --to 2026-12-31` is given with `--as-of 2026-09-29`
- **THEN** one WARNING SHALL say rows outside T-15..T-5 will be filtered out by the entry rule, and the command SHALL still run

### Requirement: The effective windows are printed and saved

The scan table header SHALL print the forward window with how it was chosen
(`--horizon-days N` or `--from/--to`) and the history window with the number
of admitted names it covers. A saved run (`--save-run`) and `--format json`
SHALL carry `scan_from`, `scan_to`, `scan_window_how`, `history_from` and
`history_names` in `parameters`.

#### Scenario: EC11 Header and run record carry the windows
- **WHEN** `scan --as-of 2026-09-29 --tickers JPM,BAC,C --save-run` runs on the synthetic world
- **THEN** the header SHALL contain `scan window: 2026-09-30 to 2026-10-27 (--horizon-days 28)` and `history: from 2025-01-20 for 1 admitted name`
- **AND** the saved run's parameters SHALL contain the same five fields with those values

### Requirement: A full-market scan never shows the bare page error

`sobres options scan` with no `--tickers` during peak season SHALL either
complete or fail with the specific guard message from EC5.

#### Scenario: EC12 Peak season without tickers
- **WHEN** the transport answers more than 20 pages for the forward window
- **THEN** the failure SHALL be the EC5 message, and the string `has more than 20 pages` SHALL NOT appear anywhere in the output
