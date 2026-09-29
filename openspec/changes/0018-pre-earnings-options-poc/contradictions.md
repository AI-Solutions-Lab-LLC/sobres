# Contradictions to review before the rules are frozen

Written 20 September 2026 after Sharon's answers ([questions.md](questions.md)).
Each item names the two things that disagree — a trading decision, the math
that has to implement it, the data we can actually buy, or the compute and
storage budget — and the resolution the rest of this change assumes. **None of
these resolutions is final until JJ and Sharon have read this file.** Where the
resolution is "make it a sweep parameter", the backtest reports every setting
and the owners choose after seeing the numbers.

## C1 — "The edge is the IV ramp" versus what a long call actually earns

**Trading model (S1):** the trade is a bet on implied volatility rising into the
print; the call is sold before the announcement so the crush is never paid.

**Math:** a long call's daily P&L is, to first order,
`vega·ΔIV + delta·ΔS + theta·Δt + ½·gamma·ΔS²`. For a 50-delta call, `delta·ΔS`
dominates on most days: a 2% move in a $100 stock moves the call about $1.00;
a one-point rise in IV on a 3-week option moves it about $0.11. A straddle
cancels the delta term; a lone call does not. So a profitable long-call backtest
may be measuring the stock's pre-earnings drift, not the ramp, and a losing one
may hide a real ramp behind a falling stock.

**Resolution assumed:** every event in the ledger carries a Greeks-based
attribution of its P&L into vega, delta, theta and residual (scenario OB9), and
the report states which term the net result came from. The straddle stays
specified as a later variant so the vega-only version of the same events can be
run for comparison once calls are done. Nothing here changes the decision to
trade calls; it changes what we claim the backtest proved.

## C2 — The data we need is EOD close bid/ask; the vendor we have does not sell it in that shape

**Trading model:** decisions and fills are at the close, one observation per
contract per session, for roughly 20 sessions around each event.

**Data:** the Massive key on file authenticates, but historical option quotes,
snapshots and the Benzinga earnings feed all returned 403 in the 19 September
audit. Even on the tier that includes quotes, Massive's REST quote endpoint is
tick-level: a close NBBO is one request per contract per day, and the flat-file
alternative is a full-day OPRA archive of tens of gigabytes per day. ThetaData's
documented EOD option report carries bid and ask at the close per contract and
bulk endpoints per underlying and expiry, which fits an EOD backtest, but it has
no account here, Sharon has none, and it runs through a local Java terminal
process rather than a plain HTTPS API. JJ's message says the vendor keys "are
there"; the audit and this session's environment say no usable options-quote
entitlement exists today, and no ThetaData credential exists at all.

**Compute and cost:** see C7 for the request counts. The difference between the
two shapes is roughly two orders of magnitude in requests for the same backtest.

**Resolution (decided 28 September 2026, H1):** buy Massive Options Advanced
($199/month, https://massive.com/pricing?product=options), the only Massive
tier with quotes, and use its Flat Files for the one-time historical backfill,
written once as immutable local Parquet files, and REST for the daily scan.
Each daily quote file is streamed, filtered to the contracts inside the event
windows and discarded, so the full OPRA archive never sits on disk. The
owned `OptionsDataSource` port has an `eod_quotes(underlying, expiries, session)`
capability and every adapter declares whether it supplies it natively or by
aggregation. ThetaData stays a possible later adapter behind the same port and
is not required.

## C3 — The regime window makes the sample too small for the statistics the earlier draft promised

**Trading model (S6):** only events since 20 January 2025 count, and a name needs
three prior ramps inside that window before it qualifies.

**Math:** the earliest event with three in-window predecessors is roughly the
October 2025 season. Through September 2026 that leaves four seasons of
scoreable events (Oct–Nov 2025, Jan–Feb 2026, Apr–May 2026, Jul–Aug 2026). With
a 5–200B tech universe of perhaps 150–250 names, thinned by the 5-cent spread
gate (C4), the whole sample may be a few hundred events, correlated within each
season. The earlier gates — four *held-out* seasons, 100 resolved trades, 20
names, a positive lower 95% bootstrap bound — cannot be met from this window,
and any parameter sweep (C8) over it will find a spurious best cell.

**Resolution assumed:** consistent with S12, promotion gates are replaced by a
scoring system with a held-out calibration table, and no pass/fail claim is
made. Q17 is resolved as a parameter (28 September 2026): `--training
current-regime` is the default, and `--training pre-regime` opts in to using
pre-regime history (Massive quote history begins March 2022) as the
*exploration and weight fitting* set, with the regime window, starting at
`--regime-start` (default 2025-01-20), as the untouched confirmation set. That
lets the report test Sharon's regime hypothesis (do the same rules behave
differently after January 2025?) without discarding most of the data by
default. Regime-only figures are always shown beside it.

## C4 — A 5-cent spread and a $200B cap ceiling pull in opposite directions

**Trading model (S8):** market cap between $5B and $200B, bid–ask no wider than
$0.05 on the call.

