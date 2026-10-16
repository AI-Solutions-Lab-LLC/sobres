# 0032 design

## Sources (fetched 2026-10-16)

| Doc | URL | What we took from it |
|---|---|---|
| Orders at Alpaca | https://docs.alpaca.markets/docs/orders-at-alpaca | Time-in-force table per type; extended hours (limit, `day` or `gtc`); bracket rules; OCO; OTO; trailing stop |
| Create an Order | https://docs.alpaca.markets/reference/postorder | Types and classes per asset class; `notional` (market, `day`); `trail_price`/`trail_percent`; `extended_hours` |
| Options Trading | https://docs.alpaca.markets/docs/options-trading | Whole-number `qty`, no `notional`, `day` or `gtc`, no extended hours, market/limit/stop/stop_limit |
| Fractional Trading | https://docs.alpaca.markets/docs/fractional-trading | Fractional orders are `day` only |
| Replace Order | https://docs.alpaca.markets/reference/patchorderbyorderid-1 | `qty`, `limit_price`, `stop_price`, `trail`, `time_in_force`, `client_order_id`; notional orders cannot be replaced |

## Rules encoded (`core/orders.py::order_problems`)

| Rule | Source |
|---|---|
| Exactly one of `--qty` / `--notional` | postorder (`notional` "cannot work with qty") |
| `limit` and `stop_limit` need `--limit-price`; `stop` and `stop_limit` need `--stop-price`; a price the type does not use is refused | postorder |
| `trailing_stop` needs exactly one of `--trail-price` / `--trail-percent` | postorder, orders (trailing stop) |
| `opg`, `cls`, `ioc`, `fok` take market or limit only | orders (time-in-force table) |
| `trailing_stop` takes `day` or `gtc`, and is a simple order | orders (trailing stop: "only with single orders") |
| `--extended-hours`: limit, `day` or `gtc`, simple | orders (extended hours), postorder. The issue said `day` only; the docs now allow `gtc`, so we follow the docs |
| `--notional`: market, `day`, simple | postorder |
| Fractional `--qty`: `day`, not trailing_stop, simple | fractional-trading, orders (fractional table) |
| Options: market/limit/stop/stop_limit, `day` or `gtc`, whole contracts, no notional, no extended hours, simple | options-trading, postorder (classes per asset). `gtc` is allowed for options now |
| bracket: `--take-profit` and `--stop-loss` both, `day` or `gtc`, no extended hours; take-profit above stop-loss for a buy, below for a sell | orders (bracket) |
| oco: type limit, both legs; prices carried by the legs. An OCO's `--side` is the exit's side, so a sell OCO has its take-profit above its stop-loss (the doc's example: 301 over 299) and a buy OCO below | orders (OCO) |
| oto: exactly one of take-profit / stop-loss | orders (OTO) |
| `--stop-loss-limit` needs `--stop-loss` (makes it a stop-limit leg) | orders (bracket) |
| Replace: at least one change | patch reference |

**Where they live.** The rules are pure (`core/orders.py`) and are called from the
`@model_validator` of `OrderParams` and `ReplaceParams`, so they run before the handler and
exit 2 with every problem listed. A capability check (`BrokerCapabilities.order_types`,
`order_classes`, `fractional_orders`, `options`) runs next, before any request, so a future
broker that declares less fails the same way. No shared module names the vendor:
`tests/cli/test_trade.py::test_vendor_stays_in_its_adapter` still holds.

**Conflict noted.** The fractional-trading page says fractional and notional orders work for
market, limit, stop and stop-limit with `day`; the Create-an-Order reference says `notional`
works only for market `day`. We follow the stricter reference for `--notional` and the
fractional page for fractional `--qty`.

## The default is limit

`trade order` defaults to `--type limit`, so `--limit-price` is required unless another type
is named. Market orders need `--type market` on the command line. The owner runs a hook that
blocks market orders by those flags. `trade close`, `preview` and `execute` keep `market` as
the default (0016 behaviour and tests unchanged) and accept `--type limit`.

## Limit prices for a rebalance

One price cannot serve a multi-symbol plan, so `preview`/`execute` take
`--limit-offset-bps N`: each order's limit is its quote moved N basis points through the
market (up to buy, down to sell), rounded away from the market to the tick: $0.01 at or above
$1.00 and $0.0001 below (SEC Rule 612, https://www.ecfr.gov/current/title-17/section-242.612).
`0` means "at the quote". The limits enter the plan hash, so `execute` refuses a plan whose
limits differ from the preview. A market plan hashes exactly as before.

Rejected: a single `--limit-price` for `execute` (meaningless across symbols); a percentage
offset (bps is the unit traders quote spreads in, and avoids 0.1 vs 10 confusion).

## Records

No migration. A single order is an intent of kind `order` whose `plan` holds the full order
spec; a replace is an intent of kind `replace` naming the order it replaces. Each submitted
order is a `TradeOrder` whose id is the client order id sent, as in 0016, so `trade status`
reconciles it with no change. A user `--client-order-id` is that id; reusing one is refused
before any request. A replace answers with a new broker order: it is recorded as a new
`TradeOrder`, and the replaced one is updated from the broker (`replaced` maps to
`cancelled`). A notional order's quantity is filled in from the broker's answer.

Rejected: new columns for type/prices on `trade_orders`. The broker's answer (`raw`) and the
intent's `plan` already carry them; a column would be a migration for display only.

## Simulator

`FixtureAlpacaSource` keeps one order book. Market orders fill at once. Limit, stop and
stop-limit orders rest until the mark crosses them, checked on every request; a test moves the
mark with `state["marks"]`. Bracket and OTO legs are `held` until the entry fills, then work;
one exit filling cancels the other. OCO is the take-profit limit plus a working stop sibling.
Options come from `synthetic/alpaca/contracts.json` and move 100 shares per contract. PATCH
creates the replacing order and marks the old one `replaced`. Trailing stops rest forever.
