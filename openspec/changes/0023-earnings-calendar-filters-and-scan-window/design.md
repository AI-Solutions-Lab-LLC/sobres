# Design: earnings calendar fetches ask for what the scan needs

## The port

```python
class EarningsCalendarSource(Protocol):
    def events(
        self, start: date, end: date, *, tickers: Sequence[str] | None = None
    ) -> list[EarningsEventVersion]:
        """Every retained version of events with a release date in [start, end],
        for ``tickers`` only when given. A source that cannot filter server-side
        filters the result itself; the contract is the same either way."""
```

Keyword-only with a default, so `FakeEarningsSource`, `FixtureEarnings` and
the imported-CSV source keep working untouched, and the conformance suite gains
one test: filtering by tickers returns a subset of the unfiltered result with
every version of each event kept.

## The Massive adapter

```python
EARNINGS_PAGE_LIMIT = 10_000   # endpoint maximum is 50,000; 10k keeps a page under ~5 MB
TICKER_CHUNK = 50              # ~300 characters of query string; well under URL limits
MAX_PAGES = 20                 # unchanged; now a runaway guard, 200k rows at this page size

def events(self, start, end, *, tickers=None):
    base = {"date.gte": start.isoformat(), "date.lte": end.isoformat(),
            "limit": EARNINGS_PAGE_LIMIT, "sort": "date.asc"}
    chunks = [None] if tickers is None else _chunks(sorted(set(tickers)), TICKER_CHUNK)
    rows = []
    for chunk in chunks:
        params = base if chunk is None else {**base, "ticker.any_of": ",".join(chunk)}
        rows.extend(self._api.pages("/benzinga/v1/earnings", params,
                                    dataset="earnings calendar",
                                    entitlement_hint=self._hint,
                                    budget=self._budget,
                                    max_pages=MAX_PAGES,
                                    describe=lambda: _window_text(start, end, chunk)))
    ...version numbering unchanged...
```

`sort=date.asc` makes page boundaries stable across a run; the default sort is
`last_updated.desc`, which can shift between pages while Benzinga updates rows.
Version numbering still sorts by `(ticker, fiscal period, last_updated)` in
Python, so the request sort does not change the owned model.

Chunking is by ticker, not by date, so every version of an event lands in the
same chunk and the version counter is never split.

`PAGE_LIMIT = 1000` stays for `/v3/reference/options/contracts` (documented
max 1000) and for quotes (`limit=1`). Only the earnings constant changes.

## The guard

`pages()` gains `max_pages: int = MAX_PAGES` and `describe: Callable[[], str]`.
On the 21st `next_url` it raises:

```
massive-benzinga: earnings calendar stopped after 200,000 rows over 20 pages
  window 2025-01-20..2026-10-24, all tickers
  next: narrow with --horizon-days, --from/--to or --tickers; or raise SOBRES_OPTIONS_REQUEST_BUDGET
```

Rows and pages are counted, not guessed. The requests are already spent from
the run's `RequestBudget`, so the existing `options_request_budget` setting is
the user-tunable ceiling; no new setting.

## Two windows for scan

Today (`_run_scan` → `_load`):

```
events(history_start, as_of + 45)        # whole market, ~20 months → 20+ pages
filter tickers in Python
members(names)                           # yfinance per name
collect_event_inputs(...)
```

After:

```
forward  = events(as_of + 1, as_of + horizon, tickers=p.tickers)   # ≤ 1 page
names    = {v.security_id for v in forward}
members, missing = universe_source.members(names, as_of)           # paced (0022)
admitted = resolve_universe(members, cfg).included
history  = events(history_start, as_of, tickers=sorted(admitted))  # chunked, ~1 page per 50 names
versions = forward[admitted] + history
collect_event_inputs(...)                                          # unchanged
```

The forward fetch is small by construction: 28 calendar days of the whole US
calendar in peak season is on the order of 1,500 to 2,500 rows (one page at
10,000). The history fetch is bounded by the universe, which is bounded by
the cap band and sector list, so it is tens of names, not thousands.

`_load` keeps its signature for `backtest`/`sweep` callers but gains a
`forward: tuple[date, date] | None` argument; when `None` (the backtest path)
it behaves as today with a single fetch, because backtests read from stored
artifacts and manifests and do not hit this path live.

`universe` gets the same two-step for free: its `events(as_of, as_of + window_days)`
call is already the forward fetch.

## Parameters (registry, not handler code)

