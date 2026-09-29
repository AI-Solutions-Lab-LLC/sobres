# Design: one retry and pacing policy for every data provider

## Where it lives

`src/sobres/data/ratelimit.py`. It is I/O-adjacent (it sleeps and reads a
clock), so it belongs in `data/`, not `core/`. `tests/architecture/test_layering.py`
already forbids `core/` from importing it by the existing no-I/O rule; the new
module imports nothing from a vendor.

## The pieces

```python
@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 5          # total tries, including the first
    base_s: float = 1.0
    factor: float = 2.0
    cap_s: float = 60.0
    jitter: Literal["full", "none"] = "full"

    def delay(self, attempt: int, *, retry_after: float | None, rng: Random) -> float:
        """attempt is 1-based (the wait *after* the first failure is attempt 1)."""
        computed = min(self.cap_s, self.base_s * self.factor ** (attempt - 1))
        if self.jitter == "full":
            computed = rng.uniform(0.0, computed)
        if retry_after is not None:
            return max(retry_after, computed) if retry_after <= self.cap_s else retry_after
        return computed


@dataclass
class Pacer:
    """Minimum interval between calls for one provider. Not thread-safe; one per process."""
    min_interval_s: float
    clock: Callable[[], float] = time.monotonic
    sleep: Sleep = time.sleep
    _last: float | None = None

    def wait(self) -> float:
        """Sleep until the interval has passed; return the seconds slept."""


@dataclass(frozen=True)
class Throttled:
    """What a classifier returns when a failure should be retried."""
    reason: str                  # "429", "503", "YFRateLimitError"
    retry_after_s: float | None  # from the header when the server sent one


Classifier = Callable[[BaseException | httpx.Response], Throttled | None]


def call_with_retry(
    fn: Callable[[], T],
    *,
    provider: str,
    policy: RetryPolicy,
    classify: Classifier,
    pacer: Pacer | None = None,
    sleep: Sleep = time.sleep,
    rng: Random | None = None,
    on_attempt: Callable[[int], None] | None = None,   # the Massive budget hook
) -> T:
    """Run fn; on a Throttled result wait per policy and try again; after the
    last attempt raise RetryExhausted(provider, attempts, waited_s, last)."""
```

`call_with_retry` handles two shapes because the providers come in two shapes:

- **httpx providers** (Massive, FRED, ECB, Ken French, World Bank) return a
  `Response`. Their classifier looks at `status_code` (429, 500, 502, 503,
  504) and parses `Retry-After` (seconds, or an HTTP date). `fn` returns the
  response; the helper passes it to `classify`; a `Throttled` means wait and
  call `fn` again; `None` means return the response to the caller, which then
  does its own status translation exactly as today.
- **yfinance** raises. Its classifier receives the exception: `YFRateLimitError`
  when `yfinance.exceptions` has it, else an exception whose text contains
  `Too Many Requests` or `429`. Anything else re-raises untouched, so a bad
  symbol still fails fast.

`RetryExhausted` is an internal type; each adapter turns it into its own
`ProviderError` so the message keeps the provider's vocabulary and the hint is
specific (`--refresh later`, `fewer tickers`, `lower options_request_budget`).
Exit code stays 4 through the existing `ProviderError` mapping.

Jitter: the "full jitter" form (`uniform(0, computed)`), after the AWS
Architecture Blog's comparison of backoff variants, because parallel runs of
the same command on one machine should not retry in lockstep. The unit test
asserts the delay is within `[0, min(cap, base * factor**(n-1))]` and that the
deterministic (`jitter="none"`) schedule is 1, 2, 4, 8, 16, capped at 60.

`Retry-After` wins in both directions: never wait less than it says. When the
header exceeds the cap the header still wins (the server was explicit).

## Pacing

One `Pacer` per provider name, held on the provider instance (created in
`build_*` factories or the `Context` accessors, so a command's loop shares
one). Sleep before each vendor call, not after: the first call of a run never
waits. The pacer is not a rate limiter in the strict sense (no burst
allowance); a minimum interval is enough here because calls are sequential.

Defaults:

| Provider | `min_interval_ms` | Reason |
|---|---|---|
| yfinance | 500 | Unofficial API. Field reports and the yfinance issue tracker put sustained `.info` loops at a few hundred calls before a 429; 2 calls/s is the slowest rate that keeps a 100-name universe under a minute. Tunable. |
| massive | 0 | Paid plans are not request-limited per the pricing page; the free tier is 5 requests/minute and the 429 retry handles it. Tunable through the same setting family if needed later. |
| fred, ecb, kenfrench, worldbank | 0 | Low call counts per run. Retry only. |

## Negative set inside a run

