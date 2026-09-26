# Credentials, subscriptions and integration verification

Planning contract and access audit, 19 September 2026 (America/Los_Angeles).
Audited project: `aisl-509200`; the deployment target is whatever `SOBRES_GCP_PROJECT`
names, with no default. Record names and outcomes here, never values.
These are bounded access observations, not evidence of a deployed application or
completed provider adapter. All related implementation tasks remain unchecked.

## Status on 20 September 2026

JJ's note to Sharon says the vendor keys "are there, including the stock and
options vendors, as well as the date vendors". What the audit below and this
planning session could verify: the Massive key authenticates but is **not
entitled** to historical option quotes, snapshots or the earnings feed; the
FRED value is malformed; the Alpaca paper pair works and its options feed is
indicative only; **no ThetaData credential exists anywhere** (Sharon confirmed
she has none); no earnings-calendar entitlement exists. The session environment
carried none of these vendor variables. Until H1 closes, no real options
backtest can run; everything offline in Waves A–C can. See contradiction C2 for
the data-shape question that should decide which entitlement to buy.

## Observed Secret Manager inventory

The authenticated local operator could list and read these four nonempty secrets.
Values were held in memory for HTTPS GET probes, with redirects disabled; only
status codes and fixed diagnostic categories were reported. This does not prove
that future Cloud Run or GitHub identities have access.

| Existing GCP secret | Runtime environment variable | Purpose and observed result |
|---|---|---|
| `sobres-api-key-alpaca-key` | `SOBRES_ALPACA_KEY_ID` | Alpaca key ID; used with the secret below |
| `sobres-api-key-alpaca-secret` | `SOBRES_ALPACA_SECRET_KEY` | Paper account GET returned 200, ACTIVE, trading not blocked. Options chain GET with `feed=indicative` returned 200; `feed=opra` returned 403. No orders were submitted. |
| `sobres-api-key-fred-key` | `SOBRES_FRED_API_KEY` | FRED returned 400, invalid key format. Stored value after trimming does not match the documented 32 lowercase alphanumeric characters. Replace with the actual vendor-issued key and retest. |
| `sobres-api-key-massive-key` | `SOBRES_MASSIVE_API_KEY` **(proposed setting)** | Stock daily bars and historical options contract listing returned 200. Options snapshots, historical quotes for a listed contract, and historical/upcoming Benzinga earnings returned 403; follow-up diagnostics identify missing entitlement. Authentication alone does not prove dataset access. |

Non-secret Alpaca configuration: `SOBRES_ALPACA_ENVIRONMENT=paper`. Market-data
requests use `https://data.alpaca.markets`; paper account requests use
`https://paper-api.alpaca.markets`. Do not use the paper host for data requests.
Reuse/import existing secret containers into Terraform rather than creating
duplicate names. Bind specific enabled versions and grant runtime identities
`roles/secretmanager.secretAccessor` only on the secrets their jobs consume.
An operator read succeeds independently of runtime IAM; verify both separately.

## Owner actions to start now

1. **Repair FRED.** Obtain the actual API key from the FRED account, add a new
   version of `sobres-api-key-fred-key`, then verify a bounded DGS3MO request.
2. **Enable the selected Massive options dataset.** Confirm the plan includes
   historical bid/ask quotes, sizes, timestamps and the required history depth;
   bars or contract reference access alone is insufficient. Record cost and
   display/storage rights before purchase. Repeat the denied endpoint probes.
