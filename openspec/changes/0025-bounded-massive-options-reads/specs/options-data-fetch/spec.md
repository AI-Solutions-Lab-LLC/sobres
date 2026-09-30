# options-data-fetch. delta (0025)

## ADDED Requirements

### Requirement: A close quote is one request per contract

`MassiveOptionsSource.eod_quotes` SHALL make exactly one request (plus retries) per
contract and SHALL NOT follow `next_url` on the quotes endpoint.

#### Scenario: OB1 Quotes are one request per contract
- **WHEN** the transport answers every quote request with one row and a `next_url`, and three contracts are asked for
- **THEN** the recorded transport SHALL have seen three requests, none carrying the `next_url` cursor
- **AND** the batch and the budget SHALL each count three requests

### Requirement: Contract reads are bounded by expiry and strike

`OptionsDataSource.contracts(underlying, as_of, *, expiry_from=None, expiry_to=None,
strike_min=None, strike_max=None)` SHALL return only contracts inside the given inclusive
bounds. An adapter that can filter server-side SHALL send the bounds on every request
and page; one that cannot SHALL filter its own result.

#### Scenario: OB2 Contract reads carry the expiry window and strike band
- **WHEN** Massive `contracts()` is called with an expiry window and a strike band
- **THEN** every recorded request, including the `next_url` page and the expired view, SHALL carry `expiration_date.gte`, `expiration_date.lte`, `strike_price.gte` and `strike_price.lte`
- **AND** a call with no bounds SHALL send none of them
- **AND** the page guard message SHALL name the underlying, the date and the bounds sent

#### Scenario: OB3 Scan reads contracts near the money only
- **WHEN** `collect_event_inputs` runs on the synthetic world
- **THEN** every contracts read SHALL carry an expiry window after the release and a strike band around the event's closes
- **AND** the collected inputs and requests spent SHALL equal those of a read of the whole chain

#### Scenario: OB4 IV reads contracts near the money only
- **WHEN** `options iv` reads a month's chain
- **THEN** the read SHALL start at the month's first session and carry an upper expiry bound and a strike band

#### Scenario: OB5 A live scan of three large caps completes
- **WHEN** `options scan --tickers <name>` runs on a live Massive key for AAPL, MSFT and JPM
- **THEN** each SHALL exit 0 with a `rows` list and SHALL NOT report a page-guard stop