`YFinanceProvider` keeps `self._refused: set[str]`. When `call_with_retry`
gives up for a symbol, the symbol goes in the set and the provider raises. The
next `get_fundamentals(symbol)` in the same process returns `None` immediately
and logs nothing new. `FundamentalsUniverseSource.members()` catches the
provider error per ticker, files the name under `missing` with reason
`rate_limited` (a new second return value, or a `dict[str, str]` of reasons
alongside `missing`), and continues. The `universe` handler already renders a
`no_cap_or_sector` row for missing names; it gains `rate_limited` and a header
note (`3 names not resolved: rate limited by yfinance after 5 attempts`).

The set is per provider instance, so it never outlives a command.

## Massive

`_MassiveClient.get()` becomes:

```python
response = call_with_retry(
    lambda: self._http.get(url, params=..., headers=...),
    provider=self._provider,
    policy=self._policy,
    classify=classify_http,
    sleep=self._sleep,
    on_attempt=lambda n: budget.spend(1),
)
return self._decode(response, dataset, entitlement_hint)
```

`_retry_wait`, `MAX_RETRIES` and `MAX_RETRY_WAIT_S` go away. The budget check
before each attempt (`budget.can_spend`) moves into `on_attempt`, which raises
`_BudgetExhaustedError` exactly where it did. `_decode`'s 429 branch (final
failure) reports attempts and total wait.

## Settings and doctor

```python
PROVIDER_RETRY_ATTEMPTS = declare(Setting(
    key="provider_retry_attempts", advanced=True,
    env="SOBRES_PROVIDER_RETRY_ATTEMPTS",
    description="Tries per provider request before giving up on a rate limit or outage. Default 5.",
    type="int", default=5))

YFINANCE_MIN_INTERVAL_MS = declare(Setting(
    key="yfinance_min_interval_ms", advanced=True,
    env="SOBRES_YFINANCE_MIN_INTERVAL_MS",
    description="Minimum gap between Yahoo Finance calls, in milliseconds. Default 500. Raise it if you see 429s.",
    type="int", default=500))
```

Both get the derived `setting:<key>` doctor line for free. A dedicated
`retry-policy` check validates ranges (`attempts` in 1..10, interval in
0..10000) and prints the effective schedule (`1s, 2s, 4s, 8s, 16s`) so a user
can see what a throttled run will do before running it.

## Logging

Emitted in `data/` adapters (never `core/`), through `sobres.observability`:

- `provider.retry` at WARNING per wait: `provider`, `attempt`, `attempts`,
  `wait_s`, `reason`, `retry_after_s`.
- `provider.paced` at WARNING once per provider per run, on the first pacing
  sleep longer than 250 ms: `provider`, `min_interval_ms`.
- `provider.refused` at WARNING once per symbol when it enters the negative set.

Logs go to stderr; `--format json` stays a single document.

## Tests (no real sleeping)

- `tests/data/test_ratelimit.py`: schedule, cap, jitter bounds, `Retry-After`
  precedence (seconds and HTTP-date forms), give-up after N with the waited
  total, pacer never lets 50 calls exceed the configured rate against a fake
  clock, `on_attempt` fires per try.
- `tests/data/test_yfinance.py`: a fake source raising `YFRateLimitError`
  twice then returning data; two `provider.retry` records; a symbol refused
  five times is in the negative set and is not called again.
- `tests/data/test_massive.py` plus the transport fake: 429, 429, 200 succeeds
  with two waits and three budget units; 429 five times raises `ProviderError`
  naming attempts and wait; existing tests unchanged.
- `tests/cli/test_options.py`: `universe` renders a `rate_limited` row and
  exits 0 when at least one name resolved; exits 4 when none did.
- `tests/cli/test_doctor.py`: the `retry-policy` line prints the schedule.
- `tests/network/test_live_providers.py`: `options universe --tickers JPM,BAC,C`
  against real yfinance completes without a manual retry (marked, not in CI).
- `tests/architecture`: no `time.sleep` call outside `data/ratelimit.py` and the
  two adapters that already inject `sleep` (a new literal rule, same shape as
  the periods-per-year rule).

## Rejected

- **`tenacity` or `backoff`.** Both are fine libraries, but the policy here is
  forty lines, must accept an injected clock and sleep, must route each attempt
  through the Massive budget, and must not add a runtime dependency to the
  base wheel (the smoke test installs no extras).
- **yfinance's own retry/session tricks** (custom `requests` session with
  `urllib3.Retry`). yfinance 0.2.5x manages its own session and `curl_cffi`;
  wrapping the call from outside is the only approach that survives vendor
  upgrades and keeps the vendor type inside `LiveYahooSource`.
- **A global rate limiter shared across providers.** Limits are per vendor;
  one bucket would slow Massive to Yahoo's pace for nothing.
- **Retrying every exception.** A bad symbol, a parse error or a network
  refusal is not a throttle. Only what the classifier names is retried.
- **Persisting the negative set** (a cooldown across runs). Useful, but it is
  a cache with a TTL and belongs with the fundamentals cache in its own issue.
