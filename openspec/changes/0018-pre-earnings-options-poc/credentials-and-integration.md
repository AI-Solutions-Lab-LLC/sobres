# Credentials, subscriptions and integration verification

Revised 28 September 2026 for the local-first decision. Everything in 0018 runs
on the user's machine with one vendor key. Record names and outcomes here, never
values.

## One key, stored locally

| Setting | Stored in | Status |
|---|---|---|
| `SOBRES_MASSIVE_API_KEY` (`massive_api_key`) | the `0600` config file, written by `sobres init` | **Shipped in 1.3.0** (change 0020) with its live validator and doctor line. The same key covers options and the Benzinga earnings add-on once both are subscribed. |

Underlying stock prices keep coming from the existing keyless yfinance
provider, so no Massive Stocks plan is needed. Alpaca stays the paper-trading
broker 0016 shipped for whole-share equities; it is not an options data source
here. ThetaData is not required; an adapter for it is optional and deferred.

Settings this change adds are non-secret: `SOBRES_OPTIONS_PROVIDER` (default
`massive`), `SOBRES_EARNINGS_PROVIDER` (default `massive-benzinga`),
`SOBRES_OPTIONS_STUDY_START` (default `2025-01-20`) and
`SOBRES_OPTIONS_REQUEST_BUDGET`. Each gets a doctor check.

## Minimum plan users need

Prices fetched 28 September 2026, individual non-professional use:

| Plan | Price | What 0018 needs from it | Source |
|---|---|---|---|
| Massive Options Advanced | $199/month (20% off billed annually) | **Quotes** (NBBO bid/ask), 5+ years of history (covers the March 2022 start for `--training pre-regime`), Flat Files for bulk backfill, Greeks/IV, daily open interest | https://massive.com/pricing?product=options |
| Massive Benzinga Earnings add-on | $99/month | `GET https://api.massive.com/benzinga/v1/earnings`: `date`, `time`, `date_status` (projected \| confirmed), `last_updated`, `ticker`, EPS and revenue actual and estimate; history back to 2010-04-30 | https://massive.com/partners/benzinga, https://massive.com/docs/rest/partners/benzinga/earnings |

**Total: $298/month.** The owner action is to subscribe to both before A2 live
acceptance and B6 (H3 in [tasks.md](tasks.md)).

### What the cheaper options tiers lack

The design buys at the ask and sells at the bid, so a tier without quotes
cannot run an execution-quality backtest (scenario OD1). Source:
https://massive.com/pricing?product=options.

| Tier | Price | History | What is missing for 0018 |
|---|---|---|---|
| Options Developer | $79/month | 4 years | No quotes (trades only), so no bid/ask fills; 4 years does not reach March 2022 for pre-regime training |
| Options Starter | $29/month | 2 years | No quotes; 2 years covers only part of the regime window and none of the pre-regime set |
| Options Basic | $0 | 2 years | No quotes; same history limit as Starter |

A user on a cheaper tier can still run the offline fixtures, the parsers and
clearly labelled demo research; the adapter declares `eod_quotes` unavailable
and the backtest refuses to report execution-quality results.

Without the Benzinga add-on the earnings endpoint returns HTTP 403. The key on
file today gets exactly that, which the adapter must report as a missing
entitlement, not a bad key (OD10).

## Local verification contract

All paths below are **planned test locations**, not tests implemented by this PR.

| Layer | Planned proof and acceptance |
|---|---|
| Offline provider contracts | `tests/data/test_options_providers.py`: deterministic sanitized fixtures through each adapter; quote units/sizes/times, pagination, event revisions, projected/confirmed state, missing fields, 401/403/429, bounded retry/timeout, and no silent feed downgrade. Network blocked at the test harness; works without credentials. |
| Settings/diagnostics | `tests/data/test_provider_credentials.py`: absent/invalid keys and denied datasets reported separately; dummy secret sentinels absent from CLI output, stderr, exceptions, URLs, logs and traces. The configuration doctor is metadata-only; the explicit live check reads the key in memory. |
| Local live probes | `tests/network/test_options_services.py`, run by hand with `pytest -m network`: the key from the `0600` config file, a temporary `SOBRES_CONFIG_FILE` and `SOBRES_DB_URL`, separate live and fixture stores. Massive discovered contract + historical quote + chain; historical and next-90-day earnings windows. Verify normalized adapter output, not HTTP 200 alone. |

Use at most two symbols and two pages per endpoint with a bounded date window,
15-second request timeouts, at most one transient retry and a 5-minute limit;
stop on authentication or entitlement failures. Respect rate limits and the
request budget. Discover valid contracts before quote requests. An empty
upcoming calendar response alone is inconclusive: verify a documented known
event and schema; distinguish empty, stale and unavailable data. Raw fixture
retention requires the recorded license. Use dummy failure payloads to prove
redaction, including query-string API keys.

The default local and PR test suites stay offline. No orders, cancellations,
subscription changes or key rotation occur in any probe. Missing historical
calendar vintages must block point-in-time backtest claims, even when the HTTP
requests and date parsers succeed.

Inventory the other inputs separately from the key: dividends,
splits/deliverables, rates, VIX and official macro-event calendars need
coverage and provenance checks too. A public source needing no key is not
proof of availability, licensing or point-in-time suitability.

## Primary references

- [Massive options pricing](https://massive.com/pricing?product=options)
- [Massive Benzinga partnership](https://massive.com/partners/benzinga)
- [Massive Benzinga earnings endpoint](https://massive.com/docs/rest/partners/benzinga/earnings)
- [Massive quote flat files](https://massive.com/docs/flat-files/options/quotes)
