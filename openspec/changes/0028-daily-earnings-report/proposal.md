---
change: 0028-daily-earnings-report
depends_on: [0018-pre-earnings-options-poc, 0015-risk-free-proxy, 0023-earnings-calendar-filters-and-scan-window, 0026-us-listed-universe, 0027-timeouts-and-index-universe]
status: proposed
---

# 0028. Daily pre-earnings options report (`options scan-report`) and its Claude skill

Issue: not opened yet (`gh` was unavailable when this was written). Open one before
implementation starts, per `.claude/rules/pr-issue-link.md`.
Planning: [Export-To-Do-List.md](Export-To-Do-List.md) (the shape) and
[questions.md](questions.md) (the owner's answers of 2026-10-07).
Predecessors: [0018](../0018-pre-earnings-options-poc/) (universe, calendar, IV ramp),
[0015](../0015-risk-free-proxy/) (risk-free rate), [0023](../0023-earnings-calendar-filters-and-scan-window/)
(calendar ticker filter), [0026](../0026-us-listed-universe/) and
[0027](../0027-timeouts-and-index-universe/) (listing gate, `--index`).

## Outcome

Each trading day after the close, one command writes one CSV file for that day:

```bash
$ sobres options scan-report --out ~/sobres-reports
scan report 2026-10-07: releases AC 2026-10-21 and BO 2026-10-22 (reaction session 2026-10-22)
target date 2026-10-21 close; rate 3.92% cont. (Ken French RF, 2026-08-31); Act/252
wrote ~/sobres-reports/2026-10-07-options-scan-report.csv (14 rows, 3 excluded)
```

A company is on exactly one report. A company reporting **before the open (BO)** on day D
appears on the report run **11 business days** before D. A company reporting **after the
close (AC)** on D appears on the report run **10 business days** before D. Both are the same
thing: the session in which the market first reacts is 11 business days after the run date.
A BO 10/21 company and an AC 10/21 company are therefore never on the same report.

The file follows the owner's layout (`Book1.csv`), with **Exclude Reason** added as the last column:

| Ticker | Market Cap | Last Closing Price | Earnings Date | Before Open/ After Close | ATM: Call Description, Call Price, Call IV, Target IV, Target Call Price | Largest ITM: same five | Smallest OTM: same five | Exclude Reason |
|---|---|---|---|---|---|---|---|---|

- **Largest ITM** is the highest listed call strike below the last close. **Smallest OTM** is
  the lowest strike above it. **ATM** is filled only when a strike equals the last close
  exactly. Otherwise it is blank, which is not an exclusion.
- **Expiry**: the earliest listed expiry that is 10 or more NYSE business days after the
  earnings date.
- **Call Price** and **Call IV** are as of today's close. **Target IV** is today's IV plus the
  median IV ramp of the name's last three earnings (0018's ramp). **Target Call Price** is
  Black-Scholes at the target IV, valued at the last close before the announcement, with
  time counted Act/252.
- A name with fewer than three prior events, or an ex-dividend date between the run date
  and expiry, keeps its first five columns. Its option columns are blank, and Exclude
  Reason says why (`Insufficient History`, `Dividend`).

A Claude Code skill, `options-scan-report`, runs the command, checks the file it wrote, and
summarizes the exclusions. It never trades and never changes settings.

## Why

0018's `options scan` answers a different question: which events can be entered on the
next session under the frozen long-call rule, and with what score. The owners also want a
plain daily sheet. It should list every company in the universe at the same distance from
its print, with the bracketing calls priced today and projected to the day before the
print. That is a view they can compare across days and across names without reading score
components. The building blocks already exist: the universe, the earnings calendar, the
session calendar, the ramp, the risk-free proxy and the chain reads. What is missing is a
command that puts them in this shape, a pricer, and a dividend check.

## What changes

