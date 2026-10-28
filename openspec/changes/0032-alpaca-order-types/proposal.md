---
change: 0032-alpaca-order-types
depends_on: [0016-broker-execution]
status: implemented
---

# 0032. Every order type the broker accepts, for stocks, ETFs and single-leg options

Issue: https://github.com/AI-Solutions-Lab-LLC/sobres/issues/205.
Extends [0016](../0016-broker-execution/) (broker port, paper-first gates, durable records).

## Outcome

`sobres trade` places, previews, lists, replaces and cancels every order the broker's
`POST /v2/orders` accepts for US stocks, ETFs and single-leg options by OCC symbol:

| | Values |
|---|---|
| `--type` | `limit` (default), `market` (only when named), `stop`, `stop_limit`, `trailing_stop` |
| `--order-class` | `simple`, `bracket`, `oco`, `oto` |
| `--time-in-force` | `day`, `gtc`, `opg`, `cls`, `ioc`, `fok`; `--extended-hours` |
| Size | `--qty` (shares or whole contracts) or `--notional` (dollars) |

New commands: `trade order`, `trade open-orders`, `trade replace`, `trade cancel`.
`trade preview`/`trade execute` take `--type limit --limit-offset-bps N` and `trade close`
takes `--type limit --limit-price P`, so a portfolio can be bought and a position sold
without a market order.

Every rule the broker publishes about which fields go together is a model validator on the
command's parameter model (`core/orders.py`), so a bad combination exits 2 before any request.
Every order is previewed and confirmed first, paper stays the default, live is gated exactly
as in 0016, and every order lands in the same orders table, so `trade orders` and
`trade status` see it.

## Why

On 2026-10-16 a paper buy of `DXCM261120C00090000` at a 3.40 limit had to bypass the CLI and
call the client by hand. An earlier call buy went in as a market order and filled at the ask on
a 26% spread, about 7% worse than mid. The CLI could only send market orders for whole shares.
The owner also wants market orders to take an explicit `--type market`, so a hook can block
them.

## What changes

- Broker port: `OrderRequest` carries type, prices, trail, notional, extended hours, class and
  legs; `ReplaceRequest`; `open_orders()` and `replace_order()`; capabilities declare order
  classes, fractional orders and options.
- Alpaca adapter: full request body, `GET /v2/orders?status=open`, `PATCH /v2/orders/{id}`.
- Fixture simulator and fake broker: resting limit/stop orders that fill when the mark crosses
  them, bracket/OTO legs held until the entry fills, OCO siblings, replace, option contracts.
- `trade order`, `trade open-orders`, `trade replace`, `trade cancel` (registry commands).
- `trade preview`/`execute`/`close` accept limit orders; market stays their default.

## Non-goals

- Multi-leg option orders (`order_class: mleg`) and crypto.
- Option quotes in the preview (the stock quote route does not serve OCC symbols); the
  estimate uses the order's own limit or stop price.
- Modelling which stocks are fractionable: the broker rejects an ineligible symbol, and the
  answer is recorded as `rejected`.
- Changing portfolio sizing: `preview` still sizes whole shares.

## Risks

- The broker's docs disagree on fractional and notional orders (see design.md). We take the
  stricter reading; the cost is refusing an order the broker might have taken.
- Trailing stops never fill in the simulator, since a fixed mark never trails. Their lifecycle
  is tested by resting, replace and cancel only.
