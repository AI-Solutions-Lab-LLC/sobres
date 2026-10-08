# Design

Owner decisions are in [questions.md](questions.md) (D1 to D10). The spec deltas are the
contract. This file says how, and what was rejected.

## 1. Report membership

Run date `R` is an NYSE session (0018 `SessionCalendar`). By default it is the most recent
session whose regular close has passed in New York, so a run before the close builds
yesterday's report instead of failing with `no_cutoff_data` (#185). An explicit `--as-of`
that is not a session is a usage error.

```
reaction_session(event) = release date               if BMO and the release date is a session
                        = first session after release date   otherwise (AMC, or a non-session day)
report_date(event)      = calendar.session_before(reaction_session(event), 11)
```

The report for `R` holds every universe event whose `report_date` is `R`. Equivalently,
its reaction session is `R + 11 sessions`. On session days this is the owner's rule (D7):
BO on D is on the report 11 sessions before D, and AC on D is on the report 10 sessions
before D. Counting through the reaction session also places a release on a weekend or a
holiday without a special case.

Worked example (no October 2026 holidays; Columbus Day trades):

| Release | Reaction session | Report date |
|---|---|---|
| BO Wed 2026-10-21 | 2026-10-21 | Tue 2026-10-06 |
| AC Wed 2026-10-21 | Thu 2026-10-22 | Wed 2026-10-07 |
| BO Thu 2026-10-22 | 2026-10-22 | Wed 2026-10-07 |
| BO Fri 2026-10-23 | 2026-10-23 | Thu 2026-10-08 |
| AC Fri 2026-10-23 | Mon 2026-10-26 | Fri 2026-10-09 |
| BO Mon 2026-11-30 (Thanksgiving week) | 2026-11-30 | Thu 2026-11-12 |

Events come from 0018's earnings source with 0023's ticker filter, asking for releases in
`[R + 9 calendar days, R + 25 calendar days]`. Eleven sessions span 15 calendar days in an
ordinary stretch and up to 19 around holidays, so the window has slack on both sides and
is filtered exactly by `report_date`. Only `confirmed` versions with a known session
qualify, using the latest version known when the report is built, and no earlier than `R`'s
close (see section 11). `estimated`,
`unknown` and `time_uncertain` events are counted in the header as `skipped_unconfirmed`
and `skipped_session_unknown`. They are not rows.

The universe is 0018's, resolved exactly as `options scan` resolves it (`SectorParams`,
`_load`): `--index` (default `nasdaq100`), sector, cap band and US listing. Names it
rejects are not rows. They are counted by reason in the header, as `options universe`
counts them.

## 2. Contract selection

**Expiry (`after_10bd`, D2).** Among the listed expiries of standard 100-share USD calls
(weeklies included), pick the earliest `e` where
`count(sessions s : release_date < s <= e) >= 10`. It is added to `select_expiry` as a
third rule and does not change `after_14d` or `first_after`. If no listed expiry qualifies,
the reason is `No Expiry`.

| Release | 10/30 | 11/06 | Chosen |
|---|---|---|---|
| Thu 2026-10-22 | 6 sessions | 11 | 11/06 |
| Wed 2026-10-21 | 7 | 12 | 11/06 |
| Fri 2026-10-23 | 5 | **10** | 11/06 (exactly 10 qualifies) |

**Bracket (D1).** On the chosen expiry, with `S` the run date's close:

- Largest ITM = `max(K : K < S)`
- Smallest OTM = `min(K : K > S)`
- ATM = `K` where `K == S`, compared in cents (`round(100*K) == round(100*S)`)

When ATM exists, ITM and OTM are still the neighbours strictly below and above it. A
missing ATM leaves the ATM group blank and adds no exclusion. When there is no strike
below or above `S`, that group gets `No Strike: Largest ITM` or `No Strike: Smallest OTM`.

## 3. Target date

`V = calendar.session_before(reaction_session, 1) = R + 10 sessions`, the last regular
close before the announcement. For BO on D that is D-1. For AC on D it is D. Every row of
a report shares `V`, which the header prints.

Rejected: 0018's T-1 for both sessions. T-1 is the strategy's exit, chosen conservatively
so a fill never risks the print. For an AC release it is one session earlier than the IV
peak the owners asked to project. The report does not trade, so the conservative choice
buys nothing here, and it would split one report across two target dates.

## 4. Pricing