**Data:** $0.05 quoted spreads on 3–4 week ATM calls are common only on the most
active option classes, and most of those (AAPL, MSFT, NVDA, GOOGL, AMZN, META,
AVGO, TSLA, ORCL) sit above $200B and are excluded by the ceiling. Inside the
band, many names quote $0.10–$0.30 wide even when volume is healthy. A hard
5-cent gate can leave a universe of a dozen names, and its members will change
day to day as quotes flicker across the threshold. The absolute rule also treats
a $0.05 spread on a $0.60 call (8%) the same as on a $6.00 call (0.8%).

**Resolution assumed:** the spread gate is a sweep parameter with a
pre-registered set {$0.05, $0.10, $0.20, 10% of mid}; the `options universe`
command prints the universe size at each threshold and at each cap ceiling
(200B, 500B, none), so the owners can see what the 5-cent rule costs in breadth
before choosing. Relative spread is always reported beside the absolute one and
enters the score. The default used for the first run stays Sharon's $0.05.

## C5 — Sizing is a conversation, but a portfolio backtest needs a sizing rule

**Trading model (S3):** position size is decided by talking, adjusts with the
balance, and is capped at 5–10% per name; stops and targets come after paper
trading.

**Math:** a chronological portfolio simulation — needed for drawdown, cash
usage and overlapping events — cannot run without a sleeve and a per-name rule,
and whole contracts make small sleeves lumpy: at a $5,000 sleeve a 5% cap is
$250, which buys one contract only when the call costs under $2.50, and none on
a $150 stock.

**Resolution assumed:** two result layers. The primary ledger is equal-unit (one
contract per event), which is what the score is calibrated on and does not
depend on the sleeve. The portfolio layer takes the sleeve as a command-line
parameter (`--sleeve`, default 0.05 of `--account-equity` $100,000, refused
above 0.25 without an explicit override), applies the per-name cap
(`--per-name-cap`, default 5%, refused above 10%), buys whole contracts, and
reports how many candidates were unaffordable at that sleeve. It never sizes
real money and it prints the sleeve in every result. Q14 is resolved by these
parameters (28 September 2026).

## C13 — Kelly sizing needs an edge estimate the sample cannot support

**Trading model (S3):** size is a conversation, capped at 5–10% per name, with
the real numbers settled after paper trading.

**Math:** a Kelly fraction is only growth-optimal for repeated independent bets
with known odds. Here the odds are estimated from three or four quarterly
events, the events are not independent draws from a stationary distribution,
and by C1 most of a 50-delta call's return is `delta·ΔS`, so the estimate
partly measures past direction rather than the IV ramp. An unsmoothed estimate
on three wins out of three gives `p = 1` and a full-Kelly bet.

**Resolution assumed:** Kelly is an optional mode, off by default, that can only
reduce size below the per-name cap. The probability is Laplace-smoothed, the
default is quarter Kelly, an unavailable or non-positive estimate abstains
rather than falling back to the cap, and every input is printed so the number
can be recomputed by hand. The equal-unit ledger stays primary, so the score is
calibrated on the same events whichever sizing mode ran. Macro conditioning of
the probability is deferred to its own change. See Q18.

## C6 — A second sector bought as long calls is exposure, not a hedge

**Trading model (S10):** add one sector with a high negative beta to tech "in
case tech is getting its ass kicked".

**Math:** a long call has positive delta whichever sector it is in. If tech
falls and the hedge sector rises, the hedge-sector calls gain — that works only
if the sector's beta to tech is actually negative. Over 2019–2026, U.S. equity
sectors have positive daily betas to tech; utilities, staples and health care
have *low* betas (roughly 0.2–0.5), not negative ones. A low-beta sector
diversifies the earnings calendar and the sector shock; it does not offset a
tech drawdown. The only long-call structure that pays when tech falls is a put,
which is out of scope.

**Resolution assumed:** a `hedge-sector` report computes each sector ETF's
rolling 252-session beta and correlation to a tech proxy with the existing
`core.risk.beta`, prints them, and a sector enters the universe only through
`--diversifier-sector` (default none; Q15 resolved 28 September 2026). The spec
calls it a *diversifier*, and the UI never labels it a
hedge unless the measured beta is negative over the whole window.

## C7 — Compute is cheap; the data pulls are not

**Trading model:** a sweep over entry day, exit day, stop, target and expiry
rule, for every event in the window, with three prior events per name.

**Compute:** once quotes are cached, evaluating a few hundred variants over a
few thousand events is seconds to minutes in pandas on a laptop, for the daily
scan and even for a full re-run. The cost is in the data:

| Item | Rough count | Basis |
|---|---|---|
| Events, regime window | 1,500–2,000 | ~7 seasons × 200–250 names in the 5–200B tech band plus a second sector |
| Contract-sessions per event | ~200 | 20 sessions × 2 expiry candidates × ~5 strikes around the money |
| Contract-session quotes, events | 300,000–400,000 | product of the two rows above |
| IV-rank history | ~250,000 | 250 names × 252 sessions × a few ATM contracts, or one vendor IV series per name |
| Massive tick-quote requests for the same | ~600,000 | one request per contract-session |
| Massive quote Flat Files | one daily file per session in the window | bulk download, filtered locally to the contracts above |

