---
change: 0022-provider-rate-limit-and-pacing
depends_on: [0001-foundation-data-and-cli, 0018-pre-earnings-options-poc, 0020-keys-and-clean-uninstall]
status: proposed
---

# One retry and pacing policy for every data provider

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/160
Sibling: [0023-earnings-calendar-filters-and-scan-window](../0023-earnings-calendar-filters-and-scan-window/proposal.md)
(issue #161). Planning PR: not opened yet; this change is reviewed locally first.

## Outcome

`sobres options universe`, `sobres options iv JPM` and any other command that
reads Yahoo Finance survive a burst of HTTP 429 responses instead of dying on
the first one. A loop over 200 tickers is paced so it does not trip the limit
in the first place, a throttled call waits (1 s, 2 s, 4 s, 8 s, 16 s, each with
random jitter, capped at 60 s, never less than a `Retry-After` header says) and
retries up to five times, and every wait is one WARNING line on stderr naming
the provider, the attempt and the delay. When the provider still refuses after
the last attempt, the command exits 4 with a hint that says how long was
already spent waiting and what to try (`--refresh` later, fewer tickers). A
ticker that was refused is not asked for again in the same run.

The same policy sits behind the Massive client (which today retries a 429
twice with its own arithmetic) and is available to FRED, ECB, Ken French and
World Bank with one line each, so the next provider gets the behavior by wiring
it in rather than rewriting it.

```bash
$ sobres options universe --tickers JPM,BAC,C
WARNING yfinance rate limited; attempt 1/5, waiting 1.4s (Retry-After absent)
WARNING yfinance rate limited; attempt 2/5, waiting 2.7s (Retry-After absent)
ticker  sector      market_cap_b  status    reason  cap_as_of  sector_as_of
JPM     Financials  612.4         excluded  cap_max today      today
BAC     Financials  318.9         excluded  cap_max today      today
C       Financials  141.2         included          today      today
```

## Why

On 2026-09-29, resolving sector and market cap for the Q3 bank names hit
`YFRateLimitError: Too Many Requests` after a few hundred `yf.Ticker(t).info`
calls, and once Yahoo had blocked the client even a single-ticker `iv` call
failed. `LiveYahooSource.history()` and `.fundamentals()` call the vendor with
no retry, no pacing and no memory of a refusal
(`src/sobres/data/yfinance_provider.py:89` and `:129`). The Massive client has
retry logic of its own (`MAX_RETRIES = 2`, `2**attempt` seconds, cap 30 s,
honors `Retry-After`; `src/sobres/data/options/massive.py:62-64, :148-151,
:218-224`), which is too few attempts for a sustained throttle and is not
shared. FRED, ECB, Ken French and the PPP provider each raise on a non-200
with a "retry later" hint and never retry.

The options research (0018) is the first workload that loops over hundreds of
names per run. Without pacing, the universe command cannot finish during
earnings season, which is exactly when it is needed.

## What changes

1. **A shared helper** `sobres.data.ratelimit` (in `data/`, never `core/`):
   a `RetryPolicy` (base 1 s, factor 2, cap 60 s, five attempts, full jitter),
   a `Pacer` (token bucket: minimum interval between calls, one per provider
   name), and `call_with_retry()` which runs a callable under both, with
   injectable `sleep`, `clock` and `random` so no test waits for real. Retry
   is decided by a small classifier the adapter supplies (HTTP status and
   `Retry-After` for httpx providers; exception type for yfinance), so no
   vendor type leaks out of its adapter.
2. **yfinance** `history` and `fundamentals` run through the helper.
   `YFRateLimitError` (and the generic 429 text older yfinance versions raise)
   is retryable; a symbol that is still refused after the last attempt is
   recorded in a per-run negative set and reported as `rate_limited` rather
   than asked for again.
3. **Massive** `_MassiveClient.get()` drops `_retry_wait` and `MAX_RETRIES`
   for the shared policy. Each attempt is still one request against the
   `RequestBudget`; the `ProviderError` on final failure keeps exit 4 and now
   names the total wait.
4. **FRED, ECB, Ken French, World Bank/PPP**: 429 and 5xx go through the
   helper. Each adapter is one wrapped call; anything that stays unwrapped
   gets a one-line reason in the PR.
5. **Settings**, declared in `settings.py` with the derived doctor line:
   `provider_retry_attempts` (int, default 5) and `yfinance_min_interval_ms`
   (int, default 500). Massive pacing defaults to 0 (its paid plans are not
   request-limited; the 429 retry covers the rest).
6. **Universe degrades per name.** `options universe` marks a name the
   provider refused as `unavailable` with reason `rate_limited`, counts it in
   coverage, and adds a header note. The command exits 4 only when every name
   was refused. `options scan` and `iv`, where one name is the whole answer,
   exit 4 as today.
7. **Logging.** Every wait: `WARNING provider.retry provider=yfinance
   attempt=2/5 wait_s=2.7 reason=429`. Every pacing delay above 250 ms is one
   WARNING per run (not per call) saying the run is paced and at what rate.

## Non-goals

- A persistent fundamentals cache (market cap and sector by ticker and day).
  That is what would make a second `universe` run free, but it is a new
  repository behind the storage port with a migration and a conformance suite
  entry, and it deserves its own issue. The per-run negative set is in scope;
  cross-run memory is not.
- Replacing yfinance `.info` with a bulk screener or with Massive's ticker
  overview for market cap. Noted in `design.md` as the option that changes the
  arithmetic; not decided here.
- Concurrency. Calls stay sequential; the pacer is per process.
- Circuit breaking across commands (remembering a block between runs).

## Risks

- **Yahoo's limits are undocumented.** The 500 ms default is a starting point
  from field experience, not a vendor number. It is a setting so the user can
  slow down. `research.md` records what is known.
- **Older yfinance builds** (`pyproject.toml` allows `>=0.2.40`) predate
  `YFRateLimitError`. The classifier falls back to matching the exception
  text, and the network test pins what the installed version raises.
- **Longer runs.** Five attempts at the capped schedule can wait up to about
  90 s per call before giving up. Every wait is logged, and the setting can
  lower attempts. A run that is being throttled is slower on purpose; the
  alternative is failing.
- **Behavior change in the Massive client.** More attempts than before, and
  each spends budget. Existing Massive tests must pass unchanged; a new test
  pins the five-attempt schedule.
