# provider-resilience. delta (0022)

## ADDED Requirements

### Requirement: Throttled provider calls are retried with bounded, jittered backoff

Every vendor adapter in `sobres.data` SHALL route its network calls through the
shared retry helper. A response the adapter classifies as throttled (HTTP 429,
HTTP 500, 502, 503 or 504, or the yfinance rate-limit exception) SHALL be
retried after a delay of `min(cap, base * factor ** (attempt - 1))` seconds
with full jitter, where the defaults are base 1 s, factor 2, cap 60 s and five
attempts in total. When the server sends `Retry-After`, the wait SHALL be at
least that long. Any failure the adapter does not classify as throttled SHALL
not be retried. After the last attempt the adapter SHALL raise `ProviderError`
(exit code 4) whose message names the provider, the attempts made and the total
seconds waited, and whose hint names a next step.

#### Scenario: PR1 Backoff schedule and cap
- **WHEN** a provider is throttled on five consecutive attempts with jitter disabled and no `Retry-After`
- **THEN** the waits SHALL be 1, 2, 4 and 8 seconds before attempts two to five, and the sixth wait SHALL NOT happen
- **AND** with a cap of 5 s the third and fourth waits SHALL be 4 and 5 seconds

#### Scenario: PR2 Jitter stays inside bounds
- **WHEN** full jitter is enabled and the computed delay for an attempt is D
- **THEN** every wait SHALL be in `[0, D]` and two runs with different random seeds SHALL NOT produce the same sequence

#### Scenario: PR3 Retry-After is never undercut
- **WHEN** the throttled response carries `Retry-After: 7` (seconds) or an HTTP-date seven seconds ahead of the injected clock
- **THEN** the wait SHALL be at least 7 seconds even if the computed delay is smaller
- **AND** a `Retry-After` longer than the cap SHALL still be honored

#### Scenario: PR4 Giving up keeps exit code 4 and says what was spent
- **WHEN** a provider is throttled on every one of the configured attempts
- **THEN** the adapter SHALL raise `ProviderError`, the command SHALL exit 4, and the message SHALL contain the provider name, `5 attempts` and the total seconds waited
- **AND** the hint SHALL name the setting or flag that changes the outcome (`--refresh` later, fewer tickers, or `options_request_budget`)

#### Scenario: PR5 Only throttles are retried
- **WHEN** yfinance raises for an unknown symbol, or FRED returns HTTP 400 for a bad series id
- **THEN** the call SHALL fail on the first attempt with the same error it raises today

### Requirement: Calls to a provider are paced

Each provider instance SHALL own one pacer with a minimum interval between
calls, configured per provider (`yfinance_min_interval_ms`, default 500;
Massive, FRED, ECB, Ken French and World Bank default 0). The first call of a
run SHALL not wait. The pacer SHALL use an injectable clock and sleep so tests
run without real waiting.

#### Scenario: PR6 A loop of fifty calls never exceeds the rate
- **WHEN** fifty fundamentals lookups run through one yfinance provider with a 500 ms interval against a fake clock
- **THEN** no two vendor calls SHALL be closer than 500 ms on that clock, the first call SHALL wait 0 ms, and the total simulated wait SHALL be at most 24.5 s

#### Scenario: PR7 The pacer is shared across a command's loop
- **WHEN** `sobres options universe --tickers A,B,C` resolves three names
- **THEN** all three lookups SHALL go through the same pacer instance, so the interval applies between them

### Requirement: Every wait is visible and counted

Each retry wait SHALL emit one WARNING log record on stderr with the provider,
the attempt number out of the total, the delay in seconds and the reason
(status code or exception name). The first pacing sleep longer than 250 ms in a
run SHALL emit one WARNING naming the provider and interval. For the Massive
client, every attempt, retries included, SHALL be spent from the run's
`RequestBudget`.

#### Scenario: PR8 Two throttles then success are two logged waits
- **WHEN** a fake yfinance source raises `YFRateLimitError` twice and then returns data
- **THEN** the provider SHALL return the data, and exactly two `provider.retry` WARNING records SHALL have been logged with attempts `1/5` and `2/5`
- **AND** stdout SHALL carry only the result, so `--format json` stays one document

#### Scenario: PR9 Massive retries spend the budget
- **WHEN** the Massive transport answers 429, 429, 200 for one read under a budget of three
- **THEN** the read SHALL succeed and the budget SHALL show three requests spent
- **AND** under a budget of two the read SHALL stop at a checkpoint before the third attempt, as an exhausted budget does today

### Requirement: A refused symbol is not asked for again in the same run

When yfinance still refuses a symbol after the last attempt, the provider SHALL
record the symbol for the rest of the process and return "unavailable" for it
immediately on any later lookup. `sobres options universe` SHALL report such a
name as `unavailable` with reason `rate_limited`, count it in coverage, add a
header note naming how many names were refused, and exit 0 when at least one
name resolved. It SHALL exit 4 when every name was refused.

#### Scenario: PR10 Universe degrades per name
- **WHEN** `options universe --tickers JPM,BAC,C` runs and the source refuses `BAC` on every attempt but answers the others
- **THEN** the table SHALL have a `BAC` row with status `unavailable` and reason `rate_limited`, coverage SHALL count `rate_limited 1`, the header SHALL say one name was refused, and the exit code SHALL be 0
- **AND** `BAC` SHALL have been requested exactly the configured number of attempts and never again in that run

#### Scenario: PR11 Universe with nothing resolved exits 4
- **WHEN** every requested name is refused
- **THEN** the command SHALL exit 4 with the provider error from the last name and a hint to retry later or pass fewer tickers

### Requirement: Retry settings are declared once and checked by doctor

`provider_retry_attempts` and `yfinance_min_interval_ms` SHALL be declared in
`settings.py` as advanced integer settings with environment variables
`SOBRES_PROVIDER_RETRY_ATTEMPTS` and `SOBRES_YFINANCE_MIN_INTERVAL_MS`.
`sobres doctor` SHALL carry a `retry-policy` line that validates the ranges
(attempts 1 to 10, interval 0 to 10000 ms) and prints the effective backoff
schedule.

#### Scenario: PR12 Doctor prints the schedule
- **WHEN** `sobres doctor` runs with default settings
- **THEN** the `retry-policy` line SHALL pass and read `5 attempts, waits 1s, 2s, 4s, 8s (cap 60s); yfinance paced at 500 ms`
- **AND** with `SOBRES_PROVIDER_RETRY_ATTEMPTS=0` the line SHALL fail and name the valid range

### Requirement: No test sleeps for real

The helper, the pacer and every adapter SHALL accept injected `sleep` and
`clock` callables. The offline test suite SHALL NOT call the real `time.sleep`
from any code under `src/sobres` except through those injection points.

#### Scenario: PR13 Real sleep is confined
- **WHEN** the architecture suite scans `src/sobres`
- **THEN** `time.sleep` SHALL appear only as the default argument of an injectable `sleep` parameter in `data/ratelimit.py` and the adapters that take one
