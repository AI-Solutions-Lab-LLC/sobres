# Design: US-listed universe (0026)

## Where the gate sits

The earnings calendar cannot filter by venue (the Benzinga endpoint has neither the field nor
the parameter), so the gate sits where the names are already resolved one by one: the universe
source. The yfinance `info` document the source reads for `marketCap` and `sector` also carries
`exchange` and `fullExchangeName`, so the venue is free.

Rejected: Massive `/v3/reference/tickers?ticker=X` for `primary_exchange` (MIC) and
`locale`. Accurate, but one request per candidate name from the options budget, and the
budget is what 0023 and 0025 just stopped the scan from exhausting.

Rejected: a ticker-suffix rule (`.SW`, `.T`, `.L`). It catches foreign listings but not OTC
ADRs, which carry a plain five-letter symbol.

## The venue codes

Observed live on 2026-10-01 through `yfinance.Ticker(t).info["exchange"]`:

| Code | `fullExchangeName` | Listing |
|---|---|---|
| `NMS` | NasdaqGS | US |
| `NGM` | NasdaqGM | US |
| `NCM` | NasdaqCM | US (GFAI) |
| `NYQ` | NYSE | US (JPM, TSM, RY, BRK-B) |
| `ASE` | NYSE American | US |
| `PCX` | NYSEArca | US (SPY) |
| `BTS` | Cboe BZX | US |
| `PNK` | OTC Markets OTCPK | not US-listed (TCEHY) |
| `EBS` | Swiss | not US-listed (NESN.SW) |
| `JPX` | Tokyo | not US-listed (7203.T) |

`ASE`, `BTS` and `NGM` were not in the probe; they are Yahoo's documented codes for those
venues and sit in the set so a listing there is not reported unknown. `market: us_market` is
not usable: Yahoo gives it to `PNK` names too.

`US_LISTING_EXCHANGES` lives in `data/universe.py` beside `GICS_BY_YFINANCE`: both translate
one vendor's vocabulary into the study's. `core` never sees a venue code; it sees
`us_listed: bool | None`.

## Reason order

`exclusion_reason` tests listing, then sector, then cap. A foreign name in Energy is reported
`not_us_listed`, not `sector_excluded`: the listing gate is the one the owner asked for and
the one that explains why the chain read would fail. `coverage` counts each reason once per
name as before.

`None` is `listing_unknown`, excluded. Admitting on unknown would let the default hide a
vendor change; excluding with a reason makes it visible in `options universe`.

## Config plumbing

`UniverseConfig` is a frozen dataclass built positionally in two places. The new field goes
last with a default, and `band_counts` builds its trial configs with `dataclasses.replace`
so the listing rule and any later field travel with the ceiling.

`SectorParams` is the model every universe-resolving command already mixes in, so `--market`
appears on `universe`, `scan`, `backtest`, `sweep` and `score` from one declaration, and the
help test that walks those commands covers it.
