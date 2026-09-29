# Research: provider rate limits (read 2026-09-29)

What was checked before writing the proposal, with where it came from. Code
references are against `main` at `3c63357` (release 2.1.0).

## The failure

- `sobres options universe` with no `--tickers` fetches every earnings event in
  the next 90 days (`window_days` default, `src/sobres/cli/commands/options.py:695`),
  then calls `FundamentalsUniverseSource.members()`, which does one
  `yf.Ticker(t).info` per name (`src/sobres/data/universe.py:59-60` →
  `src/sobres/data/yfinance_provider.py:139`). In the second half of an
  earnings season that is well over a thousand names, sequential, unpaced.
- `LiveYahooSource.history()` (`yfinance_provider.py:89`) and
  `.fundamentals()` (`:129`) wrap the vendor call in a bare
  `except Exception` and raise `ProviderError` once. No retry, no pacing, no
  memory of a refusal.
- The Massive client (`src/sobres/data/options/massive.py`) retries a 429 with
  `MAX_RETRIES = 2` extra attempts, `2 ** attempt` seconds, cap
  `MAX_RETRY_WAIT_S = 30`, and honors `Retry-After` when it parses as a float
  (`:62-64`, `:148-151`, `:218-224`). It already takes an injected `sleep`
  (`:108`), which is the pattern the shared helper generalizes.
- FRED (`fred_provider.py:70-74`), ECB (`ecb_provider.py:63-67`), Ken French
  and the World Bank PPP provider raise `ProviderError` with "retry later" on
  any non-200 and never retry.
- `RequestBudget` (`src/sobres/data/options/base.py:129-144`) is a plain
  counter with `can_spend` / `spend`; the Massive client spends one unit per
  attempt, retries included (`massive.py:129-135`). The helper keeps that
  contract through an `on_attempt` hook.
- Exit codes: `ProviderError` maps to exit 4 (`src/sobres/core/errors.py`,
  `tests/test_errors.py`).

## yfinance

- Installed here: `yfinance 1.7.0`. `yfinance.exceptions.YFRateLimitError`
  exists and subclasses `YFException` → `Exception`. `pyproject.toml` allows
  `yfinance>=0.2.40`; the class was added in the 0.2.5x line (2025), so the
  classifier also matches the exception text (`Too Many Requests`, `429`) for
  older builds. Source: `python -c "from yfinance.exceptions import YFRateLimitError"`
  on this machine, and the yfinance changelog on GitHub
  (https://github.com/ranaroussi/yfinance/releases).
- Yahoo publishes no rate limit for the endpoints yfinance scrapes. The
  yfinance issue tracker has recurring reports of `Too Many Requests` after
  bursts of `.info` calls, and the maintainers' advice is to slow down and to
  avoid `.info` in loops (https://github.com/ranaroussi/yfinance/issues, search
  "YFRateLimitError"). That is why the 500 ms default is labelled a starting
  point, not a vendor number, and is a setting.
- `.info` is the expensive call: it hits the quoteSummary endpoint with many
  modules. `.history()` is lighter. The universe loop uses `.info`.

## Massive

- Pricing page (https://massive.com/pricing, read 2026-09-29): the free tier
  is 5 API calls per minute; paid Stocks/Options plans list "unlimited API
  calls". JJ's plan is paid (Options Advanced plus the Benzinga Earnings
  add-on, per 0018 `credentials-and-integration.md`), so pacing defaults to 0
  for Massive and the 429 retry is the safety net.
- Massive returns `Retry-After` on 429 in the observed cases (the existing
  `_retry_wait` was written against it). The helper parses both the
  delta-seconds and HTTP-date forms per RFC 9110 §10.2.3
  (https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3).

## Backoff shape

- "Exponential Backoff And Jitter", AWS Architecture Blog (Marc Brooker, 2015,
  https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/):
  full jitter (`sleep = random(0, min(cap, base * 2**attempt))`) gives the
  fewest total calls and the least contention among the variants compared.
  Chosen here for that reason; the deterministic form is kept behind
  `jitter="none"` so a test can pin the schedule.
- Five attempts at base 1 s, factor 2, cap 60 s: worst case before giving up
  is 1 + 2 + 4 + 8 = 15 s without jitter (the wait after the fifth failure
  does not happen). With a `Retry-After` of 60 s on every attempt it is 240 s.
  Both are logged as they happen.

## Arithmetic that shapes the defaults

| Case | Names | Calls | At 500 ms pacing | Notes |
|---|---|---|---|---|
| `universe --tickers` 23 banks | 23 | 23 `.info` | 11 s | The reported case. Pacing alone likely avoids the 429. |
| `universe`, 25-day window, mid-October | ~1,200 | 1,200 `.info` | 10 min | After 0023 narrows the window. Slow but finishes; a 429 burst adds retries on top. |
| `universe`, 90-day window today | ~3,000 | 3,000 `.info` | 25 min | Today's default. Not a workable default; 0023 changes it. |

The full-market universe stays slow with per-name `.info` no matter how it is
paced. The options that change the arithmetic are (a) a persistent fundamentals
cache so only new names are looked up, (b) yfinance's screener (`yf.screen`,
one call returns market cap and sector for up to 250 names) or (c) Massive's
ticker overview (`/v3/reference/tickers/{ticker}`: market cap, SIC not GICS,
paid plan unlimited). None is decided here; (a) is the natural next issue.

## Prior art in JJ's repos

`espin086/NewsWaveMetrics` `fetch_yfinance.py` and `espin086/GPT-Jobhunter`'s
request helpers have retry loops with fixed sleeps; neither has jitter, an
injectable clock, `Retry-After` handling or a budget hook, so nothing is lifted
verbatim. The shape of `call_with_retry` could be offered back to `jjutils`
once it has tests here.