```python
class OptionsScanParams(Params):
    horizon_days: int | None = Field(default=None, ge=8, le=60,
        description="Calendar days past --as-of to look for releases. Default 28: "
                    "T-15 is 21 calendar days in an ordinary stretch and up to 27 around holidays. "
                    "Excludes --from/--to.")
    from_date: date | None = Field(default=None, alias="from",
        description="First release date to consider. Requires --to; excludes --horizon-days.")
    to_date: date | None = Field(default=None, alias="to", description="Last release date to consider.")

    @model_validator(mode="after")
    def _window(self):
        if (self.from_date is None) != (self.to_date is None):
            raise ValueError("--from and --to go together")
        if self.from_date is not None and self.horizon_days is not None:
            raise ValueError("--from/--to excludes --horizon-days")
        if self.from_date is not None and self.to_date < self.from_date:
            raise ValueError("--to must not be before --from")
        return self

    def window(self, as_of: date) -> tuple[date, date, str]:
        """(first, last, how) where how is 'horizon' or 'explicit'."""
```

`DEFAULT_SCAN_HORIZON_DAYS = 28` lives next to `ENTRY_MIN`/`ENTRY_MAX` in
`core/options/pipeline.py`, so the number and its reason (the furthest T-15 release is 21 to
27 calendar days out, plus a day of slack) sit with the entry rule it derives from.
The CLI constant `SCAN_HORIZON_DAYS = 45` is deleted.

The API route and the UI form derive from the same declaration; the parity
test covers them. `--from/--to` reuse the aliases `options calendar` already
uses, so the two commands read the same way.

When `--from/--to` reaches further than `as_of + 60` or ends before
`as_of + 8`, the handler logs one WARNING: rows outside T-15..T-5 will be
filtered out by the entry rule. Not an error: the user asked for it.

## Output

Header lines added to `OptionsScanTable.header_lines()`:

```
scan window: 2026-09-30 to 2026-10-27 (--horizon-days 28)
history: from 2025-01-20 for 6 admitted names (2 requests)
```

Saved run parameters gain `scan_from`, `scan_to`, `scan_window_how`,
`history_from`, `history_names`. `--format json` carries the same fields under
`parameters`.

## Tests

- **Recorded fixture** `tests/fixtures/massive/benzinga_earnings_pages.json`:
  three pages linked by `next_url`, 2 tickers × 2 versions each, plus rows for
  a ticker the filter should drop. Recorded through the existing fixture
  recorder (`tests/data/test_fixture_recording.py` pattern), with the API key
  scrubbed.
- `tests/data/test_massive.py`: `pages()` follows all three `next_url`s and
  returns every row; the request for `--tickers` carries
  `ticker.any_of=BAC,C,JPM` and `limit=10000` (asserted on the transport fake's
  recorded requests); 51 tickers make two requests of 50 and 1; the guard's
  message contains the row count, page count, window and the three flags.
- `tests/data/options_conformance.py`: `events(..., tickers=[...])` returns
  a subset with all versions kept, on the fake, the fixture and the Massive
  transport fake.
- `tests/cli/test_options_parameters.py`: `--horizon-days 7` and `61` are
  usage errors naming the range; `--from` without `--to`, and `--from/--to`
  with `--horizon-days`, are usage errors from the validator; the parity test
  sees the three new parameters.
- `tests/cli/test_options.py`: scan on the synthetic world makes exactly two
  `events()` calls with the expected windows and ticker lists; the header
  prints both windows; the saved run carries them; the wide `--from/--to`
  warning fires once.
- `tests/network/test_options_services.py`: `scan --tickers <23 banks>`
  completes live; filtered and unfiltered responses agree for three names
  over one day (the vintage question in the proposal's risks).
- `tests/architecture`: unchanged rules still pass (no network in `core/`,
  vendor types stay in `massive.py`).

## Rejected

- **Only raising `PAGE_LIMIT`.** 50,000 rows a page turns the same 20-page cap
  into a million rows and a 25 MB response, and the whole-market history
  fetch is still the wrong question. The filter and the two-window fetch are
  the fix; the page size is a multiplier on top.
- **Caching calendar pages by month** (the issue comment's option for the
  no-`--tickers` case). Once history is fetched per admitted name, the
  no-tickers scan is a forward fetch plus a filtered history fetch, each a few
  requests. A month cache adds artifact bookkeeping to save requests a paid
  plan does not meter. Revisit if scans become a many-times-a-day habit.
- **A row budget separate from `RequestBudget`.** Pages are requests; the
  existing budget already bounds them. A second counter with its own setting
  is one more knob for the same thing.
- **Filtering by `importance` or `date_status=confirmed` at the API.** Would
  cut rows further but changes what the study sees (projected dates are part
  of the revision history the replay depends on, EO3). Not touched.
- **Keeping 45 days as the default horizon.** Nothing past T-15 (21 to 27
  calendar days) can enter; the extra three weeks were rows to fetch, score
  and then hide.
