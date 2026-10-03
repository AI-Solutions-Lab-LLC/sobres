# provider-resilience. delta (0027)

## MODIFIED Requirements

### Requirement: Throttled provider calls are retried with bounded, jittered backoff

Every vendor adapter in `sobres.data` SHALL route its network calls through the shared retry
helper. A response or exception the adapter classifies as throttled (HTTP 429, HTTP 500,
502, 503 or 504, the yfinance rate-limit exception, or a timeout: httpx `TimeoutException`,
requests or curl_cffi `Timeout`, curl error 28, the builtin `TimeoutError`, found on the
exception or anywhere in its `__cause__` chain) SHALL be retried after a delay of
`min(cap, base * factor ** (attempt - 1))` seconds with full jitter. A 429 SHALL be recognized
in exception text only with a status around it, never as a bare substring. After the last
attempt the adapter SHALL raise `ProviderError` (exit code 4) naming the provider, the reason,
the attempts and the seconds waited, with a hint naming a next step.

#### Scenario: RT1 A timeout is retried like a throttle
- **WHEN** a call raises httpx `ReadTimeout` or `ConnectTimeout`, a curl_cffi `Timeout` whose text carries `curl: (28)`, or any of these wrapped in a `ProviderError` raised from it, on every attempt with jitter disabled
- **THEN** the waits SHALL be 1, 2, 4 and 8 seconds and `RetryExhausted` SHALL be raised after five attempts with a reason starting `timeout`
- **AND** a connection refusal, a `KeyError` or a `ValueError` SHALL NOT be classified

#### Scenario: RT2 A 429 inside an id is not a throttle
- **WHEN** yfinance's error text is `HTTP Error 429`, `429 Client Error: Too Many Requests`, `status code 429` or `Too Many Requests`
- **THEN** it SHALL be classified as a throttle
- **AND** text such as `request id a1b429c`, `request 4291` or `$429.10` SHALL NOT be

#### Scenario: RT3 Massive timeouts are retried like a 429
- **WHEN** the Massive transport times out twice and then answers
- **THEN** the read SHALL succeed after waits of 1 and 2 seconds with three requests spent from the budget
- **AND** five timeouts SHALL raise `ProviderError` naming `timeout (ReadTimeout)` and `5 attempts`

#### Scenario: RT4 A stalled Yahoo read fails fast
- **WHEN** the live yfinance source reads history
- **THEN** it SHALL pass a 30 second `timeout` to the vendor call

#### Scenario: RT5 Exhausted Yahoo retries say what to do
- **WHEN** every attempt at a Yahoo lookup times out
- **THEN** the error SHALL say Yahoo throttled or stalled the request, name the reason, `5 attempts` and the seconds waited
- **AND** the hint SHALL say to wait 15 to 60 minutes, and to narrow with `--index` or pass fewer tickers
- **AND** the message SHALL NOT claim the user's IP address is blocked

### Requirement: A refused symbol is not asked for again in the same run

When a provider still fails a name after the last attempt, or fails it with any other
provider error, the command SHALL skip that name, report it with reason `rate_limited`
(throttles and timeouts) or `provider_error` (anything else), and continue with the other
names. The run SHALL exit 4 only when every name failed. A configuration or entitlement error
SHALL still stop the run.

#### Scenario: RT6 A scan degrades per name
- **WHEN** `options scan` runs and every options read for one ticker fails after its retries
- **THEN** the scan SHALL finish with the other tickers' rows unchanged
- **AND** the result SHALL list that ticker under `skipped` with its reason, in the header and in a note
- **AND** the ticker SHALL NOT be asked for again for its other quarters

#### Scenario: RT7 A failure on every name still exits 4
- **WHEN** every name's reads fail, in the universe or in the event collection
- **THEN** the command SHALL raise the last provider error and exit 4

#### Scenario: RT8 The universe degrades on timeouts and provider errors per name
- **WHEN** `options universe --tickers JPM,BAC,GONE,C` runs and BAC times out on every attempt while GONE fails with HTTP 404
- **THEN** BAC SHALL be `unavailable` with reason `rate_limited` after five attempts, GONE `unavailable` with reason `provider_error` after one, and JPM and C SHALL resolve
- **AND** coverage SHALL count `rate_limited 1` and `provider_error 1`

## ADDED Requirements

### Requirement: Fundamentals are cached for a week

Yahoo fundamentals (market cap, sector, venue) SHALL be stored in the local cache with the
time they were read and SHALL be served from it for 7 days. A symbol for which the vendor has
no fundamentals SHALL be cached as such. `--refresh` SHALL read through the cache, and
`sobres cache clear` SHALL remove the entries.

#### Scenario: FC1 Fundamentals are read from Yahoo at most once a week
- **WHEN** two runs look up NVDA against the same store within 7 days
- **THEN** Yahoo SHALL be asked once and both runs SHALL return the same fundamentals
- **AND** after 7 days, after `--refresh`, or after clearing the cache, Yahoo SHALL be asked again
