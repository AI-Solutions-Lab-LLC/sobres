---
name: alpaca-trade
description: Buy or sell a stock, ETF or single-leg option on Alpaca through sobres with a limit order, then watch the fill, walk the limit if needed, and record the position. Use when the owner says buy, sell, place an order, enter or exit a position, close the call, or bump the limit. Paper account by default; live only when the owner names live for that order. Limit and stop-limit orders only (rule limit-orders-only).
---

# Trade on Alpaca with limit orders

This skill places one order the owner asked for. It never picks the trade itself: a name and
side come from the owner (often off the `options-scan-report` sheet). Every order is a limit or
stop-limit order; `.claude/hooks/limit-orders-only.sh` blocks anything else
(`.claude/rules/limit-orders-only.md`). The order commands come from #205
(`openspec/changes/0032-alpaca-order-types/`); if `sobres trade order --help` fails, the
installed sobres predates it, so stop and say to upgrade (`pip install --upgrade sobres`).

## Step 1. Confirm the account

```bash
sobres doctor
sobres trade positions
```

Paper is the default. Use `--live` only when the owner said live for this order, in this
conversation. Say which account the order goes to before sending anything.

## Step 2. Get the quote and set the price

Read the current bid and ask for the symbol (options by OCC symbol, for example
`DXCM261120C00090000`). Then:

- **Mid** = (bid + ask) / 2, rounded to the tick ($0.01 for an option under $3 is not
  guaranteed; options at or above $3 trade in $0.05 steps unless the class is in the penny
  program, so round to what the chain shows).
- **Spread** = (ask − bid) / mid. Over 25% on an option, warn the owner: entry and exit each
  give up a large share of the premium.
- **Buy limit** = the mid, or the owner's price. **Ceiling** = the highest price the owner will
  pay; ask for it if not given and suggest mid plus a quarter of the half-spread.
- **Sell limit** = the mid, or the owner's price, with a **floor** the same way.
- Check open interest and volume for an option. Open interest under about 50 means the exit
  may be hard; say so and suggest the nearest monthly expiry or strike with real interest.

## Step 3. Preview, then place

Show the owner: account, symbol, side, quantity, type, limit, time in force, cost
(limit × quantity × 100 for options), and the exit plan. Then place it:

```bash
sobres trade order DXCM261120C00090000 --side buy --qty 1 --type limit --limit-price 3.40 --time-in-force day
```

Options take `day` (whole contracts, no extended hours, no bracket). For a stock with exits
attached, a bracket with a limited stop-loss:

```bash
sobres trade order AAPL --side buy --qty 10 --type limit --limit-price 200 --order-class bracket --take-profit 220 --stop-loss 190 --stop-loss-limit 189 --time-in-force gtc
```

Never `--type market`, `--type stop` or `--type trailing_stop`, and never a bare
`--stop-loss` without `--stop-loss-limit`.

## Step 4. Watch the fill and walk the limit

```bash
sobres trade status
sobres trade orders --open
```

If it is still open after about 30 minutes and the owner wants in, raise the limit one step
(a nickel or a quarter of the remaining gap to the ask) with a replace, never above the ceiling:

```bash
sobres trade replace <order-id> --limit-price 3.45
```

At the ceiling, stop and tell the owner. A `day` order that does not fill expires at the close.

## Step 5. Record it

After a fill, record an options position so the Position Tracker sees it:

```bash
sobres options position record --ticker DXCM --quarter 2026Q3 --contract DXCM261120C00090000 --contracts 1 --entry 2026-10-16 --entry-price 3.40 --exit-by 2026-10-29 --note "Alpaca paper order <id>, limit 3.40"
```

`--exit-by` is the last close before the earnings release for a pre-earnings call.

## Step 6. Exit the same way

Sell with a limit at or near the mid on or before the exit date, walking toward the bid only as
far as the stated floor. Then `sobres options position close` with the fill price.

## Report

One short block: account, order id, symbol, side, quantity, limit, status (filled at what
price, or open), ceiling or floor, exit date. No advice beyond the owner's own plan.
