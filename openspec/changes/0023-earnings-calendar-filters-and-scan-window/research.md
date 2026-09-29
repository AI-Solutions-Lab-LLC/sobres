# Research: earnings calendar pagination (read 2026-09-29)

What was checked before writing the proposal. Code references are against
`main` at `3c63357` (release 2.1.0).

## The failure, traced

- `scan` → `_run_scan` (`src/sobres/cli/commands/options.py:1362-1378`) calls
  `_load(start=history, end=as_of + timedelta(days=SCAN_HORIZON_DAYS))` with
  `SCAN_HORIZON_DAYS = 45` (`:134`) and `history` = `--regime-start`
  (2025-01-20, `core/options/evaluation.py:38`) for `current-regime` training,
  or `DEFAULT_HISTORY_START_PRE_REGIME` = 2022-03-01
  (`core/options/pipeline.py:90`) otherwise.
- `_load` (`:495-510`) does `earnings.events(start, end)` for that whole span
  and only then drops tickers not in `--tickers`. The filter never reaches the
  API.
- `MassiveBenzingaEarnings.events()` sends `date.gte`, `date.lte`,
  `limit=PAGE_LIMIT` (1000) and a fresh unbounded `RequestBudget()`
  (`src/sobres/data/options/massive.py`, `events` method). `pages()` follows
  `next_url` up to `MAX_PAGES = 20` and raises `"... has more than 20 pages"`
  with hint `"narrow the window or the underlying"` (`:189-215`).
- So the cap is 20 × 1000 = 20,000 rows. Twenty months of every US earnings
  row, with revisions counted as separate rows, exceeds it during a season.
- `options calendar` (`:848-905`) takes `--from/--to` and filters tickers the
  same way in Python; it works only because its window is what the user typed.
- `options universe` (`:740-760`) fetches `events(as_of, as_of + window_days)`
  with `window_days` default 90 (`:695-700`) and looks up every name.
- The port: `EarningsCalendarSource.events(start, end)`
  (`src/sobres/data/options/base.py:166-174`). Implementations: the Massive
  adapter, `FakeEarningsSource` (`tests/data/options_fake.py:97`),
  `FixtureEarnings` (`src/sobres/data/options/fixture.py`), and the licensed
  CSV import (0018 A2). The conformance suite is
  `tests/data/options_conformance.py`.

## What the Massive endpoint supports

Source: https://massive.com/docs/rest/partners/benzinga/earnings.md (the
markdown view of the docs page; the HTML page hides modifier names behind a
"Show filter modifiers" control). Read 2026-09-29.

| Parameter | Notes |
|---|---|
| `date`, `date.any_of`, `date.gt`, `date.gte`, `date.lt`, `date.lte` | YYYY-MM-DD |
| `ticker`, `ticker.any_of`, `ticker.gt`, `ticker.gte`, `ticker.lt`, `ticker.lte` | `any_of` is "a comma separated list" |
| `importance` (+ modifiers), `last_updated` (+ modifiers), `date_status`, `fiscal_year`, `fiscal_period`, `eps_surprise_percent`, `revenue_surprise_percent` (+ modifiers) | not used |
| `limit` | "Defaults to '100' if not specified. The maximum allowed limit is '50000'." |
| `sort` | comma-separated columns with `.asc`/`.desc`; defaults to `last_updated.desc` |
| response `next_url` | "If present, this value can be used to fetch the next page." |

No documented cap on the length of `ticker.any_of`. Fifty five-character
tickers with commas is about 300 characters; the full query stays under 500,
far below the 2,048 that conservative proxies enforce. The chunk size is a
constant with a test so it can move if a live probe shows a limit.

The contracts endpoint is different:
https://massive.com/docs/rest/options/contracts/all-contracts.md says `limit`
"default is 10 and max is 1000". That is why `PAGE_LIMIT = 1000` stays for
contracts and only the earnings page size changes.

Plan: JJ's plan is paid (Options Advanced plus the Benzinga Earnings add-on,
0018 `credentials-and-integration.md`). The pricing page
(https://massive.com/pricing, read 2026-09-29) lists "5 API Calls / Minute" on
the free tier and "Unlimited API Calls" on paid tiers, so request count is
not the constraint; response size and the page cap are.

## Window arithmetic

- Entry offsets are T-15..T-5 sessions before the release
  (`ENTRY_MIN = 5`, `ENTRY_MAX = 15`, `core/options/pipeline.py:84-85`), and
  `scan_events` (`:656-674`) keeps only events whose next-session offset is in
  that band. A release more than 15 sessions out cannot enter next session.
- The furthest release that can still enter next session is the one whose
  offset is T-15: the sessions from the entry day up to, not including, the
  release day number 15 (`_offset_label`). Counted that way on the NYSE
  calendar for every `as_of` from 2025-01-01 to 2026-12-31 it is 21 calendar
  days out in an ordinary stretch and up to 27 (`as_of` 2025-12-24: entry on
  12-26, T-15 release on 01-21) around Juneteenth, July 4, Thanksgiving and
  Christmas. A 25-day default would miss the far edge of the band on 30 of
  those 730 days, so the default is 28: the worst case plus a day of slack.
  (An earlier draft of this note counted 15 sessions from one December window
  and got 24; that is not the maximum and it skips the release-day offset.)
  Today's 45 fetches releases that are then hidden.
- Peak-season volume: Benzinga's US calendar runs to roughly 1,500 to 2,500
  rows per 28-day window in the busiest stretch (mid-October to mid-November),
  revisions included. One page at 10,000. The exact count is a live number;
  the network test records it.
- History for a 23-name bank list from 2025-01-20: about 7 quarters × 23
  names × (1 to 3 versions) ≈ 160 to 500 rows. One request per 50-ticker
  chunk, one page.

## Behavior change ledger (for CHANGELOG and the 0018 pointer)

| What | Before | After | Where documented |
|---|---|---|---|
| `scan` forward horizon | 45 days, constant | 28 days, `--horizon-days` (8..60) or `--from/--to` | EC8, EC9 |
| `scan` history fetch | whole market, from `history_start` | admitted names only, via `ticker.any_of` | EC6 |
| `universe --window-days` | 90 | 28 | EC8 (default line) |
| Earnings page size | 1000 | 10,000 | EC2 |
| Page guard message | bare "more than 20 pages" | rows, pages, window, filter, three flags | EC5 |

## Open question for the live probe (not blocking)

Whether `ticker.any_of` returns the same set of versions (vintages) as an
unfiltered query for the same day. Nothing in the docs suggests otherwise, but
the replay depends on revisions (EO3), so the network test compares filtered
and unfiltered results for three names over one day before this change is
marked implemented.
