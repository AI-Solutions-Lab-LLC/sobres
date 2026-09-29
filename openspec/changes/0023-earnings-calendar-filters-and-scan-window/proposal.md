---
change: 0023-earnings-calendar-filters-and-scan-window
depends_on: [0018-pre-earnings-options-poc, 0022-provider-rate-limit-and-pacing]
status: proposed
---

# Earnings calendar fetches ask for what the scan needs

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/161
Sibling: [0022-provider-rate-limit-and-pacing](../0022-provider-rate-limit-and-pacing/proposal.md)
(issue #160). Planning PR: not opened yet; this change is reviewed locally first.
Spec delta to 0018: the scan horizon default changes, so the scenario lives
here and 0018's `research.md` gets a pointer.

## Outcome

`sobres options scan --tickers JPM,BAC,C,...` (23 banks) completes during
peak earnings season instead of stopping with
`massive-benzinga: earnings calendar has more than 20 pages`. The Massive
request carries the ticker filter and a page size near the documented maximum,
so the bank case is two requests, not twenty thousand rows. `scan` without
`--tickers` fetches only the forward window it can act on (28 calendar days:
the latest T-15 entry is 27 days out around holidays, plus a day of slack),
resolves the universe on those names, and then fetches history for the admitted names only. The effective windows are
printed in the header and saved with the run. When the page guard still
trips, the error says what was fetched and which flag narrows it.

```bash
$ sobres options scan --diversifier-sector Financials --tickers JPM,BAC,C,WFC,GS,MS
scan window: 2026-09-30 to 2026-10-27 (--horizon-days 28); history from 2025-01-20 for 6 names
ticker  release     entry  exit_by     contract               call_mid  spread  score   status
JPM     2026-10-14  T-10   2026-10-13  O:JPM261017C00320000   4.85      0.05    0.61    candidate
...
```

## Why

`MassiveBenzingaEarnings.events(start, end)` sends `date.gte`, `date.lte` and
`limit=1000` and nothing else (`src/sobres/data/options/massive.py`, the
`events` method). `_MassiveClient.pages()` follows `next_url` up to
`MAX_PAGES = 20` and raises. That is a 20,000-row ceiling in disguise. `scan`
asks for `[history_start, as_of + 45 days]` in one call (`_run_scan` →
`_load`, `src/sobres/cli/commands/options.py:1369-1377`), where
`history_start` is 2025-01-20 (current regime) or 2022-03-01 (pre-regime).
Twenty months of every US earnings row is far past 20,000, and `--tickers`
does not help because the filter is applied in Python after the download
(`_load`, `:507`). `options calendar --tickers` works only because its window
is narrower.

The Massive Benzinga earnings endpoint supports `ticker.any_of` (comma
separated), `date.gte`/`date.lte`, `limit` up to 50,000 (default 100), `sort`
and `next_url` (https://massive.com/docs/rest/partners/benzinga/earnings.md,
read 2026-09-29). Everything needed to ask a narrow question is there; the
adapter just does not ask it.

## What changes

1. **Ticker filter at the API.** `EarningsCalendarSource.events()` gains an
   optional `tickers` argument. The Massive adapter sends `ticker.any_of`,
   chunked at 50 tickers per request, and merges the pages. Callers that
   filter in Python today (`_load`, `calendar`, `universe`) pass the list
   through instead.
2. **Page size.** `EARNINGS_PAGE_LIMIT = 10000` for the earnings endpoint
   (documented maximum 50,000). The contracts and quotes endpoints keep
   `PAGE_LIMIT = 1000`, which is their own documented maximum.
3. **An honest guard.** `pages()` takes a `max_pages` and, on tripping, raises
   with rows fetched, pages fetched, the window and tickers requested, and the
   flag that narrows it (`--horizon-days`, `--from/--to`, `--tickers`). The
   default stays 20 pages, which at 10,000 rows is 200,000 rows: a runaway
   guard, not a working limit.
4. **Two windows for `scan`, fetched separately.** Forward: `[as_of + 1,
   as_of + horizon_days]`, full market or `--tickers`. History: `[history_start,
   as_of]` for the admitted names only, sent with the ticker filter. The
   universe is resolved between the two fetches, so history is never pulled
   for names the cap or sector band rejects.
5. **`--horizon-days`** (default 28, valid 8 to 60) replaces the
   `SCAN_HORIZON_DAYS = 45` constant. **`--from` / `--to`** on `scan` name an
   explicit release window, mutually exclusive with `--horizon-days` by model
   validator. A `--from/--to` wider than T-15..T-5 can use warns once.
6. **`universe --window-days` default 90 → 28**, matching the scan horizon.
   90 days is a full season of names to look up one by one on yfinance; 28
   days is the set the strategy can enter next.
7. **The effective windows print** in the table header and land in the saved
   run's parameters (`scan_from`, `scan_to`, `history_from`, `history_names`).
8. **Recorded fixture** for a multi-page earnings response so `pages()` is
   tested offline, and the request parameters are asserted on the transport
   fake, not inferred from results.

## Non-goals

- Caching calendar pages by month across runs. With history fetched only for
  admitted names, a scan's calendar cost is a handful of requests; the cache
  is not needed to fix the failure. Left for a later change if scans are run
  many times a day.
- Changing `backtest` or `sweep` windows. They read from stored artifacts and
  manifests, and their history window is the study design, not a fetch
  problem. Only `scan`, `universe` and `calendar` fetch live.
- A second earnings provider. The port change (optional `tickers`) is
  backward compatible; the fake and fixture sources ignore it.
- Point-in-time market cap. `universe` still uses current fundamentals and
  still flags `cap-as-of-today`.

## Risks

- **URL length with `ticker.any_of`.** Fifty tickers at up to five characters
  plus commas is about 300 characters, well under any 2 KB limit. The chunk
  size is a constant with a test.
- **Massive's undocumented chunk behavior.** Whether `ticker.any_of` returns
  every version (vintage) of an event the way an unfiltered query does is a
  live question. The network test asserts the filtered and unfiltered
  responses agree for three names on one day.
- **The default horizon shrink is a behavior change** (45 → 28 days). A scan
  row whose release was 29 to 45 days out is no longer shown; it was never
  enterable (entry is T-15 at the earliest: 21 calendar days in an ordinary
  stretch, up to 27 around holidays). Noted in
  `CHANGELOG.md`; the `--horizon-days` flag restores the old width.
- **Two fetches where there was one.** The forward fetch and the history fetch
  come from the same source at different times; a version that appears
  between them is caught on the next run. Same exposure as today.