**Resolution assumed:** the historical backfill is a one-time, locally run,
budgeted job, reading Massive Flat Files where that is cheaper than REST, whose
output is written as immutable Parquet files under the user data directory;
SQLite holds only the manifests and pointers. The daily scan touches only
today's universe. Every fetch carries a request budget and stops with a reason
when it is spent.

## C8 — A data-driven grid over four seasons is a multiple-testing machine

**Trading model (S4, S7):** let the data pick entry day, exit day, stop, target
and the scratch rule.

**Math:** entry T-15…T-5 (11) × exit T-1/T-2 (2) × stop {none, −25%, −50%,
IV-no-expansion} (4) × target {none, +50%, +100%} (3) × expiry rule (2) is 528
variants. On a few hundred correlated events the best cell will look good by
chance; picking it and reporting its own result is the classic backtest
overfit.

**Resolution assumed:** the grid is pre-registered and *coarser* by default —
entry {T-15, T-10, T-7, T-5}, exit {T-1, T-2}, stop {none, −50%,
IV-no-expansion}, target {none, +100%}, expiry {≥14d, first-after} = 96
variants; selection happens on the training block only; the report shows every
cell, the number of trials, and a multiplicity-adjusted p-value for the best
cell (bootstrap of the maximum statistic across the grid); the held-out block
is scored once. A finer grid is allowed as a labelled exploration run that can
never be cited as evidence.

## C9 — Stops and targets are intraday decisions; the data is end-of-day

**Trading model (S4):** stop-loss and profit-target levels are to be found from
the data.

**Data and math:** with close-only quotes a stop can only be evaluated at the
close, so the simulated loss is the close-to-close loss, which can be far past
the stop level on a gap. A −50% stop on a $2.00 call that closes at $0.60
records a −70% loss. The opposite bias applies to targets touched intraday but
not at the close.

**Resolution assumed:** stops and targets are evaluated at the close against
the bid, the report labels them "close-evaluated", and the ledger records the
overshoot beyond the stop level so the owners see how far EOD execution is
from the rule they would follow live. Intraday quotes are not in scope.

## C10 — Exit "the day before" and after-close reports

**Trading model (S1):** exit the day before the announcement.

**Calendar:** for a before-open report, the last session before the
announcement date is the last possible exit and T-1 is unambiguous. For an
after-close report the announcement day itself is tradable until the close,
so "day before" gives up the final session of the ramp, which the guide's
after-hours language treats as part of the trade. Trading the announcement-day
close is safe only if the report time is confirmed and the exit really happens
before the release; a wrong time means holding through the print.

**Resolution assumed:** T-1 close is the primary exit for every event and T-2
the conservative sensitivity. An `amc-day-close` exit is listed as a labelled
experiment for events with a confirmed after-close time, is excluded from the
default grid, and can never become the recommended exit without an owner
decision recorded here, because it reintroduces the risk S1 rules out.

## C11 — 50-delta "safer" and the ramp's location in the term structure

**Trading model (S5):** ATM 50-delta calls are safer; expiry two weeks after
the event.

**Math:** the event variance is concentrated in the expiry that first covers the
announcement. An expiry two weeks later contains the same event variance plus
two more weeks of ordinary variance, so its IV *rises less in percentage terms*
into the print than the front expiry's does, while its price is higher. ATM
also has the largest theta of any strike, so a call that waits three weeks for
a ramp pays the most decay per day. Neither is a reason to change S5 — the
longer expiry is more liquid post-event and has less gamma risk — but the
backtest must not assume the two-week-after contract shows the ramp the guide
describes for the front contract.

**Resolution assumed:** expiry rule is a sweep parameter ({≥14 calendar days
after, first expiry after}); the ramp history used in the score is measured on
the same expiry rule as the trade; theta is reported in the attribution (C1).

## C12 — Point-in-time market cap and sector are not free

**Trading model (S8):** the universe is defined by market cap and sector.

**Data:** the keyless yfinance fundamentals we already use give *today's*
shares outstanding and sector, not the value on a historical cutoff date. Using
them for a 2025 event means the universe is chosen with 2026 knowledge — a
survivorship and look-ahead bias the rest of the design forbids. Historical
shares outstanding come from SEC filings (10-Q/10-K, available through Massive's
financials endpoint and EDGAR) and sector classifications drift over time.

**Resolution assumed:** market cap at the cutoff is the last reported shares
outstanding *before* the cutoff times the close on the cutoff; when only current
shares exist the run is flagged `cap-as-of-today` and the report counts how
many names would change band. Sector is the current classification, labelled as
such, until a point-in-time source is licensed. Both flags appear in every result
that used them.
