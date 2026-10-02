---
change: 0026-us-listed-universe
depends_on: [0018-pre-earnings-options-poc, 0023-earnings-calendar-filters-and-scan-window]
status: implemented
---

# The options universe admits US-listed names only

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/170
Related: [0018](../0018-pre-earnings-options-poc/) (the universe, EO13 and OD13),
[0023](../0023-earnings-calendar-filters-and-scan-window/) (the calendar reads the scan makes).

## Outcome

`sobres options universe`, `scan`, `backtest`, `sweep` and `score` consider only names whose
primary listing is a US exchange: Nasdaq (Global Select, Global Market, Capital Market), NYSE,
NYSE American, NYSE Arca or Cboe BZX. An OTC venue or a foreign exchange is excluded with the
reason `not_us_listed`; a name whose venue the data does not say is excluded as
`listing_unknown`, never admitted on a guess. `--market any` restores the old behavior for a
run that wants it. `options universe` prints each name's venue beside its reason and counts
both reasons in `coverage`.

## Why

The candidate names come from the whole Benzinga earnings calendar
(https://massive.com/docs/rest/partners/benzinga/earnings), which has no exchange field and
no exchange filter: it lists every company Benzinga tracks, including OTC pink-sheet ADRs. The
universe then keeps a name on market cap and sector alone. Checked against live yfinance on
2026-10-01: TCEHY (Tencent's ADR) comes back with exchange code `PNK` and `market:
us_market`, NESN.SW with `EBS`, 7203.T with `JPX`. Each of them would pass the cap band and,
for the first two, the sector test. The options data behind the study is OPRA (US listed
options), so a non-US name either fails at the chain read or scores an empty chain. The
owner's instruction (2026-10-01) is that the research covers the United States stock market
only.

Domicile is not the test. SHOP (Canada), TSM (Taiwan) and RY (Canada) are listed on Nasdaq
or NYSE, trade US options, and stay in.

## What changes

1. `Fundamentals` (yfinance) carries `exchange` (the vendor's venue code) and
   `exchange_name` (`fullExchangeName`), read from the same `info` document as market cap
   and sector. No extra request.
2. `UniverseMember` carries `exchange: str | None` and `us_listed: bool | None`. The yfinance
   universe source sets `us_listed` from a fixed set of US venue codes in `data/universe.py`;
   an unknown or absent code is `None`. The synthetic world's members say `NMS`.
3. `UniverseConfig.us_only: bool = True`. `exclusion_reason` returns `not_us_listed` for
   `us_listed is False` and `listing_unknown` for `None` before the sector and cap tests, so
   the reason a user sees is the first gate the name failed.
4. `SectorParams.market: "us" | "any"`, default `us`, on every command that resolves the
   universe. `any` sets `us_only=False`.
5. `options universe` gains an `exchange` column; `parameters` records `market`.

## Non-goals

- Filtering by domicile, currency of reporting or ADR status. A US-listed ADR with US options
  is tradeable by the strategy.
- A point-in-time venue. Like cap and sector from yfinance, the venue is as of today and the
  run stays flagged `cap-as-of-today` / `sector-as-of-today`; a listing that moved venues
  inside the study window is not modelled.
- Changing `optimize`, `analyze` or any command that takes user-supplied tickers. Those
  commands never choose names; a multi-currency universe there is by design (0010).
- Reading the venue from Massive's `/v3/reference/tickers` (`primary_exchange`, `locale`,
  `market`). That would cost one request per name against the options budget for a fact
  yfinance already returns.

## Risks

- A venue code outside the fixed set (Yahoo adds or renames one) excludes a real US listing
  as `listing_unknown`. The reason is visible in `options universe`, and the fix is one entry
  in `US_LISTING_EXCHANGES`.
- The default narrows every run. A user who had names in flight on an OTC venue sees them
  drop with a reason, not silently.
