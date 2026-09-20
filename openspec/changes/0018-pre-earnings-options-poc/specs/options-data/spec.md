# options-data — delta (0018)

## ADDED Requirements

### Requirement: Entitled point-in-time inputs

The system SHALL admit data for strategy validation only when its contract fields,
historical coverage, timestamps and usage rights are recorded and verified.

#### Scenario: OD1 Cheap data without historical quotes
- **WHEN** a configured plan provides aggregate prices or current IV but lacks historical bid/ask
- **THEN** validation SHALL report the missing capability and prohibit execution-quality backtests with that source
- **AND** available data MAY support clearly labelled parser/demo research without a profitability claim

#### Scenario: OD2 Replaying event and feature availability
- **WHEN** earnings timing or a feature is revised or first collected after a historical decision cutoff
- **THEN** replay SHALL use only the version available at that cutoff
- **AND** unprovable historical confirmation SHALL be excluded with a reason and counted in coverage

#### Scenario: OD3 Imported data and provider failure
- **WHEN** an entitled file import or API request is ingested, retried, rate-limited or denied
- **THEN** the adapter SHALL preserve provider identity, licensing/entitlement metadata, timestamps and content hashes, deduplicate safely, and expose actionable retry/credential errors
- **AND** cached and refreshed runs over the same pinned revision SHALL produce equivalent normalized observations without replacing missing values silently

### Requirement: Contract and observation fidelity

The system SHALL preserve option identity, quote quality, currency, corporate actions
and missingness independently from requested date coverage.

#### Scenario: OD4 Adjusted or illiquid contract
- **WHEN** a contract has an adjusted deliverable, unsupported exercise/settlement convention, non-USD quote, zero/crossed/stale bid, unknown multiplier or insufficient displayed size
- **THEN** the baseline SHALL reject it with the specific reason rather than assume a standard usable contract

#### Scenario: OD5 Held call survives an ATM change
- **WHEN** the underlying moves so another strike becomes ATM during a backtest
- **THEN** holdings and realized P&L SHALL continue to use the original contract ID
- **AND** feature-surface re-centering SHALL be identified separately from position valuation

#### Scenario: OD6 Optional feature unavailable
- **WHEN** a social, news, skew, VIXEQ or all-time-high feature is unavailable, unlicensed, stale or lacks history
- **THEN** it SHALL be marked unavailable, never zero or fabricated
- **AND** a model requiring that feature SHALL abstain while an independently validated compatible baseline MAY still run

### Requirement: Reproducible input manifests

Every research run SHALL pin the data, calendar, model, configuration, code and
normalization versions needed to reproduce its output.

#### Scenario: OD7 Dataset later changes
- **WHEN** a vendor revises history after a saved run
- **THEN** replay with the original manifest SHALL resolve the original retained inputs and reproduce the original numerical output
- **AND** a new revision SHALL create a distinct manifest with explicit differences

#### Scenario: OD8 IV cannot be computed honestly
- **WHEN** an IV solver lacks dividend/rate/exercise inputs, violates price bounds or fails to converge
- **THEN** the result SHALL be unavailable with a diagnostic, not a zero/default IV
- **AND** its provider or solver convention SHALL remain visible in every dependent feature

### Requirement: End-of-day quote shape and request budgets

The options port SHALL expose an `eod_quotes` capability returning close bid,
ask, sizes and timestamps per contract and session, and every adapter SHALL
declare whether it supplies it natively or by aggregation. Every historical
fetch SHALL run under an explicit request budget.

#### Scenario: OD12 EOD quotes by aggregation are labelled and budgeted
- **WHEN** an adapter can only supply tick-level quotes and must aggregate them to a close NBBO
- **THEN** its capability declaration SHALL say `eod_quotes: aggregated`, each observation SHALL carry the timestamp of the last quote used and the number of requests spent
- **AND** a run whose request budget is exhausted SHALL stop at a checkpoint with the events covered and the reason, never with silently missing sessions

#### Scenario: OD13 Point-in-time market cap and sector
- **WHEN** the universe for a 2025 cutoff is resolved with a source that only has current shares outstanding or current sector
- **THEN** the observations SHALL be flagged `cap-as-of-today` or `sector-as-of-today` with the source named, and a filings-backed share count strictly before the cutoff SHALL be preferred when available
- **AND** a name whose band or sector differs between the two sources SHALL be counted and listed in the coverage report

### Requirement: Vendor-agnostic data ports

Options and earnings data SHALL enter the system only through owned ports whose
initial design is checked against the Massive API, with the adapter declaring
the capabilities it supplies. A ThetaData adapter, which runs through a local
terminal process, SHALL satisfy the same port and conformance suite, and its
terminal SHALL be a diagnosed runtime dependency.

#### Scenario: OD9 Provider individuality stays in its adapter
- **WHEN** a second vendor adapter is added, or vendors differ in field names, units, symbology, pagination, rate limits or authentication
- **THEN** core math and command handlers SHALL see only owned types, and the recorded-fixture conformance suite SHALL pass on every adapter
- **AND** an input a vendor cannot supply SHALL be declared unavailable in its capability declaration and surfaced as such, never emulated from other fields

### Requirement: Verified provider access and integration evidence

Each selected provider SHALL have a documented credential mapping and independent
dataset capability checks. Offline tests SHALL work without secrets or network.
Live readiness SHALL require bounded reads through the application's adapters,
with redacted evidence and no trading or subscription side effects.

#### Scenario: OD10 Authentication is distinct from entitlement
- **WHEN** a key authenticates for an account, bars or reference endpoint but quotes or earnings are denied, or only indicative options data is available
- **THEN** the affected capability SHALL remain unavailable with a specific credential, entitlement or feed diagnostic
- **AND** indicative quotes, bars and final calendar dates SHALL NOT substitute for observed historical bid/ask or point-in-time calendar vintages

#### Scenario: OD11 Offline and live verification have separate gates
- **WHEN** local or PR fixture tests run without credentials, or an explicitly enabled protected service-integration job runs
- **THEN** fixture tests SHALL remain deterministic with network blocked; live tests SHALL check normalized data for each selected required service with bounded calls and isolated storage
- **AND** missing/invalid required credentials and denied datasets SHALL fail live readiness, optional services SHALL report explicit skips, and an all-skipped result SHALL NOT count as passing service verification
- **AND** logs/artifacts SHALL omit secret values, account details and unlicensed raw payloads, and probes SHALL NOT submit orders, mutate subscriptions or rotate credentials
