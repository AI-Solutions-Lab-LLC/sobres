# Data providers

Every external source sobres reads from, what it supplies, whether it needs a key,
and the `sobres doctor` line that checks it. The declarations live in
[`src/sobres/data/providers.py`](src/sobres/data/providers.py) (reachability) and
[`src/sobres/settings.py`](src/sobres/settings.py) (keys). If this file and the code
disagree, the code is right and this file is a bug.

Nothing here is investment advice. Data is fetched on demand, cached in the local
database, and every result records which provider it came from.

## In use

| Provider | Supplies | Used by | Key | Cost | Doctor line | Retries |
|---|---|---|---|---|---|---|
| [yfinance](https://github.com/ranaroussi/yfinance) (Yahoo Finance) | Daily prices, dividends, splits, fundamentals | `data prices`, `optimize`, `analyze stock`, `econ` | none | free, unofficial | `provider:yfinance` | 429 and its rate-limit error retried; calls paced 500 ms apart |
| [FRED](https://fred.stlouisfed.org/) (Federal Reserve Bank of St. Louis) | Macro series (rates, CPI, employment); the dated 3-month T-bill risk-free rate | `data macro`, Sharpe ratios, `plan` inflation | `SOBRES_FRED_API_KEY` from https://fredaccount.stlouisfed.org/apikeys | free | `provider:fred`, `setting-live:fred_api_key` | 429 and 5xx retried |
| [Ken French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html) | Fama-French 3- and 5-factor returns, momentum | `analyze factors`, `data factors` | none | free | `provider:ken_french` | 429 and 5xx retried |
| [ECB reference rates](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html) | Daily euro reference exchange rates | `data fx`, `fx`, conversion in every multi-currency run | none | free | `provider:ecb` | 429 and 5xx retried |
| [World Bank ICP](https://data.worldbank.org/indicator/PA.NUS.PPP) | PPP conversion factors (PA.NUS.PPP) | `ppp` (default provider) | none | free | `provider:worldbank` | 429 and 5xx retried |
| [OECD](https://data.oecd.org/conversion/purchasing-power-parities-ppp.htm) | PPP and comparative price levels | `ppp` with `ppp_provider = oecd` | none | free | `provider:oecd` | 429 and 5xx retried |
| [BIS](https://data.bis.org/topics/EER) | Real effective exchange rates | `ppp reer` | none | free | `provider:bis` | 429 and 5xx retried |
| [Alpaca Trading API](https://docs.alpaca.markets/) | Orders, positions, fills, account; paper by default | `trade` | `SOBRES_ALPACA_KEY_ID` and `SOBRES_ALPACA_SECRET_KEY` from https://app.alpaca.markets/paper/dashboard/overview | free paper account | `provider:alpaca`, `setting-live:alpaca_credentials` | not retried (orders are never repeated) |

Retries use one policy for every provider (0022): five tries, waits of 1, 2, 4 and 8 seconds with jitter, `Retry-After` honored. `sobres doctor` prints the schedule.

## Key stored, adapter in progress

| Provider | Will supply | Key | Cost | Doctor line |
|---|---|---|---|---|
| [Massive](https://massive.com/docs/rest/quickstart) (formerly Polygon.io) | US stocks, options contracts and quotes for the pre-earnings options research ([0018](openspec/changes/0018-pre-earnings-options-poc/)) | `SOBRES_MASSIVE_API_KEY` from https://massive.com/dashboard/keys | free plan: every US ticker, end-of-day bars, 2 years of history, 5 calls a minute; options data is on paid plans ([pricing](https://massive.com/pricing)) | `setting-live:massive_api_key` |

No command reads Massive data yet. `sobres init` stores and verifies the key so the
0018 adapter can use it the day it lands.

## Planned

| Provider | For | Change |
|---|---|---|
| ThetaData | Options history, the alternative to Massive | [0018](openspec/changes/0018-pre-earnings-options-poc/) |
| SEC EDGAR | Filings (keyless; a contact email goes in the User-Agent) | [0019](openspec/changes/0019-sec-filings-intelligence/) |
| Anthropic | Risk-factor labelling and change summaries over filings | [0019](openspec/changes/0019-sec-filings-intelligence/) |

## Reading the doctor lines

```
✔ provider:yfinance: yfinance reachable (HTTP 429)
✔ provider:fred: fred reachable (HTTP 400)
✔ provider:alpaca: alpaca reachable (HTTP 401)
```

A `provider:*` line answers one question: can this machine reach the host? Any HTTP
response counts, because the probe sends no credentials. So:

- **429** from Yahoo means it answered and is rate-limiting this address. Price
  fetches may still hit the limit; if they do, the command exits 4 with a provider
  error that says to retry later.
- **400** from FRED and **401** from Alpaca are what those APIs return to an
  unauthenticated request. They say nothing about your key.

Whether a key works is the `setting-live:*` line, which sends one authenticated
request: `setting-live:fred_api_key`, `setting-live:massive_api_key`, and
`setting-live:alpaca_credentials` for the Alpaca pair. They run when the key is set
and `--offline` is not given. A failing one says how to re-enter the key:
`sobres doctor --keys`.

`sobres doctor --offline` skips every network line.

## Adding a provider

Declare it in `PROVIDERS` (reachability URL, the setting it needs), declare any key
in `settings.py` with `obtain` and `pitch`, add a live validator, record fixtures
under `tests/fixtures/`, and add a row here. Tests fail if a provider or setting
has no doctor check.
