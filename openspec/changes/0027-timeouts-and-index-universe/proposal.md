---
change: 0027-timeouts-and-index-universe
depends_on: [0022-provider-rate-limit-and-pacing, 0023-earnings-calendar-filters-and-scan-window, 0026-us-listed-universe]
status: implemented
---

# Timeouts are retried, one name's failure does not end a run, and the universe starts from an index

Issues: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/171 (timeouts),
https://github.com/AI-Solutions-Lab-LLC/sobres/issues/173 (index filter and fundamentals cache).
Follow-up, not in this change: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/174
(Massive as the fundamentals source).
Related: [0022](../0022-provider-rate-limit-and-pacing/) (the retry policy),
[0023](../0023-earnings-calendar-filters-and-scan-window/) (the `ticker.any_of` filter),
[0026](../0026-us-listed-universe/) (the listing gate).

## Outcome

- A timeout from yfinance (curl error 28, curl_cffi `Timeout`, requests `Timeout`) or from
  Massive (httpx `ReadTimeout`/`ConnectTimeout`) is retried under the same `RetryPolicy` as a
  429. The yfinance history read carries a 30 s timeout.
- `options scan`, `backtest`, `sweep`, `score` and `universe` skip a name whose provider reads
  fail after the retries and report it (`skipped: NVDA (rate_limited)`). The run exits 4 only
  when every name failed.
- `--index nasdaq100|sp500|all` on every universe-resolving options command, default
  `nasdaq100`. The index is applied before any per-name Yahoo lookup and is sent to the
  earnings calendar as its ticker filter, so a default run touches about 100 names instead of
  every name on the calendar. Constituents are a dated file in the package.
- Yahoo fundamentals (`.info`) are cached in the local store for 7 days.
- When Yahoo retries run out, the message says what happened and what to do: wait 15 to 60
  minutes, narrow with `--index` or `--tickers`.

## Why

Two `options scan` runs on 2.2.1 failed after about 5 minutes each with no output
(#171): `massive: could not reach Massive (ReadTimeout)` and `yfinance: Timeout: ... curl:
(28) Operation timed out after 299093 milliseconds`. Neither logged a `provider.retry`: the
0022 classifiers only named 429/5xx, so a timeout failed on its first attempt, and one name's
failure ended the scan.

The universe also asks Yahoo about every name on the Benzinga calendar for the window
(several hundred in peak season) to keep a few dozen. The owner trades tech and asked for
the research to stay on the Nasdaq-100 (2026-10-03).

On the "is my IP blocked?" question: a check from the owner's Mac on 2026-10-03 got HTTP 200
from `query1/query2.finance.yahoo.com/v8/finance/chart/AAPL` with a browser User-Agent and
429 only with curl's default User-Agent. The 429 quoted in #171 came from a bare `curl`,
which Yahoo refuses on its own; yfinance impersonates a browser through curl_cffi. So this
change does not assume or report an IP block. It treats timeouts and 429s as throttling of
requests, retries them, and lowers the number of requests.

## What changes

1. `classify_http` and `classify_yfinance` return `Throttled("timeout (<ExceptionName>)")`
   for a timeout anywhere in the exception's `__cause__` chain. `classify_yfinance` matches
   429 only with a status around it (`HTTP Error 429`, `status code 429`, `429 Client
   Error`) or the text `Too Many Requests`.
2. `LiveYahooSource.history` passes `timeout=30`. yfinance 1.7 already bounds `.info` at
   30 s (`YfData.get(timeout=30)`) and exposes no argument for it.
3. `RateLimitedError` from yfinance reads `Yahoo throttled or stalled the request for X:
   <reason> after 5 attempts, waited 15s` with a hint naming the wait, `--index`, `--tickers`
   and the cache.
4. `collect_event_inputs` catches `ProviderError` per name, records the name in
   `Collected.failed` and its events in `skipped` as `rate_limited` or `provider_error`, and
   re-raises the last error only when no event was collected.
5. `FundamentalsUniverseSource` catches any `ProviderError` per name (`refused` for rate
   limits and timeouts, `failed` for the rest). `options universe` shows `provider_error` rows
   and counts them in `coverage`.
6. `src/sobres/data/index_constituents.json` (Nasdaq-100: 101 tickers, S&P 500: 503, as of
   2026-10-03, from Wikipedia's constituent tables at named revisions) and
   `sobres.data.indexes`. `scripts/refresh_index_constituents.py` rewrites the file.
7. `SectorParams.index`, default `nasdaq100`. `_load` and `options universe` send the
   members as `tickers=` to the earnings source and filter the result again. `--tickers`
   bypasses the index.
8. `ObservationCache.get_document` / `put_document` keep a document per
   `(provider, dataset, symbol)` in `series_meta` with a TTL; `YFinanceProvider` caches
   fundamentals there for 7 days (`--refresh` reads through; `cache clear` removes them).

## Non-goals

- Proxy rotation, user-agent cycling or anything else meant to get around Yahoo's limits.
- Reading fundamentals from Massive (#174). It needs a SIC to GICS sector mapping and a MIC
  venue vocabulary, and 0026 rejected per-name Massive reference reads on budget grounds.
- Point-in-time index membership. The file is today's list; a backtest over past windows
  misses names that left the index, and the output says so.
- A runtime constituents provider or scraper.

## Risks

- The default narrows every run to the Nasdaq-100. A user who scanned outside it passes
  `--index sp500` or `--index all`, and the parameters line shows which index was used.
- The constituents file ages. Its date prints with every run; the refresh is one script.
- Retrying timeouts makes a stalled run slower to fail (five attempts of up to 30 s plus
  15 s of waits per name) but a stall on one name no longer costs the whole run.