Black-Scholes call (Black and Scholes 1973; Hull, *Options, Futures, and Other
Derivatives*, ch. 15), with no dividend term because dividend names are excluded (section 6):

```
c  = S N(d1) - K e^{-rT} N(d2)
d1 = [ln(S/K) + (r + σ²/2) T] / (σ √T),   d2 = d1 - σ √T
```

- **Exercise.** All contracts are American (D4). Early exercise of an American call is never
  optimal when no dividend is paid before expiry (Merton 1973; Hull §11.5), so `c` is the
  American price. The section 6 exclusion is what makes that true. The pricer takes a
  `dividends_before_expiry: bool` argument and refuses `True` with `unsupported_exercise`.
  It satisfies 0018's `AmericanIvSolver` protocol honestly.
- **Time (Act/252).** `T = sessions(start < s <= expiry) / PERIODS_PER_YEAR["daily"]`. For
  Call IV the start is `R`. For the Target Call Price the start is `V`. No bare 252.
- **Rate.** 0015's proxy (FRED DTB3 with a key, Ken French RF without): the latest
  observation on or before `R`. It is converted once to continuous compounding,
  `r = ln(1 + y)`. The header and JSON carry the source, the observation date and both
  forms. An observation older than 45 days logs at WARNING. A missing rate is exit 5,
  never zero.
- **Spot.** `S` is the run date's close for both legs. The target price assumes the spot is
  unchanged at `V`, and the header says so.
- **Call Price** is the closing mid `(bid + ask) / 2`. A missing, zero-bid or crossed quote
  gives `No Quote: <group>`.
- **Call IV** inverts `c(σ) = mid` by bracketed Brent on `σ ∈ [1e-4, 5]`, to a tolerance of
  1e-8 in price. A mid at or below the lower bound `S - K e^{-rT}`, or above `S`, has no
  solution: `IV Unavailable: <group>`. Pricing at the solved IV reproduces the mid, which is
  a scenario.

Rejected: vendor IV for Call IV. Massive's IV uses its own rate, day count and dividend
model. Pricing at `Target IV = vendor IV + ramp` with our Black-Scholes would not reproduce
today's mid at a zero ramp, so the two columns would disagree by construction. Vendor IV
stays in JSON as `vendor_iv` for comparison.

## 5. Target IV

`Target IV = Call IV + median_ramp / 100` per strike, where `median_ramp` (IV points) is
0018's `ramp_history` over the name's last three confirmed prior events in the study
window (`--regime-start`, default 2025-01-20). For each prior event `p`:

- its reaction session `Rp`, entry session `Rp - 11` and target session `Rp - 1` use the
  same offsets as today's report;
- the contract follows 0018's rule on `Rp - 11` (`after_10bd` expiry, delta nearest 0.50,
  else the strike nearest spot, flagged `delta_unavailable`), held unchanged to `Rp - 1`;
- IV at both ends comes from our inversion when the prior window had no dividend, otherwise
  from the vendor IV. The source is recorded per event.

Fewer than three qualifying events gives `Insufficient History`, and every option field is
blank (D3). A target IV at or below zero gives `Invalid Target IV: <group>`. It cannot
happen with a median ramp above -100 points, and the scenario exists so the guard is tested.

Rejected: a ramp per moneyness bucket. Three events per name cannot support three
estimates. A ratio ramp (`IV × (1 + ramp%)`) was rejected because 0018 measures ramps in
points, and the two would disagree on the same history.

## 6. Dividends

A new port in `data/`:

```python
class DividendSource(Protocol):
    def ex_dividends(self, ticker: str, start: date, end: date) -> DividendSchedule: ...
```

`DividendSchedule` has `declared: tuple[date, ...]` (announced ex-dates in the window),
`history: tuple[date, ...]` (past ex-dates, last 24 months) and `as_of`. The yfinance
adapter reads `Ticker.dividends` (history) and `Ticker.calendar["Ex-Dividend Date"]`
(next declared). Both are keyless and recorded as fixtures. The schedule is cached as a
document for 1 day (0027 `get_document`), and `--refresh` reads through.

The rule, in `core/options/scan_report.py`, takes the window `[R, expiry]` (D4):

1. A declared ex-date in the window gives `Dividend`, `dividend_basis: declared`.
2. Otherwise, if the name has at least two ex-dates in the last 15 months, project
   `next = last + median(intervals between the last four ex-dates)`. If `[next - 7 days, next + 7 days]`
   meets the window, the reason is `Dividend` with `dividend_basis: projected`.
