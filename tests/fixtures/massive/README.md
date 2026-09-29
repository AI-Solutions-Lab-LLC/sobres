# Massive fixtures (synthetic)

These payloads are written by hand from the response shapes in Massive's public
documentation (contracts reference, quotes, options snapshot, Benzinga earnings). They
are **synthetic**: the ticker `XYZ` and every price, size and timestamp are invented, not
recorded from a licensed feed. They exist to prove the adapters' parsing, pagination and
error handling offline. Shape drift against the live service is checked by
`tests/network/test_options_services.py` (`pytest -m network`).

| File | Endpoint shape |
|---|---|
| `contracts_page1.json`, `contracts_page2.json` | `/v3/reference/options/contracts`, two pages joined by `next_url` |
| `contracts_expired.json` | the same endpoint with `expired=true` (empty for this chain) |
| `quotes_<ticker>.json` (ticker without the `O:` prefix, which Windows forbids in filenames) | `/v3/quotes/{options_ticker}`, last quote at or before the close |
| `snapshot_<ticker>.json` | `/v3/snapshot/options/{underlying}/{options_ticker}` |
| `earnings.json` | `/benzinga/v1/earnings`, one event with a projected then a confirmed row |
| `benzinga_earnings_pages.json` | the same endpoint as three pages joined by `next_url` (`cursor=2`, `cursor=3`): JPM and BAC with two versions each, plus WFC with one (0023) |