3. **Decide whether to add Alpaca OPRA data.** This is optional while Massive
   remains the selected options provider. If Alpaca real-time exchange quotes
   are desired, open the [Alpaca dashboard](https://app.alpaca.markets/), find its
   market-data subscription, and review **Algo Trader Plus ($99/month listed at
   audit time)** on the [pricing page](https://alpaca.markets/data). Confirm
   account eligibility, exchange agreements/classification and intended product
   usage rights before subscribing. Use the existing key pair and explicitly
   request `OptionsFeed.OPRA`; rerun a bounded quote/chain request after activation.
   Record the account, feed, cost and result, never credentials. A paper account
   HTTP 200 does not establish OPRA entitlement or options order permissions.
4. **Select and enable an earnings calendar separately.** The existing baseline
   names Massive's Benzinga Earnings add-on, which the current key cannot access.
   The owner's cheaper-calendar request reopens this purchasing decision:
   evaluate EODHD as a candidate, record its historical and upcoming coverage,
   confirmation/time fields, revision history and usage rights, and update Q12
   and the adapter contract before adopting it. No EODHD credential was found;
   no subscription is assumed purchased. Do not buy Alpaca expecting it to add
   an earnings calendar: none was found in the current documented market-data
   API/SDK; its market calendar is trading sessions, and the corporate-actions
   endpoint does not list earnings as a supported event type.
5. **Configure hosted identity and CI access.** Complete the names/bindings below,
   then run the planned local and protected CI probes. Keep H0/H1 open until the
   enabled features have passing evidence. Fixture implementation may proceed
   before subscriptions; live acceptance and recommendation promotion may not.

Alpaca Basic indicative prices are derived values, not actual OPRA bid/ask.
Never silently substitute that feed for the observed historical quotes required
by this strategy. Alpaca documents options history only since **February 2024**;
verify whether it can supply historical bid/ask with sizes, not just bars/trades
and latest quotes, before proposing it as a replacement for Massive. Use the
[official alpaca-py SDK](https://alpaca.markets/sdks/python/) and
`OptionHistoricalDataClient` behind the owned data port for any approved adapter.
Options execution remains outside 0018; a data subscription is not permission
to submit orders. Existing paper-broker work belongs to 0016.

## Additional secrets and configuration

| Item | Requirement and proposed name |
|---|---|
| Hosted session signing | **Declared (D3, 26 September 2026)**: GCP `sobres-session-signing-key`, setting `session_signing_key` / `SOBRES_SESSION_SIGNING_KEY`, required, bound to the web identity alone; `sobres secrets set session_signing_key` stores it. Generate per environment (`secrets.token_urlsafe(32)`); rotating it signs everyone out, which is the invalidation path. Not yet provisioned in any project. |
| Google sign-in | **Selected: Firebase Authentication (ADR 0001 accepted 26 September 2026).** The two allowlisted identities are the `auth_allowlist` setting (`SOBRES_AUTH_ALLOWLIST`, `address[:owner|viewer]`), non-secret configuration passed to Terraform. Google and email-link providers are enabled in the Firebase console for the configured project; the Google provider's OAuth client is provisioned by the console and its secret never passes through sobres or Terraform, so no `SOBRES_GOOGLE_OAUTH_CLIENT_SECRET` exists. After the first apply, the service host (Terraform output `sign_in.authorize_host`) is added to the authorized domains. |
| EODHD | Only if selected: proposed GCP `sobres-api-key-eodhd-key`, setting `SOBRES_EODHD_API_KEY`. Add adapter and tests before enabling; not an implemented setting or currently required credential. |
| ThetaData | Only if selected (Q13): proposed GCP `sobres-thetadata-username` and `sobres-thetadata-password`, settings `SOBRES_THETADATA_USERNAME` / `SOBRES_THETADATA_PASSWORD`. The Theta Terminal is a local Java process the adapter talks to over loopback; in the hosted profile it means a sidecar or a locally run backfill published as artifacts (C2, C7). No account exists. |
| Cloud runtime and CI identity | Cloud Run attached service accounts with ADC/IAM; GitHub-to-GCP Workload Identity Federation for scoped secret reads. No downloaded service-account JSON key. WIF provider and service-account identifiers are configuration, not secrets. |
| Firebase browser key | **Declared (D3)** as `firebase_web_key` / `SOBRES_FIREBASE_WEB_KEY`: the web app's `apiKey` from the Firebase console, public configuration that identifies the project to the sign-in SDK. Not a credential, not in Secret Manager, passed to Terraform as a plain variable and published by `/api/v1/health` to the sign-in page. Restrict it to the Identity Toolkit API in the console. |

Inventory all other inputs separately from keys: underlying prices, dividends,
splits/deliverables, OI/volume, rates, VIX and official macro-event calendars need
coverage/provenance checks too. A public source needing no key is not proof of
availability, licensing or point-in-time suitability. Do not add unrelated AI,
publishing or Docker credentials to trading runtimes.

## GitHub Actions findings and intended wiring

At audit time there were zero repository Actions secrets and zero environment
secrets in the four listed environments. Relevant organization secrets exposed
to this private repository were **`FRED_API`** and **`MASSIVE_API_KEY`**. GitHub
secret APIs expose metadata, not stored plaintext; neither value was read or
verified. Do not infer that these match the GCP versions.

The current main-branch `.github/workflows/live.yml` instead references
`FRED_API_KEY`, `ALPACA_PAPER_KEY_ID` and `ALPACA_PAPER_SECRET_KEY`; those names
were absent from the accessible inventory. It does not inject Massive. No run
was returned by the live-workflow history query. This is missing evidence, not
proof of working GitHub credentials.

Implementation shall use GCP as the canonical trading secret store via WIF for
the protected integration job. Restrict the trust binding to this repository,
approved workflow/ref/environment and read only the necessary secrets. Use
short-lived identity, `contents: read` and job-scoped `id-token: write`. Keep
existing publishing authentication unchanged. If retaining organization secrets
during migration, explicitly map `secrets.FRED_API` to `SOBRES_FRED_API_KEY` and
`secrets.MASSIVE_API_KEY` to proposed `SOBRES_MASSIVE_API_KEY`, and verify them at
runtime; do not silently fall back between two potentially different values.
Remove/update stale presence checks as part of that migration. Alpaca must use
the two existing GCP secrets, or separately configured and tested paper-only
GitHub credentials; their mere workflow references do not provision them.

## Local and CI/CD integration-test contract

All paths below are **planned test locations**, not tests implemented by this PR.

| Layer | Planned proof and acceptance |
|---|---|
| Offline provider contracts | `tests/data/test_options_providers.py`: deterministic sanitized fixtures through each selected adapter; quote units/sizes/times, pagination, event revisions, projected/confirmed state, missing fields, 401/403/429, bounded retry/timeout, and no silent feed downgrade. Network blocked at the test harness; works without credentials. |
| Settings/diagnostics | `tests/data/test_provider_credentials.py`: exact secret-to-setting map; absent/invalid keys, denied secret access and denied datasets reported separately; dummy secret sentinels absent from CLI output, stderr, exceptions, URLs, logs and traces. Configuration doctor is metadata-only; an explicit opt-in live check may read credentials in memory. |
| Local live probes | `tests/network/test_options_services.py`: opt-in network tests using ADC or injected environment, a temporary `SOBRES_CONFIG_FILE` and `SOBRES_DB_URL`, separate live/fixture stores. FRED DGS3MO; Massive discovered contract + historical quote + chain; historical and next-90-day earnings windows. Alpaca paper account plus OPRA only if selected, and indicative explicitly labelled when tested. Verify normalized adapter output, not HTTP 200 alone. |
| Protected CI integration | Manual dispatch first, then budgeted scheduled run of the same tests; only reviewed trusted code can obtain WIF credentials. Never expose credentials to fork PRs or run their code via `pull_request_target`. Required selected services missing/invalid/denied fail this job; optional unconfigured services skip with reasons. Publish per-service pass/fail/skip and last successful check, never a green result composed solely of skips. |
| Deployment smoke | After an explicitly authorized deployment, run bounded reads through the actual Cloud Run identity/image, exercise sign-in with an allowlisted and rejected user, and verify Firestore/GCS access in isolated test namespaces. Operator access alone cannot pass this gate. Do not deploy merely to run the planning audit. |

Use at most two symbols and two pages per endpoint with a bounded date window,
15-second request timeouts, at most one transient retry and a 5-minute job limit;
stop on authentication/entitlement failures. Respect rate limits and budget, and
record any chosen lower limits. Discover valid contracts before quote requests.
An empty upcoming calendar response alone is inconclusive: verify a documented
known event/control and schema; distinguish empty, stale and unavailable data.
Store only redacted status/schema summaries in CI artifacts, not account details
or licensed raw payloads. Raw fixture retention requires the recorded license.
Use dummy failure payloads to prove redaction, including query-string API keys.

The default local/PR test suite stays offline. The explicit network suite must
validate settings → adapter → owned models, followed by one read-only application
command when implemented, to catch wiring errors. No orders, cancellations,
funding, subscription changes or credential rotation occur in smoke tests.
Missing historical calendar vintages must block point-in-time backtest claims,
even when the HTTP requests and date parsers succeed.

## Rotation and verification

Secret Manager stores versions; it does not automatically issue vendor keys.
For vendors supporting overlapping credentials: issue new, add version, pin and
roll out service/job, smoke-test, then revoke old and disable its stored version.
For vendors that invalidate an old key on regeneration, schedule a brief pause,
regenerate, replace both parts of any pair, roll out and retest before resuming.
Do not promise rollback to a revoked credential. Record the vendor's actual
rotation behavior, owner, timestamp, version and affected revision; rehearse both
paths with fakes and test loss of session validity for session-key rotation.
Never print values or send them as command arguments. GitHub WIF removes a
long-lived GCP key but does not replace vendors' own API authentication.

## Primary references

- [Alpaca subscriptions and feeds](https://docs.alpaca.markets/us/docs/about-market-data-api)
- [Alpaca options history and indicative limitations](https://docs.alpaca.markets/us/docs/historical-option-data)
- [Alpaca corporate-actions event types](https://docs.alpaca.markets/us/reference/corporateactions-1)
- [EODHD earnings calendar candidate](https://eodhd.com/financial-apis/calendar-upcoming-earnings-ipos-and-splits)
- [FRED API keys](https://fred.stlouisfed.org/docs/api/api_key.html)
- [GitHub Actions secret API](https://docs.github.com/en/rest/actions/secrets)
- [Firestore authentication](https://cloud.google.com/firestore/native/docs/authentication)
- [Google sign-in client setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)
- [Firebase API keys](https://firebase.google.com/docs/projects/api-keys)