3. A read that fails, or a payer whose history cannot be projected, gives
   `Dividend Data Unavailable`.
4. Otherwise there is no dividend in the window.

Any of 1 to 3 blanks every option field.

Rejected: `info["exDividendDate"]`. It is the last ex-date as often as the next one.
Massive's dividends endpoint was also rejected: its entitlement under Options Advanced is
not established, and yfinance is keyless (non-negotiable 2). The doctor gets a
`yfinance dividends` line under the existing yfinance check.

## 7. Exclude Reason

The spellings are fixed, and a test pins them. Reasons are ordered as listed and joined by `; `.

| Reason | Blanks |
|---|---|
| `Insufficient History` | all option fields |
| `Dividend` | all option fields |
| `Dividend Data Unavailable` | all option fields |
| `No Expiry` | all option fields |
| `Provider Error` | all option fields (0027 per-name degrade) |
| `No Strike: <group>` | that group |
| `No Quote: <group>` | that group |
| `IV Unavailable: <group>` | that group, Target IV and Target Call Price included |
| `Invalid Target IV: <group>` | Target IV and Target Call Price of that group |

`<group>` is `ATM`, `Largest ITM` or `Smallest OTM`. A row reason stops evaluation, so
`Insufficient History` never appears with a group reason. Ticker, Market Cap, Last Closing
Price, Earnings Date and Before Open/ After Close are always filled.

## 8. Command, result and file

```
sobres options scan-report [--as-of DATE] [--index nasdaq100|sp500|all] [--tickers ...]
                           [--diversifier-sector S] [--market us|any]
                           [--cap-min X --cap-max Y | --no-cap-ceiling]
                           [--regime-start DATE] [--risk-free Y] [--out DIR] [--overwrite]
                           [--refresh] [--format table|json|csv]
```

- Registry key `options.scan_report`, `long_running` with a progress callback.
  `OptionsScanReportParams(SectorParams)`. Model validators: `--overwrite` requires
  `--out`, and `--as-of` must not be in the future.
- Result `OptionsScanReportTable`: rows, then `parameters` (run date, target date, reaction
  session, release window, index, rate block, regime start, calendar version), then
  `coverage` (universe exclusions, skipped events, rows, excluded rows by reason) and
  `notes` (spot-held assumption, mid pricing, additive ramp, constituents date).
- **Rows** are ranked by projected return, `Target Call Price / Call Price - 1` of the row's
  best group, highest first; rows without one follow by earnings date, then ticker (SR29, owner
  request 2026-10-08). The rank is the flat-spot scenario, not a probability of profit.
- **Table** shows the owner's columns, with the disclaimer footer and the header lines from
  the proposal.
- **JSON** is the full result plus per-group `bid`, `ask`, `vendor_iv`, `strike`, `expiry`,
  `contract_id`, and per-row `company`, `industry`, `dividend_basis`, `ramp`
  (events, ramps, median, IV source).
- **CSV on stdout** is a single header row, group-prefixed (`ATM Call Description` and so
  on), with no disclaimer, so it stays parseable.
- **The file** (`--out DIR`): `DIR/<R>-options-scan-report.csv`, UTF-8, LF line endings.
  Row 1 holds the group labels (`ATM `, `Largest ITM `, `Smallest OTM` above their first
  column, matching `Book1.csv` byte for byte including its trailing spaces). Row 2 holds the
  owner's column names plus `Exclude Reason`. Numbers are formatted as follows: market cap
  in USD as an integer, prices with 2 decimals, IVs as decimals with 4 places, dates ISO,
  `BO`/`AC`. An existing file is replaced only with `--overwrite`; otherwise exit 2 names
  the flag. The directory is created if missing. The write goes to a temp file in the same
  directory and is then renamed, so a failed run leaves no partial file.
- Exit codes: 2 usage, 3 missing Massive key (0018), 4 every name failed at the provider,
  5 no rate. An empty report (no events at `R + 11`) is exit 0. It writes a file with the
  two header rows only and says so.

**Placement.** The math is in `core/options/pricing.py` (pricer, inversion, Act/252 time)
and `core/options/scan_report.py` (membership, bracket, `after_10bd`, dividend rule,
reasons, row assembly). Both are pure and take frames and dataclasses. The membership
helpers are in `core/options/calendar.py`. `DividendSource` and its adapter are in `data/`.
Fetching, the progress callback and the file write are in `cli/commands/options.py` as an
adapter, with no computation there. The Book1 rendering is in `cli/render.py`.

