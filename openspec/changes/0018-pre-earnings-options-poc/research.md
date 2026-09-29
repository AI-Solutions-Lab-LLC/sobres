# Research and data feasibility

Primary sources consulted 18 September 2026; Massive plan rows rechecked 28 September 2026. Vendor pages are mutable; implementers
must recheck entitlements with actual credentials before acquisition. Research
motivates controls; it does not establish that this guide is profitable.

## Trading and evaluation

| Primary source | What it supports | Implication / limit |
|---|---|---|
| [Leung and Santoli, Accounting for Earnings Announcements in the Pricing of Equity Options](https://arxiv.org/abs/1412.8414) | Explicit announcement jumps affect the pre-event volatility surface and American-option valuation | Calendar-aware term structure and American exercise conventions matter; this is not a backtest of T-10/T-2 straddles |
| [Driessen, Lin and Van Hemert, How the 52-week high and low affect option-implied volatilities and stock returns](https://hub.hku.hk/bitstream/10722/227463/1/Content.pdf?accept=1) | Studies option IV around price reference points | Test high/low features as hypotheses; does not establish the guide's earnings-crush percentages or filter thresholds |
| [Bailey et al., The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) | Searching strategy variants creates selection/overfitting risk | Log all trials, separate selection from final evaluation, report unsuccessful models; a single attractive backtest is insufficient |

The proposed baseline, purged event splits, net-fill ledger, pre-registered sweep,
multiplicity accounting and overlay ablations are design choices informed by these
problems, not prescriptions copied from those papers. An IV increase is not a
net-return target: for a lone call the delta term usually dominates (C1), which is
why every event's P&L is attributed to its Greeks. Options prices also reflect time
decay, spot path, dividend/rate assumptions and liquidity.

## Provider feasibility table

| Source checked | Verified public statement | Decision |
|---|---|---|
| [Massive options pricing](https://massive.com/pricing?product=options) | Basic $0 / 2 years; Starter $29 / 2 years; Developer $79 / 4 years; Advanced $199 / 5+ years. Quotes are listed on Advanced; current snapshot IV is distinct from historical quotes | **Selected 28 September 2026: Options Advanced ($199/month)**, the only tier with quotes; 5+ years reaches March 2022. Do not select Starter merely because it lists Greeks/IV. The REST quote endpoint is tick-level, so a close NBBO costs one request per contract-session (C7); bulk backfill uses Flat Files. Individual-use plans cover the owners' own local use only |
| [Massive Benzinga earnings](https://massive.com/docs/rest/partners/benzinga/earnings) | `GET /benzinga/v1/earnings` with `date`, `time`, `date_status`, `last_updated`; history from 2010-04-30; paid add-on, $99/month ([partner page](https://massive.com/partners/benzinga)) | **Selected 28 September 2026** as the earnings calendar; the current key gets 403 until the add-on is bought |
| [Massive quote flat files](https://massive.com/docs/flat-files/options/quotes) | Quote-file access is not included in Basic/Starter/Developer; history begins March 7, 2022; archives are large | Stream each daily file and keep only the contracts in the event windows; never store the full archive locally |
| [ThetaData subscription docs](https://docs.thetadata.us/Articles/Getting-Started/Subscriptions.html) | Advertises one year free EOD and requires Theta Terminal. Endpoint access differs by tier; rate-limit text/tables differ | Not required after 28 September: its EOD report carries close bid/ask per contract, so it stays a possible later adapter behind the same port; no account exists |
| [ThetaData pricing](https://www.thetadata.net/pricing) | Live pricing interface did not expose a reliable paid options tier quote in the retrieved text | Not needed for 0018; the guide's ~$40 VALUE price remains **unverified** |
| [ThetaData EOD behavior](https://docs.thetadata.us/Articles/Data-And-Requests/OHLC-EOD.html) | Normalized EOD reports are generated at 17:15 ET; zero-trade bars need careful interpretation | Relevant only if a ThetaData adapter is added later |

Implement a repository-owned licensed CSV/Parquet import adapter first if it avoids
committing to a vendor runtime. Contract-level samples must cover an ordinary
event, a BMO event, an AMC event, holiday/early close, a split/adjusted contract,
zero/stale quotes, and a delisted issuer. Document both permitted and unavailable
fields; fixture success is not entitlement or market truth.

Procurement must verify: standard option identities and deliverables; timestamps,
bid/ask/sizes; enough history for warmup and four held-out seasons; underlying
and rates/dividend inputs; point-in-time event confirmation/revisions; corporate
actions/delistings; historical OI/volume publication; commercial derived-display
and retention rights; export limits; and all-in cost. Unknown historical earnings
confirmation time is a material coverage limitation: retrospective IR discovery
must not masquerade as then-known information.

If no affordable dataset meets this, ingest a small licensed historical file set
or begin forward paper collection; ship research/demo mode. Do not invent
historical spreads from OHLC, backfill current IV as history, or call synthetic
fixtures a historical strategy validation. The purchase is decided (Q13); the
owner subscribes before live acceptance (H3).

## Calendars and filings

Official calendar/filing starting points: [FOMC meeting calendars](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm),
[BLS release schedule](https://www.bls.gov/schedule/) for CPI/employment,
[BEA release schedule](https://www.bea.gov/news/schedule) for PCE,
[NYSE hours and holidays](https://www.nyse.com/trade/hours-calendars), and
[SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
for filings. Persist observed calendar revisions. Current calendar pages do not
alone establish historical availability; issuer IR confirmation remains a
separate requirement for each candidate.

Publish and allocate inside SQLite transactions and keep provider and artifact
I/O outside them, with durable idempotency (OP5).

Social/network collection is optional. The POC does not assume public web content
is licensed for commercial ingestion; source rights and availability must be
verified before enabling any board/news adapter. No text was scraped to create
training data in this planning PR.

## Later change

The earnings calendar fetch (page size, ticker filter, the scan's forward and history windows)
was reworked in [0023](../0023-earnings-calendar-filters-and-scan-window/proposal.md), and provider
retries in [0022](../0022-provider-rate-limit-and-pacing/proposal.md).
