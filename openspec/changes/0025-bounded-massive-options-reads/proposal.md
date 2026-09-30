---
change: 0025-bounded-massive-options-reads
depends_on: [0018-pre-earnings-options-poc, 0023-earnings-calendar-filters-and-scan-window]
status: implemented
---

# Massive options reads ask for one quote and a near-the-money chain

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/167
Related: #161 (0023, the earnings calendar fix), #165.

## Outcome

`sobres options scan --tickers <name>` scores a large-cap underlying on a live Massive
key instead of failing. A close quote costs one request per contract, and a contract
read covers only the expiries and strikes the scan can use.

## Why

Run on 2026-09-30 with sobres 2.2.0 over the 55 names the default universe admits for
the next 28 days, one `scan --tickers X` each:

- 42 failed with `massive: options quotes stopped after 20 rows over 20 pages`
- 9 failed with `massive: options contracts stopped after 20,000 rows over 20 pages`

1. **Quotes.** `MassiveOptionsSource.eod_quotes` asks `/v3/quotes/{contract}` for
   `limit=1` but read it through `pages()`, which follows `next_url`. With `limit=1`
   the live endpoint always returns a `next_url` to older quotes, so each contract took
   20 requests from `options_request_budget` and then failed.
2. **Contracts.** `/v3/reference/options/contracts` was read whole, 1,000 rows a page
   with a 20-page cap, so any underlying with more than 20,000 listed contracts failed.
   The scan uses calls on one or two expiries after the release, within a few strikes
   of the money.

## What changes

1. `eod_quotes` makes one `get()` per contract and takes the first row. `next_url` is
   never followed.
2. `OptionsDataSource.contracts(underlying, as_of, *, expiry_from, expiry_to,
   strike_min, strike_max)`: optional inclusive bounds. Massive sends them as
   `expiration_date.gte/lte` and `strike_price.gte/lte`. The fixture and fake sources
   filter in memory through the shared `within_bounds` helper. The conformance suite
   checks all three.
3. `collect_event_inputs` (scan, backtest, sweep, score) reads expiries from the day
   after the first release to the last release + 14 + 45 days, and strikes from 0.7x
   the lowest to 1.3x the highest close of the event's sessions.
4. `options iv` reads each month's chain from the month's first session to its last
   session + 90 days, with the same strike band around that month's closes.
5. The contracts page guard names the underlying, the date and the bounds it sent.

## Non-goals

- Filtering contracts by right (`contract_type=call`). The bounds already make the read
  small, and puts stay available to other callers.
- Changing `MAX_PAGES` or the page size.

## Risks

- A bound that is too narrow could drop the expiry a rule would pick, or a strike inside
  `STRIKE_WIDTH` of the money. The expiry window is longer than one monthly cycle, and
  the band (±30% of the closes) holds well over three strikes on each side for any listed
  strike ladder. `OB3` checks that bounded and whole-chain reads give identical inputs on
  the synthetic world.