1. **`options scan-report`**: a new registry command (`options.scan_report`). It has a
   pydantic parameter model reusing `SectorParams` (`--index`, `--diversifier-sector`, cap
   band, `--tickers`), `--as-of`, `--regime-start`, `--out DIR` and `--overwrite`. Its typed
   result is one row per company. The CLI, API route and UI form derive from it, and
   `--format table|json|csv` works as everywhere else.
2. **Report membership by reaction session** in `core/options/calendar.py`:
   `reaction_session(event)` and `report_date(event)`. Membership counts NYSE sessions
   (0018's `SessionCalendar`), so holidays and early closes behave like the rest of 0018.
3. **Strike bracket** (`core/options/scan_report.py`): Largest ITM, Smallest OTM, exact ATM.
4. **Expiry rule `after_10bd`**: the earliest listed expiry with at least 10 sessions after
   the earnings date. This report uses it. 0018's `after_14d` stays the strategy's rule.
5. **Black-Scholes call pricer and IV inversion** in `core/options/pricing.py`, with
   Act/252 time from `PERIODS_PER_YEAR["daily"]`. It is used only when no dividend falls
   before expiry. In that case an American call equals the European call (Merton 1973), so
   the inversion is a valid `AmericanIvSolver` and is not a European solver relabelled as
   American.
6. **Target IV** from 0018's `ramp_history`, measured between the same session offsets
   (11 sessions and 1 session before the reaction session) on each prior event's
   rule-selected contract. The ramp is added in IV points to each strike's IV.
7. **Ex-dividend dates** through a new `DividendSource` port with a yfinance adapter
   (keyless). Declared dates come first. An undeclared next date is projected from the
   last four, and missing dividend data is its own exclusion, never "no dividend".
8. **Exclude Reason vocabulary**, with fixed spellings, joined by `; `.
9. **The dated file**: `--out DIR` writes `DIR/<run-date>-options-scan-report.csv` in the
   owner's two-row-header layout. `--format csv` on stdout stays a flat, single-header
   document.
10. **The Claude skill** at `.claude/skills/options-scan-report/SKILL.md`, pointed to from
    `AGENTS.md`. An invariant test checks that every command and flag it names exists in
    the registry.

## Non-goals

- A score, a threshold, a sizing, a recommendation or an entry signal. The report is
  informational and carries the disclaimer. It never feeds `options recommendations`.
- A liquidity gate. 0018's 5-cent spread gate decides tradeability for the strategy. This
  report prices the bracket whatever the spread, and states that the price is the mid.
- Forecasting the stock price. The Target Call Price holds the spot at today's close, and
  every output says so.
- Pricing American calls with dividends (binomial, Barone-Adesi-Whaley). Such names are
  excluded with `Dividend`. A later change can add a pricer and drop the exclusion.
- Puts, spreads, straddles, or strikes beyond the bracket.
- Projected (unconfirmed) or session-unknown earnings dates. 0018 admits confirmed events
  with a known BO/AC session only. Skipped events are counted in the header.
- Hosted or cloud scheduling (0021). The daily run is local. The skill documents a local
  scheduler.

## Risks

- **Ramp from an ATM-delta contract applied to the whole bracket.** Moneyness-specific
  ramps from three events would be noise. The additive ramp is stated in the output, and
  a moneyness-specific challenger is left for later.
- **AC target date is the earnings day's close, not 0018's T-1.** For an AC release on D,
  the last close before the announcement is D itself. 0018's T-1 (D-1) is a conservative
  trade exit, not an IV peak. Every row in a report shares one target date: the session
  before the reaction session. See [design.md](design.md#3-target-date).
- **Ken French RF lags by a month or more** when no FRED key is set. The rate and its date
  print in the header. A rate older than 45 days logs at WARNING.
- **Projected dividends can be wrong.** A name may stop paying, or change its schedule. The
  projection excludes, never includes, and JSON records `dividend_basis: projected`.
- **Requests.** One chain read per admitted name per expiry, plus the prior events' ramp
  contracts. The cost is about that of `options scan` for the same universe. The default
  `--index nasdaq100` keeps it bounded.
