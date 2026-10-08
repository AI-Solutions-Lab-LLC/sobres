---
change: 0028-daily-earnings-report
status: superseded
---

# 0028 — Daily pre-earnings report (TODO)

> **Superseded 2026-10-07.** The owner answered the open questions below. The change is now
> [proposal.md](proposal.md), [design.md](design.md), [questions.md](questions.md) (the
> answers and how they map), [specs/](specs/) and [tasks.md](tasks.md). The column layout
> is [Book1.csv](Book1.csv). This file is kept as the record of the original shape. Its
> 10-business-day window and column list no longer apply.

This is a **to-do document**, not a proposal. It records what the output should look
like so the shape is settled before `proposal.md` / `design.md` / `specs/` / `tasks.md`
get written. Nothing here is implemented or accepted.

## Outcome wanted

A report that **runs daily** and lists **every company reporting earnings within the
next 10 business days** of the run date. Each run prints a file with one row per
company.

## Output file — header and columns, in order

| # | Column | Notes |
|---|---|---|
| 1 | Ticker | |
| 2 | Company name | |
| 3 | Industry | |
| 4 | Current price | |
| 5 | Market cap | |
| 6 | Largest in-the-money strike call option | The call contract chosen by the strike-selection rule below, expiring **at most two weeks after the earnings date** |
| 7 | IV of that option | As observed today |
| 8 | Price of that option | As observed today |
| 9 | Target IV, day before earnings | The IV the option is expected to reach the day before the print (IV-ramp estimate) |
| 10 | Black-Scholes price of that option, at the target IV, as of the day before earnings | i.e. a projected price under the IV-ramp assumption, not today's quoted price |

## Open questions to resolve before this becomes a real OpenSpec change

1. **Strike selection rule.** Asked the owner: among in-the-money calls, take the
   highest strike still below spot, or the lowest (deepest ITM)? Answer received:
   **use an exact at-the-money strike when one exists; otherwise use both of the two
   strikes that bracket the current price** (the nearest ITM strike below spot and the
   nearest OTM strike above spot). Still open: does "both" mean two output rows per
   company in that case, or some combination into one row? Needs a decision before
   `design.md`.
2. **Target IV definition.** Where does the "day before earnings" target IV come from —
   a replay of the name's own prior-event IV path (same idea as 0018's IV-ramp
   baseline), a fixed multiplier on today's IV, or something else? What happens for a
   name with too few prior events to estimate it?
3. **Black-Scholes assumptions.** Risk-free rate source (`core/conventions.py` /
   FRED proxy, per the currency/rates conventions already in this repo), day-count
   convention, dividend yield treatment (discrete vs continuous, or ignored),
   American vs European exercise (0018 uses ATM calls priced European-style
   for its Greeks attribution — confirm this report should match).
4. **Universe.** Same restricted universe as 0018 (sector, market-cap band,
   US-listed only) or every company for which an earnings date and option chain are
   available at all? 0018's universe filters exist to control provider-request budget
   and liquidity (5-cent spread test); this report may not need those constraints if
   it is informational only, not a sizing/scoring input.
5. **Output format and location.** `--format table|json|csv` like every other
   sobres command, written to a dated file — same convention as `runs/` (one file per
   run, named `YYYY-MM-DD-<command>-<scope>.md` or `.csv`)? Or a new path entirely?
6. **New command vs. new view on existing data.** `sobres options calendar` already
   lists upcoming earnings; `sobres options scan` already walks the IV ramp and
   Greeks per 0018. Does this become a new `options` registry command (e.g.
   `options report` or `options iv-ramp`), or a new `--format`/column set on an
   existing command? Reuse before rebuilding (per `CLAUDE.md`) — check 0018's
   `core/options/calendar.py`, `features.py`, `pipeline.py` and `report.py` before
   designing new code.
7. **"10 business days"** — business days in which calendar (US market calendar,
   matching the existing earnings-calendar session logic in 0023), and is the window
   inclusive of the run date?

## Next step

Once the owner answers the open questions above, turn this into a full OpenSpec
change: `proposal.md` (outcome/why/non-goals), `design.md` (how, what was rejected),
`specs/<capability>/spec.md` (ADDED Requirements + Scenarios — one per column/edge
case above), and `tasks.md` (~2h chunks, each naming the test that proves it).
