---
name: limit-orders-only
status: active
---

# Rule: agents buy and sell with limit orders only

Every order Claude Code or Codex sends to a broker from this repo is a **limit** order (or a
stop-limit). Never a market, stop or trailing-stop order, and never a bracket whose stop-loss
has no limit price. That covers `sobres trade` and any direct call to Alpaca's
`POST /v2/orders`, paper or live.

## How to price it

- Buy at or near the mid of the current bid and ask, rounded to the tick. Do not start at the ask.
- If it does not fill, walk the limit toward the ask in small steps, up to a ceiling stated
  before the order went in. Replace the order (`sobres trade replace`); do not cancel and resend
  at market.
- Sell the same way from the other side: at or near the mid, walking toward the bid.
- The `alpaca-trade` skill (`.claude/skills/alpaca-trade/SKILL.md`) has the full steps.

## Why

On 2026-10-13 a paper buy of a CNC call went out as a market order and filled at the ask on a
26% spread, about 7% of the premium lost on entry. The 2026-10-08 backtest of the pre-earnings
call trade lost about 12.5% per event once it paid the ask and sold the bid. On wide option
spreads the order type decides most of the edge.

## Enforcement

`.claude/hooks/limit-orders-only.sh` runs before every Claude Code Bash call
(`.claude/settings.json`) and every Codex tool call (`.codex/hooks.json`). It denies market,
stop and trailing-stop orders, bracket stop-losses with no limit, and any order command or
direct `/v2/orders` POST with no limit price. Tests: `tests/test_limit_orders_hook.py`.

A human placing an order by hand is not bound by the hook. If the owner wants a market order,
the owner places it.