## 9. The Claude skill

`.claude/skills/options-scan-report/SKILL.md` is where Claude Code discovers project skills.
`AGENTS.md` gets one line pointing to it, as it does for `openspec-pr-review`.

The skill's steps:

1. Confirm `sobres` is on PATH, and print `sobres --version`.
2. Run `sobres doctor` and stop on a failing options or yfinance line, quoting its fix.
3. Run `sobres options scan-report --out <dir> --format json`. `<dir>` comes from the user,
   default `./options-scan-reports`. Read the run date from the JSON, not from the clock.
4. If the day's file already exists, say so and stop. Pass `--overwrite` only when the user
   asks.
5. Check that the file exists, has two header rows, and has as many data rows as the JSON.
6. Report the target date, the rate and its date, the number of rows, and the excluded rows
   by reason, and list the names on `Dividend` and `Insufficient History`. End with the
   research-only disclaimer.
7. On a non-zero exit, map the code (3: configure the Massive key; 4: provider, wait or
   narrow `--index`; 5: data) and quote the command's own hint.

Scheduling: the skill says how to run the command itself daily on a local scheduler (cron,
launchd, Windows Task Scheduler) after 16:30 New York. It also says that a cloud routine has
no Massive key and is out of scope (0021). The skill never places orders, edits config,
writes a key, or runs `options position`.

Rejected: putting the skill under `skills/`, where `openspec-pr-review` lives. Claude Code
does not discover that path. Keeping copies in both places would let them drift, so the
skill lives in one place.

## 10. Alternatives rejected

- **A `--report` mode on `options scan`** (D9). It would give one command two result types,
  which the registry parity and OpenAPI generation do not support.
- **A rolling 10-business-day window per report.** That was the TODO's first shape. It puts
  each company on ten reports and puts BO and AC on the same date together, which D5 and D7
  forbid.
- **One file per earnings date and session** (`2026-10-21-BO.csv`). D8 asked for one file
  per date. Grouping by reaction session already separates BO and AC.

## 11. Notes from the implementation (2026-10-08)

- **`--risk-free`.** SR11's exit-5 message names `--risk-free`, so the command takes it, as
  0015's commands do: an annual simple yield used instead of the proxy and converted the
  same way. `--no-cap-ceiling` and `--market` come with the universe flags `options universe`
  already has.
- **yfinance reports the declared ex-date a day early.** `Ticker.calendar["Ex-Dividend Date"]`
  converts the vendor's midnight timestamp through UTC: MSFT's 2026-08-20 ex-date reads as
  2026-08-19 there while `Ticker.dividends` has 2026-08-20. A declared date therefore also
  covers the day after it (`DECLARED_SLACK_DAYS = 1`), so an ex-date on the run date is never
  missed. A declared date before that is history, and the projection rule decides.
- **Massive quotes carry no vendor IV.** The quote endpoint returns bid and ask only. A prior
  event whose window held an ex-dividend date needs the vendor IV (section 5), so for such a
  payer that event never qualifies, and a name whose ex-dates fall inside its earnings windows
  (TXN in the first live run) reads `Insufficient History` rather than `Dividend`. That is the
  rule as written; pricing those windows needs a dividend-aware American pricer, which is a
  non-goal here.
- **The prior contract** is chosen at the prior entry session from the 3 strikes either side
  of the close on the `after_10bd` expiry, by vendor delta nearest 0.50 or, with none (Massive),
  the strike nearest the close. A prior event is skipped without a quote read when it can only
  be measured with a vendor IV that the first quote does not carry.
- **Release dates as known when the report is built, not at `R`'s close.** The first live run
  (2026-10-07 report, built 2026-10-08 10:10 New York) found ROP, a confirmed BMO 2026-10-22
  release, with its only version stamped `available_at` 19:30 New York on 2026-10-07. Massive
  keeps one version per event and re-stamps it on any update, so a cutoff at `R`'s close drops
  such an event from every report, against D5 and D8. The cutoff is the later of `R`'s close
  and the build time; rows whose version postdates `R`'s close are named in
  `coverage.revised_after_close` (SR27). A point-in-time cutoff stays right for 0018's
  backtest, which replays decisions; this report only describes them.
